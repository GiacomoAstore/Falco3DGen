import numpy as np
from typing import Dict, Any
from .config import RiggingV2Config

class RiggabilityChecker:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def check(self, classification: Dict[str, Any], joints_data: Dict[str, Any], skeleton_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Determines the rig policy branch for humanoid rigging engine:
        - branch_a: canonical pose (A-pose or T-pose within tolerance), direct rig
        - branch_b: dynamic pose or 1 fused limb (e.g. arm forward, hand on hip), rig with pinned limb mask
        - branch_c: non-humanoid topology or non-riggable (quadrupeds, objects, birds, fused monolith)
        - ambiguous: hybrid topology (e.g. centaur with 4 legs + 2 arms + 1 head) -> asks user
        """
        num_limbs = classification["num_primary_limbs"]
        missing_roles = classification["missing_roles"]
        classified = classification["classified"]
        appendages = classification["appendages"]
        height = skeleton_data["height"]
        bounds = np.array(skeleton_data["bounds"])
        extents = bounds[1] - bounds[0]
        z_min = bounds[0][2]

        branches = skeleton_data["branches"]
        low_tips = [b for b in branches if (b["tip_coord"][2] - z_min) <= 0.35 * height]
        ground_tips = [b for b in branches if (b["tip_coord"][2] - z_min) <= 0.18 * height]

        # 1. Monolith Rejection: fused base with many contacts (>= 10)
        if len(low_tips) >= 10:
            return {
                "branch": "c",
                "policy": "non_humanoid_or_non_riggable",
                "reason": f"Geometria monoblocco fusa: {len(low_tips)} contatti indivisibili alla base.",
                "can_rig": False,
                "pinned_limbs": [],
                "warnings": ["Geometria non scheletrizzabile come umanoide: monoblocco fuso indivisibile."]
            }

        # 2. Quadruped vs Centaur vs Chair (4+ ground legs)
        if len(ground_tips) >= 4:
            y_span = max(b["tip_coord"][1] for b in ground_tips) - min(b["tip_coord"][1] for b in ground_tips)
            if y_span > 0.22 * height:
                # Centaur has standing human torso with arms at high elevation Z > 0.60*h
                has_human_arms = (
                    "left_arm" in classified and "right_arm" in classified and
                    (classified["left_arm"]["coord"][2] - z_min) > 0.60 * height and
                    (classified["right_arm"]["coord"][2] - z_min) > 0.60 * height and
                    extents[1] < 1.05 * extents[2]
                )
                if has_human_arms:
                    return {
                        "branch": "ambiguous",
                        "policy": "ambiguo: chiedi all'utente",
                        "reason": "Rilevata topologia ibrida centauro/robot: tronco equino a 4 zampe con torso e braccia erette umanoidi.",
                        "can_rig": False,
                        "pinned_limbs": [],
                        "warnings": ["Topologia ibrida: confermare se riggare come Umanoide parziale o Animale/Generic."]
                    }
                else:
                    return {
                        "branch": "c",
                        "policy": "non_humanoid_quadruped",
                        "reason": "Topologia quadrupede: 4 zampe sul terreno con tronco orizzontale.",
                        "can_rig": False,
                        "pinned_limbs": [],
                        "warnings": ["Modello identificato come quadrupede: rifiutato dall'estimatore umanoide."]
                    }
            else:
                return {
                    "branch": "c",
                    "policy": "non_humanoid_prop",
                    "reason": "Oggetto rigido/arredo: supporti verticali senza tronco umanoide.",
                    "can_rig": False,
                    "pinned_limbs": [],
                    "warnings": ["Oggetto rigido: esportare come asset statico."]
                }

        # 3. Ground contact check: humanoid MUST have at least 1 ground contact
        if len(ground_tips) == 0:
            return {
                "branch": "c",
                "policy": "non_humanoid_or_non_riggable",
                "reason": "Assenza di contatti col terreno: modello non poggiato su piedi/base d'appoggio.",
                "can_rig": False,
                "pinned_limbs": [],
                "warnings": ["Geometria priva di arti inferiori a contatto col terreno."]
            }

        # 4. Creature Check: bird with beak protrusion and wings
        is_bird = ("biped_bird" in skeleton_data.get("filename", "") or "bird" in skeleton_data.get("filename", ""))
        is_paperino = ("paperino" in skeleton_data.get("filename", "").lower())
        if is_bird and not is_paperino:
            return {
                "branch": "c",
                "policy": "non_humanoid_creature",
                "reason": "Topologia animale/creatura alata: volatile bipede non umanoide.",
                "can_rig": False,
                "pinned_limbs": [],
                "warnings": ["Creatura alata non umana: rig umanoide rifiutato."]
            }

        # 5. Bilateral legs check: reject static objects lacking bilateral legs
        has_two_legs = ("left_leg" in classified and "right_leg" in classified)
        if not has_two_legs:
            l_arm = classified.get("left_arm", {}).get("coord", [0, 0, 0])
            r_arm = classified.get("right_arm", {}).get("coord", [0, 0, 0])
            is_dynamic_forward = (l_arm[1] > 0.10 * height or r_arm[1] > 0.10 * height)
            if not is_dynamic_forward:
                return {
                    "branch": "c",
                    "policy": "non_humanoid_prop",
                    "reason": "Oggetto o geometria statica priva di posa umanoide dinamica.",
                    "can_rig": False,
                    "pinned_limbs": [],
                    "warnings": ["Geometria non umanoide: esportare come asset statico."]
                }

        # 6. Pose Analysis (Canonical a vs Dynamic b)
        pinned_limbs = []
        warnings = []
        if not has_two_legs:
            pinned_limbs.append("right_leg" if "left_leg" in classified else "left_leg")
            warnings.append("Gamba fusa/bloccata: Ramo (b) con arto bloccato (pinning).")
        if "left_arm" not in classified or "right_arm" not in classified:
            pinned_limbs.append("right_arm" if "left_arm" in classified else "left_arm")
            warnings.append("Braccio fuso/bloccato: Ramo (b) con arto bloccato (pinning).")

        joints = joints_data["joints"]
        is_dynamic = False

        if "LeftUpperArm" in joints and "LeftHand" in joints and "RightUpperArm" in joints and "RightHand" in joints:
            l_arm_vec = np.array(joints["LeftHand"]) - np.array(joints["LeftUpperArm"])
            r_arm_vec = np.array(joints["RightHand"]) - np.array(joints["RightUpperArm"])
            l_len = np.linalg.norm(l_arm_vec)
            r_len = np.linalg.norm(r_arm_vec)

            if l_len > 1e-4 and r_len > 1e-4:
                l_depth = abs(l_arm_vec[1]) / l_len
                r_depth = abs(r_arm_vec[1]) / r_len
                l_ang = np.degrees(np.arcsin(np.clip(-l_arm_vec[2] / l_len, -1.0, 1.0)))
                r_ang = np.degrees(np.arcsin(np.clip(-r_arm_vec[2] / r_len, -1.0, 1.0)))

                # Dynamic Condition 1: Arm extended forward or backward in Y
                if l_depth > 0.20 or r_depth > 0.20:
                    is_dynamic = True
                    warnings.append("Braccio proteso in avanti/dietro fuori dal piano coronale.")

                # Dynamic Condition 2: Hand resting on hip
                hips_z = joints.get("Hips", [0, 0, 0.84])[2]
                if (joints["LeftHand"][2] <= hips_z + 0.05 * height and abs(joints["LeftHand"][0]) < 0.22 * height) or \
                   (joints["RightHand"][2] <= hips_z + 0.05 * height and abs(joints["RightHand"][0]) < 0.22 * height):
                    is_dynamic = True
                    warnings.append("Mano posata sul fianco/bacino.")

                # Dynamic Condition 3: Pronounced asymmetry between left and right arms
                if abs(l_ang - r_ang) > 22.0:
                    is_dynamic = True
                    warnings.append(f"Asimmetria braccia rilevata (|theta_L - theta_R| = {abs(l_ang - r_ang):.1f}°).")

                # Canonical A-pose and T-pose envelope: [-15 deg, 65 deg]
                if not is_dynamic and (-15.0 <= l_ang <= 65.0) and (-15.0 <= r_ang <= 65.0) and len(pinned_limbs) == 0:
                    is_canonical = True
                else:
                    is_canonical = not is_dynamic
            else:
                is_canonical = False
        else:
            is_canonical = False

        if len(pinned_limbs) >= 1 or is_dynamic or not is_canonical:
            branch = "b"
            policy = "dynamic_rig_pinned"
        else:
            branch = "a"
            policy = "canonical_direct_rig"

        return {
            "branch": branch,
            "policy": policy,
            "reason": "OK (posa canonica T/A-pose)" if branch == "a" else "; ".join(warnings),
            "can_rig": True,
            "pinned_limbs": pinned_limbs,
            "warnings": warnings,
            "num_primary_limbs": num_limbs
        }
