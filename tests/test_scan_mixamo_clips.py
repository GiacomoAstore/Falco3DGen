import json
import tempfile
import unittest
from pathlib import Path

from scripts.scan_mixamo_clips import (
    classify_clip,
    normalize_slug,
    resolve_catalog_clip,
    write_catalog,
)


class TestScanMixamoClips(unittest.TestCase):
    def test_normalize_slug(self):
        self.assertEqual(normalize_slug("Fast Run"), "fast_run")
        self.assertEqual(normalize_slug("Falling (1)"), "falling_1")

    def test_empty_catalog_is_honest(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "animazioni_mixamo"
            output = source / "index.json"
            payload = write_catalog(source, output)
            self.assertEqual(payload["scan_summary"]["fbx_count"], 0)
            self.assertFalse(payload["redistributable"])
            self.assertTrue(output.is_file())
            json.loads(output.read_text(encoding="utf-8"))

    def test_normalized_and_duplicate_clips(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td)
            (source / "Fast Run.fbx").write_bytes(b"x" * 100)
            (source / "fast_run.fbx").write_bytes(b"x" * 100)
            payload = write_catalog(source, source / "index.json")
            self.assertEqual(payload["scan_summary"]["fbx_count"], 2)
            self.assertIn("fast_run", payload["scan_summary"]["duplicate_slugs"])
            self.assertEqual(classify_clip("fast_run")["kind"], "loop")

    def test_resolve_catalog_clip_requires_catalog_entry(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "animazioni_mixamo"
            root.mkdir()
            clip_path = root / "Idle.fbx"
            clip_path.write_bytes(b"fbx")
            entry, resolved = resolve_catalog_clip(root, "Idle.fbx")
            self.assertEqual(entry["kind"], "loop")
            self.assertEqual(resolved, clip_path.resolve())

            outside_path = Path(td) / "secret.fbx"
            outside_path.write_bytes(b"not a catalog clip")
            with self.assertRaises(ValueError):
                resolve_catalog_clip(root, "../secret.fbx")

