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
        if isinstance(mesh_or_path, str):
            is_gltf_file = mesh_or_path.lower().endswith((".glb", ".gltf"))
            loaded = trimesh.load(mesh_or_path)
            if isinstance(loaded, trimesh.Scene):
                mesh = trimesh.util.concatenate([g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)])
            else:
                mesh = loaded
        else:
            mesh = mesh_or_path

        # 1. Geodesic volumetric curve skeleton (preserve calibrated orientation rule)
        skeleton_data = self.skeleton_extractor.extract(mesh)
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
            "facing_axis": facing_axis,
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
            "rotated_y_to_z": skeleton_data.get("rotated_y_to_z", False)
        }

def estimate_humanoid_joints(mesh_or_path: Union[str, trimesh.Trimesh], config: RiggingV2Config = None) -> Dict[str, Any]:
    engine = RiggingEngineV2(config)
    return engine.process_mesh(mesh_or_path)
