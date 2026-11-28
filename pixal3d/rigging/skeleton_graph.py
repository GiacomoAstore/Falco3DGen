"""Variable-topology joint graph contract (schema v2.0) and structural editor for Falco3DGen."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import numpy as np


SCHEMA_VERSION = "2.0"

MECANIM_REQUIRED_BONES: Tuple[str, ...] = (
    "Hips",
    "Spine",
    "Chest",
    "Neck",
    "Head",
    "LeftShoulder",
    "LeftUpperArm",
    "LeftLowerArm",
    "LeftHand",
    "RightShoulder",
    "RightUpperArm",
    "RightLowerArm",
    "RightHand",
    "LeftUpperLeg",
    "LeftLowerLeg",
    "LeftFoot",
    "RightUpperLeg",
    "RightLowerLeg",
    "RightFoot",
)

MECANIM_REQUIRED_SET = set(MECANIM_REQUIRED_BONES)

VALID_RIG_TYPES = ("humanoid", "generic", "prop")
VALID_JOINTS_ORIGINS = ("auto", "manuale", "auto+corretto")
VALID_TEMPLATES = (
    "humanoid",
    "quadruped",
    "biped_nonhuman",
    "bird",
    "serpent_fish",
    "generic_tree",
    "mechanical_prop",
    "prop",
)


def _vec3(val: Any) -> List[float]:
    arr = [float(val[0]), float(val[1]), float(val[2])]
    return arr


def _dist(a: List[float], b: List[float]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _infer_side(name: str) -> str:
    low = name.lower()
    if low.startswith("left") or low.startswith("frontleft") or low.startswith("backleft") or "_l_" in low or low.endswith("_l"):
        return "left"
    if low.startswith("right") or low.startswith("frontright") or low.startswith("backright") or "_r_" in low or low.endswith("_r"):
        return "right"
    return "center"


def _flip_side_name(name: str) -> Optional[str]:
    replacements = [
        ("FrontLeft", "FrontRight"),
        ("FrontRight", "FrontLeft"),
        ("BackLeft", "BackRight"),
        ("BackRight", "BackLeft"),
        ("Left", "Right"),
        ("Right", "Left"),
        ("_L", "_R"),
        ("_R", "_L"),
    ]
    for src, dst in replacements:
        if src in name:
            return name.replace(src, dst, 1)
    return None


@dataclass
class BoneNode:
    id: str
    name: str
    parent: Optional[str]
    head: List[float]
    tail: List[float]
    connect: bool = False
    deform: bool = True
    source_type: str = "template"  # "template" | "added"
    role: str = "appendage"
    side: str = "center"  # "center" | "left" | "right"
    roll_deg: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "parent": self.parent,
            "head": [round(float(x), 6) for x in self.head],
            "tail": [round(float(x), 6) for x in self.tail],
            "connect": bool(self.connect),
            "deform": bool(self.deform),
            "source_type": self.source_type,
            "role": self.role,
            "side": self.side,
            "roll_deg": round(float(self.roll_deg), 4),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BoneNode":
        name = str(data["name"]).strip()
        return cls(
            id=str(data.get("id") or f"bone_{name.lower()}"),
            name=name,
            parent=data.get("parent"),
            head=_vec3(data["head"]),
            tail=_vec3(data["tail"]),
            connect=bool(data.get("connect", False)),
            deform=bool(data.get("deform", True)),
            source_type=str(data.get("source_type", "template")),
            role=str(data.get("role", "appendage")),
            side=str(data.get("side") or _infer_side(name)),
            roll_deg=float(data.get("roll_deg", 0.0)),
        )


@dataclass
class SkeletonGraph:
    bones: List[BoneNode] = field(default_factory=list)
    rig_type: str = "humanoid"
    template_type: str = "humanoid"
    joints_origin: str = "auto"
    confidence: float = 1.0
    quality_gate_passed: bool = True
    fallback_reason: Optional[str] = None
    facing_axis: str = "-Y"
    coordinate_space: str = "blender_z_up"
    warnings: List[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    provenance: Dict[str, Any] = field(default_factory=dict)
    _undo_stack: List[str] = field(default_factory=list, repr=False, compare=False)
    _redo_stack: List[str] = field(default_factory=list, repr=False, compare=False)

    def __post_init__(self) -> None:
        inferred_origin = "edited" if self.joints_origin in ("manuale", "auto+corretto") else "auto"
        prov = dict(self.provenance or {})
        prov.setdefault("origin", inferred_origin)
        prov.setdefault("template", self.template_type)
        prov.setdefault("rig_mode_at_propose", self.rig_type)
        prov.setdefault("source_glb", None)
        self.provenance = prov

    def _snapshot(self) -> str:
        import json
        return json.dumps({
            "rig_type": self.rig_type,
            "template_type": self.template_type,
            "joints_origin": self.joints_origin,
            "fallback_reason": self.fallback_reason,
            "warnings": list(self.warnings),
            "provenance": dict(self.provenance),
            "bones": [b.to_dict() for b in self.bones],
        })

    def _restore_snapshot(self, snap: str) -> None:
        import json
        state = json.loads(snap)
        self.rig_type = state["rig_type"]
        self.template_type = state["template_type"]
        self.joints_origin = state["joints_origin"]
        self.fallback_reason = state["fallback_reason"]
        self.warnings = list(state.get("warnings", []))
        if isinstance(state.get("provenance"), dict):
            self.provenance = dict(state["provenance"])
        self.bones = [BoneNode.from_dict(b) for b in state["bones"]]

    def push_undo(self) -> None:
        self._undo_stack.append(self._snapshot())
        if len(self._undo_stack) > 64:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._snapshot())
        snap = self._undo_stack.pop()
        self._restore_snapshot(snap)
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._snapshot())
        snap = self._redo_stack.pop()
        self._restore_snapshot(snap)
        return True

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def get_bone(self, name: str) -> Optional[BoneNode]:
        for b in self.bones:
            if b.name == name:
                return b
        return None

    def _mark_modified(self) -> None:
        if self.joints_origin == "auto":
            self.joints_origin = "auto+corretto"
        prov = dict(self.provenance or {})
        prov["origin"] = "edited"
        self.provenance = prov

    def _check_mecanim_integrity_or_downgrade(self, removed_or_renamed: str) -> None:
        if self.rig_type == "humanoid" and removed_or_renamed in MECANIM_REQUIRED_SET:
            self.rig_type = "generic"
            self.quality_gate_passed = False
            msg = (
                f"Osso Mecanim obbligatorio '{removed_or_renamed}' modificato/rimosso: "
                "passaggio automatico a rig Generic (compatibile Unity Generic / Blender)."
            )
            self.fallback_reason = msg
            if msg not in self.warnings:
                self.warnings.append(msg)

    def move_joint(
        self,
        bone_name: str,
        new_pos: List[float],
        target: str = "head",
        symmetry: bool = False,
        sync_connected: bool = True,
    ) -> Dict[str, Any]:
        bone = self.get_bone(bone_name)
        if bone is None:
            raise KeyError(f"Bone '{bone_name}' not found.")

        self.push_undo()
        self._mark_modified()
        pt = _vec3(new_pos)
        targets = [(bone, pt)]

        if symmetry:
            mirror_name = _flip_side_name(bone_name)
            mirror_bone = self.get_bone(mirror_name) if mirror_name else None
            if mirror_bone is not None and mirror_bone.name != bone.name:
                targets.append((mirror_bone, [-pt[0], pt[1], pt[2]]))

        for b, pos in targets:
            if target == "head":
                b.head = list(pos)
                if sync_connected and b.parent:
                    parent_b = self.get_bone(b.parent)
                    # Only pull parent's tail if this bone was connected to parent's tail
                    if parent_b is not None and b.connect:
                        parent_b.tail = list(pos)
            elif target == "tail":
                b.tail = list(pos)
                if sync_connected:
                    for child in self.bones:
                        if child.parent == b.name and child.connect:
                            child.head = list(pos)
            else:
                delta = [pos[i] - b.head[i] for i in range(3)]
                b.head = list(pos)
                b.tail = [b.tail[i] + delta[i] for i in range(3)]

        return self.validate()

    def _unique_name(self, base: str) -> str:
        existing = {b.name for b in self.bones}
        if base not in existing:
            return base
        idx = 2
        while f"{base}_{idx}" in existing:
            idx += 1
        return f"{base}_{idx}"

    def add_child_bone(
        self,
        parent_name: str,
        name: str,
        tail_pos: Optional[List[float]] = None,
        head_pos: Optional[List[float]] = None,
        role: str = "appendage",
        side: Optional[str] = None,
        connect: bool = True,
    ) -> BoneNode:
        parent = self.get_bone(parent_name)
        if parent is None:
            raise KeyError(f"Parent bone '{parent_name}' not found.")

        self.push_undo()
        self._mark_modified()
        if not name or not name.strip():
            name = f"{parent_name}_Child"
        final_name = self._unique_name(name.strip())
        h = _vec3(head_pos) if head_pos is not None else list(parent.tail)
        if tail_pos is not None:
            t = _vec3(tail_pos)
        else:
            p_dir = np.array(parent.tail) - np.array(parent.head)
            norm = float(np.linalg.norm(p_dir))
            step = (p_dir / norm * max(0.08, norm * 0.7)) if norm > 1e-4 else np.array([0.0, 0.0, 0.12])
            t = (np.array(h) + step).tolist()
        if _dist(h, t) < 1e-3:
            t = [h[0], h[1], h[2] + 0.08]

        node = BoneNode(
            id=f"bone_{final_name.lower()}",
            name=final_name,
            parent=parent_name,
            head=h,
            tail=t,
            connect=connect if head_pos is None else False,
            deform=True,
            source_type="added",
            role=role,
            side=side or _infer_side(final_name),
        )
        self.bones.append(node)
        return node

    def subdivide_bone(self, bone_name: str, new_mid_name: Optional[str] = None, ratio: float = 0.5) -> BoneNode:
        bone = self.get_bone(bone_name)
        if bone is None:
            raise KeyError(f"Bone '{bone_name}' not found.")

        self.push_undo()
        self._mark_modified()
        ratio = max(0.15, min(0.85, float(ratio)))
        orig_tail = list(bone.tail)
        mid = [bone.head[i] + ratio * (orig_tail[i] - bone.head[i]) for i in range(3)]
        bone.tail = list(mid)

        child_name = self._unique_name(new_mid_name or f"{bone_name}_Sub")
        new_node = BoneNode(
            id=f"bone_{child_name.lower()}",
            name=child_name,
            parent=bone.name,
            head=list(mid),
            tail=orig_tail,
            connect=True,
            deform=bone.deform,
            source_type="added",
            role=bone.role,
            side=bone.side,
            roll_deg=bone.roll_deg,
        )
        # Re-parent former direct children of bone to new_node
        for other in self.bones:
            if other.parent == bone.name:
                other.parent = new_node.name
        self.bones.append(new_node)
        return new_node

    def add_chain(
        self,
        parent_name: str,
        chain_prefix: str = "Tail",
        num_segments: int = 3,
        direction: Tuple[float, float, float] = (0.0, 1.0, -0.15),
        total_length: float = 0.45,
        role: str = "tail",
        side: Optional[str] = None,
    ) -> List[BoneNode]:
        parent = self.get_bone(parent_name)
        if parent is None:
            raise KeyError(f"Parent bone '{parent_name}' not found.")
        num_segments = max(1, min(12, int(num_segments)))
        d = np.array(direction, dtype=np.float64)
        n = float(np.linalg.norm(d))
        if n < 1e-6:
            d = np.array([0.0, 1.0, 0.0])
        else:
            d = d / n
        seg_len = max(0.03, float(total_length)) / num_segments

        self.push_undo()
        self._mark_modified()
        created: List[BoneNode] = []
        curr_parent = parent_name
        curr_head = np.array(parent.tail, dtype=np.float64)

        for idx in range(1, num_segments + 1):
            bname = self._unique_name(f"{chain_prefix}_{idx}")
            next_tail = curr_head + d * seg_len
            node = BoneNode(
                id=f"bone_{bname.lower()}",
                name=bname,
                parent=curr_parent,
                head=curr_head.tolist(),
                tail=next_tail.tolist(),
                connect=(idx > 1 or curr_parent == parent_name),
                deform=True,
                source_type="added",
                role=role,
                side=side or _infer_side(bname),
            )
            self.bones.append(node)
            created.append(node)
            curr_parent = bname
            curr_head = next_tail

        return created

    def remove_bone(self, bone_name: str, mode: str = "single_reparent") -> Dict[str, Any]:
        bone = self.get_bone(bone_name)
        if bone is None:
            raise KeyError(f"Bone '{bone_name}' not found.")
        if bone.parent is None:
            # Allow removal only in single_reparent when there is exactly 1 direct child
            direct_children = [b for b in self.bones if b.parent == bone.name]
            if mode == "branch" or len(direct_children) != 1:
                raise ValueError("Cannot delete root bone unless it has exactly one direct child to promote.")

        self.push_undo()
        self._mark_modified()
        removed_names: List[str] = []

        if mode == "branch":
            to_delete = {bone.name}
            changed = True
            while changed:
                changed = False
                for b in self.bones:
                    if b.parent in to_delete and b.name not in to_delete:
                        to_delete.add(b.name)
                        changed = True
            removed_names = sorted(to_delete)
            self.bones = [b for b in self.bones if b.name not in to_delete]
        else:
            # single_reparent
            new_parent = bone.parent
            direct_children = [b for b in self.bones if b.parent == bone.name]
            if new_parent is None and len(direct_children) == 1:
                direct_children[0].parent = None
                direct_children[0].connect = False
            else:
                for child in direct_children:
                    child.parent = new_parent
                    if new_parent is None:
                        child.connect = False
                    else:
                        child.connect = False
            removed_names = [bone.name]
            self.bones = [b for b in self.bones if b.name != bone.name]

        for rname in removed_names:
            self._check_mecanim_integrity_or_downgrade(rname)

        return self.validate()

    def rename_bone(self, old_name: str, new_name: str) -> Dict[str, Any]:
        bone = self.get_bone(old_name)
        if bone is None:
            raise KeyError(f"Bone '{old_name}' not found.")
        clean = (new_name or "").strip()
        if not clean:
            raise ValueError("New bone name cannot be empty.")
        if clean != old_name and self.get_bone(clean) is not None:
            raise ValueError(f"Bone name '{clean}' already exists.")

        self.push_undo()
        self._mark_modified()
        bone.name = clean
        bone.id = f"bone_{clean.lower()}"
        for child in self.bones:
            if child.parent == old_name:
                child.parent = clean
        self._check_mecanim_integrity_or_downgrade(old_name)
        return self.validate()

    def reparent_bone(self, bone_name: str, new_parent_name: Optional[str]) -> Dict[str, Any]:
        bone = self.get_bone(bone_name)
        if bone is None:
            raise KeyError(f"Bone '{bone_name}' not found.")
        if new_parent_name == bone_name:
            raise ValueError("Bone cannot be parent of itself.")
        if new_parent_name is not None and self.get_bone(new_parent_name) is None:
            raise KeyError(f"New parent '{new_parent_name}' not found.")

        # Cycle check before mutating
        curr = new_parent_name
        visited = {bone_name}
        while curr is not None:
            if curr in visited:
                raise ValueError(f"Reparenting '{bone_name}' to '{new_parent_name}' would create a cycle.")
            visited.add(curr)
            p = self.get_bone(curr)
            curr = p.parent if p is not None else None

        self.push_undo()
        self._mark_modified()
        bone.parent = new_parent_name
        bone.connect = False
        return self.validate()

    def validate(self, mesh=None, sdf_clamper=None) -> Dict[str, Any]:
        errors: List[str] = []
        warnings: List[str] = list(self.warnings)

        if not self.bones:
            errors.append("Skeleton has zero bones.")
            return {
                "valid": False,
                "bone_count": 0,
                "root_count": 0,
                "errors": errors,
                "warnings": warnings,
                "outside_volume_joints": [],
                "zero_length_bones": [],
                "rig_type": self.rig_type,
            }

        names = [b.name for b in self.bones]
        if any(not n for n in names):
            errors.append("Skeleton contains empty bone name.")
        if len(set(names)) != len(names):
            errors.append("Skeleton contains duplicate bone names.")

        name_set = set(names)
        roots = [b.name for b in self.bones if b.parent is None]
        if len(roots) != 1:
            errors.append(f"Skeleton must have exactly 1 root, found {len(roots)} ({roots}).")

        orphans = [b.name for b in self.bones if b.parent is not None and b.parent not in name_set]
        if orphans:
            errors.append(f"Skeleton contains orphan bones with missing parents: {orphans}.")

        # Cycle detection via DFS
        children_map: Dict[Optional[str], List[str]] = {}
        for b in self.bones:
            children_map.setdefault(b.parent, []).append(b.name)

        visited = set()
        stack = set()

        def dfs(node_name: str) -> bool:
            visited.add(node_name)
            stack.add(node_name)
            for ch in children_map.get(node_name, []):
                if ch in stack:
                    return True
                if ch not in visited and dfs(ch):
                    return True
            stack.remove(node_name)
            return False

        has_cycle = False
        for r in roots:
            if r not in visited and dfs(r):
                has_cycle = True
                break
        if not has_cycle and len(visited) < len(self.bones):
            # Disconnected component could contain a cycle
            for b in self.bones:
                if b.name not in visited and dfs(b.name):
                    has_cycle = True
                    break
        if has_cycle:
            errors.append("Skeleton graph contains a cycle.")

        zero_len = [b.name for b in self.bones if _dist(b.head, b.tail) < 1e-4]
        if zero_len:
            errors.append(f"Zero-length bones detected: {zero_len}.")

        if self.rig_type == "humanoid":
            missing_mecanim = sorted(MECANIM_REQUIRED_SET - name_set)
            if missing_mecanim:
                warnings.append(
                    f"Ossa Mecanim mancanti ({missing_mecanim}): il rig verrà esportato come Generic."
                )

        outside_joints: List[str] = []
        if mesh is not None:
            try:
                pts_dict = {f"{b.name}:head": b.head for b in self.bones}
                if sdf_clamper is None:
                    from .sdf_clamping import SDFClamper
                    sdf_clamper = SDFClamper()
                extents = mesh.bounds[1] - mesh.bounds[0]
                height = float(max(extents[2], 1e-4))
                sdf_res = sdf_clamper.clamp_joints(pts_dict, mesh, height)
                for k, val in sdf_res.get("sdf_values", {}).items():
                    if val > 0.0:
                        outside_joints.append(k.split(":")[0])
                if outside_joints:
                    warnings.append(f"Giunti fuori dal volume della mesh: {sorted(set(outside_joints))}")
            except Exception as exc:
                warnings.append(f"SDF check skipped: {exc}")

        return {
            "valid": len(errors) == 0,
            "bone_count": len(self.bones),
            "root_count": len(roots),
            "roots": roots,
            "errors": errors,
            "warnings": warnings,
            "outside_volume_joints": sorted(set(outside_joints)),
            "zero_length_bones": zero_len,
            "rig_type": self.rig_type,
        }

    def to_legacy_joints_dict(self) -> Dict[str, List[float]]:
        return {b.name: list(b.head) for b in self.bones}

    def to_dict(self) -> Dict[str, Any]:
        prov = dict(self.provenance or {})
        prov.setdefault("origin", "edited" if self.joints_origin in ("manuale", "auto+corretto") else "auto")
        prov.setdefault("template", self.template_type)
        prov.setdefault("rig_mode_at_propose", self.rig_type)
        prov.setdefault("source_glb", None)
        return {
            "schema_version": self.schema_version,
            "rig_type": self.rig_type,
            "template_type": self.template_type,
            "joints_origin": self.joints_origin,
            "confidence": round(float(self.confidence), 4),
            "quality_gate_passed": bool(self.quality_gate_passed),
            "fallback_reason": self.fallback_reason,
            "facing_axis": self.facing_axis,
            "coordinate_space": self.coordinate_space,
            "warnings": list(self.warnings),
            "provenance": prov,
            "bones": [b.to_dict() for b in self.bones],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], default_rig_type: str = "humanoid") -> "SkeletonGraph":
        if "bones" in data and isinstance(data["bones"], list):
            bones = [BoneNode.from_dict(b) for b in data["bones"]]
            return cls(
                bones=bones,
                rig_type=str(data.get("rig_type", default_rig_type)),
                template_type=str(data.get("template_type", default_rig_type)),
                joints_origin=str(data.get("joints_origin", "auto")),
                confidence=float(data.get("confidence", 1.0)),
                quality_gate_passed=bool(data.get("quality_gate_passed", True)),
                fallback_reason=data.get("fallback_reason"),
                facing_axis=str(data.get("facing_axis", "-Y")),
                coordinate_space=str(data.get("coordinate_space", "blender_z_up")),
                warnings=list(data.get("warnings", [])),
                schema_version=str(data.get("schema_version", SCHEMA_VERSION)),
                provenance=dict(data.get("provenance") or {}),
            )
        # Legacy v1 {"joints": {name: [x,y,z]}} fallback
        joints_map = data.get("joints", data)
        if isinstance(joints_map, dict):
            return from_humanoid_joints_dict(
                joints_map,
                rig_type=str(data.get("rig_type", default_rig_type)),
                joints_origin=str(data.get("joints_origin", "auto")),
                confidence=float(data.get("confidence", 1.0)),
                quality_gate_passed=bool(data.get("quality_gate_passed", True)),
                fallback_reason=data.get("fallback_reason"),
                facing_axis=str(data.get("facing_axis", "-Y")),
            )
        raise ValueError("Unsupported joints graph JSON structure.")


def from_humanoid_joints_dict(
    joints: Dict[str, Any],
    height: Optional[float] = None,
    bounds: Optional[Any] = None,
    rig_type: str = "humanoid",
    joints_origin: str = "auto",
    confidence: float = 1.0,
    quality_gate_passed: bool = True,
    fallback_reason: Optional[str] = None,
    facing_axis: str = "-Y",
) -> SkeletonGraph:
    """Builds a full 19-bone Mecanim SkeletonGraph from a flat joints dictionary."""
    if height is None:
        if bounds is not None:
            height = float(max(bounds[1][2] - bounds[0][2], 1e-4))
        elif joints:
            zs = [float(v[2]) for v in joints.values()]
            height = max(max(zs) - min(zs), 1.0)
        else:
            height = 1.8

    z_min = float(bounds[0][2]) if bounds is not None else (
        min((float(v[2]) for v in joints.values()), default=0.0) - 0.04 * height
    )
    z_max = float(bounds[1][2]) if bounds is not None else (z_min + height)

    def j(name: str, fallback: List[float]) -> List[float]:
        val = joints.get(name)
        return _vec3(val) if val is not None else list(fallback)

    hips = j("Hips", [0.0, 0.0, z_min + 0.50 * height])
    spine = j("Spine", [0.0, 0.0, z_min + 0.56 * height])
    chest = j("Chest", [0.0, 0.0, z_min + 0.67 * height])
    neck = j("Neck", [0.0, 0.0, z_min + 0.79 * height])
    head = j("Head", [0.0, 0.0, z_min + 0.85 * height])
    head_tail = [head[0], head[1], min(z_max, max(head[2] + 0.06 * height, z_min + 0.98 * height))]

    bones: List[BoneNode] = [
        BoneNode("bone_hips", "Hips", None, hips, spine, False, True, "template", "root", "center"),
        BoneNode("bone_spine", "Spine", "Hips", spine, chest, True, True, "template", "spine", "center"),
        BoneNode("bone_chest", "Chest", "Spine", chest, neck, True, True, "template", "spine", "center"),
        BoneNode("bone_neck", "Neck", "Chest", neck, head, True, True, "template", "neck", "center"),
        BoneNode("bone_head", "Head", "Neck", head, head_tail, True, True, "template", "head", "center"),
    ]

    for side, sign in (("Left", 1.0), ("Right", -1.0)):
        side_low = side.lower()
        sh_head = [chest[0] + sign * 0.04 * height, chest[1], chest[2]]
        ua = j(f"{side}UpperArm", [sign * 0.14 * height, 0.0, z_min + 0.77 * height])
        sh = j(f"{side}Shoulder", [chest[0] + sign * 0.05 * height, ua[1], ua[2]])
        la = j(f"{side}LowerArm", [sign * 0.28 * height, 0.0, z_min + 0.64 * height])
        ha = j(f"{side}Hand", [sign * 0.42 * height, 0.0, z_min + 0.52 * height])
        ha_vec = np.array(ha) - np.array(la)
        ha_dir = (ha_vec / np.linalg.norm(ha_vec) * (0.06 * height)) if np.linalg.norm(ha_vec) > 1e-4 else np.array([sign * 0.06 * height, 0.0, -0.02 * height])
        ha_tail = (np.array(ha) + ha_dir).tolist()

        # Connect clavicle from Chest perimeter to UpperArm head
        sh_start = j(f"{side}Shoulder", sh_head)
        bones.extend([
            BoneNode(f"bone_{side_low}_shoulder", f"{side}Shoulder", "Chest", sh_start, ua, False, True, "template", "clavicle", side_low),
            BoneNode(f"bone_{side_low}_upper_arm", f"{side}UpperArm", f"{side}Shoulder", ua, la, True, True, "template", "upper_arm", side_low),
            BoneNode(f"bone_{side_low}_lower_arm", f"{side}LowerArm", f"{side}UpperArm", la, ha, True, True, "template", "lower_arm", side_low),
            BoneNode(f"bone_{side_low}_hand", f"{side}Hand", f"{side}LowerArm", ha, ha_tail, True, True, "template", "hand", side_low),
        ])

        ul = j(f"{side}UpperLeg", [sign * 0.085 * height, 0.0, hips[2] - 0.01 * height])
        ll = j(f"{side}LowerLeg", [sign * 0.085 * height, 0.0, z_min + 0.27 * height])
        ft = j(f"{side}Foot", [sign * 0.085 * height, 0.0, z_min + 0.06 * height])
        ft_forward_sign = 1.0 if facing_axis == "+Y" else -1.0
        ft_tail = [ft[0], ft[1] + ft_forward_sign * 0.09 * height, max(z_min + 0.005 * height, ft[2] - 0.035 * height)]

        bones.extend([
            BoneNode(f"bone_{side_low}_upper_leg", f"{side}UpperLeg", "Hips", ul, ll, False, True, "template", "upper_leg", side_low),
            BoneNode(f"bone_{side_low}_lower_leg", f"{side}LowerLeg", f"{side}UpperLeg", ll, ft, True, True, "template", "lower_leg", side_low),
            BoneNode(f"bone_{side_low}_foot", f"{side}Foot", f"{side}LowerLeg", ft, ft_tail, True, True, "template", "foot", side_low),
        ])

    # Guard against degenerate zero-length segments on atypical/limbless shapes
    min_seg = max(0.012 * height, 0.005)
    by_n = {b.name: b for b in bones}
    for b in bones:
        if _dist(b.head, b.tail) < min_seg:
            if "Hand" in b.name:
                d_off = [0.04 * min_seg / 0.012 if "Left" in b.name else -0.04 * min_seg / 0.012, 0.0, -min_seg]
            elif "Foot" in b.name:
                d_off = [0.0, 0.06 * min_seg / 0.012 if facing_axis == "+Y" else -0.06 * min_seg / 0.012, -0.4 * min_seg]
            elif "UpperArm" in b.name or "LowerArm" in b.name or "Shoulder" in b.name:
                d_off = [min_seg if "Left" in b.name else -min_seg, 0.0, -0.3 * min_seg]
            elif "Leg" in b.name:
                d_off = [0.0, 0.0, -min_seg]
            else:
                d_off = [0.0, 0.0, min_seg]
            b.tail = [b.head[0] + d_off[0], b.head[1] + d_off[1], b.head[2] + d_off[2]]
            for ch in bones:
                if ch.parent == b.name and ch.connect:
                    ch.head = list(b.tail)
    _ = by_n

    return SkeletonGraph(
        bones=bones,
        rig_type=rig_type,
        template_type="humanoid" if rig_type == "humanoid" else "prop",
        joints_origin=joints_origin,
        confidence=confidence,
        quality_gate_passed=quality_gate_passed,
        fallback_reason=fallback_reason,
        facing_axis=facing_axis,
        coordinate_space="trimesh_working_z_up",
    )


def build_prop_graph(
    bounds: Any,
    joints_origin: str = "auto",
    confidence: float = 1.0,
    fallback_reason: Optional[str] = None,
    facing_axis: str = "-Y",
) -> SkeletonGraph:
    h = float(max(bounds[1][2] - bounds[0][2], 1e-4))
    z0 = float(bounds[0][2])
    cx = float(0.5 * (bounds[0][0] + bounds[1][0]))
    cy = float(0.5 * (bounds[0][1] + bounds[1][1]))
    bones = [
        BoneNode("bone_root", "Root", None, [cx, cy, z0], [cx, cy, z0 + 0.20 * h], False, True, "template", "root", "center"),
        BoneNode("bone_pivot", "Pivot", "Root", [cx, cy, z0 + 0.20 * h], [cx, cy, z0 + 0.75 * h], True, True, "template", "spine", "center"),
    ]
    return SkeletonGraph(
        bones=bones,
        rig_type="prop",
        template_type="prop",
        joints_origin=joints_origin,
        confidence=confidence,
        quality_gate_passed=True,
        fallback_reason=fallback_reason,
        facing_axis=facing_axis,
    )
