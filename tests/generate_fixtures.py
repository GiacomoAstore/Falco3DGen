"""
Generate 12 standardized test fixtures for Falco3DGen multi-category rigging pipeline.
Runs in Blender 4.0 headless mode.
Saves .glb files and ground-truth metadata in tests/fixtures/.
"""

import os
import sys
import json
import math
import bpy
from mathutils import Vector, Euler, Matrix


FIXTURES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "fixtures"))
os.makedirs(FIXTURES_DIR, exist_ok=True)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def add_cylinder(name, radius, depth, location, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(
        radius=radius, depth=depth, location=location, rotation=rotation
    )
    obj = bpy.context.active_object
    obj.name = name
    return obj


def add_cube(name, size, location, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    return obj


def add_uv_sphere(name, radius, location):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=location)
    obj = bpy.context.active_object
    obj.name = name
    return obj


def join_and_export(filename, gt_data):
    # Select all meshes
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()

    joined_obj = bpy.context.view_layer.objects.active
    joined_obj.name = "Fixture_Mesh"

    # Normalize scale to height 1.8m
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    verts = joined_obj.data.vertices
    zs = [v.co.z for v in verts]
    min_z, max_z = min(zs), max(zs)
    current_h = max_z - min_z
    scale_factor = 1.8 / max(current_h, 1e-4)

    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    center_x = 0.5 * (min(xs) + max(xs))
    center_y = 0.5 * (min(ys) + max(ys))

    offset = Vector((-center_x, -center_y, -min_z))
    for v in verts:
        v.co = (v.co + offset) * scale_factor
    joined_obj.data.update()

    # Scale ground truth coordinates if present
    if "joints" in gt_data:
        scaled_joints = {}
        for j_name, j_pos in gt_data["joints"].items():
            pos_vec = (Vector(j_pos) + offset) * scale_factor
            scaled_joints[j_name] = [round(pos_vec.x, 4), round(pos_vec.y, 4), round(pos_vec.z, 4)]
        gt_data["joints"] = scaled_joints

    gt_data["mesh_height"] = 1.8
    gt_data["vertex_count"] = len(joined_obj.data.vertices)

    # Export GLB
    glb_path = os.path.join(FIXTURES_DIR, filename + ".glb")
    bpy.ops.export_scene.gltf(
        filepath=glb_path,
        export_format="GLB",
        use_selection=True,
    )

    # Save Ground Truth JSON
    json_path = os.path.join(FIXTURES_DIR, filename + "_truth.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(gt_data, f, indent=2)

    print(f"Generated: {glb_path} ({len(joined_obj.data.vertices)} verts)")
    return glb_path


def create_humanoid_base(arm_type="tpose"):
    """Creates a basic humanoid anatomy at nominal 1.8m height."""
    reset_scene()
    h = 1.8

    # Hips & Spine
    add_cube("Hips", size=0.25, location=(0, 0, 0.90), scale=(1.2, 0.8, 0.8))
    add_cylinder("Spine", radius=0.12, depth=0.25, location=(0, 0, 1.10))
    add_cube("Chest", size=0.30, location=(0, 0, 1.35), scale=(1.3, 0.9, 1.0))

    neck = add_cylinder("Neck", radius=0.08, depth=0.12, location=(0, 0, 1.55))
    head = add_uv_sphere("Head", radius=0.18, location=(0, 0, 1.72))

    # Legs (Left = +X, Right = -X)
    for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
        # Upper Leg
        add_cylinder(f"{prefix}UpperLeg", radius=0.08, depth=0.40, location=(sign * 0.16, 0, 0.70))
        # Lower Leg
        add_cylinder(f"{prefix}LowerLeg", radius=0.07, depth=0.40, location=(sign * 0.16, 0, 0.30))
        # Foot
        add_cube(f"{prefix}Foot", size=0.10, location=(sign * 0.16, -0.05, 0.05), scale=(1.0, 2.0, 0.5))

    joints = {
        "Hips": [0.0, 0.0, 0.90],
        "Spine": [0.0, 0.0, 1.10],
        "Chest": [0.0, 0.0, 1.35],
        "Neck": [0.0, 0.0, 1.55],
        "Head": [0.0, 0.0, 1.72],
        "LeftUpperLeg": [0.16, 0.0, 0.90],
        "LeftLowerLeg": [0.16, 0.0, 0.50],
        "LeftFoot": [0.16, 0.0, 0.10],
        "RightUpperLeg": [-0.16, 0.0, 0.90],
        "RightLowerLeg": [-0.16, 0.0, 0.50],
        "RightFoot": [-0.16, 0.0, 0.10],
    }

    # Arm handling
    if arm_type == "tpose":
        for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
            add_cylinder(f"{prefix}UpperArm", radius=0.06, depth=0.30, location=(sign * 0.35, 0, 1.40),
                         rotation=(0, math.radians(90), 0))
            add_cylinder(f"{prefix}LowerArm", radius=0.05, depth=0.30, location=(sign * 0.65, 0, 1.40),
                         rotation=(0, math.radians(90), 0))
            add_uv_sphere(f"{prefix}Hand", radius=0.07, location=(sign * 0.85, 0, 1.40))

            joints[f"{prefix}Shoulder"] = [sign * 0.10, 0.0, 1.40]
            joints[f"{prefix}UpperArm"] = [sign * 0.20, 0.0, 1.40]
            joints[f"{prefix}LowerArm"] = [sign * 0.50, 0.0, 1.40]
            joints[f"{prefix}Hand"] = [sign * 0.80, 0.0, 1.40]

    elif arm_type == "apose":
        angle_rad = math.radians(45)
        for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
            add_cylinder(f"{prefix}UpperArm", radius=0.06, depth=0.30,
                         location=(sign * (0.20 + 0.15 * math.cos(angle_rad)), 0, 1.40 - 0.15 * math.sin(angle_rad)),
                         rotation=(0, sign * angle_rad, 0))
            add_cylinder(f"{prefix}LowerArm", radius=0.05, depth=0.30,
                         location=(sign * (0.20 + 0.40 * math.cos(angle_rad)), 0, 1.40 - 0.40 * math.sin(angle_rad)),
                         rotation=(0, sign * angle_rad, 0))
            add_uv_sphere(f"{prefix}Hand", radius=0.07,
                          location=(sign * (0.20 + 0.60 * math.cos(angle_rad)), 0, 1.40 - 0.60 * math.sin(angle_rad)))

            joints[f"{prefix}Shoulder"] = [sign * 0.10, 0.0, 1.40]
            joints[f"{prefix}UpperArm"] = [sign * 0.20, 0.0, 1.40]
            joints[f"{prefix}LowerArm"] = [sign * (0.20 + 0.25 * math.cos(angle_rad)), 0.0, 1.40 - 0.25 * math.sin(angle_rad)]
            joints[f"{prefix}Hand"] = [sign * (0.20 + 0.55 * math.cos(angle_rad)), 0.0, 1.40 - 0.55 * math.sin(angle_rad)]

    elif arm_type == "arm_forward":
        # Left arm in A-pose
        angle_rad = math.radians(45)
        add_cylinder("LeftUpperArm", radius=0.06, depth=0.30,
                     location=(0.20 + 0.15 * math.cos(angle_rad), 0, 1.40 - 0.15 * math.sin(angle_rad)),
                     rotation=(0, angle_rad, 0))
        add_cylinder("LeftLowerArm", radius=0.05, depth=0.30,
                     location=(0.20 + 0.40 * math.cos(angle_rad), 0, 1.40 - 0.40 * math.sin(angle_rad)),
                     rotation=(0, angle_rad, 0))
        add_uv_sphere("LeftHand", radius=0.07,
                      location=(0.20 + 0.60 * math.cos(angle_rad), 0, 1.40 - 0.60 * math.sin(angle_rad)))
        joints["LeftShoulder"] = [0.10, 0.0, 1.40]
        joints["LeftUpperArm"] = [0.20, 0.0, 1.40]
        joints["LeftLowerArm"] = [0.20 + 0.25 * math.cos(angle_rad), 0.0, 1.40 - 0.25 * math.sin(angle_rad)]
        joints["LeftHand"] = [0.20 + 0.55 * math.cos(angle_rad), 0.0, 1.40 - 0.55 * math.sin(angle_rad)]

        # Right arm pointing forward along -Y (in Blender character facing -Y)
        add_cylinder("RightUpperArm", radius=0.06, depth=0.30, location=(-0.25, -0.15, 1.40),
                     rotation=(math.radians(90), 0, 0))
        add_cylinder("RightLowerArm", radius=0.05, depth=0.30, location=(-0.25, -0.45, 1.40),
                     rotation=(math.radians(90), 0, 0))
        add_uv_sphere("RightHand", radius=0.07, location=(-0.25, -0.65, 1.40))
        joints["RightShoulder"] = [-0.10, 0.0, 1.40]
        joints["RightUpperArm"] = [-0.20, 0.0, 1.40]
        joints["RightLowerArm"] = [-0.25, -0.30, 1.40]
        joints["RightHand"] = [-0.25, -0.60, 1.40]

    elif arm_type == "hand_on_hip":
        # Right arm forward/open
        add_cylinder("RightUpperArm", radius=0.06, depth=0.30, location=(-0.30, -0.12, 1.35),
                     rotation=(math.radians(45), 0, math.radians(-30)))
        add_cylinder("RightLowerArm", radius=0.05, depth=0.30, location=(-0.45, -0.30, 1.30),
                     rotation=(math.radians(45), 0, math.radians(-30)))
        add_uv_sphere("RightHand", radius=0.08, location=(-0.55, -0.45, 1.25))
        joints["RightShoulder"] = [-0.10, 0.0, 1.40]
        joints["RightUpperArm"] = [-0.20, 0.0, 1.40]
        joints["RightLowerArm"] = [-0.35, -0.20, 1.32]
        joints["RightHand"] = [-0.55, -0.45, 1.25]

        # Left arm bent with hand resting on hip (+X=0.22, Z=0.95)
        # Upper arm angles out to elbow at (+0.38, 0.0, 1.15)
        add_cylinder("LeftUpperArm", radius=0.06, depth=0.32, location=(0.28, 0.0, 1.28),
                     rotation=(0, math.radians(35), 0))
        # Lower arm angles in from elbow (+0.38, 1.15) to hip (+0.22, 0.95)
        add_cylinder("LeftLowerArm", radius=0.05, depth=0.28, location=(0.30, 0.0, 1.05),
                     rotation=(0, math.radians(-35), 0))
        add_uv_sphere("LeftHand", radius=0.07, location=(0.22, 0.0, 0.95))
        joints["LeftShoulder"] = [0.10, 0.0, 1.40]
        joints["LeftUpperArm"] = [0.20, 0.0, 1.40]
        joints["LeftLowerArm"] = [0.38, 0.0, 1.15]
        joints["LeftHand"] = [0.22, 0.0, 0.95]

    return joints


def gen_1_canonical_tpose():
    joints = create_humanoid_base(arm_type="tpose")
    gt = {
        "category": "humanoid",
        "subcategory": "canonical_tpose",
        "expected_pose_type": "canonical",
        "joints": joints,
    }
    join_and_export("fixture_canonical_tpose", gt)


def gen_2_canonical_apose():
    joints = create_humanoid_base(arm_type="apose")
    gt = {
        "category": "humanoid",
        "subcategory": "canonical_apose",
        "expected_pose_type": "canonical",
        "joints": joints,
    }
    join_and_export("fixture_canonical_apose", gt)


def gen_3_arm_forward():
    joints = create_humanoid_base(arm_type="arm_forward")
    gt = {
        "category": "humanoid",
        "subcategory": "arm_forward",
        "expected_pose_type": "dynamic",
        "joints": joints,
    }
    join_and_export("fixture_arm_forward", gt)


def gen_4_hand_on_hip():
    joints = create_humanoid_base(arm_type="hand_on_hip")
    gt = {
        "category": "humanoid",
        "subcategory": "hand_on_hip",
        "expected_pose_type": "dynamic",
        "joints": joints,
    }
    join_and_export("fixture_hand_on_hip", gt)


def gen_5_big_head():
    reset_scene()
    # Cartoon proportions: Huge head (radius 0.40, height 0.8m) on 1.8m body
    add_cube("Hips", size=0.20, location=(0, 0, 0.50), scale=(1.0, 0.7, 0.6))
    add_cylinder("Spine", radius=0.10, depth=0.20, location=(0, 0, 0.65))
    add_cube("Chest", size=0.25, location=(0, 0, 0.85), scale=(1.1, 0.8, 0.8))
    add_cylinder("Neck", radius=0.07, depth=0.10, location=(0, 0, 1.00))
    add_uv_sphere("Head", radius=0.38, location=(0, 0, 1.42))

    for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
        # Short legs
        add_cylinder(f"{prefix}UpperLeg", radius=0.06, depth=0.22, location=(sign * 0.12, 0, 0.38))
        add_cylinder(f"{prefix}LowerLeg", radius=0.05, depth=0.22, location=(sign * 0.12, 0, 0.16))
        add_cube(f"{prefix}Foot", size=0.08, location=(sign * 0.12, -0.04, 0.03), scale=(1.0, 1.8, 0.5))
        # Short arms
        add_cylinder(f"{prefix}UpperArm", radius=0.05, depth=0.20, location=(sign * 0.22, 0, 0.85), rotation=(0, math.radians(90), 0))
        add_cylinder(f"{prefix}LowerArm", radius=0.04, depth=0.20, location=(sign * 0.42, 0, 0.85), rotation=(0, math.radians(90), 0))
        add_uv_sphere(f"{prefix}Hand", radius=0.06, location=(sign * 0.56, 0, 0.85))

    joints = {
        "Hips": [0.0, 0.0, 0.50],
        "Spine": [0.0, 0.0, 0.65],
        "Chest": [0.0, 0.0, 0.85],
        "Neck": [0.0, 0.0, 1.00],
        "Head": [0.0, 0.0, 1.42],
        "LeftUpperArm": [0.15, 0.0, 0.85],
        "LeftLowerArm": [0.32, 0.0, 0.85],
        "LeftHand": [0.52, 0.0, 0.85],
        "RightUpperArm": [-0.15, 0.0, 0.85],
        "RightLowerArm": [-0.32, 0.0, 0.85],
        "RightHand": [-0.52, 0.0, 0.85],
        "LeftUpperLeg": [0.12, 0.0, 0.50],
        "LeftLowerLeg": [0.12, 0.0, 0.27],
        "LeftFoot": [0.12, 0.0, 0.05],
        "RightUpperLeg": [-0.12, 0.0, 0.50],
        "RightLowerLeg": [-0.12, 0.0, 0.27],
        "RightFoot": [-0.12, 0.0, 0.05],
    }
    gt = {
        "category": "humanoid",
        "subcategory": "big_head",
        "expected_pose_type": "canonical",
        "joints": joints,
    }
    join_and_export("fixture_big_head", gt)


def gen_6_no_neck():
    reset_scene()
    # Head directly on chest (Paperino/cartoon like, neck height = 0)
    add_cube("Hips", size=0.25, location=(0, 0, 0.90), scale=(1.2, 0.8, 0.8))
    add_cylinder("Spine", radius=0.12, depth=0.25, location=(0, 0, 1.10))
    add_cube("Chest", size=0.35, location=(0, 0, 1.35), scale=(1.4, 1.0, 1.1))
    # Head sphere embedded directly into top of chest
    add_uv_sphere("Head", radius=0.26, location=(0, 0, 1.62))

    for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
        add_cylinder(f"{prefix}UpperLeg", radius=0.08, depth=0.40, location=(sign * 0.16, 0, 0.70))
        add_cylinder(f"{prefix}LowerLeg", radius=0.07, depth=0.40, location=(sign * 0.16, 0, 0.30))
        add_cube(f"{prefix}Foot", size=0.10, location=(sign * 0.16, -0.05, 0.05), scale=(1.0, 2.0, 0.5))
        add_cylinder(f"{prefix}UpperArm", radius=0.06, depth=0.30, location=(sign * 0.35, 0, 1.35), rotation=(0, math.radians(90), 0))
        add_cylinder(f"{prefix}LowerArm", radius=0.05, depth=0.30, location=(sign * 0.65, 0, 1.35), rotation=(0, math.radians(90), 0))
        add_uv_sphere(f"{prefix}Hand", radius=0.07, location=(sign * 0.85, 0, 1.35))

    joints = {
        "Hips": [0.0, 0.0, 0.90],
        "Spine": [0.0, 0.0, 1.10],
        "Chest": [0.0, 0.0, 1.35],
        "Neck": [0.0, 0.0, 1.45],  # Coincident / collapsed
        "Head": [0.0, 0.0, 1.62],
        "LeftUpperArm": [0.20, 0.0, 1.35],
        "LeftLowerArm": [0.50, 0.0, 1.35],
        "LeftHand": [0.80, 0.0, 1.35],
        "RightUpperArm": [-0.20, 0.0, 1.35],
        "RightLowerArm": [-0.50, 0.0, 1.35],
        "RightHand": [-0.80, 0.0, 1.35],
        "LeftUpperLeg": [0.16, 0.0, 0.90],
        "LeftLowerLeg": [0.16, 0.0, 0.50],
        "LeftFoot": [0.16, 0.0, 0.10],
        "RightUpperLeg": [-0.16, 0.0, 0.90],
        "RightLowerLeg": [-0.16, 0.0, 0.50],
        "RightFoot": [-0.16, 0.0, 0.10],
    }
    gt = {
        "category": "humanoid",
        "subcategory": "no_neck",
        "expected_pose_type": "canonical",
        "joints": joints,
    }
    join_and_export("fixture_no_neck", gt)


def gen_7_non_riggable_fused():
    reset_scene()
    # Monolithic amorphous block / statue where limbs are merged into torso without distinction
    add_cube("StatueBase", size=0.5, location=(0, 0, 0.25), scale=(1.2, 1.0, 0.5))
    add_cylinder("FusedPillar", radius=0.35, depth=1.2, location=(0, 0, 0.95))
    add_uv_sphere("FusedTop", radius=0.40, location=(0, 0, 1.55))
    gt = {
        "category": "humanoid",  # Submitted as humanoid to test rejection
        "subcategory": "fused_monolith",
        "expected_pose_type": "non_riggable",
        "expected_rejection": True,
        "reason": "Geometria monoblocco fusa, arti non separabili topologicamente",
    }
    join_and_export("fixture_non_riggable_fused", gt)


def gen_8_orientation_asym():
    joints = create_humanoid_base(arm_type="tpose")
    # Add asymmetric markers: Red sphere on Left Hand (+X), Green on Right Hand (-X)
    add_uv_sphere("LeftIndicator_Red", radius=0.12, location=(0.85, 0, 1.40))
    add_cube("RightIndicator_Green", size=0.14, location=(-0.85, 0, 1.40))
    # Front visor pointing towards -Y
    add_cube("FrontVisor", size=0.10, location=(0.0, -0.22, 1.72), scale=(1.5, 0.5, 0.5))

    gt = {
        "category": "humanoid",
        "subcategory": "orientation_asym",
        "expected_pose_type": "canonical",
        "joints": joints,
        "verification_rule": "Left(+X)=Red, Right(-X)=Green, Front(-Y)=Visor",
    }
    join_and_export("fixture_orientation_asym", gt)


def gen_9_quadruped_dog():
    reset_scene()
    # Horizontal body
    add_cube("Body", size=0.40, location=(0, 0, 0.80), scale=(0.8, 2.2, 0.9))
    # 4 Legs
    for x_sign, x_name in ((1.0, "Left"), (-1.0, "Right")):
        # Front legs (Y = -0.35 in facing -Y)
        add_cylinder(f"Front{x_name}Leg", radius=0.06, depth=0.60, location=(x_sign * 0.15, -0.35, 0.35))
        # Back legs (Y = +0.35)
        add_cylinder(f"Back{x_name}Leg", radius=0.07, depth=0.60, location=(x_sign * 0.15, 0.35, 0.35))
    # Neck angled forward/up
    add_cylinder("Neck", radius=0.09, depth=0.35, location=(0, -0.45, 1.05), rotation=(math.radians(35), 0, 0))
    # Head & Snout
    add_cube("Head", size=0.22, location=(0, -0.58, 1.25), scale=(0.9, 1.2, 0.9))
    add_cube("Snout", size=0.12, location=(0, -0.72, 1.20), scale=(0.8, 1.5, 0.7))
    # Tail pointing back/up
    add_cylinder("Tail", radius=0.04, depth=0.35, location=(0, 0.50, 1.00), rotation=(math.radians(-40), 0, 0))

    gt = {
        "category": "animal",
        "subcategory": "quadruped_dog",
        "expected_pose_type": "quadruped",
        "expected_router": "animal",
        "limbs_count": 6,  # 4 legs, head, tail
    }
    join_and_export("fixture_quadruped_dog", gt)


def gen_10_biped_bird():
    reset_scene()
    # Bird body (egg shaped)
    add_uv_sphere("Body", radius=0.35, location=(0, 0, 0.85))
    # 2 Wings (spread laterally and angled back)
    for sign, name in ((1.0, "Left"), (-1.0, "Right")):
        add_cube(f"{name}Wing", size=0.20, location=(sign * 0.45, 0.05, 0.90), scale=(2.2, 0.8, 0.2))
    # 2 Thin legs
    add_cylinder("LeftLeg", radius=0.03, depth=0.55, location=(0.12, 0, 0.30))
    add_cylinder("RightLeg", radius=0.03, depth=0.55, location=(-0.12, 0, 0.30))
    # Head with beak
    add_uv_sphere("Head", radius=0.18, location=(0, -0.22, 1.25))
    add_cylinder("Beak", radius=0.05, depth=0.20, location=(0, -0.38, 1.22), rotation=(math.radians(90), 0, 0))
    # Tail feathers
    add_cube("Tail", size=0.15, location=(0, 0.35, 0.80), scale=(1.5, 1.0, 0.2))

    gt = {
        "category": "animal",
        "subcategory": "biped_bird",
        "expected_pose_type": "biped_creature",
        "expected_router": "animal",
    }
    join_and_export("fixture_biped_bird", gt)


def gen_11_rigid_sword_chair():
    reset_scene()
    # Wooden chair: 4 vertical straight legs, seat, backrest (classic static hard-surface prop)
    for lx in (-0.25, 0.25):
        for ly in (-0.25, 0.25):
            add_cylinder(f"Leg_{lx}_{ly}", radius=0.03, depth=0.70, location=(lx, ly, 0.35))
    # Seat
    add_cube("Seat", size=0.55, location=(0, 0, 0.72), scale=(1.1, 1.1, 0.1))
    # Backrest poles and slats
    add_cylinder("BackPostL", radius=0.03, depth=0.80, location=(-0.25, 0.25, 1.15))
    add_cylinder("BackPostR", radius=0.03, depth=0.80, location=(0.25, 0.25, 1.15))
    add_cube("BackRest", size=0.50, location=(0, 0.25, 1.40), scale=(1.0, 0.08, 0.3))

    gt = {
        "category": "object",
        "subcategory": "rigid_chair",
        "expected_pose_type": "static",
        "expected_router": "object",
    }
    join_and_export("fixture_rigid_sword_chair", gt)


def gen_12_ambiguous_centaur_robot():
    reset_scene()
    # Centaur hybrid: 4 legs quadrupede lower body + humanoid torso and arms on top
    add_cube("HorseBody", size=0.35, location=(0, 0.20, 0.70), scale=(0.9, 1.8, 0.8))
    for x_sign, x_name in ((1.0, "Left"), (-1.0, "Right")):
        add_cylinder(f"Front{x_name}Leg", radius=0.06, depth=0.60, location=(x_sign * 0.15, -0.15, 0.35))
        add_cylinder(f"Back{x_name}Leg", radius=0.06, depth=0.60, location=(x_sign * 0.15, 0.50, 0.35))
    # Human torso standing at front of body
    add_cylinder("HumanSpine", radius=0.10, depth=0.35, location=(0, -0.15, 1.10))
    add_cube("HumanChest", size=0.25, location=(0, -0.15, 1.35), scale=(1.2, 0.8, 0.9))
    add_uv_sphere("HumanHead", radius=0.15, location=(0, -0.15, 1.62))
    # Human arms
    for sign, prefix in ((1.0, "Left"), (-1.0, "Right")):
        add_cylinder(f"{prefix}Arm", radius=0.05, depth=0.45, location=(sign * 0.35, -0.15, 1.35), rotation=(0, math.radians(90), 0))

    gt = {
        "category": "ambiguous",
        "subcategory": "centaur_hybrid",
        "expected_pose_type": "ambiguous",
        "expected_router": "animal",  # Should trigger mismatch warning if selected as humanoid
        "mismatch_warning_expected": True,
    }
    join_and_export("fixture_ambiguous_centaur_robot", gt)


def main():
    print("Generating 12 standard Falco3DGen test fixtures...")
    gen_1_canonical_tpose()
    gen_2_canonical_apose()
    gen_3_arm_forward()
    gen_4_hand_on_hip()
    gen_5_big_head()
    gen_6_no_neck()
    gen_7_non_riggable_fused()
    gen_8_orientation_asym()
    gen_9_quadruped_dog()
    gen_10_biped_bird()
    gen_11_rigid_sword_chair()
    gen_12_ambiguous_centaur_robot()
    print("All 12 fixtures generated successfully!")


if __name__ == "__main__":
    main()

