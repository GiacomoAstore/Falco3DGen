import math
import os
import unittest

from falco3dgen.rigging.leg_locomotion import (
    leg_branch_exclusion_mask,
    leg_gait_phase_offset,
)
from falco3dgen.rigging.skeleton_templates import TEMPLATE_CATALOG, propose_skeleton_for_mesh


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class TestNLeggedSupport(unittest.TestCase):
    def test_six_and_eight_leg_templates_build_valid_graphs(self):
        dog = os.path.join(REPO_ROOT, "tests", "fixtures", "fixture_quadruped_dog.glb")
        self.assertIn("spider_6", {template["id"] for template in TEMPLATE_CATALOG})
        self.assertIn("spider_8", {template["id"] for template in TEMPLATE_CATALOG})

        for template_type, expected_bones, last_leg in (
            ("spider_6", 22, 3),
            ("spider_8", 28, 4),
        ):
            result = propose_skeleton_for_mesh(dog, template_type=template_type)
            bones = {bone["name"] for bone in result["joints_graph"]["bones"]}
            self.assertTrue(result["validation"]["valid"], result["validation"])
            self.assertEqual(len(bones), expected_bones)
            self.assertIn(f"Leg{last_leg}LeftFoot", bones)
            self.assertIn(f"Leg{last_leg}RightFoot", bones)

    def test_tripod_alternates_diagonal_pairs(self):
        offsets = [
            leg_gait_phase_offset("tripod", row, side, row * 2 + side, 6)
            for row in range(3)
            for side in range(2)
        ]

        self.assertEqual(offsets, [math.pi, 0.0, 0.0, math.pi, math.pi, 0.0])

    def test_wave_advances_one_phase_per_leg(self):
        offsets = [
            leg_gait_phase_offset("wave", 0, 0, order, 6)
            for order in range(6)
        ]

        self.assertEqual(offsets, [2.0 * math.pi * order / 6 for order in range(6)])

    def test_leg_branch_barrier_excludes_sibling_weights_near_limb_surface(self):
        distances = [
            [0.02, 0.08],
            [0.09, 0.04],
            [0.20, 0.30],
        ]

        excluded = leg_branch_exclusion_mask(distances, threshold=0.10)

        self.assertEqual(
            excluded.tolist(),
            [
                [False, True],
                [True, False],
                [False, False],
            ],
        )

    def test_leg_branch_barrier_rejects_invalid_distance_shape(self):
        with self.assertRaises(ValueError):
            leg_branch_exclusion_mask([0.1, 0.2], threshold=0.1)


if __name__ == "__main__":
    unittest.main()
