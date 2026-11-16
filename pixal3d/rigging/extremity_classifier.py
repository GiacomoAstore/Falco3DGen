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
        head_candidates = [i for i in unassigned if tips[i]["z_norm"] >= 0.70]
        if head_candidates:
            head_idx = max(head_candidates, key=lambda i: tips[i]["z"])
            classified["head"] = tips[head_idx]
            unassigned.remove(head_idx)

            # Check other high-Z candidates for head appendages (beak, ears, hat)
            for i in list(unassigned):
                if tips[i]["z_norm"] >= 0.65:
                    if tips[i]["y"] > tips[head_idx]["y"] + 0.08 * height:
                        appendages.append({"role": "beak", "tip": tips[i]})
                        unassigned.remove(i)
                    elif tips[i]["z"] > tips[head_idx]["z"] - 0.06 * height:
                        appendages.append({"role": "hat_or_ear", "tip": tips[i]})
                        unassigned.remove(i)

        # 2. Identify Feet: tips with lowest Z (z_norm <= 0.35)
        # Exclude posterior tail tips pointing backwards (Y < -0.15 * height)
        feet_candidates = [
            i for i in unassigned
            if tips[i]["z_norm"] <= 0.35 and tips[i]["y"] >= -0.15 * height
        ]
        l_candidates = [i for i in feet_candidates if tips[i]["x"] > 0.03 * height]
        r_candidates = [i for i in feet_candidates if tips[i]["x"] < -0.03 * height]

        if l_candidates:
            l_foot_idx = max(l_candidates, key=lambda i: tips[i]["x"])
            classified["left_leg"] = tips[l_foot_idx]
            unassigned.remove(l_foot_idx)

        if r_candidates:
            r_foot_idx = min(r_candidates, key=lambda i: tips[i]["x"])
            classified["right_leg"] = tips[r_foot_idx]
            unassigned.remove(r_foot_idx)

        # 3. Identify Arms: remaining extremities with significant lateral X or forward Y
        # Strictly below head/cranium level (z_norm <= 0.82)
        l_arm_candidates = [
            i for i in unassigned
            if tips[i]["x"] > 0.03 * height and tips[i]["z_norm"] <= 0.82
        ]
        r_arm_candidates = [
            i for i in unassigned
            if tips[i]["x"] < -0.03 * height and tips[i]["z_norm"] <= 0.82
        ]

        if l_arm_candidates:
            # Pick tip with largest lateral reach or furthest forward Y
            l_arm_idx = max(l_arm_candidates, key=lambda i: tips[i]["x"] + max(0.0, tips[i]["y"]))
            classified["left_arm"] = tips[l_arm_idx]
            unassigned.remove(l_arm_idx)

        if r_arm_candidates:
            r_arm_idx = min(r_arm_candidates, key=lambda i: tips[i]["x"] - max(0.0, tips[i]["y"]))
            classified["right_arm"] = tips[r_arm_idx]
            unassigned.remove(r_arm_idx)

        # 4. Remaining extremities are appendages (tail, wings, etc.)
        for i in unassigned:
            coord = tips[i]["coord"]
            if tips[i]["z_norm"] <= 0.45 and tips[i]["y"] < -0.08 * height:
                appendages.append({"role": "tail", "tip": tips[i]})
            elif abs(tips[i]["x"]) > 0.35 * height:
                appendages.append({"role": "wing", "tip": tips[i]})
            else:
                appendages.append({"role": "extra_appendage", "tip": tips[i]})

        primary_roles = ["head", "left_arm", "right_arm", "left_leg", "right_leg"]
        num_primary = sum(1 for r in primary_roles if r in classified)

        return {
            "classified": classified,
            "appendages": appendages,
            "num_primary_limbs": num_primary,
            "missing_roles": [r for r in primary_roles if r not in classified]
        }
