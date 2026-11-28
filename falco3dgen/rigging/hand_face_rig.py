"""
Non-destructive 30-bone Mecanim hand rig, face rig (Jaw, LeftEye, RightEye),
and facial blendshape (shape key) generator for Falco3DGen Phase E.

Preserves original mesh topology (refine_hands=False compatible) while providing
full Unity Humanoid Avatar + Blender Rig/ShapeKey compatibility.
"""

from __future__ import annotations

import copy
import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from .skeleton_graph import BoneNode, SkeletonGraph

MECANIM_FINGER_NAMES: Tuple[str, ...] = ("Thumb", "Index", "Middle", "Ring", "Little")
MECANIM_PHALANGES: Tuple[str, ...] = ("Proximal", "Intermediate", "Distal")
MECANIM_FACE_BONES: Tuple[str, ...] = ("Jaw", "LeftEye", "RightEye")
FACIAL_BLENDSHAPE_NAMES: Tuple[str, ...] = ("Blink_L", "Blink_R", "JawOpen", "Smile", "Frown")

# Normalized finger layout in hand-local frame:
#   u = distal direction (wrist -> fingertips)
#   s = lateral across palm (+1 = thumb side, -1 = little-finger side)
#   p = palmar normal (-Y / anterior)
# Tuple: (name, base_u, base_s, base_p, length_scale, phalanx_ratios, splay_rad)
_FINGER_SPECS: Tuple[Tuple[str, float, float, float, float, Tuple[float, float, float], float], ...] = (
    ("Thumb",  0.22,  0.42, -0.18, 0.72, (0.40, 0.34, 0.26),  0.48),
    ("Index",  0.66,  0.27,  0.00, 0.94, (0.46, 0.30, 0.24),  0.08),
    ("Middle", 0.68,  0.06,  0.02, 1.00, (0.46, 0.30, 0.24),  0.00),
    ("Ring",   0.65, -0.15,  0.00, 0.93, (0.45, 0.31, 0.24), -0.07),
    ("Little", 0.60, -0.35, -0.04, 0.76, (0.44, 0.31, 0.25), -0.15),
)


def _normalize(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-6:
        return fallback.copy()
    return v / n


def _estimate_height_from_graph(graph: SkeletonGraph) -> float:
    by_name = {b.name: b for b in graph.bones}
    if "Head" in by_name and "Hips" in by_name:
        hz = float(by_name["Head"].tail[2])
        lz = min(
            float(by_name[n].tail[2])
            for n in ("LeftFoot", "RightFoot")
            if n in by_name
        ) if ("LeftFoot" in by_name or "RightFoot" in by_name) else (float(by_name["Hips"].head[2]) - 0.9)
        return max(hz - lz, 0.5)
    zs = [float(b.head[2]) for b in graph.bones] + [float(b.tail[2]) for b in graph.bones]
    return max((max(zs) - min(zs)) if zs else 1.8, 0.5)


def _build_hand_frame(
    hand_head: np.ndarray,
    hand_tail: np.ndarray,
    forearm_head: Optional[np.ndarray],
    side: str,
    facing_axis: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Returns orthonormal basis (u_distal, s_thumb_side, p_palmar) for the given hand.
    """
    sign = 1.0 if side == "Left" else -1.0
    front_dir = np.array([0.0, 1.0 if facing_axis == "+Y" else -1.0, 0.0], dtype=np.float64)

    raw_u = hand_tail - hand_head
    if np.linalg.norm(raw_u) < 1e-4 and forearm_head is not None:
        raw_u = hand_head - forearm_head
    u = _normalize(raw_u, np.array([sign, 0.0, -0.2], dtype=np.float64))

    # Palm faces anteriorly (front_dir) when arms are in A-pose/T-pose, orthogonalized to u
    p_proj = front_dir - np.dot(front_dir, u) * u
    if np.linalg.norm(p_proj) < 0.15:
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        p_proj = world_up - np.dot(world_up, u) * u
    p = _normalize(p_proj, front_dir)

    # Thumb side: upward/anterior-medial relative to arm extension
    s_raw = np.cross(p, u) if side == "Left" else np.cross(u, p)
    # Ensure thumb points toward +Z / anterior rather than -Z when in standard A-pose
    if s_raw[2] < -0.25:
        s_raw = -s_raw
    s = _normalize(s_raw, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    # Re-orthogonalize p = cross(u, s) or cross(s, u) to keep exact right-handed basis
    p = _normalize(np.cross(u, s) if side == "Left" else np.cross(s, u), p)
    return u, s, p


def append_humanoid_finger_bones(
    graph: SkeletonGraph,
    vertices: Optional[np.ndarray] = None,
) -> SkeletonGraph:
    """
    Non-destructively appends the 30 Unity Mecanim finger bones
    ({Left,Right}{Thumb,Index,Middle,Ring,Little}{Proximal,Intermediate,Distal})
    to a humanoid SkeletonGraph without modifying mesh geometry.
    """
    out = copy.deepcopy(graph)
    by_name = {b.name: b for b in out.bones}
    h = _estimate_height_from_graph(out)
    facing_axis = getattr(out, "facing_axis", "-Y") or "-Y"

    existing_names = set(by_name.keys())
    new_bones: List[BoneNode] = []

    for side in ("Left", "Right"):
        hand_name = f"{side}Hand"
        lower_arm_name = f"{side}LowerArm"
        if hand_name not in by_name:
            continue
        hand_node = by_name[hand_name]
        hand_head = np.array(hand_node.head, dtype=np.float64)
        hand_tail = np.array(hand_node.tail, dtype=np.float64)
        forearm_head = (
            np.array(by_name[lower_arm_name].head, dtype=np.float64)
            if lower_arm_name in by_name
            else None
        )

        u, s, p = _build_hand_frame(hand_head, hand_tail, forearm_head, side, facing_axis)

        # Default hand length & width scales relative to character height
        hand_len = max(float(np.linalg.norm(hand_tail - hand_head)) * 1.45, 0.082 * h)
        hand_len = min(hand_len, 0.125 * h)
        palm_width = 0.044 * h

        # Non-destructive fit to local hand mesh vertices if available
        if vertices is not None and len(vertices) > 0:
            rel = vertices - hand_head
            dist_sq = np.sum(rel * rel, axis=1)
            local_mask = dist_sq <= (0.14 * h) ** 2
            if np.any(local_mask):
                rel_local = rel[local_mask]
                u_coords = rel_local @ u
                distal_mask = (u_coords >= 0.0) & (u_coords <= 0.14 * h)
                if np.sum(distal_mask) >= 8:
                    u_max = float(np.percentile(u_coords[distal_mask], 96))
                    hand_len = float(np.clip(u_max * 0.92, 0.055 * h, 0.13 * h))
                    s_coords = rel_local[distal_mask] @ s
                    s_span = float(np.percentile(s_coords, 92) - np.percentile(s_coords, 8))
                    if s_span > 0.015 * h:
                        palm_width = float(np.clip(s_span * 0.45, 0.025 * h, 0.065 * h))

        side_low = side.lower()
        for f_name, base_u, base_s, base_p, len_scale, ratios, splay_rad in _FINGER_SPECS:
            # Direction slightly splayed in (u, s) plane
            f_dir = _normalize(math.cos(splay_rad) * u + math.sin(splay_rad) * s, u)
            f_start = (
                hand_head
                + (base_u * hand_len * 0.52) * u
                + (base_s * palm_width) * s
                + (base_p * palm_width * 0.45) * p
            )
            total_f_len = hand_len * 0.50 * len_scale

            cur_head = f_start
            parent_name = hand_name
            for idx, (phal_name, ratio) in enumerate(zip(MECANIM_PHALANGES, ratios)):
                bone_name = f"{side}{f_name}{phal_name}"
                seg_len = max(total_f_len * ratio, 0.008 * h)
                cur_tail = cur_head + seg_len * f_dir
                if bone_name not in existing_names:
                    new_bones.append(
                        BoneNode(
                            id=f"bone_{side_low}_{f_name.lower()}_{phal_name.lower()}",
                            name=bone_name,
                            parent=parent_name,
                            head=cur_head.tolist(),
                            tail=cur_tail.tolist(),
                            connect=(idx > 0),
                            deform=True,
                            source_type="added",
                            role="finger",
                            side=side_low,
                            roll_deg=0.0,
                        )
                    )
                    existing_names.add(bone_name)
                cur_head = cur_tail
                parent_name = bone_name

    out.bones.extend(new_bones)
    return out


def append_humanoid_face_bones(
    graph: SkeletonGraph,
    vertices: Optional[np.ndarray] = None,
) -> SkeletonGraph:
    """
    Non-destructively appends Unity Mecanim facial bones (Jaw, LeftEye, RightEye)
    parented under Head, clamped inside head geometry when vertices are provided.
    """
    out = copy.deepcopy(graph)
    by_name = {b.name: b for b in out.bones}
    if "Head" not in by_name:
        return out

    h = _estimate_height_from_graph(out)
    facing_axis = getattr(out, "facing_axis", "-Y") or "-Y"
    front_sign = 1.0 if facing_axis == "+Y" else -1.0

    head_node = by_name["Head"]
    head_base = np.array(head_node.head, dtype=np.float64)
    head_top = np.array(head_node.tail, dtype=np.float64)
    head_h = max(float(head_top[2] - head_base[2]), 0.11 * h)

    # Estimate head front surface extent if mesh vertices are available
    front_extent = 0.055 * h
    eye_x = 0.021 * h
    if vertices is not None and len(vertices) > 0:
        head_mask = vertices[:, 2] >= head_base[2] - 0.02 * h
        if np.sum(head_mask) >= 16:
            hv = vertices[head_mask]
            y_proj = (hv[:, 1] - head_base[1]) * front_sign
            front_extent = float(np.clip(np.percentile(y_proj, 95) * 0.72, 0.03 * h, 0.09 * h))
            x_span = float(np.percentile(hv[:, 0], 95) - np.percentile(hv[:, 0], 5))
            eye_x = float(np.clip(x_span * 0.18, 0.014 * h, 0.038 * h))

    existing_names = set(by_name.keys())
    face_specs = [
        (
            "bone_jaw",
            "Jaw",
            "Head",
            [
                float(head_base[0]),
                float(head_base[1] + front_sign * 0.18 * front_extent),
                float(head_base[2] + 0.20 * head_h),
            ],
            [
                float(head_base[0]),
                float(head_base[1] + front_sign * 0.85 * front_extent),
                float(head_base[2] + 0.04 * head_h),
            ],
            "jaw",
            "center",
        ),
        (
            "bone_left_eye",
            "LeftEye",
            "Head",
            [
                float(head_base[0] + eye_x),
                float(head_base[1] + front_sign * 0.55 * front_extent),
                float(head_base[2] + 0.54 * head_h),
            ],
            [
                float(head_base[0] + eye_x),
                float(head_base[1] + front_sign * 0.92 * front_extent),
                float(head_base[2] + 0.54 * head_h),
            ],
            "eye",
            "left",
        ),
        (
            "bone_right_eye",
            "RightEye",
            "Head",
            [
                float(head_base[0] - eye_x),
                float(head_base[1] + front_sign * 0.55 * front_extent),
                float(head_base[2] + 0.54 * head_h),
            ],
            [
                float(head_base[0] - eye_x),
                float(head_base[1] + front_sign * 0.92 * front_extent),
                float(head_base[2] + 0.54 * head_h),
            ],
            "eye",
            "right",
        ),
    ]

    for bid, bname, pname, h_pos, t_pos, role, side in face_specs:
        if bname not in existing_names:
            out.bones.append(
                BoneNode(
                    id=bid,
                    name=bname,
                    parent=pname,
                    head=h_pos,
                    tail=t_pos,
                    connect=False,
                    deform=True,
                    source_type="added",
                    role=role,
                    side=side,
                    roll_deg=0.0,
                )
            )
            existing_names.add(bname)

    return out


def compute_facial_blendshape_deltas(
    vertices: np.ndarray,
    head_pos: Sequence[float],
    height: float,
    facing_axis: str = "-Y",
) -> Dict[str, np.ndarray]:
    """
    Computes smooth, non-destructive facial blendshape vertex deltas (N, 3)
    for Blink_L, Blink_R, JawOpen, Smile, and Frown in armature/mesh Z-up space.
    """
    pts = np.asarray(vertices, dtype=np.float64)
    n = len(pts)
    if n == 0:
        return {name: np.zeros((0, 3), dtype=np.float64) for name in FACIAL_BLENDSHAPE_NAMES}

    h = max(float(height), 0.25)
    hx, hy, hz = float(head_pos[0]), float(head_pos[1]), float(head_pos[2])
    front_sign = 1.0 if facing_axis == "+Y" else -1.0

    # Restrict to anterior head hemisphere so back of head/hair/neck stay untouched
    rel_y = (pts[:, 1] - hy) * front_sign
    rel_z = pts[:, 2] - hz
    face_mask = (rel_y > 0.005 * h) & (rel_z > -0.02 * h) & (rel_z < 0.18 * h)

    def _gauss(center: np.ndarray, sigmas: Tuple[float, float, float]) -> np.ndarray:
        d = (pts - center) / np.asarray(sigmas, dtype=np.float64)
        w = np.exp(-0.5 * np.sum(d * d, axis=1))
        w[~face_mask] = 0.0
        w[w < 0.02] = 0.0
        return w

    eye_z = hz + 0.068 * h
    eye_y = hy + front_sign * 0.048 * h
    eye_x = 0.021 * h

    mouth_z = hz + 0.026 * h
    mouth_y = hy + front_sign * 0.050 * h
    jaw_z = hz + 0.014 * h

    deltas: Dict[str, np.ndarray] = {}

    # Blink_L & Blink_R
    for b_name, sx in (("Blink_L", +eye_x), ("Blink_R", -eye_x)):
        w_eye = _gauss(
            np.array([hx + sx, eye_y, eye_z + 0.004 * h]),
            (0.015 * h, 0.022 * h, 0.011 * h),
        )
        d = np.zeros((n, 3), dtype=np.float64)
        d[:, 2] = -0.008 * h * w_eye
        deltas[b_name] = d

    # JawOpen: lowers lower jaw/chin smoothly
    w_jaw = _gauss(
        np.array([hx, mouth_y, jaw_z]),
        (0.032 * h, 0.032 * h, 0.022 * h),
    )
    d_jaw = np.zeros((n, 3), dtype=np.float64)
    d_jaw[:, 2] = -0.020 * h * w_jaw
    d_jaw[:, 1] = -front_sign * 0.006 * h * w_jaw
    deltas["JawOpen"] = d_jaw

    # Smile & Frown: symmetric mouth corner lift/drop + slight cheek pull
    w_l = _gauss(np.array([hx + 0.018 * h, mouth_y, mouth_z]), (0.014 * h, 0.022 * h, 0.012 * h))
    w_r = _gauss(np.array([hx - 0.018 * h, mouth_y, mouth_z]), (0.014 * h, 0.022 * h, 0.012 * h))

    d_smile = np.zeros((n, 3), dtype=np.float64)
    d_smile[:, 2] = +0.007 * h * (w_l + w_r)
    d_smile[:, 0] = +0.004 * h * w_l - 0.004 * h * w_r
    deltas["Smile"] = d_smile

    d_frown = np.zeros((n, 3), dtype=np.float64)
    d_frown[:, 2] = -0.007 * h * (w_l + w_r)
    d_frown[:, 0] = -0.002 * h * w_l + 0.002 * h * w_r
    deltas["Frown"] = d_frown

    return deltas


def append_humanoid_toe_bones(graph: SkeletonGraph) -> SkeletonGraph:
    """
    Non-destructive 2-bone LeftToes/RightToes addition for Falco3DGen Humanoid skeletons,
    providing full 21-bone Mecanim foot roll and ground contact compatibility.
    """
    out = copy.deepcopy(graph)
    existing_names = {b.name for b in out.bones}
    h = _estimate_height_from_graph(out)
    front_sign = 1.0 if out.facing_axis == "+Y" else -1.0

    by_name = {b.name: b for b in out.bones}
    for side in ("Left", "Right"):
        toes_name = f"{side}Toes"
        foot_name = f"{side}Foot"
        side_low = side.lower()
        if toes_name not in existing_names and foot_name in by_name:
            ft = by_name[foot_name]
            toes_head = [float(ft.tail[0]), float(ft.tail[1]), float(ft.tail[2])]
            toes_tail = [
                float(toes_head[0]),
                float(toes_head[1] + front_sign * 0.05 * h),
                float(max(toes_head[2] - 0.01 * h, 0.005 * h)),
            ]
            out.bones.append(
                BoneNode(
                    id=f"bone_{side_low}_toes",
                    name=toes_name,
                    parent=foot_name,
                    head=toes_head,
                    tail=toes_tail,
                    connect=True,
                    deform=True,
                    source_type="added",
                    role="toes",
                    side=side_low,
                    roll_deg=0.0,
                )
            )
    return out

