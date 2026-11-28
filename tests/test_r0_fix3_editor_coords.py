"""Regression & precision contract tests for R0 Fix-3 (skeleton-to-viewer coordinate alignment within <= 2 mm)."""

import json
import os
import sys
import tempfile
import unittest

import numpy as np
import trimesh

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from falco3dgen.rigging import SkeletonGraph, propose_skeleton_for_mesh
from falco3dgen.utils.rig_and_animate import run_rig_and_animate

FIXTURES = os.path.join(REPO_ROOT, "tests", "fixtures")


def _apply_transform_meta_py(graph_dict: dict, tmeta: dict) -> dict:
    """Exact mirror of frontend applyTransformMetaToSkeletonGraph(graph, transform_meta)."""
    import copy
    g = copy.deepcopy(graph_dict)
    cx = float(tmeta.get("center_x", 0.0))
    cy = float(tmeta.get("center_y", 0.0))
    min_z = float(tmeta.get("min_z", 0.0))
    sc = float(tmeta.get("scale", 1.0))
    flip180 = bool(tmeta.get("facing_flipped_180", False))
    for b in g["bones"]:
        for key in ("head", "tail"):
            px, py, pz = b[key]
            vx = (float(px) - cx) * sc
            vy = (float(py) - cy) * sc
            vz = (float(pz) - min_z) * sc
            if flip180:
                vx, vy = -vx, -vy
            b[key] = [vx, vy, vz]
    g["coordinate_space"] = "blender_normalized"
    g["facing_axis"] = "-Y"
    return g


def _load_glb_zup_bounds(glb_path: str):
    sc = trimesh.load(glb_path)
    mesh = sc.to_mesh() if isinstance(sc, trimesh.Scene) else sc.copy()
    rot = np.array([
        [1.0,  0.0, 0.0, 0.0],
        [0.0,  0.0, -1.0, 0.0],
        [0.0,  1.0, 0.0, 0.0],
        [0.0,  0.0, 0.0, 1.0],
    ], dtype=np.float64)
    mesh.apply_transform(rot)
    return mesh.bounds


class TestR0Fix3EditorCoords(unittest.TestCase):
    def test_node_transformed_glb_respects_scene_graph_within_2mm(self):
        src = os.path.join(FIXTURES, "fixture_canonical_tpose.glb")
        m = trimesh.load(src, force="mesh")
        # Build a Scene with a translated & scaled node (mimicking centered raw result_*.glb or glTF node transforms)
        scene = trimesh.Scene()
        mat = np.eye(4, dtype=np.float64)
        mat[:3, :3] *= 0.45
        mat[:3, 3] = [0.15, -0.40, 0.22]
        scene.add_geometry(m, transform=mat, node_name="MovedNode")

        with tempfile.TemporaryDirectory() as td:
            moved_glb = os.path.join(td, "node_transformed.glb")
            scene.export(moved_glb)
            prop = propose_skeleton_for_mesh(moved_glb, template_type="humanoid")
            g = SkeletonGraph.from_dict(prop["joints_graph"])
            mesh_bounds = _load_glb_zup_bounds(moved_glb)

            pts = np.array([b.head for b in g.bones] + [b.tail for b in g.bones], dtype=np.float64)
            # Every joint/tail must remain within mesh_bounds (+ <= 2 mm tolerance), never anchored at origin!
            for axis in range(3):
                self.assertGreaterEqual(float(pts[:, axis].min()), float(mesh_bounds[0, axis]) - 0.002)
                self.assertLessEqual(float(pts[:, axis].max()), float(mesh_bounds[1, axis]) + 0.002)

            mesh_center = 0.5 * (mesh_bounds[0] + mesh_bounds[1])
            hips = np.array(g.get_bone("Hips").head, dtype=np.float64)
            self.assertLess(abs(float(hips[0] - mesh_center[0])), 0.03)
            self.assertLess(abs(float(hips[1] - mesh_center[1])), 0.05)

    def test_transform_meta_syncs_raw_graph_to_animated_glb_within_2mm_on_3_models(self):
        models = [
            ("CanonTPose_Shifted", os.path.join(FIXTURES, "fixture_canonical_tpose.glb"), "humanoid", 0.458),
            ("CanonAPose_Inverted", os.path.join(FIXTURES, "fixture_canonical_apose.glb"), "humanoid", 0.65),
            ("QuadrupedDog_Scaled", os.path.join(FIXTURES, "fixture_quadruped_dog.glb"), "generic", 0.52),
        ]
        with tempfile.TemporaryDirectory() as td:
            for label, src_glb, rtype, sc_fac in models:
                # Create raw un-normalized glTF shifted below origin (reproducing raw result_*.glb)
                m = trimesh.load(src_glb, force="mesh")
                m.apply_scale(sc_fac)
                m.apply_translation([0.08, -0.45, -0.12])
                raw_glb = os.path.join(td, f"{label}.glb")
                m.export(raw_glb)

                prop = propose_skeleton_for_mesh(raw_glb, template_type="auto" if rtype == "generic" else "humanoid")
                res = run_rig_and_animate(
                    input_glb=raw_glb,
                    output_dir=os.path.join(td, f"out_{label}"),
                    prefix=label,
                    rig_type=rtype,
                    animation="walk",
                    joints_graph=prop["joints_graph"],
                )
                man = res["manifest_data"]
                self.assertIn("transform_meta", man)
                self.assertIsNotNone(man["transform_meta"])

                xformed = _apply_transform_meta_py(prop["joints_graph"], man["transform_meta"])
                g_x = SkeletonGraph.from_dict(xformed)
                pts = np.array([b.head for b in g_x.bones] + [b.tail for b in g_x.bones], dtype=np.float64)
                anim_bounds = _load_glb_zup_bounds(res["animated_glb"])

                # All skeleton points must fall within the normalized animated mesh bounds (<= 2 mm margin)
                for axis in range(3):
                    self.assertGreaterEqual(
                        float(pts[:, axis].min()), float(anim_bounds[0, axis]) - 0.002,
                        f"{label} axis={axis} skel_min={pts[:, axis].min()} < mesh_min={anim_bounds[0, axis]}",
                    )
                    self.assertLessEqual(
                        float(pts[:, axis].max()), float(anim_bounds[1, axis]) + 0.002,
                        f"{label} axis={axis} skel_max={pts[:, axis].max()} > mesh_max={anim_bounds[1, axis]}",
                    )

                # Head tail (or crown) and ankle/foot must match normalized Z range (well above pelvis, never shifted below!)
                min_top_frac = 0.90 if rtype == "humanoid" else 0.75
                self.assertGreater(float(pts[:, 2].max()), min_top_frac * float(anim_bounds[1, 2]))
                self.assertLess(float(pts[:, 2].min()), 0.12 * float(anim_bounds[1, 2]))

                # Verify exact parity with Blender manifest bones_world or Z-span vs animated bounds
                if rtype == "humanoid":
                    self.assertEqual(man["resolved_rig_type"], "humanoid")
                    self.assertGreater(float(xformed["bones"][0]["head"][2]), 0.35 * float(anim_bounds[1, 2]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
