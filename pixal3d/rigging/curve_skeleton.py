import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as csgraph
from scipy.spatial import cKDTree
import trimesh
from typing import Dict, List, Any
from .config import RiggingV2Config

class CurveSkeletonExtractor:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def extract(self, mesh: trimesh.Trimesh) -> Dict[str, Any]:
        """
        Extracts volumetric medial curve skeleton from 3D voxel occupancy grid.
        Robust to disconnected primitives, non-manifold surfaces, and UV seams.
        """
        mesh_work = mesh.copy()

        # 1. Coordinate normalization: align height to Z
        extents = mesh_work.bounds[1] - mesh_work.bounds[0]
        rotated_y_to_z = False
        if extents[1] > extents[2] * 1.3 and extents[0] > extents[2] * 0.95:
            rot = np.array([
                [1.0,  0.0,  0.0, 0.0],
                [0.0,  0.0, -1.0, 0.0],
                [0.0,  1.0,  0.0, 0.0],
                [0.0,  0.0,  0.0, 1.0]
            ], dtype=np.float64)
            mesh_work.apply_transform(rot)
            extents = mesh_work.bounds[1] - mesh_work.bounds[0]
            rotated_y_to_z = True

        bounds = mesh_work.bounds
        height = float(extents[2])
        z_min, z_max = bounds[0][2], bounds[1][2]

        # 2. Voxelization
        grid_res = 44
        pitch = float(np.max(extents) / grid_res)
        vox = mesh_work.voxelized(pitch=pitch)
        vol = vox.matrix.astype(bool)

        coords = np.argwhere(vol) # (N, 3) voxel indices
        n_vox = len(coords)
        if n_vox < 10:
            # Fallback if voxelization too sparse
            pitch = float(np.max(extents) / 32)
            vox = mesh_work.voxelized(pitch=pitch)
            coords = np.argwhere(vox.matrix.astype(bool))
            n_vox = len(coords)

        # 3. 26-connectivity graph between filled voxels + Island/Seam Bridging
        tree = cKDTree(coords)
        pairs_base = list(tree.query_pairs(r=1.75))
        adj_base = sp.coo_matrix(
            (np.ones(len(pairs_base) * 2),
             (np.concatenate([[p[0] for p in pairs_base], [p[1] for p in pairs_base]]),
              np.concatenate([[p[1] for p in pairs_base], [p[0] for p in pairs_base]]))),
            shape=(n_vox, n_vox)
        ).tocsr()
        n_comp, labels = csgraph.connected_components(adj_base)

        all_pairs = list(pairs_base)
        if n_comp > 1:
            comp_sizes = [np.sum(labels == c) for c in range(n_comp)]
            main_c = np.argmax(comp_sizes)
            main_indices = np.where(labels == main_c)[0]
            main_tree = cKDTree(coords[main_indices])
            for c in range(n_comp):
                if c == main_c:
                    continue
                c_indices = np.where(labels == c)[0]
                dists_c, nearest = main_tree.query(coords[c_indices], k=1)
                min_idx = np.argmin(dists_c)
                if dists_c[min_idx] <= 5.0:  # bridge within 5 voxels
                    all_pairs.append((c_indices[min_idx], main_indices[nearest[min_idx]]))

        pairs = np.array(all_pairs)
        edge_dists = np.linalg.norm(coords[pairs[:, 0]] - coords[pairs[:, 1]], axis=1) * pitch
        adj = sp.coo_matrix(
            (np.concatenate([edge_dists, edge_dists]),
             (np.concatenate([pairs[:, 0], pairs[:, 1]]),
              np.concatenate([pairs[:, 1], pairs[:, 0]]))),
            shape=(n_vox, n_vox)
        ).tocsr()

        # 4. Find Root: central torso slice
        # Map voxel coordinates to continuous normalized height in [0, 1]
        z_indices = coords[:, 2]
        z_norm = (z_indices - z_indices.min()) / max(z_indices.max() - z_indices.min(), 1)
        torso_mask = (z_norm >= self.config.torso_z_range[0]) & (z_norm <= self.config.torso_z_range[1])
        if np.any(torso_mask):
            cand_indices = np.where(torso_mask)[0]
            x_mean = np.mean(coords[:, 0])
            y_mean = np.mean(coords[:, 1])
            dist_to_center = (coords[cand_indices, 0] - x_mean)**2 + (coords[cand_indices, 1] - y_mean)**2
            root_idx = cand_indices[np.argmin(dist_to_center)]
        else:
            root_idx = n_vox // 2

        # 5. Dijkstra from root
        dists, predecessors = csgraph.dijkstra(adj, directed=False, indices=root_idx, return_predecessors=True)
        finite_mask = np.isfinite(dists)

        # 6. Extract local maxima extremities with non-maximum suppression
        d_search = dists.copy()
        d_search[~finite_mask] = -1.0
        min_geodesic = self.config.min_extremity_geodesic_ratio * np.max(dists[finite_mask])
        suppress_radius_vox = max(int(round(0.20 * height / pitch)), 4)

        branches = []
        for _ in range(18):  # extract up to 18 candidate extremities
            idx = int(np.argmax(d_search))
            if d_search[idx] < min_geodesic:
                break
            
            # Trace path from idx back to root
            path_indices = []
            curr = idx
            while curr != root_idx and curr >= 0 and curr not in path_indices:
                path_indices.append(curr)
                curr = predecessors[curr]
            path_indices.append(root_idx)
            path_indices.reverse()

            # Convert voxel indices to continuous 3D world coordinates
            path_vox_coords = coords[path_indices]
            path_world = vox.indices_to_points(path_vox_coords)
            tip_world = path_world[-1]

            branches.append({
                "tip_index": idx,
                "tip_coord": tip_world.tolist(),
                "path_coords": path_world,
                "geodesic_length": float(dists[idx])
            })

            # Suppress neighborhood around this tip
            suppressed = tree.query_ball_point(coords[idx], r=max(suppress_radius_vox, 3))
            d_search[suppressed] = -1.0

        root_world = vox.indices_to_points(np.array([coords[root_idx]]))[0]

        return {
            "root_coord": root_world.tolist(),
            "branches": branches,
            "mesh_work": mesh_work,
            "height": height,
            "bounds": bounds.tolist(),
            "rotated_y_to_z": rotated_y_to_z
        }
