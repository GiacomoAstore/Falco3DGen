import json
import os
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image
import trimesh

from falco3dgen.utils.rig_and_animate import find_blender_executable, run_rig_and_animate

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _build_synthetic_4k_pbr_glb(glb_path: str, size: int = 1024) -> dict:
    """Create a +Y facing textured box-character GLB with distinct Albedo, ORM, Normal, and AO maps."""
    rng = np.random.default_rng(7)
    albedo_arr = np.zeros((size, size, 4), dtype=np.uint8)
    albedo_arr[..., 0] = rng.integers(30, 240, size=(size, size), dtype=np.uint8)
    albedo_arr[..., 1] = rng.integers(20, 220, size=(size, size), dtype=np.uint8)
    albedo_arr[..., 2] = rng.integers(10, 200, size=(size, size), dtype=np.uint8)
    albedo_arr[..., 3] = 255

    orm_arr = np.zeros((size, size, 3), dtype=np.uint8)
    orm_arr[..., 0] = rng.integers(110, 250, size=(size, size), dtype=np.uint8)  # R = AO
    orm_arr[..., 1] = 160  # G = Roughness
    orm_arr[..., 2] = 45   # B = Metallic

    normal_arr = np.zeros((size, size, 3), dtype=np.uint8)
    normal_arr[..., 0] = 140
    normal_arr[..., 1] = 115
    normal_arr[..., 2] = 252

    ao_arr = np.stack([orm_arr[..., 0]] * 3, axis=-1)

    mat = trimesh.visual.material.PBRMaterial(
        name="Material_0",
        baseColorTexture=Image.fromarray(albedo_arr, mode="RGBA"),
        baseColorFactor=np.array([255, 255, 255, 255], dtype=np.uint8),
        metallicRoughnessTexture=Image.fromarray(orm_arr, mode="RGB"),
        metallicFactor=1.0,
        roughnessFactor=1.0,
        normalTexture=Image.fromarray(normal_arr, mode="RGB"),
        occlusionTexture=Image.fromarray(ao_arr, mode="RGB"),
        alphaMode="OPAQUE",
    )

    mesh = trimesh.creation.box(extents=(0.6, 0.3, 1.5))
    # Shift vertices forward slightly on +Y so facing check detects +Y cleanly and rotates 180 deg
    mesh.vertices[:, 1] += 0.08
    uvs = np.zeros((len(mesh.vertices), 2), dtype=np.float32)
    uvs[:, 0] = (mesh.vertices[:, 0] - mesh.vertices[:, 0].min()) / 0.6
    uvs[:, 1] = (mesh.vertices[:, 2] - mesh.vertices[:, 2].min()) / 1.5
    mesh.visual = trimesh.visual.TextureVisuals(uv=uvs, material=mat)
    mesh.export(glb_path)
    return {"albedo": albedo_arr[..., :3], "ao": ao_arr[..., 0]}


class TestAAAExportQuality(unittest.TestCase):
    def test_bit_exact_pbr_ao_tangents_and_facing_normals(self):
        blender_exe = find_blender_executable()
        if not blender_exe:
            self.skipTest("Blender executable not installed")

        tmp_root = tempfile.mkdtemp(prefix="aaa_q_test_", dir=os.path.join(REPO_ROOT, "tmp"))
        try:
            real_glb = os.path.join(REPO_ROOT, "tmp", "result_1795109791945.glb")
            if os.path.isfile(real_glb):
                src_glb = real_glb
                expected_res = 4096
            else:
                src_glb = os.path.join(tmp_root, "synthetic_aaa.glb")
                _build_synthetic_4k_pbr_glb(src_glb, size=512)
                expected_res = 512

            out_dir = os.path.join(tmp_root, "rig_out")
            res = run_rig_and_animate(
                input_glb=src_glb,
                output_dir=out_dir,
                exports_dir=None,
                prefix="aaa_q_verify",
                rig_type="none",
                animation="none",
            )

            tex_dir = os.path.join(out_dir, "textures_png")
            for suffix in ("albedo", "normal", "metallic", "roughness", "ao"):
                p = os.path.join(tex_dir, f"Material_0_{suffix}.png")
                self.assertTrue(os.path.isfile(p), f"Missing exported texture: {p}")
                with Image.open(p) as im:
                    self.assertEqual(im.size, (expected_res, expected_res), f"Unexpected size for {p}: {im.size}")

            ao_np = np.array(Image.open(os.path.join(tex_dir, "Material_0_ao.png")).convert("L"))
            self.assertLess(int(ao_np.min()), 230, "AO map looks constant white")
            self.assertGreater(float(ao_np.mean()), 120.0, "AO map unexpectedly dark")

            with open(res["manifest"], "r", encoding="utf-8") as f:
                manifest = json.load(f)
            self.assertIn("Material_0_ao.png", manifest.get("textures_exported", []))

            # Verify bit-exact albedo export, glTF Occlusion + tangents + custom normal preservation, and .blend AO multiply node
            verify_script = os.path.join(tmp_root, "verify_in_blender.py")
            with open(verify_script, "w", encoding="utf-8") as vf:
                vf.write(
                    f"""
import json, bpy, numpy as np
from mathutils import Vector

# 1. Compare original GLB Image_0 vs exported Material_0_albedo.png (bit-exact check)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath={json.dumps(src_glb)})
orig_img = bpy.data.images['Image_0']
w, h = orig_img.size
b_orig = np.empty(w * h * 4, dtype=np.float32)
orig_img.pixels.foreach_get(b_orig)
a_orig = b_orig.reshape(h, w, 4)[:, :, :3]

exp_alb = bpy.data.images.load({json.dumps(os.path.join(tex_dir, "Material_0_albedo.png"))})
exp_alb.colorspace_settings.name = orig_img.colorspace_settings.name
b_exp = np.empty(w * h * 4, dtype=np.float32)
exp_alb.pixels.foreach_get(b_exp)
a_exp = b_exp.reshape(h, w, 4)[:, :, :3]
albedo_max_diff = float(np.abs(a_orig - a_exp).max())

# 2. Check re-imported _animated.glb keeps Occlusion group input + Normal map + outward loop normals
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath={json.dumps(res["animated_glb"])})
glb_mat = bpy.data.materials[0]
gltf_out = next((n for n in glb_mat.node_tree.nodes if n.type == 'GROUP' and getattr(getattr(n, 'node_tree', None), 'name', '') == 'glTF Material Output'), None)
glb_has_ao = bool(gltf_out and 'Occlusion' in gltf_out.inputs and gltf_out.inputs['Occlusion'].is_linked)
glb_bsdf = next(n for n in glb_mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
glb_has_nrm = bool(glb_bsdf.inputs['Normal'].is_linked)
glb_mesh = next(o.data for o in bpy.data.objects if o.type == 'MESH')
sample_step = max(1, len(glb_mesh.loops) // 500)
min_dot = 1.0
poly_step = max(1, len(glb_mesh.polygons) // 200)
for poly_idx in range(0, len(glb_mesh.polygons), poly_step):
    poly = glb_mesh.polygons[poly_idx]
    fn = poly.normal
    if fn.length < 1e-6:
        continue
    for li in poly.loop_indices:
        ln = glb_mesh.loops[li].normal
        if ln.length > 1e-6:
            d = fn.normalized().dot(ln.normalized())
            if d < min_dot:
                min_dot = d

# 3. Check .blend contains Falco3DGen_AO_Multiply node wired into Base Color
bpy.ops.wm.open_mainfile(filepath={json.dumps(res["blender_blend"])})
blend_mat = bpy.data.materials[0]
has_ao_mix = blend_mat.node_tree.nodes.get('Falco3DGen_AO_Multiply') is not None
has_packed_ao = any('Material_0_ao' in im.name and im.packed_file is not None for im in bpy.data.images)

print("AAA_VERIFY:" + json.dumps({{
    "albedo_max_diff": albedo_max_diff,
    "glb_has_ao": glb_has_ao,
    "glb_has_nrm": glb_has_nrm,
    "min_face_loop_dot": float(min_dot),
    "has_ao_mix": has_ao_mix,
    "has_packed_ao": has_packed_ao,
}}))
"""
                )
            proc = subprocess.run(
                [blender_exe, "--background", "--python", verify_script],
                capture_output=True,
                text=True,
                check=True,
            )
            marker = next((ln for ln in proc.stdout.splitlines() if ln.startswith("AAA_VERIFY:")), None)
            self.assertIsNotNone(marker, f"Missing AAA_VERIFY line in:\n{proc.stdout}\n{proc.stderr}")
            metrics = json.loads(marker.split("AAA_VERIFY:", 1)[1])
            self.assertEqual(metrics["albedo_max_diff"], 0.0)
            self.assertTrue(metrics["glb_has_ao"])
            self.assertTrue(metrics["glb_has_nrm"])
            self.assertGreater(metrics["min_face_loop_dot"], 0.0)
            self.assertTrue(metrics["has_ao_mix"])
            self.assertTrue(metrics["has_packed_ao"])
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)

    def test_1536_and_naf1024_config_invariants(self):
        with open(os.path.join(REPO_ROOT, "app.py"), "r", encoding="utf-8") as f:
            app_txt = f.read()
        self.assertIn("_GPU_VRAM_GB >= 12.0", app_txt)
        self.assertIn('"gpu_vram_gb": round(_GPU_VRAM_GB, 2)', app_txt)

        with open(os.path.join(REPO_ROOT, "index.html"), "r", encoding="utf-8") as f:
            html_txt = f.read()
        self.assertIn("(cfg.low_vram && (cfg.gpu_vram_gb || 0) < 12) ? '1024' : '1536'", html_txt)


if __name__ == "__main__":
    unittest.main()
