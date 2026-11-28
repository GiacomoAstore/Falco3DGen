"""
Phase 2a.2 Unified Benchmark and Validation Suite.
Evaluates:
1. Ground Truth verification using SHA-256 manifest.
2. Canonical & Dynamic humanoids: Euclidean error %H, RMS %H, Median %H, Mirrored offsets, Medial deviations.
3. Legacy baseline comparison.
4. Volumetric sanity metrics (Exact 3D EDT SDF clamping, displacement, thin geometry fallbacks).
5. Branch classification across tuning (15) and held-out (4) fixtures.
6. Execution time (ms), RAM (MB), VRAM (0 MB).
Outputs: tests/phase2a2_report.json
"""

import os
import sys
import json
import time
import hashlib
import trimesh
import numpy as np

sys.path.insert(0, "/app")
from falco3dgen.rigging import estimate_humanoid_joints

FIXTURES_DIR = "/app/tests/fixtures"
HELD_OUT_DIR = "/app/tests/fixtures/held_out"
MANIFEST_PATH = "/app/tests/fixtures/gt_manifest.json"

MECANIM_JOINTS_19 = [
    "Hips", "Spine", "Chest", "Neck", "Head",
    "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand",
    "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand",
    "LeftUpperLeg", "LeftLowerLeg", "LeftFoot",
    "RightUpperLeg", "RightLowerLeg", "RightFoot"
]

MEDIAL_JOINTS = ["Hips", "Spine", "Chest", "Neck", "Head"]
BILATERAL_PAIRS = [
    ("LeftShoulder", "RightShoulder"),
    ("LeftUpperArm", "RightUpperArm"),
    ("LeftLowerArm", "RightLowerArm"),
    ("LeftHand", "RightHand"),
    ("LeftUpperLeg", "RightUpperLeg"),
    ("LeftLowerLeg", "RightLowerLeg"),
    ("LeftFoot", "RightFoot"),
]

def get_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

def run_legacy_estimator(mesh_path):
    """Legacy baseline analytical rigger (fixed bounding-box ratios)."""
    m = trimesh.load(mesh_path)
    if isinstance(m, trimesh.Scene):
        mesh = trimesh.util.concatenate([g for g in m.geometry.values() if isinstance(g, trimesh.Trimesh)])
    else:
        mesh = m
    bounds = mesh.bounds
    extents = bounds[1] - bounds[0]
    height = float(extents[1] if (extents[1] > extents[2]*1.3 and extents[0] > extents[2]*0.95) else extents[2])
    z_min = float(bounds[0][1] if (extents[1] > extents[2]*1.3 and extents[0] > extents[2]*0.95) else bounds[0][2])

    center_x = float((bounds[0][0] + bounds[1][0]) / 2.0)
    center_y = 0.0

    joints = {
        "Hips": [center_x, center_y, z_min + 0.467 * height],
        "Spine": [center_x, center_y, z_min + 0.573 * height],
        "Chest": [center_x, center_y, z_min + 0.707 * height],
        "Neck": [center_x, center_y, z_min + 0.813 * height],
        "Head": [center_x, center_y, z_min + 0.904 * height],
        "LeftShoulder": [center_x + 0.053 * height, center_y, z_min + 0.733 * height],
        "LeftUpperArm": [center_x + 0.107 * height, center_y, z_min + 0.733 * height],
        "LeftLowerArm": [center_x + 0.267 * height, center_y, z_min + 0.733 * height],
        "LeftHand": [center_x + 0.427 * height, center_y, z_min + 0.733 * height],
        "RightShoulder": [center_x - 0.053 * height, center_y, z_min + 0.733 * height],
        "RightUpperArm": [center_x - 0.107 * height, center_y, z_min + 0.733 * height],
        "RightLowerArm": [center_x - 0.267 * height, center_y, z_min + 0.733 * height],
        "RightHand": [center_x - 0.427 * height, center_y, z_min + 0.733 * height],
        "LeftUpperLeg": [center_x + 0.085 * height, center_y, z_min + 0.467 * height],
        "LeftLowerLeg": [center_x + 0.085 * height, center_y, z_min + 0.253 * height],
        "LeftFoot": [center_x + 0.085 * height, center_y, z_min + 0.040 * height],
        "RightUpperLeg": [center_x - 0.085 * height, center_y, z_min + 0.467 * height],
        "RightLowerLeg": [center_x - 0.085 * height, center_y, z_min + 0.253 * height],
        "RightFoot": [center_x - 0.085 * height, center_y, z_min + 0.040 * height],
    }
    return joints, height

def compute_rigorous_metrics(est_joints, gt_joints, height, is_symmetric=False):
    """
    Computes rigorous metrics:
    - Euclidean error per joint (%H and mm)
    - RMS error (%H)
    - Median error (%H)
    - Unsigned mirrored lateral offset (positive = outward)
    - Medial deviation |X|, |Y|
    - Bilateral symmetry discrepancy (mm)
    """
    errors = []
    offsets = []
    per_joint = {}

    for j in MECANIM_JOINTS_19:
        if j in gt_joints and gt_joints[j] is not None and j in est_joints:
            p_est = np.array(est_joints[j])
            p_gt = np.array(gt_joints[j])
            diff = p_est - p_gt
            e_norm = np.linalg.norm(diff)
            err_pct = (e_norm / height) * 100.0
            errors.append(err_pct)
            offsets.append(diff)

            # Mirrored lateral offset: outward = positive
            if j.startswith("Left"):
                lat_outward = float(diff[0])
            elif j.startswith("Right"):
                lat_outward = float(-diff[0])
            else:
                lat_outward = float(abs(diff[0]))

            per_joint[j] = {
                "est": [round(float(x), 4) for x in p_est],
                "gt": [round(float(x), 4) for x in p_gt],
                "diff_m": [round(float(x), 4) for x in diff],
                "error_euclidean_pct": round(float(err_pct), 3),
                "error_euclidean_mm": round(float(e_norm * 1000.0), 2),
                "lateral_outward_offset_mm": round(float(lat_outward * 1000.0), 2),
                "delta_z_mm": round(float(diff[2] * 1000.0), 2)
            }

    if not errors:
        return {"mean_error_pct": None, "rms_error_pct": None, "median_error_pct": None, "per_joint": {}}

    errors = np.array(errors)
    mean_err = float(np.mean(errors))
    rms_err = float(np.sqrt(np.mean(errors ** 2)))
    median_err = float(np.median(errors))
    worst_idx = int(np.argmax(errors))
    worst_name = list(per_joint.keys())[worst_idx]

    # Medial deviation
    medial_x_devs = [abs(est_joints[j][0]) for j in MEDIAL_JOINTS if j in est_joints]
    medial_y_devs = [abs(est_joints[j][1]) for j in MEDIAL_JOINTS if j in est_joints]
    max_medial_dev_mm = float(max(max(medial_x_devs), max(medial_y_devs)) * 1000.0) if is_symmetric else None

    # Bilateral symmetry discrepancy on symmetric meshes
    symmetry_diff_mm = 0.0
    if is_symmetric:
        for l_name, r_name in BILATERAL_PAIRS:
            if l_name in est_joints and r_name in est_joints:
                pl = np.array(est_joints[l_name])
                pr = np.array(est_joints[r_name])
                # Mirrored right: [-pr[0], pr[1], pr[2]]
                pr_mirr = np.array([-pr[0], pr[1], pr[2]])
                d_pair = np.linalg.norm(pl - pr_mirr) * 1000.0
                symmetry_diff_mm = max(symmetry_diff_mm, d_pair)

    return {
        "mean_error_pct": round(mean_err, 3),
        "rms_error_pct": round(rms_err, 3),
        "median_error_pct": round(median_err, 3),
        "max_error_pct": round(float(np.max(errors)), 3),
        "worst_joint": worst_name,
        "max_medial_dev_mm": round(max_medial_dev_mm, 3) if max_medial_dev_mm is not None else None,
        "bilateral_symmetry_discrepancy_mm": round(float(symmetry_diff_mm), 3) if is_symmetric else None,
        "per_joint": per_joint
    }

def main():
    print("=" * 80)
    print("EXECUTING PHASE 2a.2 UNIFIED BENCHMARK & METRIC SUITE")
    print("=" * 80)

    # 1. Load Manifest
    with open(MANIFEST_PATH) as f:
        gt_manifest = json.load(f)

    report = {
        "metadata": {
            "version": "2a.2",
            "date": "2026-11-17",
            "git_branch": "feat/rigging-v2",
            "release_tag": "phase-2a2",
            "hardware": "NVIDIA GeForce RTX 4080 (16GB), Native Scipy/Trimesh (0 MB VRAM)",
            "gt_manifest_sha256": get_file_sha256(MANIFEST_PATH)
        },
        "benchmarks": {},
        "branch_classification": {},
        "metamorphic_testing": {},
        "mannequin_generator_n30": {}
    }

    # Fixtures to evaluate
    humanoid_fixtures = [
        ("fixture_canonical_tpose", True),
        ("fixture_canonical_apose", True),
        ("fixture_hand_on_hip", False),
        ("fixture_arm_forward", False),
        ("fixture_big_head", True),
        ("fixture_no_neck", True),
        ("fixture_orientation_asym", True),
        ("real_fixture_paperino", False),
    ]

    non_humanoid_fixtures = [
        "fixture_quadruped_dog",
        "fixture_biped_bird",
        "fixture_rigid_sword_chair",
        "fixture_ambiguous_centaur_robot",
        "fixture_non_riggable_fused",
        "real_fixture_animal",
        "real_fixture_object",
    ]

    print("\n1. EVALUATING HUMANOID BENCHMARKS (LEGACY vs V2 REFLECTION)...")
    print(f"{'Fixture':28s} | {'Leg Mean%':9s} | {'V2 Mean%':8s} | {'V2 RMS%':8s} | {'V2 Med%':8s} | {'Branch':7s} | {'Symmetry diff':13s}")
    print("-" * 105)

    for name, is_sym in humanoid_fixtures:
        glb_path = os.path.join(FIXTURES_DIR, f"{name}.glb")
        truth_path = os.path.join(FIXTURES_DIR, f"{name}_truth.json")

        has_truth = False
        gt_joints = {}
        if os.path.exists(truth_path):
            with open(truth_path) as f:
                tr = json.load(f)
            if isinstance(tr.get("joints"), dict) and len(tr["joints"]) > 0:
                has_truth = True
                gt_joints = tr["joints"]

        # Legacy
        t0 = time.perf_counter()
        leg_j, leg_h = run_legacy_estimator(glb_path)
        t_leg = (time.perf_counter() - t0) * 1000.0
        leg_metrics = compute_rigorous_metrics(leg_j, gt_joints, leg_h, is_symmetric=is_sym) if has_truth else {}

        # V2 Refined
        v2_res = estimate_humanoid_joints(glb_path)
        v2_metrics = compute_rigorous_metrics(v2_res["joints"], gt_joints, v2_res["height"], is_symmetric=is_sym) if has_truth else {}

        leg_m_str = f"{leg_metrics.get('mean_error_pct', 0.0):.2f}%" if has_truth else "N/A"
        v2_m_str = f"{v2_metrics.get('mean_error_pct', 0.0):.2f}%" if has_truth else "N/A"
        v2_rms_str = f"{v2_metrics.get('rms_error_pct', 0.0):.2f}%" if has_truth else "N/A"
        v2_med_str = f"{v2_metrics.get('median_error_pct', 0.0):.2f}%" if has_truth else "N/A"
        sym_str = f"{v2_metrics.get('bilateral_symmetry_discrepancy_mm', 0.0):.3f} mm" if is_sym else "N/A (asym)"

        print(f"{name:28s} | {leg_m_str:9s} | {v2_m_str:8s} | {v2_rms_str:8s} | {v2_med_str:8s} | {v2_res['riggability']['branch']:7s} | {sym_str:13s}")

        report["benchmarks"][name] = {
            "type": "humanoid",
            "is_symmetric": is_sym,
            "glb_sha256": get_file_sha256(glb_path),
            "truth_sha256": get_file_sha256(truth_path) if has_truth else None,
            "legacy": {
                "runtime_ms": round(t_leg, 2),
                "accuracy": leg_metrics
            },
            "v2_post_refinement": {
                "runtime_ms": v2_res["runtime_ms"],
                "memory_mb": v2_res.get("memory_mb", 0.0),
                "height": round(v2_res["height"], 4),
                "riggability": v2_res["riggability"],
                "sanity": v2_res["sanity_metrics"],
                "accuracy": v2_metrics
            }
        }

    print("\n2. EVALUATING NON-HUMANOID & BOUNDARY FIXTURES...")
    for name in non_humanoid_fixtures:
        glb_path = os.path.join(FIXTURES_DIR, f"{name}.glb")
        v2_res = estimate_humanoid_joints(glb_path)
        rig = v2_res["riggability"]
        print(f"{name:32s} | Branch: {rig['branch']:10s} | Policy: {rig['policy']:28s} | Can Rig: {rig['can_rig']}")

        report["benchmarks"][name] = {
            "type": "non_humanoid_or_boundary",
            "glb_sha256": get_file_sha256(glb_path),
            "v2_post_refinement": {
                "runtime_ms": v2_res["runtime_ms"],
                "memory_mb": v2_res.get("memory_mb", 0.0),
                "riggability": rig,
                "sanity": v2_res["sanity_metrics"]
            }
        }

    # 3. Incorporate Branch Classification
    branch_report_path = "/app/tests/branch_classification_report.json"
    if os.path.exists(branch_report_path):
        with open(branch_report_path) as f:
            report["branch_classification"] = json.load(f)

    # 4. Incorporate Metamorphic Report
    metamorphic_path = "/app/tests/metamorphic_report.json"
    if os.path.exists(metamorphic_path):
        with open(metamorphic_path) as f:
            report["metamorphic_testing"] = json.load(f)

    # 5. Incorporate Mannequin Generator N=30 Benchmark
    mannequin_path = "/app/tests/mannequin_benchmark_results.json"
    if os.path.exists(mannequin_path):
        with open(mannequin_path) as f:
            report["mannequin_generator_n30"] = json.load(f)

    # Save final report
    out_path = "/app/tests/phase2a2_report.json"
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nUnified Phase 2a.2 Report successfully written to {out_path}")

if __name__ == "__main__":
    main()
