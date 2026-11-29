from typing import Any, Dict, Tuple

import numpy as np


_TORSO_HEIGHTS = (0.50, 0.60, 0.70)
_MIN_HEAD_OFFSET_RATIO = 0.015
_MAX_HEAD_SHIFT_RATIO = 0.08


def correct_neutral_humanoid_head_depth(
    vertices: np.ndarray,
    vertical_sign: int = 1,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Apply a bounded neutral-pose prior to head depth on upright humanoids.

    X is lateral, Y sagittal, and ``vertical_sign * Z`` is up. A single
    front-view reference cannot determine sagittal depth, so correction is
    gated on bilateral humanoid geometry and a stable torso axis.
    """
    verts = np.asarray(vertices, dtype=np.float64)
    unchanged = verts.copy()
    report: Dict[str, Any] = {
        "method": "torso_axis_neutral_prior_v1",
        "applied": False,
        "status": "insufficient_geometry",
        "head_offset_y": 0.0,
        "head_offset_ratio": 0.0,
        "correction_y": 0.0,
        "head_offset_y_after": 0.0,
        "confidence": 0.0,
    }
    if vertical_sign not in (-1, 1):
        raise ValueError("vertical_sign must be either -1 or 1")
    if verts.ndim != 2 or verts.shape[1] != 3 or len(verts) < 100:
        return unchanged, report

    finite = np.isfinite(verts).all(axis=1)
    points = verts[finite]
    if len(points) < 100:
        return unchanged, report

    z_up = points[:, 2] * vertical_sign
    z_min, z_max = np.percentile(z_up, [0.5, 99.5])
    z_min, z_max = float(z_min), float(z_max)
    height = z_max - z_min
    if not np.isfinite(height) or height <= 1e-6:
        return unchanged, report

    z_rel = (z_up - z_min) / height
    center_band = points[(z_rel >= 0.42) & (z_rel <= 0.74)]
    if len(center_band) < 10:
        report["status"] = "insufficient_center_samples"
        return unchanged, report
    x_center = float(np.median(center_band[:, 0]))

    leg_band = points[(z_rel >= 0.06) & (z_rel <= 0.42)]
    leg_left = leg_band[leg_band[:, 0] < x_center - 0.025 * height]
    leg_right = leg_band[leg_band[:, 0] > x_center + 0.025 * height]

    min_limb_samples = max(10, int(len(points) * 0.0002))
    if min(len(leg_left), len(leg_right)) < min_limb_samples:
        report["status"] = "not_neutral_humanoid"
        return unchanged, report

    leg_center_left = float(np.median(leg_left[:, 0]))
    leg_center_right = float(np.median(leg_right[:, 0]))
    leg_symmetry_error = abs(
        (leg_center_left + leg_center_right) * 0.5 - x_center
    ) / height

    arm_candidates = []
    for level in np.linspace(0.48, 0.90, 22):
        arm_band = points[np.abs(z_rel - level) <= 0.05]
        arm_left = arm_band[arm_band[:, 0] < x_center - 0.16 * height]
        arm_right = arm_band[arm_band[:, 0] > x_center + 0.16 * height]
        if min(len(arm_left), len(arm_right)) < min_limb_samples:
            continue
        arm_span = float(
            np.percentile(arm_band[:, 0], 95) - np.percentile(arm_band[:, 0], 5)
        )
        arm_symmetry_error = abs(
            (float(np.median(arm_left[:, 0])) + float(np.median(arm_right[:, 0])))
            * 0.5 - x_center
        ) / height
        arm_candidates.append((arm_span, arm_symmetry_error))

    if not arm_candidates:
        report["status"] = "no_bilateral_arm_band"
        return unchanged, report
    arm_span, arm_symmetry_error = max(arm_candidates, key=lambda candidate: candidate[0])
    symmetry_error = max(leg_symmetry_error, arm_symmetry_error)

    head_mask = (
        (z_rel >= 0.84)
        & (z_rel <= 0.97)
        & (np.abs(points[:, 0] - x_center) <= 0.22 * height)
    )
    head_core = points[head_mask]
    if len(head_core) < min_limb_samples:
        report["status"] = "not_neutral_humanoid"
        return unchanged, report

    head_width = float(
        np.percentile(head_core[:, 0], 95) - np.percentile(head_core[:, 0], 5)
    )
    if symmetry_error > 0.10 or arm_span < 0.65 * height or head_width > 0.50 * height:
        report["status"] = "not_neutral_humanoid"
        report["symmetry_error_ratio"] = round(symmetry_error, 6)
        report["arm_span_ratio"] = round(arm_span / height, 6)
        report["head_width_ratio"] = round(head_width / height, 6)
        return unchanged, report

    torso_centers = []
    for level in _TORSO_HEIGHTS:
        band = points[
            (np.abs(z_rel - level) <= 0.09)
            & (np.abs(points[:, 0] - x_center) <= 0.13 * height)
        ]
        if len(band) < min_limb_samples:
            report["status"] = "insufficient_torso_samples"
            return unchanged, report
        torso_centers.append(float(np.median(band[:, 1])))

    torso_z = z_min + height * np.asarray(_TORSO_HEIGHTS, dtype=np.float64)
    torso_y = np.asarray(torso_centers, dtype=np.float64)
    slope, intercept = np.polyfit(torso_z, torso_y, 1)
    torso_axis_angle = float(np.degrees(np.arctan(slope)))

    head_y = float(np.median(head_core[:, 1]))
    head_z = float(np.median(head_core[:, 2] * vertical_sign))
    expected_head_y = float(slope * head_z + intercept)
    offset_y = head_y - expected_head_y
    offset_ratio = offset_y / height
    confidence = float(np.clip(1.0 - symmetry_error / 0.10, 0.0, 1.0))

    report.update({
        "status": "within_neutral_tolerance",
        "head_offset_y": round(offset_y, 6),
        "head_offset_ratio": round(offset_ratio, 6),
        "head_offset_y_after": round(offset_y, 6),
        "torso_axis_angle_deg": round(torso_axis_angle, 3),
        "torso_reference_y": round(expected_head_y, 6),
        "confidence": round(confidence, 3),
        "height": round(height, 6),
    })
    if abs(offset_ratio) <= _MIN_HEAD_OFFSET_RATIO:
        return unchanged, report

    correction_y = -float(
        np.clip(offset_y, -_MAX_HEAD_SHIFT_RATIO * height, _MAX_HEAD_SHIFT_RATIO * height)
    )
    head_x_center = float(np.median(head_core[:, 0]))
    head_half_width = max(
        float(np.percentile(np.abs(head_core[:, 0] - head_x_center), 90)),
        0.04 * height,
    )
    x_dist = np.abs(verts[finite, 0] - head_x_center)
    x_weight = np.clip(
        (1.8 * head_half_width - x_dist) / (0.8 * head_half_width), 0.0, 1.0
    )
    x_weight = x_weight * x_weight * (3.0 - 2.0 * x_weight)

    z_rel_all = (verts[finite, 2] * vertical_sign - z_min) / height
    z_weight = np.clip((z_rel_all - 0.84) / 0.04, 0.0, 1.0)
    z_weight = z_weight * z_weight * (3.0 - 2.0 * z_weight)
    weights = x_weight * z_weight
    head_weights = weights[head_mask]
    median_head_weight = float(np.median(head_weights))
    if median_head_weight <= 1e-6:
        report["status"] = "insufficient_head_correction_weight"
        return unchanged, report
    requested_correction = -offset_y / median_head_weight
    correction_y = float(
        np.clip(
            requested_correction,
            -_MAX_HEAD_SHIFT_RATIO * height,
            _MAX_HEAD_SHIFT_RATIO * height,
        )
    )

    corrected = verts.copy()
    corrected[finite, 1] += correction_y * weights
    corrected_points = corrected[finite]
    corrected_head_y = float(np.median(corrected_points[head_mask, 1]))
    corrected_offset_y = corrected_head_y - expected_head_y
    report.update({
        "applied": True,
        "status": (
            "corrected"
            if abs(corrected_offset_y / height) <= _MIN_HEAD_OFFSET_RATIO
            else "partially_corrected"
        ),
        "correction_y": round(correction_y, 6),
        "head_offset_y_after": round(corrected_offset_y, 6),
        "median_head_weight": round(median_head_weight, 6),
        "max_shift_ratio": _MAX_HEAD_SHIFT_RATIO,
        "deadband_ratio": _MIN_HEAD_OFFSET_RATIO,
    })
    return corrected, report
