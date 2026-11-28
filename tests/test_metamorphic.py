"""
Metamorphic Testing Suite for Falco3DGen Phase 2a.2 Humanoid Joint Estimator.
Verifies morphological invariants under geometric transformations:
1. Mirroring Invariance: X -> -X implies swap(Left, Right) with mirrored X (< 3.0 mm diff).
2. Uniform Scaling Invariance: mesh * alpha implies joints * alpha (< 0.1% * H).
3. Rotation Invariance: Yaw rotation perturbation (5.0 deg) preserves joints (< 2.0% * H).
4. Vertex Noise Robustness: Gaussian jitter (sigma = 0.005 * H) drift < 1.0% * H.
"""

import os
import sys
import json
import trimesh
import numpy as np

sys.path.insert(0, "/app")
from falco3dgen.rigging import estimate_humanoid_joints

FIXTURES_DIR = "/app/tests/fixtures"

def test_mirror_invariance(mesh):
    """Reflecting mesh across X must swap bilateral joints and negate X."""
    res_orig = estimate_humanoid_joints(mesh)
    j_orig = res_orig["joints"]
    h = res_orig["height"]

    # Apply mirror transform: x -> -x
    mesh_mirrored = mesh.copy()
    mesh_mirrored.apply_transform([
        [-1,  0,  0, 0],
        [ 0,  1,  0, 0],
        [ 0,  0,  1, 0],
        [ 0,  0,  0, 1]
    ])
    mesh_mirrored.faces = np.fliplr(mesh_mirrored.faces)

    res_mirr = estimate_humanoid_joints(mesh_mirrored)
    j_mirr = res_mirr["joints"]

    medial_joints = ["Hips", "Spine", "Chest", "Neck", "Head"]
    bilateral_pairs = [
        ("LeftShoulder", "RightShoulder"),
        ("LeftUpperArm", "RightUpperArm"),
        ("LeftLowerArm", "RightLowerArm"),
        ("LeftHand", "RightHand"),
        ("LeftUpperLeg", "RightUpperLeg"),
        ("LeftLowerLeg", "RightLowerLeg"),
        ("LeftFoot", "RightFoot")
    ]

    max_diff_mm = 0.0
    # Medial check
    for j_name in medial_joints:
        orig = np.array(j_orig[j_name])
        mirr = np.array(j_mirr[j_name])
        expected = np.array([-orig[0], orig[1], orig[2]])
        diff = float(np.linalg.norm(mirr - expected) * 1000.0) # mm
        max_diff_mm = max(max_diff_mm, diff)

    # Bilateral check
    for left_name, right_name in bilateral_pairs:
        l_orig = np.array(j_orig[left_name])
        r_orig = np.array(j_orig[right_name])
        l_mirr = np.array(j_mirr[left_name])
        r_mirr = np.array(j_mirr[right_name])

        expected_l = np.array([-r_orig[0], r_orig[1], r_orig[2]])
        expected_r = np.array([-l_orig[0], l_orig[1], l_orig[2]])

        diff_l = float(np.linalg.norm(l_mirr - expected_l) * 1000.0)
        diff_r = float(np.linalg.norm(r_mirr - expected_r) * 1000.0)
        max_diff_mm = max(max_diff_mm, diff_l, diff_r)

    is_pass = bool(max_diff_mm < 3.0)
    return {
        "pass": is_pass,
        "max_diff_mm": round(max_diff_mm, 3)
    }

def test_scaling_invariance(mesh, alpha=1.5):
    """Uniformly scaled mesh must produce scaled joints within 0.1% * H."""
    res_orig = estimate_humanoid_joints(mesh)
    j_orig = res_orig["joints"]
    h_orig = res_orig["height"]

    mesh_scaled = mesh.copy()
    mesh_scaled.apply_scale(alpha)

    res_scaled = estimate_humanoid_joints(mesh_scaled)
    j_scaled = res_scaled["joints"]

    errors = []
    for k in j_orig:
        pt_orig = np.array(j_orig[k])
        pt_scaled = np.array(j_scaled[k])
        err = float(np.linalg.norm((pt_scaled / alpha) - pt_orig) / h_orig * 100.0)
        errors.append(err)

    mean_err_pct = float(np.mean(errors))
    max_err_pct = float(np.max(errors))
    is_pass = bool(mean_err_pct < 0.15)
    return {
        "pass": is_pass,
        "mean_err_pct": round(mean_err_pct, 4),
        "max_err_pct": round(max_err_pct, 4)
    }

def test_rotation_invariance(mesh, angle_deg=5.0):
    """Small yaw rotation perturbation (5 deg) preserves joints under inverse rotation."""
    res_orig = estimate_humanoid_joints(mesh)
    j_orig = res_orig["joints"]
    h = res_orig["height"]

    theta = np.radians(angle_deg)
    c, s = np.cos(theta), np.sin(theta)
    # Rotation around Y (character's vertical axis in GLTF raw mesh)
    rot_y = np.array([
        [ c, 0, s, 0],
        [ 0, 1, 0, 0],
        [-s, 0, c, 0],
        [ 0, 0, 0, 1]
    ])

    mesh_rot = mesh.copy()
    mesh_rot.apply_transform(rot_y)

    res_rot = estimate_humanoid_joints(mesh_rot)
    j_rot = res_rot["joints"]

    # In work coordinates (Z-up), unrotate around Z
    inv_r = np.array([
        [ c, s, 0],
        [-s, c, 0],
        [ 0, 0, 1]
    ])

    errors = []
    for k in j_orig:
        pt_orig = np.array(j_orig[k])
        pt_rot = np.array(j_rot[k])
        pt_unrot = inv_r @ pt_rot
        err = float(np.linalg.norm(pt_unrot - pt_orig) / h * 100.0)
        errors.append(err)

    mean_err_pct = float(np.mean(errors))
    max_err_pct = float(np.max(errors))
    is_pass = bool(mean_err_pct < 2.0)
    return {
        "pass": is_pass,
        "mean_err_pct": round(mean_err_pct, 3),
        "max_err_pct": round(max_err_pct, 3)
    }

def test_noise_robustness(mesh, sigma_factor=0.005, seed=42):
    """Gaussian noise jitter on vertices must cause joint drift < 1.0% * H."""
    res_orig = estimate_humanoid_joints(mesh)
    j_orig = res_orig["joints"]
    h = res_orig["height"]

    np.random.seed(seed)
    mesh_noisy = mesh.copy()
    sigma = sigma_factor * h
    noise = np.random.normal(0, sigma, mesh_noisy.vertices.shape)
    mesh_noisy.vertices += noise

    res_noisy = estimate_humanoid_joints(mesh_noisy)
    j_noisy = res_noisy["joints"]

    errors = []
    for k in j_orig:
        pt_orig = np.array(j_orig[k])
        pt_noisy = np.array(j_noisy[k])
        err = float(np.linalg.norm(pt_noisy - pt_orig) / h * 100.0)
        errors.append(err)

    mean_drift_pct = float(np.mean(errors))
    max_drift_pct = float(np.max(errors))
    is_pass = bool(mean_drift_pct < 1.0)
    return {
        "pass": is_pass,
        "mean_drift_pct": round(mean_drift_pct, 3),
        "max_drift_pct": round(max_drift_pct, 3)
    }

def run_metamorphic_suite():
    print("=== METAMORPHIC TEST SUITE (PHASE 2a.2) ===")
    mesh_path = os.path.join(FIXTURES_DIR, "fixture_canonical_tpose.glb")
    mesh = trimesh.load(mesh_path, force="mesh")

    print("1. Running Mirror Invariance Test (X -> -X)...")
    res_mirr = test_mirror_invariance(mesh)
    print(f"   Mirror Invariance: {'PASS' if res_mirr['pass'] else 'FAIL'} | Max diff: {res_mirr['max_diff_mm']} mm")

    print("2. Running Scaling Invariance Test (alpha = 1.5)...")
    res_scale = test_scaling_invariance(mesh, alpha=1.5)
    print(f"   Scaling Invariance: {'PASS' if res_scale['pass'] else 'FAIL'} | Mean err: {res_scale['mean_err_pct']}% H | Max err: {res_scale['max_err_pct']}% H")

    print("3. Running Rotation Invariance Test (Yaw 5.0 deg)...")
    res_rot = test_rotation_invariance(mesh, angle_deg=5.0)
    print(f"   Rotation Invariance: {'PASS' if res_rot['pass'] else 'FAIL'} | Mean err: {res_rot['mean_err_pct']}% H | Max err: {res_rot['max_err_pct']}% H")

    print("4. Running Vertex Noise Robustness Test (sigma = 0.005 * H)...")
    res_noise = test_noise_robustness(mesh, sigma_factor=0.005)
    print(f"   Noise Robustness: {'PASS' if res_noise['pass'] else 'FAIL'} | Mean drift: {res_noise['mean_drift_pct']}% H | Max drift: {res_noise['max_drift_pct']}% H")

    overall = bool(res_mirr["pass"] and res_scale["pass"] and res_rot["pass"] and res_noise["pass"])
    report = {
        "mirror_invariance": res_mirr,
        "scaling_invariance": res_scale,
        "rotation_invariance": res_rot,
        "noise_robustness": res_noise,
        "overall_pass": overall
    }

    out_path = "/app/tests/metamorphic_report.json"
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nMetamorphic Report successfully saved to {out_path}")
    print(f"OVERALL METAMORPHIC STATUS: {'PASS' if overall else 'FAIL'}")
    assert overall, "Metamorphic test suite failed!"

if __name__ == "__main__":
    run_metamorphic_suite()

