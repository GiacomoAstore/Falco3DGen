import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as csgraph
from scipy.spatial import cKDTree
import trimesh
from typing import Dict, List, Any, Optional
from .config import RiggingV2Config


def detect_facing_direction_with_meta(verts: np.ndarray) -> Dict[str, Any]:
    """
    Detects whether a Z-up mesh faces canonical '-Y' (front) or inverted '+Y'
    using foot protrusion relative to the ankle/shin column and cranial tie-breaking.

    IMPORTANT ASSUMPTION: Assumes the mesh is already approximately axis-aligned
    in yaw (|yaw| <= 10 deg). On meshes with large yaw (e.g. Homer -35 deg),
    Y projections are skewed; facing detection MUST be re-run AFTER yaw
    normalization (Phase G2a-2), and results on |yaw| > 10 deg meshes are
    non-conclusive until G2a-2 lands.
    """
    if verts is None or len(verts) < 12:
        return {
            "facing_axis": "-Y",
            "facing_confidence": 0.0,
            "facing_source": "default_fallback",
            "facing_low_confidence": True,
            "facing_warning": "Pochi vertici per stimare il fronte: usato default '-Y'.",
        }
    verts = np.asarray(verts, dtype=np.float64)
    z_min = float(verts[:, 2].min())
    z_max = float(verts[:, 2].max())
    h = max(z_max - z_min, 1e-4)
    x_center = 0.5 * float(verts[:, 0].min() + verts[:, 0].max())
    z_rel = verts[:, 2] - z_min
    in_core_x = np.abs(verts[:, 0] - x_center) <= 0.30 * h

    sole_mask = in_core_x & (z_rel <= 0.065 * h)
    # Two-level ankle reference band: narrow ankle slice when dense (>=20 verts),
    # fallback to wider lower-leg slice for sparse low-poly mannequins.
    ankle_mask = in_core_x & (z_rel >= 0.065 * h) & (z_rel <= 0.14 * h)
    leg_mask = in_core_x & (z_rel >= 0.075 * h) & (z_rel <= 0.30 * h)
    use_ankle = int(np.sum(ankle_mask)) >= 20
    ref_mask = ankle_mask if use_ankle else leg_mask
    ref_source = "ankle_band" if use_ankle else "leg_band"

    if np.sum(sole_mask) >= 6 and np.sum(ref_mask) >= 6:
        ref_y_arr = verts[ref_mask, 1]
        sole_y = verts[sole_mask, 1]
        y_p02 = float(np.percentile(sole_y, 2))
        y_p98 = float(np.percentile(sole_y, 98))
        l_p05 = float(np.percentile(ref_y_arr, 5))
        l_p95 = float(np.percentile(ref_y_arr, 95))
        sole_span = y_p98 - y_p02
        leg_span = l_p95 - l_p05
        if 0.065 * h <= sole_span <= 0.38 * h and sole_span >= 0.95 * leg_span:
            leg_y = float(np.median(ref_y_arr))
            foot_neg = leg_y - y_p02
            foot_pos = y_p98 - leg_y
            foot_score = foot_pos - foot_neg
            thresh = 0.015 * h
            if abs(foot_score) > thresh:
                conf = round(abs(foot_score) / thresh, 3)
                low_conf = conf < 1.5
                return {
                    "facing_axis": "+Y" if foot_score > 0.0 else "-Y",
                    "facing_confidence": conf,
                    "facing_source": ref_source,
                    "facing_low_confidence": low_conf,
                    "facing_warning": (
                        f"Bassa confidenza rilevamento fronte ({ref_source}, conf={conf:.2f}): verificare eventuale inversione 180°."
                        if low_conf else None
                    ),
                }

    # Cranial / snout / beak / visor detector relative to trunk/neck core
    trunk_mask = (np.abs(verts[:, 0] - x_center) <= 0.25 * h) & (z_rel >= 0.38 * h) & (z_rel <= 0.76 * h)
    head_mask = (np.abs(verts[:, 0] - x_center) <= 0.20 * h) & (z_rel >= 0.78 * h) & (z_rel <= 0.98 * h)
    if np.sum(trunk_mask) >= 6 and np.sum(head_mask) >= 6:
        ref_y = float(np.median(verts[trunk_mask, 1]))
        head_y = verts[head_mask, 1]
        head_neg = ref_y - float(np.percentile(head_y, 2))
        head_pos = float(np.percentile(head_y, 98)) - ref_y
        head_score = head_pos - head_neg
        thresh = 0.020 * h
        if abs(head_score) > thresh:
            conf = round(abs(head_score) / thresh, 3)
            low_conf = conf < 1.5
            return {
                "facing_axis": "+Y" if head_score > 0.0 else "-Y",
                "facing_confidence": conf,
                "facing_source": "cranial_tiebreak",
                "facing_low_confidence": low_conf,
                "facing_warning": (
                    f"Bassa confidenza rilevamento fronte (cranial_tiebreak, conf={conf:.2f}): verificare eventuale inversione 180°."
                    if low_conf else None
                ),
            }

    return {
        "facing_axis": "-Y",
        "facing_confidence": 0.0,
        "facing_source": "default_fallback",
        "facing_low_confidence": True,
        "facing_warning": "Fronte ambiguo (piedi/testa simmetrici): usato default '-Y'; usare 'Inverti fronte 180°' se il personaggio guarda indietro.",
    }


def detect_facing_direction_vertices(verts: np.ndarray) -> str:
    """Backward-compatible wrapper returning '-Y' or '+Y'."""
    return detect_facing_direction_with_meta(verts)["facing_axis"]


def estimate_mesh_pitch_and_sagittal_balance(verts: np.ndarray, is_radial: bool = False) -> Dict[str, Any]:
    """
    Estimates sagittal pitch tilt (rotation around X) and line-of-gravity (plumb line)
    balance offset on canonical Z-up mesh vertices (Phase G2a-2 posture normalization).

    Humanoids generated from single-view 2D images often carry an un-normalized pitch lean
    (e.g. 8-15 deg hyperextension / backward tilt from camera elevation or dynamic 2D perspective).
    This function:
    1. Fits the plantar support plane (sole of feet, z <= z_min + 0.025*H).
    2. Measures body tilt from feet centroid (z <= z_min + 0.08*H) to cranial centroid (z >= z_min + 0.85*H).
    3. If sole tilt and body tilt indicate a tilted ground plane, estimates pitch_deg to restore
       flat plantar support and vertical torso.
    4. Guards with dead zone (|pitch| < 2.0 deg -> no-op) and safety clamp (|pitch| <= 18.0 deg).
    5. Computes plumb line sagittal offset between feet mid-Y and pelvis centroid.
    """
    if verts is None or len(verts) < 20 or is_radial:
        return {
            "pitch_deg": 0.0,
            "pitch_correction_deg": 0.0,
            "pitch_noop": True,
            "sole_pitch_deg": 0.0,
            "body_pitch_deg": 0.0,
            "plumb_y_offset": 0.0,
        }

    verts = np.asarray(verts, dtype=np.float64)
    z_min = float(verts[:, 2].min())
    z_max = float(verts[:, 2].max())
    h = max(z_max - z_min, 1e-4)

    # 1. Fit plantar support plane (sole of feet, lowest 2.5% H)
    sole_mask = verts[:, 2] <= z_min + 0.025 * h
    if np.sum(sole_mask) >= 15:
        A_sole = np.column_stack([verts[sole_mask, 1], np.ones(np.sum(sole_mask))])
        slope_s = np.linalg.lstsq(A_sole, verts[sole_mask, 2], rcond=None)[0][0]
        sole_pitch = float(np.degrees(np.arctan(slope_s)))
    else:
        sole_pitch = 0.0

    # 2. Measure body tilt from feet centroid to cranial centroid
    cf = np.mean(verts[verts[:, 2] <= z_min + 0.08 * h], axis=0)
    ch = np.mean(verts[(verts[:, 2] >= z_min + 0.85 * h) & (verts[:, 2] <= z_min + 0.98 * h)], axis=0)
    body_pitch = float(np.degrees(np.arctan2(ch[1] - cf[1], ch[2] - cf[2])))

    sole_equiv = -sole_pitch
    pitch_deg = 0.0
    if abs(sole_pitch) >= 1.5 and (sole_equiv * body_pitch > 0 or abs(body_pitch) >= 3.0):
        cand_pitch = 0.5 * (sole_equiv + body_pitch) if (sole_equiv * body_pitch > 0) else sole_equiv
        if 2.0 <= abs(cand_pitch) <= 18.0:
            pitch_deg = float(cand_pitch)

    # 3. Plumb line / sagittal balance offset between midfoot and pelvis
    # Only evaluated when pitch tilt is present (>= 2.0 deg) to avoid shifting neutral upright models
    f_mask = verts[:, 2] <= z_min + 0.08 * h
    p_mask = (verts[:, 2] >= z_min + 0.40 * h) & (verts[:, 2] <= z_min + 0.55 * h)
    plumb_y = 0.0
    if abs(pitch_deg) >= 2.0 and np.sum(f_mask) >= 10 and np.sum(p_mask) >= 10:
        foot_mid_y = 0.5 * (float(verts[f_mask, 1].min()) + float(verts[f_mask, 1].max()))
        pelvis_y = float(np.mean(verts[p_mask, 1]))
        cand_plumb = 0.5 * (pelvis_y + foot_mid_y)
        if abs(cand_plumb) >= 0.015:
            plumb_y = float(cand_plumb)

    return {
        "pitch_deg": round(pitch_deg, 2),
        "pitch_correction_deg": round(pitch_deg, 2),
        "pitch_noop": bool(abs(pitch_deg) < 2.0),
        "sole_pitch_deg": round(sole_pitch, 2),
        "body_pitch_deg": round(body_pitch, 2),
        "plumb_y_offset": round(plumb_y, 4),
    }


def estimate_mesh_coronal_roll(verts: np.ndarray, is_radial: bool = False) -> Dict[str, Any]:
    """
    Estimates coronal-plane roll tilt (rotation around Y for -Y facing mesh) —
    the lateral head-over-feet lean caused by camera roll or asymmetric single-view
    reconstruction (Phase G2a-3 posture normalization).

    1. Fits coronal support plane (sole of feet, z <= z_min + 0.025*H) in X direction.
    2. Measures lateral body tilt from feet centroid X (z <= z_min + 0.08*H)
       to cranial centroid X (z >= z_min + 0.85*H).
    3. Combines sole coronal slope and body lateral tilt.
    4. Guards with dead zone (|roll| < 2.0 deg -> no-op) and safety clamp (|roll| <= 15.0 deg).
    5. Computes coronal plumb line lateral offset (X).
    """
    if verts is None or len(verts) < 20 or is_radial:
        return {
            "roll_deg": 0.0,
            "roll_correction_deg": 0.0,
            "roll_noop": True,
            "sole_roll_deg": 0.0,
            "body_roll_deg": 0.0,
            "plumb_x_offset": 0.0,
        }

    verts = np.asarray(verts, dtype=np.float64)
    z_min = float(verts[:, 2].min())
    z_max = float(verts[:, 2].max())
    h = max(z_max - z_min, 1e-4)

    # 1. Fit coronal support plane (sole of feet, lowest 2.5% H) in X direction
    sole_mask = verts[:, 2] <= z_min + 0.025 * h
    if np.sum(sole_mask) >= 15:
        A_sole = np.column_stack([verts[sole_mask, 0], np.ones(np.sum(sole_mask))])
        slope_x = np.linalg.lstsq(A_sole, verts[sole_mask, 2], rcond=None)[0][0]
        sole_roll = float(np.degrees(np.arctan(slope_x)))
    else:
        sole_roll = 0.0

    # 2. Measure lateral body tilt from feet centroid X to cranial centroid X
    feet_mask = verts[:, 2] <= z_min + 0.08 * h
    head_mask = (verts[:, 2] >= z_min + 0.85 * h) & (verts[:, 2] <= z_min + 0.98 * h)
    if np.sum(feet_mask) >= 6 and np.sum(head_mask) >= 6:
        cf = np.mean(verts[feet_mask], axis=0)
        ch = np.mean(verts[head_mask], axis=0)
        # Lateral tilt: arctan2(delta_X, delta_Z) — positive = head leans right (+X)
        body_roll = float(np.degrees(np.arctan2(ch[0] - cf[0], ch[2] - cf[2])))
    else:
        body_roll = 0.0

    # 3. Combine sole coronal slope and body lateral tilt
    # sole_roll > 0 means ground slopes up toward +X; correction is -sole_roll
    sole_equiv = -sole_roll
    roll_deg = 0.0
    if abs(sole_roll) >= 1.5 and (sole_equiv * body_roll > 0 or abs(body_roll) >= 3.0):
        cand_roll = 0.5 * (sole_equiv + body_roll) if (sole_equiv * body_roll > 0) else sole_equiv
        if 2.0 <= abs(cand_roll) <= 15.0:
            roll_deg = float(cand_roll)
    elif abs(body_roll) >= 3.0 and abs(sole_roll) < 1.5:
        # Pure body lean without sole tilt (common in single-view reconstruction)
        if 2.0 <= abs(body_roll) <= 15.0:
            roll_deg = float(body_roll)

    # 4. Coronal plumb line lateral offset between midfoot and pelvis (X axis)
    p_mask = (verts[:, 2] >= z_min + 0.40 * h) & (verts[:, 2] <= z_min + 0.55 * h)
    plumb_x = 0.0
    if abs(roll_deg) >= 2.0 and np.sum(feet_mask) >= 10 and np.sum(p_mask) >= 10:
        foot_mid_x = 0.5 * (float(verts[feet_mask, 0].min()) + float(verts[feet_mask, 0].max()))
        pelvis_x = float(np.mean(verts[p_mask, 0]))
        cand_plumb = 0.5 * (pelvis_x + foot_mid_x)
        if abs(cand_plumb) >= 0.015:
            plumb_x = float(cand_plumb)

    return {
        "roll_deg": round(roll_deg, 2),
        "roll_correction_deg": round(roll_deg, 2),
        "roll_noop": bool(abs(roll_deg) < 2.0),
        "sole_roll_deg": round(sole_roll, 2),
        "body_roll_deg": round(body_roll, 2),
        "plumb_x_offset": round(plumb_x, 4),
    }


def estimate_mesh_yaw_and_matrix(verts: np.ndarray, target_height: float = 1.80) -> Dict[str, Any]:
    """
    Estimates horizontal yaw angle (rotation around Z) and builds the 4x4 affine matrix
    mesh_raw_to_canonical for RigSpec / Studio / Blender / Unity (Phase G2a-2).

    1. Slices trunk/pelvis height (0.28*H to 0.68*H) and cylindrical core (r <= 0.22*H)
       which is strictly rotationally invariant under yaw around Z.
    2. Computes 2D covariance on (X, Y) relative to trunk centroid.
    3. Evaluates anisotropy ratio = lambda_1 / (lambda_2 + 1e-7).
       If ratio < 1.15 -> radial symmetry guard (cylinder/prop/vase) -> no-op.
    4. Evaluates principal coronal axis angle phi; wraps to [-pi/2, pi/2].
       If |yaw| < 2.0 deg -> no-op.
    5. Re-runs facing detection on yaw-normalized vertices to decide if 180 deg flip is needed.
    6. Builds 4x4 matrix M = Scale(s) @ RotZ(total_rot) @ Translation(-center_x, -center_y, -min_z).
    """
    if verts is None or len(verts) < 12:
        eye = np.eye(4, dtype=np.float64).tolist()
        return {
            "yaw_deg": 0.0,
            "yaw_correction_deg": 0.0,
            "yaw_confidence": 0.0,
            "is_radial_symmetry": True,
            "yaw_noop": True,
            "pitch_deg": 0.0,
            "pitch_correction_deg": 0.0,
            "pitch_noop": True,
            "plumb_y_offset": 0.0,
            "roll_deg": 0.0,
            "roll_correction_deg": 0.0,
            "roll_noop": True,
            "plumb_x_offset": 0.0,
            "facing_axis": "-Y",
            "facing_flipped_180": False,
            "facing_meta": {
                "facing_axis": "-Y",
                "facing_confidence": 0.0,
                "facing_source": "default_fallback",
                "facing_low_confidence": True,
                "facing_warning": "Pochi vertici: default -Y."
            },
            "mesh_raw_to_canonical": eye,
            "canonical_to_mesh_raw": eye,
            "transform_meta": {
                "center_x": 0.0,
                "center_y": 0.0,
                "min_z": 0.0,
                "scale": 1.0,
                "target_height": float(target_height),
                "facing_flipped_180": False,
                "yaw_deg": 0.0,
                "yaw_correction_deg": 0.0,
                "pitch_deg": 0.0,
                "pitch_correction_deg": 0.0,
                "plumb_y_offset": 0.0,
                "roll_deg": 0.0,
                "roll_correction_deg": 0.0,
                "plumb_x_offset": 0.0,
                "mesh_raw_to_canonical": eye,
            }
        }

    verts = np.asarray(verts, dtype=np.float64)
    z_min = float(verts[:, 2].min())
    z_max = float(verts[:, 2].max())
    h = max(z_max - z_min, 1e-4)
    z_rel = verts[:, 2] - z_min

    # Height slice of trunk/pelvis (0.28*H to 0.68*H) - Z is unaffected by yaw around Z
    core_z_mask = (z_rel >= 0.28 * h) & (z_rel <= 0.68 * h)
    if np.sum(core_z_mask) < 20:
        core_z_mask = (z_rel >= 0.20 * h) & (z_rel <= 0.75 * h)
    
    pts_z = verts[core_z_mask]
    if len(pts_z) < 12:
        pts_z = verts
    centroid_xy = np.mean(pts_z[:, :2], axis=0)

    # Rotationally invariant cylindrical radius (r <= 0.22*H) to exclude outstretched arms
    r_xy = np.sqrt((pts_z[:, 0] - centroid_xy[0])**2 + (pts_z[:, 1] - centroid_xy[1])**2)
    core_mask = r_xy <= 0.22 * h
    if np.sum(core_mask) < 20:
        core_pts = pts_z[:, :2]
    else:
        core_pts = pts_z[core_mask, :2]

    center_2d = np.mean(core_pts, axis=0)
    centered = core_pts - center_2d
    cov = (centered.T @ centered) / max(len(centered), 1)

    evals, evecs = np.linalg.eigh(cov)
    idx = np.argsort(evals)[::-1]
    evals = evals[idx]
    evecs = evecs[:, idx]

    lambda1, lambda2 = float(evals[0]), float(evals[1])
    ratio = lambda1 / max(lambda2, 1e-7)

    # Radial symmetry guard (cylinder, sphere, radial prop)
    if ratio < 1.15:
        is_radial = True
        yaw_deg = 0.0
        yaw_conf = 0.0
        yaw_noop = True
    else:
        is_radial = False
        v_major = evecs[:, 0]
        # In humanoid bipeds, coronal axis (shoulder-to-shoulder / hip-to-hip) is major axis
        phi = float(np.arctan2(v_major[1], v_major[0]))

        ang = phi
        while ang > 0.5 * np.pi:
            ang -= np.pi
        while ang <= -0.5 * np.pi:
            ang += np.pi

        yaw_deg_candidate = float(np.degrees(ang))
        if abs(yaw_deg_candidate) < 2.0:
            yaw_deg = 0.0
            yaw_noop = True
            yaw_conf = 1.0
        else:
            yaw_deg = round(yaw_deg_candidate, 2)
            yaw_noop = False
            yaw_conf = min(round((ratio - 1.0) / 0.5, 3), 1.0)

    # Rotate vertices around centroid_xy by -yaw_deg to inspect facing direction
    yaw_rot_rad = np.radians(-yaw_deg)
    cos_y, sin_y = np.cos(yaw_rot_rad), np.sin(yaw_rot_rad)
    v_yaw = verts.copy()
    dx = v_yaw[:, 0] - centroid_xy[0]
    dy = v_yaw[:, 1] - centroid_xy[1]
    v_yaw[:, 0] = centroid_xy[0] + cos_y * dx - sin_y * dy
    v_yaw[:, 1] = centroid_xy[1] + sin_y * dx + cos_y * dy

    # Facing detection post-yaw (Phase G2a-2: re-evaluated AFTER yaw normalization)
    facing_meta = detect_facing_direction_with_meta(v_yaw)
    facing_axis = facing_meta.get("facing_axis", "-Y")
    facing_flipped_180 = (facing_axis == "+Y")

    total_rot_deg = -yaw_deg + (180.0 if facing_flipped_180 else 0.0)
    total_rot_rad = np.radians(total_rot_deg)

    # Rotate vertices into canonical facing (-Y) to estimate pitch and sagittal balance
    v_canonical = v_yaw.copy()
    if facing_flipped_180:
        v_canonical[:, 0] = 2.0 * centroid_xy[0] - v_canonical[:, 0]
        v_canonical[:, 1] = 2.0 * centroid_xy[1] - v_canonical[:, 1]

    pitch_balance = estimate_mesh_pitch_and_sagittal_balance(v_canonical, is_radial=is_radial)
    pitch_deg = pitch_balance["pitch_deg"]
    pitch_corr_rad = np.radians(pitch_deg)
    plumb_y = pitch_balance["plumb_y_offset"]

    # Phase G2a-3: coronal roll estimation (lateral tilt around Y axis)
    coronal_roll = estimate_mesh_coronal_roll(v_canonical, is_radial=is_radial)
    roll_deg = coronal_roll["roll_deg"]
    roll_corr_rad = np.radians(roll_deg)
    plumb_x = coronal_roll["plumb_x_offset"]

    # Build 4x4 mesh_raw_to_canonical transformation matrix:
    # M = Scale(s) @ RotY(roll_corr) @ RotX(pitch_corr) @ RotZ(total_rot) @ Translation(-cx - plumb_x, -cy - plumb_y, -z_min)
    T1 = np.eye(4, dtype=np.float64)
    T1[0, 3] = -centroid_xy[0] - plumb_x
    T1[1, 3] = -centroid_xy[1] - plumb_y
    T1[2, 3] = -z_min

    Rz = np.eye(4, dtype=np.float64)
    c_tot, s_tot = np.cos(total_rot_rad), np.sin(total_rot_rad)
    Rz[0, 0] = c_tot; Rz[0, 1] = -s_tot
    Rz[1, 0] = s_tot; Rz[1, 1] = c_tot

    Rx = np.eye(4, dtype=np.float64)
    if not pitch_balance["pitch_noop"]:
        cp, sp = np.cos(pitch_corr_rad), np.sin(pitch_corr_rad)
        Rx[1, 1] = cp; Rx[1, 2] = -sp
        Rx[2, 1] = sp; Rx[2, 2] = cp

    Ry = np.eye(4, dtype=np.float64)
    if not coronal_roll["roll_noop"]:
        cr, sr = np.cos(-roll_corr_rad), np.sin(-roll_corr_rad)
        Ry[0, 0] = cr; Ry[0, 2] = sr
        Ry[2, 0] = -sr; Ry[2, 2] = cr

    R = Ry @ Rx @ Rz

    scale_fac = target_height / h
    S = np.eye(4, dtype=np.float64)
    S[0, 0] = scale_fac; S[1, 1] = scale_fac; S[2, 2] = scale_fac

    M = S @ R @ T1
    M_inv = np.linalg.inv(M)

    matrix_list = M.tolist()
    matrix_inv_list = M_inv.tolist()

    return {
        "yaw_deg": float(yaw_deg),
        "yaw_correction_deg": float(-yaw_deg),
        "yaw_confidence": float(yaw_conf),
        "is_radial_symmetry": bool(is_radial),
        "yaw_noop": bool(yaw_noop),
        "pitch_deg": float(pitch_deg),
        "pitch_correction_deg": float(pitch_deg),
        "pitch_noop": bool(pitch_balance["pitch_noop"]),
        "plumb_y_offset": float(plumb_y),
        "roll_deg": float(roll_deg),
        "roll_correction_deg": float(roll_deg),
        "roll_noop": bool(coronal_roll["roll_noop"]),
        "plumb_x_offset": float(plumb_x),
        "facing_axis": facing_axis,
        "facing_flipped_180": bool(facing_flipped_180),
        "facing_meta": facing_meta,
        "mesh_raw_to_canonical": matrix_list,
        "canonical_to_mesh_raw": matrix_inv_list,
        "transform_meta": {
            "center_x": float(centroid_xy[0] + plumb_x),
            "center_y": float(centroid_xy[1] + plumb_y),
            "min_z": float(z_min),
            "scale": float(scale_fac),
            "target_height": float(target_height),
            "facing_flipped_180": bool(facing_flipped_180),
            "yaw_deg": float(yaw_deg),
            "yaw_correction_deg": float(-yaw_deg),
            "pitch_deg": float(pitch_deg),
            "pitch_correction_deg": float(pitch_deg),
            "plumb_y_offset": float(plumb_y),
            "roll_deg": float(roll_deg),
            "roll_correction_deg": float(roll_deg),
            "plumb_x_offset": float(plumb_x),
            "mesh_raw_to_canonical": matrix_list,
        }
    }


def resolve_up_axis_rotation(
    mesh: trimesh.Trimesh,
    assume_gltf_yup: Optional[bool] = None,
    is_gltf_file: bool = False,
    up_axis_meta: Optional[str] = None,
):
    """
    Determine whether a loaded mesh requires +90 deg X rotation (Y-up -> Z-up).
    Returns: (should_rotate_y_to_z, orientation_source, orientation_warning)
    - Pipeline GLBs with sidecar up_axis use 'pipeline_meta' without heuristics.
    - User-uploaded GLBs without sidecar follow glTF 2.0 spec ('gltf_spec' Y-up),
      guarded against tall thin synthetic Z-up fixtures ('heuristic_zup_guard').
    - Raw Trimesh objects keep the calibrated 'trimesh_heuristic'.
    """
    if assume_gltf_yup is not None:
        return bool(assume_gltf_yup), "explicit_override", None

    if up_axis_meta is not None:
        norm = str(up_axis_meta).strip().upper()
        if norm in ("Y", "Y-UP", "Y_UP"):
            return True, "pipeline_meta", None
        if norm in ("Z", "Z-UP", "Z_UP"):
            return False, "pipeline_meta", None

    extents = np.asarray(mesh.bounds[1] - mesh.bounds[0], dtype=np.float64)
    if is_gltf_file:
        min_y, max_y = float(mesh.bounds[0][1]), float(mesh.bounds[1][1])
        min_z = float(mesh.bounds[0][2])
        # Narrow anti-Z-up guard: only matches tall upright Z-up biped meshes thin in depth Y
        # (never triggers on long horizontal Y-up creatures like snake/crocodile/dragon).
        is_legacy_zup = (
            extents[2] > 2.5 * max(extents[1], 1e-4)
            and extents[0] > 2.0 * max(extents[1], 1e-4)
            and abs(min_y + max_y) < 0.05 * max(extents[2], 1e-4)
            and min_z >= -0.05 * max(extents[2], 1e-4)
        )
        if is_legacy_zup:
            return (
                False,
                "heuristic_zup_guard",
                "GLB caricato senza sidecar rilevato come Z-up non standard (guardia euristica anti-Z-up attivata).",
            )
        return True, "gltf_spec", None

    should_rot = bool(extents[1] > extents[2] * 1.3 and extents[0] > extents[2] * 0.95)
    return should_rot, "trimesh_heuristic", None


class CurveSkeletonExtractor:
    def __init__(self, config: RiggingV2Config = None):
        self.config = config or RiggingV2Config()

    def extract(
        self,
        mesh: trimesh.Trimesh,
        assume_gltf_yup: Optional[bool] = None,
        is_gltf_file: bool = False,
        up_axis_meta: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Extracts volumetric medial curve skeleton from 3D voxel occupancy grid.
        Robust to disconnected primitives, non-manifold surfaces, and UV seams.
        """
        mesh_work = mesh.copy()

        # 1. Coordinate normalization: align height to Z
        extents = mesh_work.bounds[1] - mesh_work.bounds[0]
        should_rotate, orientation_source, orientation_warning = resolve_up_axis_rotation(
            mesh_work,
            assume_gltf_yup=assume_gltf_yup,
            is_gltf_file=is_gltf_file,
            up_axis_meta=up_axis_meta,
        )
        rotated_y_to_z = False
        if should_rotate:
            rot = np.array([
                [1.0,  0.0,  0.0, 0.0],
                [0.0,  0.0, -1.0, 0.0],
                [0.0,  1.0,  0.0, 0.0],
                [0.0,  0.0,  0.0, 1.0]
            ], dtype=np.float64)
            mesh_work.apply_transform(rot)
            extents = mesh_work.bounds[1] - mesh_work.bounds[0]
            rotated_y_to_z = True

        # Detect front orientation (+Y vs -Y) in Blender Z-up equivalent space
        verts_for_facing = np.asarray(mesh_work.vertices, dtype=np.float64)
        if not rotated_y_to_z and mesh_work.bounds[0][2] < -0.05:
            # Raw glTF Y-up loaded via trimesh -> temporarily map (x, y, z) to (x, -z, y) for facing test
            verts_for_facing = np.column_stack([
                verts_for_facing[:, 0],
                -verts_for_facing[:, 2],
                verts_for_facing[:, 1],
            ])

        # Phase G2a-2: estimate yaw and build mesh_raw_to_canonical matrix.
        # This re-runs facing detection AFTER yaw normalization for accuracy on rotated meshes.
        yaw_result = estimate_mesh_yaw_and_matrix(verts_for_facing)
        # Use the post-yaw facing meta (more accurate than pre-yaw detection)
        facing_meta = yaw_result["facing_meta"]
        facing_axis = facing_meta["facing_axis"]

        bounds = mesh_work.bounds
        height = float(extents[2])
        z_min, z_max = bounds[0][2], bounds[1][2]

        # 2. Voxelization: govern pitch by sagittal span max(Y_depth, Z_height) so lateral
        #    arm-span (X) in wide T-pose never coarsens vertical/plantar voxel resolution,
        #    with a 2x aspect safety floor (grid_res * 2 = 88) for ultra-wide props.
        grid_res = 44
        sagittal_span = max(float(extents[1]), float(extents[2]))
        pitch = float(max(sagittal_span / grid_res, float(np.max(extents)) / (2.0 * grid_res)))
        vox = mesh_work.voxelized(pitch=pitch)
        vol = vox.matrix.astype(bool)

        coords = np.argwhere(vol) # (N, 3) voxel indices
        n_vox = len(coords)
        if n_vox < 10:
            # Fallback if voxelization too sparse
            pitch = float(max(sagittal_span / 32.0, float(np.max(extents)) / 64.0))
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

        # 6. Extract local maxima extremities with continuous non-maximum suppression
        d_search = dists.copy()
        d_search[~finite_mask] = -1.0
        min_geodesic = self.config.min_extremity_geodesic_ratio * np.max(dists[finite_mask])
        suppress_radius_vox = max(0.20 * height / max(pitch, 1e-6), 4.0)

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
            suppressed = tree.query_ball_point(coords[idx], r=max(suppress_radius_vox, 3.0))
            d_search[suppressed] = -1.0

        # 6b. Plantar connected components (z_rel <= 0.18*H) for sole tip fusion, and
        #     structural lower-leg / ankle shaft count in [0.06*H, 0.18*H] (cuts above
        #     pedestals <0.06*H and below short-legged quadruped bellies >0.18*H).
        vox_world_pts = vox.indices_to_points(coords)
        vox_z_rel = vox_world_pts[:, 2] - z_min

        plantar_comp_of_vox = np.full(n_vox, -1, dtype=np.int32)
        plantar_indices = np.where(vox_z_rel <= 0.18 * height)[0]
        if len(plantar_indices) > 0:
            sub_p = coords[plantar_indices]
            p_pairs = list(cKDTree(sub_p).query_pairs(r=1.75))
            if p_pairs:
                pr = [p[0] for p in p_pairs] + [p[1] for p in p_pairs]
                pc = [p[1] for p in p_pairs] + [p[0] for p in p_pairs]
                p_adj = sp.coo_matrix((np.ones(len(pr)), (pr, pc)), shape=(len(sub_p), len(sub_p))).tocsr()
                _, p_labels = csgraph.connected_components(p_adj)
            else:
                p_labels = np.arange(len(sub_p), dtype=np.int32)
            plantar_comp_of_vox[plantar_indices] = p_labels

        for b in branches:
            b["plantar_comp_id"] = int(plantar_comp_of_vox[b["tip_index"]])

        num_lower_shafts = 0
        shaft_indices = np.where((vox_z_rel >= 0.06 * height) & (vox_z_rel <= 0.18 * height))[0]
        if len(shaft_indices) > 0:
            sub_s = coords[shaft_indices]
            s_pairs = list(cKDTree(sub_s).query_pairs(r=1.75))
            if s_pairs:
                sr = [p[0] for p in s_pairs] + [p[1] for p in s_pairs]
                sc = [p[1] for p in s_pairs] + [p[0] for p in s_pairs]
                s_adj = sp.coo_matrix((np.ones(len(sr)), (sr, sc)), shape=(len(sub_s), len(sub_s))).tocsr()
                n_scomp, s_labels = csgraph.connected_components(s_adj)
            else:
                n_scomp, s_labels = len(sub_s), np.arange(len(sub_s), dtype=np.int32)
            for sc_id in range(n_scomp):
                sc_coords = sub_s[s_labels == sc_id]
                z_layers = int(sc_coords[:, 2].max() - sc_coords[:, 2].min()) + 1
                if len(sc_coords) >= 4 and z_layers >= 2:
                    num_lower_shafts += 1

        root_world = vox.indices_to_points(np.array([coords[root_idx]]))[0]

        return {
            "root_coord": root_world.tolist(),
            "branches": branches,
            "pitch": pitch,
            "num_lower_shafts": int(num_lower_shafts),
            "mesh_work": mesh_work,
            "height": height,
            "bounds": bounds.tolist(),
            "rotated_y_to_z": rotated_y_to_z,
            "up_axis": up_axis_meta or ("Y" if is_gltf_file and orientation_source != "heuristic_zup_guard" else ("Y" if rotated_y_to_z else "Z")),
            "orientation_source": orientation_source,
            "orientation_warning": orientation_warning,
            "facing_axis": facing_axis,
            "facing_confidence": facing_meta["facing_confidence"],
            "facing_source": facing_meta["facing_source"],
            "facing_low_confidence": facing_meta["facing_low_confidence"],
            "facing_warning": facing_meta["facing_warning"],
            # Phase G2a-2: yaw & pitch posture normalization fields
            "yaw_deg": yaw_result["yaw_deg"],
            "yaw_correction_deg": yaw_result["yaw_correction_deg"],
            "yaw_confidence": yaw_result["yaw_confidence"],
            "is_radial_symmetry": yaw_result["is_radial_symmetry"],
            "yaw_noop": yaw_result["yaw_noop"],
            "pitch_deg": yaw_result.get("pitch_deg", 0.0),
            "pitch_correction_deg": yaw_result.get("pitch_correction_deg", 0.0),
            "pitch_noop": yaw_result.get("pitch_noop", True),
            "plumb_y_offset": yaw_result.get("plumb_y_offset", 0.0),
            # Phase G2a-3: coronal roll normalization fields
            "roll_deg": yaw_result.get("roll_deg", 0.0),
            "roll_correction_deg": yaw_result.get("roll_correction_deg", 0.0),
            "roll_noop": yaw_result.get("roll_noop", True),
            "plumb_x_offset": yaw_result.get("plumb_x_offset", 0.0),
            "mesh_raw_to_canonical": yaw_result["mesh_raw_to_canonical"],
            "canonical_to_mesh_raw": yaw_result["canonical_to_mesh_raw"],
        }
