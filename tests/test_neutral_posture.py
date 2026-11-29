import unittest

import numpy as np

from falco3dgen.utils.neutral_posture import correct_neutral_humanoid_head_depth


def _neutral_humanoid(head_offset_y=0.0, seed=13):
    rng = np.random.default_rng(seed)
    points = []

    def cloud(x, y, z, count):
        points.append(np.column_stack([
            rng.uniform(x[0], x[1], count),
            rng.uniform(y[0], y[1], count),
            rng.uniform(z[0], z[1], count),
        ]))

    for x_center in (-0.12, 0.12):
        cloud((x_center - 0.045, x_center + 0.045), (-0.08, 0.08), (0.03, 0.40), 500)
    cloud((-0.15, 0.15), (-0.10, 0.10), (0.40, 0.76), 900)
    cloud((-0.055, 0.055), (-0.055, 0.055), (0.74, 0.88), 220)
    cloud(
        (-0.12, 0.12),
        (-0.11 + head_offset_y, 0.11 + head_offset_y),
        (0.86, 0.99),
        500,
    )
    cloud((0.14, 0.62), (-0.05, 0.05), (0.63, 0.72), 450)
    cloud((-0.62, -0.14), (-0.05, 0.05), (0.63, 0.72), 450)
    return np.vstack(points)


class TestNeutralHumanoidHeadDepth(unittest.TestCase):
    def test_corrects_both_forward_and_backward_offsets(self):
        for offset in (-0.06, 0.06):
            vertices = _neutral_humanoid(head_offset_y=offset)
            vertices[:, 2] *= -1
            corrected, report = correct_neutral_humanoid_head_depth(
                vertices,
                vertical_sign=-1,
            )

            self.assertTrue(report["applied"], report)
            self.assertEqual(report["status"], "corrected")
            self.assertLess(abs(report["head_offset_y_after"]), abs(report["head_offset_y"]))
            self.assertLess(abs(report["head_offset_y_after"]), 0.005)
            z_up = -vertices[:, 2]
            z_min, z_max = np.percentile(z_up, [0.5, 99.5])
            below_head = (z_up - z_min) / (z_max - z_min) < 0.84
            np.testing.assert_array_equal(
                corrected[below_head],
                vertices[below_head],
            )

    def test_neutral_head_is_left_unchanged(self):
        vertices = _neutral_humanoid()
        corrected, report = correct_neutral_humanoid_head_depth(vertices)

        self.assertFalse(report["applied"])
        self.assertEqual(report["status"], "within_neutral_tolerance")
        np.testing.assert_array_equal(corrected, vertices)

    def test_corrects_head_offset_when_torso_axis_is_tilted(self):
        vertices = _neutral_humanoid(head_offset_y=0.06)
        vertices[:, 1] -= 0.5 * (vertices[:, 2] - 0.40)
        corrected, report = correct_neutral_humanoid_head_depth(vertices)

        self.assertTrue(report["applied"], report)
        self.assertGreater(abs(report["torso_axis_angle_deg"]), 10.0)
        self.assertLess(abs(report["head_offset_y_after"]), abs(report["head_offset_y"]))

    def test_tilted_torso_with_axis_aligned_head_is_left_unchanged(self):
        vertices = _neutral_humanoid()
        vertices[:, 1] -= 0.5 * (vertices[:, 2] - 0.40)
        corrected, report = correct_neutral_humanoid_head_depth(vertices)

        self.assertFalse(report["applied"], report)
        self.assertEqual(report["status"], "within_neutral_tolerance")
        self.assertGreater(abs(report["torso_axis_angle_deg"]), 10.0)
        np.testing.assert_array_equal(corrected, vertices)

    def test_nonfinite_vertices_are_preserved(self):
        vertices = _neutral_humanoid(head_offset_y=0.06)
        vertices = np.vstack([vertices, [np.nan, 0.25, 0.95], [0.0, np.inf, 0.95]])
        corrected, report = correct_neutral_humanoid_head_depth(vertices)

        self.assertTrue(report["applied"], report)
        np.testing.assert_array_equal(corrected[-2:], vertices[-2:])

    def test_rejects_an_invalid_vertical_sign(self):
        with self.assertRaises(ValueError):
            correct_neutral_humanoid_head_depth(_neutral_humanoid(), vertical_sign=0)

    def test_non_humanoid_prop_is_left_unchanged(self):
        rng = np.random.default_rng(42)
        prop = np.column_stack([
            rng.uniform(-0.2, 0.2, 1000),
            rng.uniform(-0.1, 0.1, 1000),
            rng.uniform(0.0, 1.0, 1000),
        ])
        corrected, report = correct_neutral_humanoid_head_depth(prop)

        self.assertFalse(report["applied"])
        self.assertEqual(report["status"], "not_neutral_humanoid")
        np.testing.assert_array_equal(corrected, prop)


if __name__ == "__main__":
    unittest.main(verbosity=2)
