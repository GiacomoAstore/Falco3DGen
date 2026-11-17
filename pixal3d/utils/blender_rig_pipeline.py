"""
Headless Blender pipeline for Pixal3D:
1. Imports a generated PBR .glb mesh and normalizes scale, origin, and orientation.
2. Builds either a Unity Mecanim-compatible Humanoid armature or a Prop pivot rig.
3. Computes skinning weights (ARMATURE_AUTO with analytical distance-to-bone fallback).
4. Bakes procedural loopable animations (walk, run, idle, jump, wave, spin).
5. Exports animated .glb (web preview), Unity .fbx (embedded textures), and .blend.

Usage:
    blender --background --python pixal3d/utils/blender_rig_pipeline.py -- \
        --input_glb input.glb --output_dir ./exports --prefix asset --rig_type humanoid --animation walk
"""

import argparse
import json
import math
import os
import sys

import bpy
import mathutils
from mathutils import Vector
from mathutils.geometry import intersect_point_line


ANIMATION_PRESETS = ("walk", "run", "idle", "jump", "wave", "spin", "combat")
RIG_TYPES = ("humanoid", "prop")


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Pixal3D Headless Blender Auto-Rig & Animation Exporter")
    parser.add_argument("--input_glb", required=True, help="Path to input .glb file")
    parser.add_argument("--output_dir", required=True, help="Directory for exported files")
    parser.add_argument("--prefix", default="pixal3d_asset", help="Output filename prefix")
    parser.add_argument("--rig_type", choices=RIG_TYPES, default="humanoid", help="Armature preset")
    parser.add_argument("--animation", choices=ANIMATION_PRESETS, default="walk", help="Animation preset")
    parser.add_argument("--joints_json", default=None, help="Optional path to computed 3D joints JSON")
    parser.add_argument("--anim_speed", type=float, default=1.0, help="Animation speed multiplier")
    parser.add_argument("--torso_dynamics", type=float, default=1.0, help="Torso & spine counter-rotation dynamics")
    parser.add_argument("--hip_bounce", type=float, default=1.0, help="Hip bounce & lateral sway dynamics")
    parser.add_argument("--head_stabilization", type=float, default=1.0, help="Head stabilization & gaze tracking")
    parser.add_argument("--arm_amplitude", type=float, default=1.0, help="Arm swing arc amplitude multiplier")
    parser.add_argument("--rebake_only", action="store_true", help="Only re-bake animation on an existing rigged GLB")
    return parser.parse_args(argv)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_active_single(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def pack_all_images():
    for img in bpy.data.images:
        if img.source in {"FILE", "GENERATED"} and img.packed_file is None:
            try:
                img.pack()
            except Exception:
                pass
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass


def import_and_prepare_mesh(input_glb: str, target_height: float):
    if not os.path.isfile(input_glb):
        raise FileNotFoundError(f"Input GLB not found: {input_glb}")

    bpy.ops.import_scene.gltf(filepath=os.path.abspath(input_glb))
    pack_all_images()

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh objects found in GLB: {input_glb}")

    # Clear parent empties while preserving world transforms
    for obj in meshes:
        if obj.parent is not None:
            set_active_single(obj)
            bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")

    # Remove non-mesh helper objects imported from glTF
    for obj in list(bpy.context.scene.objects):
        if obj.type != "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    # Join all meshes into a single skinnable mesh
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()

    mesh_obj = bpy.context.view_layer.objects.active
    mesh_obj.name = "Pixal3D_Mesh"

    set_active_single(mesh_obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    verts = mesh_obj.data.vertices
    if len(verts) == 0:
        raise RuntimeError("Imported mesh has zero vertices.")

    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)

    center_x = 0.5 * (min_x + max_x)
    center_y = 0.5 * (min_y + max_y)
    height = max(max_z - min_z, 1e-4)
    scale = target_height / height

    offset = Vector((-center_x, -center_y, -min_z))
    for v in verts:
        v.co = (v.co + offset) * scale
    mesh_obj.data.update()

    # Recompute normalized bounds
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    bounds = {
        "min_x": min(xs),
        "max_x": max(xs),
        "min_y": min(ys),
        "max_y": max(ys),
        "min_z": min(zs),
        "max_z": max(zs),
        "width_x": max(xs) - min(xs),
        "depth_y": max(ys) - min(ys),
        "height_z": max(zs) - min(zs),
        "transform_meta": {
            "center_x": center_x,
            "center_y": center_y,
            "min_z": min_z,
            "scale": scale,
            "target_height": target_height,
        },
    }
    return mesh_obj, bounds


def _add_edit_bone(arm_data, name, head, tail, parent_name=None, connect=False, roll_target=None):
    eb = arm_data.edit_bones.new(name)
    eb.head = Vector(head)
    tail_vec = Vector(tail)
    if (tail_vec - eb.head).length < 1e-4:
        tail_vec = eb.head + Vector((0.0, 0.0, 0.05))
    eb.tail = tail_vec
    if parent_name is not None:
        eb.parent = arm_data.edit_bones[parent_name]
        eb.use_connect = connect
    if roll_target is not None:
        eb.align_roll(Vector(roll_target))
    return eb


def _estimate_arm_pose(mesh_obj, bounds):
    """Estimate shoulder and hand offsets from upper-torso geometry so both T-pose and A-pose meshes align cleanly."""
    h = bounds["height_z"]
    half_w = 0.5 * bounds["width_x"]

    shoulder_x = max(0.11 * h, min(0.20 * h, 0.30 * bounds["width_x"]))
    hand_x = max(shoulder_x + 0.14 * h, min(0.46 * h, max(half_w * 0.88, shoulder_x + 0.18 * h)))
    hand_z = 0.52 * h
    hand_y = 0.0

    # Sample outer arm vertices (between chest and head bottom) to adapt hand height & forward angle
    outer_verts = [
        v.co for v in mesh_obj.data.vertices
        if (0.38 * h <= v.co.z <= 0.84 * h) and (abs(v.co.x) >= shoulder_x * 1.15)
    ]
    if len(outer_verts) >= 12:
        max_abs_x = max(abs(v.x) for v in outer_verts)
        tip_verts = [v for v in outer_verts if abs(v.x) >= max_abs_x * 0.82]
        if tip_verts:
            hand_x = max(shoulder_x + 0.12 * h, min(max_abs_x * 0.96, 0.55 * h))
            avg_z = sum(v.z for v in tip_verts) / len(tip_verts)
            hand_z = max(0.35 * h, min(0.80 * h, avg_z))
            avg_y = sum(v.y for v in tip_verts) / len(tip_verts)
            hand_y = max(-0.20 * h, min(0.20 * h, avg_y))

    shoulder_z = 0.77 * h
    elbow_x = 0.5 * (shoulder_x + hand_x)
    elbow_z = 0.5 * (shoulder_z + hand_z)
    elbow_y = 0.5 * hand_y + 0.015 * h
    return shoulder_x, shoulder_z, elbow_x, elbow_y, elbow_z, hand_x, hand_y, hand_z


def build_humanoid_armature(mesh_obj, bounds, joints_dict=None):
    h = bounds["height_z"]
    meta = bounds.get("transform_meta", {})
    cx = meta.get("center_x", 0.0)
    cy = meta.get("center_y", 0.0)
    min_z = meta.get("min_z", 0.0)
    sc = meta.get("scale", 1.0)

    def to_vec(raw_tuple_or_vec):
        if raw_tuple_or_vec is None:
            return None
        return Vector((
            (raw_tuple_or_vec[0] - cx) * sc,
            (raw_tuple_or_vec[1] - cy) * sc,
            (raw_tuple_or_vec[2] - min_z) * sc,
        ))

    norm_joints = {}
    if joints_dict and isinstance(joints_dict, dict):
        for k, v in joints_dict.items():
            try:
                norm_joints[k] = to_vec(v)
            except Exception:
                pass

    hip_x = max(0.065 * h, min(0.13 * h, 0.16 * bounds["width_x"]))
    shoulder_x, shoulder_z, elbow_x, elbow_y, elbow_z, hand_x, hand_y, hand_z = _estimate_arm_pose(mesh_obj, bounds)

    arm_data = bpy.data.armatures.new("Pixal3D_Humanoid_Data")
    arm_obj = bpy.data.objects.new("Pixal3D_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    set_active_single(arm_obj)

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        # 1. Central spine hierarchy (Unity Mecanim compatible names, facing -Y)
        hips_head = norm_joints.get("Hips") or Vector((0.0, 0.0, 0.50 * h))
        spine_head = norm_joints.get("Spine") or Vector((0.0, 0.0, 0.56 * h))
        chest_head = norm_joints.get("Chest") or Vector((0.0, 0.0, 0.67 * h))
        neck_head = norm_joints.get("Neck") or Vector((0.0, 0.0, 0.79 * h))
        head_head = norm_joints.get("Head") or Vector((0.0, 0.0, 0.85 * h))
        head_tail = head_head + Vector((0.0, 0.0, max(0.10 * h, bounds["max_z"] - head_head.z)))

        _add_edit_bone(arm_data, "Hips", hips_head, spine_head, roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Spine", spine_head, chest_head, parent_name="Hips", connect=True, roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Chest", chest_head, neck_head, parent_name="Spine", connect=True, roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Neck", neck_head, head_head, parent_name="Chest", connect=True, roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Head", head_head, head_tail, parent_name="Neck", connect=True, roll_target=(0.0, -1.0, 0.0))

        # 2. Left & Right Limbs (pose-aware with independent coordinates)
        for side, sign in (("Left", 1.0), ("Right", -1.0)):
            sh_joint = norm_joints.get(f"{side}Shoulder")
            ua_joint = norm_joints.get(f"{side}UpperArm")
            la_joint = norm_joints.get(f"{side}LowerArm")
            hd_joint = norm_joints.get(f"{side}Hand")

            sh_head = chest_head + Vector((sign * 0.04 * h, 0.0, 0.0))
            sh_tail = sh_joint or ua_joint or Vector((sign * shoulder_x, 0.0, shoulder_z))
            ua_head = sh_tail
            la_head = la_joint or Vector((sign * elbow_x, elbow_y, elbow_z))
            hd_head = hd_joint or Vector((sign * hand_x, hand_y, hand_z))
            hd_tail = hd_head + Vector((sign * 0.06 * h, 0.0, -0.02 * h))

            _add_edit_bone(arm_data, f"{side}Shoulder", sh_head, sh_tail, parent_name="Chest", connect=False, roll_target=(0.0, 0.0, 1.0))
            _add_edit_bone(arm_data, f"{side}UpperArm", ua_head, la_head, parent_name=f"{side}Shoulder", connect=True, roll_target=(0.0, 0.0, 1.0))
            _add_edit_bone(arm_data, f"{side}LowerArm", la_head, hd_head, parent_name=f"{side}UpperArm", connect=True, roll_target=(0.0, 0.0, 1.0))
            _add_edit_bone(arm_data, f"{side}Hand", hd_head, hd_tail, parent_name=f"{side}LowerArm", connect=True, roll_target=(0.0, 0.0, 1.0))

            ul_joint = norm_joints.get(f"{side}UpperLeg")
            ll_joint = norm_joints.get(f"{side}LowerLeg")
            ft_joint = norm_joints.get(f"{side}Foot")

            ul_head = ul_joint or Vector((sign * hip_x, 0.0, hips_head.z - 0.01 * h))
            ll_head = ll_joint or Vector((sign * hip_x, 0.0, 0.27 * h))
            ft_head = ft_joint or Vector((sign * hip_x, 0.0, 0.06 * h))
            ft_tail = ft_head + Vector((0.0, -0.09 * h, -0.05 * h))

            _add_edit_bone(arm_data, f"{side}UpperLeg", ul_head, ll_head, parent_name="Hips", connect=False, roll_target=(0.0, 1.0, 0.0))
            _add_edit_bone(arm_data, f"{side}LowerLeg", ll_head, ft_head, parent_name=f"{side}UpperLeg", connect=True, roll_target=(0.0, 1.0, 0.0))
            _add_edit_bone(arm_data, f"{side}Foot", ft_head, ft_tail, parent_name=f"{side}LowerLeg", connect=True, roll_target=(0.0, 0.0, 1.0))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    return arm_obj


def build_prop_armature(bounds):
    h = bounds["height_z"]
    arm_data = bpy.data.armatures.new("Pixal3D_Prop_Data")
    arm_obj = bpy.data.objects.new("Pixal3D_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    set_active_single(arm_obj)

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        _add_edit_bone(arm_data, "Root", (0.0, 0.0, 0.0), (0.0, 0.0, 0.20 * h),
                       roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Pivot", (0.0, 0.0, 0.20 * h), (0.0, 0.0, 0.75 * h),
                       parent_name="Root", connect=True, roll_target=(0.0, -1.0, 0.0))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    return arm_obj


def assign_prop_weights(mesh_obj, arm_obj):
    mesh_obj.parent = arm_obj
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in mesh_obj.modifiers)
    if not has_arm_mod:
        mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj

    mesh_obj.vertex_groups.clear()
    mesh_obj.vertex_groups.new(name="Root")
    pivot_vg = mesh_obj.vertex_groups.new(name="Pivot")
    all_indices = [v.index for v in mesh_obj.data.vertices]
    pivot_vg.add(all_indices, 1.0, "REPLACE")
    return len(all_indices), False


def assign_analytical_weights(mesh_obj, arm_obj, bounds, max_influences=4):
    """Smooth Gaussian distance-to-bone-segment weights capped at 4 influences for GPU/Unity skinning."""
    mesh_obj.parent = arm_obj
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in mesh_obj.modifiers)
    if not has_arm_mod:
        mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj

    mesh_obj.vertex_groups.clear()
    bones_info = []
    for bone in arm_obj.data.bones:
        if not bone.use_deform:
            continue
        vg = mesh_obj.vertex_groups.new(name=bone.name)
        seg_len = max((bone.tail_local - bone.head_local).length, 0.02 * bounds["height_z"])
        sigma = max(0.065 * bounds["height_z"], 0.65 * seg_len)
        bones_info.append((vg, bone.head_local.copy(), bone.tail_local.copy(), 2.0 * sigma * sigma))

    arm_inv = arm_obj.matrix_world.inverted()
    mesh_world = mesh_obj.matrix_world
    weighted_count = 0

    arm_bone_names = {
        "LeftUpperArm", "LeftLowerArm", "LeftHand",
        "RightUpperArm", "RightLowerArm", "RightHand"
    }
    torso_half_width = 0.20 * bounds["height_z"]
    torso_z_min = 0.28 * bounds["height_z"]
    torso_z_max = 0.82 * bounds["height_z"]

    for v in mesh_obj.data.vertices:
        p = arm_inv @ (mesh_world @ v.co)
        is_central_torso = (abs(p.x) < torso_half_width) and (torso_z_min < p.z < torso_z_max)
        scored = []
        for vg, head, tail, two_sigma_sq in bones_info:
            if is_central_torso and vg.name in arm_bone_names:
                # Enforce zero-bleed: arm bones must not influence central torso vertices
                continue
            _, t = intersect_point_line(p, head, tail)
            t = max(0.0, min(1.0, t))
            closest = head.lerp(tail, t)
            d_sq = (p - closest).length_squared
            w = math.exp(-d_sq / two_sigma_sq)
            scored.append((w, vg))

        scored.sort(key=lambda item: item[0], reverse=True)
        top = scored[:max_influences]
        total = sum(w for w, _ in top)
        if total <= 1e-8:
            top[0][1].add([v.index], 1.0, "REPLACE")
        else:
            for w, vg in top:
                norm_w = w / total
                if norm_w >= 0.01:
                    vg.add([v.index], norm_w, "REPLACE")
        weighted_count += 1

    return weighted_count


def skin_mesh_to_armature(mesh_obj, arm_obj, bounds, rig_type: str):
    if rig_type == "prop":
        return assign_prop_weights(mesh_obj, arm_obj)

    # Try Blender automatic bone-heat weighting first
    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    used_fallback = False
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except Exception:
        used_fallback = True

    verts = mesh_obj.data.vertices
    weighted_verts = sum(1 for v in verts if len(v.groups) > 0)
    if used_fallback or weighted_verts < max(1, int(0.25 * len(verts))):
        used_fallback = True
        weighted_verts = assign_analytical_weights(mesh_obj, arm_obj, bounds)

    return weighted_verts, used_fallback


def _set_bone_pose(arm_obj, bone_name, frame, rot_xyz=None, loc_xyz=None):
    pbone = arm_obj.pose.bones.get(bone_name)
    if pbone is None:
        return
    pbone.rotation_mode = "XYZ"
    if rot_xyz is not None:
        pbone.rotation_euler = rot_xyz
        pbone.keyframe_insert(data_path="rotation_euler", frame=frame)
    if loc_xyz is not None:
        pbone.location = loc_xyz
        pbone.keyframe_insert(data_path="location", frame=frame)


def generate_animation(arm_obj, rig_type: str, animation: str, bounds, anim_params: dict = None):
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start = 0
    scene.frame_end = 59

    anim_params = anim_params or {}

    set_active_single(arm_obj)
    bpy.ops.object.mode_set(mode="POSE")
    try:
        if arm_obj.animation_data is None:
            arm_obj.animation_data_create()
        action = bpy.data.actions.new(name=f"{animation}_action")
        arm_obj.animation_data.action = action

        for pbone in arm_obj.pose.bones:
            pbone.rotation_mode = "XYZ"
            pbone.rotation_euler = (0.0, 0.0, 0.0)
            pbone.location = (0.0, 0.0, 0.0)

        h = bounds["height_z"]

        if rig_type == "prop":
            _animate_prop(arm_obj, animation, h)
        else:
            _animate_humanoid(arm_obj, animation, h, anim_params=anim_params)

        # Smooth all F-Curves with Auto-Bezier handles for seamless loops
        if arm_obj.animation_data and arm_obj.animation_data.action:
            for fc in arm_obj.animation_data.action.fcurves:
                for pt in fc.keyframe_points:
                    pt.interpolation = 'BEZIER'
                    pt.handle_left_type = 'AUTO'
                    pt.handle_right_type = 'AUTO'
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


def _animate_prop(arm_obj, animation: str, h: float):
    frames = [0, 15, 30, 45, 60]
    if animation == "spin":
        for f in frames:
            angle = 2.0 * math.pi * (f / 60.0)
            _set_bone_pose(arm_obj, "Pivot", f, rot_xyz=(0.0, 0.0, angle),
                           loc_xyz=(0.0, 0.0, 0.03 * h * math.sin(2.0 * angle)))
    elif animation == "jump":
        poses = {
            0: ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            12: ((0.08, 0.0, 0.0), (0.0, 0.0, -0.04 * h)),
            28: ((-0.05, 0.0, 0.0), (0.0, 0.0, 0.25 * h)),
            44: ((0.06, 0.0, 0.0), (0.0, 0.0, -0.03 * h)),
            60: ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        }
        for f, (rot, loc) in poses.items():
            _set_bone_pose(arm_obj, "Pivot", f, rot_xyz=rot, loc_xyz=loc)
    else:
        # idle / walk / run / wave fallback for prop: gentle bob + subtle tilt
        for i, f in enumerate(frames):
            t = 2.0 * math.pi * (i / 4.0)
            _set_bone_pose(
                arm_obj, "Pivot", f,
                rot_xyz=(0.05 * math.sin(t), 0.04 * math.cos(t), 0.08 * math.sin(t)),
                loc_xyz=(0.0, 0.0, 0.03 * h * math.sin(t)),
            )


def _animate_humanoid(arm_obj, animation: str, h: float, anim_params: dict = None):
    # Note on bone axes set in build_humanoid_armature:
    # Spine/Chest/Neck/Head: local +Y = up (+Z world), local +Z = front (-Y world), local +X = left (+X world)
    #   -> +rot_x nods forward (-Y world); +rot_y twists left; +rot_z tilts side-to-side
    # Legs: local +Y = down (-Z world), local +Z = back (+Y world), local +X = left (+X world)
    #   -> -rot_x swings leg forward (-Y world); +rot_x swings leg back (+Y world) & bends knee backward
    # Arms: local +Y = outward, local +Z = up (+Z world)
    #   -> LeftArm (+X): local +X = front (-Y world); +rot_z swings forward (-Y), -rot_z back; +rot_x raises/lowers
    #   -> RightArm (-X): local +X = back (+Y world); -rot_z swings forward (-Y), +rot_z back; -rot_x lowers
    anim_params = anim_params or {}
    torso_mult = anim_params.get("torso_dynamics", 1.0)
    hip_mult = anim_params.get("hip_bounce", 1.0)
    head_mult = anim_params.get("head_stabilization", 1.0)
    arm_mult = anim_params.get("arm_amplitude", 1.0)
    speed_mult = anim_params.get("anim_speed", 1.0)

    # Dense keyframe sampling (every 2 frames over 60 frames = 31 keyframes)
    step_frames = list(range(0, 61, 2))

    if animation in ("walk", "run"):
        is_run = animation == "run"
        cycles = (2.0 if is_run else 1.0) * speed_mult
        leg_amp = (0.65 if is_run else 0.44) * arm_mult
        knee_amp = 1.05 if is_run else 0.60
        arm_amp = (0.75 if is_run else 0.42) * arm_mult
        elbow_base = 1.20 if is_run else 0.35
        # Biomechanical double-frequency bounce and lateral sway
        bounce_amp = (0.040 * h if is_run else 0.024 * h) * hip_mult
        sway_amp = (0.015 * h if is_run else 0.012 * h) * hip_mult
        lean_forward = 0.14 if is_run else 0.04

        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            phase2 = 2.0 * phase
            s2 = math.sin(phase2)
            c2 = math.cos(phase2)

            # 1. HIPS: vertical double bounce + lateral weight sway + yaw/roll
            bounce = (abs(c2) - 0.5) * bounce_amp
            sway = s * sway_amp
            hip_yaw = s * (0.12 * hip_mult)
            hip_roll = s2 * (0.05 * hip_mult)
            hip_pitch = lean_forward + c2 * 0.02
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(hip_pitch, hip_yaw, hip_roll),
                           loc_xyz=(sway, 0.0, bounce))

            # 2. SPINE & CHEST: counter-torsion & forward/back flexion
            spine_yaw = -s * (0.07 * torso_mult)
            spine_pitch = 0.03 + c2 * 0.02
            spine_roll = -s * (0.03 * torso_mult)
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(spine_pitch, spine_yaw, spine_roll))

            chest_yaw = -s * (0.13 * torso_mult)
            chest_pitch = 0.02 + c2 * 0.03
            chest_roll = -s * (0.05 * torso_mult)
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(chest_pitch, chest_yaw, chest_roll))

            # 3. NECK & HEAD: active stabilization with reflex lag
            neck_pitch = -c2 * 0.025
            neck_yaw = math.sin(phase - 0.2) * (0.04 * head_mult)
            _set_bone_pose(arm_obj, "Neck", f, rot_xyz=(neck_pitch, neck_yaw, 0.0))

            head_yaw = math.sin(phase - 0.45) * (0.08 * head_mult)
            head_pitch = -c2 * 0.03 * head_mult
            head_tilt = s * (0.025 * head_mult)
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(head_pitch, head_yaw, head_tilt))

            # 4. SHOULDERS: subtle roll with arm stride
            _set_bone_pose(arm_obj, "LeftShoulder", f, rot_xyz=(0.02 * c, -s * 0.04, 0.0))
            _set_bone_pose(arm_obj, "RightShoulder", f, rot_xyz=(-0.02 * c, s * 0.04, 0.0))

            # 5. ARMS: counter-swing with dynamic elbow and wrist lag
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.06 + 0.04 * c, 0.0, -arm_amp * s))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(0.0, 0.0, elbow_base + 0.25 * max(0.0, -s) * arm_mult))
            _set_bone_pose(arm_obj, "LeftHand", f, rot_xyz=(0.0, 0.0, 0.08 * c))

            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(-0.06 - 0.04 * c, 0.0, -arm_amp * s))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.0, 0.0, -(elbow_base + 0.25 * max(0.0, s) * arm_mult)))
            _set_bone_pose(arm_obj, "RightHand", f, rot_xyz=(0.0, 0.0, -0.08 * c))

            # 6. LEGS: hip swing + knee lift + heel-toe contact
            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(-leg_amp * s, -s * 0.03, 0.0))
            l_knee = knee_amp * max(0.04, -c) + 0.12 * max(0.0, s)
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(l_knee, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftFoot", f, rot_xyz=(0.22 * s, 0.0, 0.0))

            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(leg_amp * s, s * 0.03, 0.0))
            r_knee = knee_amp * max(0.04, c) + 0.12 * max(0.0, -s)
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(r_knee, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightFoot", f, rot_xyz=(-0.22 * s, 0.0, 0.0))

    elif animation == "idle":
        cycles = 1.0 * speed_mult
        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            s_slow = math.sin(0.5 * phase)

            # Subtle breathing expansion & weight shifting
            hips_sway = 0.008 * h * s_slow * hip_mult
            hips_breath = 0.004 * h * s
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(0.01 * s, 0.03 * s_slow, 0.015 * c),
                           loc_xyz=(hips_sway, 0.0, hips_breath))

            # Chest breathes (inhale/exhale)
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(-0.02 * s, 0.01 * s_slow, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.05 * s * torso_mult, 0.0, 0.01 * c))

            # Head looks naturally, subtle awareness
            _set_bone_pose(arm_obj, "Neck", f, rot_xyz=(0.02 * s, 0.03 * s_slow, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.04 * s, 0.09 * s_slow * head_mult, 0.02 * c))

            # Relaxed arms hanging with gentle breath pulse
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.06 + 0.02 * s, 0.0, 0.04 * c))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(0.0, 0.0, 0.12 + 0.03 * s))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(-0.06 - 0.02 * s, 0.0, -0.04 * c))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.0, 0.0, -0.12 - 0.03 * s))

    elif animation == "combat":
        cycles = 1.0 * speed_mult
        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            # Martial guard: bent stance, alert head, ready fists
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(0.14, 0.08 * s, 0.0),
                           loc_xyz=(0.01 * h * s, 0.0, -0.06 * h + 0.015 * h * abs(s)))
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(0.08, -0.06 * s, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(0.06, -0.08 * s, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(-0.08, 0.04 * s, 0.0))

            # Guarded arms
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.35, -0.20, -0.45 + 0.05 * s))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(0.0, 0.0, 1.35 + 0.08 * c))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(-0.35, 0.20, -0.35 - 0.05 * s))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.0, 0.0, -1.20 - 0.08 * c))

            # Staggered legs
            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(-0.25, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(0.42, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(0.15, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(0.35, 0.0, 0.0))

    elif animation == "jump":
        keyframes = {
            0: {"hips_loc": (0.0, 0.0, 0.0), "hips_rot": (0.0, 0.0, 0.0), "knee": 0.05, "leg": -0.02, "arm_raise": 0.0, "chest_pitch": 0.0},
            12: {"hips_loc": (0.0, 0.0, -0.10 * h), "hips_rot": (0.24, 0.0, 0.0), "knee": 0.85, "leg": -0.45, "arm_raise": -0.35, "chest_pitch": 0.15},
            28: {"hips_loc": (0.0, 0.0, 0.28 * h), "hips_rot": (-0.08, 0.0, 0.0), "knee": 0.40, "leg": -0.22, "arm_raise": 0.75, "chest_pitch": -0.10},
            44: {"hips_loc": (0.0, 0.0, -0.09 * h), "hips_rot": (0.20, 0.0, 0.0), "knee": 0.75, "leg": -0.38, "arm_raise": -0.20, "chest_pitch": 0.12},
            60: {"hips_loc": (0.0, 0.0, 0.0), "hips_rot": (0.0, 0.0, 0.0), "knee": 0.05, "leg": -0.02, "arm_raise": 0.0, "chest_pitch": 0.0},
        }
        for f, p in keyframes.items():
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=p["hips_rot"], loc_xyz=p["hips_loc"])
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(0.5 * p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(-0.5 * p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(p["leg"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(p["leg"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(p["knee"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(p["knee"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(-p["arm_raise"], 0.0, 0.25))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(p["arm_raise"], 0.0, -0.25))

    elif animation == "wave":
        for f in step_frames:
            phase = 2.0 * math.pi * (f / 60.0)
            wave = math.sin(2.5 * phase)
            sway = math.sin(phase)
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=(0.0, 0.05 * sway, 0.02 * math.cos(phase)), loc_xyz=(0.01 * h * sway, 0.0, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(0.0, 0.08 * sway, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.02 * wave, 0.12 * sway, 0.04))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.10, 0.0, 0.05 * sway))
            # Dynamic high wave
            _set_bone_pose(arm_obj, "RightShoulder", f, rot_xyz=(0.0, 0.40, 0.0))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.0, -1.05, -0.20))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.0, -0.75 + 0.48 * wave, -0.25))
            _set_bone_pose(arm_obj, "RightHand", f, rot_xyz=(0.0, 0.25 * wave, 0.0))

    elif animation == "spin":
        for f in step_frames:
            t = f / 60.0
            angle = 2.0 * math.pi * t
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=(0.0, angle, 0.0),
                           loc_xyz=(0.0, 0.0, 0.015 * h * math.sin(2.0 * angle)))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.02, 0.05 * math.sin(2 * angle), 0.0))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(-0.10, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.10, 0.0, 0.0))


def export_outputs(arm_obj, mesh_obj, output_dir: str, prefix: str, manifest_info: dict):
    os.makedirs(output_dir, exist_ok=True)
    glb_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_animated.glb"))
    fbx_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_unity.fbx"))
    blend_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_blender.blend"))
    manifest_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_manifest.json"))

    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    # 1. Animated GLB (playable in browser <model-viewer autoplay>)
    bpy.ops.export_scene.gltf(
        filepath=glb_out,
        export_format="GLB",
        export_animations=True,
        export_skins=True,
        export_yup=True,
    )

    # 2. Unity 3D FBX (-Z forward, Y up, no extra leaf bones, embedded PBR textures)
    bpy.ops.export_scene.fbx(
        filepath=fbx_out,
        use_selection=False,
        global_scale=1.0,
        apply_scale_options="FBX_SCALE_UNITS",
        axis_forward="-Z",
        axis_up="Y",
        object_types={"ARMATURE", "MESH"},
        use_armature_deform_only=True,
        add_leaf_bones=False,
        bake_anim=True,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        bake_anim_use_all_actions=False,
        bake_anim_step=1.0,
        bake_anim_simplify_factor=0.0,
        path_mode="COPY",
        embed_textures=True,
    )

    # 3. Native Blender .blend file with packed textures
    pack_all_images()
    bpy.ops.wm.save_as_mainfile(filepath=blend_out)

    manifest_info["outputs"] = {
        "animated_glb": glb_out,
        "unity_fbx": fbx_out,
        "blender_blend": blend_out,
    }
    with open(manifest_out, "w", encoding="utf-8") as f:
        json.dump(manifest_info, f, indent=2)

    return glb_out, fbx_out, blend_out, manifest_out


def main():
    args = parse_args()
    reset_scene()

    anim_params = {
        "anim_speed": getattr(args, "anim_speed", 1.0),
        "torso_dynamics": getattr(args, "torso_dynamics", 1.0),
        "hip_bounce": getattr(args, "hip_bounce", 1.0),
        "head_stabilization": getattr(args, "head_stabilization", 1.0),
        "arm_amplitude": getattr(args, "arm_amplitude", 1.0),
    }

    if getattr(args, "rebake_only", False):
        try:
            bpy.ops.import_scene.gltf(filepath=os.path.abspath(args.input_glb))
            arm_obj = None
            mesh_obj = None
            for obj in bpy.data.objects:
                if obj.type == "ARMATURE" and arm_obj is None:
                    arm_obj = obj
                elif obj.type == "MESH" and mesh_obj is None:
                    mesh_obj = obj

            if arm_obj and mesh_obj:
                print(f"[Blender Rig] Fast rebake on existing armature '{arm_obj.name}' with animation '{args.animation}'")
                bbox_corners = [mesh_obj.matrix_world @ mathutils.Vector(corner) for corner in mesh_obj.bound_box]
                xs = [v.x for v in bbox_corners]
                ys = [v.y for v in bbox_corners]
                zs = [v.z for v in bbox_corners]
                bounds = {
                    "min": (min(xs), min(ys), min(zs)),
                    "max": (max(xs), max(ys), max(zs)),
                    "center": ((min(xs)+max(xs))*0.5, (min(ys)+max(ys))*0.5, (min(zs)+max(zs))*0.5),
                    "height_z": max(zs) - min(zs),
                }
                generate_animation(arm_obj, args.rig_type, args.animation, bounds, anim_params=anim_params)
                manifest = {
                    "blender_version": bpy.app.version_string,
                    "rig_type": args.rig_type,
                    "animation": args.animation,
                    "anim_params": anim_params,
                    "rebake_only": True,
                    "vertex_count": len(mesh_obj.data.vertices),
                    "bones": [b.name for b in arm_obj.data.bones],
                    "bounds_meters": {k: round(v, 4) for k, v in bounds.items() if isinstance(v, (int, float))},
                }
                glb_out, fbx_out, blend_out, manifest_out = export_outputs(
                    arm_obj, mesh_obj, args.output_dir, args.prefix, manifest
                )
                print(f"[Pixal3D Blender Fast Rebake] Exported GLB: {glb_out}")
                print(f"[Pixal3D Blender Fast Rebake] Exported Unity FBX: {fbx_out}")
                print(f"[Pixal3D Blender Fast Rebake] Exported Blender BLEND: {blend_out}")
                print(f"[Pixal3D Blender Fast Rebake] Manifest: {manifest_out}")
                return
        except Exception as exc:
            print(f"[Blender Rig] Fast rebake fallback due to error: {exc}")
            reset_scene()

    target_height = 1.80 if args.rig_type == "humanoid" else 1.00
    mesh_obj, bounds = import_and_prepare_mesh(args.input_glb, target_height=target_height)

    joints_dict = None
    if getattr(args, "joints_json", None) and os.path.isfile(args.joints_json):
        try:
            with open(args.joints_json, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                joints_dict = loaded.get("joints", loaded)
                print(f"[Blender Rig] Loaded {len(joints_dict)} computed joints from {args.joints_json}")
        except Exception as exc:
            print(f"[Blender Rig] Warning: failed to load joints JSON ({exc})")

    if args.rig_type == "humanoid":
        arm_obj = build_humanoid_armature(mesh_obj, bounds, joints_dict=joints_dict)
    else:
        arm_obj = build_prop_armature(bounds)

    weighted_verts, used_fallback = skin_mesh_to_armature(mesh_obj, arm_obj, bounds, args.rig_type)
    generate_animation(arm_obj, args.rig_type, args.animation, bounds, anim_params=anim_params)

    manifest = {
        "blender_version": bpy.app.version_string,
        "rig_type": args.rig_type,
        "animation": args.animation,
        "anim_params": anim_params,
        "vertex_count": len(mesh_obj.data.vertices),
        "weighted_vertices": weighted_verts,
        "used_fallback_skinning": used_fallback,
        "bones": [b.name for b in arm_obj.data.bones],
        "bounds_meters": {k: round(v, 4) for k, v in bounds.items() if isinstance(v, (int, float))},
    }
    glb_out, fbx_out, blend_out, manifest_out = export_outputs(
        arm_obj, mesh_obj, args.output_dir, args.prefix, manifest
    )
    print(f"[Pixal3D Blender] Exported GLB: {glb_out}")
    print(f"[Pixal3D Blender] Exported Unity FBX: {fbx_out}")
    print(f"[Pixal3D Blender] Exported Blender BLEND: {blend_out}")
    print(f"[Pixal3D Blender] Manifest: {manifest_out}")


if __name__ == "__main__":
    main()
