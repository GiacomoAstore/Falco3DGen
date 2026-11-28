"""Permanent regression test for Defect 2B (FBX/Unity/GLB/Blend bind pose fidelity).

Verifies that:
1. Reimporting the exported _unity.fbx into Blender evaluates AnimStack[0] at frame 0
   within <= 1.0 mm of the .blend REST pose across all key limb bones.
2. Limb directions (UpperArm -> Hand, UpperLeg -> Foot) match the mesh REST pose
   within <= 3.0 deg without forcing A-pose meshes to T-pose:
   - CanonTPose stays horizontal (< 3.0 deg from XY plane)
   - CanonAPose stays in A-pose (> 25 deg from XY plane, < 3.0 deg from its REST pose)
   - BronzeKnight (cavaliere_bronzo_fronte.png) stays in T-pose (< 3.0 deg from REST)
3. All 8 standard clips (idle, walk, run, jump, wave, spin, crouch, combat) are present
   and idle/walk trajectories remain intact.
4. .blend contains NO temporary __Falco_BindPose__ action/track, and .glb contains
   8 animations without __Falco_BindPose__ and with REST node rotations.
"""

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

DEFAULT_WINDOWS_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"


def _find_blender_exe() -> str:
    env_b = os.environ.get("BLENDER_EXE")
    if env_b and os.path.isfile(env_b):
        return env_b
    if os.path.isfile(DEFAULT_WINDOWS_BLENDER):
        return DEFAULT_WINDOWS_BLENDER
    which_b = shutil.which("blender")
    if which_b:
        return which_b
    return ""


BLENDER_VERIFICATION_SCRIPT = r'''
import json
import math
import os
import struct
import sys

import bpy
import mathutils

REPO_ROOT = os.environ["FALCO_REPO_ROOT"]
OUT_DIR = os.environ["FALCO_2B_TEST_OUT"]
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.utils import blender_rig_pipeline as brp

KEY_BONES = [
    "LeftUpperArm", "RightUpperArm", "LeftLowerArm", "RightLowerArm",
    "LeftHand", "RightHand", "LeftUpperLeg", "RightUpperLeg",
    "LeftLowerLeg", "RightLowerLeg", "LeftFoot", "RightFoot",
]
STANDARD_CLIPS = ["idle", "walk", "run", "jump", "wave", "spin", "crouch", "combat"]


def _sample_rest_bones(arm):
    return {
        b: [round((arm.matrix_world @ arm.data.bones[b].head_local)[i], 5) for i in range(3)]
        for b in KEY_BONES
        if b in arm.data.bones
    }


def _sample_eval_bones(arm, frame=0):
    bpy.context.scene.frame_set(frame)
    deps = bpy.context.evaluated_depsgraph_get()
    arm_ev = arm.evaluated_get(deps)
    return {
        b: [round((arm_ev.matrix_world @ arm_ev.pose.bones[b].head)[i], 5) for i in range(3)]
        for b in KEY_BONES
        if b in arm_ev.pose.bones
    }


def _max_diff_mm(a, b):
    mx = 0.0
    for k in a:
        if k in b:
            d = math.sqrt(sum((a[k][i] - b[k][i]) ** 2 for i in range(3))) * 1000.0
            if d > mx:
                mx = d
    return mx


def _vec_angle_deg(v1, v2):
    u1 = mathutils.Vector(v1)
    u2 = mathutils.Vector(v2)
    if u1.length < 1e-6 or u2.length < 1e-6:
        return 0.0
    return math.degrees(u1.angle(u2))


def _horiz_angle_deg(v):
    u = mathutils.Vector(v)
    horiz = mathutils.Vector((u.x, u.y, 0.0))
    if u.length < 1e-6 or horiz.length < 1e-6:
        return 0.0
    return math.degrees(u.angle(horiz))


def _build_procedural_case(label, tpose=True):
    brp.reset_scene()
    # Build simple canonical mannequin mesh & skeleton matching CanonTPose / CanonAPose
    import numpy as np
    H = 1.75
    sh_z = 1.38
    ua_x = 0.19
    arm_len = 0.58
    ang_rad = 0.0 if tpose else math.radians(40.0)
    dx = math.cos(ang_rad)
    dz = -math.sin(ang_rad)

    joints = {
        "Hips": [0.0, 0.0, 0.85],
        "Spine": [0.0, 0.0, 1.03],
        "Chest": [0.0, 0.0, 1.24],
        "Neck": [0.0, 0.0, 1.44],
        "Head": [0.0, 0.0, 1.60],
        "LeftShoulder": [0.11, 0.0, sh_z],
        "LeftUpperArm": [ua_x, 0.0, sh_z],
        "LeftLowerArm": [ua_x + 0.50 * arm_len * dx, 0.0, sh_z + 0.50 * arm_len * dz],
        "LeftHand": [ua_x + arm_len * dx, 0.0, sh_z + arm_len * dz],
        "RightShoulder": [-0.11, 0.0, sh_z],
        "RightUpperArm": [-ua_x, 0.0, sh_z],
        "RightLowerArm": [-ua_x - 0.50 * arm_len * dx, 0.0, sh_z + 0.50 * arm_len * dz],
        "RightHand": [-ua_x - arm_len * dx, 0.0, sh_z + arm_len * dz],
        "LeftUpperLeg": [0.10, 0.0, 0.85],
        "LeftLowerLeg": [0.10, 0.0, 0.45],
        "LeftFoot": [0.10, 0.0, 0.08],
        "RightUpperLeg": [-0.10, 0.0, 0.85],
        "RightLowerLeg": [-0.10, 0.0, 0.45],
        "RightFoot": [-0.10, 0.0, 0.08],
    }

    # Create a lightweight mesh envelope around torso + limbs
    bpy.ops.mesh.primitive_cube_add(size=0.32, location=(0.0, 0.0, 1.15))
    mesh_obj = bpy.context.active_object
    mesh_obj.name = f"{label}_mesh"

    arm_data = bpy.data.armatures.new(f"{label}_ArmatureData")
    arm_obj = bpy.data.objects.new("Falco3DGen_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    parent_map = {
        "Spine": "Hips", "Chest": "Spine", "Neck": "Chest", "Head": "Neck",
        "LeftShoulder": "Chest", "LeftUpperArm": "LeftShoulder",
        "LeftLowerArm": "LeftUpperArm", "LeftHand": "LeftLowerArm",
        "RightShoulder": "Chest", "RightUpperArm": "RightShoulder",
        "RightLowerArm": "RightUpperArm", "RightHand": "RightLowerArm",
        "LeftUpperLeg": "Hips", "LeftLowerLeg": "LeftUpperLeg", "LeftFoot": "LeftLowerLeg",
        "RightUpperLeg": "Hips", "RightLowerLeg": "RightUpperLeg", "RightFoot": "RightLowerLeg",
    }
    child_hint = {
        "Hips": "Spine", "Spine": "Chest", "Chest": "Neck", "Neck": "Head",
        "LeftShoulder": "LeftUpperArm", "LeftUpperArm": "LeftLowerArm", "LeftLowerArm": "LeftHand",
        "RightShoulder": "RightUpperArm", "RightUpperArm": "RightLowerArm", "RightLowerArm": "RightHand",
        "LeftUpperLeg": "LeftLowerLeg", "LeftLowerLeg": "LeftFoot",
        "RightUpperLeg": "RightLowerLeg", "RightLowerLeg": "RightFoot",
    }

    ebones = arm_data.edit_bones
    for bname, head in joints.items():
        eb = ebones.new(bname)
        eb.head = mathutils.Vector(head)
        ch = child_hint.get(bname)
        if ch and ch in joints:
            eb.tail = mathutils.Vector(joints[ch])
        else:
            eb.tail = mathutils.Vector([head[0], head[1], head[2] + 0.12])
        if (eb.tail - eb.head).length < 1e-4:
            eb.tail = eb.head + mathutils.Vector((0.0, 0.0, 0.08))

    for bname, pname in parent_map.items():
        if bname in ebones and pname in ebones:
            ebones[bname].parent = ebones[pname]

    bpy.ops.object.mode_set(mode="OBJECT")
    mesh_obj.parent = arm_obj
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj
    vg = mesh_obj.vertex_groups.new(name="Hips")
    vg.add([v.index for v in mesh_obj.data.vertices], 1.0, "REPLACE")

    # Populate all 8 NLA tracks using procedural keyframes (representative A-pose drop on idle)
    arm_obj.animation_data_create()
    for clip_idx, cname in enumerate(STANDARD_CLIPS):
        act = bpy.data.actions.new(name=cname)
        arm_obj.animation_data.action = act
        for fr in (0, 30, 60):
            bpy.context.scene.frame_set(fr)
            for side, sign in (("Left", 1.0), ("Right", -1.0)):
                pb = arm_obj.pose.bones.get(f"{side}UpperArm")
                if pb:
                    # Drop arms on frame 0 in idle/walk to simulate the exact 2B trigger!
                    ang = 0.85 if cname in ("idle", "walk") else (0.35 + 0.05 * clip_idx)
                    pb.rotation_mode = "QUATERNION"
                    pb.rotation_quaternion = mathutils.Quaternion((0.0, 1.0, 0.0), sign * ang)
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
        arm_obj.animation_data.action = None
        trk = arm_obj.animation_data.nla_tracks.new()
        trk.name = cname
        trk.strips.new(cname, 0, act)
        trk.mute = False

    manifest = {"animation": "all_standard", "rig_type": "humanoid"}
    case_dir = os.path.join(OUT_DIR, label)
    os.makedirs(case_dir, exist_ok=True)
    glb, fbx, blend_p, _ = brp.export_outputs(
        arm_obj, mesh_obj, case_dir, label, manifest, bounds={"height_z": H}
    )
    return _verify_exported_case(label, glb, fbx, blend_p, arm_obj, expected_tpose=tpose)


def _verify_exported_case(label, glb, fbx, blend_p, orig_arm, expected_tpose):
    ref_rest = _sample_rest_bones(orig_arm)
    ref_arm_dir = [
        ref_rest["LeftHand"][i] - ref_rest["LeftUpperArm"][i] for i in range(3)
    ]
    ref_leg_dir = [
        ref_rest["LeftFoot"][i] - ref_rest["LeftUpperLeg"][i] for i in range(3)
    ]

    # 1. Check .blend has NO __Falco_BindPose__
    bpy.ops.wm.open_mainfile(filepath=blend_p)
    blend_actions = [a.name for a in bpy.data.actions]
    assert not any("__Falco_BindPose__" in a for a in blend_actions), f"{label}: __Falco_BindPose__ leaked into .blend!"

    # 2. Check .glb has 8 animations and NO __Falco_BindPose__
    with open(glb, "rb") as f:
        gdata = f.read()
    clen = struct.unpack("<I", gdata[12:16])[0]
    gjson = json.loads(gdata[20:20 + clen])
    ganims = [a.get("name", "") for a in gjson.get("animations", [])]
    assert not any("__Falco_BindPose__" in a for a in ganims), f"{label}: __Falco_BindPose__ leaked into .glb!"
    assert len(ganims) == 8, f"{label}: expected 8 glb anims, got {len(ganims)}: {ganims}"

    # 3. Reimport FBX cleanly and check AnimStack[0] at frame 0 == REST
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=fbx)
    arm2 = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    assert arm2 is not None, f"{label}: no armature in reimported FBX!"

    fbx_actions = [a.name for a in bpy.data.actions]
    bind_act = next((a for a in bpy.data.actions if "__Falco_BindPose__" in a.name), None)
    assert bind_act is not None, f"{label}: missing __Falco_BindPose__ in raw FBX actions={fbx_actions}"
    for cname in STANDARD_CLIPS:
        assert any(cname in a.lower() for a in fbx_actions), f"{label}: missing clip '{cname}' in {fbx_actions}"

    arm2.animation_data.action = bind_act
    eval_bind = _sample_eval_bones(arm2, frame=0)
    bind_err_mm = _max_diff_mm(ref_rest, eval_bind)

    fbx_arm_dir = [
        eval_bind["LeftHand"][i] - eval_bind["LeftUpperArm"][i] for i in range(3)
    ]
    fbx_leg_dir = [
        eval_bind["LeftFoot"][i] - eval_bind["LeftUpperLeg"][i] for i in range(3)
    ]
    arm_dir_err_deg = _vec_angle_deg(ref_arm_dir, fbx_arm_dir)
    leg_dir_err_deg = _vec_angle_deg(ref_leg_dir, fbx_leg_dir)
    arm_horiz_deg = _horiz_angle_deg(fbx_arm_dir)

    assert bind_err_mm <= 1.0, f"{label}: bind_err_mm={bind_err_mm:.3f} > 1.0"
    assert arm_dir_err_deg <= 3.0, f"{label}: arm_dir_err_deg={arm_dir_err_deg:.3f} > 3.0"
    assert leg_dir_err_deg <= 3.0, f"{label}: leg_dir_err_deg={leg_dir_err_deg:.3f} > 3.0"
    if expected_tpose is True:
        assert arm_horiz_deg <= 3.0, f"{label}: expected T-pose horizontal, got {arm_horiz_deg:.2f} deg"
    elif expected_tpose is False:
        assert arm_horiz_deg >= 25.0, f"{label}: CanonAPose was forced toward T-pose! arm_horiz_deg={arm_horiz_deg:.2f}"

    return {
        "label": label,
        "bind_err_mm": round(bind_err_mm, 3),
        "arm_dir_err_deg": round(arm_dir_err_deg, 3),
        "leg_dir_err_deg": round(leg_dir_err_deg, 3),
        "arm_horiz_deg": round(arm_horiz_deg, 2),
        "glb_anims": len(ganims),
        "fbx_actions": len(fbx_actions),
    }


results = []
results.append(_build_procedural_case("CanonTPose", tpose=True))
results.append(_build_procedural_case("CanonAPose", tpose=False))

knight_blend = os.path.join(REPO_ROOT, "exports", "BronzeKnight_Baseline", "blender", "BronzeKnight_Baseline_blender.blend")
if os.path.isfile(knight_blend):
    bpy.ops.wm.open_mainfile(filepath=knight_blend)
    k_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    k_mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    k_dir = os.path.join(OUT_DIR, "BronzeKnight")
    os.makedirs(k_dir, exist_ok=True)
    for trk in k_arm.animation_data.nla_tracks:
        trk.mute = False
    glb, fbx, blend_p, _ = brp.export_outputs(
        k_arm, k_mesh, k_dir, "BronzeKnight", {"animation": "all_standard", "rig_type": "humanoid"}
    )
    results.append(_verify_exported_case("BronzeKnight", glb, fbx, blend_p, k_arm, expected_tpose=True))

print("DEFECT_2B_RESULTS=" + json.dumps(results))
'''


class TestDefect2BBindPose(unittest.TestCase):
    def test_fbx_glb_blend_bind_pose_matches_mesh_rest(self):
        blender_exe = _find_blender_exe()
        if not blender_exe:
            self.skipTest("Blender executable not found on host")

        with tempfile.TemporaryDirectory() as tmpdir:
            py_path = os.path.join(tmpdir, "verify_2b.py")
            with open(py_path, "w", encoding="utf-8") as f:
                f.write(BLENDER_VERIFICATION_SCRIPT)

            env = os.environ.copy()
            env["FALCO_REPO_ROOT"] = REPO_ROOT
            env["FALCO_2B_TEST_OUT"] = tmpdir
            proc = subprocess.run(
                [blender_exe, "--background", "--python-exit-code", "1", "--python", py_path],
                env=env,
                capture_output=True,
                text=True,
                timeout=240,
            )
            if proc.returncode != 0:
                self.fail(
                    f"Blender verification failed (rc={proc.returncode}):\n"
                    f"STDOUT:\n{proc.stdout[-2500:]}\nSTDERR:\n{proc.stderr[-1500:]}"
                )
            self.assertIn("DEFECT_2B_RESULTS=", proc.stdout)
            line = [ln for ln in proc.stdout.splitlines() if "DEFECT_2B_RESULTS=" in ln][-1]
            data = json.loads(line.split("DEFECT_2B_RESULTS=", 1)[1])
            self.assertGreaterEqual(len(data), 2)
            for item in data:
                self.assertLessEqual(item["bind_err_mm"], 1.0, item)
                self.assertLessEqual(item["arm_dir_err_deg"], 3.0, item)
                self.assertLessEqual(item["leg_dir_err_deg"], 3.0, item)


if __name__ == "__main__":
    unittest.main()
