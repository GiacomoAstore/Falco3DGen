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
                "num_primary_limbs": 0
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

        # 1. Identify Head
        # Highest Z near torso midline (|X| <= 0.25 * width)
        head_candidates = [i for i in unassigned if tips[i]["z_norm"] >= 0.70]
        if head_candidates:
            # Sort by highest Z
            head_idx = max(head_candidates, key=lambda i: tips[i]["z"])
            classified["head"] = tips[head_idx]
            unassigned.remove(head_idx)
            
            # Check for head appendages (beak or hat)
            for i in list(unassigned):
                if tips[i]["z_norm"] >= 0.65:
                    # Check if projecting forward (+Y) relative to head -> beak
                    if tips[i]["y"] > tips[head_idx]["y"] + 0.08 * height:
                        appendages.append({"role": "beak", "tip": tips[i]})
                        unassigned.remove(i)
                    elif tips[i]["z"] > tips[head_idx]["z"] - 0.05 * height:
                        appendages.append({"role": "hat_or_ear", "tip": tips[i]})
                        unassigned.remove(i)

        # 2. Identify Feet / Legs
        # Lowest Z
        feet_candidates = [i for i in unassigned if tips[i]["z_norm"] <= 0.35]
        if len(feet_candidates) >= 2:
            # Separate by X: character left (X > 0), character right (X < 0)
            sorted_feet = sorted(feet_candidates, key=lambda i: tips[i]["x"])
            r_foot_idx = sorted_feet[0]  # most negative X
            l_foot_idx = sorted_feet[-1] # most positive X
            classified["right_leg"] = tips[r_foot_idx]
            classified["left_leg"] = tips[l_foot_idx]
            unassigned.remove(r_foot_idx)
            if l_foot_idx in unassigned:
                unassigned.remove(l_foot_idx)
        elif len(feet_candidates) == 1:
            idx = feet_candidates[0]
            if tips[idx]["x"] < 0:
                classified["right_leg"] = tips[idx]
            else:
                classified["left_leg"] = tips[idx]
            unassigned.remove(idx)

        # 3. Identify Arms / Hands
        # Remaining extremities with z_norm roughly in [0.25, 0.85]
        arm_candidates = [i for i in unassigned if 0.20 <= tips[i]["z_norm"] <= 0.90]
        if len(arm_candidates) >= 2:
            sorted_arms = sorted(arm_candidates, key=lambda i: tips[i]["x"])
            r_arm_idx = sorted_arms[0]
            l_arm_idx = sorted_arms[-1]
            classified["right_arm"] = tips[r_arm_idx]
            classified["left_arm"] = tips[l_arm_idx]
            unassigned.remove(r_arm_idx)
            if l_arm_idx in unassigned:
                unassigned.remove(l_arm_idx)
        elif len(arm_candidates) == 1:
            idx = arm_candidates[0]
            if tips[idx]["x"] < 0:
                classified["right_arm"] = tips[idx]
            else:
                classified["left_arm"] = tips[idx]
            unassigned.remove(idx)

        # 4. Check remaining unassigned for tail or appendages
        for i in list(unassigned):
            coord = tips[i]["coord"]
            # Low Z and backward (-Y) -> tail
            if tips[i]["z_norm"] <= 0.50 and tips[i]["y"] < -0.10 * height:
                appendages.append({"role": "tail", "tip": tips[i]})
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
