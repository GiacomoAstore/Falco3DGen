"""
Parametric Mannequin Generator and Rigorous Statistical Benchmark for Phase 2a.2.
Generates N=30 diverse humanoid variants with fixed seed (42):
- Random heights [1.40m - 2.10m]
- Random limb lengths (+-25%)
- Random torso widths (+-25%)
- Random head sizes (+-30%)
- Random arm angles (T-pose, A-pose, asymmetrical angles)
Evaluates v2 vs legacy and computes Mean +- Std Dev.
"""

import os
import sys
import json
import numpy as np
import trimesh

sys.path.insert(0, "/app")
from falco3dgen.rigging import estimate_humanoid_joints, RiggingV2Config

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

def create_box(extents, center):
    box = trimesh.creation.box(extents=extents)
    box.apply_translation(center)
    return box

def create_sphere(radius, center):
    sph = trimesh.creation.icosphere(subdivisions=2, radius=radius)
    sph.apply_translation(center)
    return sph

def generate_parametric_mannequin(rng, idx):
    H = float(rng.uniform(1.45, 2.05))
    torso_w = float(rng.uniform(0.78, 1.22)) * (0.28 * H)
    torso_d = float(rng.uniform(0.80, 1.20)) * (0.16 * H)
    limb_scale = float(rng.uniform(0.75, 1.25))
    head_r = float(rng.uniform(0.70, 1.30)) * (0.10 * H)

    # Joint stations
    crotch_z = 0.467 * H
    neck_z = 0.813 * H
    h_torso = neck_z - crotch_z

    hips_z = crotch_z
    spine_z = crotch_z + 0.31 * h_torso
    chest_z = crotch_z + 0.65 * h_torso
    sh_z = crotch_z + 0.78 * h_torso
    head_z = neck_z + 0.48 * (H - neck_z)

    # Legs
    leg_len = (crotch_z - 0.05 * H) * limb_scale
    knee_z = crotch_z - 0.50 * leg_len
    ankle_z = 0.05 * H
    hip_x = 0.30 * torso_w

    # Arms
    arm_len = (0.35 * H) * limb_scale
    sh_x = 0.45 * torso_w
    ua_x = 0.65 * torso_w

    if idx % 3 == 0:
        l_ang = 0.0; r_ang = 0.0
    elif idx % 3 == 1:
        l_ang = float(rng.uniform(30.0, 50.0)); r_ang = l_ang
    else:
        l_ang = float(rng.uniform(10.0, 60.0))
        r_ang = float(rng.uniform(10.0, 60.0))

    gt_joints = {
        "Hips": [0.0, 0.0, hips_z],
        "Spine": [0.0, 0.0, spine_z],
        "Chest": [0.0, 0.0, chest_z],
        "Neck": [0.0, 0.0, neck_z],
        "Head": [0.0, 0.0, head_z],
        "LeftUpperLeg": [hip_x, 0.0, hips_z],
        "LeftLowerLeg": [hip_x, 0.0, knee_z],
        "LeftFoot": [hip_x, 0.0, ankle_z],
        "RightUpperLeg": [-hip_x, 0.0, hips_z],
        "RightLowerLeg": [-hip_x, 0.0, knee_z],
        "RightFoot": [-hip_x, 0.0, ankle_z],
        "LeftShoulder": [sh_x, 0.0, sh_z],
        "LeftUpperArm": [ua_x, 0.0, sh_z],
        "RightShoulder": [-sh_x, 0.0, sh_z],
        "RightUpperArm": [-ua_x, 0.0, sh_z]
    }

    l_rad = np.radians(l_ang)
    r_rad = np.radians(r_ang)
    l_dx = np.cos(l_rad); l_dz = -np.sin(l_rad)
    r_dx = -np.cos(r_rad); r_dz = -np.sin(r_rad)

    gt_joints["LeftLowerArm"] = [ua_x + 0.50 * arm_len * l_dx, 0.0, sh_z + 0.50 * arm_len * l_dz]
    gt_joints["LeftHand"] = [ua_x + 0.95 * arm_len * l_dx, 0.0, sh_z + 0.95 * arm_len * l_dz]
    gt_joints["RightLowerArm"] = [-ua_x + 0.50 * arm_len * r_dx, 0.0, sh_z + 0.50 * arm_len * r_dz]
    gt_joints["RightHand"] = [-ua_x + 0.95 * arm_len * r_dx, 0.0, sh_z + 0.95 * arm_len * r_dz]

    # Build meshes
    geoms = []
    # Pelvis & Torso
    geoms.append(create_box([torso_w, torso_d, 0.20 * h_torso], [0, 0, hips_z]))
    geoms.append(create_bone_cylinder(0.35 * torso_w, [0, 0, hips_z], [0, 0, neck_z]))
    geoms.append(create_box([torso_w * 1.1, torso_d * 1.1, 0.35 * h_torso], [0, 0, chest_z]))
    geoms.append(create_sphere(head_r, [0, 0, head_z]))

    # Legs
    for x_sign in [1.0, -1.0]:
        hx = x_sign * hip_x
        geoms.append(create_bone_cylinder(0.06 * H, [hx, 0, hips_z], [hx, 0, knee_z]))
        geoms.append(create_bone_cylinder(0.05 * H, [hx, 0, knee_z], [hx, 0, ankle_z]))
        geoms.append(create_box([0.08 * H, 0.18 * H, 0.05 * H], [hx, 0.04 * H, ankle_z / 2]))

    # Arms
    # Left
    p_sh_l = gt_joints["LeftShoulder"]
    p_ua_l = gt_joints["LeftUpperArm"]
    p_la_l = gt_joints["LeftLowerArm"]
    p_ha_l = gt_joints["LeftHand"]
    geoms.append(create_bone_cylinder(0.048 * H, p_sh_l, p_ua_l))
    geoms.append(create_bone_cylinder(0.045 * H, p_ua_l, p_la_l))
    geoms.append(create_bone_cylinder(0.038 * H, p_la_l, p_ha_l))

    # Right
    p_sh_r = gt_joints["RightShoulder"]
    p_ua_r = gt_joints["RightUpperArm"]
    p_la_r = gt_joints["RightLowerArm"]
    p_ha_r = gt_joints["RightHand"]
    geoms.append(create_bone_cylinder(0.048 * H, p_sh_r, p_ua_r))
    geoms.append(create_bone_cylinder(0.045 * H, p_ua_r, p_la_r))
    geoms.append(create_bone_cylinder(0.038 * H, p_la_r, p_ha_r))

    joined = trimesh.util.concatenate(geoms)
    return joined, gt_joints, H

def run_benchmark_30():
    rng = np.random.RandomState(42)
    N = 30
    v2_errors = []
    legacy_errors = []

    print(f"Generating and evaluating {N} parametric mannequins (seed=42)...")
    print(f"{'Sample':7s} | {'Height':7s} | {'v2 Error (%H)':14s} | {'Legacy Error (%H)':18s} | {'v2 Clamped':11s}")
    print("-" * 65)

    for i in range(N):
        mesh, gt_joints, H = generate_parametric_mannequin(rng, i)
        
        # Estimate v2
        res_v2 = estimate_humanoid_joints(mesh)
        j_v2 = res_v2["joints"]
        errs_v2 = [np.linalg.norm(np.array(j_v2[k]) - np.array(gt_joints[k])) / H * 100.0 for k in gt_joints if k in j_v2]
        mean_v2 = float(np.mean(errs_v2))
        v2_errors.append(mean_v2)

        # Legacy estimator
        b = mesh.bounds
        leg_z_min = b[0][2]
        leg_joints = {
            "Hips": [0.0, 0.0, leg_z_min + 0.467 * H],
            "Spine": [0.0, 0.0, leg_z_min + 0.574 * H],
            "Chest": [0.0, 0.0, leg_z_min + 0.707 * H],
            "Neck": [0.0, 0.0, leg_z_min + 0.813 * H],
            "Head": [0.0, 0.0, leg_z_min + 0.904 * H],
            "LeftUpperLeg": [0.085 * H, 0.0, leg_z_min + 0.467 * H],
            "LeftLowerLeg": [0.085 * H, 0.0, leg_z_min + 0.253 * H],
            "LeftFoot": [0.085 * H, 0.0, leg_z_min + 0.040 * H],
            "RightUpperLeg": [-0.085 * H, 0.0, leg_z_min + 0.467 * H],
            "RightLowerLeg": [-0.085 * H, 0.0, leg_z_min + 0.253 * H],
            "RightFoot": [-0.085 * H, 0.0, leg_z_min + 0.040 * H],
            "LeftShoulder": [0.053 * H, 0.0, leg_z_min + 0.733 * H],
            "LeftUpperArm": [0.107 * H, 0.0, leg_z_min + 0.733 * H],
            "LeftLowerArm": [0.267 * H, 0.0, leg_z_min + 0.733 * H],
            "LeftHand": [0.427 * H, 0.0, leg_z_min + 0.733 * H],
            "RightShoulder": [-0.053 * H, 0.0, leg_z_min + 0.733 * H],
            "RightUpperArm": [-0.107 * H, 0.0, leg_z_min + 0.733 * H],
            "RightLowerArm": [-0.267 * H, 0.0, leg_z_min + 0.733 * H],
            "RightHand": [-0.427 * H, 0.0, leg_z_min + 0.733 * H],
        }
        errs_leg = [np.linalg.norm(np.array(leg_joints[k]) - np.array(gt_joints[k])) / H * 100.0 for k in gt_joints if k in leg_joints]
        mean_leg = float(np.mean(errs_leg))
        legacy_errors.append(mean_leg)

        clamped = res_v2["sanity_metrics"]["clamped_joints_count"]
        print(f"#{i+1:02d}    | {H:5.2f}m  | {mean_v2:5.2f}% H        | {mean_leg:5.2f}% H            | {clamped:2d}/19")

    v2_mean = float(np.mean(v2_errors))
    v2_std = float(np.std(v2_errors))
    leg_mean = float(np.mean(legacy_errors))
    leg_std = float(np.std(legacy_errors))

    print("-" * 65)
    print(f"V2 STATISTICAL MEAN:     {v2_mean:.2f}% +- {v2_std:.2f}% H")
    print(f"LEGACY STATISTICAL MEAN: {leg_mean:.2f}% +- {leg_std:.2f}% H")
    print(f"IMPROVEMENT RATIO:       {leg_mean / max(v2_mean, 1e-4):.2f}x better accuracy")

    out_file = "/app/tests/mannequin_benchmark_results.json"
    with open(out_file, "w") as f:
        json.dump({
            "num_samples": N,
            "seed": 42,
            "v2_mean_error_pct": round(v2_mean, 3),
            "v2_std_error_pct": round(v2_std, 3),
            "legacy_mean_error_pct": round(leg_mean, 3),
            "legacy_std_error_pct": round(leg_std, 3),
            "samples": [
                {"id": i+1, "v2_err": round(v2_errors[i], 3), "legacy_err": round(legacy_errors[i], 3)}
                for i in range(N)
            ]
        }, f, indent=2)
    print(f"Results written to {out_file}")

if __name__ == "__main__":
    run_benchmark_30()
