"""
Phase G2a-2 unit tests: yaw normalization, mesh_raw_to_canonical matrix,
facing re-detection post-yaw, and radial symmetry guard.

Runs via:
  docker exec -e PYTHONPATH=/app falco3d-pipeline python3 -m unittest tests.test_phase_g2a2_yaw_normalization -v
"""

import unittest
import numpy as np
import os


def _make_tpose_verts(n=200):
    """Generate a synthetic T-pose humanoid point cloud (Z-up, facing -Y)."""
    rng = np.random.RandomState(42)
    pts = []
    # Torso: tall thin box centered at origin
    torso = rng.uniform([-0.15, -0.08, 0.5], [0.15, 0.08, 1.4], size=(60, 3))
    pts.append(torso)
    # Head
    head = rng.uniform([-0.08, -0.07, 1.4], [0.08, 0.07, 1.65], size=(20, 3))
    pts.append(head)
    # Left arm (extended +X)
    larm = rng.uniform([0.15, -0.04, 1.1], [0.60, 0.04, 1.3], size=(20, 3))
    pts.append(larm)
    # Right arm (extended -X)
    rarm = rng.uniform([-0.60, -0.04, 1.1], [-0.15, 0.04, 1.3], size=(20, 3))
    pts.append(rarm)
    # Left leg
    lleg = rng.uniform([0.03, -0.06, 0.0], [0.12, 0.06, 0.5], size=(20, 3))
    pts.append(lleg)
    # Right leg
    rleg = rng.uniform([-0.12, -0.06, 0.0], [-0.03, 0.06, 0.5], size=(20, 3))
    pts.append(rleg)
    # Feet (protruding -Y at z~0, to give facing direction)
    lfoot = rng.uniform([0.03, -0.18, 0.0], [0.12, -0.02, 0.06], size=(15, 3))
    pts.append(lfoot)
    rfoot = rng.uniform([-0.12, -0.18, 0.0], [-0.03, -0.02, 0.06], size=(15, 3))
    pts.append(rfoot)
    return np.vstack(pts)


def _rotate_z(verts, deg):
    """Rotate verts around Z by deg degrees."""
    rad = np.radians(deg)
    c, s = np.cos(rad), np.sin(rad)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)
    return (R @ verts.T).T


def _make_cylinder(n=2000, r=0.3, h=1.5):
    """Generate a cylinder (radially symmetric) around Z with enough points for stable PCA."""
    rng = np.random.RandomState(99)
    theta = rng.uniform(0, 2 * np.pi, n)
    radius = rng.uniform(0.0, r, n)
    z = rng.uniform(0, h, n)
    x = radius * np.cos(theta)
    y = radius * np.sin(theta)
    return np.column_stack([x, y, z])


class TestEstimateMeshYawAndMatrix(unittest.TestCase):
    """Test estimate_mesh_yaw_and_matrix() standalone."""

    @classmethod
    def setUpClass(cls):
        from falco3dgen.rigging.curve_skeleton import estimate_mesh_yaw_and_matrix
        cls._estimate = staticmethod(estimate_mesh_yaw_and_matrix)
        cls.tpose = _make_tpose_verts()

    def func(self, *args, **kwargs):
        return self._estimate(*args, **kwargs)

    def test_canonical_zero_yaw(self):
        """T-pose at 0 deg yaw -> yaw_deg ~0, yaw_noop=True."""
        res = self.func(self.tpose)
        self.assertTrue(res["yaw_noop"], f"Expected yaw_noop=True, got yaw_deg={res['yaw_deg']}")
        self.assertAlmostEqual(res["yaw_deg"], 0.0, delta=2.0)

    def test_positive_yaw_15(self):
        """T-pose rotated +15 deg -> recovered yaw ~15 deg."""
        v = _rotate_z(self.tpose, 15.0)
        res = self.func(v)
        self.assertFalse(res["yaw_noop"])
        self.assertAlmostEqual(abs(res["yaw_deg"]), 15.0, delta=2.5)

    def test_positive_yaw_45(self):
        """T-pose rotated +45 deg -> recovered yaw ~45 deg."""
        v = _rotate_z(self.tpose, 45.0)
        res = self.func(v)
        self.assertFalse(res["yaw_noop"])
        self.assertAlmostEqual(abs(res["yaw_deg"]), 45.0, delta=2.5)

    def test_negative_yaw_35(self):
        """T-pose rotated -35 deg -> recovered yaw ~-35 deg."""
        v = _rotate_z(self.tpose, -35.0)
        res = self.func(v)
        self.assertFalse(res["yaw_noop"])
        self.assertAlmostEqual(abs(res["yaw_deg"]), 35.0, delta=2.5)

    def test_negative_yaw_60(self):
        """T-pose rotated -60 deg -> recovered yaw ~-60 deg."""
        v = _rotate_z(self.tpose, -60.0)
        res = self.func(v)
        self.assertFalse(res["yaw_noop"])
        self.assertAlmostEqual(abs(res["yaw_deg"]), 60.0, delta=2.5)

    def test_cylinder_radial_noop(self):
        """Cylinder (radial symmetry) -> is_radial_symmetry=True, yaw_noop=True."""
        cyl = _make_cylinder()
        res = self.func(cyl)
        self.assertTrue(res["is_radial_symmetry"])
        self.assertTrue(res["yaw_noop"])

    def test_matrix_invertibility(self):
        """M @ M_inv should be ~identity."""
        v = _rotate_z(self.tpose, 25.0)
        res = self.func(v)
        M = np.array(res["mesh_raw_to_canonical"])
        M_inv = np.array(res["canonical_to_mesh_raw"])
        err = np.max(np.abs(M @ M_inv - np.eye(4)))
        self.assertLess(err, 1e-10, f"M @ M_inv deviation: {err}")

    def test_facing_post_yaw_stable(self):
        """After yaw correction, facing should be -Y (not +Y) for canonical T-pose."""
        for deg in [0, 15, -35, 45]:
            v = _rotate_z(self.tpose, deg)
            res = self.func(v)
            self.assertEqual(
                res["facing_axis"], "-Y",
                f"At {deg} deg, facing_axis={res['facing_axis']} (expected -Y)"
            )

    def test_few_vertices_fallback(self):
        """With < 12 vertices, should return safe defaults."""
        few = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float64)
        res = self.func(few)
        self.assertTrue(res["yaw_noop"])
        self.assertTrue(res["is_radial_symmetry"])
        self.assertEqual(res["yaw_deg"], 0.0)

    def test_output_keys_complete(self):
        """Return dict has all required Phase G2a-2 keys (yaw and pitch)."""
        res = self.func(self.tpose)
        required_keys = {
            "yaw_deg", "yaw_correction_deg", "yaw_confidence",
            "is_radial_symmetry", "yaw_noop",
            "pitch_deg", "pitch_correction_deg", "pitch_noop", "plumb_y_offset",
            "facing_axis", "facing_flipped_180", "facing_meta",
            "mesh_raw_to_canonical", "canonical_to_mesh_raw",
            "transform_meta",
        }
        missing = required_keys - set(res.keys())
        self.assertEqual(missing, set(), f"Missing keys: {missing}")

    def test_transform_meta_has_yaw_fields(self):
        """transform_meta must include yaw_deg, yaw_correction_deg, and pitch fields."""
        v = _rotate_z(self.tpose, 20.0)
        res = self.func(v)
        tm = res["transform_meta"]
        self.assertIn("yaw_deg", tm)
        self.assertIn("yaw_correction_deg", tm)
        self.assertIn("pitch_deg", tm)
        self.assertIn("pitch_correction_deg", tm)
        self.assertIn("plumb_y_offset", tm)
        self.assertIn("mesh_raw_to_canonical", tm)

    def test_canonical_tpose_pitch_is_noop(self):
        """Canonical T-pose should have pitch_noop=True and pitch_deg=0.0."""
        from falco3dgen.rigging.curve_skeleton import estimate_mesh_pitch_and_sagittal_balance
        res = estimate_mesh_pitch_and_sagittal_balance(self.tpose)
        self.assertTrue(res["pitch_noop"], f"Expected pitch_noop=True, got {res}")
        self.assertEqual(res["pitch_deg"], 0.0)

    def test_pitched_mesh_correction(self):
        """A mesh with pitched sole and body (leaning backward) should trigger positive pitch correction."""
        from falco3dgen.rigging.curve_skeleton import estimate_mesh_pitch_and_sagittal_balance
        # Lean backward: rotate synthetic T-pose by -8 deg around X
        rad = np.radians(-8.0)
        c, s = np.cos(rad), np.sin(rad)
        v_pitched = self.tpose.copy()
        y_new = v_pitched[:, 1] * c - v_pitched[:, 2] * s
        z_new = v_pitched[:, 1] * s + v_pitched[:, 2] * c
        v_pitched[:, 1] = y_new
        v_pitched[:, 2] = z_new
        res = estimate_mesh_pitch_and_sagittal_balance(v_pitched)
        self.assertFalse(res["pitch_noop"], f"Expected pitch_noop=False, got {res}")
        self.assertAlmostEqual(res["pitch_deg"], 8.0, delta=2.5)


class TestExtractIncludesYaw(unittest.TestCase):
    """Test that CurveSkeletonExtractor.extract() propagates yaw fields."""

    def test_extract_returns_yaw_keys(self):
        """extract() return dict includes G2a-2 yaw fields."""
        try:
            import trimesh
        except ImportError:
            self.skipTest("trimesh not available")

        from falco3dgen.rigging.curve_skeleton import CurveSkeletonExtractor

        # Build a minimal box mesh (Z-up humanoid proxy)
        box = trimesh.creation.box(extents=[0.4, 0.2, 1.8])
        box.apply_translation([0, 0, 0.9])

        ext = CurveSkeletonExtractor()
        result = ext.extract(box, is_gltf_file=False)

        yaw_keys = {
            "yaw_deg", "yaw_correction_deg", "yaw_confidence",
            "is_radial_symmetry", "yaw_noop",
            "pitch_deg", "pitch_correction_deg", "pitch_noop", "plumb_y_offset",
            "roll_deg", "roll_correction_deg", "roll_noop", "plumb_x_offset",
            "mesh_raw_to_canonical", "canonical_to_mesh_raw",
        }
        missing = yaw_keys - set(result.keys())
        self.assertEqual(missing, set(), f"extract() missing yaw keys: {missing}")


class TestEngineIncludesYaw(unittest.TestCase):
    """Test that RiggingEngineV2.process_mesh() propagates yaw fields."""

    def test_engine_returns_yaw_keys(self):
        """process_mesh() return dict includes G2a-2 yaw fields."""
        fixture = None
        candidates = [
            "/app/tests/fixtures/PhaseF_Tier1.glb",
            os.path.join(os.path.dirname(__file__), "fixtures", "PhaseF_Tier1.glb"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                fixture = c
                break
        if fixture is None:
            self.skipTest("PhaseF_Tier1.glb fixture not found")

        from falco3dgen.rigging.engine import RiggingEngineV2
        engine = RiggingEngineV2()
        result = engine.process_mesh(fixture)

        yaw_keys = {
            "yaw_deg", "yaw_correction_deg", "yaw_confidence",
            "yaw_noop", "is_radial_symmetry", "mesh_raw_to_canonical",
        }
        missing = yaw_keys - set(result.keys())
        self.assertEqual(missing, set(), f"engine missing yaw keys: {missing}")


class TestCoronalRollNormalization(unittest.TestCase):
    """Test coronal roll estimation (Phase G2a-3)."""

    def setUp(self):
        from falco3dgen.rigging.curve_skeleton import estimate_mesh_coronal_roll
        self.estimate_roll = estimate_mesh_coronal_roll
        self.tpose = _make_tpose_verts()

    def test_canonical_upright_roll_noop(self):
        """Upright T-pose has roll_noop=True."""
        res = self.estimate_roll(self.tpose)
        self.assertTrue(res["roll_noop"], f"Expected roll_noop=True, got {res}")
        self.assertAlmostEqual(res["roll_deg"], 0.0, delta=2.0)

    def test_coronal_roll_tilt_detection(self):
        """Tilted T-pose has roll detected and corrective angle."""
        # Tilt around Y by +5 degrees
        rad = np.radians(5.0)
        c, s = np.cos(rad), np.sin(rad)
        Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        tilted = (Ry @ self.tpose.T).T
        res = self.estimate_roll(tilted)
        self.assertFalse(res["roll_noop"])
        self.assertGreater(abs(res["roll_deg"]), 2.0)

    def test_coronal_roll_radial_guard(self):
        """Radial symmetry guard on cylinder."""
        cyl = _make_cylinder()
        res = self.estimate_roll(cyl, is_radial=True)
        self.assertTrue(res["roll_noop"])
        self.assertEqual(res["roll_deg"], 0.0)


if __name__ == "__main__":
    unittest.main()
