import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import (
    MECANIM_REQUIRED_BONES,
    NON_HUMANOID_TEMPLATE_SPECS,
    SkeletonGraph,
    TEMPLATE_CATALOG,
    clamp_viewer_point_to_mesh,
    propose_skeleton_for_mesh,
)

FIXTURES = os.path.join(REPO_ROOT, "tests", "fixtures")


class TestPhase4SkeletonEditor(unittest.TestCase):
    def test_all_six_templates_proposed_and_valid(self):
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        bird = os.path.join(FIXTURES, "fixture_biped_bird.glb")
        human = os.path.join(FIXTURES, "fixture_canonical_tpose.glb")

        # Auto template routing
        auto_dog = propose_skeleton_for_mesh(dog, template_type="auto")
        self.assertEqual(auto_dog["rig_type"], "generic")
        self.assertIn(auto_dog["template_type"], ("quadruped", "generic_tree", "biped_nonhuman"))
        self.assertTrue(auto_dog["validation"]["valid"])

        auto_hum = propose_skeleton_for_mesh(human, template_type="auto")
        self.assertEqual(auto_hum["rig_type"], "humanoid")
        self.assertEqual(len(auto_hum["joints_graph"]["bones"]), 19)
        self.assertTrue(auto_hum["validation"]["valid"])

        # Explicit check on all 6 documented templates
        self.assertEqual(len(TEMPLATE_CATALOG), 6)
        cases = [
            ("quadruped", dog, 21),
            ("bird", bird, 17),
            ("biped_nonhuman", human, 17),
            ("serpent_fish", dog, 10),
            ("generic_tree", dog, 10),
            ("humanoid", human, 19),
        ]
        for tpl, mesh_path, min_bones in cases:
            res = propose_skeleton_for_mesh(mesh_path, template_type=tpl)
            self.assertTrue(res["validation"]["valid"], f"{tpl} invalid: {res['validation']}")
            self.assertEqual(res["validation"]["root_count"], 1)
            self.assertEqual(len(res["joints_graph"]["bones"]), min_bones)
            if tpl != "humanoid":
                names = {b["name"] for b in res["joints_graph"]["bones"]}
                self.assertFalse(set(MECANIM_REQUIRED_BONES).issubset(names), f"{tpl} should use creature bone names")

    def test_structural_edits_integrity_undo_redo_and_mecanim_downgrade(self):
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        prop = propose_skeleton_for_mesh(dog, template_type="quadruped")
        g = SkeletonGraph.from_dict(prop["joints_graph"])
        n0 = len(g.bones)

        # 1. Move joint with X symmetry
        lleg = g.get_bone("FrontLeftUpperLeg")
        orig_x = lleg.head[0]
        g.move_joint("FrontLeftUpperLeg", [orig_x + 0.05, lleg.head[1], lleg.head[2]], symmetry=True)
        self.assertAlmostEqual(g.get_bone("FrontLeftUpperLeg").head[0], orig_x + 0.05, places=4)
        self.assertAlmostEqual(g.get_bone("FrontRightUpperLeg").head[0], -(orig_x + 0.05), places=4)

        # 2. Undo & Redo move
        self.assertTrue(g.undo())
        self.assertAlmostEqual(g.get_bone("FrontLeftUpperLeg").head[0], orig_x, places=4)
        self.assertTrue(g.redo())
        self.assertAlmostEqual(g.get_bone("FrontLeftUpperLeg").head[0], orig_x + 0.05, places=4)

        # 3. Add child bone (Ear) + Subdivide bone + Add Chain (ExtraTail)
        ear = g.add_child_bone("Head", "Ear_L", role="appendage", side="left")
        self.assertEqual(ear.parent, "Head")
        self.assertEqual(len(g.bones), n0 + 1)

        sub = g.subdivide_bone("Spine1", new_mid_name="SpineMid", ratio=0.5)
        self.assertEqual(sub.parent, "Spine1")
        self.assertEqual(g.get_bone("Spine2").parent, "SpineMid")

        chain = g.add_chain("Tail3", chain_prefix="TailTip", num_segments=2, direction=(0.0, 1.0, 0.2), total_length=0.25)
        self.assertEqual(len(chain), 2)
        self.assertTrue(g.validate()["valid"])

        # 4. Remove single bone with child reparenting vs entire branch
        pre_del = len(g.bones)
        val_single = g.remove_bone("SpineMid", mode="single_reparent")
        self.assertTrue(val_single["valid"])
        self.assertEqual(len(g.bones), pre_del - 1)
        self.assertEqual(g.get_bone("Spine2").parent, "Spine1")

        val_branch = g.remove_bone("TailTip_1", mode="branch")
        self.assertTrue(val_branch["valid"])
        self.assertIsNone(g.get_bone("TailTip_1"))
        self.assertIsNone(g.get_bone("TailTip_2"))

        # 5. Rename & Reparent cycle guard
        val_ren = g.rename_bone("Ear_L", "LeftEar")
        self.assertTrue(val_ren["valid"])
        self.assertIsNotNone(g.get_bone("LeftEar"))
        with self.assertRaises(ValueError):
            g.reparent_bone("Pelvis", "Chest")  # Would create a cycle!

        # 6. Humanoid skeleton: extra bones keep humanoid; removing Mecanim bone downgrades to generic
        human = os.path.join(FIXTURES, "fixture_canonical_tpose.glb")
        h_prop = propose_skeleton_for_mesh(human, template_type="humanoid")
        hg = SkeletonGraph.from_dict(h_prop["joints_graph"])
        self.assertEqual(hg.rig_type, "humanoid")
        hg.add_chain("Hips", "Belt", num_segments=2)
        self.assertEqual(hg.rig_type, "humanoid")
        hg.remove_bone("LeftHand", mode="single_reparent")
        self.assertEqual(hg.rig_type, "generic")
        self.assertIn("Generic", hg.fallback_reason or "")

    def test_clamp_viewer_point_to_mesh(self):
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        res = clamp_viewer_point_to_mesh(
            dog,
            point=[0.0, 0.55, 0.15],
            normal=[0.0, 1.0, 0.0],
            coordinate_space="gltf_yup",
            inward_depth_frac=0.06,
        )
        self.assertEqual(len(res["clamped_point_zup"]), 3)
        self.assertEqual(len(res["clamped_point_yup"]), 3)
        self.assertLessEqual(res["sdf_value"], 0.0, f"Clamped point outside mesh: {res}")

    def test_modified_quadruped_rigging_and_skinning_in_blender(self):
        from falco3dgen.utils.rig_and_animate import run_rig_and_animate
        dog = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
        prop = propose_skeleton_for_mesh(dog, template_type="quadruped")
        g = SkeletonGraph.from_dict(prop["joints_graph"])
        g.add_chain("Tail3", "TailSpike", num_segments=2, direction=(0.0, 1.0, 0.15), total_length=0.25)

        with tempfile.TemporaryDirectory() as tmpd:
            res = run_rig_and_animate(
                input_glb=dog,
                output_dir=tmpd,
                prefix="test_edited_quad",
                rig_type="generic",
                animation="walk",
                joints_graph=g.to_dict(),
                template_type="quadruped",
                joints_origin="auto+corretto",
            )
            self.assertTrue(os.path.isfile(res["animated_glb"]))
            self.assertTrue(os.path.isfile(res["unity_fbx"]))
            self.assertTrue(os.path.isfile(res["blender_blend"]))
            man = res["manifest_data"]
            self.assertEqual(man["resolved_rig_type"], "generic")
            self.assertEqual(man["joints_origin"], "auto+corretto")
            self.assertEqual(len(man["bones"]), 23)
            self.assertEqual(man["weighted_vertices"], man["vertex_count"])


if __name__ == "__main__":
    unittest.main()
