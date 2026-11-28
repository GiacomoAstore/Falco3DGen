import json
import os
import subprocess
import sys
import tempfile
import unittest
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from falco3dgen.rigging.skeleton_graph import MECANIM_REQUIRED_BONES, from_humanoid_joints_dict
from falco3dgen.rigging.hand_face_rig import (
    FACIAL_BLENDSHAPE_NAMES,
    MECANIM_FACE_BONES,
    MECANIM_FINGER_NAMES,
    MECANIM_PHALANGES,
    append_humanoid_face_bones,
    append_humanoid_finger_bones,
    append_humanoid_toe_bones,
    compute_facial_blendshape_deltas,
)


class TestPhaseEHandsFaceBlendshapes(unittest.TestCase):
    def _sample_humanoid_graph(self):
        joints = {
            "Hips": [0.0, 0.0, 0.90],
            "Spine": [0.0, 0.0, 1.02],
            "Chest": [0.0, 0.0, 1.22],
            "Neck": [0.0, 0.0, 1.44],
            "Head": [0.0, 0.0, 1.54],
            "LeftShoulder": [0.08, 0.0, 1.38],
            "LeftUpperArm": [0.22, 0.0, 1.38],
            "LeftLowerArm": [0.46, 0.0, 1.18],
            "LeftHand": [0.68, 0.0, 0.98],
            "RightShoulder": [-0.08, 0.0, 1.38],
            "RightUpperArm": [-0.22, 0.0, 1.38],
            "RightLowerArm": [-0.46, 0.0, 1.18],
            "RightHand": [-0.68, 0.0, 0.98],
            "LeftUpperLeg": [0.14, 0.0, 0.88],
            "LeftLowerLeg": [0.14, 0.0, 0.48],
            "LeftFoot": [0.14, 0.0, 0.10],
            "RightUpperLeg": [-0.14, 0.0, 0.88],
            "RightLowerLeg": [-0.14, 0.0, 0.48],
            "RightFoot": [-0.14, 0.0, 0.10],
        }
        return from_humanoid_joints_dict(
            joints,
            height=1.80,
            bounds=([-0.75, -0.20, 0.0], [0.75, 0.20, 1.80]),
            facing_axis="-Y",
        )

    def test_append_30_finger_bones_and_3_face_bones(self):
        g = self._sample_humanoid_graph()
        g = append_humanoid_finger_bones(g)
        g = append_humanoid_face_bones(g)

        names = {b.name for b in g.bones}
        self.assertEqual(len(g.bones), len(MECANIM_REQUIRED_BONES) + 30 + 3)
        self.assertTrue(set(MECANIM_REQUIRED_BONES).issubset(names))
        self.assertTrue(set(MECANIM_FACE_BONES).issubset(names))

        for side in ("Left", "Right"):
            for f_name in MECANIM_FINGER_NAMES:
                for p_name in MECANIM_PHALANGES:
                    bn = f"{side}{f_name}{p_name}"
                    self.assertIn(bn, names)

        by_name = {b.name: b for b in g.bones}
        for b in g.bones:
            seg_len = np.linalg.norm(np.array(b.tail) - np.array(b.head))
            self.assertGreater(seg_len, 1e-4, f"Zero-length bone: {b.name}")
            if b.parent is not None:
                self.assertIn(b.parent, names)
            self.assertTrue(np.all(np.isfinite(b.head)))
            self.assertTrue(np.all(np.isfinite(b.tail)))

        self.assertEqual(by_name["Jaw"].parent, "Head")
        self.assertEqual(by_name["LeftEye"].parent, "Head")
        self.assertEqual(by_name["RightEye"].parent, "Head")
        self.assertEqual(by_name["LeftThumbProximal"].parent, "LeftHand")
        self.assertEqual(by_name["LeftThumbIntermediate"].parent, "LeftThumbProximal")
        self.assertEqual(by_name["LeftThumbDistal"].parent, "LeftThumbIntermediate")

    def test_facial_blendshape_deltas_localized_and_finite(self):
        # Grid covering face (+front -Y), back of head (+Y), and torso (low Z)
        pts = np.array(
            [
                [0.038, -0.085, 1.662],   # Left eye area
                [-0.038, -0.085, 1.662],  # Right eye area
                [0.0, -0.090, 1.565],     # Jaw / chin area
                [0.032, -0.090, 1.587],   # Left mouth corner
                [-0.032, -0.090, 1.587],  # Right mouth corner
                [0.0, +0.090, 1.640],     # Back of head (must stay 0)
                [0.0, -0.100, 0.900],     # Hips (must stay 0)
            ],
            dtype=np.float64,
        )
        deltas = compute_facial_blendshape_deltas(
            pts, head_pos=[0.0, 0.0, 1.54], height=1.80, facing_axis="-Y"
        )
        self.assertEqual(set(deltas.keys()), set(FACIAL_BLENDSHAPE_NAMES))
        for k, d in deltas.items():
            self.assertEqual(d.shape, pts.shape)
            self.assertTrue(np.all(np.isfinite(d)), f"Non-finite delta in {k}")
            # Back of head and hips must remain untouched
            self.assertAlmostEqual(float(np.linalg.norm(d[5])), 0.0, places=7)
            self.assertAlmostEqual(float(np.linalg.norm(d[6])), 0.0, places=7)
            self.assertGreater(float(np.max(np.linalg.norm(d[:5], axis=1))), 1e-4)

    def test_blender_pipeline_non_destructive_fingers_face_fbx(self):
        from falco3dgen.utils.rig_and_animate import find_blender_executable

        blender_bin = find_blender_executable()
        if not blender_bin:
            self.skipTest("Blender executable not available in environment")

        import trimesh

        with tempfile.TemporaryDirectory() as tmpdir:
            # Build a lightweight watertight humanoid capsule assembly (torso + head + 2 arms + 2 legs)
            parts = [
                trimesh.creation.capsule(height=0.55, radius=0.14).apply_translation([0.0, 0.0, 1.15]),
                trimesh.creation.icosphere(subdivisions=3, radius=0.11).apply_translation([0.0, 0.0, 1.64]),
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.55, radius=0.05).apply_transform(
                    trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0])
                ).apply_translation([-0.42, 0.0, 1.32]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([0.12, 0.0, 0.45]),
                trimesh.creation.capsule(height=0.72, radius=0.07).apply_translation([-0.12, 0.0, 0.45]),
            ]
            combined = trimesh.util.concatenate(parts)
            # Rotate Z-up -> Y-up for GLB convention
            rot_z_to_y = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])
            combined.apply_transform(rot_z_to_y)
            in_glb = os.path.join(tmpdir, "humanoid_fixture.glb")
            combined.export(in_glb)
            expected_verts = len(combined.vertices)

            out_dir = os.path.join(tmpdir, "out")
            pipeline_script = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "falco3dgen", "utils", "blender_rig_pipeline.py")
            )
            cmd = [
                blender_bin,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                pipeline_script,
                "--",
                "--input_glb",
                in_glb,
                "--output_dir",
                out_dir,
                "--prefix",
                "phase_e_unit",
                "--rig_type",
                "humanoid",
                "--animation",
                "walk",
                "--include_fingers",
                "--include_face_rig",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, f"Blender failed:\n{proc.stderr[-1500:]}")

            manifest_path = os.path.join(out_dir, "phase_e_unit_manifest.json")
            fbx_path = os.path.join(out_dir, "phase_e_unit_unity.fbx")
            self.assertTrue(os.path.isfile(manifest_path))
            self.assertTrue(os.path.isfile(fbx_path))

            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            self.assertEqual(manifest["vertex_count"], expected_verts)
            self.assertEqual(manifest["weighted_vertices"], expected_verts)
            self.assertEqual(len(manifest["finger_bones"]), 30)
            self.assertEqual(len(manifest["face_bones"]), 3)
            self.assertEqual(set(manifest["blendshapes"]), set(FACIAL_BLENDSHAPE_NAMES))
            self.assertGreaterEqual(len(manifest["bones"]), 52)

            with open(fbx_path, "rb") as f:
                fbx_raw = f.read()
            self.assertIn(b"BlendShape", fbx_raw)
            self.assertIn(b"JawOpen", fbx_raw)
            self.assertIn(b"LeftThumbProximal", fbx_raw)
            self.assertIn(b"Jaw", fbx_raw)

    def test_append_humanoid_toe_bones(self):
        graph = self._sample_humanoid_graph()
        orig_count = len(graph.bones)
        self.assertEqual(orig_count, 19)

        augmented = append_humanoid_toe_bones(graph)
        self.assertEqual(len(augmented.bones), 21)

        names = {b.name for b in augmented.bones}
        self.assertIn("LeftToes", names)
        self.assertIn("RightToes", names)

        by_name = {b.name: b for b in augmented.bones}
        self.assertEqual(by_name["LeftToes"].parent, "LeftFoot")
        self.assertEqual(by_name["RightToes"].parent, "RightFoot")
        self.assertEqual(by_name["LeftToes"].role, "toes")
        self.assertEqual(by_name["RightToes"].role, "toes")

        # Check coordinates finite
        for bname in ("LeftToes", "RightToes"):
            b = by_name[bname]
            self.assertTrue(all(np.isfinite(b.head)))
            self.assertTrue(all(np.isfinite(b.tail)))

        # Calling again must not duplicate bones
        re_augmented = append_humanoid_toe_bones(augmented)
        self.assertEqual(len(re_augmented.bones), 21)


if __name__ == "__main__":
    unittest.main()
