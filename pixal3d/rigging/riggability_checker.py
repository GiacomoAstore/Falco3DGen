import numpy as np
from typing import Dict, Any
from .config import RiggingV2Config

class RiggabilityChecker:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def check(self, classification: Dict[str, Any], joints_data: Dict[str, Any], height: float) -> Dict[str, Any]:
        """
        Determines the rig policy branch:
        - branch_a: canonical pose (A or T pose), direct rig
        - branch_b: dynamic pose or 1 fused limb, rig with warning and pinned limb mask
        - branch_c: non-riggable (missing >= 3 primary limbs or non-humanoid topology)
        """
        num_limbs = classification["num_primary_limbs"]
        missing_roles = classification["missing_roles"]
        classified = classification["classified"]

        # Rule 1: Non-riggable if missing >= 3 primary limbs
        if num_limbs < 3:
            return {
                "branch": "c",
                "policy": "non_riggable",
                "reason": f"Topologia non umanoide o troppi arti mancanti ({len(missing_roles)} mancanti: {missing_roles})",
                "can_rig": False,
                "pinned_limbs": [],
                "warnings": ["Geometria non scheletrizzabile come umanoide. Si consiglia esportazione come oggetto statico."]
            }

        # Rule 2: Check for fused limb (e.g. hand on hip or arm resting on torso)
        pinned_limbs = []
        warnings = []

        # If exactly 1 arm is missing from classification, it is likely fused into the torso/hip
        if "left_arm" not in classified and "right_arm" in classified:
            pinned_limbs.append("left_arm")
            warnings.append("Braccio sinistro fuso con il busto/fianco: rig impostato in Ramo (b) con arto bloccato.")
        elif "right_arm" not in classified and "left_arm" in classified:
            pinned_limbs.append("right_arm")
            warnings.append("Braccio destro fuso con il busto/fianco: rig impostato in Ramo (b) con arto bloccato.")

        # Check pose dynamics: angle of arms relative to canonical T/A pose
        joints = joints_data["joints"]
        is_dynamic = False

        if "LeftUpperArm" in joints and "LeftHand" in joints:
            l_arm_vec = np.array(joints["LeftHand"]) - np.array(joints["LeftUpperArm"])
            # In canonical T-pose, arm is primarily along +X (l_arm_vec[0] > 0, l_arm_vec[1] ~ 0, l_arm_vec[2] ~ 0)
            # If Y component is large (arm forward) or Z points down (arm on hip), it is dynamic
            arm_len = np.linalg.norm(l_arm_vec)
            if arm_len > 1e-4:
                norm_vec = l_arm_vec / arm_len
                if abs(norm_vec[1]) > 0.25 or norm_vec[2] < -0.40:
                    is_dynamic = True

        if "RightUpperArm" in joints and "RightHand" in joints:
            r_arm_vec = np.array(joints["RightHand"]) - np.array(joints["RightUpperArm"])
            arm_len = np.linalg.norm(r_arm_vec)
            if arm_len > 1e-4:
                norm_vec = r_arm_vec / arm_len
                if abs(norm_vec[1]) > 0.25 or norm_vec[2] < -0.40:
                    is_dynamic = True

        # Branch decision
        if len(pinned_limbs) == 1 or is_dynamic or num_limbs == 4:
            branch = "b"
            policy = "dynamic_rig_pinned"
            if is_dynamic and not pinned_limbs:
                warnings.append("Posa dinamica rilevata: scheletro adattato alla geometria. Si consiglia rig Generic o normalizzazione per Humanoid.")
        else:
            branch = "a"
            policy = "canonical_direct_rig"

        return {
            "branch": branch,
            "policy": policy,
            "reason": "OK" if branch == "a" else "; ".join(warnings),
            "can_rig": True,
            "pinned_limbs": pinned_limbs,
            "warnings": warnings,
            "num_primary_limbs": num_limbs
        }
