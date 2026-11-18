import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
import trimesh
from typing import Dict, Any
from .config import RiggingV2Config

class SDFClamper:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def clamp_joints(self, joints: Dict[str, list], mesh: trimesh.Trimesh, height: float) -> Dict[str, Any]:
        """
        Enforces that all joints have signed distance SDF <= -delta (strictly inside the volume).
        Uses a robust volumetric occupancy distance transform (EDT) that handles non-watertight,
        non-manifold, or multi-island geometries without false concave surface fold attractions.
        Distinguishes sanity metrics from estimation accuracy.
        """
        delta = self.config.sdf_delta
        joint_names = list(joints.keys())
        points = np.array([joints[k] for k in joint_names], dtype=np.float64)

        extents = mesh.bounds[1] - mesh.bounds[0]
        pitch = float(np.max(extents) / 50)
        vox = mesh.voxelized(pitch=pitch)
        vox_filled = vox.fill()
        vol = vox_filled.matrix.astype(bool)

        dt_inside = distance_transform_edt(vol) * pitch
        dt_outside = distance_transform_edt(~vol) * pitch
        sdf_grid = -dt_inside + dt_outside

        valid_indices = np.argwhere(sdf_grid <= -delta)
        has_deep_interior = len(valid_indices) > 0
        if has_deep_interior:
            tree_interior = cKDTree(valid_indices)
        else:
            interior_any = np.argwhere(vol)
            tree_interior = cKDTree(interior_any) if len(interior_any) > 0 else None

        clamped_joints = {}
        sdf_values = {}
        displacements = {}
        displacements_mm = {}
        clamped_names = []

        num_clamped = 0
        thin_geometry_count = 0
        displacement_list = []

        vox_indices = np.clip(vox.points_to_indices(points), 0, np.array(vol.shape) - 1)

        for i, name in enumerate(joint_names):
            pt_raw = points[i].copy()
            v_idx = vox_indices[i]
            sdf_val = float(sdf_grid[v_idx[0], v_idx[1], v_idx[2]])

            if sdf_val <= -delta:
                # Joint is already sufficiently deep within the mesh volume
                disp = 0.0
                clamped_pt = pt_raw
            else:
                # Joint violates SDF <= -delta; clamp to nearest interior voxel
                num_clamped += 1
                clamped_names.append(name)
                if tree_interior is not None:
                    _, nearest_interior_idx = tree_interior.query(v_idx)
                    target_v_idx = valid_indices[nearest_interior_idx] if has_deep_interior else interior_any[nearest_interior_idx]
                    clamped_pt = vox.indices_to_points(np.array([target_v_idx]))[0]
                    sdf_val = float(sdf_grid[target_v_idx[0], target_v_idx[1], target_v_idx[2]])
                    if not has_deep_interior:
                        thin_geometry_count += 1
                else:
                    clamped_pt = pt_raw

                disp = float(np.linalg.norm(clamped_pt - pt_raw))
                displacement_list.append(disp)

            clamped_joints[name] = clamped_pt.tolist()
            sdf_values[name] = float(sdf_val)
            displacements[name] = float(disp)
            displacements_mm[name] = round(disp * 1000.0, 2)

        for l_name in list(clamped_joints.keys()):
            if l_name.startswith("Left"):
                r_name = "Right" + l_name[4:]
                if r_name in clamped_joints:
                    raw_l = joints[l_name]
                    raw_r = joints[r_name]
                    if (
                        abs(raw_l[0] + raw_r[0]) < 1e-4
                        and abs(raw_l[1] - raw_r[1]) < 1e-4
                        and abs(raw_l[2] - raw_r[2]) < 1e-4
                    ):
                        cl = clamped_joints[l_name]
                        clamped_joints[r_name] = [-float(cl[0]), float(cl[1]), float(cl[2])]
                        sdf_values[r_name] = sdf_values[l_name]
                        displacements[r_name] = displacements[l_name]
                        displacements_mm[r_name] = displacements_mm[l_name]

        clamped_ratio_pct = (num_clamped / len(joint_names)) * 100.0
        mean_disp = float(np.mean(displacement_list)) if displacement_list else 0.0
        max_disp = float(np.max(displacement_list)) if displacement_list else 0.0
        mean_disp_pct = (mean_disp / max(height, 1e-4)) * 100.0
        max_disp_pct = (max_disp / max(height, 1e-4)) * 100.0

        all_inside = all(val <= -delta for val in sdf_values.values())
        inside_pct = 100.0 * sum(1 for val in sdf_values.values() if val <= -delta) / len(joint_names)

        sanity_metrics = {
            "all_inside_sdf": all_inside,
            "inside_pct": inside_pct,
            "clamped_joints_count": num_clamped,
            "clamped_joints_ratio_pct": round(clamped_ratio_pct, 2),
            "clamped_joints_list": clamped_names,
            "mean_clamping_distance_mm": round(mean_disp * 1000.0, 2),
            "mean_clamping_distance_pct": round(mean_disp_pct, 3),
            "max_clamping_distance_pct": round(max_disp_pct, 3),
            "thin_geometry_fallback_count": thin_geometry_count
        }

        return {
            "joints": clamped_joints,
            "raw_joints": {k: points[i].tolist() for i, k in enumerate(joint_names)},
            "sdf_values": sdf_values,
            "displacements": displacements,
            "displacements_mm": displacements_mm,
            "sanity_metrics": sanity_metrics
        }
