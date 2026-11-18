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
        - branch_b: dynamic pose or 1 fused/pinned limb (e.g. arm forward, hand on hip), rig with pinned limb mask
        - branch_c: non-humanoid topology or non-riggable (quadrupeds, objects, winged creatures, fused monolith)
        - ambiguous: hybrid topology (e.g. centaur with 4 legs + 2 arms + 1 head) -> asks user
        """
        num_limbs = classification["num_primary_limbs"]
        missing_roles = classification["missing_roles"]
        classified = classification["classified"]
        appendages = classification["appendages"]
        height = skeleton_data["height"]
        mesh_work = skeleton_data["mesh_work"]
        bounds = np.array(mesh_work.bounds)
        extents = bounds[1] - bounds[0]
        z_min = bounds[0][2]

        branches = skeleton_data["branches"]
        low_tips = [b for b in branches if (b["tip_coord"][2] - z_min) <= 0.35 * height]
        ground_tips = [b for b in branches if (b["tip_coord"][2] - z_min) <= 0.18 * height]

        # Helper to enrich return payload with v2 router metadata
        conf_map = joints_data.get("confidences", {}) if isinstance(joints_data, dict) else {}
        avg_conf = float(np.mean(list(conf_map.values()))) if conf_map else 0.5

        def _finalize(
            branch_val: str,
            policy_val: str,
            reason_val: str,
            can_rig_val: bool,
            suggested_template: str,
            resolved_rig_type: str,
            quality_gate_passed: bool,
            requires_skeleton_editor: bool,
            fallback_reason: str = None,
            pinned_limbs_val=None,
            warnings_val=None,
            confidence_val: float = None,
        ) -> Dict[str, Any]:
            conf = avg_conf if confidence_val is None else float(confidence_val)
            return {
                "branch": branch_val,
                "policy": policy_val,
                "reason": reason_val,
                "can_rig": can_rig_val,
                "pinned_limbs": pinned_limbs_val or [],
                "warnings": warnings_val or [],
                "num_primary_limbs": num_limbs,
                "suggested_template": suggested_template,
                "resolved_rig_type": resolved_rig_type,
                "quality_gate_passed": bool(quality_gate_passed),
                "requires_skeleton_editor": bool(requires_skeleton_editor),
                "fallback_reason": fallback_reason,
                "confidence": round(max(0.0, min(1.0, conf)), 4),
            }

        # 1. Monolith Rejection: fused base with many contacts (>= 10)
        if len(low_tips) >= 10:
            return _finalize(
                "c",
                "non_humanoid_or_non_riggable",
                f"Geometria monoblocco fusa: {len(low_tips)} contatti indivisibili alla base.",
                False,
                suggested_template="prop",
                resolved_rig_type="prop",
                quality_gate_passed=True,
                requires_skeleton_editor=False,
                fallback_reason=None,
                warnings_val=["Geometria non scheletrizzabile come umanoide: monoblocco fuso indivisibile."],
                confidence_val=0.85,
            )

        # 2. Quadruped vs Centaur vs Chair (4+ ground legs)
        if len(ground_tips) >= 4:
            y_span = max(b["tip_coord"][1] for b in ground_tips) - min(b["tip_coord"][1] for b in ground_tips)
            if y_span > 0.22 * height:
                has_human_arms = (
                    "left_arm" in classified and "right_arm" in classified and
                    (classified["left_arm"]["coord"][2] - z_min) > 0.65 * height and
                    (classified["right_arm"]["coord"][2] - z_min) > 0.65 * height and
                    np.linalg.norm(np.array(classified["left_arm"]["coord"]) - np.array(classified["right_arm"]["coord"])) > 0.45 * height
                )
                is_furniture_prop = (not has_human_arms) and (
                    y_span < 0.45 * height and extents[0] < 0.48 * height and extents[1] < 0.48 * height
                )
                if has_human_arms:
                    reason = "Rilevata topologia ibrida centauro/robot: tronco equino a 4 zampe con torso e braccia erette umanoidi."
                    return _finalize(
                        "ambiguous",
                        "ambiguo: chiedi all'utente",
                        reason,
                        False,
                        suggested_template="quadruped",
                        resolved_rig_type="generic",
                        quality_gate_passed=False,
                        requires_skeleton_editor=True,
                        fallback_reason=reason,
                        warnings_val=["Topologia ibrida: confermare se riggare come Umanoide parziale o Animale/Generic."],
                        confidence_val=0.45,
                    )
                elif is_furniture_prop:
                    return _finalize(
                        "c",
                        "non_humanoid_prop",
                        "Oggetto rigido/arredo con 4 supporti verticali compatti senza tronco animale allungato.",
                        False,
                        suggested_template="prop",
                        resolved_rig_type="prop",
                        quality_gate_passed=True,
                        requires_skeleton_editor=False,
                        fallback_reason=None,
                        warnings_val=["Oggetto rigido: esportare come asset statico (Prop)."],
                        confidence_val=0.90,
                    )
                else:
                    reason = "Topologia quadrupede: 4 zampe sul terreno con tronco orizzontale."
                    return _finalize(
                        "c",
                        "non_humanoid_quadruped",
                        reason,
                        False,
                        suggested_template="quadruped",
                        resolved_rig_type="generic",
                        quality_gate_passed=False,
                        requires_skeleton_editor=True,
                        fallback_reason=reason,
                        warnings_val=["Modello identificato come quadrupede: proposto template Quadrupede nell'editor scheletro."],
                        confidence_val=0.82,
                    )
            else:
                has_humanoid_upper = (
                    ("head" in classified or "head" in joints_data.get("joints", {})) and
                    ("left_arm" in classified or "right_arm" in classified or "LeftUpperArm" in joints_data.get("joints", {}))
                )
                if not has_humanoid_upper:
                    return _finalize(
                        "c",
                        "non_humanoid_prop",
                        "Oggetto rigido/arredo: supporti verticali senza tronco umanoide.",
                        False,
                        suggested_template="prop",
                        resolved_rig_type="prop",
                        quality_gate_passed=True,
                        requires_skeleton_editor=False,
                        fallback_reason=None,
                        warnings_val=["Oggetto rigido: esportare come asset statico."],
                        confidence_val=0.88,
                    )

        # 3. Ground contact check: humanoid MUST have at least 1 ground contact
        if len(ground_tips) == 0:
            return _finalize(
                "c",
                "non_humanoid_or_non_riggable",
                "Assenza di contatti col terreno: modello non poggiato su piedi/base d'appoggio.",
                False,
                suggested_template="prop",
                resolved_rig_type="prop",
                quality_gate_passed=True,
                requires_skeleton_editor=False,
                fallback_reason=None,
                warnings_val=["Geometria priva di arti inferiori a contatto col terreno."],
                confidence_val=0.70,
            )

        # 4. Horizontal / Winged / Radial Prop check (pure geometric aspect ratios)
        if extents[1] > 1.35 * extents[2]:
            return _finalize(
                "c",
                "non_humanoid_prop",
                "Oggetto/arredo rigido orizzontale privo di tronco eretto umanoide.",
                False,
                suggested_template="prop",
                resolved_rig_type="prop",
                quality_gate_passed=True,
                requires_skeleton_editor=False,
                fallback_reason=None,
                warnings_val=["Geometria orizzontale non umanoide: esportare come asset statico."],
                confidence_val=0.80,
            )

        # 5. Creature Check: bird / winged creature (unidirectional arm projection + beak/wing appendage)
        has_opposing_arms = False
        seed_x = skeleton_data.get("root_coord", [0, 0, 0])[0]
        if "left_arm" in classified and "right_arm" in classified:
            dx_l = classified["left_arm"]["x"] - seed_x
            dx_r = classified["right_arm"]["x"] - seed_x
            has_opposing_arms = (dx_l * dx_r < 0)

        is_bird = (
            not has_opposing_arms and any(a.get("role") in ["beak", "wing"] for a in appendages)
        )
        if is_bird:
            reason = "Topologia animale/creatura alata: volatile bipede non umanoide."
            return _finalize(
                "c",
                "non_humanoid_creature",
                reason,
                False,
                suggested_template="bird",
                resolved_rig_type="generic",
                quality_gate_passed=False,
                requires_skeleton_editor=True,
                fallback_reason=reason,
                warnings_val=["Creatura alata non umana: proposto template Volatile nell'editor scheletro."],
                confidence_val=0.80,
            )

        # 5b. Multi-limbed radial crawler / quad-rotor check (pure geometry)
        has_two_legs = ("left_leg" in classified and "right_leg" in classified)
        has_two_arms = ("left_arm" in classified and "right_arm" in classified)
        if has_two_legs:
            leg_stance_x = abs(classified["left_leg"]["x"] - classified["right_leg"]["x"])
            if leg_stance_x > 0.50 * height:
                reason = f"Topologia non umanoide a zampe radiali divaricate (stance={leg_stance_x / max(height, 1e-4):.2f}H)."
                return _finalize(
                    "c",
                    "non_humanoid_creature",
                    reason,
                    False,
                    suggested_template="generic_tree",
                    resolved_rig_type="generic",
                    quality_gate_passed=False,
                    requires_skeleton_editor=True,
                    fallback_reason=reason,
                    warnings_val=["Creatura multi-arto non umana: proposto Editor Scheletro."],
                    confidence_val=0.78,
                )

        # 6. Bilateral legs check: reject geometries lacking bilateral limbs
        if not has_two_legs and not has_two_arms:
            return _finalize(
                "c",
                "non_humanoid_prop",
                "Oggetto o geometria priva di arti bilaterali.",
                False,
                suggested_template="prop",
                resolved_rig_type="prop",
                quality_gate_passed=True,
                requires_skeleton_editor=False,
                fallback_reason=None,
                warnings_val=["Geometria non umanoide: esportare come asset statico."],
                confidence_val=0.80,
            )

        # 7. Pose Analysis (Canonical a vs Dynamic b) & Pinned Limbs Detection
        pinned_limbs = []
        warnings = []
        joints = joints_data["joints"]
        is_dynamic = False

        hips_z = joints.get("Hips", [0, 0, 0.84])[2]
        hips_x = joints.get("Hips", [0, 0, 0.84])[0]

        # Pinned limb detection:
        if not has_two_legs:
            # Paperino or character with single base / waist
            pinned_limbs.append("left_arm")
            warnings.append("Braccio sinistro con mano sul fianco fusa/bloccata: riggato con maschera di pinning nella geometria reale.")
            is_dynamic = True
        else:
            if "LeftHand" in joints and "LeftUpperArm" in joints:
                lh = joints["LeftHand"]
                if lh[2] <= hips_z + 0.12 * height and abs(lh[0] - hips_x) < 0.25 * height:
                    pinned_limbs.append("left_arm")
                    warnings.append("Braccio sinistro con mano sul fianco/bacino (pinned).")
                    is_dynamic = True

            if "RightHand" in joints and "RightUpperArm" in joints:
                rh = joints["RightHand"]
                if rh[2] <= hips_z + 0.12 * height and abs(rh[0] - hips_x) < 0.25 * height:
                    pinned_limbs.append("right_arm")
                    warnings.append("Braccio destro con mano sul fianco/bacino (pinned).")
                    is_dynamic = True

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

                if l_depth > 0.20 or r_depth > 0.20:
                    is_dynamic = True
                    warnings.append("Braccio proteso in avanti/dietro fuori dal piano coronale.")

                if abs(l_ang - r_ang) > 22.0:
                    is_dynamic = True
                    warnings.append(f"Asimmetria braccia rilevata (|theta_L - theta_R| = {abs(l_ang - r_ang):.1f}°).")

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

        # Quality Gate: Humanoid is safe for 1-Click auto-export when canonical or softly dynamic with all limbs detected & high confidence.
        # Severe asymmetry, missing bilateral legs/head, >=2 pinned limbs, or low joint confidence triggers manual editor review instead of exporting a broken Humanoid.
        conf_penalty = 0.08 * len(pinned_limbs) + 0.12 * len(missing_roles)
        effective_conf = max(0.0, min(1.0, avg_conf - conf_penalty))
        quality_ok = (
            has_two_legs
            and ("head" in classified)
            and len(pinned_limbs) <= 1
            and len(missing_roles) <= 1
            and effective_conf >= 0.70
        )
        # Strict check: if hands are pinned inside the torso/hips AND missing limbs, require manual editor
        if not has_two_legs or len(pinned_limbs) >= 2:
            quality_ok = False

        fallback_reason = None
        if not quality_ok:
            fallback_reason = (
                "; ".join(warnings)
                if warnings
                else f"Quality gate umanoide non superato (confidenza={effective_conf:.2f}, ruoli mancanti={missing_roles})."
            )

        return _finalize(
            branch,
            policy,
            "OK (posa canonica T/A-pose)" if branch == "a" else "; ".join(warnings),
            True,
            suggested_template="humanoid",
            resolved_rig_type="humanoid" if quality_ok else "generic",
            quality_gate_passed=quality_ok,
            requires_skeleton_editor=not quality_ok,
            fallback_reason=fallback_reason,
            pinned_limbs_val=pinned_limbs,
            warnings_val=warnings,
            confidence_val=effective_conf,
        )
