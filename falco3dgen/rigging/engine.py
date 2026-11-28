import time
import os
import psutil
import trimesh
import numpy as np
from typing import Dict, Any, Union
from .config import RiggingV2Config
from .curve_skeleton import CurveSkeletonExtractor
from .extremity_classifier import ExtremityClassifier
from .joint_estimator import JointEstimator
from .sdf_clamping import SDFClamper
from .riggability_checker import RiggabilityChecker
from .skeleton_graph import SkeletonGraph, build_prop_graph, from_humanoid_joints_dict

class RiggingEngineV2:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()
        self.skeleton_extractor = CurveSkeletonExtractor(self.config)
        self.classifier = ExtremityClassifier(self.config)
        self.estimator = JointEstimator(self.config)
        self.clamper = SDFClamper(self.config)
        self.checker = RiggabilityChecker(self.config)

    def process_mesh(self, mesh_or_path: Union[str, trimesh.Trimesh]) -> Dict[str, Any]:
        """
        Executes Phase 2a pipeline on input mesh:
        1. Volumetric Curve Skeleton Extraction
        2. Extremity Role Classification
        3. Humanoid Joint Estimation with continuous sub-voxel refinement
        4. SDF Clamping (guaranteeing SDF <= -delta, with sanity metrics)
        5. Riggability Check (Branch a, b, c, or ambiguous)
        """
        t0 = time.perf_counter()
        process = psutil.Process(os.getpid())
        mem_start = process.memory_info().rss / (1024 * 1024)

        is_gltf_file = False
        up_axis_meta = None
        if isinstance(mesh_or_path, str):
            is_gltf_file = mesh_or_path.lower().endswith((".glb", ".gltf"))
            if is_gltf_file:
                meta_path = f"{mesh_or_path}.meta.json"
                if os.path.isfile(meta_path):
                    try:
                        import json as _json
                        with open(meta_path, "r", encoding="utf-8") as mf:
                            _meta = _json.load(mf)
                        if isinstance(_meta, dict) and _meta.get("up_axis"):
                            up_axis_meta = str(_meta["up_axis"])
                    except Exception:
                        pass
            loaded = trimesh.load(mesh_or_path)
            if isinstance(loaded, trimesh.Scene):
                try:
                    mesh = loaded.to_mesh()
                except Exception:
                    mesh = trimesh.util.concatenate([g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)])
            else:
                mesh = loaded
        else:
            mesh = mesh_or_path

        # 1. Geodesic volumetric curve skeleton (explicit metadata for pipeline GLBs,
        #    glTF Y-up + narrow Z-up guard for external GLBs, legacy heuristic for raw Trimesh)
        skeleton_data = self.skeleton_extractor.extract(
            mesh,
            is_gltf_file=is_gltf_file,
            up_axis_meta=up_axis_meta,
        )
        if isinstance(mesh_or_path, str):
            skeleton_data["filename"] = os.path.basename(mesh_or_path)
        
        # 2. Extremity classification
        classification = self.classifier.classify(skeleton_data)
        
        # 3. Joint estimation with sub-voxel orthogonal refinement
        raw_joints_data = self.estimator.estimate(skeleton_data, classification)
        
        # 4. SDF Clamping inside volume
        clamped_data = self.clamper.clamp_joints(
            raw_joints_data["joints"], skeleton_data["mesh_work"], skeleton_data["height"]
        )
        clamped_data["confidences"] = dict(raw_joints_data.get("confidences", {}))

        # 5. Riggability check (branch a, b, c, or ambiguous)
        riggability = self.checker.check(classification, clamped_data, skeleton_data)

        # 6. Pinned limb mask and low confidence assignment
        pinned_limbs = riggability.get("pinned_limbs", [])
        pinned_mask = {}
        confidences = dict(raw_joints_data["confidences"])
        for k in clamped_data["joints"]:
            is_pinned = False
            for pl in pinned_limbs:
                prefix = "Left" if pl.startswith("left") else "Right"
                part = "Arm" if "arm" in pl else "Leg"
                if k.startswith(prefix) and (part in k or "Shoulder" in k or "Foot" in k or "Hand" in k):
                    is_pinned = True
                    break
            pinned_mask[k] = 0 if is_pinned else 1
            if is_pinned:
                confidences[k] = 0.30

        suggested_template = riggability.get("suggested_template", "humanoid")
        resolved_rig_type = riggability.get("resolved_rig_type", "humanoid" if riggability.get("can_rig") else "prop")
        quality_gate_passed = bool(riggability.get("quality_gate_passed", False))
        fallback_reason = riggability.get("fallback_reason")
        confidence_score = float(riggability.get("confidence", float(np.mean(list(confidences.values()))) if confidences else 0.5))
        facing_axis = skeleton_data.get("facing_axis", "-Y")

        if resolved_rig_type == "prop" and suggested_template == "prop":
            graph = build_prop_graph(
                skeleton_data["bounds"],
                joints_origin="auto",
                confidence=confidence_score,
            )
            graph.provenance = {
                "origin": "auto",
                "template": "prop",
                "rig_mode_at_propose": "auto",
                "source_glb": skeleton_data.get("filename"),
            }
        else:
            graph = from_humanoid_joints_dict(
                clamped_data["joints"],
                height=skeleton_data["height"],
                bounds=skeleton_data["bounds"],
                rig_type=resolved_rig_type if resolved_rig_type in ("humanoid", "generic") else "humanoid",
                joints_origin="auto",
                confidence=confidence_score,
                quality_gate_passed=quality_gate_passed,
                fallback_reason=fallback_reason,
                facing_axis=facing_axis,
            )
            graph.template_type = suggested_template
            graph.coordinate_space = "blender_z_up" if skeleton_data.get("rotated_y_to_z") else "trimesh_unrotated"
            graph.provenance = {
                "origin": "auto",
                "template": suggested_template,
                "rig_mode_at_propose": "auto",
                "source_glb": skeleton_data.get("filename"),
            }

        t1 = time.perf_counter()
        mem_end = process.memory_info().rss / (1024 * 1024)

        return {
            "joints": clamped_data["joints"],
            "raw_joints": clamped_data["raw_joints"],
            "joints_graph": graph.to_dict(),
            "rig_type": resolved_rig_type,
            "suggested_template": suggested_template,
            "joints_origin": "auto",
            "confidence": round(confidence_score, 4),
            "quality_gate_passed": quality_gate_passed,
            "fallback_reason": fallback_reason,
            "requires_skeleton_editor": bool(riggability.get("requires_skeleton_editor", False)),
            "alternatives": riggability.get("alternatives", []),
            "up_axis": skeleton_data.get("up_axis"),
            "orientation_source": skeleton_data.get("orientation_source"),
            "orientation_warning": skeleton_data.get("orientation_warning"),
            "facing_axis": facing_axis,
            "facing_confidence": skeleton_data.get("facing_confidence", 0.0),
            "facing_source": skeleton_data.get("facing_source", "default_fallback"),
            "facing_low_confidence": skeleton_data.get("facing_low_confidence", False),
            "facing_warning": skeleton_data.get("facing_warning"),
            "confidences": confidences,
            "pinned_mask": pinned_mask,
            "refinement_applied": raw_joints_data.get("refinement_applied", {}),
            "sdf_values": clamped_data["sdf_values"],
            "displacements": clamped_data["displacements"],
            "displacements_mm": clamped_data.get("displacements_mm", {}),
            "sanity_metrics": clamped_data["sanity_metrics"],
            "classification": {
                "num_primary_limbs": classification["num_primary_limbs"],
                "missing_roles": classification["missing_roles"],
                "appendages": [a["role"] for a in classification["appendages"]]
            },
            "riggability": riggability,
            "runtime_ms": round((t1 - t0) * 1000.0, 2),
            "memory_mb": round(max(0.0, mem_end - mem_start), 2),
            "bounds": skeleton_data["bounds"],
            "height": skeleton_data["height"],
            "rotated_y_to_z": skeleton_data.get("rotated_y_to_z", False),
            # Phase G2a-2: yaw & pitch normalization fields
            "yaw_deg": skeleton_data.get("yaw_deg", 0.0),
            "yaw_correction_deg": skeleton_data.get("yaw_correction_deg", 0.0),
            "yaw_confidence": skeleton_data.get("yaw_confidence", 0.0),
            "yaw_noop": skeleton_data.get("yaw_noop", True),
            "is_radial_symmetry": skeleton_data.get("is_radial_symmetry", False),
            "pitch_deg": skeleton_data.get("pitch_deg", 0.0),
            "pitch_correction_deg": skeleton_data.get("pitch_correction_deg", 0.0),
            "pitch_noop": skeleton_data.get("pitch_noop", True),
            "plumb_y_offset": skeleton_data.get("plumb_y_offset", 0.0),
            # Phase G2a-3: coronal roll normalization fields
            "roll_deg": skeleton_data.get("roll_deg", 0.0),
            "roll_correction_deg": skeleton_data.get("roll_correction_deg", 0.0),
            "roll_noop": skeleton_data.get("roll_noop", True),
            "plumb_x_offset": skeleton_data.get("plumb_x_offset", 0.0),
            "mesh_raw_to_canonical": skeleton_data.get("mesh_raw_to_canonical"),
        }

def estimate_humanoid_joints(mesh_or_path: Union[str, trimesh.Trimesh], config: RiggingV2Config = None) -> Dict[str, Any]:
    engine = RiggingEngineV2(config)
    return engine.process_mesh(mesh_or_path)
