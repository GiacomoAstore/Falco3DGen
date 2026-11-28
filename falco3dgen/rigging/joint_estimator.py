import numpy as np
import trimesh
from typing import Dict, Any, Tuple
from .config import RiggingV2Config

class JointEstimator:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def refine_cross_section_centroid(
        self, mesh: trimesh.Trimesh, point: np.ndarray, tangent: np.ndarray, search_radius: float
    ) -> Tuple[np.ndarray, bool]:
        """
        Sub-voxel continuous refinement: slices mesh with an orthogonal cross-section plane
        and returns the continuous 3D centroid of the local limb/torso cross section.
        """
        norm_t = np.linalg.norm(tangent)
        if norm_t < 1e-6:
            return point.copy(), False
        tangent = tangent / norm_t

        try:
            sec = mesh.section(plane_origin=point, plane_normal=tangent)
            if sec is not None and len(sec.vertices) >= 3:
                dists = np.linalg.norm(sec.vertices - point, axis=1)
                valid = sec.vertices[dists <= search_radius]
                if len(valid) >= 3:
                    centroid = np.mean(valid, axis=0)
                    return centroid, True
        except Exception:
            pass
        return point.copy(), False

    def _find_crotch_z(self, mesh: trimesh.Trimesh, z_min: float, height: float, seed_x: float, seed_y: float) -> float:
        """Finds physiological crotch height where bilateral legs merge into solid pelvis."""
        min_z = z_min + 0.38 * height
        max_z = z_min + 0.56 * height
        consec_hits = 0
        first_hit = None
        for z in np.linspace(z_min + 0.36 * height, z_min + 0.58 * height, 24):
            sec = mesh.section(plane_origin=[seed_x, seed_y, z], plane_normal=[0.0, 0.0, 1.0])
            if sec is not None and len(sec.vertices) >= 8:
                xs = sec.vertices[:, 0] - seed_x
                has_left = np.any(xs > 0.03 * height)
                has_right = np.any(xs < -0.03 * height)
                has_center = np.any(np.abs(xs) < 0.02 * height)
                if has_left and has_right and has_center:
                    if float(z) >= z_min + 0.44 * height:
                        return float(np.clip(z, min_z, max_z))
                    consec_hits += 1
                    if first_hit is None:
                        first_hit = float(z)
                    if consec_hits >= 2:
                        return float(np.clip(first_hit, min_z, max_z))
                    continue
            consec_hits = 0
            first_hit = None
        return float(z_min + 0.467 * height)

    def _find_neck_z(self, mesh: trimesh.Trimesh, crotch_z: float, z_min: float, height: float, seed_x: float, seed_y: float) -> float:
        """Finds physiological neck height by detecting horizontal narrowing below cranium."""
        v = mesh.vertices
        torso_v = v[np.abs(v[:, 1] - seed_y) < 0.20 * height]
        lo = max(crotch_z + 0.20 * height, z_min + 0.65 * height)
        hi = z_min + 0.88 * height
        z_levels = np.linspace(lo, max(lo + 0.02 * height, hi), 28)
        widths = []
        for z in z_levels:
            layer = torso_v[np.abs(torso_v[:, 2] - z) < 0.015 * height]
            if len(layer) >= 4:
                widths.append((float(z), float(np.max(layer[:, 0]) - np.min(layer[:, 0]))))
        if widths:
            best_z = float(min(widths, key=lambda x: x[1])[0])
            return float(np.clip(best_z, z_min + 0.65 * height, z_min + 0.88 * height))
        return float(z_min + 0.813 * height)

    def estimate(self, skeleton_data: Dict[str, Any], classification: Dict[str, Any]) -> Dict[str, Any]:
        """
        Estimates 19 Mecanim humanoid joints from curve skeleton and refines them
        using continuous orthogonal cross-section centroids (sub-voxel refinement).
        Enforces anatomical station hierarchy and medial line symmetry.
        """
        mesh = skeleton_data["mesh_work"]
        branches = skeleton_data["branches"]
        height = skeleton_data["height"]
        bounds = np.array(skeleton_data["bounds"])
        z_min = bounds[0][2]
        z_max = bounds[1][2]
        classified = classification["classified"]

        # 1. Torso anchor from root_coord
        root_coord = skeleton_data.get("root_coord")
        if root_coord is not None:
            seed_x = float(root_coord[0])
            seed_y = float(root_coord[1])
        else:
            seed_x = 0.0
            seed_y = 0.0

        # Check bilateral symmetry:
        is_symmetric = (abs(bounds[0][0] + bounds[1][0]) < 0.02 * height) and (abs(seed_x) < 0.02 * height)
        if is_symmetric:
            seed_x = 0.0

        up = np.array([0.0, 0.0, 1.0])
        down = np.array([0.0, 0.0, -1.0])

        crotch_z = self._find_crotch_z(mesh, z_min, height, seed_x, seed_y)
        neck_z = self._find_neck_z(mesh, crotch_z, z_min, height, seed_x, seed_y)
        h_torso = max(neck_z - crotch_z, 0.20 * height)

        hips_z = crotch_z
        spine_z = crotch_z + 0.31 * h_torso
        chest_z = crotch_z + 0.70 * h_torso
        sh_z = crotch_z + 0.78 * h_torso
        neck_z = max(neck_z, sh_z + 0.05 * h_torso)
        head_z = min(neck_z + 0.42 * (z_max - neck_z), z_max - 0.06 * height)

        # Refine neck first with narrow radius, then anchor axial torso stations cleanly along neck_xy
        p_neck, ref_neck = self.refine_cross_section_centroid(mesh, np.array([seed_x, seed_y, neck_z]), up, 0.15 * height)
        nx_seed = float(p_neck[0]) if ref_neck else seed_x
        ny_seed = float(p_neck[1]) if ref_neck else seed_y
        p_hips, ref_hips = self.refine_cross_section_centroid(mesh, np.array([nx_seed, ny_seed, hips_z]), up, 0.16 * height)
        p_spine, ref_spine = self.refine_cross_section_centroid(mesh, np.array([nx_seed, ny_seed, spine_z]), up, 0.16 * height)
        p_chest, ref_chest = self.refine_cross_section_centroid(mesh, np.array([nx_seed, ny_seed, chest_z]), up, 0.16 * height)
        p_head, ref_head = self.refine_cross_section_centroid(mesh, np.array([nx_seed, ny_seed, head_z]), up, 0.22 * height)

        if is_symmetric:
            # Strictly enforce X = 0.0 and Y = 0.0 (medial sagittal line) on symmetric meshes
            p_hips[0] = 0.0; p_hips[1] = 0.0
            p_spine[0] = 0.0; p_spine[1] = 0.0
            p_chest[0] = 0.0; p_chest[1] = 0.0
            p_neck[0] = 0.0; p_neck[1] = 0.0
            p_head[0] = 0.0; p_head[1] = 0.0
        else:
            torso_pts = [p_hips, p_spine, p_chest, p_neck, p_head]
            mid_x = float(np.median([p[0] for p in torso_pts]))
            mid_y = float(np.median([p[1] for p in torso_pts]))
            for p in torso_pts:
                p[0] = float(np.clip(p[0], mid_x - 0.02 * height, mid_x + 0.02 * height))
                p[1] = float(np.clip(p[1], mid_y - 0.03 * height, mid_y + 0.03 * height))

        joints = {}
        confidences = {}
        refinement_applied = {}

        joints["Hips"] = p_hips
        joints["Spine"] = p_spine
        joints["Chest"] = p_chest
        joints["Neck"] = p_neck
        joints["Head"] = p_head

        for k in ["Hips", "Spine", "Chest", "Neck", "Head"]:
            confidences[k] = 0.98
            refinement_applied[k] = True

        # 2. Arms (Shoulder, UpperArm, LowerArm, Hand)
        ua_off = min(0.115 * height, max(0.080 * height, 0.30 * h_torso))
        for side, prefix, x_sign in [("left_arm", "Left", 1.0), ("right_arm", "Right", -1.0)]:
            p_ua_seed = np.array([p_chest[0] + x_sign * ua_off, p_chest[1], sh_z])
            if side in classified:
                hand_pt = np.array(classified[side]["coord"])
                init_vec = hand_pt - p_ua_seed
                init_norm = np.linalg.norm(init_vec)
                init_arm_dir = init_vec / max(init_norm, 1e-4) if init_norm > 1e-4 else np.array([x_sign, 0.0, 0.0])
            else:
                hand_pt = None
                init_arm_dir = np.array([x_sign, 0.0, 0.0])

            p_ua = p_ua_seed.copy()
            ref_ua = False
            try:
                sec_ua = mesh.section(plane_origin=p_ua_seed, plane_normal=init_arm_dir)
                if sec_ua is not None and len(sec_ua.vertices) >= 3:
                    sv = sec_ua.vertices
                    d_ua = np.linalg.norm(sv - p_ua_seed, axis=1)
                    val_ua = sv[(d_ua <= 0.085 * height) & ((x_sign * (sv[:, 0] - p_chest[0])) >= 0.90 * ua_off)]
                    if len(val_ua) >= 3:
                        p_ua = np.mean(val_ua, axis=0)
                        ref_ua = True
            except Exception:
                pass
            p_ua[2] = float(np.clip(p_ua[2], sh_z - 0.08 * height, neck_z - 0.01 * height))

            # Shoulder is clavicle origin, placed horizontally between chest and upper arm at same height
            p_sh = np.array([p_chest[0] + x_sign * 0.48 * ua_off, p_ua[1], p_ua[2]])

            joints[f"{prefix}Shoulder"] = p_sh
            joints[f"{prefix}UpperArm"] = p_ua
            confidences[f"{prefix}Shoulder"] = 0.90
            confidences[f"{prefix}UpperArm"] = 0.95
            refinement_applied[f"{prefix}Shoulder"] = True
            refinement_applied[f"{prefix}UpperArm"] = ref_ua

            if side in classified and hand_pt is not None:
                b_info = classified[side]
                b_idx = b_info["branch_index"]
                branch = branches[b_idx]
                path = np.array(branch["path_coords"])

                # Keep only path points strictly outboard of the shoulder socket to ignore torso/armpit hops
                outboard_mask = ((x_sign * (path[:, 0] - p_ua[0])) >= 0.03 * height) & (path[:, 2] >= hips_z - 0.05 * height)
                arm_path = path[outboard_mask]
                if len(arm_path) == 0:
                    dists_ua = np.linalg.norm(path - p_ua, axis=1)
                    arm_path = path[int(np.argmin(dists_ua)):]

                arm_chord = hand_pt - p_ua
                chord_len = np.linalg.norm(arm_chord)
                chord_dir = arm_chord / max(chord_len, 1e-4)

                if chord_len > 1e-4 and len(arm_path) >= 4:
                    vecs = arm_path - p_ua
                    proj = np.sum(vecs * chord_dir, axis=1, keepdims=True)
                    proj_frac = proj[:, 0] / chord_len
                    mid_mask = (proj_frac >= 0.25) & (proj_frac <= 0.75)
                    perp_dists = np.linalg.norm(vecs - proj * chord_dir, axis=1)
                    if np.any(mid_mask):
                        valid_indices = np.where(mid_mask)[0]
                        best_local = int(np.argmax(perp_dists[valid_indices]))
                        max_idx = int(valid_indices[best_local])
                        max_perp = perp_dists[max_idx]
                    else:
                        max_idx = 0
                        max_perp = 0.0

                    # Ignore downward armpit sags on straight A/T-pose arms
                    is_true_bend = (max_perp > 0.065 * height) and (
                        chord_len < 0.24 * height
                        or arm_path[max_idx, 2] >= (p_ua[2] + proj_frac[max_idx] * arm_chord[2]) - 0.025 * height
                        or abs(arm_path[max_idx, 1] - p_ua[1]) > 0.045 * height
                    )
                    if is_true_bend:
                        p_la_seed = arm_path[max_idx].copy()
                        p_ha_seed = p_la_seed + 0.78 * (hand_pt - p_la_seed)
                    else:
                        p_la_seed = p_ua + arm_chord * 0.46
                        p_ha_seed = p_ua + arm_chord * 0.80
                else:
                    p_la_seed = p_ua + arm_chord * 0.46
                    p_ha_seed = p_ua + arm_chord * 0.80

                arm_tan = chord_dir if chord_len > 1e-4 else np.array([x_sign, 0.0, 0.0])

                p_la_ref, ref_la = self.refine_cross_section_centroid(mesh, p_la_seed, arm_tan, 0.075 * height)
                if np.linalg.norm(p_la_ref - p_la_seed) <= 0.045 * height and (x_sign * (p_la_ref[0] - p_chest[0])) >= 0.11 * height:
                    p_la = p_la_ref
                else:
                    p_la, ref_la = p_la_seed.copy(), False

                p_ha_ref, ref_ha = self.refine_cross_section_centroid(mesh, p_ha_seed, arm_tan, 0.075 * height)
                if np.linalg.norm(p_ha_ref - p_ha_seed) <= 0.045 * height and (x_sign * (p_ha_ref[0] - p_chest[0])) >= 0.11 * height:
                    p_ha = p_ha_ref
                else:
                    p_ha, ref_ha = p_ha_seed.copy(), False

                # Biomechanical Elbow Clamp (Dempster standard):
                # An elbow joint cannot anatomically be shorter than 42% or longer than 54% of the arm chord.
                # Pauldrons/spallacci or armpit folds must NEVER collapse the humerus into a stub.
                if chord_len > 1e-4:
                    vec_to_la = p_la - p_ua
                    proj_la = float(np.dot(vec_to_la, chord_dir))
                    frac_la = proj_la / chord_len
                    if not (0.42 <= frac_la <= 0.54):
                        perp_offset = vec_to_la - proj_la * chord_dir
                        p_la = p_ua + (0.48 * chord_len) * chord_dir + perp_offset * 0.4
                        ref_la = False

                joints[f"{prefix}LowerArm"] = p_la
                joints[f"{prefix}Hand"] = p_ha
                confidences[f"{prefix}LowerArm"] = 0.95
                confidences[f"{prefix}Hand"] = 0.95
                refinement_applied[f"{prefix}LowerArm"] = ref_la
                refinement_applied[f"{prefix}Hand"] = ref_ha
            else:
                joints[f"{prefix}LowerArm"] = p_chest + np.array([x_sign * 0.2667 * height, 0.0, sh_z - chest_z])
                joints[f"{prefix}Hand"] = p_chest + np.array([x_sign * 0.4267 * height, 0.0, sh_z - chest_z])
                confidences[f"{prefix}LowerArm"] = 0.40
                confidences[f"{prefix}Hand"] = 0.40
                refinement_applied[f"{prefix}LowerArm"] = False
                refinement_applied[f"{prefix}Hand"] = False

        if is_symmetric:
            for jname in ["Shoulder", "UpperArm", "LowerArm", "Hand"]:
                l_pt = joints[f"Left{jname}"]
                joints[f"Right{jname}"] = np.array([-l_pt[0], l_pt[1], l_pt[2]])

        # 3. Legs (UpperLeg, LowerLeg, Foot)
        # Biomechanical Knee Height: around 27.5% H from floor, clamped to [0.25, 0.30]*H.
        # Immune to loincloths, armor flaps or skirts that corrupt crotch_z.
        knee_z = float(np.clip(
            z_min + 0.50 * (hips_z - z_min),
            z_min + 0.250 * height,
            z_min + 0.300 * height,
        ))
        ankle_z = z_min + 0.040 * height
        for side, prefix, x_sign in [("left_leg", "Left", 1.0), ("right_leg", "Right", -1.0)]:
            hip_socket_x = p_hips[0] + x_sign * 0.0853 * height
            p_ul_seed = np.array([hip_socket_x, p_hips[1], hips_z])
            p_ul, ref_ul = self.refine_cross_section_centroid(mesh, p_ul_seed, down, 0.10 * height)

            # Foot / Ankle seed
            p_fo_seed = np.array([p_ul[0], p_ul[1], ankle_z])
            p_fo, ref_fo = self.refine_cross_section_centroid(mesh, p_fo_seed, down, 0.10 * height)

            # Knee along leg axis connecting hip socket and ankle:
            p_ll_seed = p_fo + 0.50 * (p_ul - p_fo)
            p_ll_seed[2] = knee_z
            p_ll, ref_ll = self.refine_cross_section_centroid(mesh, p_ll_seed, down, 0.10 * height)
            # Guarantee knee stays within anatomical height band
            p_ll[2] = float(np.clip(p_ll[2], z_min + 0.245 * height, z_min + 0.305 * height))

            joints[f"{prefix}UpperLeg"] = p_ul
            joints[f"{prefix}LowerLeg"] = p_ll
            joints[f"{prefix}Foot"] = p_fo

            confidences[f"{prefix}UpperLeg"] = 0.95
            confidences[f"{prefix}LowerLeg"] = 0.95
            confidences[f"{prefix}Foot"] = 0.95
            refinement_applied[f"{prefix}UpperLeg"] = ref_ul
            refinement_applied[f"{prefix}LowerLeg"] = ref_ll
            refinement_applied[f"{prefix}Foot"] = ref_fo

        if is_symmetric:
            for jname in ["UpperLeg", "LowerLeg", "Foot"]:
                l_pt = joints[f"Left{jname}"]
                joints[f"Right{jname}"] = np.array([-l_pt[0], l_pt[1], l_pt[2]])

        return {
            "joints": {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in joints.items()},
            "confidences": confidences,
            "refinement_applied": refinement_applied
        }
