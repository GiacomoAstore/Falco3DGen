import json
import os
import shutil
import tempfile
import unittest

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image
import trimesh

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _make_pbr_glb_trimesh(size: int = 512, with_occl: bool = True, with_albedo: bool = True) -> trimesh.Trimesh:
    img_rgba = Image.fromarray(np.full((size, size, 4), 200, dtype=np.uint8), mode="RGBA")
    img_rgb = Image.fromarray(np.full((size, size, 3), 128, dtype=np.uint8), mode="RGB")
    mat = trimesh.visual.material.PBRMaterial(
        name="Material_0",
        baseColorTexture=img_rgba if with_albedo else None,
        metallicRoughnessTexture=img_rgb,
        normalTexture=img_rgb,
        occlusionTexture=img_rgb if with_occl else None,
        alphaMode="OPAQUE",
    )
    mesh = trimesh.creation.box(extents=(0.5, 0.3, 1.4))
    uv = np.column_stack([
        (mesh.vertices[:, 0] - mesh.vertices[:, 0].min()) / 0.5,
        (mesh.vertices[:, 2] - mesh.vertices[:, 2].min()) / 1.4,
    ]).astype(np.float32)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
    return mesh


class TestPhaseF3QualityGateAndMeta(unittest.TestCase):
    def test_validate_extracted_glb_two_tier_gate(self):
        from falco3dgen.utils.aaa_pbr_baker import QualityGateError, validate_extracted_glb

        # Valid 512px complete PBR -> OK
        ok_mesh = _make_pbr_glb_trimesh(size=512, with_occl=True, with_albedo=True)
        res_ok = validate_extracted_glb(ok_mesh, texture_size_requested=512)
        self.assertTrue(res_ok["passed"])
        self.assertEqual(res_ok["status"], "ok")
        self.assertEqual(res_ok["warnings"], [])

        # Soft warning when occlusion missing or resolution < requested
        warn_mesh = _make_pbr_glb_trimesh(size=512, with_occl=False, with_albedo=True)
        res_warn = validate_extracted_glb(warn_mesh, texture_size_requested=4096)
        self.assertTrue(res_warn["passed"])
        self.assertEqual(res_warn["status"], "warning")
        self.assertTrue(any("occlusion" in w for w in res_warn["warnings"]))
        self.assertTrue(any("4096px" in w for w in res_warn["warnings"]))

        # Hard fail: empty mesh
        empty_mesh = trimesh.Trimesh(vertices=np.zeros((0, 3)), faces=np.zeros((0, 3), dtype=np.int32))
        with self.assertRaises(QualityGateError) as ctx_empty:
            validate_extracted_glb(empty_mesh, texture_size_requested=4096)
        self.assertIn("mesh vuota", str(ctx_empty.exception).lower())

        # Hard fail: NaN vertices
        nan_mesh = _make_pbr_glb_trimesh(size=256)
        nan_mesh.vertices[0, 0] = np.nan
        with self.assertRaises(QualityGateError) as ctx_nan:
            validate_extracted_glb(nan_mesh, texture_size_requested=256)
        self.assertIn("nan/inf", str(ctx_nan.exception).lower())

        # Hard fail: missing albedo
        no_alb = _make_pbr_glb_trimesh(size=256, with_albedo=False)
        with self.assertRaises(QualityGateError) as ctx_alb:
            validate_extracted_glb(no_alb, texture_size_requested=256)
        self.assertIn("albedo", str(ctx_alb.exception).lower())

    def test_extract_meta_security_and_sidecar_lookup(self):
        import app

        client = TestClient(app.app)
        tmp_work = tempfile.mkdtemp(prefix="f3_sec_", dir=app.TMP_DIR)
        outside_dir = tempfile.mkdtemp(prefix="f3_outside_")
        try:
            outside_glb = os.path.join(outside_dir, "secret.glb")
            with open(outside_glb, "wb") as f:
                f.write(b"glTF")

            symlink_glb = os.path.join(tmp_work, "escape_symlink.glb")
            try:
                os.symlink(outside_glb, symlink_glb)
                has_symlink = True
            except OSError:
                has_symlink = False

            non_glb = os.path.join(tmp_work, "notes.txt")
            with open(non_glb, "w", encoding="utf-8") as f:
                f.write("not a glb")

            valid_no_sidecar = os.path.join(tmp_work, "valid_no_sidecar.glb")
            _make_pbr_glb_trimesh(size=256).export(valid_no_sidecar)

            valid_with_sidecar = os.path.join(tmp_work, "valid_with_sidecar.glb")
            _make_pbr_glb_trimesh(size=256).export(valid_with_sidecar)
            with open(f"{valid_with_sidecar}.meta.json", "w", encoding="utf-8") as f:
                json.dump({
                    "baker_tier": "tier2_aaa_oom_2048",
                    "degraded": True,
                    "texture_size_requested": 4096,
                    "texture_size_used": 2048,
                    "normal_source": "aaa_high_to_low_rnm",
                    "ao_source": "aaa_geometric_cavity_dog",
                    "fallback_reason": "Simulated OOM downgrade",
                }, f)

            # 1. Path traversal ../ must be rejected with 400
            for bad_ref in (
                "../../etc/passwd.glb",
                "../exports/../../etc/passwd.glb",
                "../../../tests/fixtures/real_fixture_paperino.glb",
            ):
                r = client.get("/api/extract_meta", params={"glb_path": bad_ref})
                self.assertEqual(r.status_code, 400, f"Expected 400 for {bad_ref}, got {r.status_code}")

            # 2. Absolute path outside allowed_roots -> 400
            r_out = client.get("/api/extract_meta", params={"glb_path": outside_glb})
            self.assertEqual(r_out.status_code, 400)

            # 3. Symlink inside tmp pointing outside allowed_roots -> 400
            if has_symlink:
                r_sym = client.get("/api/extract_meta", params={"glb_path": symlink_glb})
                self.assertEqual(r_sym.status_code, 400)

            # 4. Non-.glb extension -> 400
            r_txt = client.get("/api/extract_meta", params={"glb_path": non_glb})
            self.assertEqual(r_txt.status_code, 400)

            # 5. Valid GLB with expired/missing sidecar -> explicit unavailable (Condition 2)
            r_miss = client.get("/api/extract_meta", params={"glb_path": valid_no_sidecar})
            self.assertEqual(r_miss.status_code, 200)
            d_miss = r_miss.json()
            self.assertFalse(d_miss["available"])
            self.assertEqual(d_miss["status"], "unavailable")
            self.assertEqual(d_miss["baker_tier"], "unavailable")
            self.assertIsNone(d_miss["degraded"])

            # 6. Valid GLB with sidecar -> returns metadata
            r_ok = client.get("/api/extract_meta", params={"glb_path": valid_with_sidecar})
            self.assertEqual(r_ok.status_code, 200)
            d_ok = r_ok.json()
            self.assertTrue(d_ok["available"])
            self.assertEqual(d_ok["baker_tier"], "tier2_aaa_oom_2048")
            self.assertTrue(d_ok["degraded"])
            self.assertEqual(d_ok["texture_size_used"], 2048)

            # 7. Gradio cached copy under /tmp/gradio/... maps back to TMP_DIR copy + sidecar
            os.makedirs("/tmp/gradio", exist_ok=True)
            gradio_subdir = tempfile.mkdtemp(prefix="f3_gradio_", dir="/tmp/gradio")
            try:
                gradio_cached_glb = os.path.join(gradio_subdir, "gradio_cached_sample.glb")
                canon_glb = os.path.join(app.TMP_DIR, "gradio_cached_sample.glb")
                shutil.copyfile(valid_with_sidecar, canon_glb)
                shutil.copyfile(f"{valid_with_sidecar}.meta.json", f"{canon_glb}.meta.json")
                shutil.copyfile(valid_with_sidecar, gradio_cached_glb)
                try:
                    r_gr = client.get("/api/extract_meta", params={"glb_path": gradio_cached_glb})
                    self.assertEqual(r_gr.status_code, 200)
                    d_gr = r_gr.json()
                    self.assertTrue(d_gr["available"])
                    self.assertEqual(d_gr["baker_tier"], "tier2_aaa_oom_2048")
                finally:
                    for p in (canon_glb, f"{canon_glb}.meta.json"):
                        if os.path.exists(p):
                            os.remove(p)

                # 8. Orphan /tmp/gradio/<hash>/x.glb WITHOUT canonical copy in TMP_DIR -> MUST be rejected (400 / ValueError)
                orphan_gradio_glb = os.path.join(gradio_subdir, "orphan_only_in_gradio.glb")
                shutil.copyfile(valid_with_sidecar, orphan_gradio_glb)
                with self.assertRaises(ValueError):
                    app._resolve_glb_input(orphan_gradio_glb)
                r_orphan = client.get("/api/extract_meta", params={"glb_path": orphan_gradio_glb})
                self.assertEqual(r_orphan.status_code, 400)
            finally:
                shutil.rmtree(gradio_subdir, ignore_errors=True)
        finally:
            shutil.rmtree(tmp_work, ignore_errors=True)
            shutil.rmtree(outside_dir, ignore_errors=True)

    def test_validate_extracted_glb_clean_status_ok(self):
        from falco3dgen.utils.aaa_pbr_baker import validate_extracted_glb

        clean_mesh = _make_pbr_glb_trimesh(size=256)
        rep = validate_extracted_glb(clean_mesh, texture_size_requested=256)
        self.assertTrue(rep["passed"])
        self.assertEqual(rep["status"], "ok")
        self.assertEqual(rep["zero_area_faces"], 0)
        self.assertEqual(rep["warnings"], [])

    def test_manifest_propagates_sidecar_or_explicit_unavailable(self):
        from falco3dgen.utils.rig_and_animate import find_blender_executable, run_rig_and_animate

        if not find_blender_executable():
            self.skipTest("Blender executable not installed")

        tmp_root = tempfile.mkdtemp(prefix="f3_manifest_", dir=os.path.join(REPO_ROOT, "tmp"))
        exp_root = os.path.join(tmp_root, "fake_exports")
        os.makedirs(exp_root, exist_ok=True)
        try:
            glb_with = os.path.join(tmp_root, "with_meta.glb")
            _make_pbr_glb_trimesh(size=256).export(glb_with)
            with open(f"{glb_with}.meta.json", "w", encoding="utf-8") as f:
                json.dump({
                    "baker_tier": "tier3_ovoxel_fallback",
                    "degraded": True,
                    "texture_size_requested": 4096,
                    "texture_size_used": 2048,
                    "normal_source": "fallback_albedo_approx",
                    "ao_source": "fallback_albedo_approx",
                    "fallback_reason": "Fallback Tier 3: normal/AO approssimate (test)",
                    "quality_gate": {"passed": True, "status": "warning", "warnings": ["test"]},
                }, f)

            res1 = run_rig_and_animate(
                input_glb=glb_with,
                output_dir=os.path.join(tmp_root, "work1"),
                exports_dir=exp_root,
                prefix="p1",
                rig_type="prop",
                animation="none",
                model_name="F3_WithMeta",
            )
            for sub in ("unity", "blender"):
                mp = os.path.join(exp_root, "F3_WithMeta", sub, "F3_WithMeta_manifest.json")
                with open(mp, "r", encoding="utf-8") as f:
                    m = json.load(f)
                self.assertIsInstance(m["extraction_report"], dict)
                self.assertEqual(m["baker_tier"], "tier3_ovoxel_fallback")
                self.assertTrue(m["degraded"])
                self.assertEqual(m["normal_source"], "fallback_albedo_approx")
                self.assertEqual(m["ao_source"], "fallback_albedo_approx")

            glb_without = os.path.join(tmp_root, "without_meta.glb")
            _make_pbr_glb_trimesh(size=256).export(glb_without)
            res2 = run_rig_and_animate(
                input_glb=glb_without,
                output_dir=os.path.join(tmp_root, "work2"),
                exports_dir=exp_root,
                prefix="p2",
                rig_type="prop",
                animation="none",
                model_name="F3_MissingMeta",
            )
            for sub in ("unity", "blender"):
                mp = os.path.join(exp_root, "F3_MissingMeta", sub, "F3_MissingMeta_manifest.json")
                with open(mp, "r", encoding="utf-8") as f:
                    m = json.load(f)
                self.assertEqual(m["extraction_report"], "unavailable")
                self.assertEqual(m["baker_tier"], "unavailable")
                self.assertIsNone(m["degraded"])
                self.assertTrue(m.get("extraction_report_reason"))
                self.assertEqual(m["normal_source"], "unavailable")
                self.assertEqual(m["ao_source"], "unavailable")
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)

    def test_ui_has_baker_badge_banner_and_no_unrequested_presets(self):
        with open(os.path.join(REPO_ROOT, "index.html"), "r", encoding="utf-8") as f:
            html_txt = f.read()
        self.assertIn('id="baker-status-badge"', html_txt)
        self.assertIn('id="fault-inject-banner"', html_txt)
        self.assertIn("Stato baker non disponibile", html_txt)
        self.assertIn("Fallback Tier 3: normal/AO approssimate", html_txt)
        self.assertIn("Modalità test fault-injection attiva", html_txt)
        self.assertNotIn("Game Ready: 80k", html_txt)
        self.assertNotIn("Light/Prop: 30k", html_txt)


if __name__ == "__main__":
    unittest.main()
