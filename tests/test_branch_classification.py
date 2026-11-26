"""
Branch Classification Validation Suite for Phase 2a.2.
Separately reports branch classification accuracy on Tuning Set and Held-out Set.
"""

import os
import sys
import json
import trimesh

sys.path.insert(0, "/app")
from pixal3d.rigging import estimate_humanoid_joints

FIXTURES_DIR = "/app/tests/fixtures"
HELD_OUT_DIR = "/app/tests/fixtures/held_out"

def evaluate_classification():
    results = {
        "tuning_set": {},
        "held_out_set": {},
        "tuning_accuracy_pct": 0.0,
        "held_out_accuracy_pct": 0.0
    }

    # 1. Tuning Set
    tuning_files = [
        "fixture_canonical_tpose",
        "fixture_canonical_apose",
        "fixture_hand_on_hip",
        "fixture_arm_forward",
        "fixture_big_head",
        "fixture_no_neck",
        "fixture_orientation_asym",
        "fixture_quadruped_dog",
        "fixture_biped_bird",
        "fixture_rigid_sword_chair",
        "fixture_ambiguous_centaur_robot",
        "fixture_non_riggable_fused",
        "real_fixture_paperino",
        "real_fixture_animal",
        "real_fixture_object"
    ]

    manifest_path = os.path.join(FIXTURES_DIR, "gt_manifest.json")
    manifest_entries = {}
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as mf:
            manifest_entries = json.load(mf).get("entries", {})

    print("=== TUNING SET BRANCH CLASSIFICATION ===")
    print(f"{'Fixture':32s} | {'Expected':10s} | {'Actual':10s} | {'Match':7s} | {'Policy':25s}")
    print("-" * 95)

    tuning_correct = 0
    for name in tuning_files:
        path = os.path.join(FIXTURES_DIR, f"{name}.glb")
        if not os.path.exists(path):
            continue
        mesh = trimesh.load(path, force="mesh")
        res = estimate_humanoid_joints(mesh)
        rig = res["riggability"]
        actual_branch = rig["branch"]

        # Expected branch (prefer gt_manifest.json when declared, fallback to documented defaults)
        entry = manifest_entries.get(f"{name}_truth.json", {})
        if "expected_branch" in entry:
            expected_branch = entry["expected_branch"]
        elif name in ["fixture_canonical_tpose", "fixture_canonical_apose", "fixture_no_neck", "fixture_big_head", "fixture_orientation_asym"]:
            expected_branch = "a"
        elif name in ["fixture_hand_on_hip", "fixture_arm_forward", "real_fixture_object"]:
            expected_branch = "b"
        elif name == "fixture_ambiguous_centaur_robot":
            expected_branch = "ambiguous"
        else:
            # Includes real_fixture_paperino (provisional 'c' / fused_base_humanoid_upper) & quadrupeds/props
            expected_branch = "c"

        match = (actual_branch == expected_branch)
        if match:
            tuning_correct += 1

        print(f"{name:32s} | {expected_branch:10s} | {actual_branch:10s} | {'PASS' if match else 'FAIL':7s} | {rig['policy']:25s}")
        results["tuning_set"][name] = {
            "expected": expected_branch,
            "actual": actual_branch,
            "match": match,
            "policy": rig["policy"],
            "pinned_limbs": rig.get("pinned_limbs", [])
        }

    tuning_acc = (tuning_correct / len(tuning_files)) * 100.0
    results["tuning_accuracy_pct"] = round(tuning_acc, 2)
    print(f"\nTUNING SET ACCURACY: {tuning_correct}/{len(tuning_files)} ({tuning_acc:.1f}%)\n")

    # 2. Held-out Set
    held_out_files = [
        "held_out_alien_humanoid",
        "held_out_spider_robot",
        "held_out_floating_drone",
        "held_out_slender_creature"
    ]

    print("=== HELD-OUT SET BRANCH CLASSIFICATION (UNSEEN FIXTURES) ===")
    print(f"{'Fixture':32s} | {'Expected':10s} | {'Actual':10s} | {'Match':7s} | {'Policy':25s}")
    print("-" * 95)

    held_correct = 0
    for name in held_out_files:
        path = os.path.join(HELD_OUT_DIR, f"{name}.glb")
        truth_path = os.path.join(HELD_OUT_DIR, f"{name}_truth.json")
        mesh = trimesh.load(path, force="mesh")
        with open(truth_path) as f:
            gt = json.load(f)
        expected_branch = gt["expected_branch"]

        res = estimate_humanoid_joints(mesh)
        rig = res["riggability"]
        actual_branch = rig["branch"]

        match = (actual_branch == expected_branch)
        if match:
            held_correct += 1

        print(f"{name:32s} | {expected_branch:10s} | {actual_branch:10s} | {'PASS' if match else 'FAIL':7s} | {rig['policy']:25s}")
        results["held_out_set"][name] = {
            "expected": expected_branch,
            "actual": actual_branch,
            "match": match,
            "policy": rig["policy"],
            "pinned_limbs": rig.get("pinned_limbs", [])
        }

    held_acc = (held_correct / len(held_out_files)) * 100.0
    results["held_out_accuracy_pct"] = round(held_acc, 2)
    print(f"\nHELD-OUT SET ACCURACY: {held_correct}/{len(held_out_files)} ({held_acc:.1f}%)\n")

    out_path = "/app/tests/branch_classification_report.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"Report saved to {out_path}")

if __name__ == "__main__":
    evaluate_classification()
