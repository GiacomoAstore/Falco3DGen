import os
import sys
import json
import math
import bpy
import numpy as np

REPORT_PATH = "/app/tests/phase2a_report.json"
FIXTURES_DIR = "/app/tests/fixtures"
ARTIFACTS_DIR = "/app/tests/artifacts/phase2"
os.makedirs(ARTIFACTS_DIR, exist_ok=True)

BONES_CONNECTIONS = [
    ("Hips", "Spine"),
    ("Spine", "Chest"),
    ("Chest", "Neck"),
    ("Neck", "Head"),
    ("Chest", "LeftShoulder"),
    ("LeftShoulder", "LeftUpperArm"),
    ("LeftUpperArm", "LeftLowerArm"),
    ("LeftLowerArm", "LeftHand"),
    ("Chest", "RightShoulder"),
    ("RightShoulder", "RightUpperArm"),
    ("RightUpperArm", "RightLowerArm"),
    ("RightLowerArm", "RightHand"),
    ("Hips", "LeftUpperLeg"),
    ("LeftUpperLeg", "LeftLowerLeg"),
    ("LeftLowerLeg", "LeftFoot"),
    ("Hips", "RightUpperLeg"),
    ("RightUpperLeg", "RightLowerLeg"),
    ("RightLowerLeg", "RightFoot"),
]

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def setup_camera_and_light(target_center, distance=2.2, elevation=0.2):
    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam.location = (target_center[0], target_center[1] - distance, target_center[2] + elevation)
    cam.rotation_euler = (math.radians(82), 0, 0)
    
    light_data = bpy.data.lights.new("Sun", type='SUN')
    light_data.energy = 3.0
    light = bpy.data.objects.new("Sun", light_data)
    light.rotation_euler = (math.radians(45), math.radians(30), 0)
    bpy.context.scene.collection.objects.link(light)

def add_sphere(pos, name, radius=0.025, color=(0.1, 0.9, 0.2, 1.0)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=pos)
    s = bpy.context.active_object
    s.name = name
    mat = bpy.data.materials.new(name=f"Mat_{name}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs['Base Color'].default_value = color
    s.data.materials.append(mat)
    return s

def add_cylinder(p1, p2, name, radius=0.012, color=(1.0, 0.8, 0.1, 1.0)):
    v1 = np.array(p1)
    v2 = np.array(p2)
    dist = np.linalg.norm(v2 - v1)
    if dist < 1e-4:
        return None
    mid = 0.5 * (v1 + v2)
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=dist, location=mid)
    cyl = bpy.context.active_object
    cyl.name = name
    
    # Orient cylinder along direction
    dir_vec = (v2 - v1) / dist
    up = np.array([0, 0, 1])
    axis = np.cross(up, dir_vec)
    axis_len = np.linalg.norm(axis)
    if axis_len > 1e-4:
        axis = axis / axis_len
        angle = math.acos(np.clip(np.dot(up, dir_vec), -1.0, 1.0))
        cyl.rotation_mode = 'AXIS_ANGLE'
        cyl.rotation_axis_angle = (angle, axis[0], axis[1], axis[2])
        
    mat = bpy.data.materials.new(name=f"Mat_{name}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs['Base Color'].default_value = color
    cyl.data.materials.append(mat)
    return cyl

def render_fixture_skeleton(glb_path, joints, out_png):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=glb_path)
    
    # Find mesh bounds and center
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    all_verts = []
    for o in mesh_objs:
        all_verts.extend([o.matrix_world @ v.co for v in o.data.vertices])
    if all_verts:
        min_c = [min(v[i] for v in all_verts) for i in range(3)]
        max_c = [max(v[i] for v in all_verts) for i in range(3)]
        center = [0.5 * (min_c[i] + max_c[i]) for i in range(3)]
        h = max_c[2] - min_c[2]
    else:
        center = [0, 0, 0.9]
        h = 1.8

    # Add joints and bones
    for j_name, pos in joints.items():
        color = (0.2, 0.9, 0.3, 1.0) if "Arm" in j_name or "Hand" in j_name else (1.0, 0.2, 0.2, 1.0)
        if "Leg" in j_name or "Foot" in j_name:
            color = (0.2, 0.5, 1.0, 1.0)
        add_sphere(pos, f"Joint_{j_name}", radius=0.022, color=color)

    for p_name, c_name in BONES_CONNECTIONS:
        if p_name in joints and c_name in joints:
            add_cylinder(joints[p_name], joints[c_name], f"Bone_{p_name}_{c_name}")

    setup_camera_and_light(center, distance=max(h * 1.3, 1.8), elevation=0.1)
    bpy.context.scene.render.engine = 'BLENDER_EEVEE'
    bpy.context.scene.eevee.taa_render_samples = 16
    bpy.context.scene.render.resolution_x = 768
    bpy.context.scene.render.resolution_y = 768
    bpy.context.scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    print(f"Rendered: {out_png}")

def main():
    with open(REPORT_PATH, "r", encoding="utf-8") as f:
        rep = json.load(f)["results"]

    sys.path.insert(0, "/app")
    from pixal3d.rigging import estimate_humanoid_joints

    # Render a curated set of key fixtures (real paperino, real animal, real object, tpose, arm forward, hand on hip)
    key_fixtures = [
        "real_fixture_paperino.glb",
        "fixture_arm_forward.glb",
        "fixture_hand_on_hip.glb",
        "fixture_canonical_tpose.glb",
        "fixture_canonical_apose.glb",
        "fixture_no_neck.glb",
        "fixture_big_head.glb",
        "real_fixture_animal.glb",
        "real_fixture_object.glb"
    ]

    for fname in key_fixtures:
        glb_path = os.path.join(FIXTURES_DIR, fname)
        if not os.path.exists(glb_path):
            continue
        res = estimate_humanoid_joints(glb_path)
        out_png = os.path.join(ARTIFACTS_DIR, f"{os.path.splitext(fname)[0]}_skeleton.png")
        render_fixture_skeleton(glb_path, res["joints"], out_png)

if __name__ == "__main__":
    main()
