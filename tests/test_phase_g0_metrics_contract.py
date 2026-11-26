import json
import math
import os
import re
import unittest
from typing import Dict, List, Sequence, Tuple


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def compute_world_space_foot_sliding(
    foot_positions_xyz: Sequence[Tuple[float, float, float]],
    fps: float = 30.0,
    nominal_root_speed_mps: float = 1.35,
    stance_z_tol_m: float = 0.015,
) -> Dict[str, float]:
    """
    Compute true world-space foot sliding for an in-place (-Y forward) walk cycle.

    In an in-place locomotion clip (`lockRootPositionXZ=True`), the ground belt
    moves backward (+Y in Blender Z-up) at velocity `nominal_root_speed_mps`.
    A stance foot planted on the floor must therefore move locally along +Y at
    `+nominal_root_speed_mps`, so its world-space sagittal coordinate is:
        y_world(t) = y_local(t) - nominal_root_speed_mps * t
    """
    n = len(foot_positions_xyz)
    if n < 3 or fps <= 0:
        return {
            "stance_frames": 0,
            "stance_duration_s": 0.0,
            "best_fit_speed_mps": 0.0,
            "world_slip_y_at_nominal_cm": 0.0,
            "world_slip_y_at_best_fit_cm": 0.0,
            "world_slip_x_cm": 0.0,
            "world_speed_rms_at_nominal_mps": 0.0,
            "world_speed_rms_at_best_fit_mps": 0.0,
        }

    dt = 1.0 / float(fps)
    zs = [p[2] for p in foot_positions_xyz]
    min_z = min(zs)

    # Extract longest contiguous stance run (handling periodic wrap if needed via linear segments)
    segments: List[List[int]] = []
    cur: List[int] = []
    for i, z in enumerate(zs):
        if z <= min_z + stance_z_tol_m:
            cur.append(i)
        else:
            if cur:
                segments.append(cur)
                cur = []
    if cur:
        segments.append(cur)

    # Merge wrap-around segment if both start and end are in stance and not already single segment
    if len(segments) >= 2 and segments[0][0] == 0 and segments[-1][-1] == n - 1:
        merged = segments[-1] + segments[0]
        segments = [merged] + segments[1:-1]

    best_seg = max(segments, key=len) if segments else [0]
    m = len(best_seg)
    if m < 2:
        return {
            "stance_frames": m,
            "stance_duration_s": 0.0,
            "best_fit_speed_mps": 0.0,
            "world_slip_y_at_nominal_cm": 0.0,
            "world_slip_y_at_best_fit_cm": 0.0,
            "world_slip_x_cm": 0.0,
            "world_speed_rms_at_nominal_mps": 0.0,
            "world_speed_rms_at_best_fit_mps": 0.0,
        }

    # Unwrapped time steps across contiguous stance frames
    times = [k * dt for k in range(m)]
    xs = [foot_positions_xyz[idx][0] for idx in best_seg]
    ys = [foot_positions_xyz[idx][1] for idx in best_seg]

    # OLS slope dy_local / dt = best-fit in-place belt speed
    t_mean = sum(times) / m
    y_mean = sum(ys) / m
    denom = sum((t - t_mean) ** 2 for t in times)
    v_fit = (sum((t - t_mean) * (y - y_mean) for t, y in zip(times, ys)) / denom) if denom > 1e-12 else 0.0

    yw_nom = [y - nominal_root_speed_mps * t for t, y in zip(times, ys)]
    yw_fit = [y - v_fit * t for t, y in zip(times, ys)]

    slip_y_nom = (max(yw_nom) - min(yw_nom)) * 100.0
    slip_y_fit = (max(yw_fit) - min(yw_fit)) * 100.0
    slip_x = (max(xs) - min(xs)) * 100.0

    # Instantaneous world sagittal speeds during stance
    inst_vy = [(ys[i + 1] - ys[i]) / dt for i in range(m - 1)]
    rms_nom = math.sqrt(sum((vy - nominal_root_speed_mps) ** 2 for vy in inst_vy) / len(inst_vy))
    rms_fit = math.sqrt(sum((vy - v_fit) ** 2 for vy in inst_vy) / len(inst_vy))

    return {
        "stance_frames": m,
        "stance_duration_s": round((m - 1) * dt, 4),
        "best_fit_speed_mps": round(v_fit, 4),
        "world_slip_y_at_nominal_cm": round(slip_y_nom, 2),
        "world_slip_y_at_best_fit_cm": round(slip_y_fit, 2),
        "world_slip_x_cm": round(slip_x, 2),
        "world_speed_rms_at_nominal_mps": round(rms_nom, 4),
        "world_speed_rms_at_best_fit_mps": round(rms_fit, 4),
    }


class TestPhaseG0MetricsContract(unittest.TestCase):
    def test_unity_verifier_uses_name_lookup_and_no_hardcoded_indices(self):
        cs_path = os.path.join(REPO_ROOT, "tests", "unity", "FalcoPhaseGUnityVerifier.cs")
        self.assertTrue(os.path.isfile(cs_path))
        with open(cs_path, "r", encoding="utf-8") as f:
            txt = f.read()

        self.assertIn("HumanTrait.MuscleName", txt)
        self.assertIn("Left Forearm Twist In-Out", txt)
        self.assertIn("Right Forearm Twist In-Out", txt)
        self.assertIn("Left Hand Down-Up", txt)
        self.assertIn("Right Hand Down-Up", txt)
        self.assertIn("!avatarValid || !avatarHuman", txt)
        # Ensure no raw pose.muscles[44] / pose.muscles[53] shortcuts
        self.assertIsNone(re.search(r"muscles\s*\[\s*(43|44|52|53)\s*\]", txt))

    def test_world_space_foot_sliding_zero_for_ideal_treadmill_stance(self):
        fps = 30.0
        v_walk = 1.20
        # 20 frames planted at z=0.05 moving linearly +Y at +1.20 m/s, then 20 frames swing
        pts = [(0.11, -0.30 + v_walk * (i / fps), 0.05) for i in range(20)]
        pts += [(0.11, 0.45 - 0.04 * k, 0.14) for k in range(20)]
        res = compute_world_space_foot_sliding(pts, fps=fps, nominal_root_speed_mps=v_walk)
        self.assertEqual(res["stance_frames"], 20)
        self.assertAlmostEqual(res["best_fit_speed_mps"], v_walk, places=3)
        self.assertAlmostEqual(res["world_slip_y_at_nominal_cm"], 0.0, places=2)
        self.assertAlmostEqual(res["world_speed_rms_at_nominal_mps"], 0.0, places=3)

    def test_world_space_foot_sliding_detects_sinusoidal_stance_slip(self):
        fps = 30.0
        # Sinusoidal stance foot (does not maintain constant belt velocity)
        pts = [(0.11, -0.30 * math.cos(2.0 * math.pi * (i / 60.0)), 0.05) for i in range(25)]
        pts += [(0.11, 0.30, 0.20) for _ in range(15)]
        res = compute_world_space_foot_sliding(pts, fps=fps, nominal_root_speed_mps=1.35)
        self.assertGreater(res["world_slip_y_at_best_fit_cm"], 1.5)
        self.assertGreater(res["world_speed_rms_at_nominal_mps"], 0.25)

    def test_mocap_license_metadata_is_honest_about_synthetic_clips(self):
        idx_path = os.path.join(REPO_ROOT, "assets", "mocap", "index.json")
        with open(idx_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for clip in data.get("clips", []):
            lic = clip.get("license", "")
            src = clip.get("source", "")
            self.assertIn("CC0-1.0", lic)
            self.assertNotIn("CMU Public Domain", lic)
            self.assertIn("Synthetic", src)

        cmu_audit = data.get("license_audit", {}).get("cmu_mocap_database", {})
        self.assertIn("resale", cmu_audit.get("notes", "").lower())
        self.assertIn("EIA-0196217", cmu_audit.get("notes", ""))


if __name__ == "__main__":
    unittest.main()
