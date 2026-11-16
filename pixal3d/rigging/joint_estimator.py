import numpy as np
from typing import Dict, Any, List
from .config import RiggingV2Config

class JointEstimator:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def estimate(self, skeleton_data: Dict[str, Any], classification: Dict[str, Any]) -> Dict[str, Any]:
        """
        Estimates 19 Mecanim humanoid joints from curve skeleton branches and classifications.
        Returns:
            joints: Dict[str, np.ndarray] of 3D coordinates
            confidences: Dict[str, float] in [0, 1] per joint
        """
        branches = skeleton_data["branches"]
        root_coord = np.array(skeleton_data["root_coord"])
        height = skeleton_data["height"]
        classified = classification["classified"]

        joints = {}
        confidences = {}

        def sample_along_path(path_coords: np.ndarray, fraction: float) -> np.ndarray:
            if len(path_coords) <= 1:
                return path_coords[0]
            # Compute cumulative Euclidean distances along path
            diffs = np.diff(path_coords, axis=0)
            seg_lens = np.linalg.norm(diffs, axis=1)
            total_len = np.sum(seg_lens)
            if total_len <= 1e-6:
                return path_coords[0]
            cum_lens = np.concatenate([[0.0], np.cumsum(seg_lens)])
            target_dist = np.clip(fraction, 0.0, 1.0) * total_len
            idx = np.searchsorted(cum_lens, target_dist)
            if idx == 0:
                return path_coords[0]
            if idx >= len(cum_lens):
                return path_coords[-1]
            t = (target_dist - cum_lens[idx - 1]) / max(cum_lens[idx] - cum_lens[idx - 1], 1e-6)
            return (1.0 - t) * path_coords[idx - 1] + t * path_coords[idx]

        # 1. Torso & Spine joints
        hips_coord = root_coord.copy()
        hips_coord[2] -= 0.06 * height
        joints["Hips"] = hips_coord
        confidences["Hips"] = 0.95

        spine_coord = root_coord.copy()
        spine_coord[2] += 0.07 * height
        joints["Spine"] = spine_coord
        confidences["Spine"] = 0.95

        chest_coord = root_coord.copy()
        chest_coord[2] += 0.20 * height
        joints["Chest"] = chest_coord
        confidences["Chest"] = 0.92

        # 2. Head & Neck
        if "head" in classified:
            h_branch = branches[classified["head"]["branch_index"]]
            h_path = h_branch["path_coords"]
            joints["Neck"] = sample_along_path(h_path, 0.80)
            joints["Head"] = sample_along_path(h_path, 0.91)
            confidences["Neck"] = 0.90
            confidences["Head"] = 0.92
        else:
            joints["Neck"] = chest_coord + np.array([0, 0, 0.10 * height])
            joints["Head"] = chest_coord + np.array([0, 0, 0.20 * height])
            confidences["Neck"] = 0.50
            confidences["Head"] = 0.50

        # 3. Arms
        for side, prefix, x_sign in [("left_arm", "Left", 1.0), ("right_arm", "Right", -1.0)]:
            if side in classified:
                arm_branch = branches[classified[side]["branch_index"]]
                path = arm_branch["path_coords"]
                
                # Shoulder: clavicle root near torso
                joints[f"{prefix}Shoulder"] = sample_along_path(path, 0.12)
                # UpperArm: glenohumeral joint (entrance of arm)
                joints[f"{prefix}UpperArm"] = sample_along_path(path, 0.25)
                # LowerArm: elbow
                joints[f"{prefix}LowerArm"] = sample_along_path(path, 0.62)
                # Hand: wrist
                joints[f"{prefix}Hand"] = sample_along_path(path, 0.95)
                
                expected_len = 0.40 * height
                len_ratio = arm_branch["geodesic_length"] / max(expected_len, 1e-4)
                conf = 0.90 if 0.6 <= len_ratio <= 1.4 else 0.70
                confidences[f"{prefix}Shoulder"] = conf
                confidences[f"{prefix}UpperArm"] = conf
                confidences[f"{prefix}LowerArm"] = conf
                confidences[f"{prefix}Hand"] = conf
            else:
                opp_side = "right_arm" if side == "left_arm" else "left_arm"
                opp_prefix = "Right" if prefix == "Left" else "Left"
                if opp_side in classified and f"{opp_prefix}UpperArm" in joints:
                    for joint_name in ["Shoulder", "UpperArm", "LowerArm", "Hand"]:
                        opp_pos = joints[f"{opp_prefix}{joint_name}"].copy()
                        opp_pos[0] = -opp_pos[0]
                        joints[f"{prefix}{joint_name}"] = opp_pos
                        confidences[f"{prefix}{joint_name}"] = 0.50
                else:
                    joints[f"{prefix}Shoulder"] = chest_coord + np.array([x_sign * 0.10 * height, 0, 0])
                    joints[f"{prefix}UpperArm"] = chest_coord + np.array([x_sign * 0.20 * height, 0, 0])
                    joints[f"{prefix}LowerArm"] = chest_coord + np.array([x_sign * 0.40 * height, 0, 0])
                    joints[f"{prefix}Hand"] = chest_coord + np.array([x_sign * 0.60 * height, 0, 0])
                    confidences[f"{prefix}Shoulder"] = 0.40
                    confidences[f"{prefix}UpperArm"] = 0.40
                    confidences[f"{prefix}LowerArm"] = 0.40
                    confidences[f"{prefix}Hand"] = 0.40

        # 4. Legs
        for side, prefix, x_sign in [("left_leg", "Left", 1.0), ("right_leg", "Right", -1.0)]:
            if side in classified:
                leg_branch = branches[classified[side]["branch_index"]]
                path = leg_branch["path_coords"]
                
                joints[f"{prefix}UpperLeg"] = sample_along_path(path, 0.08)
                joints[f"{prefix}LowerLeg"] = sample_along_path(path, 0.52)
                joints[f"{prefix}Foot"] = sample_along_path(path, 0.94)
                
                confidences[f"{prefix}UpperLeg"] = 0.92
                confidences[f"{prefix}LowerLeg"] = 0.92
                confidences[f"{prefix}Foot"] = 0.90
            else:
                opp_side = "right_leg" if side == "left_leg" else "left_leg"
                opp_prefix = "Right" if prefix == "Left" else "Left"
                if opp_side in classified and f"{opp_prefix}UpperLeg" in joints:
                    for joint_name in ["UpperLeg", "LowerLeg", "Foot"]:
                        opp_pos = joints[f"{opp_prefix}{joint_name}"].copy()
                        opp_pos[0] = -opp_pos[0]
                        joints[f"{prefix}{joint_name}"] = opp_pos
                        confidences[f"{prefix}{joint_name}"] = 0.50
                else:
                    joints[f"{prefix}UpperLeg"] = hips_coord + np.array([x_sign * 0.08 * height, 0, -0.05 * height])
                    joints[f"{prefix}LowerLeg"] = hips_coord + np.array([x_sign * 0.08 * height, 0, -0.25 * height])
                    joints[f"{prefix}Foot"] = hips_coord + np.array([x_sign * 0.08 * height, 0.04 * height, -0.45 * height])
                    confidences[f"{prefix}UpperLeg"] = 0.40
                    confidences[f"{prefix}LowerLeg"] = 0.40
                    confidences[f"{prefix}Foot"] = 0.40

        return {
            "joints": {k: v.tolist() for k, v in joints.items()},
            "confidences": confidences
        }
