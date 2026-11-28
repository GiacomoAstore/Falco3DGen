import ast
import inspect
import os
import re
import threading
import time
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class TestPhaseAVramHandsSemaphore(unittest.TestCase):
    def test_gpu_semaphore_mutual_exclusion_telemetry_and_busy_error(self):
        from falco3dgen.utils.gpu_semaphore import GpuBusyError, GpuExecutionGate

        with self.assertRaises(ValueError):
            GpuExecutionGate(max_concurrent=0)

        gate = GpuExecutionGate(max_concurrent=1)
        idle_st = gate.status()
        self.assertFalse(idle_st["gpu_busy"])
        self.assertIsNone(idle_st["gpu_active_job"])
        self.assertEqual(idle_st["gpu_waiting"], 0)
        self.assertEqual(idle_st["gpu_max_concurrent"], 1)
        self.assertFalse(gate.locked())

        # Concurrent stress across 6 worker threads: active count must never exceed 1.
        counter_lock = threading.Lock()
        active_now = 0
        max_seen = 0
        errors = []

        def _worker(idx: int) -> None:
            nonlocal active_now, max_seen
            try:
                with gate.acquire_job(f"job_{idx}"):
                    st = gate.status()
                    if not st["gpu_busy"] or st["gpu_active_job"] != f"job_{idx}":
                        errors.append(f"Unexpected status during job_{idx}: {st}")
                    with counter_lock:
                        active_now += 1
                        if active_now > max_seen:
                            max_seen = active_now
                    time.sleep(0.03)
                    with counter_lock:
                        active_now -= 1
            except Exception as exc:
                errors.append(repr(exc))

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
            self.assertFalse(t.is_alive(), "Worker thread timed out")

        self.assertEqual(errors, [])
        self.assertEqual(max_seen, 1)
        self.assertFalse(gate.is_busy)
        self.assertEqual(gate.waiting_count, 0)

        # Busy error and clean exception release.
        entered = threading.Event()
        release_holder = threading.Event()

        def _long_holder() -> None:
            with gate.acquire_job("generate_3d"):
                entered.set()
                release_holder.wait(timeout=5.0)

        holder_thread = threading.Thread(target=_long_holder)
        holder_thread.start()
        self.assertTrue(entered.wait(timeout=2.0))
        try:
            busy_st = gate.status()
            self.assertTrue(busy_st["gpu_busy"])
            self.assertEqual(busy_st["gpu_active_job"], "generate_3d")
            self.assertTrue(gate.locked())

            with self.assertRaises(GpuBusyError) as ctx:
                with gate.try_acquire_job("clean_cache", timeout=0.05):
                    pass
            self.assertIn("generate_3d", str(ctx.exception))
        finally:
            release_holder.set()
            holder_thread.join(timeout=5.0)

        # Exception inside job must still release the semaphore completely.
        with self.assertRaises(RuntimeError):
            with gate.acquire_job("failing_job"):
                self.assertEqual(gate.active_job, "failing_job")
                raise RuntimeError("boom")
        self.assertFalse(gate.is_busy)
        self.assertIsNone(gate.active_job)

        # Legacy `with gate:` compatibility.
        with gate:
            self.assertTrue(gate.locked())
            self.assertEqual(gate.active_job, "gpu_job")
        self.assertFalse(gate.locked())

    def test_low_vram_safe_by_default_config(self):
        compose_path = os.path.join(REPO_ROOT, "docker-compose.yml")
        with open(compose_path, "r", encoding="utf-8") as f:
            compose_txt = f.read()
        self.assertIn('LOW_VRAM: "1"', compose_txt)
        self.assertIn("--low_vram", compose_txt)

        app_path = os.path.join(REPO_ROOT, "app.py")
        with open(app_path, "r", encoding="utf-8") as f:
            app_txt = f.read()
        self.assertIn('LOW_VRAM = os.environ.get("LOW_VRAM", "1")', app_txt)
        self.assertIn('os.environ.get("LOW_VRAM", "1")', app_txt)
        self.assertIn("--no_low_vram", app_txt)
        self.assertIn('GpuExecutionGate(max_concurrent=1)', app_txt)
        self.assertIn('try_acquire_job("clean_cache"', app_txt)
        self.assertIn('status_code=409', app_txt)
        # Ensure _run_3d_generation_impl doesn't recursively acquire _gpu_lock via purge_system_cache
        self.assertIn('_purge_system_cache_impl(scope="tmp", max_age_sec=max_age_sec)', app_txt)

    def test_legacy_destructive_hand_grafting_removed(self):
        from falco3dgen.utils.rig_and_animate import run_rig_and_animate

        self.assertFalse(os.path.isdir(os.path.join(REPO_ROOT, "falco3dgen", "anatomy")))

        sig = inspect.signature(run_rig_and_animate)
        self.assertNotIn("refine_hands", sig.parameters)

        blender_script = os.path.join(REPO_ROOT, "falco3dgen", "utils", "blender_rig_pipeline.py")
        with open(blender_script, "r", encoding="utf-8") as f:
            bs_txt = f.read()
        self.assertNotIn("--refine_hands", bs_txt)

        app_path = os.path.join(REPO_ROOT, "app.py")
        with open(app_path, "r", encoding="utf-8") as f:
            app_txt = f.read()
        self.assertNotIn("refine_hands", app_txt)
        self.assertNotIn("FlowAB2GuidanceIntervalSampler", app_txt)
        self.assertNotIn("/api/generate_multiview", app_txt)
        # Verify AST parses cleanly
        ast.parse(app_txt)

        html_path = os.path.join(REPO_ROOT, "index.html")
        with open(html_path, "r", encoding="utf-8") as f:
            html_txt = f.read()
        self.assertIsNone(re.search(r'<input[^>]*id="refine-hands-check"[^>]*>', html_txt))
        for opt_id in ("include-fingers-check", "include-face-check"):
            m = re.search(rf'<input[^>]*id="{opt_id}"[^>]*>', html_txt)
            self.assertIsNotNone(m, f"#{opt_id} missing from index.html")
            self.assertNotIn("checked", m.group(0).lower())


if __name__ == "__main__":
    unittest.main()
