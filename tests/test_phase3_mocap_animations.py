import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.utils.mocap_retargeter import (
    ensure_mocap_library,
    find_authentic_mocap_clip,
    load_mocap_index,
    map_source_bone_to_mecanim,
)


BLENDER_PHASE3_WORKER = r'''
import json
import os
import sys
import tempfile
import bpy

REPO_ROOT = "/app"
sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging.engine import estimate_humanoid_joints
from falco3dgen.rigging.skeleton_graph import SkeletonGraph
import falco3dgen.utils.blender_rig_pipeline as brp

FIXTURES = os.path.join(REPO_ROOT, "tests", "fixtures")
results = {"humanoid_mocap": [], "generic_animations": []}

# 1. Humanoid Mocap Retargeting on T-Pose & A-Pose (including crouch, all_standard, none, procedural fallback)
for fname in ("fixture_canonical_tpose.glb", "fixture_canonical_apose.glb"):
    fpath = os.path.join(FIXTURES, fname)
    est = estimate_humanoid_joints(fpath)
    coord_sp = est["joints_graph"].get("coordinate_space", "blender_z_up")

    for anim, proc_fb in [("idle", False), ("walk", False), ("crouch", False), ("jump", False), ("all_standard", False), ("none", False), ("walk", True)]:
        brp.reset_scene()
        mesh_obj, bounds = brp.import_and_prepare_mesh(fpath, 1.80)
        arm_obj = brp.build_humanoid_armature(mesh_obj, bounds, joints_dict=est["joints"], coordinate_space=coord_sp)
        brp.assign_defensive_geodesic_weights(mesh_obj, arm_obj, bounds, max_influences=4)
        meta = brp.generate_animation(arm_obj, "humanoid", anim, bounds, use_procedural_fallback=proc_fb)

        # Ensure only 1 armature remains in scene (temporary BVH armature cleaned up)
        arm_objs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
        assert len(arm_objs) == 1, f"Expected 1 armature, found {len(arm_objs)}"

        if proc_fb:
            assert meta["animation_source"] == "procedural_fallback", meta
        elif anim == "none":
            assert meta["animation_source"] == "bind_pose_only", meta
        else:
            assert meta["animation_source"] == "mocap_bvh", meta

        if anim == "all_standard":
            expected_pack = {"idle", "walk", "run", "jump", "crouch", "combat", "wave", "spin"}
            assert set(meta.get("clips_baked", [])) == expected_pack, meta
            nla_names = {t.name for t in arm_obj.animation_data.nla_tracks}
            assert expected_pack.issubset(nla_names), nla_names
            with tempfile.TemporaryDirectory() as tmpd:
                manifest = {"rig_type": "humanoid", "animation": anim, "animation_source": meta["animation_source"]}
                glb_o, fbx_o, blend_o, man_o = brp.export_outputs(arm_obj, mesh_obj, tmpd, "test_std", manifest)
                assert os.path.getsize(glb_o) > 1000 and os.path.getsize(fbx_o) > 1000 and os.path.getsize(blend_o) > 1000

        # Check physical poses on key animations
        h = bounds["height_z"]
        if anim == "crouch":
            rest_hips_z = arm_obj.data.bones["Hips"].head_local.z
            min_hips_z = 999.0
            for f in (0, 15, 30, 45):
                bpy.context.scene.frame_set(f)
                bpy.context.view_layer.update()
                hz = arm_obj.pose.bones["Hips"].head.z
                min_hips_z = min(min_hips_z, hz)
            drop = rest_hips_z - min_hips_z
            assert drop > 0.12 * h, f"{fname} crouch drop too small: {drop:.3f}m"
        elif anim == "walk" and not proc_fb:
            # Verify rest-pose A-pose compensation keeps hands clear of centerline (no torso clipping)
            min_hand_x = 999.0
            for f in (0, 15, 30, 45):
                bpy.context.scene.frame_set(f)
                bpy.context.view_layer.update()
                lh_x = abs(arm_obj.pose.bones["LeftHand"].tail.x)
                rh_x = abs(arm_obj.pose.bones["RightHand"].tail.x)
                min_hand_x = min(min_hand_x, lh_x, rh_x)
            assert min_hand_x > 0.06 * h, f"{fname} A-pose arm clipped torso: min_hand_x={min_hand_x:.3f}m"

        results["humanoid_mocap"].append({"fixture": fname, "anim": anim, "source": meta["animation_source"], "clips": meta.get("clips_baked")})

# 2. Generic / Non-Humanoid Animations (Quadruped, Bird with Wings, Custom 22-Bone Tail)
# 2a. Quadruped custom graph on fixture_quadruped_dog.glb
quad_graph = {
    "schema_version": "2.0",
    "rig_type": "generic",
    "template_type": "quadruped",
    "coordinate_space": "blender_z_up",
    "bones": [
        {"id": "b0", "name": "Pelvis", "parent": None, "head": [0.0, 0.25, 0.52], "tail": [0.0, 0.08, 0.54], "role": "root", "side": "center", "deform": True},
        {"id": "b1", "name": "Spine1", "parent": "Pelvis", "head": [0.0, 0.08, 0.54], "tail": [0.0, -0.15, 0.56], "role": "spine", "side": "center", "deform": True},
        {"id": "b2", "name": "Chest", "parent": "Spine1", "head": [0.0, -0.15, 0.56], "tail": [0.0, -0.35, 0.62], "role": "spine", "side": "center", "deform": True},
        {"id": "b3", "name": "Neck", "parent": "Chest", "head": [0.0, -0.35, 0.62], "tail": [0.0, -0.46, 0.78], "role": "neck", "side": "center", "deform": True},
        {"id": "b4", "name": "Head", "parent": "Neck", "head": [0.0, -0.46, 0.78], "tail": [0.0, -0.60, 0.82], "role": "head", "side": "center", "deform": True},
        {"id": "b5", "name": "Tail1", "parent": "Pelvis", "head": [0.0, 0.25, 0.52], "tail": [0.0, 0.48, 0.62], "role": "tail", "side": "center", "deform": True},
        {"id": "b6", "name": "FrontLeftUpperLeg", "parent": "Chest", "head": [0.14, -0.30, 0.50], "tail": [0.14, -0.30, 0.24], "role": "upper_leg", "side": "left", "deform": True},
        {"id": "b7", "name": "FrontRightUpperLeg", "parent": "Chest", "head": [-0.14, -0.30, 0.50], "tail": [-0.14, -0.30, 0.24], "role": "upper_leg", "side": "right", "deform": True},
        {"id": "b8", "name": "BackLeftUpperLeg", "parent": "Pelvis", "head": [0.14, 0.22, 0.48], "tail": [0.14, 0.22, 0.22], "role": "upper_leg", "side": "left", "deform": True},
        {"id": "b9", "name": "BackRightUpperLeg", "parent": "Pelvis", "head": [-0.14, 0.22, 0.48], "tail": [-0.14, 0.22, 0.22], "role": "upper_leg", "side": "right", "deform": True},
    ],
}
dog_path = os.path.join(FIXTURES, "fixture_quadruped_dog.glb")
for anim in ("none", "idle", "walk", "run", "jump"):
    brp.reset_scene()
    m_dog, b_dog = brp.import_and_prepare_mesh(dog_path, 1.40)
    arm_dog = brp.build_armature_from_graph(m_dog, b_dog, quad_graph)
    brp.assign_defensive_geodesic_weights(m_dog, arm_dog, b_dog, max_influences=4)
    gmeta = brp.generate_animation(arm_dog, "generic", anim, b_dog, joints_graph_data=quad_graph)
    if anim == "walk":
        bpy.context.scene.frame_set(0)
        bpy.context.view_layer.update()
        fl_y0 = arm_dog.pose.bones["FrontLeftUpperLeg"].tail.y
        fr_y0 = arm_dog.pose.bones["FrontRightUpperLeg"].tail.y
        assert abs(fl_y0 - fr_y0) > 0.05, f"Quadruped front legs did not alternate: {fl_y0} vs {fr_y0}"
    elif anim == "jump":
        bpy.context.scene.frame_set(24)
        bpy.context.view_layer.update()
        assert arm_dog.pose.bones["Pelvis"].head.z > arm_dog.data.bones["Pelvis"].head_local.z + 0.08 * b_dog["height_z"]
    results["generic_animations"].append({"rig": "quadruped", "anim": anim, "source": gmeta["animation_source"]})

# 2b. Bird rig with wings on fixture_biped_bird.glb
bird_graph = {
    "schema_version": "2.0",
    "rig_type": "generic",
    "template_type": "bird",
    "coordinate_space": "blender_z_up",
    "bones": [
        {"id": "b0", "name": "Pelvis", "parent": None, "head": [0.0, 0.0, 0.45], "tail": [0.0, -0.05, 0.65], "role": "root", "side": "center", "deform": True},
        {"id": "b1", "name": "Chest", "parent": "Pelvis", "head": [0.0, -0.05, 0.65], "tail": [0.0, -0.10, 0.90], "role": "spine", "side": "center", "deform": True},
        {"id": "b2", "name": "Head", "parent": "Chest", "head": [0.0, -0.10, 0.90], "tail": [0.0, -0.25, 1.10], "role": "head", "side": "center", "deform": True},
        {"id": "b3", "name": "LeftWingShoulder", "parent": "Chest", "head": [0.12, 0.0, 0.85], "tail": [0.45, 0.05, 0.85], "role": "wing", "side": "left", "deform": True},
        {"id": "b4", "name": "RightWingShoulder", "parent": "Chest", "head": [-0.12, 0.0, 0.85], "tail": [-0.45, 0.05, 0.85], "role": "wing", "side": "right", "deform": True},
        {"id": "b5", "name": "LeftLeg", "parent": "Pelvis", "head": [0.10, 0.0, 0.45], "tail": [0.10, 0.0, 0.05], "role": "upper_leg", "side": "left", "deform": True},
        {"id": "b6", "name": "RightLeg", "parent": "Pelvis", "head": [-0.10, 0.0, 0.45], "tail": [-0.10, 0.0, 0.05], "role": "upper_leg", "side": "right", "deform": True},
    ],
}
bird_path = os.path.join(FIXTURES, "fixture_biped_bird.glb")
brp.reset_scene()
m_bird, b_bird = brp.import_and_prepare_mesh(bird_path, 1.40)
arm_bird = brp.build_armature_from_graph(m_bird, b_bird, bird_graph)
brp.assign_defensive_geodesic_weights(m_bird, arm_bird, b_bird, max_influences=4)
bmeta = brp.generate_animation(arm_bird, "generic", "walk", b_bird, joints_graph_data=bird_graph)
z_vals = []
for f in (0, 15, 30, 45):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    z_vals.append(arm_bird.pose.bones["LeftWingShoulder"].tail.z)
assert max(z_vals) - min(z_vals) > 0.08, f"Bird wing did not flap vertically: {z_vals}"
results["generic_animations"].append({"rig": "bird", "anim": "walk", "wing_z_span": round(max(z_vals) - min(z_vals), 3)})

print("PHASE3_RESULTS_JSON:" + json.dumps(results))
'''


class TestPhase3MocapAnimations(unittest.TestCase):
    def test_mocap_library_and_licenses(self):
        data = load_mocap_index()
        clips = {c["id"]: c for c in data["clips"]}
        for req in ("idle", "walk", "run", "jump", "crouch", "combat", "wave", "spin"):
            self.assertIn(req, clips)
            self.assertTrue(clips[req]["redistributable"])
            self.assertGreaterEqual(clips[req]["frames"], 60)
            fpath = os.path.join(REPO_ROOT, "assets", "mocap", clips[req]["file"])
            self.assertTrue(os.path.isfile(fpath) and os.path.getsize(fpath) > 500)
        self.assertTrue(data["license_audit"]["cmu_mocap_database"]["redistributable"])
        self.assertFalse(data["license_audit"]["adobe_mixamo"]["redistributable"])

    def test_bone_alias_mapping(self):
        mecanim = {"Hips", "Spine", "Chest", "Neck", "Head", "LeftUpperArm", "RightUpperLeg", "LeftFoot"}
        self.assertEqual(map_source_bone_to_mecanim("mixamorig:Hips", mecanim), "Hips")
        self.assertEqual(map_source_bone_to_mecanim("mixamorig:LeftArm", mecanim), "LeftUpperArm")
        self.assertEqual(map_source_bone_to_mecanim("rfemur", mecanim), "RightUpperLeg")
        self.assertEqual(map_source_bone_to_mecanim("lfoot", mecanim), "LeftFoot")

    def test_combat_does_not_resolve_to_picking_up(self):
        from unittest.mock import patch

        with patch("falco3dgen.utils.mocap_retargeter.os.path.isdir", return_value=True), \
             patch("falco3dgen.utils.mocap_retargeter.os.path.isfile", return_value=True):
            self.assertIsNone(find_authentic_mocap_clip("combat"))

    def test_retargeting_and_generic_in_blender(self):
        from falco3dgen.utils.rig_and_animate import find_blender_executable
        blender_bin = find_blender_executable()
        self.assertIsNotNone(blender_bin, "Blender binary required")
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
            tf.write(BLENDER_PHASE3_WORKER)
            sp = tf.name
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--factory-startup", "--python-exit-code", "1", "--python", sp],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if proc.returncode != 0:
                self.fail(f"Fase 3 Blender test failed:\nSTDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}")
            lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("PHASE3_RESULTS_JSON:")]
            self.assertEqual(len(lines), 1)
            payload = json.loads(lines[0].split("PHASE3_RESULTS_JSON:", 1)[1])
            self.assertGreaterEqual(len(payload["humanoid_mocap"]), 14)
            self.assertGreaterEqual(len(payload["generic_animations"]), 6)
            print("\n=== FASE 3 VERIFICATION ===")
            print(f"  Humanoid mocap cases passed: {len(payload['humanoid_mocap'])}")
            print(f"  Generic creature cases passed: {len(payload['generic_animations'])}")
        finally:
            if os.path.exists(sp):
                os.unlink(sp)


if __name__ == "__main__":
    unittest.main()
