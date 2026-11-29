import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import SkeletonGraph, propose_skeleton_for_mesh
from falco3dgen.utils.rig_and_animate import run_rig_and_animate


FIXTURE = os.path.join(REPO_ROOT, "tests", "fixtures", "fixture_canonical_tpose.glb")


class TestEditedSkeletonExport(unittest.TestCase):
    def test_edited_joint_is_present_in_blend_fbx_and_manifest(self):
        proposal = propose_skeleton_for_mesh(FIXTURE, template_type="humanoid")
        graph = SkeletonGraph.from_dict(proposal["joints_graph"])
        left_hand = graph.get_bone("LeftHand")
        before = list(left_hand.head)
        edited = [before[0], before[1], before[2] + 0.04]
        graph.move_joint("LeftHand", edited, target="head", symmetry=False)

        with tempfile.TemporaryDirectory() as work_dir:
            exports_dir = os.path.join(REPO_ROOT, "exports")
            os.makedirs(exports_dir, exist_ok=True)
            result = run_rig_and_animate(
                input_glb=FIXTURE,
                output_dir=work_dir,
                exports_dir=exports_dir,
                prefix="edited_skeleton_verification",
                rig_type="humanoid",
                animation="none",
                include_toes=True,
                joints_graph=graph.to_dict(),
                model_name="EditedSkeletonVerification",
            )

            blend_path = result["blender_blend"]
            fbx_path = result["unity_fbx"]
            manifest_path = result["manifest"]

            self.assertTrue(os.path.isfile(blend_path))
            self.assertTrue(os.path.isfile(fbx_path))
            self.assertTrue(os.path.isfile(manifest_path))
            self.assertGreater(os.path.getsize(blend_path), 0)
            self.assertGreater(os.path.getsize(fbx_path), 0)

            with open(manifest_path, "r", encoding="utf-8") as handle:
                manifest = json.load(handle)

            applied = manifest["applied_skeleton_graph"]
            exported_hand = next(b for b in applied["bones"] if b["name"] == "LeftHand")
            self.assertEqual(exported_hand["head"], edited)
            self.assertEqual(manifest["applied_skeleton_fingerprint"], result["manifest_data"]["applied_skeleton_fingerprint"])
            self.assertIn("LeftHand", manifest["bones_world"])

            baseline_graph = SkeletonGraph.from_dict(proposal["joints_graph"])
            baseline = run_rig_and_animate(
                input_glb=FIXTURE,
                output_dir=work_dir,
                exports_dir=exports_dir,
                prefix="baseline_skeleton_verification",
                rig_type="humanoid",
                animation="none",
                include_toes=True,
                joints_graph=baseline_graph.to_dict(),
                model_name="BaselineSkeletonVerification",
            )
            baseline_fbx = baseline["unity_fbx"]

            blender_bin = shutil.which("blender")
            self.assertIsNotNone(blender_bin, "Blender executable required for export reopening verification")

            blend_check = (
                "import bpy, json; "
                "print('FALCO_BLEND_CHECK=' + json.dumps({b.name: "
                "{'head':[round(v,6) for v in (bpy.context.scene.objects['Falco3DGen_Armature'].matrix_world @ b.head_local)], "
                "'tail':[round(v,6) for v in (bpy.context.scene.objects['Falco3DGen_Armature'].matrix_world @ b.tail_local)]}"
                " for b in bpy.context.scene.objects['Falco3DGen_Armature'].data.bones}))"
            )
            blend_result = subprocess.run(
                [blender_bin, "--background", blend_path, "--python-expr", blend_check],
                capture_output=True,
                text=True,
                timeout=180,
            )
            self.assertEqual(blend_result.returncode, 0, blend_result.stderr[-1500:])
            self.assertIn("FALCO_BLEND_CHECK=", blend_result.stdout)
            blend_line = next(
                line for line in blend_result.stdout.splitlines()
                if "FALCO_BLEND_CHECK=" in line
            )
            blend_bones = json.loads(blend_line.split("FALCO_BLEND_CHECK=", 1)[1])

            fbx_check = (
                "import bpy, json; "
                "bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False); "
                "bpy.ops.import_scene.fbx(filepath=" + json.dumps(fbx_path) + "); "
                "arm=[o for o in bpy.context.scene.objects if o.type=='ARMATURE'][0]; "
                "print('FALCO_FBX_CHECK=' + json.dumps({b.name: "
                "{'head':[round(v,6) for v in (arm.matrix_world @ b.head_local)], "
                "'tail':[round(v,6) for v in (arm.matrix_world @ b.tail_local)]}"
                " for b in arm.data.bones}))"
            )
            fbx_result = subprocess.run(
                [blender_bin, "--background", "--factory-startup", "--python-expr", fbx_check],
                capture_output=True,
                text=True,
                timeout=180,
            )
            self.assertEqual(fbx_result.returncode, 0, fbx_result.stderr[-1500:])
            self.assertIn("FALCO_FBX_CHECK=", fbx_result.stdout)
            fbx_line = next(
                line for line in fbx_result.stdout.splitlines()
                if "FALCO_FBX_CHECK=" in line
            )
            fbx_bones = json.loads(fbx_line.split("FALCO_FBX_CHECK=", 1)[1])

            baseline_fbx_check = (
                "import bpy, json; "
                "bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False); "
                "bpy.ops.import_scene.fbx(filepath=" + json.dumps(baseline_fbx) + "); "
                "arm=[o for o in bpy.context.scene.objects if o.type=='ARMATURE'][0]; "
                "print('FALCO_BASELINE_FBX_CHECK=' + json.dumps({b.name: "
                "{'head':[round(v,6) for v in (arm.matrix_world @ b.head_local)], "
                "'tail':[round(v,6) for v in (arm.matrix_world @ b.tail_local)]}"
                " for b in arm.data.bones}))"
            )
            baseline_fbx_result = subprocess.run(
                [blender_bin, "--background", "--factory-startup", "--python-expr", baseline_fbx_check],
                capture_output=True,
                text=True,
                timeout=180,
            )
            self.assertEqual(baseline_fbx_result.returncode, 0, baseline_fbx_result.stderr[-1500:])
            baseline_fbx_line = next(
                line for line in baseline_fbx_result.stdout.splitlines()
                if "FALCO_BASELINE_FBX_CHECK=" in line
            )
            baseline_fbx_bones = json.loads(
                baseline_fbx_line.split("FALCO_BASELINE_FBX_CHECK=", 1)[1]
            )
            for target in ("head", "tail"):
                fbx_delta = sum(
                    (
                        float(fbx_bones["LeftHand"][target][axis])
                        - float(baseline_fbx_bones["LeftHand"][target][axis])
                    ) ** 2
                    for axis in range(3)
                ) ** 0.5
                self.assertGreater(
                    fbx_delta,
                    0.02,
                    f".fbx LeftHand.{target} did not preserve the editor modification",
                )

            for reopened_bones, label in (
                (blend_bones, ".blend"),
            ):
                self.assertIn("LeftHand", reopened_bones, f"LeftHand missing from reopened {label}")
                for target in ("head", "tail"):
                    for axis in range(3):
                        delta = abs(
                            float(reopened_bones["LeftHand"][target][axis])
                            - float(manifest["bones_world"]["LeftHand"][target][axis])
                        )
                        self.assertLess(
                            delta,
                            0.002,
                            f"{label} LeftHand.{target}[{axis}] differs by {delta}",
                        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
