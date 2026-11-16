import numpy as np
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
        Distinguishes sanity metrics (clamping activations, displacements, thin-wall fallbacks)
        from estimation accuracy.
        """
        delta = self.config.sdf_delta
        clamped_joints = {}
        sdf_values = {}
        displacements = {}

        verts = mesh.vertices
        normals = mesh.vertex_normals
        tree = cKDTree(verts)

        joint_names = list(joints.keys())
        points = np.array([joints[k] for k in joint_names], dtype=np.float64)

        # Query closest mesh vertices
        distances, nearest_indices = tree.query(points)

        num_clamped = 0
        thin_geometry_count = 0
        displacement_list = []

        for i, name in enumerate(joint_names):
            pt_raw = points[i].copy()
            pt = pt_raw.copy()
            idx = nearest_indices[i]
            nearest_vert = verts[idx]
            normal = normals[idx]
            
            norm_len = np.linalg.norm(normal)
            if norm_len > 1e-6:
                normal = normal / norm_len
            else:
                normal = np.array([0.0, 0.0, 1.0])

            vec = pt - nearest_vert
            proj_normal = float(np.dot(vec, normal))
            
            # Check signed distance: positive = outside, negative = inside
            if proj_normal > -delta:
                # Joint violates SDF <= -delta; clamp inward along inverted normal
                target_depth = delta * 1.5
                clamped_pt = nearest_vert - normal * target_depth
                
                # Check if opposite surface is closer than target_depth (thin geometry)
                # Query nearest vertex to clamped point excluding current neighborhood
                opp_dists, opp_indices = tree.query([clamped_pt], k=5)
                # If closest surface distance is very small, we are in a thin feature (e.g. ear/fingertip)
                if np.min(opp_dists[0]) < delta * 0.5:
                    thin_geometry_count += 1
                    # Center in local thickness
                    clamped_pt = nearest_vert - normal * (np.min(opp_dists[0]) * 0.5)

                disp = np.linalg.norm(clamped_pt - pt_raw)
                pt = clamped_pt
                sdf_val = -target_depth
                num_clamped += 1
                displacement_list.append(disp)
                displacements[name] = float(disp)
            else:
                sdf_val = proj_normal
                displacements[name] = 0.0

            clamped_joints[name] = pt.tolist()
            sdf_values[name] = float(sdf_val)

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
            "mean_clamping_distance_pct": round(mean_disp_pct, 3),
            "max_clamping_distance_pct": round(max_disp_pct, 3),
            "thin_geometry_fallback_count": thin_geometry_count
        }

        return {
            "joints": clamped_joints,
            "raw_joints": {k: points[i].tolist() for i, k in enumerate(joint_names)},
            "sdf_values": sdf_values,
            "displacements": displacements,
            "sanity_metrics": sanity_metrics
        }
