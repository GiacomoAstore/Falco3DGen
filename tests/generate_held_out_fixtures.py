"""
Generates 4 held-out test fixtures (never used during tuning) for Phase 2a.2 branch classification validation.
"""

import os
import json
import trimesh
import numpy as np

HELD_OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "fixtures", "held_out"))
os.makedirs(HELD_OUT_DIR, exist_ok=True)

def create_bone_cylinder(radius, p1, p2):
    p1 = np.array(p1, dtype=float)
    p2 = np.array(p2, dtype=float)
    vec = p2 - p1
    length = float(np.linalg.norm(vec))
    if length < 1e-4:
        return trimesh.creation.box([radius*2, radius*2, radius*2])
    cyl = trimesh.creation.cylinder(radius=radius, height=length, sections=16)
    direction = vec / length
    rot = trimesh.geometry.align_vectors([0, 0, 1], direction)
    cyl.apply_transform(rot)
    cyl.apply_translation((p1 + p2) / 2.0)
    return cyl

def gen_alien_humanoid():
    # Elongated alien humanoid: height 2.2m, very slender torso, elongated neck and arms
    H = 2.2
    geoms = []
    # Pelvis & Spine & Chest
    geoms.append(trimesh.creation.box([0.30, 0.20, 0.20], trimesh.transformations.translation_matrix([0, 0, 1.0])))
    geoms.append(create_bone_cylinder(0.08, [0, 0, 1.0], [0, 0, 1.4]))
    geoms.append(trimesh.creation.box([0.36, 0.24, 0.35], trimesh.transformations.translation_matrix([0, 0, 1.45])))
    # Long neck
    geoms.append(create_bone_cylinder(0.06, [0, 0, 1.6], [0, 0, 1.9]))
    # Head
    geoms.append(trimesh.creation.icosphere(radius=0.18, subdivisions=2))
    geoms[-1].apply_translation([0, 0, 2.05])
    # Long legs
    for s in [1.0, -1.0]:
        geoms.append(create_bone_cylinder(0.06, [s*0.18, 0, 1.0], [s*0.18, 0, 0.5]))
        geoms.append(create_bone_cylinder(0.05, [s*0.18, 0, 0.5], [s*0.18, 0, 0.05]))
        geoms.append(trimesh.creation.box([0.10, 0.25, 0.05], trimesh.transformations.translation_matrix([s*0.18, 0.05, 0.025])))
    # Long arms (T-pose)
    for s in [1.0, -1.0]:
        geoms.append(create_bone_cylinder(0.05, [s*0.18, 0, 1.55], [s*0.55, 0, 1.55]))
        geoms.append(create_bone_cylinder(0.04, [s*0.55, 0, 1.55], [s*0.95, 0, 1.55]))

    mesh = trimesh.util.concatenate(geoms)
    path = os.path.join(HELD_OUT_DIR, "held_out_alien_humanoid.glb")
    mesh.export(path)
    gt = {
        "category": "humanoid",
        "subcategory": "alien_canonical",
        "expected_branch": "a",
        "mesh_height": H
    }
    with open(path.replace(".glb", "_truth.json"), "w") as f:
        json.dump(gt, f, indent=2)
    print("Generated:", path)

def gen_spider_robot():
    # 8-legged mechanical walker (non-humanoid multiped)
    geoms = []
    # Central spherical pod
    geoms.append(trimesh.creation.icosphere(radius=0.40, subdivisions=2))
    geoms[-1].apply_translation([0, 0, 0.60])
    # 8 radial legs pointing outward and down to the ground
    for i in range(8):
        angle = i * (2 * np.pi / 8)
        knee = [0.80 * np.cos(angle), 0.80 * np.sin(angle), 0.70]
        foot = [1.20 * np.cos(angle), 1.20 * np.sin(angle), 0.00]
        geoms.append(create_bone_cylinder(0.04, [0, 0, 0.60], knee))
        geoms.append(create_bone_cylinder(0.03, knee, foot))

    mesh = trimesh.util.concatenate(geoms)
    path = os.path.join(HELD_OUT_DIR, "held_out_spider_robot.glb")
    mesh.export(path)
    gt = {
        "category": "animal",
        "subcategory": "multiped_spider",
        "expected_branch": "c",
        "mesh_height": 0.80
    }
    with open(path.replace(".glb", "_truth.json"), "w") as f:
        json.dump(gt, f, indent=2)
    print("Generated:", path)

def gen_floating_drone():
    # Quad-rotor aerial drone (static prop)
    geoms = []
    # Central fuselage
    geoms.append(trimesh.creation.box([0.50, 0.50, 0.20], trimesh.transformations.translation_matrix([0, 0, 0.80])))
    # 4 horizontal arms
    for angle in [np.pi/4, 3*np.pi/4, 5*np.pi/4, 7*np.pi/4]:
        tip = [0.70 * np.cos(angle), 0.70 * np.sin(angle), 0.80]
        geoms.append(create_bone_cylinder(0.03, [0, 0, 0.80], tip))
        # Rotor motor
        motor = trimesh.creation.cylinder(radius=0.12, height=0.08, sections=12)
        motor.apply_translation(tip)
        geoms.append(motor)

    mesh = trimesh.util.concatenate(geoms)
    path = os.path.join(HELD_OUT_DIR, "held_out_floating_drone.glb")
    mesh.export(path)
    gt = {
        "category": "object",
        "subcategory": "drone_prop",
        "expected_branch": "c",
        "mesh_height": 0.40
    }
    with open(path.replace(".glb", "_truth.json"), "w") as f:
        json.dump(gt, f, indent=2)
    print("Generated:", path)

def gen_slender_creature():
    # Asymmetric dynamic pose creature: left arm raised in victory, right arm folded
    H = 1.9
    geoms = []
    # Torso
    geoms.append(trimesh.creation.box([0.35, 0.22, 0.25], trimesh.transformations.translation_matrix([0, 0, 0.90])))
    geoms.append(create_bone_cylinder(0.10, [0, 0, 0.90], [0, 0, 1.40]))
    geoms.append(trimesh.creation.box([0.42, 0.26, 0.35], trimesh.transformations.translation_matrix([0, 0, 1.40])))
    geoms.append(create_bone_cylinder(0.07, [0, 0, 1.55], [0, 0, 1.68]))
    geoms.append(trimesh.creation.icosphere(radius=0.16, subdivisions=2))
    geoms[-1].apply_translation([0, 0, 1.78])
    # Legs
    for s in [1.0, -1.0]:
        geoms.append(create_bone_cylinder(0.07, [s*0.16, 0, 0.90], [s*0.16, 0, 0.45]))
        geoms.append(create_bone_cylinder(0.06, [s*0.16, 0, 0.45], [s*0.16, 0, 0.05]))
        geoms.append(trimesh.creation.box([0.10, 0.22, 0.05], trimesh.transformations.translation_matrix([s*0.16, 0.04, 0.025])))
    # Left arm: Raised high in the air at 60 degrees upward (dynamic)
    geoms.append(create_bone_cylinder(0.05, [0.21, 0, 1.48], [0.45, 0, 1.75]))
    geoms.append(create_bone_cylinder(0.04, [0.45, 0, 1.75], [0.65, 0, 2.05]))
    # Right arm: Hand resting on hip (pinned)
    geoms.append(create_bone_cylinder(0.05, [-0.21, 0, 1.48], [-0.42, 0, 1.20]))
    geoms.append(create_bone_cylinder(0.04, [-0.42, 0, 1.20], [-0.22, 0, 0.95]))

    mesh = trimesh.util.concatenate(geoms)
    path = os.path.join(HELD_OUT_DIR, "held_out_slender_creature.glb")
    mesh.export(path)
    gt = {
        "category": "humanoid",
        "subcategory": "slender_dynamic",
        "expected_branch": "b",
        "mesh_height": H
    }
    with open(path.replace(".glb", "_truth.json"), "w") as f:
        json.dump(gt, f, indent=2)
    print("Generated:", path)

if __name__ == "__main__":
    print("Generating 4 held-out test fixtures...")
    gen_alien_humanoid()
    gen_spider_robot()
    gen_floating_drone()
    gen_slender_creature()
    print("All held-out fixtures generated successfully!")
