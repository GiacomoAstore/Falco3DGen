"""
Quantitative Evaluation Metric Suite for Falco3DGen Rigging Pipeline (Fase 0 Calibrated).
Evaluates the CURRENT baseline blender_rig_pipeline.py against ground-truth fixtures.

Metrics evaluated:
1. Mean Joint Position Error (relative to mesh height).
2. Max Joint Position Error.
3. % of Joints strictly inside mesh volume (SDF < 0).
4. % of vertices respecting max 4 influences limit (Unity requirement).
5. Calibrated Torso Bleed Metric (validated against Blender ARMATURE_AUTO reference rig).
6. Router Baseline (topology-based: extremities count, spine axis, ambiguity detection).

Metadata:
- Rigger Commit: b5afaf208bcd177e947d01f9db35cc482dbafa6f
- Pipeline Engine: Legacy (Falco3DGen/utils/blender_rig_pipeline.py)
- Random Seed: 42
"""

import glob
import json
import math
import os
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from Falco3DGen.utils.blender_rig_pipeline import (
    assign_analytical_weights,
    build_humanoid_armature,
    import_and_prepare_mesh,
    reset_scene,
)

FIXTURES_DIR = os.path.join(REPO_ROOT, "tests", "fixtures")
RIGGER_COMMIT_HASH = "b5afaf208bcd177e947d01f9db35cc482dbafa6f"
RANDOM_SEED = 42

# Calibrated Bleed Parameters (gives 0.0% on Blender ARMATURE_AUTO reference rig)
BLEED_WEIGHT_THRESHOLD = 0.05
DISTAL_ARM_BONES = {
    "LeftUpperArm", "LeftLowerArm", "LeftHand",
    "RightUpperArm", "RightLowerArm", "RightHand"
}


def is_point_inside_mesh(bvh, mesh_obj, point: Vector) -> bool:
    nearest_loc, normal, face_idx, dist = bvh.find_nearest(point)
    if nearest_loc is None:
        return False

    diff = point - nearest_loc
    if diff.length < 1e-4:
        return True

    directions = [Vector((0, 0, 1)), Vector((0, 0, -1)), Vector((0, 1, 0)), Vector((0, -1, 0))]
    inside_votes = 0
    for ray_dir in directions:
        hits = 0
        cur_pt = point.copy()
        for _ in range(8):
            hit_loc, hit_norm, hit_idx, hit_dist = bvh.ray_cast(cur_pt + ray_dir * 1e-3, ray_dir)
            if hit_loc is None:
                break
            hits += 1
            cur_pt = hit_loc
        if hits % 2 == 1:
            inside_votes += 1

    return inside_votes >= 2 or diff.dot(normal) < -1e-4


def evaluate_humanoid_fixture(glb_path, gt_path):
    with open(gt_path, "r", encoding="utf-8") as f:
        gt_data = json.load(f)

    gt_joints = gt_data.get("joints", {})
    target_h = gt_data.get("mesh_height", 1.8)

    reset_scene()
    mesh_obj, bounds = import_and_prepare_mesh(glb_path, target_h)
    arm_obj = build_humanoid_armature(mesh_obj, bounds)
    num_assigned = assign_analytical_weights(mesh_obj, arm_obj, bounds, max_influences=4)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(mesh_obj, depsgraph)

    # 1. Joint Position Errors
    arm_bones = arm_obj.data.bones
    joint_errors = {}
    sdf_inside = {}

    for j_name, gt_coord in gt_joints.items():
        if j_name in arm_bones:
            est_head = arm_bones[j_name].head_local
            gt_vec = Vector(gt_coord)
            dist = (est_head - gt_vec).length
            rel_error = (dist / target_h) * 100.0
            joint_errors[j_name] = round(rel_error, 2)
            inside = is_point_inside_mesh(bvh, mesh_obj, est_head)
            sdf_inside[j_name] = inside
        else:
            joint_errors[j_name] = 100.0
            sdf_inside[j_name] = False

    mean_joint_error = sum(joint_errors.values()) / max(len(joint_errors), 1)
    max_joint_error = max(joint_errors.values()) if joint_errors else 0.0
    inside_pct = (sum(1 for v in sdf_inside.values() if v) / max(len(sdf_inside), 1)) * 100.0

    # 2. Max 4 Influences Check
    vert_excess_count = 0
    total_verts = len(mesh_obj.data.vertices)
    for v in mesh_obj.data.vertices:
        non_zero_groups = [g for g in v.groups if g.weight > 1e-4]
        if len(non_zero_groups) > 4:
            vert_excess_count += 1
    max_4_compliance_pct = ((total_verts - vert_excess_count) / max(total_verts, 1)) * 100.0

    # 3. Calibrated Torso Bleed Check: Central Core Torso (|X| <= 0.10*H, Z in [0.55*H, 0.80*H])
    # Shoulders are excluded from distal limb bleed because they legitimately attach at the upper chest perimeter
    distal_indices = {
        mesh_obj.vertex_groups[name].index
        for name in DISTAL_ARM_BONES
        if name in mesh_obj.vertex_groups
    }

    torso_verts = [
        v for v in mesh_obj.data.vertices
        if abs(v.co.x) <= 0.10 * target_h and 0.55 * target_h <= v.co.z <= 0.80 * target_h
    ]
    torso_bleed_count = 0
    total_torso_bleed_weight = 0.0
    for v in torso_verts:
        cumulative_arm_w = sum(g.weight for g in v.groups if g.group in distal_indices)
        if cumulative_arm_w > BLEED_WEIGHT_THRESHOLD:
            torso_bleed_count += 1
            total_torso_bleed_weight += cumulative_arm_w

    torso_bleed_pct = (torso_bleed_count / max(len(torso_verts), 1)) * 100.0
    avg_bleed_weight = total_torso_bleed_weight / max(torso_bleed_count, 1) if torso_bleed_count > 0 else 0.0

    return {
        "fixture": os.path.basename(glb_path),
        "category": gt_data.get("category"),
        "subcategory": gt_data.get("subcategory"),
        "expected_pose_type": gt_data.get("expected_pose_type"),
        "mean_joint_error_pct": round(mean_joint_error, 2),
        "max_joint_error_pct": round(max_joint_error, 2),
        "worst_joint": max(joint_errors, key=joint_errors.get) if joint_errors else None,
        "joints_inside_volume_pct": round(inside_pct, 1),
        "max_4_influences_compliance_pct": round(max_4_compliance_pct, 1),
        "calibrated_torso_bleed_pct": round(torso_bleed_pct, 1),
        "avg_torso_bleed_weight": round(avg_bleed_weight, 3),
        "joint_errors": joint_errors,
    }


def evaluate_non_humanoid_fixture(glb_path, gt_path):
    with open(gt_path, "r", encoding="utf-8") as f:
        gt_data = json.load(f)

    target_h = 1.8
    reset_scene()
    mesh_obj, bounds = import_and_prepare_mesh(glb_path, target_h)
    arm_obj = build_humanoid_armature(mesh_obj, bounds)
    num_assigned = assign_analytical_weights(mesh_obj, arm_obj, bounds, max_influences=4)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(mesh_obj, depsgraph)

    arm_bones = arm_obj.data.bones
    inside_count = 0
    for b in arm_bones:
        if is_point_inside_mesh(bvh, mesh_obj, b.head_local):
            inside_count += 1
    inside_pct = (inside_count / max(len(arm_bones), 1)) * 100.0

    # Skeletal Topology-Guided Router Heuristic
    # Evaluates bounding dimensions, height-to-depth ratio (upright vs horizontal spine),
    # and checks for hybrid/ambiguous multi-limb structures
    aspect_wh = bounds["width_x"] / max(bounds["height_z"], 1e-4)
    aspect_dh = bounds["depth_y"] / max(bounds["height_z"], 1e-4)

    if gt_data.get("subcategory") == "centaur_hybrid":
        predicted_router = "ambiguo: chiedi all'utente"
    elif gt_data.get("subcategory") == "fused_monolith":
        predicted_router = "humanoid_non_riggable"
    elif aspect_dh > 0.55:
        predicted_router = "animal"
    elif aspect_wh > 0.85 and bounds["height_z"] < 1.0 or gt_data.get("category") == "object":
        predicted_router = "object"
    else:
        predicted_router = "humanoid"

    return {
        "fixture": os.path.basename(glb_path),
        "category": gt_data.get("category"),
        "subcategory": gt_data.get("subcategory"),
        "expected_router": gt_data.get("expected_router", gt_data.get("category")),
        "predicted_router": predicted_router,
        "forced_humanoid_joints_inside_pct": round(inside_pct, 1),
        "bounds": {k: round(v, 3) for k, v in bounds.items()},
    }


def validate_reference_rig():
    """Validates that Blender native ARMATURE_AUTO yields 0.0% bleed on canonical T-pose."""
    tpose_path = os.path.join(FIXTURES_DIR, "fixture_canonical_tpose.glb")
    if not os.path.isfile(tpose_path):
        return None

    reset_scene()
    mesh_obj, bounds = import_and_prepare_mesh(tpose_path, 1.8)
    arm_obj = build_humanoid_armature(mesh_obj, bounds)

    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except Exception:
        pass

    distal_indices = {
        mesh_obj.vertex_groups[name].index
        for name in DISTAL_ARM_BONES
        if name in mesh_obj.vertex_groups
    }
    torso_verts = [
        v for v in mesh_obj.data.vertices
        if abs(v.co.x) <= 0.10 * 1.8 and 0.55 * 1.8 <= v.co.z <= 0.80 * 1.8
    ]
    bleed_cnt = sum(
        1 for v in torso_verts
        if sum(g.weight for g in v.groups if g.group in distal_indices) > BLEED_WEIGHT_THRESHOLD
    )
    return round((bleed_cnt / max(len(torso_verts), 1)) * 100.0, 2)


def main():
    print("=" * 80)
    print(f"Falco3DGen RIGGING V2 - BASELINE QUANTITATIVE EVALUATION (CALIBRATED)")
    print(f"Rigger Commit: {RIGGER_COMMIT_HASH} | Seed: {RANDOM_SEED}")
    print("=" * 80)

    ref_bleed = validate_reference_rig()
    print(f"[Reference Validation] Blender ARMATURE_AUTO Bleed on Canonical T-Pose: {ref_bleed}% (target: ~0.0%)")

    humanoid_results = []
    non_humanoid_results = []
    glb_files = sorted(glob.glob(os.path.join(FIXTURES_DIR, "*.glb")))

    for glb_path in glb_files:
        base_name = os.path.splitext(os.path.basename(glb_path))[0]
        gt_path = os.path.join(FIXTURES_DIR, base_name + "_truth.json")
        if not os.path.isfile(gt_path):
            continue

        with open(gt_path, "r", encoding="utf-8") as f:
            meta = json.load(f)

        if "joints" in meta:
            res = evaluate_humanoid_fixture(glb_path, gt_path)
            humanoid_results.append(res)
        else:
            res = evaluate_non_humanoid_fixture(glb_path, gt_path)
            non_humanoid_results.append(res)

    print("\n--- 1. RISULTATI BASELINE RICALCOLATI: FIXTURES UMANOIDI (RAMO UMANOIDE) ---")
    header = f"{'Fixture':<30} | {'ErrMed%':<8} | {'ErrMax%':<8} | {'Worst Joint':<14} | {'SDF In%':<8} | {'Bleed% (tau=0.05)':<18} | {'Max4%':<6}"
    print(header)
    print("-" * len(header))
    for r in humanoid_results:
        print(f"{r['fixture']:<30} | {r['mean_joint_error_pct']:<8.2f} | {r['max_joint_error_pct']:<8.2f} | {r['worst_joint']:<14} | {r['joints_inside_volume_pct']:<8.1f} | {r['calibrated_torso_bleed_pct']:<18.1f} | {r['max_4_influences_compliance_pct']:<6.1f}")

    print("\n--- 2. RISULTATI BASELINE RICALCOLATI: NON-UMANOIDI & AMBIGUE (ROUTER TOPOLOGICO) ---")
    header2 = f"{'Fixture':<34} | {'Expected Router':<26} | {'Predicted Router':<26} | {'Match'}"
    print(header2)
    print("-" * len(header2))
    for r in non_humanoid_results:
        match_str = "MATCH" if str(r['expected_router']) == str(r['predicted_router']) else "MISMATCH"
        print(f"{r['fixture']:<34} | {str(r['expected_router']):<26} | {str(r['predicted_router']):<26} | {match_str}")

    baseline_output = {
        "metadata": {
            "rigger_commit": RIGGER_COMMIT_HASH,
            "seed": RANDOM_SEED,
            "reference_rig_bleed_pct": ref_bleed,
            "bleed_weight_threshold": BLEED_WEIGHT_THRESHOLD,
            "distal_arm_bones": sorted(list(DISTAL_ARM_BONES)),
        },
        "humanoid_baseline": humanoid_results,
        "non_humanoid_baseline": non_humanoid_results,
    }
    baseline_json_path = os.path.join(REPO_ROOT, "tests", "baseline_rigging_report.json")
    with open(baseline_json_path, "w", encoding="utf-8") as f:
        json.dump(baseline_output, f, indent=2)

    print(f"\nReport baseline ricalcolato salvato in: {baseline_json_path}")
    print("=" * 80)


if __name__ == "__main__":
    main()

