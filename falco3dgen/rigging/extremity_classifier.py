import numpy as np
from typing import Dict, List, Any
from .config import RiggingV2Config

class ExtremityClassifier:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def classify(self, skeleton_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Classifies extremity branches into anatomical roles:
        head, left_arm, right_arm, left_leg, right_leg, and appendages.
        Uses topological clustering and horizontal reach from the torso axis.
        """
        branches = skeleton_data["branches"]
        height = skeleton_data["height"]
        bounds = np.array(skeleton_data["bounds"])
        z_min, z_max = bounds[0][2], bounds[1][2]

        if len(branches) == 0:
            return {
                "classified": {},
                "appendages": [],
                "unclassified": [],
                "num_primary_limbs": 0,
                "missing_roles": ["head", "left_arm", "right_arm", "left_leg", "right_leg"]
            }

        root_coord = skeleton_data.get("root_coord")
        seed_x = float(root_coord[0]) if root_coord is not None else 0.0
        seed_y = float(root_coord[1]) if root_coord is not None else 0.0

        tips = []
        for i, b in enumerate(branches):
            coord = np.array(b["tip_coord"])
            tips.append({
                "branch_index": i,
                "coord": coord,
                "x": coord[0],
                "y": coord[1],
                "z": coord[2],
                "z_norm": (coord[2] - z_min) / max(height, 1e-4),
                "length": b["geodesic_length"]
            })

        classified = {}
        appendages = []
        unassigned = list(range(len(tips)))

        # 1. Identify Head: tip with highest Z
        head_candidates = [i for i in unassigned if tips[i]["z_norm"] >= 0.65]
        if head_candidates:
            head_idx = max(head_candidates, key=lambda i: tips[i]["z"])
            classified["head"] = tips[head_idx]
            unassigned.remove(head_idx)

            # Check other high-Z candidates for head appendages (beak, ears, hat)
            # Must be geometrically attached to cranial region (|dx| <= 0.12*h and z_norm >= 0.80)
            for i in list(unassigned):
                if tips[i]["z_norm"] >= 0.80 and abs(tips[i]["x"] - tips[head_idx]["x"]) <= 0.12 * height:
                    if abs(tips[i]["y"] - tips[head_idx]["y"]) > 0.08 * height:
                        appendages.append({"role": "beak", "tip": tips[i]})
                        unassigned.remove(i)
                    elif tips[i]["z"] > tips[head_idx]["z"] - 0.06 * height:
                        appendages.append({"role": "hat_or_ear", "tip": tips[i]})
                        unassigned.remove(i)

        # 2. Identify Feet / Legs: tips with lowest Z (z_norm <= 0.35)
        # Feet are supported at the bottom of the bounding box
        feet_candidates = [
            i for i in unassigned
            if tips[i]["z_norm"] <= 0.35 and (tips[i]["y"] - seed_y) >= -0.25 * height
        ]
        l_leg_cands = [i for i in feet_candidates if tips[i]["x"] > seed_x + 0.02 * height]
        r_leg_cands = [i for i in feet_candidates if tips[i]["x"] < seed_x - 0.02 * height]

        if l_leg_cands:
            l_foot_idx = max(l_leg_cands, key=lambda i: tips[i]["length"] + abs(tips[i]["x"] - seed_x))
            classified["left_leg"] = tips[l_foot_idx]
            unassigned.remove(l_foot_idx)

        if r_leg_cands:
            r_foot_idx = max(r_leg_cands, key=lambda i: tips[i]["length"] + abs(tips[i]["x"] - seed_x))
            classified["right_leg"] = tips[r_foot_idx]
            unassigned.remove(r_foot_idx)

        # 3. Identify Arms: extremities with horizontal reach from torso axis
        # Arm candidates must be below cranial apex (z_norm <= 0.85) and above ankle level (z_norm >= 0.20)
        arm_candidates = [
            i for i in unassigned
            if 0.20 <= tips[i]["z_norm"] <= 0.85
        ]

        def reach_score(i):
            dx = tips[i]["x"] - seed_x
            dy = tips[i]["y"] - seed_y
            h_dist = np.hypot(dx, dy)
            return h_dist * 0.65 + tips[i]["length"] * 0.35

        # Split into bilateral sides relative to torso midline
        l_arm_cands = [i for i in arm_candidates if tips[i]["x"] >= seed_x - 0.02 * height]
        r_arm_cands = [i for i in arm_candidates if tips[i]["x"] <= seed_x + 0.02 * height]

        if l_arm_cands:
            l_best = max(l_arm_cands, key=reach_score)
            classified["left_arm"] = tips[l_best]
            unassigned.remove(l_best)

        if r_arm_cands:
            if "left_arm" in classified:
                l_pt = classified["left_arm"]["coord"]
                r_valid = [i for i in r_arm_cands if np.linalg.norm(tips[i]["coord"] - l_pt) > 0.18 * height and i in unassigned]
            else:
                r_valid = [i for i in r_arm_cands if i in unassigned]

            if r_valid:
                r_best = max(r_valid, key=reach_score)
                classified["right_arm"] = tips[r_best]
                unassigned.remove(r_best)

        # Fallback if an arm was missed but an unassigned candidate exists on opposite side
        if "right_arm" not in classified and "left_arm" in classified:
            l_pt = classified["left_arm"]["coord"]
            cands = [i for i in unassigned if np.linalg.norm(tips[i]["coord"] - l_pt) > 0.25 * height and 0.15 <= tips[i]["z_norm"] <= 0.85]
            if cands:
                best = max(cands, key=reach_score)
                classified["right_arm"] = tips[best]
                unassigned.remove(best)

        if "left_arm" not in classified and "right_arm" in classified:
            r_pt = classified["right_arm"]["coord"]
            cands = [i for i in unassigned if np.linalg.norm(tips[i]["coord"] - r_pt) > 0.25 * height and 0.15 <= tips[i]["z_norm"] <= 0.85]
            if cands:
                best = max(cands, key=reach_score)
                classified["left_arm"] = tips[best]
                unassigned.remove(best)

        num_primary = len(classified)
        expected_roles = ["head", "left_arm", "right_arm", "left_leg", "right_leg"]
        missing = [r for r in expected_roles if r not in classified]

        return {
            "classified": classified,
            "appendages": appendages,
            "unclassified": [tips[i] for i in unassigned],
            "num_primary_limbs": num_primary,
            "missing_roles": missing
        }
