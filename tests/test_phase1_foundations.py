"""Fase 1 Test Suite (unittest + pytest compatible): Joint Graph Contract v2, Router, Manifest Metadata, and Variable Bone Bridge."""

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import (
    MECANIM_REQUIRED_BONES,
    SkeletonGraph,
    estimate_humanoid_joints,
)
from falco3dgen.utils.rig_and_animate import run_rig_and_animate

FIXTURES_DIR = os.path.join(REPO_ROOT, "tests", "fixtures")


class TestPhase1Foundations(unittest.TestCase):
    def test_skeleton_graph_from_humanoid_and_roundtrip(self):
        res = estimate_humanoid_joints(os.path.join(FIXTURES_DIR, "fixture_canonical_tpose.glb"))
        self.assertEqual(res["rig_type"], "humanoid")
        self.assertTrue(res["quality_gate_passed"])
        self.assertFalse(res["requires_skeleton_editor"])
        self.assertEqual(res["joints_origin"], "auto")
        self.assertGreaterEqual(res["confidence"], 0.75)

        graph = SkeletonGraph.from_dict(res["joints_graph"])
        self.assertEqual(len(graph.bones), 19)
        self.assertEqual({b.name for b in graph.bones}, set(MECANIM_REQUIRED_BONES))
        val = graph.validate()
        self.assertTrue(val["valid"])
        self.assertEqual(val["root_count"], 1)
        self.assertEqual(val["errors"], [])

        # Roundtrip legacy v1 dict
        v1_dict = {"joints": res["joints"], "rig_type": "humanoid"}
        graph_v1 = SkeletonGraph.from_dict(v1_dict)
        self.assertEqual(len(graph_v1.bones), 19)
        self.assertTrue(graph_v1.validate()["valid"])

    def test_skeleton_graph_variable_bones_and_mecanim_downgrade(self):
        res = estimate_humanoid_joints(os.path.join(FIXTURES_DIR, "fixture_canonical_apose.glb"))
        graph = SkeletonGraph.from_dict(res["joints_graph"])
        self.assertEqual(graph.rig_type, "humanoid")

        # Adding an extra tail chain keeps rig_type == "humanoid" (added bones allowed)
        chain = graph.add_chain("Hips", "Tail", num_segments=3, direction=(0.0, 1.0, -0.2), total_length=0.45)
        self.assertEqual(len(chain), 3)
        self.assertEqual(len(graph.bones), 22)
        self.assertEqual(graph.rig_type, "humanoid")
        self.assertEqual(graph.joints_origin, "auto+corretto")
        self.assertTrue(graph.validate()["valid"])

        # Undo removes tail back to 19 bones
        self.assertTrue(graph.undo())
        self.assertEqual(len(graph.bones), 19)
        self.assertTrue(graph.redo())
        self.assertEqual(len(graph.bones), 22)

        # Removing a mandatory Mecanim bone downgrades to generic with fallback_reason
        val = graph.remove_bone("LeftHand", mode="single_reparent")
        self.assertTrue(val["valid"])
        self.assertEqual(graph.rig_type, "generic")
        self.assertIsNotNone(graph.fallback_reason)
        self.assertIn("LeftHand", graph.fallback_reason)

    def test_router_template_suggestions_and_quality_gate(self):
        dog_res = estimate_humanoid_joints(os.path.join(FIXTURES_DIR, "fixture_quadruped_dog.glb"))
        self.assertEqual(dog_res["suggested_template"], "quadruped")
        self.assertEqual(dog_res["rig_type"], "generic")
        self.assertTrue(dog_res["requires_skeleton_editor"])
        self.assertFalse(dog_res["quality_gate_passed"])

        bird_res = estimate_humanoid_joints(os.path.join(FIXTURES_DIR, "fixture_biped_bird.glb"))
        self.assertEqual(bird_res["suggested_template"], "bird")
        self.assertEqual(bird_res["rig_type"], "generic")
        self.assertTrue(bird_res["requires_skeleton_editor"])

        chair_res = estimate_humanoid_joints(os.path.join(FIXTURES_DIR, "fixture_rigid_sword_chair.glb"))
        self.assertEqual(chair_res["suggested_template"], "prop")
        self.assertEqual(chair_res["rig_type"], "prop")
        self.assertFalse(chair_res["requires_skeleton_editor"])

    def test_oneclick_stop_and_variable_bone_bridge_in_blender(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Non-humanoid stops in 1-Click mode and asks for skeleton editor
            dog_glb = os.path.join(FIXTURES_DIR, "fixture_quadruped_dog.glb")
            stop_res = run_rig_and_animate(
                input_glb=dog_glb,
                output_dir=os.path.join(tmpdir, "dog"),
                rig_type="auto",
                stop_on_editor_required=True,
            )
            self.assertTrue(stop_res["requires_skeleton_editor"])
            self.assertEqual(stop_res["suggested_template"], "quadruped")
            self.assertEqual(stop_res["resolved_rig_type"], "generic")
            self.assertIn("manifest_data", stop_res)
            self.assertTrue(bool(stop_res["manifest_data"]["fallback_reason"]))

            # 2. Prop auto-exports cleanly in 1-Click mode
            chair_glb = os.path.join(FIXTURES_DIR, "fixture_rigid_sword_chair.glb")
            chair_res = run_rig_and_animate(
                input_glb=chair_glb,
                output_dir=os.path.join(tmpdir, "chair"),
                rig_type="auto",
                animation="idle",
                stop_on_editor_required=True,
            )
            self.assertFalse(chair_res["requires_skeleton_editor"])
            self.assertEqual(chair_res["manifest_data"]["resolved_rig_type"], "prop")
            self.assertEqual(chair_res["manifest_data"]["rig_type"], "auto")
            self.assertGreater(os.path.getsize(chair_res["unity_fbx"]), 1000)

            # 3. Variable-bone generic skeleton passes through --joints_json into Blender
            apose_glb = os.path.join(FIXTURES_DIR, "fixture_canonical_apose.glb")
            base_res = estimate_humanoid_joints(apose_glb)
            g = SkeletonGraph.from_dict(base_res["joints_graph"])
            g.add_chain("Hips", "Tail", num_segments=3, direction=(0.0, 1.0, -0.2), total_length=0.4)
            g.rig_type = "generic"

            gen_res = run_rig_and_animate(
                input_glb=apose_glb,
                output_dir=os.path.join(tmpdir, "generic_22"),
                rig_type="generic",
                animation="idle",
                joints_graph=g.to_dict(),
                joints_origin="auto+corretto",
            )
            m = gen_res["manifest_data"]
            self.assertEqual(m["resolved_rig_type"], "generic")
            self.assertEqual(m["joints_origin"], "auto+corretto")
            self.assertEqual(len(m["bones"]), 22)
            self.assertIn("Tail_1", m["bones"])
            self.assertIn("Tail_3", m["bones"])
            self.assertGreater(os.path.getsize(gen_res["unity_fbx"]), 1000)
            self.assertGreater(os.path.getsize(gen_res["blender_blend"]), 1000)


if __name__ == "__main__":
    unittest.main()
