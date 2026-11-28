import os
import types
import unittest
from unittest.mock import patch

import torch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _dummy_mesh_and_pipe():
    mesh = types.SimpleNamespace(
        vertices=torch.zeros((3, 3)),
        faces=torch.zeros((1, 3), dtype=torch.int32),
        attrs=torch.zeros((1, 6)),
        coords=torch.zeros((1, 4), dtype=torch.int32),
    )
    pipe = types.SimpleNamespace(pbr_attr_layout={"base_color": slice(0, 3)})
    return mesh, pipe


class TestPhaseF2BakerResilience(unittest.TestCase):
    def test_fault_injection_requires_explicit_allow_flag(self):
        from falco3dgen.utils.aaa_pbr_baker import get_active_fault_injection

        with patch.dict(os.environ, {"FALCO_ALLOW_TEST_FAULT_INJECT": "0", "FALCO_BAKER_FAULT_INJECT": "oom_4096"}, clear=False):
            self.assertIsNone(get_active_fault_injection())

        with patch.dict(os.environ, {"FALCO_ALLOW_TEST_FAULT_INJECT": "1", "FALCO_BAKER_FAULT_INJECT": "unknown"}, clear=False):
            self.assertIsNone(get_active_fault_injection())

        for mode in ("oom_4096", "remesh_error", "tier3_ovoxel"):
            with patch.dict(os.environ, {"FALCO_ALLOW_TEST_FAULT_INJECT": "1", "FALCO_BAKER_FAULT_INJECT": mode}, clear=False):
                self.assertEqual(get_active_fault_injection(), mode)

        compose_path = os.path.join(REPO_ROOT, "docker-compose.yml")
        with open(compose_path, "r", encoding="utf-8") as f:
            compose_txt = f.read()
        self.assertIn('FALCO_ALLOW_TEST_FAULT_INJECT: "${FALCO_ALLOW_TEST_FAULT_INJECT:-0}"', compose_txt)
        self.assertIn('FALCO_BAKER_FAULT_INJECT: "${FALCO_BAKER_FAULT_INJECT:-}"', compose_txt)

    def test_resilience_tiers_error_to_action_matrix(self):
        import app
        from falco3dgen.utils.aaa_pbr_baker import BakerRemeshError, BakerUVError

        mesh, pipe = _dummy_mesh_and_pipe()

        # 1. Tier 1 normal 4K
        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", return_value="GLB_T1") as m_aaa:
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe, fault_inject=None)
        self.assertEqual(glb, "GLB_T1")
        self.assertEqual(meta["baker_tier"], "tier1_aaa_full")
        self.assertFalse(meta["degraded"])
        self.assertEqual(meta["texture_size_used"], 4096)
        self.assertEqual(meta["normal_source"], "aaa_high_to_low_rnm")
        self.assertEqual(meta["ao_source"], "aaa_geometric_cavity_dog")
        self.assertEqual(m_aaa.call_count, 1)

        # 2. Condition 3: transient OOM at 4096 -> ONE retry at 4096 succeeds without downgrade
        calls = []
        def _transient_oom(**kwargs):
            calls.append((kwargs["texture_size"], kwargs["remesh"]))
            if len(calls) == 1:
                raise torch.cuda.OutOfMemoryError("transient 4k oom")
            return "GLB_RETRY_4K"

        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", side_effect=_transient_oom), \
             patch.object(app, "_release_host_ram") as m_flush:
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe)
        self.assertEqual(glb, "GLB_RETRY_4K")
        self.assertEqual(calls, [(4096, True), (4096, True)])
        self.assertEqual(meta["baker_tier"], "tier1_aaa_oom_retry")
        self.assertFalse(meta["degraded"])
        self.assertTrue(meta["oom_retried"])
        self.assertEqual(meta["texture_size_used"], 4096)
        self.assertGreaterEqual(m_flush.call_count, 1)

        # 3. Persistent OOM at 4096 (initial + retry fail) -> Tier 2a at 2048
        calls.clear()
        def _persistent_oom(**kwargs):
            calls.append((kwargs["texture_size"], kwargs["remesh"]))
            if kwargs["texture_size"] > 2048:
                raise torch.cuda.OutOfMemoryError("persistent 4k oom")
            return "GLB_2048"

        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", side_effect=_persistent_oom), \
             patch.object(app, "_release_host_ram"):
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe)
        self.assertEqual(glb, "GLB_2048")
        self.assertEqual(calls, [(4096, True), (4096, True), (2048, True)])
        self.assertEqual(meta["baker_tier"], "tier2_aaa_oom_2048")
        self.assertTrue(meta["degraded"])
        self.assertEqual(meta["texture_size_requested"], 4096)
        self.assertEqual(meta["texture_size_used"], 2048)
        self.assertEqual(meta["normal_source"], "aaa_high_to_low_rnm")

        # 4. Injected oom_4096 deterministically goes through retry to Tier 2a 2048
        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", return_value="GLB_FI_2048") as m_aaa, \
             patch.object(app, "_release_host_ram"):
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe, fault_inject="oom_4096")
        self.assertEqual(glb, "GLB_FI_2048")
        self.assertEqual(meta["baker_tier"], "tier2_aaa_oom_2048")
        self.assertTrue(meta["degraded"])
        self.assertEqual(m_aaa.call_args.kwargs["texture_size"], 2048)

        # 5. BakerRemeshError -> Tier 2b remesh=False preserving 4096px
        calls.clear()
        def _remesh_fail(**kwargs):
            calls.append((kwargs["texture_size"], kwargs["remesh"]))
            if kwargs["remesh"]:
                raise BakerRemeshError("DC failed")
            return "GLB_NOREMESH_4K"

        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", side_effect=_remesh_fail), \
             patch.object(app, "_release_host_ram"):
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe)
        self.assertEqual(glb, "GLB_NOREMESH_4K")
        self.assertEqual(calls, [(4096, True), (4096, False)])
        self.assertEqual(meta["baker_tier"], "tier2_aaa_no_remesh")
        self.assertTrue(meta["degraded"])
        self.assertFalse(meta["remesh_used"])
        self.assertEqual(meta["texture_size_used"], 4096)

        # 6. BakerUVError -> Tier 2b fails -> Tier 3 o_voxel with explicit approx normal/ao marker
        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", side_effect=BakerUVError("UV failed")), \
             patch.object(app.o_voxel.postprocess, "to_glb", return_value="GLB_T3") as m_ov, \
             patch.object(app, "_release_host_ram"):
            glb, meta = app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe)
        self.assertEqual(glb, "GLB_T3")
        self.assertEqual(meta["baker_tier"], "tier3_ovoxel_fallback")
        self.assertTrue(meta["degraded"])
        self.assertEqual(meta["normal_source"], "fallback_albedo_approx")
        self.assertEqual(meta["ao_source"], "fallback_albedo_approx")
        self.assertIn("normal/AO approssimate", meta["fallback_reason"])
        self.assertEqual(m_ov.call_args.kwargs["texture_size"], 2048)

        # 7. Tier 3 failure propagates exception (no silent swallow)
        with patch("falco3dgen.utils.aaa_pbr_baker.to_glb_aaa", side_effect=RuntimeError("boom")), \
             patch.object(app.o_voxel.postprocess, "to_glb", side_effect=RuntimeError("t3_boom")), \
             patch.object(app, "_release_host_ram"):
            with self.assertRaises(RuntimeError):
                app._extract_mesh_with_resilience(mesh, 1536, 250000, 4096, pipe)


if __name__ == "__main__":
    unittest.main()
