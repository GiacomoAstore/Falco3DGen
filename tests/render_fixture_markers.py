import bpy
import json
import math
import sys

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def setup_camera_and_light(target_center, distance=2.2, elevation=0.3):
    cam_data = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam.location = (target_center[0], target_center[1] - distance, target_center[2] + elevation)
    cam.rotation_euler = (math.radians(80), 0, 0)
    
    light_data = bpy.data.lights.new("Sun", type='SUN')
    light_data.energy = 3.0
    light = bpy.data.objects.new("Sun", light_data)
    light.rotation_euler = (math.radians(45), math.radians(30), 0)
    bpy.context.scene.collection.objects.link(light)

def add_marker(location, name, radius=0.02, color=(1, 0, 0, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=location)
    sphere = bpy.context.active_object
    sphere.name = f"Marker_{name}"
    mat = bpy.data.materials.new(name=f"Mat_{name}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs['Base Color'].default_value = color
        bsdf.inputs['Roughness'].default_value = 0.2
    sphere.data.materials.append(mat)
    return sphere

def render_real_fixture(glb_path, out_png, markers=None):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=glb_path)
    
    # Add markers
    if markers:
        for name, pos in markers.items():
            color = (0.1, 0.9, 0.2, 1.0) if "Arm" in name or "Hand" in name else (1.0, 0.2, 0.2, 1.0)
            if "Leg" in name or "Foot" in name:
                color = (0.2, 0.4, 1.0, 1.0)
            add_marker(pos, name, radius=0.022, color=color)
            
    setup_camera_and_light((0, 0, 0), distance=1.8, elevation=0.15)
    bpy.context.scene.render.engine = 'BLENDER_EEVEE'
    bpy.context.scene.eevee.taa_render_samples = 16
    bpy.context.scene.render.resolution_x = 768
    bpy.context.scene.render.resolution_y = 768
    bpy.context.scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    print(f"Rendered {out_png}")

paperino_joints = {
    "Hips": (0.0, 0.0, -0.05),
    "Spine": (0.0, 0.0, 0.05),
    "Chest": (0.0, 0.02, 0.15),
    "Neck": (0.0, 0.04, 0.22),
    "Head": (0.0, 0.05, 0.30),
    "RightShoulder": (-0.08, 0.03, 0.18),
    "RightUpperArm": (-0.15, 0.06, 0.16),
    "RightLowerArm": (-0.25, 0.20, 0.18),
    "RightHand": (-0.32, 0.35, 0.22),
    "LeftShoulder": (0.08, 0.02, 0.18),
    "LeftUpperArm": (0.15, 0.02, 0.15),
    "LeftLowerArm": (0.24, -0.08, 0.08),
    "LeftHand": (0.18, 0.04, -0.02),
    "LeftUpperLeg": (0.10, -0.02, -0.10),
    "LeftLowerLeg": (0.10, -0.02, -0.22),
    "LeftFoot": (0.10, 0.05, -0.34),
    "RightUpperLeg": (-0.10, -0.02, -0.10),
    "RightLowerLeg": (-0.10, -0.02, -0.22),
    "RightFoot": (-0.10, 0.05, -0.34)
}

animal_markers = {
    "Head": (0.0, 0.35, 0.0),
    "Neck": (0.0, 0.25, 0.0),
    "Spine_Front": (0.0, 0.10, 0.05),
    "Spine_Mid": (0.0, -0.05, 0.05),
    "Spine_Back": (0.0, -0.20, 0.02),
    "Tail": (0.0, -0.35, -0.02),
    "FrontLeftFlipper": (0.32, 0.20, -0.10),
    "FrontRightFlipper": (-0.32, 0.20, -0.10),
    "BackLeftFlipper": (0.28, -0.25, -0.12),
    "BackRightFlipper": (-0.28, -0.25, -0.12)
}

object_markers = {
    "Base_Pivot": (0.0, 0.0, -0.31),
    "Center_Of_Mass": (0.0, 0.0, 0.0)
}

render_real_fixture("/app/tests/fixtures/real_fixture_paperino.glb", "/app/tests/artifacts/real_fixtures/real_paperino_markers.png", paperino_joints)
render_real_fixture("/app/tests/fixtures/real_fixture_animal.glb", "/app/tests/artifacts/real_fixtures/real_animal_markers.png", animal_markers)
render_real_fixture("/app/tests/fixtures/real_fixture_object.glb", "/app/tests/artifacts/real_fixtures/real_object_markers.png", object_markers)
