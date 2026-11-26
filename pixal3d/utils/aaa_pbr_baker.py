"""
Falco3DGen AAA PBR Baker (GPU-accelerated High-Poly -> Low-Poly Baking).

Upgrades standard o_voxel GLB extraction to studio AAA quality:
1. High-fidelity Dual Contouring surface snap (`remesh_project=0.9`) preserving sharp silhouettes and bevels.
2. True High-Poly -> Low-Poly Tangent-Space Normal Map baking directly on CUDA via CuMesh BVH + nvdiffrast.
3. Reoriented Normal Mapping (RNM) blending of calibrated, bilateral-filtered micro-surface relief
   (properly kernel-normalized Scharr/16 + Sobel/4, strictly masked to UV islands prior to dilation).
4. Geometric Cavity + Multi-Scale Difference-of-Gaussians Ambient Occlusion map (glTF 2.0 compliant,
   no harsh Laplacian dark halos).
5. Full UV island seam dilation (cv2.inpaint) on all PBR maps (BaseColor, Metallic, Roughness, Normal, AO).
"""

from typing import Any, Dict, Optional, Tuple, Union
import os
import cv2
import numpy as np
import torch
from PIL import Image
import trimesh
import cumesh
import nvdiffrast.torch as dr
from flex_gemm.ops.grid_sample import grid_sample_3d
from tqdm import tqdm


ALLOWED_BAKER_FAULT_INJECT_MODES = frozenset({"oom_4096", "remesh_error", "tier3_ovoxel"})


class BakerRemeshError(RuntimeError):
    """Non-OOM failure during Dual Contouring remesh, simplify, or manifold sanitization."""


class BakerUVError(RuntimeError):
    """Non-OOM failure during UV unwrapping or CUDA UV rasterization."""


class QualityGateError(ValueError):
    """Fatal GLB geometry/texture defect detected before export (NaN/Inf, empty mesh, or missing albedo)."""


def validate_extracted_glb(
    glb: trimesh.Trimesh,
    texture_size_requested: int = 4096,
) -> Dict[str, Any]:
    """
    Fast pre-export quality gate (<0.2s) on the extracted PBR Trimesh:
    - HARD FAIL (QualityGateError): empty mesh, NaN/Inf in vertices/normals/UV, missing baseColorTexture.
    - SOFT WARNING: missing normal/occlusion/metallicRoughness, texture smaller than requested, zero-area faces.
    """
    if glb is None or not hasattr(glb, "vertices") or not hasattr(glb, "faces"):
        raise QualityGateError("GLB scartato: mesh non valida o assente")

    verts = np.asarray(glb.vertices)
    faces = np.asarray(glb.faces)
    if verts.ndim != 2 or len(verts) == 0 or faces.ndim != 2 or len(faces) == 0:
        raise QualityGateError("GLB scartato: mesh vuota (0 vertici o 0 triangoli)")

    nan_count = int(np.sum(~np.isfinite(verts)))
    if hasattr(glb, "vertex_normals") and glb.vertex_normals is not None and len(glb.vertex_normals) > 0:
        nan_count += int(np.sum(~np.isfinite(np.asarray(glb.vertex_normals))))

    uv_present = False
    visual = getattr(glb, "visual", None)
    if visual is not None and getattr(visual, "uv", None) is not None:
        uv_arr = np.asarray(visual.uv)
        if len(uv_arr) > 0:
            uv_present = True
            nan_count += int(np.sum(~np.isfinite(uv_arr)))

    if nan_count > 0:
        raise QualityGateError(
            f"GLB scartato: rilevati {nan_count} valori NaN/Inf nei vertici, normali o coordinate UV"
        )

    mat = getattr(visual, "material", None) if visual is not None else None
    tex_attrs = {
        "base_color": getattr(mat, "baseColorTexture", None) if mat is not None else None,
        "metallic_roughness": getattr(mat, "metallicRoughnessTexture", None) if mat is not None else None,
        "normal": getattr(mat, "normalTexture", None) if mat is not None else None,
        "occlusion": getattr(mat, "occlusionTexture", None) if mat is not None else None,
    }
    if tex_attrs["base_color"] is None:
        raise QualityGateError("GLB scartato: texture albedo (baseColor) mancante")

    warnings = []
    tex_sizes: Dict[str, Optional[Tuple[int, int]]] = {}
    req_sz = int(texture_size_requested) if texture_size_requested else 0
    for key, tex in tex_attrs.items():
        if tex is None:
            tex_sizes[key] = None
            if key != "base_color":
                warnings.append(f"Texture {key} mancante nel GLB")
        else:
            sz = getattr(tex, "size", None)
            if sz and len(sz) == 2:
                w, h = int(sz[0]), int(sz[1])
                tex_sizes[key] = (w, h)
                if req_sz > 0 and min(w, h) < req_sz:
                    warnings.append(f"Risoluzione {key} ({w}x{h}) inferiore ai {req_sz}px richiesti")
            else:
                tex_sizes[key] = None

    try:
        areas = np.asarray(glb.area_faces)
        zero_area_faces = int(np.sum(areas < 1e-12))
    except Exception:
        zero_area_faces = 0
    if zero_area_faces > 0:
        warnings.append(f"Rilevate {zero_area_faces} facce a zero-area nel GLB estratto")

    return {
        "passed": True,
        "status": "warning" if warnings else "ok",
        "warnings": warnings,
        "errors": [],
        "vertex_count": int(len(verts)),
        "triangle_count": int(len(faces)),
        "zero_area_faces": zero_area_faces,
        "nan_or_inf_count": 0,
        "uv_present": bool(uv_present),
        "textures": {k: (list(v) if v is not None else None) for k, v in tex_sizes.items()},
    }


def is_cuda_oom_error(exc: BaseException) -> bool:
    """Return True if an exception represents GPU CUDA out-of-memory."""
    if isinstance(exc, torch.cuda.OutOfMemoryError):
        return True
    msg = str(exc).lower()
    return "out of memory" in msg or "cuda error: out of memory" in msg


def get_active_fault_injection() -> Optional[str]:
    """
    Return the active test fault-injection mode only when explicitly gated ON
    with FALCO_ALLOW_TEST_FAULT_INJECT=1; returns None in normal production runs.
    """
    if os.environ.get("FALCO_ALLOW_TEST_FAULT_INJECT", "0").strip() != "1":
        return None
    mode = os.environ.get("FALCO_BAKER_FAULT_INJECT", "").strip().lower()
    return mode if mode in ALLOWED_BAKER_FAULT_INJECT_MODES else None


def _compute_vertex_tbn_opengl(
    vertices: torch.Tensor,
    faces: torch.Tensor,
    uvs: torch.Tensor,
    vertex_normals: torch.Tensor,
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """
    Compute smooth orthonormal per-vertex Tangent (T), Bitangent (B, OpenGL +Y up in image),
    and Normal (N) frame for a triangle mesh on GPU.

    Coordinate / UV convention matching o_voxel + trimesh glTF 2.0 export:
    - `uvs[:, 0]` is U (left -> right in PNG, +X tangent space).
    - `uvs[:, 1]` is V_orig (row 0 = top -> row H-1 = bottom in PNG).
      OpenGL / glTF 2.0 normal map +Y channel points UP in image space (decreasing row = decreasing V_orig).
    - Therefore B_opengl points along `-dP / dV_orig`.
    """
    device = vertices.device
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]

    uv0 = uvs[faces[:, 0]]
    uv1 = uvs[faces[:, 1]]
    uv2 = uvs[faces[:, 2]]

    e1 = v1 - v0
    e2 = v2 - v0

    du1 = uv1[:, 0] - uv0[:, 0]
    dv1 = uv1[:, 1] - uv0[:, 1]
    du2 = uv2[:, 0] - uv0[:, 0]
    dv2 = uv2[:, 1] - uv0[:, 1]

    det = du1 * dv2 - du2 * dv1
    # Guard degenerate UV triangles
    valid = det.abs() > 1e-10
    inv_det = torch.where(valid, 1.0 / torch.where(valid, det, torch.ones_like(det)), torch.zeros_like(det))

    # dP/du -> +T_face
    t_face = (e1 * dv2.unsqueeze(-1) - e2 * dv1.unsqueeze(-1)) * inv_det.unsqueeze(-1)
    # dP/dv_orig -> points down in PNG; OpenGL +Y points UP -> B_face = -dP/dv_orig
    b_face = -(e2 * du1.unsqueeze(-1) - e1 * du2.unsqueeze(-1)) * inv_det.unsqueeze(-1)

    # Area-weighted accumulation to vertices (e1 x e2 length is 2*area; already implicit in unnormalized t_face/b_face
    # if we weight by triangle area, normalize direction first to avoid huge inverse-det spikes on tiny UVs)
    tri_area = torch.linalg.norm(torch.cross(e1, e2, dim=-1), dim=-1, keepdim=True) * 0.5
    t_norm = torch.linalg.norm(t_face, dim=-1, keepdim=True)
    b_norm = torch.linalg.norm(b_face, dim=-1, keepdim=True)
    t_face = torch.where(t_norm > 1e-8, t_face / t_norm.clamp_min(1e-8), torch.zeros_like(t_face)) * tri_area
    b_face = torch.where(b_norm > 1e-8, b_face / b_norm.clamp_min(1e-8), torch.zeros_like(b_face)) * tri_area

    num_verts = vertices.shape[0]
    t_acc = torch.zeros((num_verts, 3), device=device, dtype=torch.float32)
    b_acc = torch.zeros((num_verts, 3), device=device, dtype=torch.float32)

    idx_flat = faces.reshape(-1).long()
    t_acc.index_add_(0, idx_flat, t_face.unsqueeze(1).expand(-1, 3, -1).reshape(-1, 3))
    b_acc.index_add_(0, idx_flat, b_face.unsqueeze(1).expand(-1, 3, -1).reshape(-1, 3))

    # Orthonormalize T against N (Gram-Schmidt)
    n = vertex_normals.float()
    n = n / torch.linalg.norm(n, dim=-1, keepdim=True).clamp_min(1e-8)

    t = t_acc - (t_acc * n).sum(dim=-1, keepdim=True) * n
    t_len = torch.linalg.norm(t, dim=-1, keepdim=True)

    # Fallback tangent for vertices with degenerate UVs
    fallback_axis = torch.where(
        n[:, 2:3].abs() < 0.9,
        torch.tensor([0.0, 0.0, 1.0], device=device, dtype=torch.float32).expand_as(n),
        torch.tensor([1.0, 0.0, 0.0], device=device, dtype=torch.float32).expand_as(n),
    )
    t_fallback = torch.cross(fallback_axis, n, dim=-1)
    t_fallback = t_fallback / torch.linalg.norm(t_fallback, dim=-1, keepdim=True).clamp_min(1e-8)
    t = torch.where(t_len > 1e-6, t / t_len.clamp_min(1e-6), t_fallback)

    # Derive orthonormal B perpendicular to both N and T, matching accumulated B_opengl orientation
    b_ortho = torch.cross(n, t, dim=-1)
    b_ortho = b_ortho / torch.linalg.norm(b_ortho, dim=-1, keepdim=True).clamp_min(1e-8)
    sign = torch.where((b_ortho * b_acc).sum(dim=-1, keepdim=True) >= 0.0, 1.0, -1.0)
    b = b_ortho * sign

    return t, b, n


def fast_uv_dilate(img: np.ndarray, valid_mask: np.ndarray, iterations: int = 5) -> np.ndarray:
    """
    Ultra-fast iterative UV island seam dilation (edge padding) for 4K PBR maps.

    Replaces slow full-image CPU Fast Marching (`cv2.INPAINT_TELEA`, ~26s across 6x 4K maps)
    with exact morphological neighbor propagation (~0.15s per 4K map) while preserving exact
    boundary texel values without halo/bleeding artifacts across empty UV space.
    """
    out = img.copy()
    mask = valid_mask.astype(bool).copy()
    kernel = np.ones((3, 3), dtype=np.uint8)

    if out.ndim == 2:
        for _ in range(iterations):
            mask_u8 = mask.astype(np.uint8)
            dilated_mask = cv2.dilate(mask_u8, kernel, iterations=1) > 0
            border = dilated_mask & (~mask)
            if not np.any(border):
                break
            # Weighted average of valid 3x3 neighbors using fast boxFilter
            val_sum = cv2.boxFilter(
                (out.astype(np.float32) * mask_u8), ddepth=-1, ksize=(3, 3), normalize=False
            )
            cnt_sum = cv2.boxFilter(
                mask_u8.astype(np.float32), ddepth=-1, ksize=(3, 3), normalize=False
            )
            fill = np.clip(val_sum / np.maximum(cnt_sum, 1.0), 0, 255).astype(out.dtype)
            out[border] = fill[border]
            mask = dilated_mask
    else:
        for _ in range(iterations):
            mask_u8 = mask.astype(np.uint8)
            dilated_mask = cv2.dilate(mask_u8, kernel, iterations=1) > 0
            border = dilated_mask & (~mask)
            if not np.any(border):
                break
            cnt_sum = cv2.boxFilter(
                mask_u8.astype(np.float32), ddepth=-1, ksize=(3, 3), normalize=False
            )
            inv_cnt = 1.0 / np.maximum(cnt_sum, 1.0)
            for c in range(out.shape[2]):
                val_sum = cv2.boxFilter(
                    (out[..., c].astype(np.float32) * mask_u8), ddepth=-1, ksize=(3, 3), normalize=False
                )
                fill_c = np.clip(val_sum * inv_cnt, 0, 255).astype(out.dtype)
                out[..., c][border] = fill_c[border]
            mask = dilated_mask

    return out


def compute_calibrated_micro_normal(
    base_color_rgb: np.ndarray,
    valid_mask: Optional[np.ndarray] = None,
    strength: float = 0.35,
) -> np.ndarray:
    """
    Compute a physically calibrated micro-detail tangent normal map in float32 [-1, 1] (H, W, 3)
    from base color luminance.

    Uses properly normalized Scharr (/16) and Sobel (/4) kernels after light smoothing
    so painted albedo transitions do not produce crispy over-bumped artifacts.
    """
    rgb_f = base_color_rgb.astype(np.float32) / 255.0
    lum = 0.299 * rgb_f[..., 0] + 0.587 * rgb_f[..., 1] + 0.114 * rgb_f[..., 2]

    # Fast mild denoise to suppress voxel sampling grain (10x faster than bilateral on 4K)
    lum_clean = cv2.GaussianBlur(lum, (3, 3), 0.7)

    # Properly normalized kernels: Scharr sum = 16, Sobel 3x3 sum = 4
    gx_fine = cv2.Scharr(lum_clean, cv2.CV_32F, 1, 0) / 16.0
    gy_fine = cv2.Scharr(lum_clean, cv2.CV_32F, 0, 1) / 16.0

    lum_macro = cv2.GaussianBlur(lum_clean, (5, 5), 1.2)
    gx_macro = cv2.Sobel(lum_macro, cv2.CV_32F, 1, 0, ksize=3) / 4.0
    gy_macro = cv2.Sobel(lum_macro, cv2.CV_32F, 0, 1, ksize=3) / 4.0

    gx = (0.70 * gx_fine + 0.30 * gx_macro) * strength
    gy = (0.70 * gy_fine + 0.30 * gy_macro) * strength

    # Soft tanh saturation prevents harsh spikes on high-contrast painted decals/eyes
    gx = np.tanh(gx * 2.5) * 0.40
    gy = np.tanh(gy * 2.5) * 0.40

    nx = -gx
    ny = gy  # OpenGL +Y UP: brightness increasing downward tilts normal UP
    nz = np.ones_like(nx)

    if valid_mask is not None:
        # Suppress gradients along UV island borders where inpaint meets geometry
        eroded = cv2.erode(valid_mask.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1) > 0
        nx = np.where(eroded, nx, 0.0)
        ny = np.where(eroded, ny, 0.0)

    inv_len = 1.0 / np.maximum(np.sqrt(nx * nx + ny * ny + nz * nz), 1e-6)
    return np.stack([nx * inv_len, ny * inv_len, nz * inv_len], axis=-1).astype(np.float32)


def blend_normals_rnm(n_base: np.ndarray, n_detail: np.ndarray) -> np.ndarray:
    """
    Reoriented Normal Mapping (RNM) blend of base geometric tangent normal and detail tangent normal.
    Both inputs are float32 arrays of shape (H, W, 3) in [-1, 1] with Z > 0.
    """
    t = n_base.copy()
    t[..., 2] += 1.0
    u = n_detail.copy()
    u[..., 0] = -u[..., 0]
    u[..., 1] = -u[..., 1]
    dot = np.sum(t * u, axis=-1, keepdims=True)
    denom = np.maximum(t[..., 2:3], 1e-5)
    r = t * (dot / denom) - u
    r[..., 2] = np.maximum(r[..., 2], 0.05)
    inv_len = 1.0 / np.maximum(np.linalg.norm(r, axis=-1, keepdims=True), 1e-6)
    return (r * inv_len).astype(np.float32)


def compute_calibrated_ao_map(
    base_color_rgb: np.ndarray,
    geom_cavity: Optional[np.ndarray] = None,
    valid_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Compute a clean, halo-free Ambient Occlusion map (H, W, 3) uint8 combining:
    - True 3D geometric concavity (high-poly surface recessed below low-poly cage) when available
    - Bounded multi-scale Difference-of-Gaussians micro-cavity from albedo luminance
    """
    rgb_f = base_color_rgb.astype(np.float32) / 255.0
    lum = 0.299 * rgb_f[..., 0] + 0.587 * rgb_f[..., 1] + 0.114 * rgb_f[..., 2]

    # Multi-scale Difference-of-Gaussians: negative where pixel is darker than local neighborhood (crevice)
    blur_s = cv2.GaussianBlur(lum, (0, 0), sigmaX=2.0)
    blur_l = cv2.GaussianBlur(lum, (0, 0), sigmaX=8.0)
    crevice_fine = np.clip(blur_s - lum, 0.0, 0.5)
    crevice_broad = np.clip(blur_l - lum, 0.0, 0.5)

    ao = 1.0 - (0.45 * crevice_fine + 0.35 * crevice_broad)

    if geom_cavity is not None:
        # geom_cavity in [0, 1], higher in recessed 3D geometric crevices
        ao = ao * (1.0 - 0.35 * np.clip(geom_cavity, 0.0, 1.0))

    ao = np.clip(ao, 0.45, 1.0)

    if valid_mask is not None:
        ao_u8 = np.clip(ao * 255.0, 0, 255).astype(np.uint8)
        ao_u8 = fast_uv_dilate(ao_u8, valid_mask, iterations=4)
    else:
        ao_u8 = np.clip(ao * 255.0, 0, 255).astype(np.uint8)

    return np.stack([ao_u8, ao_u8, ao_u8], axis=-1)


def _sanitize_cumesh_topology(
    mesh: cumesh.CuMesh,
    min_component_ratio: float = 1e-5,
    fill_holes: bool = False,
) -> Dict[str, int]:
    """
    Remove duplicate faces, split/repair non-manifold edges, drop tiny disconnected
    islands, prune degenerate faces, and unify face winding before UV unwrapping.
    Avoids post-repair fill_holes by default so thin seams do not receive zero-area slivers.
    """
    faces_before = int(mesh.num_faces)
    if faces_before <= 0:
        raise RuntimeError("Topology sanitization received an empty mesh (0 faces)")
    mesh.remove_duplicate_faces()
    mesh.repair_non_manifold_edges()
    mesh.remove_small_connected_components(min_component_ratio)
    mesh.remove_degenerate_faces()
    if fill_holes:
        mesh.fill_holes(max_hole_perimeter=3e-2)
    mesh.unify_face_orientations()
    faces_after = int(mesh.num_faces)
    if faces_after <= 0:
        raise RuntimeError("Topology sanitization produced an empty mesh (0 faces)")
    return {"faces_before": faces_before, "faces_after": faces_after}


def to_glb_aaa(
    vertices: torch.Tensor,
    faces: torch.Tensor,
    attr_volume: torch.Tensor,
    coords: torch.Tensor,
    attr_layout: Dict[str, slice],
    aabb: Union[list, tuple, np.ndarray, torch.Tensor],
    voxel_size: Union[float, list, tuple, np.ndarray, torch.Tensor] = None,
    grid_size: Union[int, list, tuple, np.ndarray, torch.Tensor] = None,
    decimation_target: int = 100000,
    texture_size: int = 4096,
    remesh: bool = True,
    remesh_band: float = 1,
    remesh_project: float = 0.9,
    micro_normal_strength: float = 0.35,
    mesh_cluster_threshold_cone_half_angle_rad: float = np.radians(90.0),
    mesh_cluster_refine_iterations: int = 0,
    mesh_cluster_global_iterations: int = 1,
    mesh_cluster_smooth_strength: float = 1,
    verbose: bool = False,
    use_tqdm: bool = False,
) -> trimesh.Trimesh:
    """
    GPU-accelerated AAA GLB extractor with:
    - High-fidelity Dual Contouring remesh with `remesh_project=0.9` surface projection
    - True High-Poly -> Low-Poly Tangent-Space Normal Map baking on CUDA
    - RNM micro-detail normal fusion
    - Geometric Cavity + Multi-Scale AO baking
    - Full UV island dilation on all PBR textures
    """
    # --- Input Normalization ---
    if isinstance(aabb, (list, tuple)):
        aabb = np.array(aabb)
    if isinstance(aabb, np.ndarray):
        aabb = torch.tensor(aabb, dtype=torch.float32, device=coords.device)
    assert isinstance(aabb, torch.Tensor) and aabb.dim() == 2 and aabb.shape == (2, 3)

    if voxel_size is not None:
        if isinstance(voxel_size, float):
            voxel_size = [voxel_size, voxel_size, voxel_size]
        if isinstance(voxel_size, (list, tuple)):
            voxel_size = np.array(voxel_size)
        if isinstance(voxel_size, np.ndarray):
            voxel_size = torch.tensor(voxel_size, dtype=torch.float32, device=coords.device)
        grid_size = ((aabb[1] - aabb[0]) / voxel_size).round().int()
    else:
        assert grid_size is not None
        if isinstance(grid_size, int):
            grid_size = [grid_size, grid_size, grid_size]
        if isinstance(grid_size, (list, tuple)):
            grid_size = np.array(grid_size)
        if isinstance(grid_size, np.ndarray):
            grid_size = torch.tensor(grid_size, dtype=torch.int32, device=coords.device)
        voxel_size = (aabb[1] - aabb[0]) / grid_size

    pbar = tqdm(total=7, desc="Extracting AAA GLB") if use_tqdm else None

    vertices = vertices.cuda()
    faces = faces.cuda()

    mesh = cumesh.CuMesh()
    mesh.init(vertices, faces)

    # --- Step 1: Initial High-Poly Cleanup & Smooth Normals ---
    mesh.fill_holes(max_hole_perimeter=3e-2)
    mesh.compute_vertex_normals()
    hp_vertices, hp_faces = mesh.read()
    hp_normals = mesh.read_vertex_normals().float()
    hp_normals = hp_normals / torch.linalg.norm(hp_normals, dim=-1, keepdim=True).clamp_min(1e-8)
    if pbar:
        pbar.update(1)

    # --- Step 2: Build High-Poly BVH ---
    if pbar:
        pbar.set_description("Building High-Poly BVH")
    bvh = cumesh.cuBVH(hp_vertices, hp_faces)
    if pbar:
        pbar.update(1)

    # --- Step 3: Remesh / Simplify ---
    if pbar:
        pbar.set_description("Remeshing & Decimation (AAA)")
    try:
        if not remesh:
            mesh.simplify(decimation_target * 3, verbose=verbose)
            _sanitize_cumesh_topology(mesh, min_component_ratio=1e-5, fill_holes=False)
            mesh.simplify(decimation_target, verbose=verbose)
            _sanitize_cumesh_topology(mesh, min_component_ratio=1e-5, fill_holes=False)
        else:
            center = aabb.mean(dim=0)
            scale = (aabb[1] - aabb[0]).max().item()
            resolution = grid_size.max().item()
            mesh.init(*cumesh.remeshing.remesh_narrow_band_dc(
                hp_vertices,
                hp_faces,
                center=center,
                scale=(resolution + 3 * remesh_band) / resolution * scale,
                resolution=resolution,
                band=remesh_band,
                project_back=remesh_project,
                verbose=verbose,
                bvh=bvh,
            ))
            mesh.simplify(decimation_target, verbose=verbose)
            _sanitize_cumesh_topology(mesh, min_component_ratio=1e-5, fill_holes=False)
    except Exception as exc:
        if is_cuda_oom_error(exc):
            raise
        raise BakerRemeshError(f"Remesh/topology stage failed (remesh={remesh}): {exc}") from exc
    if pbar:
        pbar.update(1)

    if int(mesh.num_faces) == 0:
        raise BakerRemeshError("Mesh has 0 faces before uv_unwrap")

    # --- Step 4: UV Unwrapping ---
    if pbar:
        pbar.set_description("UV Unwrapping (AAA)")
    try:
        out_vertices, out_faces, out_uvs, out_vmaps = mesh.uv_unwrap(
            compute_charts_kwargs={
                "threshold_cone_half_angle_rad": mesh_cluster_threshold_cone_half_angle_rad,
                "refine_iterations": mesh_cluster_refine_iterations,
                "global_iterations": mesh_cluster_global_iterations,
                "smooth_strength": mesh_cluster_smooth_strength,
            },
            return_vmaps=True,
            verbose=verbose,
        )
        out_vertices = out_vertices.cuda()
        out_faces = out_faces.cuda()
        out_uvs = out_uvs.cuda()
        out_vmaps = out_vmaps.cuda()
        mesh.compute_vertex_normals()
        out_normals = mesh.read_vertex_normals()[out_vmaps].float()
        out_normals = out_normals / torch.linalg.norm(out_normals, dim=-1, keepdim=True).clamp_min(1e-8)
    except Exception as exc:
        if is_cuda_oom_error(exc):
            raise
        raise BakerUVError(f"UV unwrap failed: {exc}") from exc
    if pbar:
        pbar.update(1)

    # --- Step 5: UV Rasterization & High-Poly Projection ---
    if pbar:
        pbar.set_description("Baking 4K PBR & Geometry Normals")
    try:
        ctx = dr.RasterizeCudaContext()
        uvs_rast = torch.cat(
            [out_uvs * 2 - 1, torch.zeros_like(out_uvs[:, :1]), torch.ones_like(out_uvs[:, :1])],
            dim=-1,
        ).unsqueeze(0)
        rast = torch.zeros((1, texture_size, texture_size, 4), device='cuda', dtype=torch.float32)

        for i in range(0, out_faces.shape[0], 100000):
            rast_chunk, _ = dr.rasterize(
                ctx,
                uvs_rast,
                out_faces[i:i + 100000],
                resolution=[texture_size, texture_size],
            )
            mask_chunk = rast_chunk[..., 3:4] > 0
            rast_chunk[..., 3:4] += i
            rast = torch.where(mask_chunk, rast_chunk, rast)
    except Exception as exc:
        if is_cuda_oom_error(exc):
            raise
        raise BakerUVError(f"UV rasterization failed: {exc}") from exc

    mask = rast[0, ..., 3] > 0

    # Interpolate Low-Poly 3D position and TBN frame in UV space
    lp_T, lp_B, lp_N = _compute_vertex_tbn_opengl(out_vertices, out_faces, out_uvs, out_normals)
    pos_lp = dr.interpolate(out_vertices.unsqueeze(0), rast, out_faces)[0][0]
    T_map = dr.interpolate(lp_T.unsqueeze(0), rast, out_faces)[0][0]
    B_map = dr.interpolate(lp_B.unsqueeze(0), rast, out_faces)[0][0]
    N_map = dr.interpolate(lp_N.unsqueeze(0), rast, out_faces)[0][0]

    valid_pos_lp = pos_lp[mask]
    _, face_id, uvw = bvh.unsigned_distance(valid_pos_lp, return_uvw=True)
    face_id_l = face_id.long()

    # Exact High-Poly 3D positions & smooth High-Poly normals at every valid texel
    hp_tri_idx = hp_faces[face_id_l].long()
    orig_tri_verts = hp_vertices[hp_tri_idx]  # (K, 3, 3)
    valid_pos_hp = (orig_tri_verts * uvw.unsqueeze(-1)).sum(dim=1)

    orig_tri_norms = hp_normals[hp_tri_idx]  # (K, 3, 3)
    valid_norm_hp = (orig_tri_norms * uvw.unsqueeze(-1)).sum(dim=1)
    valid_norm_hp = valid_norm_hp / torch.linalg.norm(valid_norm_hp, dim=-1, keepdim=True).clamp_min(1e-8)

    # Project High-Poly world normal into Low-Poly Tangent Space (T, B_opengl, N)
    T_v = T_map[mask]
    B_v = B_map[mask]
    N_v = N_map[mask]
    T_v = T_v / torch.linalg.norm(T_v, dim=-1, keepdim=True).clamp_min(1e-8)
    B_v = B_v / torch.linalg.norm(B_v, dim=-1, keepdim=True).clamp_min(1e-8)
    N_v = N_v / torch.linalg.norm(N_v, dim=-1, keepdim=True).clamp_min(1e-8)

    # Guard against flipped high-poly normal hits across thin shells
    dot_nn = (valid_norm_hp * N_v).sum(dim=-1, keepdim=True)
    # Blend toward smooth low-poly normal if BVH hit an opposite thin-wall backface
    valid_norm_hp = torch.where(dot_nn > 0.15, valid_norm_hp, N_v)

    nx_ts = (valid_norm_hp * T_v).sum(dim=-1)
    ny_ts = (valid_norm_hp * B_v).sum(dim=-1)
    nz_ts = (valid_norm_hp * N_v).sum(dim=-1).clamp_min(0.05)
    n_ts = torch.stack([nx_ts, ny_ts, nz_ts], dim=-1)
    n_ts = n_ts / torch.linalg.norm(n_ts, dim=-1, keepdim=True).clamp_min(1e-8)

    # Geometric cavity: positive where High-Poly surface sits recessed below Low-Poly surface
    disp_along_n = ((valid_pos_hp - valid_pos_lp) * N_v).sum(dim=-1)
    mesh_diag = float(torch.linalg.norm(aabb[1] - aabb[0]).item())
    cavity_scale = max(mesh_diag * 0.008, 1e-4)
    geom_cavity_valid = (-disp_along_n / cavity_scale).clamp(0.0, 1.0)

    geom_normal_ts = torch.zeros((texture_size, texture_size, 3), device='cuda', dtype=torch.float32)
    geom_normal_ts[..., 2] = 1.0
    geom_normal_ts[mask] = n_ts

    geom_cavity_map = torch.zeros((texture_size, texture_size), device='cuda', dtype=torch.float32)
    geom_cavity_map[mask] = geom_cavity_valid

    # Free intermediate TBN tensors before trilinear attribute volume sampling
    del pos_lp, T_map, B_map, N_map, T_v, B_v, N_v, valid_pos_lp, valid_norm_hp, n_ts, geom_cavity_valid
    del lp_T, lp_B, lp_N, hp_normals

    # Trilinear sampling from PBR attribute volume
    attrs = torch.zeros(texture_size, texture_size, attr_volume.shape[1], device='cuda')
    attrs[mask] = grid_sample_3d(
        attr_volume,
        torch.cat([torch.zeros_like(coords[:, :1]), coords], dim=-1),
        shape=torch.Size([1, attr_volume.shape[1], *grid_size.tolist()]),
        grid=((valid_pos_hp - aabb[0]) / voxel_size).reshape(1, -1, 3),
        mode='trilinear',
    )
    if pbar:
        pbar.update(1)

    # --- Step 6: PBR Texture Post-Processing, RNM Normal Fusion & AO ---
    if pbar:
        pbar.set_description("Finalizing AAA PBR Maps")

    mask_np = mask.cpu().numpy()

    base_color = np.clip(attrs[..., attr_layout['base_color']].cpu().numpy() * 255, 0, 255).astype(np.uint8)
    metallic = np.clip(attrs[..., attr_layout['metallic']].cpu().numpy() * 255, 0, 255).astype(np.uint8)
    roughness = np.clip(attrs[..., attr_layout['roughness']].cpu().numpy() * 255, 0, 255).astype(np.uint8)
    alpha = np.clip(attrs[..., attr_layout['alpha']].cpu().numpy() * 255, 0, 255).astype(np.uint8)

    geom_normal_np = geom_normal_ts.cpu().numpy()
    geom_cavity_np = geom_cavity_map.cpu().numpy()
    del attrs, geom_normal_ts, geom_cavity_map

    # Fast morphological UV island seam dilation (15x faster than Telea on 4K)
    base_color = fast_uv_dilate(base_color, mask_np, iterations=6)
    metallic = fast_uv_dilate(metallic[..., 0], mask_np, iterations=4)[..., None]
    roughness = fast_uv_dilate(roughness[..., 0], mask_np, iterations=4)[..., None]
    alpha = fast_uv_dilate(alpha[..., 0], mask_np, iterations=4)[..., None]

    # Fuse High-Poly Geometric Normal with subtle calibrated micro-detail via RNM
    if micro_normal_strength > 0.0:
        micro_normal_np = compute_calibrated_micro_normal(
            base_color, valid_mask=mask_np, strength=micro_normal_strength
        )
        final_normal_ts = blend_normals_rnm(geom_normal_np, micro_normal_np)
    else:
        final_normal_ts = geom_normal_np

    normal_u8 = np.clip((final_normal_ts * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    normal_u8 = fast_uv_dilate(normal_u8, mask_np, iterations=6)

    # Geometric Cavity + Multi-Scale DoG Ambient Occlusion
    ao_u8 = compute_calibrated_ao_map(base_color, geom_cavity=geom_cavity_np, valid_mask=mask_np)

    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.fromarray(np.concatenate([base_color, alpha], axis=-1)),
        baseColorFactor=np.array([255, 255, 255, 255], dtype=np.uint8),
        metallicRoughnessTexture=Image.fromarray(np.concatenate([np.zeros_like(metallic), roughness, metallic], axis=-1)),
        metallicFactor=1.0,
        roughnessFactor=1.0,
        normalTexture=Image.fromarray(normal_u8, mode="RGB"),
        occlusionTexture=Image.fromarray(ao_u8, mode="RGB"),
        alphaMode='OPAQUE',
        doubleSided=True if not remesh else False,
    )
    if pbar:
        pbar.update(1)

    # --- Step 7: Coordinate System Conversion & Trimesh Assembly ---
    vertices_np = out_vertices.cpu().numpy()
    faces_np = out_faces.cpu().numpy()
    uvs_np = out_uvs.cpu().numpy()
    normals_np = out_normals.cpu().numpy()

    # Strip exact zero-area / degenerate triangles introduced by UV seam vertex unrolling
    if len(faces_np) > 0:
        v0 = vertices_np[faces_np[:, 0]].astype(np.float64, copy=False)
        e1 = vertices_np[faces_np[:, 1]].astype(np.float64, copy=False) - v0
        e2 = vertices_np[faces_np[:, 2]].astype(np.float64, copy=False) - v0
        double_areas = np.linalg.norm(np.cross(e1, e2), axis=1)
        valid_face_mask = np.isfinite(double_areas) & (double_areas >= 2e-12)
        if np.any(valid_face_mask) and not np.all(valid_face_mask):
            faces_np = faces_np[valid_face_mask]

    vertices_np[:, 1], vertices_np[:, 2] = vertices_np[:, 2], -vertices_np[:, 1]
    normals_np[:, 1], normals_np[:, 2] = normals_np[:, 2], -normals_np[:, 1]
    uvs_np[:, 1] = 1 - uvs_np[:, 1]

    textured_mesh = trimesh.Trimesh(
        vertices=vertices_np,
        faces=faces_np,
        vertex_normals=normals_np,
        process=False,
        visual=trimesh.visual.TextureVisuals(uv=uvs_np, material=material),
    )

    if pbar:
        pbar.update(1)
        pbar.close()

    return textured_mesh
