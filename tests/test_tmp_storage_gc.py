import ast
import os
import tempfile
import time
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class TestTmpStorageGC(unittest.TestCase):
    def test_ttl_removes_expired_files_and_nested_empty_dirs_preserving_keep_dirs(self):
        from falco3dgen.utils.tmp_storage_gc import enforce_tmp_retention

        with tempfile.TemporaryDirectory() as root:
            tmp_dir = os.path.join(root, "tmp")
            exports_dir = os.path.join(root, "exports")
            progress_dir = os.path.join(tmp_dir, "_progress")
            stale_rig = os.path.join(tmp_dir, "rig_deadbeef", "nested")
            fresh_dir = os.path.join(tmp_dir, "keep_sub")
            os.makedirs(progress_dir, exist_ok=True)
            os.makedirs(stale_rig, exist_ok=True)
            os.makedirs(fresh_dir, exist_ok=True)
            os.makedirs(exports_dir, exist_ok=True)

            old_file = os.path.join(stale_rig, "temp.fbx")
            fresh_file = os.path.join(fresh_dir, "recent.glb")
            export_file = os.path.join(exports_dir, "hero_unity.fbx")
            for p, sz in ((old_file, 2048), (fresh_file, 1024), (export_file, 4096)):
                with open(p, "wb") as f:
                    f.write(b"x" * sz)

            now = time.time()
            os.utime(old_file, (now - 4000, now - 4000))
            os.utime(fresh_file, (now - 10, now - 10))
            os.utime(export_file, (now - 10000, now - 10000))

            res = enforce_tmp_retention(
                tmp_dir=tmp_dir,
                max_age_sec=1800,
                max_mb=100.0,
                protect_recent_sec=180,
                keep_dirs=(progress_dir,),
                now=now,
            )
            self.assertEqual(res["ttl_deleted_files"], 1)
            self.assertFalse(os.path.exists(old_file))
            # Parent dir mtime changes on unlink; prune_empty_dirs must still remove rig_deadbeef
            self.assertFalse(os.path.exists(os.path.join(tmp_dir, "rig_deadbeef")))
            self.assertTrue(os.path.isdir(progress_dir))
            self.assertTrue(os.path.isfile(fresh_file))
            # User exports must never be touched
            self.assertTrue(os.path.isfile(export_file))

    def test_lru_disk_quota_evicts_oldest_first_and_respects_active_and_recent_guards(self):
        from falco3dgen.utils.tmp_storage_gc import ActivePathRegistry, enforce_tmp_retention

        with tempfile.TemporaryDirectory() as root:
            tmp_dir = os.path.join(root, "tmp")
            os.makedirs(tmp_dir, exist_ok=True)
            now = time.time()

            # 4 files of 1 MB each = 4 MB > 2 MB quota (target 85% = 1.7 MB)
            f_oldest = os.path.join(tmp_dir, "oldest.glb")
            f_protected = os.path.join(tmp_dir, "active_state.npz")
            f_mid = os.path.join(tmp_dir, "mid.glb")
            f_recent = os.path.join(tmp_dir, "brand_new.glb")

            payload = b"a" * (1024 * 1024)
            for idx, (fp, age) in enumerate([
                (f_oldest, 900),
                (f_protected, 800),
                (f_mid, 700),
                (f_recent, 30),
            ]):
                with open(fp, "wb") as f:
                    f.write(payload)
                os.utime(fp, (now - age, now - age))

            reg = ActivePathRegistry()
            with reg.track(f_protected):
                res = enforce_tmp_retention(
                    tmp_dir=tmp_dir,
                    max_age_sec=3600,
                    max_mb=2.0,
                    protect_recent_sec=180,
                    protected_prefixes=reg.snapshot(),
                    target_ratio=0.85,
                    now=now,
                )

            # Evicted oldest + mid -> remaining 2 MB (protected + recent)
            self.assertFalse(os.path.exists(f_oldest))
            self.assertFalse(os.path.exists(f_mid))
            self.assertTrue(os.path.exists(f_protected))
            self.assertTrue(os.path.exists(f_recent))
            self.assertEqual(res["quota_deleted_files"], 2)
            self.assertEqual(reg.snapshot(), set())

    def test_extra_dirs_swept_by_ttl(self):
        from falco3dgen.utils.tmp_storage_gc import enforce_tmp_retention

        with tempfile.TemporaryDirectory() as root:
            tmp_dir = os.path.join(root, "tmp")
            gradio_dir = os.path.join(root, "gradio_cache")
            os.makedirs(tmp_dir, exist_ok=True)
            os.makedirs(os.path.join(gradio_dir, "sub"), exist_ok=True)

            old_up = os.path.join(gradio_dir, "sub", "upload.png")
            with open(old_up, "wb") as f:
                f.write(b"123456")
            now = time.time()
            os.utime(old_up, (now - 5000, now - 5000))

            res = enforce_tmp_retention(
                tmp_dir=tmp_dir,
                max_age_sec=1800,
                max_mb=512.0,
                extra_dirs=(gradio_dir,),
                now=now,
            )
            self.assertEqual(res["ttl_deleted_files"], 1)
            self.assertFalse(os.path.exists(old_up))
            self.assertFalse(os.path.exists(os.path.join(gradio_dir, "sub")))

    def test_app_py_wires_rig_workdir_cleanup_quota_and_daemon(self):
        app_path = os.path.join(REPO_ROOT, "app.py")
        with open(app_path, "r", encoding="utf-8") as f:
            txt = f.read()
        ast.parse(txt)
        self.assertIn("from falco3dgen.utils.tmp_storage_gc import", txt)
        self.assertIn("start_background_tmp_gc(", txt)
        self.assertIn("shutil.rmtree(work_dir, ignore_errors=True)", txt)
        self.assertIn('"tmp_quota_mb"', txt)
        self.assertIn('"/tmp/gradio"', txt)


if __name__ == "__main__":
    unittest.main()
