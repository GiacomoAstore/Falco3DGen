import json
import os
import sys
import time
import trimesh
import numpy as np

sys.path.insert(0, "/app")
from falco3dgen.rigging import estimate_humanoid_joints, RiggingV2Config
from falco3dgen.rigging.engine import RiggingEngineV2

# Fixtures list
SYNTHETIC_FIXTURES = [
    "fixture_canonical_tpose",
    "fixture_canonical_apose",
    "fixture_no_neck",
    "fixture_big_head",
    "fixture_orientation_asym",
    "fixture_arm_forward",
    "fixture_hand_on_hip",
    "fixture_quadruped_dog",
    "fixture_biped_bird",
    "fixture_rigid_sword_chair",
    "fixture_non_riggable_fused",
    "fixture_ambiguous_centaur_robot",
]

REAL_FIXTURES = [
    "real_fixture_paperino",
    "real_fixture_animal",
    "real_fixture_object",
]

MECANIM_JOINTS_19 = [
    "Hips", "Spine", "Chest", "Neck", "Head",
    "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand",
    "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand",
    "LeftUpperLeg", "LeftLowerLeg", "LeftFoot",
    "RightUpperLeg", "RightLowerLeg", "RightFoot"
]

def run_legacy_estimator(mesh_path):
    """Legacy baseline analytical rigger (fixed bounding-box ratios, no sub-voxel refinement)."""
    m = trimesh.load(mesh_path)
    if isinstance(m, trimesh.Scene):
        mesh = trimesh.util.concatenate([g for g in m.geometry.values() if isinstance(g, trimesh.Trimesh)])
    else:
        mesh = m
    bounds = mesh.bounds
    extents = bounds[1] - bounds[0]
    height = float(extents[1] if extents[1] > extents[2]*1.3 else extents[2])
    z_min = float(bounds[0][1] if extents[1] > extents[2]*1.3 else bounds[0][2])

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

def compute_accuracy(est_joints, gt_joints, height):
    errors = []
    offsets = []
    per_joint = {}
    for j in MECANIM_JOINTS_19:
        if j in gt_joints and gt_joints[j] is not None and j in est_joints:
            p_est = np.array(est_joints[j])
            p_gt = np.array(gt_joints[j])
            diff = p_est - p_gt
            err_pct = (np.linalg.norm(diff) / height) * 100.0
            errors.append(err_pct)
            offsets.append(diff)
            per_joint[j] = {
                "est": [round(float(x), 4) for x in p_est],
                "gt": [round(float(x), 4) for x in p_gt],
                "offset": [round(float(x), 4) for x in diff],
                "error_pct": round(float(err_pct), 2)
            }
    if not errors:
        return {"mean_error_pct": None, "max_error_pct": None, "worst_joint": None, "per_joint": {}}
    worst_idx = int(np.argmax(errors))
    mean_offset = np.mean(offsets, axis=0)
    return {
        "mean_error_pct": round(float(np.mean(errors)), 2),
        "max_error_pct": round(float(np.max(errors)), 2),
        "worst_joint": list(per_joint.keys())[worst_idx],
        "systematic_offset_mean": [round(float(x), 4) for x in mean_offset],
        "per_joint": per_joint
    }

def main():
    print("Executing Phase 2a.1 Unified Benchmark...")
    results = {}
    
    # 1. Benchmark on all synthetic fixtures
    for name in SYNTHETIC_FIXTURES:
        glb_path = f"/app/tests/fixtures/{name}.glb"
        truth_path = f"/app/tests/fixtures/{name}_truth.json"
        with open(truth_path) as f:
            truth = json.load(f)
        gt_joints = truth.get("joints", truth)

        # Legacy
        t0_leg = time.perf_counter()
        leg_joints, leg_h = run_legacy_estimator(glb_path)
        t_leg = (time.perf_counter() - t0_leg) * 1000.0
        leg_acc = compute_accuracy(leg_joints, gt_joints, leg_h)

        # V2 Refined (Sub-Voxel)
        v2_res = estimate_humanoid_joints(glb_path)
        v2_acc = compute_accuracy(v2_res["joints"], gt_joints, v2_res["height"])

        results[name] = {
            "type": "synthetic",
            "legacy": {
                "accuracy": leg_acc,
                "runtime_ms": round(t_leg, 2)
            },
            "v2_post_refinement": {
                "accuracy": v2_acc,
                "sanity": v2_res["sanity_metrics"],
                "riggability": v2_res["riggability"],
                "runtime_ms": v2_res["runtime_ms"],
                "memory_mb": v2_res.get("memory_mb", 0.0)
            }
        }
        print(f"Processed {name:32s} | Leg Err: {leg_acc['mean_error_pct']}% -> V2 Err: {v2_acc['mean_error_pct']}% | Branch: {v2_res['riggability']['branch']}")

    # 2. Benchmark on Real Fixtures
    for name in REAL_FIXTURES:
        glb_path = f"/app/tests/fixtures/{name}.glb"
        v2_res = estimate_humanoid_joints(glb_path)
        results[name] = {
            "type": "real_pipeline_mesh",
            "v2_post_refinement": {
                "sanity": v2_res["sanity_metrics"],
                "riggability": v2_res["riggability"],
                "runtime_ms": v2_res["runtime_ms"],
                "memory_mb": v2_res.get("memory_mb", 0.0),
                "joints_count": len(v2_res["joints"])
            }
        }
        print(f"Processed Real {name:27s} | Branch: {v2_res['riggability']['branch']} ({v2_res['riggability']['policy']}) | Clamped: {v2_res['sanity_metrics']['clamped_joints_ratio_pct']}% | Time: {v2_res['runtime_ms']}ms")

    # Save final report
    out_path = "/app/tests/phase2a1_report.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nUnified benchmark report successfully written to {out_path}")

if __name__ == "__main__":
    main()
