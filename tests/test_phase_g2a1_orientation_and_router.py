"""
Phase G2a-1 Permanent Regression & Acceptance Suite:
1. Production .glb router validation against gt_manifest.json (15 tuning + 4 held-out).
2. Explicit up_axis sidecar ('pipeline_meta'), glTF Y-up spec ('gltf_spec'), and narrow 'heuristic_zup_guard'.
3. Long horizontal Y-up creatures (snake, crocodile, dragon - centered and ground-resting) must NEVER mis-rotate.
4. Anti-false-rejection humanoid variants (closed legs, soldier, long cloak, hand on hip, crossed arms).
5. Independent unseen procedural + real model benchmark (reported without retuning).
6. Lightweight mannequin facing consistency across .blend / .fbx / .glb + --flip_facing + visible legacy_bbox fallback.
7. Non-humanoid facing detection non-regression across all 8 non-humanoid fixtures.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import trimesh

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import RiggingEngineV2, estimate_humanoid_joints
from falco3dgen.rigging.curve_skeleton import detect_facing_direction_with_meta
from falco3dgen.rigging.skeleton_graph import from_humanoid_joints_dict

FIXTURES_DIR = os.path.join(REPO_ROOT, "tests", "fixtures")
HELD_OUT_DIR = os.path.join(FIXTURES_DIR, "held_out")
MANIFEST_PATH = os.path.join(FIXTURES_DIR, "gt_manifest.json")


def _load_zup_parts(parts):
    return trimesh.util.concatenate(parts)


def _export_zup_as_gltf_yup_glb(zup_mesh: trimesh.Trimesh, out_path: str, ground_at_y0: bool = False):
    """Rotate a Z-up mesh (-90 deg X) into standard glTF Y-up (+X right, +Y up, +Z front) and export GLB."""
    m = zup_mesh.copy()
    rot = np.array([
        [1.0,  0.0, 0.0, 0.0],
        [0.0,  0.0, 1.0, 0.0],
        [0.0, -1.0, 0.0, 0.0],
        [0.0,  0.0, 0.0, 1.0],
    ], dtype=np.float64)
    m.apply_transform(rot)
    if ground_at_y0:
        min_y = float(m.bounds[0][1])
        m.apply_translation([0.0, -min_y, 0.0])
    else:
        cy = 0.5 * float(m.bounds[0][1] + m.bounds[1][1])
        m.apply_translation([0.0, -cy, 0.0])
    m.export(out_path)
    return out_path


def _cyl(r, p1, p2):
    p1 = np.asarray(p1, dtype=np.float64)
    p2 = np.asarray(p2, dtype=np.float64)
    vec = p2 - p1
    length = float(np.linalg.norm(vec))
    if length < 1e-4:
        return trimesh.creation.icosphere(subdivisions=2, radius=r).apply_translation(p1)
    c = trimesh.creation.cylinder(radius=r, height=length, sections=14)
    c.apply_transform(trimesh.geometry.align_vectors([0.0, 0.0, 1.0], vec / length))
    c.apply_translation(0.5 * (p1 + p2))
    return c


def _sph(r, c):
    s = trimesh.creation.icosphere(subdivisions=2, radius=r)
    s.apply_translation(c)
    return s


def _box(ext, c):
    b = trimesh.creation.box(extents=ext)
    b.apply_translation(c)
    return b


def build_humanoid_variant(variant: str = "canonical", feet_facing_plus_y: bool = False, foot_y_offset: float = 0.07) -> trimesh.Trimesh:
    """Build lightweight procedural Z-up humanoid variants (~1.8m tall, front = -Y unless feet_facing_plus_y)."""
    sign = 1.0 if feet_facing_plus_y else -1.0
    parts = [
        _box([0.26, 0.16, 0.56], [0.0, 0.0, 1.12]),  # torso
        _sph(0.11, [0.0, 0.02 * sign * (1.0 if foot_y_offset > 0 else 0.0), 1.66]),  # head + subtle chin
        _cyl(0.055, [0.0, 0.0, 1.40], [0.0, 0.0, 1.56]),  # neck
    ]
    if variant == "closed_legs_statue":
        # Touching inner thighs / narrow stance (like bronze statue)
        parts.extend([
            _cyl(0.068, [0.072, 0.0, 0.84], [0.062, 0.0, 0.06]),
            _cyl(0.068, [-0.072, 0.0, 0.84], [-0.062, 0.0, 0.06]),
            _box([0.09, 0.23, 0.06], [0.062, 0.07 * sign, 0.03]),
            _box([0.09, 0.23, 0.06], [-0.062, 0.07 * sign, 0.03]),
            # Left arm down, right arm hand on hip
            _cyl(0.045, [0.16, 0.0, 1.35], [0.22, 0.0, 0.80]),
            _cyl(0.045, [-0.16, 0.0, 1.35], [-0.30, 0.0, 1.10]),
            _cyl(0.042, [-0.30, 0.0, 1.10], [-0.13, 0.0, 0.88]),
        ])
    elif variant == "soldier_attention":
        parts.extend([
            _cyl(0.068, [0.075, 0.0, 0.84], [0.070, 0.0, 0.06]),
            _cyl(0.068, [-0.075, 0.0, 0.84], [-0.070, 0.0, 0.06]),
            _box([0.09, 0.23, 0.06], [0.070, 0.07 * sign, 0.03]),
            _box([0.09, 0.23, 0.06], [-0.070, 0.07 * sign, 0.03]),
            _cyl(0.045, [0.16, 0.0, 1.35], [0.22, 0.0, 0.78]),
            _cyl(0.045, [-0.16, 0.0, 1.35], [-0.22, 0.0, 0.78]),
        ])
    elif variant == "long_cloak":
        parts.extend([
            _cyl(0.07, [0.09, 0.0, 0.84], [0.09, 0.0, 0.06]),
            _cyl(0.07, [-0.09, 0.0, 0.84], [-0.09, 0.0, 0.06]),
            _box([0.09, 0.22, 0.06], [0.09, 0.07 * sign, 0.03]),
            _box([0.09, 0.22, 0.06], [-0.09, 0.07 * sign, 0.03]),
            # Flowing rear cloak down to calf height
            _box([0.42, 0.08, 1.05], [0.0, -0.14 * sign, 0.78]),
            _cyl(0.048, [0.16, 0.0, 1.35], [0.56, 0.0, 1.00]),
            _cyl(0.048, [-0.16, 0.0, 1.35], [-0.56, 0.0, 1.00]),
        ])
    elif variant == "hand_on_hip":
        parts.extend([
            _cyl(0.07, [0.10, 0.0, 0.84], [0.10, 0.0, 0.06]),
            _cyl(0.07, [-0.10, 0.0, 0.84], [-0.10, 0.0, 0.06]),
            _box([0.09, 0.22, 0.06], [0.10, 0.07 * sign, 0.03]),
            _box([0.09, 0.22, 0.06], [-0.10, 0.07 * sign, 0.03]),
            _cyl(0.048, [0.16, 0.0, 1.35], [0.58, 0.0, 1.28]),
            _cyl(0.048, [-0.16, 0.0, 1.35], [-0.34, 0.0, 1.12]),
            _cyl(0.045, [-0.34, 0.0, 1.12], [-0.13, 0.0, 0.86]),
        ])
    elif variant == "crossed_arms":
        parts.extend([
            _cyl(0.07, [0.10, 0.0, 0.84], [0.10, 0.0, 0.06]),
            _cyl(0.07, [-0.10, 0.0, 0.84], [-0.10, 0.0, 0.06]),
            _box([0.09, 0.22, 0.06], [0.10, 0.07 * sign, 0.03]),
            _box([0.09, 0.22, 0.06], [-0.10, 0.07 * sign, 0.03]),
            _cyl(0.048, [0.16, 0.0, 1.35], [0.28, 0.10 * sign, 1.10]),
            _cyl(0.045, [0.28, 0.10 * sign, 1.10], [-0.14, 0.14 * sign, 1.12]),
            _cyl(0.048, [-0.16, 0.0, 1.35], [-0.28, 0.10 * sign, 1.05]),
            _cyl(0.045, [-0.28, 0.10 * sign, 1.05], [0.14, 0.14 * sign, 1.07]),
        ])
    else:
        parts.extend([
            _cyl(0.065, [0.10, 0.0, 0.84], [0.10, 0.0, 0.44]),
            _cyl(0.055, [0.10, 0.0, 0.44], [0.10, 0.0, 0.18]),
            _cyl(0.048, [0.10, 0.0, 0.18], [0.10, 0.0, 0.06]),
            _cyl(0.065, [-0.10, 0.0, 0.84], [-0.10, 0.0, 0.44]),
            _cyl(0.055, [-0.10, 0.0, 0.44], [-0.10, 0.0, 0.18]),
            _cyl(0.048, [-0.10, 0.0, 0.18], [-0.10, 0.0, 0.06]),
            _box([0.09, 0.24, 0.06], [0.10, foot_y_offset * sign, 0.03]),
            _box([0.09, 0.24, 0.06], [-0.10, foot_y_offset * sign, 0.03]),
            _cyl(0.048, [0.16, 0.0, 1.35], [0.60, 0.0, 1.10]),
            _cyl(0.048, [-0.16, 0.0, 1.35], [-0.60, 0.0, 1.10]),
        ])
    return _load_zup_parts(parts)


def build_long_creature(kind: str) -> trimesh.Trimesh:
    """Build Z-up long horizontal creature (snake, crocodile, dragon) to test Y-up glTF export."""
    if kind == "snake":
        pts = [[0.06 * np.sin(t * 2.0), y, 0.08] for t, y in zip(np.linspace(0, np.pi, 10), np.linspace(-1.5, 1.5, 10))]
        parts = [_cyl(0.075, pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        parts.append(_sph(0.10, [pts[0][0], -1.58, 0.10]))
        return _load_zup_parts(parts)
    if kind == "crocodile":
        parts = [
            _box([0.36, 1.40, 0.22], [0.0, 0.0, 0.22]),
            _box([0.24, 0.55, 0.16], [0.0, -0.95, 0.20]),  # snout
            _cyl(0.06, [0.0, 0.70, 0.20], [0.0, 1.65, 0.12]),  # tail
            _cyl(0.05, [0.22, -0.45, 0.18], [0.28, -0.45, 0.0]),
            _cyl(0.05, [-0.22, -0.45, 0.18], [-0.28, -0.45, 0.0]),
            _cyl(0.05, [0.22, 0.45, 0.18], [0.28, 0.45, 0.0]),
            _cyl(0.05, [-0.22, 0.45, 0.18], [-0.28, 0.45, 0.0]),
        ]
        return _load_zup_parts(parts)
    # dragon (long torso/tail + wide horizontal wings)
    parts = [
        _box([0.42, 1.25, 0.34], [0.0, 0.0, 0.55]),
        _cyl(0.09, [0.0, -0.60, 0.65], [0.0, -1.15, 0.85]),  # neck+head
        _cyl(0.07, [0.0, 0.60, 0.50], [0.0, 1.75, 0.25]),    # tail
        _box([1.35, 0.65, 0.06], [0.0, 0.05, 0.72]),         # wingspan X < 2*Y_depth wait: check snake/croc/dragon in Y-up!
        _cyl(0.06, [0.20, -0.35, 0.40], [0.20, -0.35, 0.0]),
        _cyl(0.06, [-0.20, -0.35, 0.40], [-0.20, -0.35, 0.0]),
        _cyl(0.06, [0.20, 0.35, 0.40], [0.20, 0.35, 0.0]),
        _cyl(0.06, [-0.20, 0.35, 0.40], [-0.20, 0.35, 0.0]),
    ]
    return _load_zup_parts(parts)


def build_procedural_quadruped() -> trimesh.Trimesh:
    parts = [
        _box([0.34, 1.05, 0.32], [0.0, 0.0, 0.62]),
        _cyl(0.07, [0.14, -0.40, 0.50], [0.14, -0.40, 0.0]),
        _cyl(0.07, [-0.14, -0.40, 0.50], [-0.14, -0.40, 0.0]),
        _cyl(0.07, [0.14, 0.40, 0.50], [0.14, 0.40, 0.0]),
        _cyl(0.07, [-0.14, 0.40, 0.50], [-0.14, 0.40, 0.0]),
        _cyl(0.08, [0.0, -0.50, 0.70], [0.0, -0.78, 0.95]),
        _sph(0.11, [0.0, -0.84, 1.00]),
        _cyl(0.04, [0.0, 0.52, 0.72], [0.0, 0.92, 0.85]),
    ]
    return _load_zup_parts(parts)


def build_procedural_bird() -> trimesh.Trimesh:
    parts = [
        _sph(0.22, [0.0, 0.0, 0.68]),
        _cyl(0.05, [0.0, -0.10, 0.86], [0.0, -0.18, 1.06]),
        _sph(0.11, [0.0, -0.20, 1.10]),
        _cyl(0.03, [0.0, -0.28, 1.10], [0.0, -0.48, 1.06]),  # beak
        _box([0.95, 0.22, 0.06], [0.0, 0.04, 0.72]),         # wings
        _cyl(0.04, [0.08, 0.0, 0.48], [0.08, 0.0, 0.0]),
        _cyl(0.04, [-0.08, 0.0, 0.48], [-0.08, 0.0, 0.0]),
    ]
    return _load_zup_parts(parts)


def build_procedural_rigid_table() -> trimesh.Trimesh:
    parts = [
        _box([0.75, 0.75, 0.08], [0.0, 0.0, 0.76]),
        _cyl(0.04, [0.30, 0.30, 0.72], [0.30, 0.30, 0.0]),
        _cyl(0.04, [-0.30, 0.30, 0.72], [-0.30, 0.30, 0.0]),
        _cyl(0.04, [0.30, -0.30, 0.72], [0.30, -0.30, 0.0]),
        _cyl(0.04, [-0.30, -0.30, 0.72], [-0.30, -0.30, 0.0]),
    ]
    return _load_zup_parts(parts)


class TestPhaseG2a1OrientationAndRouter(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="g2a1_test_")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_production_glb_router_matches_gt_manifest(self):
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            entries = json.load(f).get("entries", {})

        tuning_expected = {
            "fixture_canonical_tpose": "a",
            "fixture_canonical_apose": "a",
            "fixture_no_neck": "a",
            "fixture_big_head": "a",
            "fixture_orientation_asym": "a",
            "fixture_hand_on_hip": "b",
            "fixture_arm_forward": "b",
            "real_fixture_object": "b",
            "fixture_quadruped_dog": "c",
            "fixture_biped_bird": "c",
            "fixture_rigid_sword_chair": "c",
            "fixture_non_riggable_fused": "c",
            "real_fixture_animal": "c",
            "real_fixture_paperino": "c",
            "fixture_ambiguous_centaur_robot": "ambiguous",
        }
        eng = RiggingEngineV2()
        for name, exp in tuning_expected.items():
            truth_entry = entries.get(f"{name}_truth.json", {})
            if "expected_branch" in truth_entry:
                exp = truth_entry["expected_branch"]
            glb_path = os.path.join(FIXTURES_DIR, f"{name}.glb")
            res = eng.process_mesh(glb_path)
            rig = res["riggability"]
            self.assertEqual(
                rig["branch"], exp,
                f"{name}: expected branch={exp}, got {rig['branch']} ({rig['policy']}: {rig['reason']})"
            )
            self.assertEqual(res["orientation_source"], "gltf_spec")

        # Verify Paperino provisional metadata & anti-dead-end alternatives
        pap = eng.process_mesh(os.path.join(FIXTURES_DIR, "real_fixture_paperino.glb"))["riggability"]
        self.assertEqual(pap["suggested_template"], "fused_base_humanoid_upper")
        self.assertTrue(pap["requires_skeleton_editor"])
        self.assertFalse(pap["quality_gate_passed"])
        self.assertEqual(pap["alternatives"], ["static_export", "rigid_prop", "skeleton_studio"])

        # Verify Statue (real_fixture_object) faces +Y after Y-up -> Z-up (i.e. -Z in glTF) with ankle_band
        obj = eng.process_mesh(os.path.join(FIXTURES_DIR, "real_fixture_object.glb"))
        self.assertEqual(obj["facing_axis"], "+Y")
        self.assertEqual(obj["facing_source"], "ankle_band")
        self.assertGreater(obj["facing_confidence"], 2.0)

        # Verify 4/4 held-out preserved untouched
        for ho_name in ("held_out_alien_humanoid", "held_out_spider_robot", "held_out_floating_drone", "held_out_slender_creature"):
            glb_path = os.path.join(HELD_OUT_DIR, f"{ho_name}.glb")
            with open(os.path.join(HELD_OUT_DIR, f"{ho_name}_truth.json"), "r") as tf:
                exp = json.load(tf)["expected_branch"]
            res = eng.process_mesh(glb_path)
            self.assertEqual(res["riggability"]["branch"], exp, f"Held-out regression on {ho_name}")

    def test_02_orientation_sources_and_meta_sidecar(self):
        m = build_humanoid_variant("canonical")
        glb_meta = os.path.join(self.tmpdir, "with_meta.glb")
        _export_zup_as_gltf_yup_glb(m, glb_meta, ground_at_y0=True)
        with open(f"{glb_meta}.meta.json", "w", encoding="utf-8") as f:
            json.dump({"up_axis": "Y"}, f)
        r_meta = estimate_humanoid_joints(glb_meta)
        self.assertEqual(r_meta["orientation_source"], "pipeline_meta")
        self.assertEqual(r_meta["up_axis"], "Y")
        self.assertTrue(r_meta["rotated_y_to_z"])

        glb_ext = os.path.join(self.tmpdir, "external_yup.glb")
        _export_zup_as_gltf_yup_glb(m, glb_ext, ground_at_y0=True)
        r_ext = estimate_humanoid_joints(glb_ext)
        self.assertEqual(r_ext["orientation_source"], "gltf_spec")
        self.assertTrue(r_ext["rotated_y_to_z"])

        # Tall thin Z-up GLB without sidecar triggers heuristic_zup_guard
        r_guard = estimate_humanoid_joints(os.path.join(HELD_OUT_DIR, "held_out_alien_humanoid.glb"))
        self.assertEqual(r_guard["orientation_source"], "heuristic_zup_guard")
        self.assertFalse(r_guard["rotated_y_to_z"])
        self.assertTrue(bool(r_guard["orientation_warning"]))

    def test_03_long_horizontal_yup_creatures_never_misrotated(self):
        for kind in ("snake", "crocodile", "dragon"):
            zup = build_long_creature(kind)
            for grounded in (False, True):
                tag = "grounded" if grounded else "centered"
                p = os.path.join(self.tmpdir, f"{kind}_{tag}.glb")
                _export_zup_as_gltf_yup_glb(zup, p, ground_at_y0=grounded)
                res = estimate_humanoid_joints(p)
                self.assertEqual(
                    res["orientation_source"], "gltf_spec",
                    f"{kind} ({tag}) triggered {res['orientation_source']}!"
                )
                self.assertTrue(res["rotated_y_to_z"], f"{kind} ({tag}) was not rotated Y-up->Z-up")

    def test_04_anti_false_rejection_humanoids_and_alternatives(self):
        # Note: crossed_arms brings forearms tightly across chest and may trigger requires_skeleton_editor=True,
        # but NONE of these humanoids may become a dead-end inanimate prop without alternatives.
        variants = ["closed_legs_statue", "soldier_attention", "long_cloak", "hand_on_hip", "crossed_arms"]
        for var in variants:
            m = build_humanoid_variant(var)
            p = os.path.join(self.tmpdir, f"hum_{var}.glb")
            _export_zup_as_gltf_yup_glb(m, p, ground_at_y0=True)
            res = estimate_humanoid_joints(p)
            rig = res["riggability"]
            print(f"[AntiFalseReject] {var:20s} -> branch={rig['branch']} policy={rig['policy']} tpl={rig['suggested_template']} req_ed={rig['requires_skeleton_editor']} alts={rig['alternatives']}")
            if rig["branch"] == "c" and rig["resolved_rig_type"] == "prop":
                self.fail(f"False rejection as inanimate prop on humanoid variant '{var}': {rig}")
            if not rig["can_rig"]:
                self.assertTrue(len(rig["alternatives"]) >= 3, f"Dead-end without alternatives on '{var}'")

    def test_05_independent_unseen_benchmark_report(self):
        cases = [
            ("proc_mannequin", build_humanoid_variant("canonical")),
            ("proc_quadruped", build_procedural_quadruped()),
            ("proc_bird", build_procedural_bird()),
            ("proc_rigid_table", build_procedural_rigid_table()),
        ]
        print("\n=== INDEPENDENT UNSEEN BENCHMARK (NO RETUNING) ===")
        for label, m in cases:
            p = os.path.join(self.tmpdir, f"{label}.glb")
            _export_zup_as_gltf_yup_glb(m, p, ground_at_y0=True)
            res = estimate_humanoid_joints(p)
            rig = res["riggability"]
            print(f"  {label:20s} | branch={rig['branch']:9s} | tpl={rig['suggested_template']:12s} | orient={res['orientation_source']}")
            self.assertEqual(res["orientation_source"], "gltf_spec")
            self.assertTrue(res["rotated_y_to_z"])
            self.assertIn(rig["branch"], ("a", "b", "c", "ambiguous"))
            if label == "proc_mannequin":
                self.assertIn(rig["branch"], ("a", "b"))
            elif label == "proc_quadruped":
                self.assertEqual(rig["branch"], "c")
                self.assertEqual(rig["suggested_template"], "quadruped")
            elif label == "proc_rigid_table":
                self.assertEqual(rig["branch"], "c")
            # Note: proc_bird (flat T-pose wings +/-X -> b/humanoid) and proc_rigid_table (wide legs -> c/generic_tree) reported honestly without retuning!

        real_models = [
            ("Homer", "/app/exports/PhaseF_F1_Unity_Humanoid/blender/PhaseF_F1_Unity_Humanoid_animated.glb"),
            ("BronzeKnight", "/app/exports/BronzeKnight_Baseline/blender/BronzeKnight_Baseline_animated.glb"),
            ("RobotMV", "/app/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb"),
            ("Paperino", os.path.join(FIXTURES_DIR, "real_fixture_paperino.glb")),
        ]
        for label, rp in real_models:
            if os.path.isfile(rp):
                res = estimate_humanoid_joints(rp)
                rig = res["riggability"]
                print(f"  REAL {label:15s} | branch={rig['branch']:9s} | tpl={rig['suggested_template']:26s} | facing={res['facing_axis']}({res['facing_confidence']},{res['facing_source']})")

    def test_06_lightweight_mannequin_facing_consistency_and_legacy_visibility(self):
        # 1) Inverted feet mannequin (-Z in glTF -> +Y in Blender Z-up) with strong foot protrusion
        inv_mesh = build_humanoid_variant("canonical", feet_facing_plus_y=True, foot_y_offset=0.11)
        inv_glb = os.path.join(self.tmpdir, "mannequin_inv_feet.glb")
        _export_zup_as_gltf_yup_glb(inv_mesh, inv_glb, ground_at_y0=True)

        est = estimate_humanoid_joints(inv_glb)
        self.assertEqual(est["facing_axis"], "+Y")
        self.assertGreater(est["facing_confidence"], 1.5)
        self.assertFalse(est["facing_low_confidence"])
        self.assertIn(est["facing_source"], ("ankle_band", "leg_band"))

        # 1b) Symmetric-foot ambiguous mannequin -> low confidence + explicit warning
        sym_mesh = build_humanoid_variant("canonical", feet_facing_plus_y=False, foot_y_offset=0.0)
        sym_glb = os.path.join(self.tmpdir, "mannequin_ambig_feet.glb")
        _export_zup_as_gltf_yup_glb(sym_mesh, sym_glb, ground_at_y0=True)
        est_sym = estimate_humanoid_joints(sym_glb)
        self.assertTrue(est_sym["facing_low_confidence"])
        self.assertTrue(bool(est_sym["facing_warning"]))

        jpath = os.path.join(self.tmpdir, "joints_v2.json")
        with open(jpath, "w") as f:
            json.dump(est["joints_graph"], f)

        out_auto = os.path.join(self.tmpdir, "out_auto")
        os.makedirs(out_auto, exist_ok=True)
        cmd = [
            "blender", "--background", "--factory-startup", "--python-exit-code", "1",
            "--python", "/app/falco3dgen/utils/blender_rig_pipeline.py", "--",
            "--input_glb", inv_glb, "--output_dir", out_auto, "--prefix", "ManInv",
            "--rig_type", "humanoid", "--animation", "walk", "--joints_json", jpath,
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr[-500:])

        with open(os.path.join(out_auto, "ManInv_manifest.json")) as mf:
            man = json.load(mf)
        self.assertEqual(man["rig_engine"], "v2")
        self.assertIsNone(man["rig_engine_fallback_reason"])
        self.assertEqual(man["facing_axis"], "+Y")
        self.assertTrue(man["facing_flipped_180"])
        self.assertFalse(man["facing_manual_override"])

        # Verify exported GLB faces -Y (in Z-up)
        g_exp = trimesh.load(os.path.join(out_auto, "ManInv_animated.glb"))
        gm = trimesh.util.concatenate([g for g in g_exp.geometry.values() if isinstance(g, trimesh.Trimesh)]) if isinstance(g_exp, trimesh.Scene) else g_exp
        gv = np.asarray(gm.vertices, dtype=np.float64)
        gv_z = np.column_stack([gv[:, 0], -gv[:, 2], gv[:, 1]])
        self.assertEqual(detect_facing_direction_with_meta(gv_z)["facing_axis"], "-Y")

        # Verify exported .blend and .fbx both face -Y
        probe_script = os.path.join(self.tmpdir, "probe_blend_fbx.py")
        with open(probe_script, "w") as pf:
            pf.write(f"""
import sys, bpy, numpy as np
sys.path.insert(0, "{REPO_ROOT}")
from falco3dgen.rigging.curve_skeleton import detect_facing_direction_vertices
for o in bpy.data.objects:
    if o.type == "MESH":
        verts = np.array([o.matrix_world @ v.co for v in o.data.vertices])
        print("BLEND_FACING", detect_facing_direction_vertices(verts))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath="{os.path.join(out_auto, 'ManInv_unity.fbx')}")
for o in bpy.data.objects:
    if o.type == "MESH":
        verts = np.array([o.matrix_world @ v.co for v in o.data.vertices])
        print("FBX_FACING", detect_facing_direction_vertices(verts))
""")
        p_chk = subprocess.run(
            ["blender", "--background", os.path.join(out_auto, "ManInv_blender.blend"), "--python", probe_script],
            capture_output=True, text=True, timeout=60
        )
        self.assertEqual(p_chk.returncode, 0, p_chk.stderr[-300:])
        self.assertIn("BLEND_FACING -Y", p_chk.stdout)
        self.assertIn("FBX_FACING -Y", p_chk.stdout)

        # 2) Verify --flip_facing manual override inverts automatic flip
        out_flip = os.path.join(self.tmpdir, "out_flip")
        os.makedirs(out_flip, exist_ok=True)
        subprocess.run([
            "blender", "--background", "--factory-startup", "--python-exit-code", "1",
            "--python", "/app/falco3dgen/utils/blender_rig_pipeline.py", "--",
            "--input_glb", inv_glb, "--output_dir", out_flip, "--prefix", "ManFlip",
            "--rig_type", "humanoid", "--animation", "walk", "--joints_json", jpath, "--flip_facing",
        ], check=True, capture_output=True, text=True, timeout=120)
        with open(os.path.join(out_flip, "ManFlip_manifest.json")) as mf:
            man_flip = json.load(mf)
        self.assertTrue(man_flip["facing_manual_override"])
        self.assertFalse(man_flip["facing_flipped_180"])

        # 3) Verify legacy_bbox fallback is explicitly surfaced when coordinate_space == 'trimesh_unrotated'
        jpath_unrot = os.path.join(self.tmpdir, "joints_unrot.json")
        g_unrot = dict(est["joints_graph"])
        g_unrot["coordinate_space"] = "trimesh_unrotated"
        with open(jpath_unrot, "w") as f:
            json.dump(g_unrot, f)
        out_leg = os.path.join(self.tmpdir, "out_leg")
        os.makedirs(out_leg, exist_ok=True)
        subprocess.run([
            "blender", "--background", "--factory-startup", "--python-exit-code", "1",
            "--python", "/app/falco3dgen/utils/blender_rig_pipeline.py", "--",
            "--input_glb", inv_glb, "--output_dir", out_leg, "--prefix", "ManLegacy",
            "--rig_type", "humanoid", "--animation", "walk", "--joints_json", jpath_unrot,
        ], check=True, capture_output=True, text=True, timeout=120)
        with open(os.path.join(out_leg, "ManLegacy_manifest.json")) as mf:
            man_leg = json.load(mf)
        self.assertEqual(man_leg["rig_engine"], "legacy_bbox")
        self.assertIn("trimesh_unrotated", man_leg["rig_engine_fallback_reason"])

    def test_07_non_humanoid_facing_unchanged(self):
        non_humanoid_expected = {
            os.path.join(FIXTURES_DIR, "fixture_quadruped_dog.glb"): "-Y",
            os.path.join(FIXTURES_DIR, "fixture_biped_bird.glb"): "-Y",
            os.path.join(FIXTURES_DIR, "fixture_rigid_sword_chair.glb"): "+Y",
            os.path.join(FIXTURES_DIR, "fixture_ambiguous_centaur_robot.glb"): "-Y",
            os.path.join(FIXTURES_DIR, "fixture_non_riggable_fused.glb"): "-Y",
            os.path.join(FIXTURES_DIR, "real_fixture_animal.glb"): "+Y",
            os.path.join(HELD_OUT_DIR, "held_out_spider_robot.glb"): "+Y",
            os.path.join(HELD_OUT_DIR, "held_out_floating_drone.glb"): "-Y",
        }
        eng = RiggingEngineV2()
        for path, exp_facing in non_humanoid_expected.items():
            res = eng.process_mesh(path)
            self.assertEqual(
                res["facing_axis"], exp_facing,
                f"Non-humanoid facing changed on {os.path.basename(path)}: got {res['facing_axis']}, expected {exp_facing}"
            )

    def test_08_r0_fix1_five_glb_control_cases(self):
        """
        R0 Fix-1 production .glb control cases:
        1) Wide T-pose humanoid (W_x > H_z) with long armored boots (0.28*H > 0.22*H) -> branch 'a', humanoid.
        2) Canonical A-pose humanoid -> branch 'a', humanoid.
        3) Wide armored figure with >=10 low base contacts, short arms (<0.15*H), upright thin depth (Z > 1.05*Y)
           -> must NOT misroute to Rule #1b quadruped (extents[1] vs extents[0]).
        4) Centaur (4 hooves + humanoid upper arms) -> branch 'ambiguous', >=3 lower shafts.
        5) Compact shelled quadruped (4 corner paws + low shell contacts, Z < 1.05*Y) -> branch 'c', template 'quadruped'.
        """
        eng = RiggingEngineV2()

        # Case 1: Wide T-pose knight (arm span 2.24m > height 1.80m, boots 0.50m = 0.278*H)
        wide_tpose = _load_zup_parts([
            _box([0.30, 0.18, 0.58], [0.0, 0.0, 1.12]),
            _sph(0.12, [0.0, -0.02, 1.66]),
            _cyl(0.06, [0.0, 0.0, 1.40], [0.0, 0.0, 1.56]),
            _cyl(0.075, [0.12, 0.0, 0.84], [0.12, 0.0, 0.08]),
            _cyl(0.075, [-0.12, 0.0, 0.84], [-0.12, 0.0, 0.08]),
            _box([0.11, 0.50, 0.09], [0.12, -0.12, 0.045]),
            _box([0.11, 0.50, 0.09], [-0.12, -0.12, 0.045]),
            _cyl(0.055, [0.16, 0.0, 1.36], [1.12, 0.0, 1.34]),
            _cyl(0.055, [-0.16, 0.0, 1.36], [-1.12, 0.0, 1.34]),
        ])
        p_wide_t = os.path.join(self.tmpdir, "ctrl1_wide_tpose_long_boots.glb")
        _export_zup_as_gltf_yup_glb(wide_tpose, p_wide_t, ground_at_y0=True)
        r1 = eng.process_mesh(p_wide_t)
        self.assertEqual(r1["riggability"]["branch"], "a", f"Wide T-pose misrouted: {r1['riggability']}")
        self.assertEqual(r1["suggested_template"], "humanoid")
        self.assertEqual(r1["rig_type"], "humanoid")

        # Also check real BronzeKnight exports on disk if present
        for bk_rel in (
            os.path.join(REPO_ROOT, "exports", "BronzeKnight_Baseline", "BronzeKnight_Baseline_animated.glb"),
            os.path.join(REPO_ROOT, "exports", "BronzeKnight_2B_Verify", "BronzeKnight_2B_Verify_animated.glb"),
        ):
            if os.path.isfile(bk_rel):
                rbk = eng.process_mesh(bk_rel)
                self.assertIn(rbk["riggability"]["branch"], ("a", "b"), f"{bk_rel}: {rbk['riggability']}")
                self.assertEqual(rbk["suggested_template"], "humanoid")
                self.assertEqual(rbk["rig_type"], "humanoid")

        # Case 2: Canonical A-pose on .glb path
        r2 = eng.process_mesh(os.path.join(FIXTURES_DIR, "fixture_canonical_apose.glb"))
        self.assertEqual(r2["riggability"]["branch"], "a")
        self.assertEqual(r2["suggested_template"], "humanoid")

        # Case 3: Wide armored monolith/statue (W_x = 2.2m > Z = 1.8m, Y = 0.55m, >=10 radial base spikes, stubby arms)
        base_spikes = [
            _cyl(0.045, [0.0, 0.0, 0.25], [0.55 * np.cos(a), 0.24 * np.sin(a), 0.03])
            for a in np.linspace(0.0, 2.0 * np.pi, 13, endpoint=False)
        ]
        wide_armored = _load_zup_parts([
            _box([0.48, 0.24, 1.35], [0.0, 0.0, 0.72]),
            _sph(0.13, [0.0, -0.02, 1.65]),
            # Wide shoulder banner/wings (W_x = 2.20m > H_z = 1.78m) but short arm stubs
            _box([2.20, 0.08, 0.10], [0.0, 0.0, 1.38]),
        ] + base_spikes)
        p_wide_arm = os.path.join(self.tmpdir, "ctrl3_wide_armored_fused.glb")
        _export_zup_as_gltf_yup_glb(wide_armored, p_wide_arm, ground_at_y0=True)
        r3 = eng.process_mesh(p_wide_arm)
        self.assertEqual(r3["riggability"]["branch"], "c")
        self.assertNotEqual(
            r3["suggested_template"], "quadruped",
            f"Rule #1b falsely triggered quadruped via lateral X extent: {r3['riggability']}"
        )

        # Case 4: Centaur (.glb path)
        r4 = eng.process_mesh(os.path.join(FIXTURES_DIR, "fixture_ambiguous_centaur_robot.glb"))
        self.assertEqual(r4["riggability"]["branch"], "ambiguous")

        # Case 5: Compact quadruped (.glb path)
        r5 = eng.process_mesh(os.path.join(FIXTURES_DIR, "real_fixture_animal.glb"))
        self.assertEqual(r5["riggability"]["branch"], "c")
        self.assertEqual(r5["suggested_template"], "quadruped")

    def test_09_r0_fix1_grid_phase_robustness(self):
        """
        Grid-phase invariance test: translating and scaling the same GLB mesh by fractions
        (0.0, 0.25, 0.5, 0.75) of the voxel pitch must preserve the exact router branch and
        suggested_template on BronzeKnight (2B & Baseline), CanonTPose, and branch fixtures.
        """
        eng = RiggingEngineV2()
        targets = [
            ("CanonTPose", os.path.join(FIXTURES_DIR, "fixture_canonical_tpose.glb")),
            ("CanonAPose", os.path.join(FIXTURES_DIR, "fixture_canonical_apose.glb")),
            ("HandOnHip", os.path.join(FIXTURES_DIR, "fixture_hand_on_hip.glb")),
            ("QuadrupedDog", os.path.join(FIXTURES_DIR, "fixture_quadruped_dog.glb")),
            ("Centaur", os.path.join(FIXTURES_DIR, "fixture_ambiguous_centaur_robot.glb")),
        ]
        for bk_label, bk_path in (
            ("BronzeKnight_Baseline", os.path.join(REPO_ROOT, "exports", "BronzeKnight_Baseline", "BronzeKnight_Baseline_animated.glb")),
            ("BronzeKnight_2B", os.path.join(REPO_ROOT, "exports", "BronzeKnight_2B_Verify", "BronzeKnight_2B_Verify_animated.glb")),
        ):
            if os.path.isfile(bk_path):
                targets.append((bk_label, bk_path))

        fractions = (0.0, 0.25, 0.5, 0.75)
        for label, src_glb in targets:
            loaded = trimesh.load(src_glb)
            base_mesh = (
                trimesh.util.concatenate([g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)])
                if isinstance(loaded, trimesh.Scene)
                else loaded
            )
            # In glTF Y-up: extents[1] is height (Z_up), extents[2] is depth (Y_depth)
            ext_yup = base_mesh.bounds[1] - base_mesh.bounds[0]
            h0 = max(float(ext_yup[1]), 1e-3)
            pitch0 = max(float(ext_yup[1]), float(ext_yup[2])) / 44.0

            ref_branch = None
            ref_tpl = None
            for frac in fractions:
                for mode in ("translate", "translate_and_scale"):
                    m_pert = base_mesh.copy()
                    if mode == "translate_and_scale" and frac > 0.0:
                        s_fac = 1.0 + frac * (pitch0 / h0)
                        m_pert.apply_scale(s_fac)
                    if frac > 0.0:
                        shift = frac * pitch0
                        m_pert.apply_translation([shift, shift, shift])
                    out_glb = os.path.join(self.tmpdir, f"phase_{label}_{mode}_{int(frac * 100)}.glb")
                    m_pert.export(out_glb)
                    with open(f"{out_glb}.meta.json", "w", encoding="utf-8") as mf:
                        json.dump({"up_axis": "Y"}, mf)

                    res = eng.process_mesh(out_glb)
                    b_cur = res["riggability"]["branch"]
                    t_cur = res["suggested_template"]
                    if ref_branch is None:
                        ref_branch = b_cur
                        ref_tpl = t_cur
                    else:
                        self.assertEqual(
                            (b_cur, t_cur), (ref_branch, ref_tpl),
                            f"Grid-phase flip on {label} ({mode}, frac={frac}): got {(b_cur, t_cur)} vs {(ref_branch, ref_tpl)} ({res['riggability']})"
                        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
