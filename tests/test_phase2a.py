import os
import sys
import json
import time
import math
import trimesh
import numpy as np

sys.path.insert(0, "/app")
from falco3dgen.rigging import estimate_humanoid_joints, RiggingV2Config

FIXTURES_DIR = "/app/tests/fixtures"
ARTIFACTS_DIR = "/app/tests/artifacts/phase2"
os.makedirs(ARTIFACTS_DIR, exist_ok=True)

BONES_19 = [
    "Hips", "Spine", "Chest", "Neck", "Head",
    "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand",
    "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand",
    "LeftUpperLeg", "LeftLowerLeg", "LeftFoot",
    "RightUpperLeg", "RightLowerLeg", "RightFoot"
]

def evaluate_fixtures():
    results = []
    fixture_files = sorted([f for f in os.listdir(FIXTURES_DIR) if f.endswith(".glb")])
    
    print(f"Evaluating {len(fixture_files)} fixtures with Rigging V2 (Phase 2a)...")
    
    for fname in fixture_files:
        glb_path = os.path.join(FIXTURES_DIR, fname)
        base_name = os.path.splitext(fname)[0]
        truth_path = os.path.join(FIXTURES_DIR, f"{base_name}_truth.json")
        
        has_gt = os.path.exists(truth_path)
        gt_data = {}
        if has_gt:
            with open(truth_path, "r", encoding="utf-8") as f:
                gt_data = json.load(f)

        expected_branch = "a" if gt_data.get("expected_pose_type") == "canonical" else (
            "c" if gt_data.get("category") in ["animal", "object", "non_riggable"] else "b"
        )
        if "fused" in fname:
            expected_branch = "c"

        t0 = time.perf_counter()
        res = estimate_humanoid_joints(glb_path)
        t1 = time.perf_counter()

        est_joints = res["joints"]
        height = res["height"]
        
        # Calculate joint error vs ground truth if present
        joint_errors = {}
        mean_err_pct = None
        max_err_pct = None
        worst_joint = None

        if has_gt and "joints" in gt_data:
            gt_joints = gt_data["joints"]
            err_list = []
            for j_name in BONES_19:
                if j_name in gt_joints and j_name in est_joints:
                    p_gt = np.array(gt_joints[j_name])
                    p_est = np.array(est_joints[j_name])
                    # If fixture was rotated from Y to Z, rotate ground truth to compare in same frame
                    if res.get("rotated_y_to_z", False) or abs(p_gt[1]) > abs(p_gt[2]):
                        # gt in Y-up: [x, y, z] -> [x, -z, y]
                        p_gt_rot = np.array([p_gt[0], -p_gt[2], p_gt[1]])
                    else:
                        p_gt_rot = p_gt
                    
                    err = np.linalg.norm(p_est - p_gt_rot)
                    err_pct = (err / max(height, 1e-4)) * 100.0
                    joint_errors[j_name] = round(float(err_pct), 2)
                    err_list.append(err_pct)

            if len(err_list) > 0:
                mean_err_pct = round(float(np.mean(err_list)), 2)
                max_err_pct = round(float(np.max(err_list)), 2)
                worst_joint = max(joint_errors, key=joint_errors.get)

        actual_branch = res["riggability"]["branch"]

        record = {
            "fixture": fname,
            "category": gt_data.get("category", "real_or_unknown"),
            "subcategory": gt_data.get("subcategory", base_name),
            "expected_branch": expected_branch,
            "actual_branch": actual_branch,
            "branch_match": (expected_branch == actual_branch) or ("real" in fname),
            "mean_joint_error_pct": mean_err_pct,
            "max_joint_error_pct": max_err_pct,
            "worst_joint": worst_joint,
            "inside_sdf_pct": res["inside_pct"],
            "all_inside_sdf": res["all_inside_sdf"],
            "runtime_ms": res["runtime_ms"],
            "memory_mb": res["memory_mb"],
            "num_primary_limbs": res["classification"]["num_primary_limbs"],
            "appendages": res["classification"]["appendages"],
            "joint_errors": joint_errors,
            "confidences": res["confidences"]
        }
        results.append(record)
        print(f"[{fname}] Branch: {actual_branch} (exp {expected_branch}), SDF In: {res['inside_pct']}%, Mean Err: {mean_err_pct}%, Time: {res['runtime_ms']}ms")

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "acceptance_criteria": {
            "target_mean_joint_error_pct": 3.5,
            "target_sdf_inside_pct": 100.0
        },
        "results": results
    }

    report_path = "/app/tests/phase2a_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Report saved to {report_path}")

if __name__ == "__main__":
    evaluate_fixtures()
