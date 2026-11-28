import inspect
import json
import os
import re
import struct
import subprocess
import tempfile
import unittest

from falco3dgen.utils import rig_and_animate as rna


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CANONICAL_TPOSE_GLB = os.path.join(
    REPO_ROOT, "tests", "fixtures", "fixture_canonical_tpose.glb"
)
APP_PY = os.path.join(REPO_ROOT, "app.py")
INDEX_HTML = os.path.join(REPO_ROOT, "index.html")
EXPECTED_ALL_STANDARD_CLIPS = ["idle", "walk", "run", "jump", "crouch", "combat", "wave", "spin"]


def _read_glb_json(glb_path: str) -> dict:
    with open(glb_path, "rb") as f:
        data = f.read()
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError(f"Invalid GLB magic: {hex(magic)}")
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A:
        raise ValueError(f"Expected JSON chunk, got {hex(chunk_type)}")
    return json.loads(data[20 : 20 + chunk_len].decode("utf-8"))


def _inspect_blend_nla(blend_path: str) -> dict:
    py_expr = (
        "import bpy, json; "
        f"bpy.ops.wm.open_mainfile(filepath={blend_path!r}); "
        "arm = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]; "
        "trks = arm.animation_data.nla_tracks if arm.animation_data else []; "
        "print('NLA_JSON:' + json.dumps({'tracks': [t.name for t in trks], 'unmuted': [t.name for t in trks if not t.mute], 'bones': [b.name for b in arm.data.bones]}))"
    )
    proc = subprocess.run(
        ["blender", "--background", "--python-expr", py_expr],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Blender failed: {proc.stdout}\n{proc.stderr}")
    for line in proc.stdout.splitlines():
        if line.startswith("NLA_JSON:"):
            return json.loads(line.split("NLA_JSON:", 1)[1])
    raise RuntimeError(f"Missing NLA_JSON marker in output:\n{proc.stdout}")


class TestPhaseG1ClipIntegrity(unittest.TestCase):
    def test_all_defaults_are_all_standard_and_rebake_forwards_extra_rig(self):
        sig = inspect.signature(rna.run_rig_and_animate)
        self.assertEqual(sig.parameters["animation"].default, "all_standard")

        with open(os.path.join(REPO_ROOT, "falco3dgen", "utils", "blender_rig_pipeline.py"), "r", encoding="utf-8") as f:
            brp_src = f.read()
        self.assertIn('--animation", choices=ANIMATION_PRESETS, default="all_standard"', brp_src)

        with open(APP_PY, "r", encoding="utf-8") as f:
            app_src = f.read()
        self.assertEqual(app_src.count('payload.get("animation") or "all_standard"'), 2)
        rebake_slice = app_src[app_src.index("def api_rebake_animation") : app_src.index("def api_skeleton_propose")]
        self.assertIn('payload.get("include_fingers", False)', rebake_slice)
        self.assertIn('payload.get("include_face_rig", False)', rebake_slice)
        self.assertIn("include_fingers=include_fingers", rebake_slice)
        self.assertIn("include_face_rig=include_face_rig", rebake_slice)

        with open(INDEX_HTML, "r", encoding="utf-8") as f:
            html_src = f.read()
        rebake_js = html_src[html_src.index("async function rebakeAnimation") : html_src.index("let activeTargetEngine")]
        self.assertIn("|| 'all_standard'", rebake_js)
        self.assertIn("include_fingers: includeFingers", rebake_js)
        self.assertIn("include_face_rig: includeFaceRig", rebake_js)

    def test_default_all_standard_exports_and_rebakes_8_clips_and_52_bones(self):
        if not os.path.isfile(CANONICAL_TPOSE_GLB):
            self.skipTest(f"Missing fixture GLB: {CANONICAL_TPOSE_GLB}")

        with tempfile.TemporaryDirectory() as tmp_out:
            # Step A: Full rig without passing `animation` (exercises default `all_standard`)
            res1 = rna.run_rig_and_animate(
                input_glb=CANONICAL_TPOSE_GLB,
                output_dir=tmp_out,
                exports_dir=None,
                prefix="g1_tpose_52",
                rig_type="humanoid",
                include_fingers=True,
                include_face_rig=True,
            )
            m1 = res1["manifest_data"]
            self.assertEqual(m1["animation"], "all_standard")
            self.assertEqual(m1["clips_baked"], EXPECTED_ALL_STANDARD_CLIPS)
            self.assertEqual(len(m1["bones"]), 52)
            self.assertEqual(len(m1["finger_bones"]), 30)
            self.assertEqual(len(m1["face_bones"]), 3)
            self.assertEqual(len(m1["blendshapes"]), 5)
            self.assertTrue(m1["rig_integrity"]["passed"], m1["rig_integrity"])

            gltf1 = _read_glb_json(res1["animated_glb"])
            self.assertEqual(len(gltf1.get("animations", [])), 8)

            nla1 = _inspect_blend_nla(res1["blender_blend"])
            self.assertEqual(nla1["tracks"], EXPECTED_ALL_STANDARD_CLIPS)
            self.assertEqual(nla1["unmuted"], ["walk"])
            self.assertEqual(len(nla1["bones"]), 52)

            # Step B: Fast re-bake without passing `animation` (exercises default + 52 bones + 5 blendshapes preservation)
            with tempfile.TemporaryDirectory() as tmp_rebake:
                res2 = rna.run_rig_and_animate(
                    input_glb=res1["animated_glb"],
                    output_dir=tmp_rebake,
                    exports_dir=None,
                    prefix="g1_rebake_52",
                    rig_type="humanoid",
                    rebake_only=True,
                    include_fingers=True,
                    include_face_rig=True,
                )
                m2 = res2["manifest_data"]
                self.assertEqual(m2["animation"], "all_standard")
                self.assertEqual(m2["clips_baked"], EXPECTED_ALL_STANDARD_CLIPS)
                self.assertEqual(len(m2["bones"]), 52)
                self.assertEqual(len(m2["finger_bones"]), 30)
                self.assertEqual(len(m2["face_bones"]), 3)
                self.assertEqual(len(m2["blendshapes"]), 5)
                self.assertTrue(m2["rig_integrity"]["passed"], m2["rig_integrity"])

                gltf2 = _read_glb_json(res2["animated_glb"])
                self.assertEqual(len(gltf2.get("animations", [])), 8)

                nla2 = _inspect_blend_nla(res2["blender_blend"])
                self.assertEqual(nla2["tracks"], EXPECTED_ALL_STANDARD_CLIPS)
                self.assertEqual(nla2["unmuted"], ["walk"])
                self.assertEqual(len(nla2["bones"]), 52)


if __name__ == "__main__":
    unittest.main()
