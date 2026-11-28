import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image
import torch
import trimesh

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _remesh_and_sanitize_fixture(glb_path: str, resolution: int = 512, decimation: int = 100000):
    import cumesh
    from falco3dgen.utils.aaa_pbr_baker import _sanitize_cumesh_topology

    tm_in = trimesh.load(glb_path, force="mesh")
    v = torch.tensor(tm_in.vertices, dtype=torch.float32, device="cuda")
    f = torch.tensor(tm_in.faces, dtype=torch.int32, device="cuda")
    mn, mx = v.min(0).values, v.max(0).values
    sc = float((mx - mn).max().item())
    v = (v - 0.5 * (mn + mx)) / max(sc, 1e-6) * 0.9

    m = cumesh.CuMesh()
    m.init(v, f)
    m.fill_holes(max_hole_perimeter=3e-2)
    m.compute_vertex_normals()
    hp_v, hp_f = m.read()
    bvh = cumesh.cuBVH(hp_v, hp_f)
    dc_v, dc_f = cumesh.remeshing.remesh_narrow_band_dc(
        hp_v,
        hp_f,
        center=torch.zeros(3, device="cuda"),
        scale=(resolution + 3.0) / resolution * 1.0,
        resolution=resolution,
        band=1.0,
        project_back=0.9,
        verbose=False,
        bvh=bvh,
    )
    m.init(dc_v, dc_f)
    m.simplify(decimation, verbose=False)
    _sanitize_cumesh_topology(m, min_component_ratio=1e-5, fill_holes=False)

    rv, rf = m.read()
    rv_np, rf_np = rv.cpu().numpy(), rf.cpu().numpy()
    tm_clean = trimesh.Trimesh(vertices=rv_np, faces=rf_np, process=False)
    _, cnt_e = np.unique(tm_clean.edges_sorted, axis=0, return_counts=True)
    nm_edges = int(np.sum(cnt_e > 2))
    bnd_edges = int(np.sum(cnt_e == 1))
    sf = np.sort(rf_np, axis=1)
    dup_faces = int(len(sf) - len(np.unique(sf, axis=0)))
    zero_area = int(np.sum(tm_clean.area_faces < 1e-12))

    ov, of, ouv, ovmap = m.uv_unwrap(
        compute_charts_kwargs={
            "threshold_cone_half_angle_rad": float(np.radians(90.0)),
            "refine_iterations": 0,
            "global_iterations": 1,
            "smooth_strength": 1,
        },
        return_vmaps=True,
        verbose=False,
    )
    m.compute_vertex_normals()
    onorm = m.read_vertex_normals()[ovmap].float()
    onorm = onorm / torch.linalg.norm(onorm, dim=-1, keepdim=True).clamp_min(1e-8)

    ouv_np = ouv.cpu().numpy()
    uv_nan = int(np.sum(~np.isfinite(ouv_np)))
    uv_oob = int(np.sum((ouv_np < -1e-5) | (ouv_np > 1.0 + 1e-5)))

    return {
        "verts_np": ov.cpu().numpy(),
        "faces_np": of.cpu().numpy(),
        "uvs_np": ouv_np,
        "normals_np": onorm.cpu().numpy(),
        "nm_edges": nm_edges,
        "bnd_edges": bnd_edges,
        "dup_faces": dup_faces,
        "zero_area": zero_area,
        "uv_nan": uv_nan,
        "uv_oob": uv_oob,
    }


class TestPhaseF1TopologySanitization(unittest.TestCase):
    def test_sanitize_empty_mesh_guard_raises(self):
        from falco3dgen.utils.aaa_pbr_baker import _sanitize_cumesh_topology

        class _DummyEmptyMesh:
            num_faces = 0

        with self.assertRaises(RuntimeError):
            _sanitize_cumesh_topology(_DummyEmptyMesh())

    def test_remesh_sanitization_and_paperino_fbx_blend_seam_integrity(self):
        if not torch.cuda.is_available():
            self.skipTest("CUDA GPU required for CuMesh remeshing test")

        from falco3dgen.utils.rig_and_animate import find_blender_executable, run_rig_and_animate

        blender_exe = find_blender_executable()
        if not blender_exe:
            self.skipTest("Blender executable not installed")

        paperino_stats = _remesh_and_sanitize_fixture(
            os.path.join(REPO_ROOT, "tests", "fixtures", "real_fixture_paperino.glb")
        )
        animal_stats = _remesh_and_sanitize_fixture(
            os.path.join(REPO_ROOT, "tests", "fixtures", "real_fixture_animal.glb")
        )

        for name, st in (("paperino", paperino_stats), ("animal", animal_stats)):
            self.assertEqual(st["nm_edges"], 0, f"{name} still has non-manifold edges")
            self.assertEqual(st["dup_faces"], 0, f"{name} still has duplicate faces")
            self.assertEqual(st["zero_area"], 0, f"{name} has zero-area sliver faces")
            self.assertEqual(st["uv_nan"], 0, f"{name} has NaN UVs")
            self.assertEqual(st["uv_oob"], 0, f"{name} has OOB UVs")

        # Export sanitized Paperino mesh (with Y-up glTF convention and valid 512px PBR textures)
        # and verify .blend + re-imported .fbx normals, tangents, and coincident-seam skinning in Blender.
        tmp_root = tempfile.mkdtemp(prefix="f1_paperino_seam_", dir=os.path.join(REPO_ROOT, "tmp"))
        try:
            v_np = paperino_stats["verts_np"].copy()
            n_np = paperino_stats["normals_np"].copy()
            uv_np = paperino_stats["uvs_np"].copy()
            f_np = paperino_stats["faces_np"].copy()

            # Convert Z-up Blender-like coords to glTF Y-up convention just like to_glb_aaa
            v_np[:, 1], v_np[:, 2] = v_np[:, 2].copy(), -v_np[:, 1].copy()
            n_np[:, 1], n_np[:, 2] = n_np[:, 2].copy(), -n_np[:, 1].copy()
            uv_np[:, 1] = 1.0 - uv_np[:, 1]

            sz = 512
            alb = np.full((sz, sz, 4), [190, 175, 155, 255], dtype=np.uint8)
            orm = np.full((sz, sz, 3), [220, 140, 20], dtype=np.uint8)
            nrm = np.full((sz, sz, 3), [128, 128, 255], dtype=np.uint8)
            ao = np.full((sz, sz, 3), [220, 220, 220], dtype=np.uint8)
            mat = trimesh.visual.material.PBRMaterial(
                name="Material_0",
                baseColorTexture=Image.fromarray(alb, mode="RGBA"),
                baseColorFactor=np.array([255, 255, 255, 255], dtype=np.uint8),
                metallicRoughnessTexture=Image.fromarray(orm, mode="RGB"),
                metallicFactor=1.0,
                roughnessFactor=1.0,
                normalTexture=Image.fromarray(nrm, mode="RGB"),
                occlusionTexture=Image.fromarray(ao, mode="RGB"),
                alphaMode="OPAQUE",
            )
            glb_mesh = trimesh.Trimesh(
                vertices=v_np,
                faces=f_np,
                vertex_normals=n_np,
                process=False,
                visual=trimesh.visual.TextureVisuals(uv=uv_np, material=mat),
            )
            src_glb = os.path.join(tmp_root, "paperino_f1_sanitized.glb")
            glb_mesh.export(src_glb, extension_webp=False)

            rig_out = os.path.join(tmp_root, "rig_out")
            res = run_rig_and_animate(
                input_glb=src_glb,
                output_dir=rig_out,
                exports_dir=None,
                prefix="f1_paperino",
                rig_type="humanoid",
                animation="walk",
            )
            self.assertTrue(os.path.isfile(res["blender_blend"]))
            self.assertTrue(os.path.isfile(res["unity_fbx"]))

            verify_script = os.path.join(tmp_root, "verify_f1_blender.py")
            with open(verify_script, "w", encoding="utf-8") as vf:
                vf.write(
                    f"""
import json, math, bpy, numpy as np
from scipy.spatial import cKDTree

def check_mesh_normals_and_tangents(mesh_obj, label):
    me = mesh_obj.data
    me.calc_tangents()
    poly_step = max(1, len(me.polygons) // 800)
    dots = []
    bad_normals = 0
    bad_tangents = 0
    min_tan_len = 999.0
    for pid in range(0, len(me.polygons), poly_step):
        poly = me.polygons[pid]
        fn = poly.normal
        if fn.length < 1e-6 or not all(math.isfinite(x) for x in fn):
            bad_normals += 1
            continue
        for li in poly.loop_indices:
            lp = me.loops[li]
            ln = lp.normal
            tn = lp.tangent
            if ln.length < 1e-6 or not all(math.isfinite(x) for x in ln):
                bad_normals += 1
            else:
                dots.append(float(fn.normalized().dot(ln.normalized())))
            tlen = tn.length
            if tlen < 1e-6 or not all(math.isfinite(x) for x in tn):
                bad_tangents += 1
            elif tlen < min_tan_len:
                min_tan_len = tlen
    dots_np = np.array(dots, dtype=np.float64) if dots else np.array([0.0])
    return {{
        "label": label,
        "verts": len(me.vertices),
        "faces": len(me.polygons),
        "bad_normals": bad_normals,
        "bad_tangents": bad_tangents,
        "mean_face_loop_dot": round(float(dots_np.mean()), 5),
        "p01_face_loop_dot": round(float(np.percentile(dots_np, 1)), 5),
        "pct_neg_face_loop_dot": round(float((dots_np < 0.0).mean() * 100.0), 4),
        "min_tangent_len": round(float(min_tan_len if min_tan_len < 900 else 0.0), 5),
    }}

# 1. Inspect .blend
bpy.ops.wm.open_mainfile(filepath={json.dumps(res["blender_blend"])})
blend_mesh = next(o for o in bpy.data.objects if o.type == "MESH")
blend_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bones_count = len(blend_arm.data.bones)
blend_stats = check_mesh_normals_and_tangents(blend_mesh, "blend")

# Skinning checks on .blend + coincident boundary seam weight consistency
me = blend_mesh.data
vgroups = {{vg.index: vg.name for vg in blend_mesh.vertex_groups}}
unweighted = 0
excess_inf = 0
bad_norm = 0
coords = np.array([[v.co.x, v.co.y, v.co.z] for v in me.vertices], dtype=np.float64)
weight_vecs = {{}}
all_names = sorted(vgroups.values())
name_to_col = {{n: i for i, n in enumerate(all_names)}}
w_mat = np.zeros((len(me.vertices), max(len(all_names), 1)), dtype=np.float64)

for vi, v in enumerate(me.vertices):
    gs = [(g.group, g.weight) for g in v.groups if g.weight >= 0.01]
    if not gs:
        unweighted += 1
        continue
    if len(gs) > 4:
        excess_inf += 1
    tot = sum(w for _, w in gs)
    if abs(tot - 1.0) > 0.02:
        bad_norm += 1
    for gi, w in gs:
        bn = vgroups.get(gi)
        if bn in name_to_col:
            w_mat[vi, name_to_col[bn]] = w

tree = cKDTree(coords)
pairs = tree.query_pairs(r=1e-5)
max_seam_diff = 0.0
for a, b in pairs:
    diff = float(np.abs(w_mat[a] - w_mat[b]).max())
    if diff > max_seam_diff:
        max_seam_diff = diff

# Evaluate deformed walk frame edge stretch vs rest
bpy.context.scene.frame_set(15)
depsgraph = bpy.context.evaluated_depsgraph_get()
eval_obj = blend_mesh.evaluated_get(depsgraph)
eval_me = eval_obj.to_mesh()
def_coords = np.array([[v.co.x, v.co.y, v.co.z] for v in eval_me.vertices], dtype=np.float64)
eval_obj.to_mesh_clear()
max_seam_def_gap = 0.0
for a, b in pairs:
    g = float(np.linalg.norm(def_coords[a] - def_coords[b]))
    if g > max_seam_def_gap:
        max_seam_def_gap = g

edges_arr = np.array([[e.vertices[0], e.vertices[1]] for e in me.edges], dtype=np.int64)
l0 = np.linalg.norm(coords[edges_arr[:, 0]] - coords[edges_arr[:, 1]], axis=1)
l1 = np.linalg.norm(def_coords[edges_arr[:, 0]] - def_coords[edges_arr[:, 1]], axis=1)
valid_e = l0 > 1e-4
ratios = (l1[valid_e] / l0[valid_e]) if np.any(valid_e) else np.array([1.0])
max_edge_stretch = float(ratios.max())
p999_edge_stretch = float(np.percentile(ratios, 99.9))
p99_edge_stretch = float(np.percentile(ratios, 99.0))

# 2. Re-import exported _unity.fbx and inspect normals/tangents
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath={json.dumps(res["unity_fbx"])})
fbx_mesh = next(o for o in bpy.data.objects if o.type == "MESH")
fbx_stats = check_mesh_normals_and_tangents(fbx_mesh, "fbx")

print("F1_BLENDER_VERIFY:" + json.dumps({{
    "blend": blend_stats,
    "fbx": fbx_stats,
    "bones": bones_count,
    "unweighted": unweighted,
    "excess_inf": excess_inf,
    "bad_norm": bad_norm,
    "coincident_seam_pairs": len(pairs),
    "max_seam_weight_diff": round(max_seam_diff, 8),
    "max_seam_deformed_gap_m": round(max_seam_def_gap, 8),
    "p99_edge_stretch": round(p99_edge_stretch, 4),
    "p999_edge_stretch": round(p999_edge_stretch, 4),
    "max_edge_stretch": round(max_edge_stretch, 4),
}}))
"""
                )
            proc = subprocess.run(
                [blender_exe, "--background", "--python", verify_script],
                capture_output=True,
                text=True,
                check=True,
            )
            marker = next((ln for ln in proc.stdout.splitlines() if ln.startswith("F1_BLENDER_VERIFY:")), None)
            self.assertIsNotNone(marker, f"Missing F1_BLENDER_VERIFY in:\n{proc.stdout}\n{proc.stderr}")
            vdata = json.loads(marker.split("F1_BLENDER_VERIFY:", 1)[1])

            print("\n=== F1 PAPERINO SEAM & FBX/BLEND VERIFICATION ===")
            print("  Paperino sanitized:", paperino_stats["verts_np"].shape[0], "uv_verts,", paperino_stats["bnd_edges"], "bnd_edges,", paperino_stats["nm_edges"], "nm_edges,", paperino_stats["dup_faces"], "dup_faces,", paperino_stats["zero_area"], "zero_area")
            print("  Animal   sanitized:", animal_stats["verts_np"].shape[0], "uv_verts,", animal_stats["bnd_edges"], "bnd_edges,", animal_stats["nm_edges"], "nm_edges,", animal_stats["dup_faces"], "dup_faces,", animal_stats["zero_area"], "zero_area")
            print("  Blender & FBX metrics:", json.dumps(vdata))

            self.assertEqual(vdata["blend"]["bad_normals"], 0)
            self.assertEqual(vdata["blend"]["bad_tangents"], 0)
            self.assertGreater(vdata["blend"]["mean_face_loop_dot"], 0.90)
            self.assertLess(vdata["blend"]["pct_neg_face_loop_dot"], 2.0)
            self.assertGreater(vdata["blend"]["min_tangent_len"], 0.99)
            self.assertEqual(vdata["fbx"]["bad_normals"], 0)
            self.assertEqual(vdata["fbx"]["bad_tangents"], 0)
            self.assertGreater(vdata["fbx"]["mean_face_loop_dot"], 0.90)
            self.assertLess(vdata["fbx"]["pct_neg_face_loop_dot"], 2.0)
            self.assertGreater(vdata["fbx"]["min_tangent_len"], 0.99)
            self.assertEqual(vdata["unweighted"], 0)
            self.assertEqual(vdata["excess_inf"], 0)
            self.assertEqual(vdata["bad_norm"], 0)
            self.assertLess(vdata["max_seam_weight_diff"], 1e-4)
            self.assertLess(vdata["max_seam_deformed_gap_m"], 1e-4)
            self.assertLess(vdata["p99_edge_stretch"], 2.2)
            self.assertLess(vdata["p999_edge_stretch"], 4.5)
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
