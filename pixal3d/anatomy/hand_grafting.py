"""
Hand grafting module for Falco3DGen.
Replaces AI-generated paddle/mitten hands with clean, 5-finger procedural anatomical hands
in Blender BMesh before armature construction and vertex weight baking.
"""

import math
import bmesh
import bpy
from mathutils import Vector, Matrix, Quaternion, kdtree
from .hand_generator import build_humanoid_hand_bmesh


def _build_rotation_matrix_from_axes(target_z: Vector, target_front: Vector = Vector((0.0, -1.0, 0.0)), side: str = "Left") -> Matrix:
    """
    Constructs a 3x3 orientation matrix for the hand.
    Local hand convention:
      - +Z: distally along hand length (wrist -> fingertips)
      - -Y: palmar surface (front facing in character -Y space)
      - +Y: dorsal surface (back of hand)
      - +X: thumb side for Left hand (-X for Right hand)
    """
    z_axis = target_z.normalized()
    # Align palmar surface (-Y) with target_front (character anterior -Y)
    y_axis = -target_front.normalized()
    # Orthogonalize y_axis relative to z_axis
    y_axis = (y_axis - y_axis.dot(z_axis) * z_axis).normalized()
    if y_axis.length < 1e-4:
        y_axis = Vector((0.0, 1.0, 0.0))
    # x_axis is perpendicular to y and z
    x_axis = y_axis.cross(z_axis).normalized()

    # Form 3x3 rotation matrix [x_axis, y_axis, z_axis]
    m = Matrix((
        (x_axis.x, y_axis.x, z_axis.x),
        (x_axis.y, y_axis.y, z_axis.y),
        (x_axis.z, y_axis.z, z_axis.z),
    ))
    return m


def graft_humanoid_hands(
    mesh_obj: bpy.types.Object,
    bounds: dict,
    joints_dict: dict = None,
    scale_factor: float = 1.0,
) -> dict:
    """
    Detects wrists, slices off fused AI paddle hands at the wrist plane,
    generates clean 5-finger procedural hands, and grafts them seamlessly onto the mesh.
    
    Preserves UV texture coordinates by nearest-neighbor sampling from the original extremities.
    """
    if mesh_obj is None or mesh_obj.type != "MESH":
        return {"success": False, "reason": "No valid mesh object provided."}

    h = bounds.get("height_z", 1.8)
    meta = bounds.get("transform_meta", {})
    cx = meta.get("center_x", 0.0)
    cy = meta.get("center_y", 0.0)
    min_z = meta.get("min_z", 0.0)
    sc = meta.get("scale", 1.0)
    flipped_180 = bool(meta.get("facing_flipped_180", False))

    def to_vec(raw_tuple_or_vec):
        if raw_tuple_or_vec is None:
            return None
        vx = (raw_tuple_or_vec[0] - cx) * sc
        vy = (raw_tuple_or_vec[1] - cy) * sc
        vz = (raw_tuple_or_vec[2] - min_z) * sc
        if flipped_180:
            vx, vy = -vx, -vy
        return Vector((vx, vy, vz))

    # Build bmesh from current mesh data
    bm = bmesh.new()
    bm.from_mesh(mesh_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    uv_layer = bm.loops.layers.uv.verify()

    grafted_stats = {"left": False, "right": False}
    all_grafted_faces = []

    for side, sign in (("Left", 1.0), ("Right", -1.0)):
        # 1. Resolve elbow and wrist positions
        la_raw = joints_dict.get(f"{side}LowerArm") if joints_dict else None
        hd_raw = joints_dict.get(f"{side}Hand") if joints_dict else None

        la_pos = to_vec(la_raw)
        hd_pos = to_vec(hd_raw)

        # Fallback if joints dict did not contain exact arms
        if la_pos is None or hd_pos is None:
            try:
                from pixal3d.utils.blender_rig_pipeline import _estimate_arm_pose
                _, _, elb_x, elb_y, elb_z, hd_x, hd_y, hd_z = _estimate_arm_pose(mesh_obj, bounds)
                la_pos = Vector((sign * elb_x, elb_y, elb_z))
                hd_pos = Vector((sign * hd_x, hd_y, hd_z))
            except Exception:
                la_pos = Vector((sign * 0.28 * h, 0.0, 0.55 * h))
                hd_pos = Vector((sign * 0.42 * h, 0.0, 0.50 * h))

        arm_vec = hd_pos - la_pos
        if arm_vec.length < 1e-3:
            arm_dir = Vector((sign * 1.0, 0.0, -0.1)).normalized()
        else:
            arm_dir = arm_vec.normalized()

        # Cut plane: located at wrist, oriented perpendicular to arm direction
        cut_point = hd_pos - 0.012 * arm_dir
        cut_normal = arm_dir

        # Identify vertices on the distal hand side of the cut plane (within arm reach)
        # We restrict bisection to the local arm quadrant to avoid accidentally slicing the torso
        verts_in_arm_zone = [
            v for v in bm.verts
            if (sign * v.co.x > sign * (la_pos.x - 0.05 * sign)) and (v.co - cut_point).length < 0.25 * h
        ]

        if len(verts_in_arm_zone) < 10:
            continue

        # Build local KDTree of the original arm/hand vertices for fast UV texture sampling
        kd = kdtree.KDTree(len(verts_in_arm_zone))
        local_uvs = {}
        for local_idx, lv in enumerate(verts_in_arm_zone):
            kd.insert(lv.co, local_idx)
            uvs = [l[uv_layer].uv for l in lv.link_loops]
            local_uvs[local_idx] = (sum(uvs, Vector((0.0, 0.0))) / len(uvs)) if uvs else Vector((0.5, 0.5))
        kd.balance()

        # Bisect and remove outer paddle geometry
        geom_in = list(verts_in_arm_zone)
        edges_in = list({e for v in verts_in_arm_zone for e in v.link_edges})
        faces_in = list({f for v in verts_in_arm_zone for f in v.link_faces})

        res_bisect = bmesh.ops.bisect_plane(
            bm,
            geom=geom_in + edges_in + faces_in,
            plane_co=cut_point,
            plane_no=cut_normal,
            clear_outer=True,
            clear_inner=False,
        )

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # Find boundary loop of the wrist hole created by bisection
        wrist_hole_verts = [
            v for v in bm.verts
            if v.is_boundary and (v.co - cut_point).length < 0.06 * h
        ]

        if not wrist_hole_verts:
            continue

        hole_center = sum((v.co for v in wrist_hole_verts), Vector((0.0, 0.0, 0.0))) / len(wrist_hole_verts)
        hole_radius = sum(((v.co - hole_center).length for v in wrist_hole_verts)) / len(wrist_hole_verts)
        hole_radius = max(min(hole_radius, 0.050 * h), 0.015 * h)

        # 2. Build 5-finger procedural hand in a sub-bmesh
        bm_hand = bmesh.new()
        hand_scale = (hole_radius / 0.024) * scale_factor
        hand_data = build_humanoid_hand_bmesh(
            bm_hand,
            side=side,
            scale=hand_scale,
            wrist_radius_x=hole_radius,
            wrist_radius_y=hole_radius * 0.75,
        )

        # 3. Transform hand to align with character arm
        # Local hand points +Z along length, -Y palmar, +Y dorsal
        rot_mat = _build_rotation_matrix_from_axes(target_z=arm_dir, target_front=Vector((0.0, -1.0, 0.0)), side=side)

        for hv in bm_hand.verts:
            hv.co = hole_center + rot_mat @ hv.co

        # 4. Merge bm_hand into main bm
        old_verts_count = len(bm.verts)
        vert_map = {}
        new_hand_verts = []
        for hv in bm_hand.verts:
            nv = bm.verts.new(hv.co)
            vert_map[hv] = nv
            new_hand_verts.append(nv)

        grafted_faces = []
        for hf in bm_hand.faces:
            try:
                mapped_verts = [vert_map[v] for v in hf.verts]
                nf = bm.faces.new(mapped_verts)
                grafted_faces.append(nf)
            except Exception:
                pass

        bm_hand.free()

        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # 5. Connect wrist hole to new hand wrist
        # Match vertices of hand wrist ring to forearm hole vertices via proximity
        new_wrist_verts = [vert_map[v] for v in hand_data["wrist_verts"] if v in vert_map]
        hole_edges = [e for v in wrist_hole_verts for e in v.link_edges if e.is_boundary]
        hand_edges = [e for v in new_wrist_verts for e in v.link_edges if e.is_boundary]

        if hole_edges and hand_edges:
            try:
                bmesh.ops.bridge_loops(bm, edges=list(set(hole_edges + hand_edges)))
            except Exception:
                # Proximity weld fallback
                try:
                    bmesh.ops.remove_doubles(bm, verts=wrist_hole_verts + new_wrist_verts, dist=0.020 * h)
                except Exception:
                    pass

        # 6. Transfer UV coordinates from local arm/hand texture
        for nv in new_hand_verts:
            co_find, idx_find, _ = kd.find(nv.co)
            if idx_find in local_uvs:
                target_uv = local_uvs[idx_find]
                for loop in nv.link_loops:
                    loop[uv_layer].uv = target_uv

        if grafted_faces:
            bmesh.ops.recalc_face_normals(bm, faces=grafted_faces)

        grafted_stats[side.lower()] = True

    bm.to_mesh(mesh_obj.data)
    bm.free()
    mesh_obj.data.update()

    return {
        "success": grafted_stats["left"] or grafted_stats["right"],
        "left_hand_grafted": grafted_stats["left"],
        "right_hand_grafted": grafted_stats["right"],
    }
