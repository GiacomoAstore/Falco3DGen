import json
import os
import shutil
import tempfile
import unittest

from falco3dgen.utils.rig_and_animate import (
    find_blender_executable,
    resolve_unique_export_dir,
    run_rig_and_animate,
    sanitize_model_name,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class TestExportOrganizationAndModal(unittest.TestCase):
    def test_sanitize_and_auto_versioning_v2_v3(self):
        self.assertEqual(sanitize_model_name("../../Stormtrooper Mark IV!!"), "Stormtrooper_Mark_IV")
        self.assertEqual(sanitize_model_name("   ___   ", fallback=""), "")

        tmp_exp = tempfile.mkdtemp(prefix="exp_ver_test_", dir=os.path.join(REPO_ROOT, "tmp"))
        try:
            d1, n1 = resolve_unique_export_dir(tmp_exp, "HeroKnight")
            self.assertEqual(n1, "HeroKnight")
            os.makedirs(d1)

            d2, n2 = resolve_unique_export_dir(tmp_exp, "HeroKnight")
            self.assertEqual(n2, "HeroKnight_v2")
            os.makedirs(d2)

            d3, n3 = resolve_unique_export_dir(tmp_exp, "HeroKnight")
            self.assertEqual(n3, "HeroKnight_v3")
        finally:
            shutil.rmtree(tmp_exp, ignore_errors=True)

    def test_split_unity_and_blender_folders_with_v2_collision(self):
        blender_exe = find_blender_executable()
        if not blender_exe:
            self.skipTest("Blender executable not installed")

        fixture = os.path.join(REPO_ROOT, "tests", "fixtures", "fixture_rigid_sword_chair.glb")
        tmp_root = tempfile.mkdtemp(prefix="exp_split_test_", dir=os.path.join(REPO_ROOT, "tmp"))
        exp_dir = os.path.join(tmp_root, "exports")
        try:
            r1 = run_rig_and_animate(
                input_glb=fixture,
                output_dir=os.path.join(tmp_root, "w1"),
                exports_dir=exp_dir,
                rig_type="none",
                animation="none",
                model_name="My Prop!!",
            )
            self.assertEqual(r1["model_name"], "My_Prop")
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop", "unity", "My_Prop_unity.fbx")))
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop", "unity", "My_Prop_manifest.json")))
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop", "blender", "My_Prop_blender.blend")))
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop", "blender", "My_Prop_animated.glb")))
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop", "blender", "My_Prop_manifest.json")))

            with open(r1["manifest"], "r", encoding="utf-8") as f:
                m1 = json.load(f)
            self.assertEqual(m1["model_name"], "My_Prop")
            self.assertEqual(m1["export_layout"], "model_split_unity_blender")

            # Second export with identical name must auto-suffix to My_Prop_v2
            r2 = run_rig_and_animate(
                input_glb=fixture,
                output_dir=os.path.join(tmp_root, "w2"),
                exports_dir=exp_dir,
                rig_type="none",
                animation="none",
                model_name="My Prop!!",
            )
            self.assertEqual(r2["model_name"], "My_Prop_v2")
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop_v2", "unity", "My_Prop_v2_unity.fbx")))
            self.assertTrue(os.path.isfile(os.path.join(exp_dir, "My_Prop_v2", "blender", "My_Prop_v2_blender.blend")))
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)

    def test_modal_markup_present_and_confirm_disabled_by_default(self):
        with open(os.path.join(REPO_ROOT, "index.html"), "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="export-name-modal"', html)
        self.assertIn('id="export-model-name-input"', html)
        self.assertIn('id="export-name-confirm-btn" disabled', html)
        self.assertIn("promptExportModelName()", html)


if __name__ == "__main__":
    unittest.main()
