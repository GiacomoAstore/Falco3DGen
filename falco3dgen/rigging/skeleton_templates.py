"""
Morphological skeleton templates (6 archetypes) and pure-geometry auto-fitting
using CurveSkeletonExtractor + SDFClamper for non-humanoids and fallback cases.
"""

from __future__ import annotations

import math
import os
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import trimesh

from .config import RiggingV2Config
from .curve_skeleton import CurveSkeletonExtractor, detect_facing_direction_vertices
from .joint_estimator import JointEstimator
from .sdf_clamping import SDFClamper
from .skeleton_graph import (
    BoneNode,
    SkeletonGraph,
    build_prop_graph,
    from_humanoid_joints_dict,
)

# Template catalog for UI/API inspection
TEMPLATE_CATALOG = [
    {
        "id": "humanoid",
        "label": "Umanoide Mecanim (19 ossa)",
        "rig_type": "humanoid",
        "description": "Scheletro standard Unity Mecanim (Hips, Spine, Chest, Neck, Head, Braccia, Gambe).",
    },
    {
        "id": "quadruped",
        "label": "Quadrupede (21 ossa)",
        "rig_type": "generic",
        "description": "Cani, lupi, felini, cavalli, dinosauri a 4 zampe (Pelvis, Spina, Collo, Testa, Coda, 4 Zampe).",
    },
    {
        "id": "bird",
        "label": "Uccello / Creatura Alata (17 ossa)",
        "rig_type": "generic",
        "description": "Volatili e creature con ali (Becco, Ali articolate a 3 segmenti, Coda a ventaglio, Zampe).",
    },
    {
        "id": "biped_nonhuman",
        "label": "Bipede Non-Umano / Creatura (17 ossa)",
        "rig_type": "generic",
        "description": "Creature bipedi stilizzate, mech, mostri con coda o arti non compatibili Mecanim.",
    },
    {
        "id": "serpent_fish",
        "label": "Serpente / Pesce / Dragone (10 ossa)",
        "rig_type": "generic",
        "description": "Catena assiale continua da HeadRoot e Jaw fino alla coda (onda sinusoidale).",
    },
    {
        "id": "generic_tree",
        "label": "Albero Generico / Multi-Ramo (10 ossa)",
        "rig_type": "generic",
        "description": "Struttura generica ad albero con rami simmetrici per robot radiali, ragni o creature atipiche.",
    },
]

PROP_TEMPLATE_CATALOG = [
    {
        "id": "prop",
        "label": "Prop Statico / Oggetto Rigido (Nessuna deformazione)",
        "rig_type": "prop",
        "description": "Armi fisse, arredi, rocce ed edifici senza parti mobili (solo Root/Pivot o mesh statica).",
    },
    {
        "id": "mechanical_prop",
        "label": "Prop Meccanico / Parti Mobili (4 ossa rigide)",
        "rig_type": "generic",
        "description": "Armi, porte, meccanismi e prop con parti rigide mobili (skinning rigido 100% senza deformazione organica).",
    },
]

EXTENDED_TEMPLATE_CATALOG = TEMPLATE_CATALOG + PROP_TEMPLATE_CATALOG

# Bone specifications for each non-humanoid template in normalized bbox coordinates:
# nx in [-1 (Right), +1 (Left)] relative to half-width,
# ny in [-1 (-Y Front), +1 (+Y Back)] relative to half-depth,
# nz in [0 (min_z), 1 (max_z)] relative to height.
# Tuple: (name, parent, head_frac_xyz, tail_frac_xyz, role, side, connect, clamp_end)
NON_HUMANOID_TEMPLATE_SPECS: Dict[str, List[Tuple[str, Optional[str], Tuple[float, float, float], Tuple[float, float, float], str, str, bool, str]]] = {
    "quadruped": [
        ("Pelvis", None, (0.0, 0.35, 0.56), (0.0, 0.12, 0.58), "root", "center", False, "both"),
        ("Spine1", "Pelvis", (0.0, 0.12, 0.58), (0.0, -0.10, 0.60), "spine", "center", True, "both"),
        ("Spine2", "Spine1", (0.0, -0.10, 0.60), (0.0, -0.32, 0.63), "spine", "center", True, "both"),
        ("Chest", "Spine2", (0.0, -0.32, 0.63), (0.0, -0.52, 0.67), "spine", "center", True, "both"),
        ("Neck", "Chest", (0.0, -0.52, 0.67), (0.0, -0.68, 0.80), "neck", "center", True, "both"),
        ("Head", "Neck", (0.0, -0.68, 0.80), (0.0, -0.92, 0.84), "head", "center", True, "head_only"),
        ("Tail1", "Pelvis", (0.0, 0.35, 0.56), (0.0, 0.58, 0.62), "tail", "center", False, "head_only"),
        ("Tail2", "Tail1", (0.0, 0.58, 0.62), (0.0, 0.78, 0.66), "tail", "center", True, "head_only"),
        ("Tail3", "Tail2", (0.0, 0.78, 0.66), (0.0, 0.94, 0.68), "tail", "center", True, "none"),
        ("FrontLeftUpperLeg", "Chest", (0.34, -0.45, 0.55), (0.36, -0.45, 0.30), "upper_leg", "left", False, "both"),
        ("FrontLeftLowerLeg", "FrontLeftUpperLeg", (0.36, -0.45, 0.30), (0.36, -0.45, 0.10), "lower_leg", "left", True, "both"),
        ("FrontLeftFoot", "FrontLeftLowerLeg", (0.36, -0.45, 0.10), (0.36, -0.62, 0.02), "foot", "left", True, "head_only"),
        ("FrontRightUpperLeg", "Chest", (-0.34, -0.45, 0.55), (-0.36, -0.45, 0.30), "upper_leg", "right", False, "both"),
        ("FrontRightLowerLeg", "FrontRightUpperLeg", (-0.36, -0.45, 0.30), (-0.36, -0.45, 0.10), "lower_leg", "right", True, "both"),
        ("FrontRightFoot", "FrontRightLowerLeg", (-0.36, -0.45, 0.10), (-0.36, -0.62, 0.02), "foot", "right", True, "head_only"),
        ("BackLeftUpperLeg", "Pelvis", (0.36, 0.34, 0.53), (0.38, 0.38, 0.28), "upper_leg", "left", False, "both"),
        ("BackLeftLowerLeg", "BackLeftUpperLeg", (0.38, 0.38, 0.28), (0.38, 0.42, 0.09), "lower_leg", "left", True, "both"),
        ("BackLeftFoot", "BackLeftLowerLeg", (0.38, 0.42, 0.09), (0.38, 0.24, 0.02), "foot", "left", True, "head_only"),
        ("BackRightUpperLeg", "Pelvis", (-0.36, 0.34, 0.53), (-0.38, 0.38, 0.28), "upper_leg", "right", False, "both"),
        ("BackRightLowerLeg", "BackRightUpperLeg", (-0.38, 0.38, 0.28), (-0.38, 0.42, 0.09), "lower_leg", "right", True, "both"),
        ("BackRightFoot", "BackRightLowerLeg", (-0.38, 0.42, 0.09), (-0.38, 0.24, 0.02), "foot", "right", True, "head_only"),
    ],
    "bird": [
        ("Pelvis", None, (0.0, 0.05, 0.40), (0.0, -0.02, 0.55), "root", "center", False, "both"),
        ("Spine", "Pelvis", (0.0, -0.02, 0.55), (0.0, -0.06, 0.66), "spine", "center", True, "both"),
        ("Chest", "Spine", (0.0, -0.06, 0.66), (0.0, -0.10, 0.76), "spine", "center", True, "both"),
        ("Neck", "Chest", (0.0, -0.10, 0.76), (0.0, -0.10, 0.82), "neck", "center", True, "both"),
        ("Head", "Neck", (0.0, -0.10, 0.82), (0.0, -0.22, 0.88), "head", "center", True, "both"),
        ("Beak", "Head", (0.0, -0.22, 0.88), (0.0, -0.68, 0.86), "head", "center", True, "head_only"),
        ("TailFan", "Pelvis", (0.0, 0.22, 0.54), (0.0, 0.75, 0.55), "tail", "center", False, "head_only"),
        ("LeftWingShoulder", "Chest", (0.18, -0.04, 0.62), (0.44, -0.04, 0.62), "wing", "left", False, "both"),
        ("LeftWingForearm", "LeftWingShoulder", (0.44, -0.04, 0.62), (0.70, -0.03, 0.62), "wing", "left", True, "head_only"),
        ("LeftWingTip", "LeftWingForearm", (0.70, -0.03, 0.62), (0.94, -0.02, 0.62), "wing", "left", True, "none"),
        ("RightWingShoulder", "Chest", (-0.18, -0.04, 0.62), (-0.44, -0.04, 0.62), "wing", "right", False, "both"),
        ("RightWingForearm", "RightWingShoulder", (-0.44, -0.04, 0.62), (-0.70, -0.03, 0.62), "wing", "right", True, "head_only"),
        ("RightWingTip", "RightWingForearm", (-0.70, -0.03, 0.62), (-0.94, -0.02, 0.62), "wing", "right", True, "none"),
        ("LeftLeg", "Pelvis", (0.20, 0.0, 0.38), (0.20, 0.04, 0.12), "upper_leg", "left", False, "both"),
        ("LeftFoot", "LeftLeg", (0.20, 0.04, 0.12), (0.20, -0.22, 0.02), "foot", "left", True, "head_only"),
        ("RightLeg", "Pelvis", (-0.20, 0.0, 0.38), (-0.20, 0.04, 0.12), "upper_leg", "right", False, "both"),
        ("RightFoot", "RightLeg", (-0.20, 0.04, 0.12), (-0.20, -0.22, 0.02), "foot", "right", True, "head_only"),
    ],
    "biped_nonhuman": [
        ("Pelvis", None, (0.0, 0.0, 0.44), (0.0, 0.0, 0.56), "root", "center", False, "both"),
        ("Spine1", "Pelvis", (0.0, 0.0, 0.56), (0.0, -0.02, 0.68), "spine", "center", True, "both"),
        ("Chest", "Spine1", (0.0, -0.02, 0.68), (0.0, -0.04, 0.80), "spine", "center", True, "both"),
        ("Neck", "Chest", (0.0, -0.04, 0.80), (0.0, -0.06, 0.87), "neck", "center", True, "both"),
        ("Head", "Neck", (0.0, -0.06, 0.87), (0.0, -0.14, 0.96), "head", "center", True, "head_only"),
        ("Tail1", "Pelvis", (0.0, 0.10, 0.44), (0.0, 0.46, 0.38), "tail", "center", False, "head_only"),
        ("Tail2", "Tail1", (0.0, 0.46, 0.38), (0.0, 0.82, 0.34), "tail", "center", True, "none"),
        ("LeftArm", "Chest", (0.24, 0.0, 0.76), (0.56, 0.0, 0.66), "upper_arm", "left", False, "both"),
        ("LeftForearm", "LeftArm", (0.56, 0.0, 0.66), (0.82, -0.08, 0.54), "lower_arm", "left", True, "both"),
        ("RightArm", "Chest", (-0.24, 0.0, 0.76), (-0.56, 0.0, 0.66), "upper_arm", "right", False, "both"),
        ("RightForearm", "RightArm", (-0.56, 0.0, 0.66), (-0.82, -0.08, 0.54), "lower_arm", "right", True, "both"),
        ("LeftThigh", "Pelvis", (0.22, 0.0, 0.42), (0.24, 0.0, 0.22), "upper_leg", "left", False, "both"),
        ("LeftShin", "LeftThigh", (0.24, 0.0, 0.22), (0.24, 0.04, 0.07), "lower_leg", "left", True, "both"),
        ("LeftFoot", "LeftShin", (0.24, 0.04, 0.07), (0.24, -0.20, 0.02), "foot", "left", True, "head_only"),
        ("RightThigh", "Pelvis", (-0.22, 0.0, 0.42), (-0.24, 0.0, 0.22), "upper_leg", "right", False, "both"),
        ("RightShin", "RightThigh", (-0.24, 0.0, 0.22), (-0.24, 0.04, 0.07), "lower_leg", "right", True, "both"),
        ("RightFoot", "RightShin", (-0.24, 0.04, 0.07), (-0.24, -0.20, 0.02), "foot", "right", True, "head_only"),
    ],
    "serpent_fish": [
        ("HeadRoot", None, (0.0, -0.68, 0.54), (0.0, -0.45, 0.54), "root", "center", False, "both"),
        ("Jaw", "HeadRoot", (0.0, -0.68, 0.46), (0.0, -0.88, 0.42), "head", "center", False, "head_only"),
        ("Body1", "HeadRoot", (0.0, -0.45, 0.54), (0.0, -0.20, 0.54), "spine", "center", True, "both"),
        ("Body2", "Body1", (0.0, -0.20, 0.54), (0.0, 0.05, 0.52), "spine", "center", True, "both"),
        ("Body3", "Body2", (0.0, 0.05, 0.52), (0.0, 0.28, 0.50), "spine", "center", True, "both"),
        ("Body4", "Body3", (0.0, 0.28, 0.50), (0.0, 0.48, 0.48), "spine", "center", True, "both"),
        ("Body5", "Body4", (0.0, 0.48, 0.48), (0.0, 0.65, 0.46), "spine", "center", True, "both"),
        ("Tail1", "Body5", (0.0, 0.65, 0.46), (0.0, 0.80, 0.45), "tail", "center", True, "both"),
        ("Tail2", "Tail1", (0.0, 0.80, 0.45), (0.0, 0.90, 0.45), "tail", "center", True, "head_only"),
        ("TailFin", "Tail2", (0.0, 0.90, 0.45), (0.0, 0.98, 0.46), "tail", "center", True, "none"),
    ],
    "generic_tree": [
        ("RootCore", None, (0.0, 0.0, 0.35), (0.0, 0.0, 0.55), "root", "center", False, "both"),
        ("TrunkLower", "RootCore", (0.0, 0.0, 0.55), (0.0, 0.0, 0.72), "trunk", "center", True, "both"),
        ("TrunkUpper", "TrunkLower", (0.0, 0.0, 0.72), (0.0, 0.0, 0.86), "trunk", "center", True, "both"),
        ("Apex", "TrunkUpper", (0.0, 0.0, 0.86), (0.0, -0.06, 0.96), "head", "center", True, "head_only"),
        ("LeftBranch1", "TrunkUpper", (0.18, 0.0, 0.72), (0.50, 0.0, 0.66), "upper_leg", "left", False, "both"),
        ("LeftBranch2", "LeftBranch1", (0.50, 0.0, 0.66), (0.82, 0.0, 0.46), "lower_leg", "left", True, "head_only"),
        ("RightBranch1", "TrunkUpper", (-0.18, 0.0, 0.72), (-0.50, 0.0, 0.66), "upper_leg", "right", False, "both"),
        ("RightBranch2", "RightBranch1", (-0.50, 0.0, 0.66), (-0.82, 0.0, 0.46), "lower_leg", "right", True, "head_only"),
        ("FrontLimb", "RootCore", (0.0, -0.22, 0.40), (0.0, -0.64, 0.16), "upper_leg", "center", False, "head_only"),
        ("BackLimb", "RootCore", (0.0, 0.22, 0.40), (0.0, 0.64, 0.16), "upper_leg", "center", False, "head_only"),
    ],
    "mechanical_prop": [
        ("RootBase", None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.22), "root", "center", False, "none"),
        ("MainBody", "RootBase", (0.0, 0.0, 0.22), (0.0, 0.0, 0.58), "trunk", "center", True, "both"),
        ("MovablePart1", "MainBody", (0.0, -0.15, 0.58), (0.0, -0.62, 0.62), "mechanical", "center", False, "head_only"),
        ("MovablePart2", "MainBody", (0.0, 0.12, 0.58), (0.0, 0.45, 0.85), "mechanical", "center", False, "head_only"),
    ],
}


def gltf_yup_to_blender_zup(pt) -> List[float]:
    return [float(pt[0]), -float(pt[2]), float(pt[1])]


def blender_zup_to_gltf_yup(pt) -> List[float]:
    return [float(pt[0]), float(pt[2]), -float(pt[1])]


def _load_mesh_in_blender_zup(glb_path: str) -> Tuple[trimesh.Trimesh, str, Dict]:
    loaded = trimesh.load(glb_path)
    if isinstance(loaded, trimesh.Scene):
        try:
            mesh = loaded.to_mesh()
        except Exception:
            mesh = trimesh.util.concatenate([g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)])
    else:
        mesh = loaded.copy()

    # Rotate raw glTF Y-up into Blender Z-up (+X left, -Y forward, +Z up)
    is_gltf = glb_path.lower().endswith((".glb", ".gltf"))
    if is_gltf:
        rot = np.array(
            [
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, -1.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        mesh.apply_transform(rot)

    verts = np.asarray(mesh.vertices, dtype=np.float64)
    facing_axis = detect_facing_direction_vertices(verts) if len(verts) > 0 else "-Y"
    bounds_arr = mesh.bounds
    extents = bounds_arr[1] - bounds_arr[0]
    center = 0.5 * (bounds_arr[0] + bounds_arr[1])
    bounds_dict = {
        "min": [float(x) for x in bounds_arr[0]],
        "max": [float(x) for x in bounds_arr[1]],
        "center": [float(x) for x in center],
        "extents": [float(x) for x in extents],
        "height_z": float(max(extents[2], 1e-4)),
    }
    return mesh, facing_axis, bounds_dict


def _extract_prominent_tips(skeleton_data: Dict, height: float) -> List[np.ndarray]:
    branches = skeleton_data.get("branches", [])
    min_geo = max(0.22 * height, 0.05)
    raw_tips: List[np.ndarray] = []
    for b in sorted(branches, key=lambda x: x.get("geodesic_length", 0.0), reverse=True):
        if b.get("geodesic_length", 0.0) < min_geo:
            continue
        tip = np.array(b["tip_coord"], dtype=np.float64)
        # Cluster deduplication so close tips don't attract multiple unrelated template bones
        if any(np.linalg.norm(tip - prev) < 0.14 * height for prev in raw_tips):
            continue
        raw_tips.append(tip)
    return raw_tips


def _build_template_bones_fitted(
    template_type: str,
    mesh_zup: trimesh.Trimesh,
    bounds_dict: Dict,
    facing_axis: str,
    skeleton_data: Optional[Dict] = None,
) -> List[BoneNode]:
    specs = NON_HUMANOID_TEMPLATE_SPECS.get(template_type) or NON_HUMANOID_TEMPLATE_SPECS["generic_tree"]

    bmin = np.array(bounds_dict["min"], dtype=np.float64)
    bmax = np.array(bounds_dict["max"], dtype=np.float64)
    center = np.array(bounds_dict["center"], dtype=np.float64)
    extents = np.maximum(bmax - bmin, 1e-4)
    half_x = 0.5 * extents[0]
    half_y = 0.5 * extents[1]
    h_z = extents[2]
    fwd_sign = -1.0 if facing_axis == "+Y" else 1.0  # -Y forward default -> invert ny when +Y facing

    def _frac_to_pt(frac: Tuple[float, float, float]) -> List[float]:
        nx, ny, nz = frac
        px = center[0] + fwd_sign * nx * half_x
        py = center[1] + fwd_sign * ny * half_y
        pz = bmin[2] + nz * h_z
        return [float(px), float(py), float(pz)]

    bones: List[BoneNode] = []
    clamp_targets: Dict[str, List[float]] = {}
    name_to_node: Dict[str, BoneNode] = {}

    for idx, (bname, parent, h_frac, t_frac, role, side, connect, clamp_end) in enumerate(specs):
        h_pt = _frac_to_pt(h_frac)
        t_pt = _frac_to_pt(t_frac)
        node = BoneNode(
            id=f"bone_{bname.lower()}",
            name=bname,
            parent=parent,
            head=h_pt,
            tail=t_pt,
            connect=connect,
            deform=True,
            source_type="template",
            role=role,
            side=side,
        )
        bones.append(node)
        name_to_node[bname] = node
        if clamp_end in ("both", "head_only"):
            clamp_targets[f"{bname}::head"] = h_pt
        if clamp_end == "both":
            clamp_targets[f"{bname}::tail"] = t_pt

    # Adaptive geometry snapping for bird wings/tail and quadruped legs before SDF clamping
    verts = np.asarray(mesh_zup.vertices, dtype=np.float64)
    if len(verts) >= 12 and template_type == "bird":
        wing_v = verts[np.abs(verts[:, 0] - center[0]) > 0.42 * half_x]
        if len(wing_v) >= 8:
            w_z = float(np.median(wing_v[:, 2]))
            w_y = float(np.median(wing_v[:, 1]))
            for side_lbl, sgn in (("Left", 1.0), ("Right", -1.0)):
                xs_w = [
                    float(center[0] + fwd_sign * sgn * frac * half_x)
                    for frac in (0.34, 0.58, 0.78, 0.95)
                ]
                for seg_i, seg_suf in enumerate(("WingShoulder", "WingForearm", "WingTip")):
                    bn = name_to_node.get(f"{side_lbl}{seg_suf}")
                    if bn is not None:
                        bn.head = [xs_w[seg_i], w_y, w_z]
                        bn.tail = [xs_w[seg_i + 1], w_y, w_z]
                        if f"{bn.name}::head" in clamp_targets:
                            clamp_targets[f"{bn.name}::head"] = list(bn.head)
                        if f"{bn.name}::tail" in clamp_targets:
                            clamp_targets[f"{bn.name}::tail"] = list(bn.tail)
        tail_v = verts[(verts[:, 1] - center[1]) * fwd_sign > 0.52 * half_y]
        if len(tail_v) >= 4 and "TailFan" in name_to_node:
            tail_z = float(np.median(tail_v[:, 2]))
            tail_y_tip = float(np.max(tail_v[:, 1])) if fwd_sign > 0 else float(np.min(tail_v[:, 1]))
            tail_y_base = float(center[1] + fwd_sign * 0.48 * half_y)
            tf_node = name_to_node["TailFan"]
            tf_node.head = [float(center[0]), tail_y_base, tail_z]
            tf_node.tail = [float(center[0]), tail_y_tip, tail_z]
            if "TailFan::head" in clamp_targets:
                clamp_targets["TailFan::head"] = list(tf_node.head)
    elif len(verts) >= 12 and template_type == "quadruped":
        front_leg_v = verts[((verts[:, 1] - center[1]) * fwd_sign < -0.15 * half_y) & (verts[:, 2] < bmin[2] + 0.42 * h_z)]
        back_leg_v = verts[((verts[:, 1] - center[1]) * fwd_sign > 0.08 * half_y) & (verts[:, 2] < bmin[2] + 0.42 * h_z)]
        leg_groups = [("Front", front_leg_v), ("Back", back_leg_v)]
        for fb_lbl, sub_v in leg_groups:
            if len(sub_v) < 6:
                continue
            for side_lbl, sgn in (("Left", 1.0), ("Right", -1.0)):
                side_mask = ((sub_v[:, 0] - center[0]) * fwd_sign > 0.02 * half_x) if sgn > 0 else ((sub_v[:, 0] - center[0]) * fwd_sign < -0.02 * half_x)
                sv = sub_v[side_mask]
                if len(sv) < 3:
                    continue
                lx = float(np.median(sv[:, 0]))
                ly = float(np.median(sv[:, 1]))
                u_n = name_to_node.get(f"{fb_lbl}{side_lbl}UpperLeg")
                l_n = name_to_node.get(f"{fb_lbl}{side_lbl}LowerLeg")
                f_n = name_to_node.get(f"{fb_lbl}{side_lbl}Foot")
                if u_n and l_n and f_n:
                    u_n.head = [lx, ly, float(bmin[2] + 0.45 * h_z)]
                    u_n.tail = [lx, ly, float(bmin[2] + 0.24 * h_z)]
                    l_n.head = list(u_n.tail)
                    l_n.tail = [lx, ly, float(bmin[2] + 0.06 * h_z)]
                    f_n.head = list(l_n.tail)
                    f_n.tail = [lx, float(ly - fwd_sign * 0.12 * half_y), float(bmin[2] + 0.02 * h_z)]
                    for bn in (u_n, l_n, f_n):
                        if f"{bn.name}::head" in clamp_targets:
                            clamp_targets[f"{bn.name}::head"] = list(bn.head)
                        if f"{bn.name}::tail" in clamp_targets:
                            clamp_targets[f"{bn.name}::tail"] = list(bn.tail)

    # Pull terminal leaf limbs smoothly toward prominent curve-skeleton extremities for irregular/custom morphologies
    tips = _extract_prominent_tips(skeleton_data, max(float(np.max(extents)), 1e-4)) if (skeleton_data and template_type not in ("bird", "quadruped", "mechanical_prop")) else []
    if tips:
        parent_set = {b.parent for b in bones if b.parent}
        leaf_bones = [b for b in bones if b.name not in parent_set]
        used_tips = set()
        search_cap = 0.35 * float(np.max(extents))
        for lb in leaf_bones:
            cur_tail = np.array(lb.tail, dtype=np.float64)
            best_ti = None
            best_d = search_cap
            for ti, tip in enumerate(tips):
                if ti in used_tips:
                    continue
                # Respect sagittal side match so Left doesn't pull to Right tip or center leaves off-axis
                if lb.side == "center" and abs(tip[0] - center[0]) > 0.12 * half_x:
                    continue
                if lb.side == "left" and (tip[0] - center[0]) * fwd_sign < -0.05 * half_x:
                    continue
                if lb.side == "right" and (tip[0] - center[0]) * fwd_sign > 0.05 * half_x:
                    continue
                d = float(np.linalg.norm(cur_tail - tip))
                if d < best_d:
                    best_d = d
                    best_ti = ti
            if best_ti is not None:
                used_tips.add(best_ti)
                # Blend 65% toward real mesh extremity while guarding segment length
                blended = 0.35 * cur_tail + 0.65 * tips[best_ti]
                lb.tail = [float(x) for x in blended]

    # Sync connected child heads before SDF clamping
    for b in bones:
        if b.connect and b.parent and b.parent in name_to_node:
            b.head = list(name_to_node[b.parent].tail)

    # Clamp internal joint sockets strictly inside mesh volume
    if clamp_targets:
        try:
            clamper = SDFClamper(RiggingV2Config())
            clamp_dict = {}
            for b in bones:
                if f"{b.name}::head" in clamp_targets:
                    clamp_dict[f"{b.name}::head"] = list(b.head)
                if f"{b.name}::tail" in clamp_targets:
                    clamp_dict[f"{b.name}::tail"] = list(b.tail)
            clamped = clamper.clamp_joints(clamp_dict, mesh_zup, h_z)["joints"]
            for b in bones:
                if f"{b.name}::head" in clamped:
                    b.head = [float(x) for x in clamped[f"{b.name}::head"]]
                if f"{b.name}::tail" in clamped:
                    b.tail = [float(x) for x in clamped[f"{b.name}::tail"]]
        except Exception:
            pass

    # Keep central spine/head/beak/tail strictly on sagittal X = center[0], maintain continuity and guard zero length
    for b in bones:
        if b.side == "center":
            b.head[0] = float(center[0])
            b.tail[0] = float(center[0])
        if b.connect and b.parent and b.parent in name_to_node:
            b.head = list(name_to_node[b.parent].tail)
        vec = np.array(b.tail) - np.array(b.head)
        if float(np.linalg.norm(vec)) < 1e-3:
            b.tail = [b.head[0], b.head[1] - 0.04 * h_z, b.head[2] + 0.04 * h_z]

    return bones


def propose_skeleton_for_mesh(glb_path: str, template_type: str = "auto") -> Dict[str, Any]:
    """
    Analyze mesh and propose a validated SkeletonGraph in `blender_z_up` raw scale
    for any of the 6 templates (`humanoid`, `quadruped`, `bird`, `biped_nonhuman`,
    `serpent_fish`, `generic_tree`) or `prop`, with CurveSkeleton + SDF clamping.
    """
    mesh_zup, facing_axis, bounds_dict = _load_mesh_in_blender_zup(glb_path)

    resolved_template = (template_type or "auto").strip().lower()
    fallback_reason: Optional[str] = None
    confidence = 0.85
    quality_gate_passed = True

    if resolved_template == "auto":
        from .engine import estimate_humanoid_joints
        est = estimate_humanoid_joints(glb_path)
        rig_info = est.get("riggability", {})
        resolved_template = rig_info.get("suggested_template", "generic_tree")
        confidence = float(est.get("confidence", 0.8))
        quality_gate_passed = bool(est.get("quality_gate_passed", False))
        fallback_reason = est.get("fallback_reason")

        if resolved_template == "humanoid":
            graph = SkeletonGraph.from_dict(est["joints_graph"], default_rig_type="humanoid")
            # Normalize any unrotated trimesh coordinates into true blender_z_up matching mesh_zup
            if graph.coordinate_space == "trimesh_unrotated" and glb_path.lower().endswith((".glb", ".gltf")):
                for b in graph.bones:
                    b.head = gltf_yup_to_blender_zup(b.head)
                    b.tail = gltf_yup_to_blender_zup(b.tail)
                graph.coordinate_space = "blender_z_up"
            graph.template_type = "humanoid"
            graph.provenance = {
                "origin": "auto",
                "template": "humanoid",
                "rig_mode_at_propose": str(template_type or "auto"),
                "source_glb": os.path.basename(glb_path),
            }
            validation = graph.validate(mesh=mesh_zup)
            return {
                "rig_type": graph.rig_type,
                "template_type": "humanoid",
                "suggested_template": "humanoid",
                "joints_origin": "auto",
                "confidence": round(confidence, 4),
                "quality_gate_passed": quality_gate_passed,
                "fallback_reason": fallback_reason,
                "joints_graph": graph.to_dict(),
                "validation": validation,
                "bounds_zup": bounds_dict,
                "template_catalog": TEMPLATE_CATALOG,
            }

    if resolved_template in ("prop", "prop_static"):
        graph = build_prop_graph(
            np.array([bounds_dict["min"], bounds_dict["max"]]),
            joints_origin="auto",
            confidence=1.0,
            fallback_reason="Modello rigido (Prop): esportazione con singolo Root/Pivot.",
            facing_axis=facing_axis,
        )
        graph.coordinate_space = "blender_z_up"
        graph.provenance = {
            "origin": "auto",
            "template": "prop",
            "rig_mode_at_propose": str(template_type or "auto"),
            "source_glb": os.path.basename(glb_path),
        }
        return {
            "rig_type": "prop",
            "template_type": "prop",
            "suggested_template": "prop",
            "asset_track": "prop_static",
            "joints_origin": "auto",
            "confidence": 1.0,
            "quality_gate_passed": True,
            "fallback_reason": graph.fallback_reason,
            "joints_graph": graph.to_dict(),
            "validation": graph.validate(),
            "bounds_zup": bounds_dict,
            "template_catalog": TEMPLATE_CATALOG,
            "extended_template_catalog": EXTENDED_TEMPLATE_CATALOG,
        }

    if resolved_template == "humanoid":
        # Run joint estimator directly on true Z-up mesh so coordinates align 1:1 with mesh_zup & viewer
        extractor = CurveSkeletonExtractor(RiggingV2Config())
        skel_data = extractor.extract(mesh_zup, assume_gltf_yup=False)
        from .extremity_classifier import ExtremityClassifier
        cls_data = ExtremityClassifier(RiggingV2Config()).classify(skel_data)
        raw_j = JointEstimator(RiggingV2Config()).estimate(skel_data, cls_data)
        clamped_j = SDFClamper(RiggingV2Config()).clamp_joints(raw_j["joints"], skel_data["mesh_work"], skel_data["height"])
        rig_check = RiggingV2Config()
        _ = rig_check
        graph = from_humanoid_joints_dict(
            clamped_j["joints"],
            height=skel_data["height"],
            bounds=skel_data["bounds"],
            rig_type="humanoid",
            joints_origin="auto",
            confidence=0.88,
            quality_gate_passed=quality_gate_passed,
            fallback_reason=fallback_reason,
            facing_axis=facing_axis,
        )
        graph.coordinate_space = "blender_z_up"
        graph.template_type = "humanoid"
        graph.provenance = {
            "origin": "auto",
            "template": "humanoid",
            "rig_mode_at_propose": str(template_type or "humanoid"),
            "source_glb": os.path.basename(glb_path),
        }
        validation = graph.validate(mesh=mesh_zup)
        return {
            "rig_type": "humanoid",
            "template_type": "humanoid",
            "suggested_template": "humanoid",
            "joints_origin": "auto",
            "confidence": 0.88,
            "quality_gate_passed": quality_gate_passed,
            "fallback_reason": fallback_reason,
            "joints_graph": graph.to_dict(),
            "validation": validation,
            "bounds_zup": bounds_dict,
            "template_catalog": TEMPLATE_CATALOG,
        }

    if resolved_template == "prop_mechanical":
        resolved_template = "mechanical_prop"

    # Non-humanoid morphological templates: quadruped, bird, biped_nonhuman, serpent_fish, generic_tree, mechanical_prop
    if resolved_template not in NON_HUMANOID_TEMPLATE_SPECS:
        resolved_template = "generic_tree"

    try:
        skel_data = CurveSkeletonExtractor(RiggingV2Config()).extract(mesh_zup, assume_gltf_yup=False)
    except Exception:
        skel_data = None

    bones = _build_template_bones_fitted(
        resolved_template,
        mesh_zup,
        bounds_dict,
        facing_axis=facing_axis,
        skeleton_data=skel_data,
    )

    asset_track = "prop_mechanical" if resolved_template == "mechanical_prop" else "creature_generic"
    default_fb = (
        "Prop meccanico (4 ossa rigide): skinning rigido 100% per parti mobili senza deformazione organica."
        if resolved_template == "mechanical_prop"
        else f"Modello morfologico '{resolved_template}' proposto dal motore AI (scheletro Generico personalizzabile)."
    )
    graph = SkeletonGraph(
        bones=bones,
        rig_type="generic",
        template_type=resolved_template,
        joints_origin="auto",
        confidence=round(float(confidence), 4),
        quality_gate_passed=(resolved_template == "mechanical_prop"),
        fallback_reason=fallback_reason or default_fb,
        facing_axis=facing_axis,
        coordinate_space="blender_z_up",
        provenance={
            "origin": "auto",
            "template": resolved_template,
            "rig_mode_at_propose": str(template_type or "auto"),
            "source_glb": os.path.basename(glb_path),
        },
    )
    validation = graph.validate(mesh=mesh_zup)
    return {
        "rig_type": "generic",
        "template_type": resolved_template,
        "suggested_template": resolved_template,
        "asset_track": asset_track,
        "joints_origin": "auto",
        "confidence": round(float(confidence), 4),
        "quality_gate_passed": graph.quality_gate_passed,
        "fallback_reason": graph.fallback_reason,
        "joints_graph": graph.to_dict(),
        "validation": validation,
        "bounds_zup": bounds_dict,
        "template_catalog": TEMPLATE_CATALOG,
        "extended_template_catalog": EXTENDED_TEMPLATE_CATALOG,
    }


def clamp_viewer_point_to_mesh(
    glb_path: str,
    point: List[float],
    normal: Optional[List[float]] = None,
    coordinate_space: str = "gltf_yup",
    inward_depth_frac: float = 0.06,
) -> Dict[str, Any]:
    """
    Push a point clicked on <model-viewer> surface inward along -normal and clamp
    via SDFClamper inside the mesh volume, returning both `blender_z_up` and `gltf_yup`.
    """
    mesh_zup, _, bounds_dict = _load_mesh_in_blender_zup(glb_path)
    ext_max = float(max(bounds_dict["extents"]))

    if coordinate_space == "gltf_yup":
        pt_zup = np.array(gltf_yup_to_blender_zup(point), dtype=np.float64)
        n_zup = np.array(gltf_yup_to_blender_zup(normal), dtype=np.float64) if normal is not None else None
    else:
        pt_zup = np.array([float(point[0]), float(point[1]), float(point[2])], dtype=np.float64)
        n_zup = np.array([float(normal[0]), float(normal[1]), float(normal[2])], dtype=np.float64) if normal is not None else None

    if n_zup is not None and float(np.linalg.norm(n_zup)) > 1e-6:
        n_unit = n_zup / float(np.linalg.norm(n_zup))
        pt_in = pt_zup - n_unit * (inward_depth_frac * ext_max)
    else:
        pt_in = pt_zup

    clamper = SDFClamper(RiggingV2Config())
    res = clamper.clamp_joints({"clicked_point": pt_in.tolist()}, mesh_zup, bounds_dict["height_z"])
    clamped_zup = [float(x) for x in res["joints"]["clicked_point"]]
    return {
        "clamped_point_zup": clamped_zup,
        "clamped_point_yup": blender_zup_to_gltf_yup(clamped_zup),
        "sdf_value": float(res["sdf_values"].get("clicked_point", 0.0)),
    }
