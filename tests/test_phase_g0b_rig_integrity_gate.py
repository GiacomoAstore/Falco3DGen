import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from falco3dgen.utils import rig_and_animate as rna


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HOMER_BLEND = os.path.join(
    REPO_ROOT, "exports", "PhaseF_F1_Unity_Humanoid", "blender", "PhaseF_F1_Unity_Humanoid_blender.blend"
)
ROBOT_BLEND = os.path.join(
    REPO_ROOT, "exports", "RobotTurnaround_MV_290096", "blender", "RobotTurnaround_MV_290096_blender.blend"
)
HOMER_PRERIG_GLB = os.path.join(
    REPO_ROOT, "exports", "PhaseF_Tier1", "blender", "PhaseF_Tier1_animated.glb"
)
CANONICAL_TPOSE_GLB = os.path.join(
    REPO_ROOT, "tests", "fixtures", "fixture_canonical_tpose.glb"
)


def _eval_blend_rig_integrity(blend_path: str) -> dict:
    py_expr = (
        "import bpy, json, sys; "
        f"sys.path.insert(0, {REPO_ROOT!r}); "
        "from falco3dgen.utils.blender_rig_pipeline import compute_rig_deformation_integrity; "
        f"bpy.ops.wm.open_mainfile(filepath={blend_path!r}); "
        "arm = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]; "
        "mesh_obj = [o for o in bpy.data.objects if o.type == 'MESH'][0]; "
        "print('RIG_INT_JSON:' + json.dumps(compute_rig_deformation_integrity(mesh_obj, arm, rig_type='humanoid')))"
    )
    proc = subprocess.run(
        ["blender", "--background", "--python-expr", py_expr],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Blender failed: {proc.stdout}\n{proc.stderr}")
    for line in proc.stdout.splitlines():
        if line.startswith("RIG_INT_JSON:"):
            return json.loads(line.split("RIG_INT_JSON:", 1)[1])
    raise RuntimeError(f"Missing RIG_INT_JSON marker in output:\n{proc.stdout}")


class TestPhaseG0bRigIntegrityGate(unittest.TestCase):
    def test_broken_homer_export_fails_hard(self):
        if not os.path.isfile(HOMER_BLEND):
            self.skipTest(f"Missing fixture blend: {HOMER_BLEND}")
        res = _eval_blend_rig_integrity(HOMER_BLEND)
        self.assertFalse(res["passed"])
        self.assertEqual(res["status"], "failed")
        expected_errors = {
            "animated_p99_stretch_explosion",
            "animated_mesh_tearing_gt10x",
            "animated_edges_5x_explosion",
            "head_arm_weight_contamination",
            "collapsed_bilateral_ankles",
            "bilateral_leg_component_split",
            "peripheral_bone_detached_from_mesh",
        }
        self.assertTrue(
            expected_errors.issubset(set(res["errors"])),
            f"Expected errors {expected_errors}, got {res['errors']}",
        )
        m = res["metrics"]
        self.assertGreater(m["p99_stretch"], 5.0)
        self.assertGreater(m["edges_over_10x_count"], 1000)
        self.assertGreater(m["head_arm_bleed_pct"], 10.0)
        self.assertLess(m["ankle_separation_pct"], 2.5)
        self.assertGreater(m["max_leg_component_lr_split_pct"], 30.0)

    def test_clean_armored_knight_passes_rig_integrity(self):
        if not os.path.isfile(ROBOT_BLEND):
            self.skipTest(f"Missing fixture blend: {ROBOT_BLEND}")
        res = _eval_blend_rig_integrity(ROBOT_BLEND)
        self.assertTrue(res["passed"], f"Clean RobotMV failed rig integrity: {res}")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["errors"], [])
        m = res["metrics"]
        self.assertEqual(m["evaluated_action"], "walk_action")
        self.assertLess(m["p99_stretch"], 1.80)
        self.assertEqual(m["edges_over_10x_count"], 0)
        self.assertEqual(m["head_arm_bleed_pct"], 0.0)
        self.assertGreater(m["ankle_separation_pct"], 10.0)
        self.assertEqual(m["max_leg_component_lr_split_pct"], 0.0)

    def test_canonical_tpose_pipeline_emits_passing_rig_integrity(self):
        if not os.path.isfile(CANONICAL_TPOSE_GLB):
            self.skipTest(f"Missing fixture GLB: {CANONICAL_TPOSE_GLB}")
        with tempfile.TemporaryDirectory() as tmp_out:
            res = rna.run_rig_and_animate(
                input_glb=CANONICAL_TPOSE_GLB,
                output_dir=tmp_out,
                exports_dir=None,
                prefix="tpose_g0b_check",
                rig_type="humanoid",
                animation="walk",
            )
            m = res["manifest_data"]
            self.assertIn("rig_integrity", m)
            self.assertTrue(m["rig_integrity"]["passed"], f"Unexpected canonical T-pose failure: {m['rig_integrity']}")
            self.assertTrue(m["quality_gate_passed"])

    def test_force_humanoid_preserves_auto_warnings_and_integrity_failure(self):
        if not os.path.isfile(HOMER_PRERIG_GLB):
            self.skipTest(f"Missing Homer pre-rig GLB: {HOMER_PRERIG_GLB}")

        def _fake_blender_run(cmd, capture_output=True, text=True, timeout=None):
            out_dir = cmd[cmd.index("--output_dir") + 1]
            prefix = cmd[cmd.index("--prefix") + 1]
            for suf in ("_animated.glb", "_unity.fbx", "_blender.blend"):
                with open(os.path.join(out_dir, f"{prefix}{suf}"), "wb") as f:
                    f.write(b"stub")
            manifest_payload = {
                "rig_type": "humanoid",
                "clips_baked": ["walk"],
                "bones": ["Hips"],
                "rig_integrity": {
                    "passed": False,
                    "status": "failed",
                    "errors": ["animated_p99_stretch_explosion"],
                    "warnings": [],
                    "metrics": {"p99_stretch": 7.8},
                },
            }
            with open(os.path.join(out_dir, f"{prefix}_manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest_payload, f)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp_out:
            with mock.patch("falco3dgen.utils.rig_and_animate.subprocess.run", side_effect=_fake_blender_run):
                res = rna.run_rig_and_animate(
                    input_glb=HOMER_PRERIG_GLB,
                    output_dir=tmp_out,
                    exports_dir=None,
                    prefix="forced_homer_check",
                    rig_type="humanoid",
                    animation="walk",
                )
        m = res["manifest_data"]
        self.assertFalse(m["quality_gate_passed"])
        self.assertTrue(m["requires_skeleton_editor"])
        self.assertEqual(m["pose_analysis"]["pose_severity"], "extreme_pose")
        self.assertTrue(m["morphology_detection"]["forced_override"])
        self.assertEqual(m["morphology_detection"]["auto_recommended_rig_type"], "generic")
        self.assertFalse(m["rig_integrity"]["passed"])
        self.assertIn("Controllo integrità rig fallito", m["fallback_reason"])
        self.assertIn("Rig Umanoide forzato", m["fallback_reason"])


if __name__ == "__main__":
    unittest.main()
