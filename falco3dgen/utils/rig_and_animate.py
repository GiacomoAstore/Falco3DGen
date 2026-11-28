"""
Python wrapper around headless Blender for Falco3DGen auto-rigging,
procedural animation baking, and direct Unity (.fbx) + Blender (.blend) export.
"""

import glob
import json
import os
import re
import shutil
import subprocess
from typing import Dict, Optional, Tuple

from falco3dgen.rigging.skeleton_graph import (
    MECANIM_REQUIRED_SET,
    SkeletonGraph,
    from_humanoid_joints_dict,
)

VALID_RIG_TYPES = ("none", "auto", "humanoid", "generic", "manual", "prop", "prop_static", "prop_mechanical")
VALID_ANIMATIONS = (
    "idle",
    "walk",
    "run",
    "jump",
    "crouch",
    "combat",
    "wave",
    "spin",
    "all_standard",
    "none",
)


def find_blender_executable() -> Optional[str]:
    """Locate Blender binary via BLENDER_PATH, PATH, or standard install directories."""
    env_path = os.environ.get("BLENDER_PATH", "").strip()
    if env_path and os.path.isfile(env_path):
        return env_path

    which_path = shutil.which("blender")
    if which_path:
        return which_path

    if os.name == "nt":
        candidates = glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe")
        if candidates:
            candidates.sort(reverse=True)
            return candidates[0]
    else:
        for candidate in ("/opt/blender/blender", "/usr/local/bin/blender", "/usr/bin/blender"):
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate

    return None


def sanitize_model_name(raw_name: Optional[str], fallback: str = "falco3dgen_asset") -> str:
    """Convert a user-provided model name into a safe filesystem folder/file slug."""
    txt = (raw_name or "").strip()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", txt)
    slug = re.sub(r"_+", "_", slug).strip("_-")
    slug = slug[:48].rstrip("_-")
    if not slug or slug in (".", ".."):
        return fallback
    return slug


def resolve_unique_export_dir(exports_dir: str, model_slug: str) -> Tuple[str, str]:
    """Return a non-colliding (model_dir, final_name) under exports_dir using _v2, _v3... suffixes."""
    abs_exp = os.path.abspath(exports_dir)
    candidate_name = model_slug
    candidate_dir = os.path.join(abs_exp, candidate_name)
    if not os.path.exists(candidate_dir):
        return candidate_dir, candidate_name
    version = 2
    while True:
        candidate_name = f"{model_slug}_v{version}"
        candidate_dir = os.path.join(abs_exp, candidate_name)
        if not os.path.exists(candidate_dir):
            return candidate_dir, candidate_name
        version += 1


def _load_extraction_report(input_glb: str) -> Optional[Dict]:
    """
    Read the `<glb>.meta.json` sidecar written at extraction time, or inherit
    `extraction_report` from a sibling export manifest if available.
    Returns None when expired or missing.
    """
    sidecar_path = f"{input_glb}.meta.json"
    if os.path.isfile(sidecar_path):
        try:
            with open(sidecar_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass

    parent_dir = os.path.dirname(os.path.abspath(input_glb))
    if os.path.isdir(parent_dir):
        for fname in sorted(os.listdir(parent_dir)):
            if fname.endswith("_manifest.json"):
                try:
                    with open(os.path.join(parent_dir, fname), "r", encoding="utf-8") as f:
                        mdata = json.load(f)
                    rep = mdata.get("extraction_report") if isinstance(mdata, dict) else None
                    if isinstance(rep, dict):
                        return rep
                except Exception:
                    pass
    return None


def run_rig_and_animate(
    input_glb: str,
    output_dir: str,
    exports_dir: Optional[str] = None,
    prefix: str = "falco3dgen_asset",
    rig_type: str = "auto",
    animation: str = "all_standard",
    joints_data: Optional[Dict] = None,
    timeout: int = 180,
    force_humanoid: Optional[bool] = None,
    anim_params: Optional[Dict] = None,
    rebake_only: bool = False,
    joints_graph: Optional[Dict] = None,
    template_type: Optional[str] = None,
    joints_origin: Optional[str] = None,
    stop_on_editor_required: bool = False,
    use_procedural_fallback: bool = False,
    normalize_bind_pose: bool = False,
    include_fingers: bool = False,
    include_face_rig: bool = False,
    include_toes: bool = False,
    flip_facing: bool = False,
    model_name: Optional[str] = None,
) -> Dict:
    """Run headless Blender to rig, animate, and export GLB / Unity FBX / BLEND."""
    if rig_type not in VALID_RIG_TYPES:
        if force_humanoid is True:
            rig_type = "humanoid"
        elif force_humanoid is False:
            rig_type = "prop"
        else:
            raise ValueError(f"Unsupported rig_type '{rig_type}'. Must be one of {VALID_RIG_TYPES}.")

    if force_humanoid is True and rig_type not in ("humanoid", "generic", "manual", "prop_mechanical"):
        rig_type = "humanoid"
    elif force_humanoid is False and rig_type not in ("generic", "manual", "auto", "prop_mechanical", "prop_static"):
        rig_type = "prop"

    if animation not in VALID_ANIMATIONS:
        raise ValueError(f"Unsupported animation '{animation}'. Must be one of {VALID_ANIMATIONS}.")
    if not os.path.isfile(input_glb):
        raise FileNotFoundError(f"Input GLB does not exist: {input_glb}")

    os.makedirs(output_dir, exist_ok=True)

    # 1. Resolve Joints Graph / AI Morphology & Riggability Router
    morphology_info = {}
    resolved_rig_type = "generic" if rig_type in ("generic", "manual", "prop_mechanical") else ("none" if rig_type == "prop_static" else rig_type)
    resolved_origin = joints_origin or ("manuale" if rig_type == "manual" else "auto")
    resolved_template = template_type or (
        "mechanical_prop" if rig_type == "prop_mechanical"
        else ("none" if rig_type == "prop_static"
              else ("humanoid" if resolved_rig_type == "humanoid" else "prop"))
    )
    asset_track = (
        "prop_mechanical" if (rig_type == "prop_mechanical" or resolved_template == "mechanical_prop")
        else ("prop_static" if rig_type in ("prop", "prop_static", "none")
              else ("humanoid" if resolved_rig_type == "humanoid" else "creature_generic"))
    )
    pose_analysis = {"pose_severity": "not_applicable"}
    confidence = 1.0
    quality_gate_passed = True
    fallback_reason = None
    requires_skeleton_editor = False
    suggested_template = resolved_template
    graph_obj: Optional[SkeletonGraph] = None
    graph_override_info: Optional[Dict[str, Any]] = None
    up_axis_val = "Y"
    orientation_source_val = None
    orientation_warning_val = None
    alternatives_val = []
    facing_confidence_val = None
    facing_source_val = None
    facing_low_confidence_val = False
    facing_warning_val = None
    yaw_correction_deg_val = None
    pitch_correction_deg_val = None
    roll_correction_deg_val = None

    if joints_graph is not None and rig_type not in ("none", "prop_static"):
        graph_obj = SkeletonGraph.from_dict(joints_graph, default_rig_type=resolved_rig_type)
        val_res = graph_obj.validate()
        if not val_res["valid"]:
            raise ValueError(f"Invalid skeleton graph: {'; '.join(val_res['errors'])}")

        prov = dict(graph_obj.provenance or {})
        eff_origin = str(prov.get("origin") or "").strip().lower()
        if eff_origin not in ("auto", "edited"):
            cand_orig = (joints_origin or graph_obj.joints_origin or "auto").strip().lower()
            eff_origin = "edited" if cand_orig in ("manuale", "auto+corretto", "edited") else "auto"

        graph_rig = (graph_obj.rig_type or "").strip().lower()
        graph_tpl = (prov.get("template") or graph_obj.template_type or graph_rig or "").strip().lower()
        bone_names = {b.name for b in graph_obj.bones}
        has_mecanim = MECANIM_REQUIRED_SET.issubset(bone_names)

        conflict_reason = None
        if rig_type == "humanoid":
            if graph_rig != "humanoid" or (graph_tpl and graph_tpl != "humanoid") or not has_mecanim:
                conflict_reason = (
                    f"Conflitto tra rig_type esplicito 'humanoid' e grafo scheletro "
                    f"(rig_type='{graph_rig}', template='{graph_tpl or graph_rig}', ossa={len(graph_obj.bones)})."
                )
        elif rig_type == "prop":
            if graph_rig != "prop" or (graph_tpl and graph_tpl != "prop"):
                conflict_reason = (
                    f"Conflitto tra rig_type esplicito 'prop' e grafo scheletro "
                    f"(rig_type='{graph_rig}', template='{graph_tpl or graph_rig}')."
                )
        elif rig_type == "prop_mechanical":
            if graph_tpl != "mechanical_prop":
                conflict_reason = (
                    f"Conflitto tra rig_type esplicito 'prop_mechanical' e grafo scheletro "
                    f"(template='{graph_tpl or graph_rig}')."
                )
        elif rig_type in ("generic", "manual"):
            req_tpl = (template_type or "").strip().lower()
            if graph_rig == "prop" or (req_tpl and req_tpl != "auto" and graph_tpl and req_tpl != graph_tpl):
                conflict_reason = (
                    f"Conflitto tra rig_type='{rig_type}' (template='{req_tpl or 'generic'}') e grafo scheletro "
                    f"(rig_type='{graph_rig}', template='{graph_tpl}')."
                )

        if conflict_reason:
            if eff_origin != "edited":
                raise ValueError(
                    f"{conflict_reason} Il grafo ha provenance.origin='{eff_origin}': rigenerare/progettare uno scheletro compatibile invece di applicare uno stato stale."
                )
            graph_override_info = {
                "applied": True,
                "origin": eff_origin,
                "requested_rig_type": rig_type,
                "requested_template_type": template_type,
                "effective_rig_type": graph_rig,
                "effective_template": graph_obj.template_type,
                "reason": f"{conflict_reason} Prevale il grafo modificato manualmente dall'utente.",
            }

        resolved_rig_type = graph_obj.rig_type
        if resolved_rig_type == "humanoid":
            if not has_mecanim:
                resolved_rig_type = "generic"
                graph_obj.rig_type = "generic"
                fallback_reason = "Ossa Mecanim mancanti: esportato come scheletro Generic."
                quality_gate_passed = False
        resolved_origin = joints_origin or graph_obj.joints_origin or "manuale"
        resolved_template = graph_obj.template_type or template_type
        if not conflict_reason and template_type and template_type not in ("auto", ""):
            resolved_template = template_type
        if resolved_template == "mechanical_prop" or (not conflict_reason and rig_type == "prop_mechanical"):
            asset_track = "prop_mechanical"
        elif resolved_rig_type == "prop":
            asset_track = "prop_static"
        elif resolved_rig_type == "humanoid":
            asset_track = "humanoid"
        else:
            asset_track = "creature_generic"
        confidence = float(graph_obj.confidence)
        if graph_obj.fallback_reason:
            fallback_reason = graph_obj.fallback_reason
        if graph_override_info:
            quality_gate_passed = bool(graph_obj.quality_gate_passed and resolved_rig_type == "humanoid")
            ov_msg = graph_override_info["reason"]
            fallback_reason = f"{fallback_reason}; {ov_msg}" if fallback_reason else ov_msg
        morphology_info = {
            "branch": "manual_graph",
            "policy": f"user_graph_{resolved_rig_type}",
            "reason": fallback_reason or f"Grafo giunti fornito ({resolved_origin}, {len(graph_obj.bones)} ossa).",
            "can_rig": resolved_rig_type != "prop",
            "suggested_template": resolved_template,
            "asset_track": asset_track,
            "quality_gate_passed": quality_gate_passed,
            "requires_skeleton_editor": False,
        }
        if graph_override_info:
            morphology_info["graph_override"] = graph_override_info
            morphology_info["forced_override"] = True
    elif rig_type in ("none", "prop_static"):
        resolved_rig_type = "none"
        resolved_template = "none"
        asset_track = "prop_static"
        animation = "none"
        quality_gate_passed = True
        requires_skeleton_editor = False
        graph_obj = None
        morphology_info = {
            "branch": "static",
            "policy": "no_skeleton_static",
            "reason": "Esportazione mesh statica ad alta fedeltà senza scheletro né animazione.",
            "can_rig": False,
            "suggested_template": "none",
            "asset_track": "prop_static",
            "quality_gate_passed": True,
            "requires_skeleton_editor": False,
        }
    elif rig_type == "humanoid":
        resolved_rig_type = "humanoid"
        resolved_template = "humanoid"
        quality_gate_passed = True
        fallback_reason = None
        auto_warnings = []
        auto_pinned = []
        auto_recommended = "humanoid"
        try:
            from falco3dgen.rigging import estimate_humanoid_joints
            engine_res = estimate_humanoid_joints(input_glb)
            if joints_data is None:
                joints_data = engine_res.get("joints")
            riggability = engine_res.get("riggability", {})
            up_axis_val = engine_res.get("up_axis") or up_axis_val
            orientation_source_val = engine_res.get("orientation_source")
            orientation_warning_val = engine_res.get("orientation_warning")
            alternatives_val = list(riggability.get("alternatives", engine_res.get("alternatives", [])) or [])
            facing_confidence_val = engine_res.get("facing_confidence")
            facing_source_val = engine_res.get("facing_source")
            facing_low_confidence_val = bool(engine_res.get("facing_low_confidence", False))
            facing_warning_val = engine_res.get("facing_warning")
            yaw_correction_deg_val = engine_res.get("yaw_correction_deg")
            pitch_correction_deg_val = engine_res.get("pitch_correction_deg")
            roll_correction_deg_val = engine_res.get("roll_correction_deg")
            pose_analysis = riggability.get("pose_analysis", pose_analysis)
            auto_qgate = bool(riggability.get("quality_gate_passed", True))
            auto_req_ed = bool(riggability.get("requires_skeleton_editor", False))
            auto_warnings = list(riggability.get("warnings", []))
            if orientation_warning_val and orientation_warning_val not in auto_warnings:
                auto_warnings.append(orientation_warning_val)
            if facing_warning_val and facing_warning_val not in auto_warnings:
                auto_warnings.append(facing_warning_val)
            auto_fallback = riggability.get("fallback_reason")
            auto_pinned = list(riggability.get("pinned_limbs", []))
            auto_recommended = riggability.get("resolved_rig_type", "humanoid")
            confidence = float(engine_res.get("confidence", riggability.get("confidence", 0.85)))
            quality_gate_passed = auto_qgate
            requires_skeleton_editor = auto_req_ed
            if not auto_qgate:
                fallback_reason = (
                    f"Rig Umanoide forzato su posa/geometria non idonea: "
                    f"{auto_fallback or 'verifica scheletro richiesta'}"
                )
            cand_graph = engine_res.get("joints_graph")
            cand_names = {b.get("name") for b in (cand_graph or {}).get("bones", [])}
            if cand_graph and MECANIM_REQUIRED_SET.issubset(cand_names):
                graph_obj = SkeletonGraph.from_dict(cand_graph, default_rig_type="humanoid")
                graph_obj.rig_type = "humanoid"
                graph_obj.template_type = "humanoid"
                graph_obj.quality_gate_passed = quality_gate_passed
                graph_obj.fallback_reason = fallback_reason
                graph_obj.joints_origin = resolved_origin
            elif joints_data:
                graph_obj = from_humanoid_joints_dict(
                    joints_data,
                    height=float(engine_res.get("height", 1.8) or 1.8),
                    bounds=engine_res.get("bounds"),
                    rig_type="humanoid",
                    joints_origin=resolved_origin,
                    confidence=confidence,
                    quality_gate_passed=quality_gate_passed,
                    fallback_reason=fallback_reason,
                    facing_axis=engine_res.get("facing_axis", "-Y"),
                )
                graph_obj.coordinate_space = (
                    "blender_z_up" if engine_res.get("rotated_y_to_z") else "trimesh_unrotated"
                )
        except Exception as exc:
            print(f"[Rig & Animate] Joint estimation note: {exc}")
        morphology_info = {
            "branch": "forced_humanoid",
            "policy": "user_override_humanoid",
            "forced_override": True,
            "auto_recommended_rig_type": auto_recommended,
            "pinned_limbs": auto_pinned,
            "auto_warnings": auto_warnings,
            "reason": fallback_reason or "Modalità Umanoide selezionata dall'utente: scheletro Mecanim (19 ossa + eventuali extra).",
            "can_rig": True,
            "suggested_template": "humanoid",
            "asset_track": "humanoid",
            "pose_analysis": pose_analysis,
            "quality_gate_passed": quality_gate_passed,
            "requires_skeleton_editor": requires_skeleton_editor,
        }
    elif rig_type == "prop":
        resolved_rig_type = "prop"
        resolved_template = "prop"
        asset_track = "prop_static"
        quality_gate_passed = True
        morphology_info = {
            "branch": "c",
            "policy": "user_override_prop",
            "reason": "Modalità Prop selezionata: oggetto rigido con solo Root/Pivot senza deformazione.",
            "can_rig": False,
            "suggested_template": "prop",
            "asset_track": "prop_static",
            "quality_gate_passed": True,
            "requires_skeleton_editor": False,
        }
    elif rig_type in ("generic", "manual", "prop_mechanical"):
        resolved_rig_type = "generic"
        resolved_template = "mechanical_prop" if rig_type == "prop_mechanical" else (template_type or "auto")
        if joints_data and rig_type != "prop_mechanical":
            graph_obj = SkeletonGraph.from_dict({"joints": joints_data}, default_rig_type="generic")
            graph_obj.rig_type = "generic"
            graph_obj.template_type = resolved_template
            graph_obj.joints_origin = resolved_origin
        else:
            # Auto-propose appropriate morphological template graph from mesh before launching Blender
            try:
                from falco3dgen.rigging import propose_skeleton_for_mesh
                prop_res = propose_skeleton_for_mesh(input_glb, template_type=resolved_template)
                confidence = float(prop_res.get("confidence", 0.75))
                suggested_template = prop_res.get("suggested_template", "generic_tree")
                resolved_template = prop_res.get("template_type", suggested_template)
                if prop_res.get("joints_graph"):
                    graph_obj = SkeletonGraph.from_dict(prop_res["joints_graph"], default_rig_type="generic")
                    graph_obj.rig_type = "generic"
                    graph_obj.template_type = resolved_template
                    graph_obj.joints_origin = resolved_origin
            except Exception as exc:
                print(f"[Rig & Animate] Generic template estimation note: {exc}")
        asset_track = "prop_mechanical" if resolved_template == "mechanical_prop" else "creature_generic"
        morphology_info = {
            "branch": "manual_generic",
            "policy": f"user_{rig_type}",
            "reason": f"Scheletro Generic ({resolved_template}) abilitato per creatura/modello custom.",
            "can_rig": True,
            "suggested_template": resolved_template,
            "asset_track": asset_track,
            "quality_gate_passed": True,
            "requires_skeleton_editor": False,
        }
    elif rig_type == "auto":
        try:
            from falco3dgen.rigging import estimate_humanoid_joints, propose_skeleton_for_mesh
            engine_res = estimate_humanoid_joints(input_glb)
            riggability = engine_res.get("riggability", {})
            up_axis_val = engine_res.get("up_axis") or up_axis_val
            orientation_source_val = engine_res.get("orientation_source")
            orientation_warning_val = engine_res.get("orientation_warning")
            alternatives_val = list(riggability.get("alternatives", engine_res.get("alternatives", [])) or [])
            facing_confidence_val = engine_res.get("facing_confidence")
            facing_source_val = engine_res.get("facing_source")
            facing_low_confidence_val = bool(engine_res.get("facing_low_confidence", False))
            facing_warning_val = engine_res.get("facing_warning")
            yaw_correction_deg_val = engine_res.get("yaw_correction_deg")
            pitch_correction_deg_val = engine_res.get("pitch_correction_deg")
            roll_correction_deg_val = engine_res.get("roll_correction_deg")
            can_rig = bool(riggability.get("can_rig", False))
            branch = riggability.get("branch", "c")
            suggested_template = riggability.get("suggested_template", "prop")
            resolved_rig_type = riggability.get(
                "resolved_rig_type",
                "humanoid" if (can_rig and branch in ("a", "b")) else "prop",
            )
            asset_track = riggability.get(
                "asset_track",
                "humanoid" if resolved_rig_type == "humanoid" else ("prop_static" if resolved_rig_type == "prop" else "creature_generic"),
            )
            pose_analysis = riggability.get("pose_analysis", {"pose_severity": "not_applicable"})
            quality_gate_passed = bool(riggability.get("quality_gate_passed", True))
            fallback_reason = riggability.get("fallback_reason")
            requires_skeleton_editor = bool(riggability.get("requires_skeleton_editor", False))
            confidence = float(engine_res.get("confidence", riggability.get("confidence", 0.8)))
            resolved_template = suggested_template

            morphology_info = {
                "branch": branch,
                "policy": riggability.get("policy", ""),
                "reason": riggability.get("reason", ""),
                "can_rig": can_rig,
                "pinned_limbs": riggability.get("pinned_limbs", []),
                "auto_warnings": list(riggability.get("warnings", [])),
                "alternatives": alternatives_val,
                "num_primary_limbs": riggability.get("num_primary_limbs", 0),
                "suggested_template": suggested_template,
                "asset_track": asset_track,
                "pose_analysis": pose_analysis,
                "quality_gate_passed": quality_gate_passed,
                "requires_skeleton_editor": requires_skeleton_editor,
            }
            if orientation_warning_val and orientation_warning_val not in morphology_info["auto_warnings"]:
                morphology_info["auto_warnings"].append(orientation_warning_val)
            if facing_warning_val and facing_warning_val not in morphology_info["auto_warnings"]:
                morphology_info["auto_warnings"].append(facing_warning_val)

            if resolved_rig_type == "generic" and suggested_template != "humanoid":
                prop_res = propose_skeleton_for_mesh(input_glb, template_type=suggested_template)
                if prop_res.get("joints_graph"):
                    graph_obj = SkeletonGraph.from_dict(prop_res["joints_graph"], default_rig_type="generic")
                    graph_obj.confidence = confidence
                    graph_obj.fallback_reason = fallback_reason
            elif engine_res.get("joints_graph"):
                graph_obj = SkeletonGraph.from_dict(engine_res["joints_graph"], default_rig_type=resolved_rig_type)
            if joints_data is None and resolved_rig_type == "humanoid":
                joints_data = engine_res.get("joints")
        except Exception as exc:
            print(f"[Rig & Animate] Auto-detection note: {exc}. Defaulting to humanoid.")
            resolved_rig_type = "humanoid"
            resolved_template = "humanoid"
            asset_track = "humanoid"
            quality_gate_passed = False
            fallback_reason = f"Fallback auto-detection: {exc}"

    if stop_on_editor_required and rig_type == "auto" and requires_skeleton_editor:
        return {
            "requires_skeleton_editor": True,
            "rig_type": rig_type,
            "resolved_rig_type": resolved_rig_type,
            "template_type": resolved_template,
            "suggested_template": suggested_template,
            "joints_origin": resolved_origin,
            "confidence": round(confidence, 4),
            "quality_gate_passed": quality_gate_passed,
            "fallback_reason": fallback_reason or morphology_info.get("reason"),
            "alternatives": alternatives_val,
            "up_axis": up_axis_val,
            "orientation_source": orientation_source_val,
            "orientation_warning": orientation_warning_val,
            "facing_confidence": facing_confidence_val,
            "facing_source": facing_source_val,
            "facing_low_confidence": facing_low_confidence_val,
            "facing_warning": facing_warning_val,
            "joints_graph": graph_obj.to_dict() if graph_obj is not None else None,
            "morphology_detection": morphology_info,
            "manifest_data": {
                "rig_type": rig_type,
                "resolved_rig_type": resolved_rig_type,
                "template_type": resolved_template,
                "joints_origin": resolved_origin,
                "confidence": round(confidence, 4),
                "quality_gate_passed": quality_gate_passed,
                "fallback_reason": fallback_reason or morphology_info.get("reason"),
                "requires_skeleton_editor": True,
                "suggested_template": suggested_template,
                "alternatives": alternatives_val,
                "up_axis": up_axis_val,
                "orientation_source": orientation_source_val,
                "orientation_warning": orientation_warning_val,
                "facing_confidence": facing_confidence_val,
                "facing_source": facing_source_val,
                "facing_low_confidence": facing_low_confidence_val,
                "facing_warning": facing_warning_val,
                "morphology_detection": morphology_info,
            },
        }

    blender_bin = find_blender_executable()
    if not blender_bin:
        raise FileNotFoundError(
            "Blender executable not found. Install Blender or set BLENDER_PATH environment variable."
        )

    pipeline_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_rig_pipeline.py")
    if not os.path.isfile(pipeline_script):
        raise FileNotFoundError(f"Missing Blender pipeline script: {pipeline_script}")

    if graph_obj is None and joints_data and resolved_rig_type in ("humanoid", "generic"):
        graph_obj = from_humanoid_joints_dict(
            joints_data,
            rig_type=resolved_rig_type,
            joints_origin=resolved_origin,
            confidence=confidence,
            quality_gate_passed=quality_gate_passed,
            fallback_reason=fallback_reason,
        )

    joints_file = None
    if resolved_rig_type in ("humanoid", "generic"):
        payload_out = None
        if graph_obj is not None:
            payload_out = graph_obj.to_dict()
            if joints_data:
                payload_out["joints"] = joints_data
        elif joints_data:
            payload_out = {"joints": joints_data}

        if payload_out is not None:
            joints_file = os.path.join(output_dir, f"{prefix}_joints.json")
            try:
                with open(joints_file, "w", encoding="utf-8") as jf:
                    json.dump(payload_out, jf, indent=2)
            except Exception:
                joints_file = None

    blender_rig_type = "generic" if resolved_rig_type in ("generic", "manual") else resolved_rig_type
    cmd = [
        blender_bin,
        "--background",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        pipeline_script,
        "--",
        "--input_glb",
        os.path.abspath(input_glb),
        "--output_dir",
        os.path.abspath(output_dir),
        "--prefix",
        prefix,
        "--rig_type",
        blender_rig_type,
        "--animation",
        animation,
    ]
    if joints_file and os.path.isfile(joints_file):
        cmd.extend(["--joints_json", os.path.abspath(joints_file)])
    if resolved_template:
        cmd.extend(["--template_type", str(resolved_template)])
    if normalize_bind_pose:
        cmd.append("--normalize_bind_pose")
    if include_fingers:
        cmd.append("--include_fingers")
    if include_face_rig:
        cmd.append("--include_face_rig")
    if include_toes:
        cmd.append("--include_toes")
    if use_procedural_fallback:
        cmd.append("--use_procedural_fallback")
    if flip_facing:
        cmd.append("--flip_facing")
    # Phase G2a-2: pass yaw & pitch correction from engine to Blender
    if yaw_correction_deg_val is not None and abs(float(yaw_correction_deg_val)) >= 2.0:
        cmd.extend(["--yaw_correction_deg", str(float(yaw_correction_deg_val))])
    if pitch_correction_deg_val is not None and abs(float(pitch_correction_deg_val)) >= 2.0:
        cmd.extend(["--pitch_correction_deg", str(float(pitch_correction_deg_val))])
    # Phase G2a-3: pass coronal roll correction from engine to Blender
    if roll_correction_deg_val is not None and abs(float(roll_correction_deg_val)) >= 2.0:
        cmd.extend(["--roll_correction_deg", str(float(roll_correction_deg_val))])
    if anim_params:
        for p_name in ("anim_speed", "torso_dynamics", "hip_bounce", "head_stabilization", "arm_amplitude"):
            if p_name in anim_params and anim_params[p_name] is not None:
                cmd.extend([f"--{p_name}", str(float(anim_params[p_name]))])
    if rebake_only:
        cmd.append("--rebake_only")

    effective_timeout = max(int(timeout), 420 if animation == "all_standard" else int(timeout))
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=effective_timeout,
    )
    if proc.returncode != 0:
        stderr_tail = (proc.stderr or "")[-1500:]
        stdout_tail = (proc.stdout or "")[-1500:]
        raise RuntimeError(
            f"Blender rigging failed (exit code {proc.returncode}).\n"
            f"STDOUT:\n{stdout_tail}\nSTDERR:\n{stderr_tail}"
        )

    expected_files = {
        "animated_glb": os.path.abspath(os.path.join(output_dir, f"{prefix}_animated.glb")),
        "unity_fbx": os.path.abspath(os.path.join(output_dir, f"{prefix}_unity.fbx")),
        "blender_blend": os.path.abspath(os.path.join(output_dir, f"{prefix}_blender.blend")),
        "manifest": os.path.abspath(os.path.join(output_dir, f"{prefix}_manifest.json")),
    }
    for key, fpath in expected_files.items():
        if not os.path.isfile(fpath) or os.path.getsize(fpath) == 0:
            raise RuntimeError(f"Expected Blender export '{key}' missing or empty: {fpath}")

    manifest_data = {}
    try:
        with open(expected_files["manifest"], "r", encoding="utf-8") as f:
            manifest_data = json.load(f)
    except Exception:
        pass

    manifest_data["morphology_detection"] = morphology_info
    manifest_data["rig_type"] = rig_type
    manifest_data["resolved_rig_type"] = resolved_rig_type
    manifest_data["asset_track"] = asset_track
    manifest_data["pose_analysis"] = pose_analysis
    manifest_data["template_type"] = resolved_template
    manifest_data["suggested_template"] = suggested_template
    manifest_data["joints_origin"] = resolved_origin
    manifest_data["confidence"] = round(confidence, 4)
    rig_integrity = manifest_data.get("rig_integrity")
    if isinstance(rig_integrity, dict) and rig_integrity.get("passed") is False:
        quality_gate_passed = False
        err_list = ", ".join(rig_integrity.get("errors", [])) or "deformazione anomala"
        int_msg = f"Controllo integrità rig fallito ({err_list})"
        fallback_reason = f"{fallback_reason}; {int_msg}" if fallback_reason else int_msg
    manifest_data["quality_gate_passed"] = bool(quality_gate_passed)
    manifest_data["fallback_reason"] = fallback_reason
    manifest_data["requires_skeleton_editor"] = bool(requires_skeleton_editor)
    manifest_data["alternatives"] = alternatives_val
    if graph_override_info:
        manifest_data["graph_override"] = graph_override_info
    manifest_data.setdefault("rig_engine", "none" if resolved_rig_type == "none" else ("prop" if resolved_rig_type == "prop" else "v2"))
    manifest_data.setdefault("rig_engine_fallback_reason", None)
    if facing_confidence_val is not None and "facing_confidence" not in manifest_data:
        manifest_data["facing_confidence"] = facing_confidence_val
    if facing_source_val is not None and "facing_source" not in manifest_data:
        manifest_data["facing_source"] = facing_source_val
    if "facing_low_confidence" not in manifest_data:
        manifest_data["facing_low_confidence"] = facing_low_confidence_val
    if "facing_warning" not in manifest_data:
        manifest_data["facing_warning"] = facing_warning_val
    # Phase G2a-2: yaw & pitch normalization fields in manifest
    if yaw_correction_deg_val is not None:
        manifest_data.setdefault("yaw_deg", -float(yaw_correction_deg_val))
        manifest_data.setdefault("yaw_correction_deg", float(yaw_correction_deg_val))
    if pitch_correction_deg_val is not None:
        manifest_data.setdefault("pitch_deg", float(pitch_correction_deg_val))
        manifest_data.setdefault("pitch_correction_deg", float(pitch_correction_deg_val))
    # Phase G2a-3: coronal roll normalization fields in manifest
    if roll_correction_deg_val is not None:
        manifest_data.setdefault("roll_deg", float(roll_correction_deg_val))
        manifest_data.setdefault("roll_correction_deg", float(roll_correction_deg_val))

    ext_report = _load_extraction_report(input_glb)
    if isinstance(ext_report, dict):
        manifest_data["up_axis"] = ext_report.get("up_axis") or up_axis_val
        if orientation_source_val is None:
            orientation_source_val = "pipeline_meta" if ext_report.get("up_axis") else "gltf_spec"
    else:
        manifest_data["up_axis"] = up_axis_val
        if orientation_source_val is None:
            orientation_source_val = "gltf_spec"
    manifest_data["orientation_source"] = orientation_source_val
    manifest_data["orientation_warning"] = orientation_warning_val

    visible_warnings = list(manifest_data.get("warnings") or [])
    if manifest_data.get("rig_engine") == "legacy_bbox":
        msg = manifest_data.get("rig_engine_fallback_reason") or "Ripiego sul rigger legacy_bbox."
        if msg not in visible_warnings:
            visible_warnings.append(msg)
    if orientation_warning_val and orientation_warning_val not in visible_warnings:
        visible_warnings.append(orientation_warning_val)
    if manifest_data.get("facing_warning") and manifest_data["facing_warning"] not in visible_warnings:
        visible_warnings.append(manifest_data["facing_warning"])
    if graph_override_info and graph_override_info.get("reason") not in visible_warnings:
        visible_warnings.append(graph_override_info["reason"])
    manifest_data["warnings"] = visible_warnings
    if visible_warnings and isinstance(manifest_data.get("morphology_detection"), dict):
        aw_list = list(manifest_data["morphology_detection"].get("auto_warnings") or [])
        for w in visible_warnings:
            if w not in aw_list:
                aw_list.append(w)
        manifest_data["morphology_detection"]["auto_warnings"] = aw_list
    if "extra_bones" not in manifest_data:
        bones_m = manifest_data.get("bones") or []
        manifest_data["extra_bones"] = [bn for bn in bones_m if bn not in MECANIM_REQUIRED_SET] if resolved_rig_type == "humanoid" else []

    ext_report = _load_extraction_report(input_glb)
    if isinstance(ext_report, dict):
        manifest_data["extraction_report"] = ext_report
        manifest_data["baker_tier"] = ext_report.get("baker_tier")
        manifest_data["degraded"] = bool(ext_report.get("degraded", False))
        manifest_data["texture_size_requested"] = ext_report.get("texture_size_requested")
        manifest_data["texture_size_used"] = ext_report.get("texture_size_used")
        manifest_data["normal_source"] = ext_report.get("normal_source")
        manifest_data["ao_source"] = ext_report.get("ao_source")
        manifest_data["baker_fallback_reason"] = ext_report.get("fallback_reason")
        if manifest_data.get("fallback_reason") is None and ext_report.get("fallback_reason"):
            manifest_data["fallback_reason"] = ext_report.get("fallback_reason")
        manifest_data["quality_gate"] = ext_report.get("quality_gate")
    else:
        manifest_data["extraction_report"] = "unavailable"
        manifest_data["extraction_report_reason"] = "sidecar .meta.json scaduto o non trovato"
        manifest_data["baker_tier"] = "unavailable"
        manifest_data["degraded"] = None
        manifest_data["texture_size_requested"] = None
        manifest_data["texture_size_used"] = None
        manifest_data["normal_source"] = "unavailable"
        manifest_data["ao_source"] = "unavailable"
        manifest_data["baker_fallback_reason"] = "sidecar .meta.json scaduto o non trovato"

    # Persist enriched metadata back into the manifest file on disk before copying
    try:
        with open(expected_files["manifest"], "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2)
    except Exception:
        pass

    result_paths = dict(expected_files)
    if exports_dir:
        os.makedirs(exports_dir, exist_ok=True)
        abs_out = os.path.abspath(output_dir)
        abs_exp = os.path.abspath(exports_dir)
        if abs_out != abs_exp:
            if model_name is not None and str(model_name).strip():
                base_slug = sanitize_model_name(model_name, fallback="")
                if not base_slug:
                    raise ValueError("Nome modello non valido: usa lettere o numeri.")
            else:
                base_slug = sanitize_model_name(prefix, fallback="falco3dgen_asset")

            model_dir, final_model_name = resolve_unique_export_dir(abs_exp, base_slug)
            unity_dir = os.path.join(model_dir, "unity")
            blender_dir = os.path.join(model_dir, "blender")
            os.makedirs(unity_dir, exist_ok=True)
            os.makedirs(blender_dir, exist_ok=True)

            manifest_data["model_name"] = final_model_name
            manifest_data["export_folder"] = final_model_name
            manifest_data["export_layout"] = "model_split_unity_blender"
            try:
                with open(expected_files["manifest"], "w", encoding="utf-8") as f:
                    json.dump(manifest_data, f, indent=2)
            except Exception:
                pass

            dst_fbx = os.path.join(unity_dir, f"{final_model_name}_unity.fbx")
            dst_unity_manifest = os.path.join(unity_dir, f"{final_model_name}_manifest.json")
            shutil.copy2(expected_files["unity_fbx"], dst_fbx)
            shutil.copy2(expected_files["manifest"], dst_unity_manifest)

            dst_blend = os.path.join(blender_dir, f"{final_model_name}_blender.blend")
            dst_glb = os.path.join(blender_dir, f"{final_model_name}_animated.glb")
            dst_blender_manifest = os.path.join(blender_dir, f"{final_model_name}_manifest.json")
            shutil.copy2(expected_files["blender_blend"], dst_blend)
            shutil.copy2(expected_files["animated_glb"], dst_glb)
            shutil.copy2(expected_files["manifest"], dst_blender_manifest)

            result_paths["unity_fbx"] = dst_fbx
            result_paths["blender_blend"] = dst_blend
            result_paths["animated_glb"] = dst_glb
            result_paths["manifest"] = dst_unity_manifest
            result_paths["unity_dir"] = unity_dir
            result_paths["blender_dir"] = blender_dir
            result_paths["model_dir"] = model_dir
            result_paths["model_name"] = final_model_name

            src_tex_dir = os.path.join(abs_out, "textures_png")
            if os.path.isdir(src_tex_dir):
                dst_u_tex_dir = os.path.join(unity_dir, f"{final_model_name}_textures")
                dst_b_tex_dir = os.path.join(blender_dir, f"{final_model_name}_textures")
                shutil.copytree(src_tex_dir, dst_u_tex_dir, dirs_exist_ok=True)
                shutil.copytree(src_tex_dir, dst_b_tex_dir, dirs_exist_ok=True)
                result_paths["textures_dir"] = dst_u_tex_dir

    result_paths["manifest_data"] = manifest_data
    result_paths["rig_integrity"] = manifest_data.get("rig_integrity")
    result_paths["transform_meta"] = manifest_data.get("transform_meta")
    result_paths["requires_skeleton_editor"] = False
    result_paths["joints_graph"] = graph_obj.to_dict() if graph_obj is not None else None
    return result_paths
