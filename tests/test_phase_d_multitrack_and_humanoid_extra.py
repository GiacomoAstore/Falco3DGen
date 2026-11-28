"""Fase D Verification Suite: Humanoid Extra-Bone Preservation, Multi-Track Routing,
Rigid Mechanical Skinning, Pose Severity Analysis & Bind-Pose Normalization."""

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
    MECANIM_REQUIRED_SET,
    SkeletonGraph,
    analyze_humanoid_pose_severity,
    estimate_humanoid_joints,
    propose_skeleton_for_mesh,
)
from falco3dgen.utils.rig_and_animate import find_blender_executable, run_rig_and_animate

FIXTURES_DIR = os.path.join(REPO_ROOT, "tests", "fixtures")

BLENDER_INSPECT_SCRIPT = r'''
import json, math, sys
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
payload = json.loads(args[0])
mode = payload["mode"]

if mode == "verify_humanoid_24":
    expected_bones = set(payload["expected_bones"])
    # 1. Inspect .blend
    bpy.ops.wm.open_mainfile(filepath=payload["blend_path"])
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    mesh = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    assert arm is not None and mesh is not None
    blend_bones = {b.name for b in arm.data.bones}
    missing_blend = sorted(expected_bones - blend_bones)
    assert not missing_blend, f"Missing bones in .blend: {missing_blend}"

    # Verify skinning coverage & max 4 influences
    unweighted = 0
    excess_inf = 0
    for v in mesh.data.vertices:
        gs = [g for g in v.groups if g.weight >= 0.01]
        if not gs:
            unweighted += 1
        if len(gs) > 4:
            excess_inf += 1
    assert unweighted == 0, f"Unweighted verts in .blend: {unweighted}"
    assert excess_inf == 0, f"Vertices >4 influences: {excess_inf}"

    # Verify walk animation actually moves mesh cleanly
    bpy.context.scene.frame_set(0)
    dg0 = bpy.context.evaluated_depsgraph_get()
    m0 = mesh.evaluated_get(dg0).to_mesh()
    co0 = [v.co.copy() for v in m0.vertices]
    mesh.evaluated_get(dg0).to_mesh_clear()

    bpy.context.scene.frame_set(15)
    dg15 = bpy.context.evaluated_depsgraph_get()
    m15 = mesh.evaluated_get(dg15).to_mesh()
    max_delta = max((m15.vertices[i].co - co0[i]).length for i in range(len(co0)))
    mesh.evaluated_get(dg15).to_mesh_clear()
    assert 0.02 < max_delta < 1.5, f"Unexpected walk vertex delta: {max_delta}"

    # 2. Reimport FBX and confirm all 24 bones survive FBX export
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=payload["fbx_path"])
    fbx_arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    assert fbx_arm is not None, "No armature found in reimported FBX"
    fbx_bones = {b.name for b in fbx_arm.data.bones}
    missing_fbx = sorted(expected_bones - fbx_bones)
    assert not missing_fbx, f"Missing bones in reimported FBX: {missing_fbx}"

    print("PHASED_HUMANOID24_OK:" + json.dumps({
        "blend_bone_count": len(blend_bones),
        "fbx_bone_count": len(fbx_bones),
        "max_walk_delta_m": round(float(max_delta), 4),
    }))

elif mode == "verify_mechanical_rigid":
    bpy.ops.wm.open_mainfile(filepath=payload["blend_path"])
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    mesh = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    assert arm is not None and mesh is not None
    bones = {b.name for b in arm.data.bones}
    assert {"RootBase", "MainBody", "MovablePart1", "MovablePart2"}.issubset(bones), bones

    non_rigid = 0
    unweighted = 0
    for v in mesh.data.vertices:
        gs = [g.weight for g in v.groups if g.weight >= 0.001]
        if not gs:
            unweighted += 1
        elif len(gs) != 1 or gs[0] < 0.999:
            non_rigid += 1
    assert unweighted == 0, f"Unweighted mechanical verts: {unweighted}"
    assert non_rigid == 0, f"Non-rigid blended mechanical verts: {non_rigid}"

    # RootBase stays static while MovablePart1 rotates during animation
    bpy.context.scene.frame_set(0)
    bpy.context.view_layer.update()
    root_t0 = arm.pose.bones["RootBase"].tail.copy()
    part_t0 = arm.pose.bones["MovablePart1"].tail.copy()

    bpy.context.scene.frame_set(16)
    bpy.context.view_layer.update()
    root_t16 = arm.pose.bones["RootBase"].tail.copy()
    part_t16 = arm.pose.bones["MovablePart1"].tail.copy()

    assert (root_t16 - root_t0).length < 1e-4, f"RootBase moved unexpectedly: {(root_t16 - root_t0).length}"
    assert (part_t16 - part_t0).length > 0.01, f"MovablePart1 did not articulate: {(part_t16 - part_t0).length}"

    print("PHASED_MECH_OK:" + json.dumps({
        "bones": len(bones),
        "verts": len(mesh.data.vertices),
        "non_rigid": non_rigid,
        "part_motion_m": round(float((part_t16 - part_t0).length), 4),
    }))
'''


def _run_blender_inspect(payload: dict) -> dict:
    blender_bin = find_blender_executable()
    assert blender_bin is not None, "Blender binary required"
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
        tf.write(BLENDER_INSPECT_SCRIPT)
        sp = tf.name
    try:
        proc = subprocess.run(
            [blender_bin, "--background", "--factory-startup", "--python-exit-code", "1", "--python", sp, "--", json.dumps(payload)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise AssertionError(f"Blender inspection failed:\nSTDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-1500:]}")
        return {"stdout": proc.stdout, "stderr": proc.stderr}
    finally:
        if os.path.exists(sp):
            os.unlink(sp)


class TestPhaseDMultiTrackAndHumanoidExtra(unittest.TestCase):
    def test_humanoid_extra_bones_preserved_in_blend_and_fbx(self):
        apose_glb = os.path.join(FIXTURES_DIR, "fixture_canonical_apose.glb")
        prop = propose_skeleton_for_mesh(apose_glb, template_type="humanoid")
        graph = SkeletonGraph.from_dict(prop["joints_graph"], default_rig_type="humanoid")
        head_bone = graph.get_bone("Head")
        self.assertIsNotNone(head_bone)
        hz = float(head_bone.head[2])
        hy = float(head_bone.head[1])

        graph.add_child_bone("Head", "LeftEye", head_pos=[0.04, hy - 0.06, hz + 0.06], tail_pos=[0.04, hy - 0.12, hz + 0.06], role="eye", side="left", connect=False)
        graph.add_child_bone("Head", "RightEye", head_pos=[-0.04, hy - 0.06, hz + 0.06], tail_pos=[-0.04, hy - 0.12, hz + 0.06], role="eye", side="right", connect=False)
        graph.add_child_bone("Head", "Jaw", head_pos=[0.0, hy - 0.03, hz + 0.01], tail_pos=[0.0, hy - 0.11, hz - 0.03], role="jaw", side="center", connect=False)
        graph.add_chain("Hips", "Tail", num_segments=2, direction=(0.0, 1.0, -0.2), total_length=0.32, role="tail")

        self.assertEqual(graph.rig_type, "humanoid")
        self.assertEqual(len(graph.bones), 24)
        self.assertTrue(MECANIM_REQUIRED_SET.issubset({b.name for b in graph.bones}))

        with tempfile.TemporaryDirectory() as tmpd:
            res = run_rig_and_animate(
                input_glb=apose_glb,
                output_dir=tmpd,
                prefix="test_hum24",
                rig_type="humanoid",
                animation="walk",
                joints_graph=graph.to_dict(),
                joints_origin="auto+corretto",
            )
            man = res["manifest_data"]
            self.assertEqual(man["resolved_rig_type"], "humanoid")
            self.assertEqual(man["asset_track"], "humanoid")
            self.assertEqual(len(man["bones"]), 24)
            expected_extra = {"LeftEye", "RightEye", "Jaw", "Tail_1", "Tail_2"}
            self.assertTrue(expected_extra.issubset(set(man["bones"])))
            self.assertEqual(set(man["extra_bones"]), expected_extra)
            self.assertEqual(man["weighted_vertices"], man["vertex_count"])

            out = _run_blender_inspect({
                "mode": "verify_humanoid_24",
                "blend_path": res["blender_blend"],
                "fbx_path": res["unity_fbx"],
                "expected_bones": [b.name for b in graph.bones],
            })
            line = next(ln for ln in out["stdout"].splitlines() if ln.startswith("PHASED_HUMANOID24_OK:"))
            stats = json.loads(line.split("PHASED_HUMANOID24_OK:", 1)[1])
            self.assertEqual(stats["blend_bone_count"], 24)
            self.assertEqual(stats["fbx_bone_count"], 24)
            self.assertGreater(stats["max_walk_delta_m"], 0.02)

    def test_multitrack_routing_and_mechanical_rigid_skinning(self):
        sword_glb = os.path.join(FIXTURES_DIR, "fixture_rigid_sword_chair.glb")
        with tempfile.TemporaryDirectory() as tmpd:
            # 1. Static prop track
            st_res = run_rig_and_animate(
                input_glb=sword_glb,
                output_dir=os.path.join(tmpd, "prop_static"),
                prefix="test_prop_static",
                rig_type="prop_static",
                animation="walk",
            )
            st_man = st_res["manifest_data"]
            self.assertFalse(st_man["has_skeleton"])
            self.assertEqual(st_man["resolved_rig_type"], "none")
            self.assertEqual(st_man["asset_track"], "prop_static")
            self.assertEqual(st_man["bones"], [])

            # 2. Mechanical prop track (rigid weights, zero organic blend)
            mech_res = run_rig_and_animate(
                input_glb=sword_glb,
                output_dir=os.path.join(tmpd, "prop_mech"),
                prefix="test_prop_mech",
                rig_type="prop_mechanical",
                animation="walk",
            )
            m_man = mech_res["manifest_data"]
            self.assertEqual(m_man["resolved_rig_type"], "generic")
            self.assertEqual(m_man["template_type"], "mechanical_prop")
            self.assertEqual(m_man["asset_track"], "prop_mechanical")
            self.assertEqual(len(m_man["bones"]), 4)
            self.assertEqual(m_man["weighted_vertices"], m_man["vertex_count"])

            out = _run_blender_inspect({
                "mode": "verify_mechanical_rigid",
                "blend_path": mech_res["blender_blend"],
            })
            line = next(ln for ln in out["stdout"].splitlines() if ln.startswith("PHASED_MECH_OK:"))
            stats = json.loads(line.split("PHASED_MECH_OK:", 1)[1])
            self.assertEqual(stats["non_rigid"], 0)
            self.assertGreater(stats["part_motion_m"], 0.01)

    def test_pose_severity_analyzer_and_bind_pose_normalization(self):
        # 1. Pure pose severity unit checks
        canonical = analyze_humanoid_pose_severity(
            joints={
                "Hips": [0.0, 0.0, 0.90],
                "LeftUpperArm": [0.20, 0.0, 1.40],
                "LeftHand": [0.45, 0.0, 1.15],
                "RightUpperArm": [-0.20, 0.0, 1.40],
                "RightHand": [-0.45, 0.0, 1.15],
                "LeftFoot": [0.10, 0.0, 0.02],
                "RightFoot": [-0.10, 0.0, 0.02],
            },
            height=1.80,
            pinned_limbs=[],
            missing_roles=[],
            has_two_legs=True,
            z_min=0.0,
        )
        self.assertEqual(canonical["pose_severity"], "canonical")
        self.assertFalse(canonical["bind_pose_normalization_recommended"])
        self.assertFalse(canonical["recommend_generic_fallback"])

        moderate = analyze_humanoid_pose_severity(
            joints={
                "Hips": [0.0, 0.0, 0.90],
                "LeftUpperArm": [0.20, 0.0, 1.40],
                "LeftHand": [0.25, -0.30, 1.40],
                "RightUpperArm": [-0.20, 0.0, 1.40],
                "RightHand": [-0.45, 0.0, 1.15],
                "LeftFoot": [0.10, 0.0, 0.02],
                "RightFoot": [-0.10, 0.0, 0.02],
            },
            height=1.80,
            pinned_limbs=[],
            missing_roles=[],
            has_two_legs=True,
            z_min=0.0,
        )
        self.assertEqual(moderate["pose_severity"], "moderate_dynamic")
        self.assertTrue(moderate["bind_pose_normalization_recommended"])
        self.assertFalse(moderate["recommend_generic_fallback"])

        extreme = analyze_humanoid_pose_severity(
            joints={
                "Hips": [0.0, 0.0, 0.35],
                "LeftUpperArm": [0.20, 0.0, 1.40],
                "LeftHand": [0.22, 0.0, 1.80],
                "RightUpperArm": [-0.20, 0.0, 1.40],
                "RightHand": [-0.22, 0.0, 1.00],
            },
            height=1.80,
            pinned_limbs=["left_arm", "right_arm"],
            missing_roles=[],
            has_two_legs=True,
            z_min=0.0,
        )
        self.assertEqual(extreme["pose_severity"], "extreme_pose")
        self.assertTrue(extreme["recommend_generic_fallback"])

        # 2. Real fixture integration + opt-in bind-pose normalization
        arm_fwd = os.path.join(FIXTURES_DIR, "fixture_arm_forward.glb")
        est = estimate_humanoid_joints(arm_fwd)
        self.assertEqual(est["riggability"]["asset_track"], "humanoid")
        self.assertEqual(est["riggability"]["pose_analysis"]["pose_severity"], "moderate_dynamic")
        self.assertTrue(est["riggability"]["pose_analysis"]["bind_pose_normalization_recommended"])

        with tempfile.TemporaryDirectory() as tmpd:
            norm_res = run_rig_and_animate(
                input_glb=arm_fwd,
                output_dir=tmpd,
                prefix="test_norm_bind",
                rig_type="humanoid",
                animation="walk",
                normalize_bind_pose=True,
            )
            man = norm_res["manifest_data"]
            self.assertTrue(man["bind_pose_normalization"]["applied"])
            self.assertEqual(man["weighted_vertices"], man["vertex_count"])
            self.assertGreater(os.path.getsize(norm_res["unity_fbx"]), 1000)


if __name__ == "__main__":
    unittest.main()
