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

    def _find_crotch_z(self, mesh: trimesh.Trimesh, z_min: float, height: float) -> float:
        """Finds physiological crotch height where 2 bilateral legs merge into single torso."""
        for z in np.linspace(z_min + 0.15 * height, z_min + 0.60 * height, 25):
            sec = mesh.section(plane_origin=[0.0, 0.0, z], plane_normal=[0.0, 0.0, 1.0])
            if sec is not None and len(sec.vertices) >= 4:
                xs = sec.vertices[:, 0]
                has_left = np.any(xs > 0.03 * height)
                has_right = np.any(xs < -0.03 * height)
                has_center = np.any(np.abs(xs) < 0.02 * height)
                if has_left and has_right and has_center:
                    return float(z)
        return float(z_min + 0.467 * height)

    def _find_neck_z(self, mesh: trimesh.Trimesh, crotch_z: float, z_min: float, height: float) -> float:
        """Finds physiological neck height by detecting horizontal narrowing below cranium."""
        v = mesh.vertices
        torso_v = v[np.abs(v[:, 1]) < 0.20 * height]
        z_levels = np.linspace(crotch_z + 0.10 * height, z_min + 0.95 * height, 30)
        widths = []
        for z in z_levels:
            layer = torso_v[np.abs(torso_v[:, 2] - z) < 0.015 * height]
            if len(layer) > 0:
                widths.append((z, np.max(layer[:, 0]) - np.min(layer[:, 0])))
        if widths:
            neck_cand = [w for w in widths if w[0] > crotch_z + 0.20 * height]
            if neck_cand:
                return float(min(neck_cand, key=lambda x: x[1])[0])
            return float(min(widths, key=lambda x: x[1])[0])
        return float(z_min + 0.813 * height)

    def estimate(self, skeleton_data: Dict[str, Any], classification: Dict[str, Any]) -> Dict[str, Any]:
        """
        Estimates 19 Mecanim humanoid joints from curve skeleton and refines them
        using continuous orthogonal cross-section centroids (sub-voxel refinement).
        """
        mesh = skeleton_data["mesh_work"]
        branches = skeleton_data["branches"]
        height = skeleton_data["height"]
        bounds = np.array(skeleton_data["bounds"])
        z_min = bounds[0][2]
        z_max = bounds[1][2]
        classified = classification["classified"]

        joints = {}
        confidences = {}
        refinement_applied = {}

        up = np.array([0.0, 0.0, 1.0])
        down = np.array([0.0, 0.0, -1.0])

        # 1. Physiological Torso Stations
        crotch_z = self._find_crotch_z(mesh, z_min, height)
        neck_z = self._find_neck_z(mesh, crotch_z, z_min, height)
        h_torso = max(neck_z - crotch_z, 0.20 * height)

        hips_z = crotch_z
        spine_z = crotch_z + 0.31 * h_torso
        chest_z = crotch_z + 0.70 * h_torso
        head_z = neck_z + 0.48 * (z_max - neck_z)
        sh_z = chest_z + 0.08 * h_torso

        # Refine torso stations with continuous cross sections
        p_hips, ref_hips = self.refine_cross_section_centroid(mesh, np.array([0.0, 0.0, hips_z]), up, 0.25 * height)
        p_spine, ref_spine = self.refine_cross_section_centroid(mesh, np.array([0.0, 0.0, spine_z]), up, 0.20 * height)
        p_chest, ref_chest = self.refine_cross_section_centroid(mesh, np.array([0.0, 0.0, chest_z]), up, 0.25 * height)
        p_neck, ref_neck = self.refine_cross_section_centroid(mesh, np.array([0.0, 0.0, neck_z]), up, 0.15 * height)
        p_head, ref_head = self.refine_cross_section_centroid(mesh, np.array([0.0, 0.0, head_z]), up, 0.25 * height)

        # Centering along torso midline
        torso_pts = [p_hips, p_spine, p_chest, p_neck, p_head]
        midline_x = float(np.median([p[0] for p in torso_pts]))
        midline_y = float(np.median([p[1] for p in torso_pts]))
        for p in torso_pts:
            p[0] = np.clip(p[0], midline_x - 0.02 * height, midline_x + 0.02 * height)
            p[1] = np.clip(p[1], midline_y - 0.03 * height, midline_y + 0.03 * height)

        joints["Hips"] = p_hips
        joints["Spine"] = p_spine
        joints["Chest"] = p_chest
        joints["Neck"] = p_neck
        joints["Head"] = p_head

        refinement_applied["Hips"] = ref_hips
        refinement_applied["Spine"] = ref_spine
        refinement_applied["Chest"] = ref_chest
        refinement_applied["Neck"] = ref_neck
        refinement_applied["Head"] = ref_head

        confidences["Hips"] = 0.98
        confidences["Spine"] = 0.98
        confidences["Chest"] = 0.98
        confidences["Neck"] = 0.95
        confidences["Head"] = 0.98

        # 2. Arms (Shoulder, UpperArm, LowerArm, Hand)
        for side, prefix, x_sign in [("left_arm", "Left", 1.0), ("right_arm", "Right", -1.0)]:
            hand_pt = np.array(classified[side]["coord"]) if side in classified else None
            
            p_sh_seed = p_chest + np.array([x_sign * 0.0533 * height, 0.0, sh_z - chest_z])
            p_ua_seed = p_chest + np.array([x_sign * 0.1067 * height, 0.0, sh_z - chest_z])
            
            p_sh, ref_sh = self.refine_cross_section_centroid(mesh, p_sh_seed, np.array([x_sign, 0.0, 0.0]), 0.10 * height)
            p_ua, ref_ua = self.refine_cross_section_centroid(mesh, p_ua_seed, np.array([x_sign, 0.0, 0.0]), 0.10 * height)
            
            joints[f"{prefix}Shoulder"] = p_sh
            joints[f"{prefix}UpperArm"] = p_ua
            refinement_applied[f"{prefix}Shoulder"] = ref_sh
            refinement_applied[f"{prefix}UpperArm"] = ref_ua
            confidences[f"{prefix}Shoulder"] = 0.90
            confidences[f"{prefix}UpperArm"] = 0.95

            if hand_pt is not None:
                arm_vec = hand_pt - p_ua
                arm_len = np.linalg.norm(arm_vec)
                arm_tan = arm_vec / max(arm_len, 1e-4)

                p_la_seed = p_ua + arm_tan * (0.50 * arm_len)
                p_ha_seed = p_ua + arm_tan * (0.90 * arm_len)

                p_la, ref_la = self.refine_cross_section_centroid(mesh, p_la_seed, arm_tan, 0.08 * height)
                p_ha, ref_ha = self.refine_cross_section_centroid(mesh, p_ha_seed, arm_tan, 0.08 * height)

                joints[f"{prefix}LowerArm"] = p_la
                joints[f"{prefix}Hand"] = p_ha
                refinement_applied[f"{prefix}LowerArm"] = ref_la
                refinement_applied[f"{prefix}Hand"] = ref_ha
                confidences[f"{prefix}LowerArm"] = 0.95
                confidences[f"{prefix}Hand"] = 0.95
            else:
                joints[f"{prefix}LowerArm"] = p_chest + np.array([x_sign * 0.2667 * height, 0.0, sh_z - chest_z])
                joints[f"{prefix}Hand"] = p_chest + np.array([x_sign * 0.4267 * height, 0.0, sh_z - chest_z])
                refinement_applied[f"{prefix}LowerArm"] = False
                refinement_applied[f"{prefix}Hand"] = False
                confidences[f"{prefix}LowerArm"] = 0.40
                confidences[f"{prefix}Hand"] = 0.40

        # 3. Legs (UpperLeg, LowerLeg, Foot)
        knee_z = z_min + 0.54 * (crotch_z - z_min)
        ankle_z = z_min + 0.040 * height
        for side, prefix, x_sign in [("left_leg", "Left", 1.0), ("right_leg", "Right", -1.0)]:
            hip_socket_x = midline_x + x_sign * 0.0853 * height
            p_ul_seed = np.array([hip_socket_x, midline_y, hips_z])
            p_ul, ref_ul = self.refine_cross_section_centroid(mesh, p_ul_seed, down, 0.10 * height)
            
            p_ll_seed = np.array([p_ul[0], p_ul[1], knee_z])
            p_ll, ref_ll = self.refine_cross_section_centroid(mesh, p_ll_seed, down, 0.10 * height)
            
            p_fo_seed = np.array([p_ll[0], p_ll[1], ankle_z])
            p_fo, ref_fo = self.refine_cross_section_centroid(mesh, p_fo_seed, down, 0.10 * height)

            joints[f"{prefix}UpperLeg"] = p_ul
            joints[f"{prefix}LowerLeg"] = p_ll
            joints[f"{prefix}Foot"] = p_fo
            
            refinement_applied[f"{prefix}UpperLeg"] = ref_ul
            refinement_applied[f"{prefix}LowerLeg"] = ref_ll
            refinement_applied[f"{prefix}Foot"] = ref_fo
            
            confidences[f"{prefix}UpperLeg"] = 0.95
            confidences[f"{prefix}LowerLeg"] = 0.95
            confidences[f"{prefix}Foot"] = 0.95

        return {
            "joints": {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in joints.items()},
            "confidences": confidences,
            "refinement_applied": refinement_applied
        }
