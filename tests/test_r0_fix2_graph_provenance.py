"""Regression and API contract tests for R0 Fix-2 (SkeletonGraph provenance & stale state guard)."""

import os
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import SkeletonGraph, propose_skeleton_for_mesh
from falco3dgen.utils.rig_and_animate import run_rig_and_animate

FIXTURES = os.path.join(REPO_ROOT, "tests", "fixtures")


class TestR0Fix2GraphProvenance(unittest.TestCase):
    def test_provenance_transitions_auto_to_edited_and_undo_restores(self):
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        prop = propose_skeleton_for_mesh(dog, template_type="quadruped")
        raw_g = prop["joints_graph"]
        self.assertIn("provenance", raw_g)
        self.assertEqual(raw_g["provenance"]["origin"], "auto")
        self.assertEqual(raw_g["provenance"]["template"], "quadruped")
        self.assertEqual(raw_g["provenance"]["rig_mode_at_propose"], "quadruped")
        self.assertEqual(raw_g["provenance"]["source_glb"], "fixture_quadruped_dog.glb")

        g = SkeletonGraph.from_dict(raw_g)
        bone = g.get_bone("Head")
        self.assertIsNotNone(bone)
        g.move_joint("Head", [bone.head[0], bone.head[1] - 0.02, bone.head[2]])
        self.assertEqual(g.provenance["origin"], "edited")
        self.assertEqual(g.joints_origin, "auto+corretto")

        self.assertTrue(g.undo())
        self.assertEqual(g.provenance["origin"], "auto")
        self.assertTrue(g.redo())
        self.assertEqual(g.provenance["origin"], "edited")

    def test_stale_auto_conflict_raises_valueerror_and_api_returns_400(self):
        human = os.path.join(FIXTURES, "fixture_canonical_tpose.glb")
        quad_auto = propose_skeleton_for_mesh(human, template_type="quadruped")["joints_graph"]
        self.assertEqual(quad_auto["provenance"]["origin"], "auto")

        with tempfile.TemporaryDirectory() as tmpd:
            with self.assertRaises(ValueError) as ctx:
                run_rig_and_animate(
                    input_glb=human,
                    output_dir=tmpd,
                    prefix="stale_auto_reject",
                    rig_type="humanoid",
                    animation="idle",
                    joints_graph=quad_auto,
                )
            self.assertIn("Conflitto", str(ctx.exception))

        # HTTP endpoint contract check via TestClient -> status 400
        import app as app_mod
        client = TestClient(app_mod.app)
        resp = client.post(
            "/api/rig_animate_export",
            json={
                "glb_path": human,
                "rig_type": "humanoid",
                "animation": "idle",
                "joints_graph": quad_auto,
            },
        )
        self.assertEqual(resp.status_code, 400, f"Expected HTTP 400 on stale auto graph conflict, got {resp.status_code}: {resp.text}")
        self.assertIn("Conflitto", resp.json().get("error", ""))

    def test_edited_graph_wins_over_conflicting_rig_type_with_explicit_manifest_override(self):
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        prop = propose_skeleton_for_mesh(dog, template_type="quadruped")
        g = SkeletonGraph.from_dict(prop["joints_graph"])
        spine = g.get_bone("Spine1")
        g.move_joint("Spine1", [spine.head[0], spine.head[1], spine.head[2] + 0.01])
        self.assertEqual(g.provenance["origin"], "edited")

        with tempfile.TemporaryDirectory() as tmpd:
            res = run_rig_and_animate(
                input_glb=dog,
                output_dir=tmpd,
                prefix="edited_override_test",
                rig_type="humanoid",
                animation="walk",
                joints_graph=g.to_dict(),
            )
            man = res["manifest_data"]
            self.assertEqual(man["resolved_rig_type"], "generic")
            self.assertEqual(man["template_type"], "quadruped")
            self.assertFalse(man["quality_gate_passed"])
            self.assertIn("graph_override", man)
            ov = man["graph_override"]
            self.assertTrue(ov["applied"])
            self.assertEqual(ov["origin"], "edited")
            self.assertEqual(ov["requested_rig_type"], "humanoid")
            self.assertEqual(ov["effective_rig_type"], "generic")
            self.assertEqual(ov["effective_template"], "quadruped")
            self.assertTrue(any("Conflitto" in w for w in man.get("warnings", [])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
