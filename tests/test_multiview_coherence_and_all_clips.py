import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
import numpy as np
from PIL import Image
import torch
import torch.nn.functional as F

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from falco3dgen.trainers.flow_matching.mixins.image_conditioned_proj import (
    ProjGridMV,
    compute_relative_calc_mat,
    project_points_to_image_batch,
)


def _build_c2w(azimuth_deg: float, elevation_deg: float = 0.0, distance: float = 3.0) -> np.ndarray:
    azim = math.radians(azimuth_deg)
    elev = math.radians(elevation_deg)
    x = distance * math.sin(azim) * math.cos(elev)
    y = -distance * math.cos(azim) * math.cos(elev)
    z = distance * math.sin(elev)
    pos = np.array([x, y, z], dtype=np.float32)
    forward = -pos / (np.linalg.norm(pos) + 1e-8)
    z_cam = -forward
    up_world = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    x_cam = np.cross(forward, up_world)
    x_cam /= np.linalg.norm(x_cam) + 1e-8
    y_cam = np.cross(z_cam, x_cam)
    y_cam /= np.linalg.norm(y_cam) + 1e-8
    c2w = np.eye(4, dtype=np.float32)
    c2w[:3, 0] = x_cam
    c2w[:3, 1] = y_cam
    c2w[:3, 2] = z_cam
    c2w[:3, 3] = pos
    return c2w


class TestMultiViewCoherenceAndAllClips(unittest.TestCase):
    def test_left_and_right_side_azimuth_projection_direction(self):
        """
        Front is at (0, -d, 0) looking +Y, so character nose is toward -Y and backpack toward +Y.
        Left Side View has face on the LEFT of image (x_ndc < 0) and back on RIGHT (x_ndc > 0),
        which MUST correspond to azimuth=90 (+X camera), while Right Side View corresponds to azimuth=270 (-X).
        """
        dist = 3.5
        fov = torch.tensor([0.35], dtype=torch.float32)
        pts = torch.tensor([[[0.0, -0.25, 0.25], [0.0, +0.25, 0.25]]], dtype=torch.float32)  # [nose, backpack]

        c2w_left_90 = torch.tensor(_build_c2w(90.0, 0.0, dist))[None]
        pts2d_left, _, mask_left = project_points_to_image_batch(pts, c2w_left_90, fov, resolution=512)
        self.assertTrue(bool(mask_left.all()))
        # Nose (y=-0.25) MUST project to the LEFT of backpack (y=+0.25) in Left Side View!
        self.assertLess(float(pts2d_left[0, 0, 0]), float(pts2d_left[0, 1, 0]))

        c2w_right_270 = torch.tensor(_build_c2w(270.0, 0.0, dist))[None]
        pts2d_right, _, mask_right = project_points_to_image_batch(pts, c2w_right_270, fov, resolution=512)
        self.assertTrue(bool(mask_right.all()))
        # Nose (y=-0.25) MUST project to the RIGHT of backpack (y=+0.25) in Right Side View!
        self.assertGreater(float(pts2d_right[0, 0, 0]), float(pts2d_right[0, 1, 0]))

    def test_hemisphere_visibility_weights_prevent_front_back_bleed(self):
        grid = ProjGridMV(grid_resolution=16, image_resolution=512)
        c0 = _build_c2w(0.0, 0.0, 3.0)
        c1 = _build_c2w(90.0, 0.0, 3.0)
        c2 = _build_c2w(180.0, 0.0, 3.0)
        tm = torch.tensor(np.stack([c0, c1, c2], axis=0), dtype=torch.float32)[None]  # [1, 3, 4, 4]
        dists = torch.full((1, 3), 3.0, dtype=torch.float32)
        fovs = torch.full((1, 3), 0.35, dtype=torch.float32)
        scale = torch.tensor([1.0], dtype=torch.float32)
        calc_mat = compute_relative_calc_mat(tm, dists, grid.front_view_transform_matrix)

        # Sample points in calc_mat space: Front (-Y in Blender Z-up), Left (+X), Back (+Y)
        pts = grid.grid_points / 2.0
        idx_front = int(torch.argmin((pts[:, 0] ** 2) + (pts[:, 1] + 0.45) ** 2 + (pts[:, 2] ** 2)))
        idx_left = int(torch.argmin((pts[:, 0] - 0.45) ** 2 + (pts[:, 1] ** 2) + (pts[:, 2] ** 2)))
        idx_back = int(torch.argmin((pts[:, 0] ** 2) + (pts[:, 1] - 0.45) ** 2 + (pts[:, 2] ** 2)))

        scores = []
        for v in range(3):
            sv = grid.compute_visibility_score(fovs[:, v], dists[:, v], scale, calc_mat[:, v], batch_size=1)
            scores.append(sv)
        w = torch.softmax(torch.stack(scores, dim=1) * 4.0, dim=1)[0]  # [3, K]

        # Front voxel dominated by view 0, Left voxel by view 1, Back voxel by view 2
        self.assertGreater(float(w[0, idx_front]), 0.65)
        self.assertGreater(float(w[1, idx_left]), 0.65)
        self.assertGreater(float(w[2, idx_back]), 0.65)
        # Sums to 1
        self.assertTrue(torch.allclose(w.sum(dim=0), torch.ones_like(w[0]), atol=1e-5))

    def test_mv_default_fusion_and_pipeline_mv_config(self):
        import inspect
        from huggingface_hub import hf_hub_download
        from falco3dgen.trainers.flow_matching.mixins.image_conditioned_proj import DinoV3ProjMultiViewFeatureExtractor

        sig = inspect.signature(DinoV3ProjMultiViewFeatureExtractor.__init__)
        self.assertEqual(float(sig.parameters["visibility_beta"].default), 0.0)
        self.assertEqual(sig.parameters["multiview_fusion"].default, "average")

        cfg_file = hf_hub_download("TencentARC/Pixal3D", "pipeline_mv.json", local_files_only=False)
        with open(cfg_file, "r", encoding="utf-8") as f:
            models_map = json.load(f).get("args", {}).get("models", {})
        for k in (
            "sparse_structure_flow_model",
            "shape_slat_flow_model_512",
            "shape_slat_flow_model_1024",
            "tex_slat_flow_model_1024",
        ):
            self.assertIn("_mv", models_map.get(k, ""))

    def test_crotch_estimator_ignores_ankle_debris_and_stays_physiological(self):
        import trimesh
        from falco3dgen.rigging.joint_estimator import JointEstimator
        from falco3dgen.rigging.config import RiggingV2Config

        # Build humanoid with a stray thin bar connecting ankles at z=0.18*1.8=0.324
        parts = [
            trimesh.creation.capsule(height=0.55, radius=0.14).apply_translation([0.0, 0.0, 1.15]),
            trimesh.creation.icosphere(subdivisions=2, radius=0.11).apply_translation([0.0, 0.0, 1.64]),
            trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([0.12, 0.0, 0.45]),
            trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([-0.12, 0.0, 0.45]),
            # Stray bridge near ankles (z=0.32) that previously trapped _find_crotch_z
            trimesh.creation.box(extents=[0.26, 0.015, 0.02]).apply_translation([0.0, 0.0, 0.32]),
        ]
        m = trimesh.util.concatenate(parts)
        est = JointEstimator(RiggingV2Config())
        crotch_z = est._find_crotch_z(m, float(m.bounds[0][2]), float(m.bounds[1][2] - m.bounds[0][2]), 0.0, 0.0)
        h = float(m.bounds[1][2] - m.bounds[0][2])
        rel_crotch = (crotch_z - float(m.bounds[0][2])) / h
        self.assertGreaterEqual(rel_crotch, 0.40)
        self.assertLessEqual(rel_crotch, 0.56)

    def test_face_bones_always_point_anterior_after_180_flip(self):
        from falco3dgen.utils.rig_and_animate import find_blender_executable
        import trimesh

        blender_bin = find_blender_executable()
        if not blender_bin:
            self.skipTest("Blender not available")

        with tempfile.TemporaryDirectory() as td:
            # Build humanoid facing +Y (nose + eyes shifted +Y in Z-up, rotated -pi/2 around X for GLB)
            parts = [
                trimesh.creation.capsule(height=0.55, radius=0.14).apply_translation([0.0, 0.0, 1.15]),
                trimesh.creation.icosphere(subdivisions=2, radius=0.11).apply_translation([0.0, +0.02, 1.64]),
                trimesh.creation.icosphere(subdivisions=1, radius=0.04).apply_translation([0.0, +0.13, 1.65]),  # nose +Y
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([-0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([0.12, 0.0, 0.45]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([-0.12, 0.0, 0.45]),
            ]
            m = trimesh.util.concatenate(parts)
            m.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
            in_glb = os.path.join(td, "plus_y_humanoid.glb")
            m.export(in_glb)
            out_dir = os.path.join(td, "out")
            pipeline_script = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "falco3dgen", "utils", "blender_rig_pipeline.py")
            )
            p = subprocess.run(
                [
                    blender_bin, "--background", "--factory-startup", "--python-exit-code", "1",
                    "--python", pipeline_script, "--",
                    "--input_glb", in_glb, "--output_dir", out_dir, "--prefix", "flipface",
                    "--rig_type", "humanoid", "--animation", "none", "--include_face_rig",
                ],
                capture_output=True, text=True, timeout=180,
            )
            self.assertEqual(p.returncode, 0, p.stderr[-1000:])
            blend_file = os.path.join(out_dir, "flipface_blender.blend")
            check_py = f"""
import bpy, json
bpy.ops.wm.open_mainfile(filepath={blend_file!r})
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
res = {{bn: [arm.data.bones[bn].head_local.y, arm.data.bones[bn].tail_local.y] for bn in ('Jaw', 'LeftEye', 'RightEye')}}
print('FACE_Y:' + json.dumps(res))
"""
            p2 = subprocess.run(
                [blender_bin, "--background", "--factory-startup", "--python-expr", check_py],
                capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr[-1000:])
            line = [ln for ln in p2.stdout.splitlines() if ln.startswith("FACE_Y:")][0]
            face_y = json.loads(line.split("FACE_Y:", 1)[1])
            for bn, (hy, ty) in face_y.items():
                self.assertLess(ty, hy, f"{bn} must point toward anterior -Y after normalization, got {hy} -> {ty}")

    def test_clean_alpha_drops_specks_and_joint_height_alignment(self):
        from scipy.ndimage import label
        import app

        # Synthetic alpha with ruler ticks on the left edge + main centered body + stray dot
        def make_view(w, h, fg_x0, fg_x1, fg_y0, fg_y1):
            rgba = np.zeros((h, w, 4), dtype=np.uint8)
            rgba[fg_y0:fg_y1, fg_x0:fg_x1, :3] = [180, 110, 80]
            rgba[fg_y0:fg_y1, fg_x0:fg_x1, 3] = 255
            # Tiny speck (e.g. ruler tick / dot)
            rgba[10:15, 10:14, :3] = [255, 40, 40]
            rgba[10:15, 10:14, 3] = 255
            return Image.fromarray(rgba, mode="RGBA")

        front_im = make_view(502, 272, 111, 365, 14, 253)   # wide T-pose (w=254, h=239)
        left_im = make_view(501, 264, 141, 205, 24, 256)    # narrow profile (w=64, h=232)

        class _DummyPipe:
            low_vram = False
            rembg_model = None

        views = [
            {"image": front_im, "azimuth": 0.0, "elevation": 0.0},
            {"image": left_im, "azimuth": 90.0, "elevation": 0.0},
        ]
        normed = app.normalize_multiview_rgba_views(views, _DummyPipe())
        self.assertEqual(len(normed), 2)

        h_fracs = []
        for im in normed:
            self.assertEqual(im.width, im.height)
            a = np.array(im)[:, :, 3]
            labeled, ncomp = label(a > 128)
            # Stray ruler speck must have been dropped -> only 1 connected subject
            self.assertEqual(ncomp, 1)
            ys, _ = np.where(a > 180)
            h_fracs.append((ys.max() - ys.min()) / float(im.height))

        # Front & Left vertical height fractions must match tightly (< 2% diff instead of > 6% T-pose mismatch!)
        self.assertLess(abs(h_fracs[0] - h_fracs[1]), 0.02)

    def test_all_standard_exports_all_8_clips_even_with_procedural_fallback(self):
        from falco3dgen.utils.rig_and_animate import find_blender_executable
        import trimesh

        blender_bin = find_blender_executable()
        if not blender_bin:
            self.skipTest("Blender not available")

        with tempfile.TemporaryDirectory() as td:
            parts = [
                trimesh.creation.capsule(height=0.55, radius=0.14).apply_translation([0.0, 0.0, 1.15]),
                trimesh.creation.icosphere(subdivisions=2, radius=0.11).apply_translation([0.0, 0.0, 1.64]),
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([-0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([0.12, 0.0, 0.45]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([-0.12, 0.0, 0.45]),
            ]
            m = trimesh.util.concatenate(parts)
            m.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
            in_glb = os.path.join(td, "humanoid.glb")
            m.export(in_glb)
            out_dir = os.path.join(td, "out")
            pipeline_script = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "falco3dgen", "utils", "blender_rig_pipeline.py")
            )
            p = subprocess.run(
                [
                    blender_bin, "--background", "--factory-startup", "--python-exit-code", "1",
                    "--python", pipeline_script, "--",
                    "--input_glb", in_glb, "--output_dir", out_dir, "--prefix", "proc8",
                    "--rig_type", "humanoid", "--animation", "all_standard", "--use_procedural_fallback",
                ],
                capture_output=True, text=True, timeout=180,
            )
            self.assertEqual(p.returncode, 0, p.stderr[-1000:])
            with open(os.path.join(out_dir, "proc8_manifest.json"), "r", encoding="utf-8") as f:
                man = json.load(f)
            self.assertEqual(len(man["clips_baked"]), 8)

            check_py = f"""
import bpy, json
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath={os.path.join(out_dir, 'proc8_unity.fbx')!r})
fbx_actions = [a.name for a in bpy.data.actions]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath={os.path.join(out_dir, 'proc8_animated.glb')!r})
glb_actions = [a.name for a in bpy.data.actions]
print("CLIP_COUNTS:" + json.dumps({{"fbx": len(fbx_actions), "glb": len(glb_actions)}}))
"""
            p2 = subprocess.run(
                [blender_bin, "--background", "--factory-startup", "--python-expr", check_py],
                capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr[-1000:])
            line = [ln for ln in p2.stdout.splitlines() if ln.startswith("CLIP_COUNTS:")][0]
            counts = json.loads(line.split("CLIP_COUNTS:", 1)[1])
            self.assertEqual(counts["fbx"], 8)
            self.assertEqual(counts["glb"], 8)


if __name__ == "__main__":
    unittest.main()
