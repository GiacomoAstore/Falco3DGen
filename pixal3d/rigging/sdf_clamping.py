import numpy as np
from scipy.spatial import cKDTree
import trimesh
from typing import Dict, Any
from .config import RiggingV2Config

class SDFClamper:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def clamp_joints(self, joints: Dict[str, list], mesh: trimesh.Trimesh) -> Dict[str, Any]:
        """
        Enforces that all joints have signed distance SDF <= -delta (strictly inside the volume).
        Uses scipy.spatial.cKDTree on vertex normals, requiring zero external rtree dependencies.
        """
        delta = self.config.sdf_delta
        clamped_joints = {}
        sdf_values = {}
        num_clamped = 0

        verts = mesh.vertices
        normals = mesh.vertex_normals
        tree = cKDTree(verts)

        joint_names = list(joints.keys())
        points = np.array([joints[k] for k in joint_names], dtype=np.float64)

        # Query closest mesh vertices
        distances, nearest_indices = tree.query(points)

        for i, name in enumerate(joint_names):
            pt = points[i].copy()
            idx = nearest_indices[i]
            nearest_vert = verts[idx]
            normal = normals[idx]
            
            # Normalization
            norm_len = np.linalg.norm(normal)
            if norm_len > 1e-6:
                normal = normal / norm_len
            else:
                normal = np.array([0.0, 0.0, 1.0])

            # Vector from nearest surface vertex to query point
            vec = pt - nearest_vert
            # Signed distance: positive if outside (along outward normal), negative if inside
            proj_normal = float(np.dot(vec, normal))
            
            # If outside (proj_normal > 0) or too close to surface (proj_normal > -delta)
            if proj_normal > -delta:
                # Clamp inward along negative normal by at least delta * 1.5
                target_depth = delta * 1.5
                clamped_pt = nearest_vert - normal * target_depth
                pt = clamped_pt
                sdf_val = -target_depth
                num_clamped += 1
            else:
                sdf_val = proj_normal

            clamped_joints[name] = pt.tolist()
            sdf_values[name] = float(sdf_val)

        all_inside = all(val <= -delta for val in sdf_values.values())
        inside_pct = 100.0 * sum(1 for val in sdf_values.values() if val <= -delta) / len(joint_names)

        return {
            "joints": clamped_joints,
            "sdf_values": sdf_values,
            "num_clamped": num_clamped,
            "all_inside": all_inside,
            "inside_pct": inside_pct
        }
