import unittest

from falco3dgen.utils.mocap_retargeter import _custom_clip_timing, _in_place_root_delta


class TestMocapRootMotion(unittest.TestCase):
    def test_in_place_removes_horizontal_motion_and_keeps_vertical_motion(self):
        self.assertEqual(_in_place_root_delta((1.25, -0.75, 0.2)), (0.0, 0.0, 0.2))

    def test_custom_clip_speed_scales_duration_without_truncating_the_clip(self):
        source_duration, source_frames = _custom_clip_timing(60, 30, 1.0)
        slow_duration, slow_frames = _custom_clip_timing(60, 30, 0.5)
        fast_duration, fast_frames = _custom_clip_timing(60, 30, 2.0)
        half_second_duration, _ = _custom_clip_timing(30, 30, 1.0)
        self.assertEqual(source_duration, 60)
        self.assertEqual(source_frames, list(range(61)))
        self.assertEqual(half_second_duration, 30)
        self.assertEqual(slow_duration, 120)
        self.assertEqual(slow_frames[-1], slow_duration)
        self.assertEqual(fast_duration, 30)
        self.assertEqual(fast_frames[-1], fast_duration)


if __name__ == "__main__":
    unittest.main()
