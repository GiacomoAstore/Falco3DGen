"""
Headless Blender pipeline for Falco3DGen:
1. Imports a generated PBR .glb mesh and normalizes scale, origin, and orientation.
2. Builds either a Unity Mecanim-compatible Humanoid armature or a Prop pivot rig.
3. Computes skinning weights (ARMATURE_AUTO with analytical distance-to-bone fallback).
4. Bakes procedural loopable animations (walk, run, idle, jump, wave, spin).
5. Exports animated .glb (web preview), Unity .fbx (embedded textures), and .blend.

Usage:
    blender --background --python falco3dgen/utils/blender_rig_pipeline.py -- \
        --input_glb input.glb --output_dir ./exports --prefix asset --rig_type humanoid --animation walk
"""

import argparse
import json
import math
import os
import re
import site
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Ensure user site-packages for Blender Python is accessible
for user_site in [
    os.path.expanduser(r"~\AppData\Roaming\Python\Python313\site-packages"),
    os.path.expanduser(r"~\AppData\Roaming\Python\Python312\site-packages"),
    os.path.expanduser(r"~\AppData\Roaming\Python\Python311\site-packages"),
    site.getusersitepackages(),
]:
    if os.path.isdir(user_site) and user_site not in sys.path:
        sys.path.insert(0, user_site)

import bpy
import mathutils
import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as csgraph
from scipy.spatial import cKDTree
from mathutils import Euler, Matrix, Vector
from mathutils.geometry import intersect_point_line

from falco3dgen.rigging.curve_skeleton import detect_facing_direction_vertices, detect_facing_direction_with_meta
from falco3dgen.rigging.skeleton_graph import MECANIM_REQUIRED_SET


ANIMATION_PRESETS = ("idle", "walk", "run", "jump", "crouch", "combat", "wave", "spin", "all_standard", "none")
RIG_TYPES = ("none", "humanoid", "generic", "prop")


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Falco3DGen Headless Blender Auto-Rig & Animation Exporter")
    parser.add_argument("--input_glb", required=True, help="Path to input .glb file")
    parser.add_argument("--output_dir", required=True, help="Directory for exported files")
    parser.add_argument("--prefix", default="falco3dgen_asset", help="Output filename prefix")
    parser.add_argument("--rig_type", choices=RIG_TYPES, default="humanoid", help="Armature preset")
    parser.add_argument("--template_type", default=None, help="Optional skeleton template type (e.g. mechanical_prop, quadruped)")
    parser.add_argument("--animation", choices=ANIMATION_PRESETS, default="all_standard", help="Animation preset")
    parser.add_argument("--joints_json", default=None, help="Optional path to computed 3D joints/graph JSON")
    parser.add_argument("--anim_speed", type=float, default=1.0, help="Animation speed multiplier")
    parser.add_argument("--torso_dynamics", type=float, default=1.0, help="Torso & spine counter-rotation dynamics")
    parser.add_argument("--hip_bounce", type=float, default=1.0, help="Hip bounce & lateral sway dynamics")
    parser.add_argument("--head_stabilization", type=float, default=1.0, help="Head stabilization & gaze tracking")
    parser.add_argument("--arm_amplitude", type=float, default=1.0, help="Arm swing arc amplitude multiplier")
    parser.add_argument("--rebake_only", action="store_true", help="Only re-bake animation on an existing rigged GLB")
    parser.add_argument("--use_procedural_fallback", action="store_true", help="Use legacy procedural animator fallback")
    parser.add_argument("--normalize_bind_pose", action="store_true", default=False, help="Normalize asymmetric humanoid arms toward relaxed A-pose before animation")
    parser.add_argument("--include_fingers", action="store_true", default=False, help="Add non-destructive 30-bone Mecanim finger rig for humanoid models")
    parser.add_argument("--include_face_rig", action="store_true", default=False, help="Add Jaw, LeftEye, RightEye bones and facial blendshapes for humanoid models")
    parser.add_argument("--include_toes", action="store_true", default=False, help="Add non-destructive LeftToes and RightToes bones for 21-bone standard Mecanim foot roll")
    parser.add_argument("--flip_facing", action="store_true", default=False, help="Manually flip automatic 180-deg Z facing detection")
    parser.add_argument("--yaw_correction_deg", type=float, default=None, help="Yaw correction angle in degrees (Phase G2a-2). Applied as Z rotation before facing detection.")
    parser.add_argument("--pitch_correction_deg", type=float, default=None, help="Pitch correction angle in degrees (sagittal upright posture). Applied as X rotation after facing detection.")
    parser.add_argument("--roll_correction_deg", type=float, default=None, help="Coronal roll correction angle in degrees (lateral tilt). Applied as Y rotation after pitch correction (Phase G2a-3).")
    return parser.parse_args(argv)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_active_single(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def pack_all_images():
    for img in bpy.data.images:
        if img.source in {"FILE", "GENERATED"} and img.packed_file is None:
            try:
                img.pack()
            except Exception:
                pass
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass


def _trace_image_from_socket(socket, visited=None):
    """Walk shader links backwards to find an upstream TEX_IMAGE node and optional channel splitter."""
    if socket is None or not socket.is_linked:
        return None, None
    if visited is None:
        visited = set()
    link = socket.links[0]
    from_node = link.from_node
    if from_node in visited:
        return None, None
    visited.add(from_node)
    if from_node.type == "TEX_IMAGE":
        return from_node.image, None
    if from_node.type in ("SEPARATE_COLOR", "SEPRGB", "SEPXYZ"):
        channel_map = {"Red": 0, "Green": 1, "Blue": 2, "R": 0, "G": 1, "B": 2, "X": 0, "Y": 1, "Z": 2}
        ch_idx = channel_map.get(link.from_socket.name)
        in_sock = from_node.inputs[0] if from_node.inputs else None
        img, _ = _trace_image_from_socket(in_sock, visited)
        return img, ch_idx
    if from_node.type == "NORMAL_MAP":
        in_sock = from_node.inputs.get("Color") or (from_node.inputs[1] if len(from_node.inputs) > 1 else None)
        return _trace_image_from_socket(in_sock, visited)
    for inp in from_node.inputs:
        if inp.is_linked:
            img, ch = _trace_image_from_socket(inp, visited)
            if img is not None:
                return img, ch
    return None, None


def _save_np_rgba_png(arr_rgba: np.ndarray, tex_path: str, name: str, colorspace: str = "sRGB"):
    h, w, _ = arr_rgba.shape
    os.makedirs(os.path.dirname(tex_path), exist_ok=True)
    tmp_img = bpy.data.images.new(name=f"__tmp_{name}", width=w, height=h, alpha=False)
    tmp_img.colorspace_settings.name = colorspace
    tmp_img.pixels.foreach_set(np.ascontiguousarray(arr_rgba, dtype=np.float32).ravel())
    tmp_img.filepath_raw = tex_path
    tmp_img.file_format = "PNG"
    tmp_img.save()
    bpy.data.images.remove(tmp_img, do_unlink=True)
    loaded = bpy.data.images.load(tex_path, check_existing=True)
    loaded.name = name
    loaded.colorspace_settings.name = colorspace
    return loaded


def _export_bpy_image_as_png(img, tex_path: str, name: str, colorspace: str = "sRGB"):
    w, h = img.size[0], img.size[1]
    if w <= 0 or h <= 0:
        return None
    os.makedirs(os.path.dirname(tex_path), exist_ok=True)
    orig_fp = img.filepath_raw
    orig_fmt = img.file_format
    saved_ok = False
    try:
        img.filepath_raw = tex_path
        img.file_format = "PNG"
        img.save()
        saved_ok = os.path.isfile(tex_path) and os.path.getsize(tex_path) > 0
    except Exception:
        saved_ok = False
    finally:
        try:
            img.filepath_raw = orig_fp
            img.file_format = orig_fmt
        except Exception:
            pass

    if saved_ok:
        loaded = bpy.data.images.load(tex_path, check_existing=False)
        loaded.name = name
        loaded.colorspace_settings.name = colorspace
        return loaded

    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape((h, w, 4))
    arr[:, :, 3] = 1.0
    return _save_np_rgba_png(arr, tex_path, name, colorspace=colorspace)


def _export_channel_as_png(img, channel_idx: int, tex_path: str, name: str):
    w, h = img.size[0], img.size[1]
    if w <= 0 or h <= 0:
        return None
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape((h, w, 4))
    ch = arr[:, :, int(channel_idx)]
    out = np.empty((h, w, 4), dtype=np.float32)
    out[:, :, 0] = ch
    out[:, :, 1] = ch
    out[:, :, 2] = ch
    out[:, :, 3] = 1.0
    return _save_np_rgba_png(out, tex_path, name, colorspace="Non-Color")


def prepare_pbr_materials_for_export(mesh_obj, tex_dir: str):
    """
    Convert glTF WEBP/packed Separate-Color materials into clean, standard Principled BSDF
    node graphs backed by real PNG files on disk so Blender (.blend) and Unity FBX
    (`path_mode='COPY', embed_textures=True`) preserve full PBR albedo/metallic/roughness fidelity.
    """
    os.makedirs(tex_dir, exist_ok=True)
    if not mesh_obj or mesh_obj.type != "MESH" or not mesh_obj.data.materials:
        return

    for mat_idx, mat in enumerate(mesh_obj.data.materials):
        if mat is None or not getattr(mat, "use_nodes", True) or mat.node_tree is None:
            continue

        if hasattr(mat, "blend_method"):
            try:
                mat.blend_method = "OPAQUE"
            except Exception:
                pass

        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        out_node = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if bsdf is None or out_node is None:
            continue

        safe_mat = re.sub(r"[^A-Za-z0-9_]+", "_", mat.name).strip("_") or f"Material_{mat_idx}"

        base_img, _ = _trace_image_from_socket(bsdf.inputs.get("Base Color"))
        met_img, met_ch = _trace_image_from_socket(bsdf.inputs.get("Metallic"))
        rgh_img, rgh_ch = _trace_image_from_socket(bsdf.inputs.get("Roughness"))
        nrm_img, _ = _trace_image_from_socket(bsdf.inputs.get("Normal"))
        gltf_out = next(
            (n for n in nt.nodes if n.type == "GROUP" and getattr(getattr(n, "node_tree", None), "name", "") == "glTF Material Output"),
            None,
        )
        ao_img, ao_ch = (
            _trace_image_from_socket(gltf_out.inputs.get("Occlusion"))
            if (gltf_out is not None and "Occlusion" in gltf_out.inputs)
            else (None, None)
        )

        # Only export normal/AO maps if genuinely distinct from base color / normal respectively
        has_distinct_normal = nrm_img is not None and nrm_img is not met_img and nrm_img is not rgh_img
        has_distinct_ao = ao_img is not None and ao_img is not base_img and ao_img is not nrm_img and ao_img.size[0] > 0

        albedo_loaded = None
        if base_img is not None and base_img.size[0] > 0:
            albedo_path = os.path.abspath(os.path.join(tex_dir, f"{safe_mat}_albedo.png"))
            albedo_loaded = _export_bpy_image_as_png(base_img, albedo_path, f"{safe_mat}_albedo.png", colorspace="sRGB")

        metallic_loaded = None
        metallic_scalar = bsdf.inputs["Metallic"].default_value if "Metallic" in bsdf.inputs else 0.0
        if met_img is not None and met_img.size[0] > 0:
            met_path = os.path.abspath(os.path.join(tex_dir, f"{safe_mat}_metallic.png"))
            if met_ch is not None:
                metallic_loaded = _export_channel_as_png(met_img, met_ch, met_path, f"{safe_mat}_metallic.png")
            else:
                metallic_loaded = _export_bpy_image_as_png(met_img, met_path, f"{safe_mat}_metallic.png", colorspace="Non-Color")

        roughness_loaded = None
        roughness_scalar = bsdf.inputs["Roughness"].default_value if "Roughness" in bsdf.inputs else 0.5
        if rgh_img is not None and rgh_img.size[0] > 0:
            rgh_path = os.path.abspath(os.path.join(tex_dir, f"{safe_mat}_roughness.png"))
            if rgh_ch is not None:
                roughness_loaded = _export_channel_as_png(rgh_img, rgh_ch, rgh_path, f"{safe_mat}_roughness.png")
            else:
                roughness_loaded = _export_bpy_image_as_png(rgh_img, rgh_path, f"{safe_mat}_roughness.png", colorspace="Non-Color")

        normal_loaded = None
        if has_distinct_normal and nrm_img.size[0] > 0:
            nrm_path = os.path.abspath(os.path.join(tex_dir, f"{safe_mat}_normal.png"))
            normal_loaded = _export_bpy_image_as_png(nrm_img, nrm_path, f"{safe_mat}_normal.png", colorspace="Non-Color")

        ao_loaded = None
        if has_distinct_ao:
            ao_path = os.path.abspath(os.path.join(tex_dir, f"{safe_mat}_ao.png"))
            if ao_ch is not None:
                ao_loaded = _export_channel_as_png(ao_img, ao_ch, ao_path, f"{safe_mat}_ao.png")
            else:
                ao_loaded = _export_bpy_image_as_png(ao_img, ao_path, f"{safe_mat}_ao.png", colorspace="Non-Color")

        # Rebuild clean FBX & Blender compatible node graph (no Separate Color / rogue Alpha links)
        nt.nodes.clear()
        new_out = nt.nodes.new("ShaderNodeOutputMaterial")
        new_out.location = (350, 0)
        new_bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        new_bsdf.location = (0, 0)
        if "Alpha" in new_bsdf.inputs:
            new_bsdf.inputs["Alpha"].default_value = 1.0
        if "Specular IOR Level" in new_bsdf.inputs:
            new_bsdf.inputs["Specular IOR Level"].default_value = 0.5
        nt.links.new(new_bsdf.outputs["BSDF"], new_out.inputs["Surface"])

        if albedo_loaded is not None:
            tex_alb = nt.nodes.new("ShaderNodeTexImage")
            tex_alb.location = (-350, 250)
            tex_alb.image = albedo_loaded
            nt.links.new(tex_alb.outputs["Color"], new_bsdf.inputs["Base Color"])

        if metallic_loaded is not None and "Metallic" in new_bsdf.inputs:
            tex_met = nt.nodes.new("ShaderNodeTexImage")
            tex_met.location = (-350, -30)
            tex_met.image = metallic_loaded
            nt.links.new(tex_met.outputs["Color"], new_bsdf.inputs["Metallic"])
        elif "Metallic" in new_bsdf.inputs:
            new_bsdf.inputs["Metallic"].default_value = float(metallic_scalar)

        if roughness_loaded is not None and "Roughness" in new_bsdf.inputs:
            tex_rgh = nt.nodes.new("ShaderNodeTexImage")
            tex_rgh.location = (-350, -300)
            tex_rgh.image = roughness_loaded
            nt.links.new(tex_rgh.outputs["Color"], new_bsdf.inputs["Roughness"])
        elif "Roughness" in new_bsdf.inputs:
            new_bsdf.inputs["Roughness"].default_value = float(roughness_scalar)

        if normal_loaded is not None and "Normal" in new_bsdf.inputs:
            tex_nrm = nt.nodes.new("ShaderNodeTexImage")
            tex_nrm.location = (-600, -560)
            tex_nrm.image = normal_loaded
            nrm_map = nt.nodes.new("ShaderNodeNormalMap")
            nrm_map.location = (-300, -560)
            nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
            nt.links.new(nrm_map.outputs["Normal"], new_bsdf.inputs["Normal"])

        if ao_loaded is not None:
            tex_ao = nt.nodes.new("ShaderNodeTexImage")
            tex_ao.name = "Falco3DGen_AO_Tex"
            tex_ao.location = (-600, 480)
            tex_ao.image = ao_loaded
            gltf_ng = bpy.data.node_groups.get("glTF Material Output")
            if gltf_ng is None:
                gltf_ng = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
            if hasattr(gltf_ng, "interface"):
                has_occ = any(
                    getattr(it, "item_type", None) == "SOCKET"
                    and getattr(it, "in_out", None) == "INPUT"
                    and it.name == "Occlusion"
                    for it in gltf_ng.interface.items_tree
                )
                if not has_occ:
                    gltf_ng.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
            elif hasattr(gltf_ng, "inputs") and "Occlusion" not in gltf_ng.inputs:
                gltf_ng.inputs.new("NodeSocketFloat", "Occlusion")
            gltf_node = nt.nodes.new("ShaderNodeGroup")
            gltf_node.node_tree = gltf_ng
            gltf_node.location = (350, 260)
            if "Occlusion" in gltf_node.inputs:
                nt.links.new(tex_ao.outputs["Color"], gltf_node.inputs["Occlusion"])

    # Remove orphaned raw glTF/WEBP images so only clean PNGs are packed/embedded
    used_imgs = set()
    for m in mesh_obj.data.materials:
        if m and getattr(m, "use_nodes", True) and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image is not None:
                    used_imgs.add(n.image)
    for img in list(bpy.data.images):
        if img not in used_imgs and img.users == 0:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass


def setup_studio_scene_for_blend(mesh_obj, bounds):
    """Add studio HDRI world environment, 3-point lighting, camera and AgX view transform for .blend."""
    scene = bpy.context.scene
    h = max(float(bounds.get("height_z", 1.5)), 0.25)

    world = scene.world or bpy.data.worlds.new("Falco3DGen_StudioWorld")
    scene.world = world
    world.use_nodes = True
    w_nt = world.node_tree
    w_nt.nodes.clear()
    w_out = w_nt.nodes.new("ShaderNodeOutputWorld")
    w_out.location = (300, 0)
    w_bg = w_nt.nodes.new("ShaderNodeBackground")
    w_bg.location = (80, 0)
    w_nt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    hdri_path = None
    for candidate in ("forest.exr", "courtyard.exr", "sunset.exr"):
        p = os.path.join(REPO_ROOT, "assets", "hdri", candidate)
        if os.path.isfile(p):
            hdri_path = p
            break
    if hdri_path:
        try:
            env_img = bpy.data.images.load(hdri_path, check_existing=True)
            env_node = w_nt.nodes.new("ShaderNodeTexEnvironment")
            env_node.location = (-220, 0)
            env_node.image = env_img
            w_nt.links.new(env_node.outputs["Color"], w_bg.inputs["Color"])
            w_bg.inputs["Strength"].default_value = 0.9
        except Exception:
            w_bg.inputs["Color"].default_value = (0.18, 0.20, 0.24, 1.0)
            w_bg.inputs["Strength"].default_value = 1.0
    else:
        w_bg.inputs["Color"].default_value = (0.18, 0.20, 0.24, 1.0)
        w_bg.inputs["Strength"].default_value = 1.0

    # Add 3-point studio area lights around the model
    center_z = 0.5 * h
    light_specs = [
        ("Falco3DGen_KeyLight", (1.6 * h, -2.0 * h, 1.5 * h), 140.0 * (h / 1.8) ** 2, 1.2 * h),
        ("Falco3DGen_FillLight", (-1.8 * h, -1.5 * h, 0.9 * h), 55.0 * (h / 1.8) ** 2, 1.5 * h),
        ("Falco3DGen_RimLight", (0.2 * h, 2.0 * h, 1.6 * h), 110.0 * (h / 1.8) ** 2, 1.2 * h),
    ]
    target = Vector((0.0, 0.0, center_z))
    for l_name, loc, energy, size in light_specs:
        if l_name in bpy.data.objects:
            continue
        ld = bpy.data.lights.new(l_name, type="AREA")
        ld.energy = float(energy)
        ld.size = float(size)
        lo = bpy.data.objects.new(l_name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = (target - lo.location).to_track_quat("-Z", "Y").to_euler()

    # Add front-facing camera for clean studio opening view
    if "Falco3DGen_Camera" not in bpy.data.objects:
        cd = bpy.data.cameras.new("Falco3DGen_Camera")
        cd.lens = 45.0
        co = bpy.data.objects.new("Falco3DGen_Camera", cd)
        bpy.context.scene.collection.objects.link(co)
        co.location = Vector((0.0, -2.35 * h, center_z + 0.05 * h))
        co.rotation_euler = (target - co.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera = co

    for vt in ("AgX", "Filmic", "Standard"):
        try:
            scene.view_settings.view_transform = vt
            break
        except Exception:
            continue
    scene.view_settings.exposure = 0.0

    # Wire non-destructive Cavity AO multiply into Base Color for native Blender lookdev ONLY
    # (runs after GLB and Unity FBX exports so exported albedos remain un-darkened).
    if mesh_obj and mesh_obj.type == "MESH" and mesh_obj.data.materials:
        for mat in mesh_obj.data.materials:
            if mat is None or not getattr(mat, "use_nodes", True) or mat.node_tree is None:
                continue
            nt = mat.node_tree
            if nt.nodes.get("Falco3DGen_AO_Multiply") is not None:
                continue
            tex_ao = nt.nodes.get("Falco3DGen_AO_Tex")
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if tex_ao is None or bsdf is None or "Base Color" not in bsdf.inputs or not bsdf.inputs["Base Color"].is_linked:
                continue
            src_sock = bsdf.inputs["Base Color"].links[0].from_socket
            mix = nt.nodes.new("ShaderNodeMix")
            mix.name = "Falco3DGen_AO_Multiply"
            mix.label = "Cavity AO Multiply"
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.location = (-160, 260)
            fac_in = next(s for s in mix.inputs if s.name == "Factor" and s.type == "VALUE")
            a_in = next(s for s in mix.inputs if s.name == "A" and s.type == "RGBA")
            b_in = next(s for s in mix.inputs if s.name == "B" and s.type == "RGBA")
            res_out = next(s for s in mix.outputs if s.name == "Result" and s.type == "RGBA")
            fac_in.default_value = 0.50
            nt.links.new(src_sock, a_in)
            nt.links.new(tex_ao.outputs["Color"], b_in)
            nt.links.new(res_out, bsdf.inputs["Base Color"])


def import_and_prepare_mesh(input_glb: str, target_height: float, flip_facing: bool = False, yaw_correction_deg: float = None, pitch_correction_deg: float = None, roll_correction_deg: float = None, normalize_posture: bool = True):
    if not os.path.isfile(input_glb):
        raise FileNotFoundError(f"Input GLB not found: {input_glb}")

    bpy.ops.import_scene.gltf(filepath=os.path.abspath(input_glb))
    pack_all_images()

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh objects found in GLB: {input_glb}")

    # Clear parent empties while preserving world transforms
    for obj in meshes:
        if obj.parent is not None:
            set_active_single(obj)
            bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")

    # Remove non-mesh helper objects imported from glTF
    for obj in list(bpy.context.scene.objects):
        if obj.type != "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    # Join all meshes into a single skinnable mesh
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()

    mesh_obj = bpy.context.view_layer.objects.active
    mesh_obj.name = "Falco3DGen_Mesh"

    set_active_single(mesh_obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    verts = mesh_obj.data.vertices
    if len(verts) == 0:
        raise RuntimeError("Imported mesh has zero vertices.")

    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)

    center_x = 0.5 * (min_x + max_x)
    center_y = 0.5 * (min_y + max_y)
    height = max(max_z - min_z, 1e-4)
    scale = target_height / height

    offset = Vector((-center_x, -center_y, -min_z))
    M_total = Matrix.Scale(scale, 4) @ Matrix.Translation(offset)
    mesh_obj.data.transform(M_total)
    mesh_obj.data.update()

    # Phase G2a-2: apply yaw correction BEFORE facing detection.
    # yaw_correction_deg comes from estimate_mesh_yaw_and_matrix() in curve_skeleton.py,
    # passed through engine.py -> rig_and_animate.py -> Blender CLI --yaw_correction_deg.
    yaw_applied_deg = 0.0
    if normalize_posture and yaw_correction_deg is not None and abs(yaw_correction_deg) >= 2.0:
        yaw_applied_deg = float(yaw_correction_deg)
        M_yaw = Matrix.Rotation(math.radians(yaw_applied_deg), 4, "Z")
        mesh_obj.data.transform(M_yaw)
        M_total = M_yaw @ M_total
        mesh_obj.data.update()
        print(f"[Blender Rig] Applied yaw correction {yaw_applied_deg:.2f} deg around Z (Phase G2a-2).")

    # Detect facing direction (+Y vs -Y) in normalized Z-up Blender space (post-yaw).
    # Canonical Falco3DGen Blender space requires facing -Y (so Unity FBX axis_forward=-Z -> +Z forward).
    raw_coords = np.empty(len(verts) * 3, dtype=np.float64)
    verts.foreach_get("co", raw_coords)
    coords_np = raw_coords.reshape((-1, 3))
    facing_meta = detect_facing_direction_with_meta(coords_np)
    detected_facing = facing_meta["facing_axis"]
    facing_manual_override = bool(flip_facing)
    facing_flipped_180 = (detected_facing == "+Y") ^ facing_manual_override
    if facing_flipped_180:
        M_flip = Matrix.Rotation(math.pi, 4, "Z")
        mesh_obj.data.transform(M_flip)
        M_total = M_flip @ M_total
        mesh_obj.data.update()
        print(f"[Blender Rig] Applied 180 deg Z rotation (detected={detected_facing}, manual_flip={facing_manual_override}).")

    # Phase G2a-2 extension: Sagittal pitch & plumb line (baricentro) normalization.
    # On humanoids generated from single-view 2D images, camera elevation or dynamic pose often
    # causes an un-normalized pitch tilt (e.g. 8-15 deg hyperextension / backward lean) and
    # a backward center-of-mass shift.
    pitch_applied_deg = 0.0
    plumb_applied_y = 0.0
    if normalize_posture and pitch_correction_deg is not None:
        pitch_applied_deg = float(pitch_correction_deg)
    elif normalize_posture:
        # Measure sole and body pitch on canonical coords:
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        h_cur = c_np[:, 2].max() - c_np[:, 2].min()
        sole_mask = c_np[:, 2] <= c_np[:, 2].min() + 0.025 * h_cur
        if np.sum(sole_mask) >= 15:
            A_sole = np.column_stack([c_np[sole_mask, 1], np.ones(np.sum(sole_mask))])
            slope_s = np.linalg.lstsq(A_sole, c_np[sole_mask, 2], rcond=None)[0][0]
            sole_p = float(np.degrees(np.arctan(slope_s)))
        else:
            sole_p = 0.0
        cf_pt = np.mean(c_np[c_np[:, 2] <= c_np[:, 2].min() + 0.08 * h_cur], axis=0)
        ch_pt = np.mean(c_np[(c_np[:, 2] >= c_np[:, 2].min() + 0.85 * h_cur) & (c_np[:, 2] <= c_np[:, 2].min() + 0.98 * h_cur)], axis=0)
        body_p = float(np.degrees(np.arctan2(ch_pt[1] - cf_pt[1], ch_pt[2] - cf_pt[2])))
        sole_eq = -sole_p
        if abs(sole_p) >= 1.5 and (sole_eq * body_p > 0 or abs(body_p) >= 3.0):
            cand_pitch = 0.5 * (sole_eq + body_p) if (sole_eq * body_p > 0) else sole_eq
            if 2.0 <= abs(cand_pitch) <= 18.0:
                pitch_applied_deg = float(cand_pitch)

    if abs(pitch_applied_deg) >= 2.0:
        M_pitch = Matrix.Rotation(math.radians(pitch_applied_deg), 4, "X")
        mesh_obj.data.transform(M_pitch)
        M_total = M_pitch @ M_total
        mesh_obj.data.update()
        print(f"[Blender Rig] Applied pitch normalization {pitch_applied_deg:.2f} deg around X (sagittal upright).")
        # Re-ground Z to 0.0
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        min_z_post = float(c_np[:, 2].min())
        if abs(min_z_post) > 1e-4:
            M_ground1 = Matrix.Translation((0.0, 0.0, -min_z_post))
            mesh_obj.data.transform(M_ground1)
            M_total = M_ground1 @ M_total
            mesh_obj.data.update()

        # Sagittal balance / plumb line alignment (only when pitch tilt was present):
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        h_cur = c_np[:, 2].max() - c_np[:, 2].min()
        f_mask = c_np[:, 2] <= c_np[:, 2].min() + 0.08 * h_cur
        p_mask = (c_np[:, 2] >= c_np[:, 2].min() + 0.40 * h_cur) & (c_np[:, 2] <= c_np[:, 2].min() + 0.55 * h_cur)
        if np.sum(f_mask) >= 10 and np.sum(p_mask) >= 10:
            foot_mid_y = 0.5 * (float(c_np[f_mask, 1].min()) + float(c_np[f_mask, 1].max()))
            pelvis_y = float(np.mean(c_np[p_mask, 1]))
            plumb_y = 0.5 * (pelvis_y + foot_mid_y)
            if abs(plumb_y) >= 0.015:
                plumb_applied_y = float(plumb_y)
                M_plumb_y = Matrix.Translation((0.0, -plumb_y, 0.0))
                mesh_obj.data.transform(M_plumb_y)
                M_total = M_plumb_y @ M_total
                mesh_obj.data.update()
                # Keep center_y in transform_meta in exact sync with raw-to-canonical translation
                center_y += (-plumb_applied_y if facing_flipped_180 else plumb_applied_y) / scale
                print(f"[Blender Rig] Applied sagittal plumb line balance shift Y={-plumb_y*1000:.1f} mm.")

    # Phase G2a-3: Coronal roll normalization (lateral head-over-feet tilt).
    # Single-view 3D reconstruction often introduces lateral lean even when the source
    # image is perfectly upright — an artifact of asymmetric geometry generation.
    roll_applied_deg = 0.0
    if normalize_posture and roll_correction_deg is not None and abs(float(roll_correction_deg)) >= 2.0:
        roll_applied_deg = float(roll_correction_deg)
    elif normalize_posture:
        # Measure coronal roll on current canonical coords
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        h_cur = c_np[:, 2].max() - c_np[:, 2].min()
        feet_mask_r = c_np[:, 2] <= c_np[:, 2].min() + 0.08 * h_cur
        head_mask_r = (c_np[:, 2] >= c_np[:, 2].min() + 0.85 * h_cur) & (c_np[:, 2] <= c_np[:, 2].min() + 0.98 * h_cur)
        if np.sum(feet_mask_r) >= 6 and np.sum(head_mask_r) >= 6:
            cf_r = np.mean(c_np[feet_mask_r], axis=0)
            ch_r = np.mean(c_np[head_mask_r], axis=0)
            body_roll_deg = float(np.degrees(np.arctan2(ch_r[0] - cf_r[0], ch_r[2] - cf_r[2])))
            if 2.0 <= abs(body_roll_deg) <= 15.0:
                roll_applied_deg = body_roll_deg

    plumb_applied_x = 0.0
    if abs(roll_applied_deg) >= 2.0:
        # Apply roll as negative Y rotation (corrective: tilts model back to vertical)
        M_roll = Matrix.Rotation(math.radians(-roll_applied_deg), 4, "Y")
        mesh_obj.data.transform(M_roll)
        M_total = M_roll @ M_total
        mesh_obj.data.update()
        print(f"[Blender Rig] Applied coronal roll normalization {-roll_applied_deg:.2f} deg around Y (Phase G2a-3).")
        # Re-ground Z to 0.0
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        min_z_post = float(c_np[:, 2].min())
        if abs(min_z_post) > 1e-4:
            M_ground2 = Matrix.Translation((0.0, 0.0, -min_z_post))
            mesh_obj.data.transform(M_ground2)
            M_total = M_ground2 @ M_total
            mesh_obj.data.update()

        # Coronal plumb line alignment (X axis): center lateral balance
        raw_c = np.empty(len(verts) * 3, dtype=np.float64)
        verts.foreach_get("co", raw_c)
        c_np = raw_c.reshape((-1, 3))
        h_cur = c_np[:, 2].max() - c_np[:, 2].min()
        f_mask_r = c_np[:, 2] <= c_np[:, 2].min() + 0.08 * h_cur
        p_mask_r = (c_np[:, 2] >= c_np[:, 2].min() + 0.40 * h_cur) & (c_np[:, 2] <= c_np[:, 2].min() + 0.55 * h_cur)
        if np.sum(f_mask_r) >= 10 and np.sum(p_mask_r) >= 10:
            foot_mid_x = 0.5 * (float(c_np[f_mask_r, 0].min()) + float(c_np[f_mask_r, 0].max()))
            pelvis_x = float(np.mean(c_np[p_mask_r, 0]))
            plumb_x = 0.5 * (pelvis_x + foot_mid_x)
            if abs(plumb_x) >= 0.015:
                plumb_applied_x = float(plumb_x)
                M_plumb_x = Matrix.Translation((-plumb_x, 0.0, 0.0))
                mesh_obj.data.transform(M_plumb_x)
                M_total = M_plumb_x @ M_total
                mesh_obj.data.update()
                center_x += (plumb_applied_x if facing_flipped_180 else -plumb_applied_x) / scale
                print(f"[Blender Rig] Applied coronal plumb line balance shift X={-plumb_x*1000:.1f} mm.")

    # Recompute normalized bounds
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    bounds = {
        "min_x": min(xs),
        "max_x": max(xs),
        "min_y": min(ys),
        "max_y": max(ys),
        "min_z": min(zs),
        "max_z": max(zs),
        "width_x": max(xs) - min(xs),
        "depth_y": max(ys) - min(ys),
        "height_z": max(zs) - min(zs),
        "facing_axis": detected_facing,
        "detected_facing_axis": detected_facing,
        "facing_confidence": facing_meta["facing_confidence"],
        "facing_source": facing_meta["facing_source"],
        "facing_low_confidence": facing_meta["facing_low_confidence"],
        "facing_warning": facing_meta["facing_warning"],
        "facing_manual_override": facing_manual_override,
        "normalized_facing_axis": "-Y",
        "facing_flipped_180": facing_flipped_180,
        "transform_meta": {
            "center_x": center_x,
            "center_y": center_y,
            "min_z": min_z,
            "scale": scale,
            "target_height": target_height,
            "facing_flipped_180": facing_flipped_180,
            "yaw_deg": -yaw_applied_deg if abs(yaw_applied_deg) >= 2.0 else 0.0,
            "yaw_correction_deg": yaw_applied_deg,
            "pitch_deg": pitch_applied_deg,
            "pitch_correction_deg": pitch_applied_deg,
            "plumb_y_shift": plumb_applied_y,
            "roll_deg": roll_applied_deg,
            "roll_correction_deg": roll_applied_deg,
            "plumb_x_shift": plumb_applied_x,
            "mesh_matrix": [list(row) for row in M_total],
        },
    }
    return mesh_obj, bounds


def _compute_stable_roll_target(name: str, head: Vector, tail: Vector, role: str = "") -> Vector:
    """
    Computes singularity-free, consistent EditBone align_roll target across T-pose, A-pose,
    spine, legs, and feet.
    - Spine & head: front -Y
    - UpperLeg / LowerLeg: front -Y -> X_local = (-1, 0, 0)
    - Foot: dorsal +Z -> X_local = (-1, 0, 0) (matches tibia without 180-deg flip!)
    - Arms/Shoulders: front -Y when coronal/A-pose/vertical (no 180-deg flip when clavicle tilts),
      switching smoothly to +Z only when bone points strictly forward/back (|dir.y| >= 0.85).
    """
    vec = Vector(tail) - Vector(head)
    if vec.length < 1e-6:
        return Vector((0.0, -1.0, 0.0))
    d = vec.normalized()
    low = (name or "").lower()
    r = (role or "").lower()

    if "foot" in low or r == "foot":
        if abs(d.z) < 0.88:
            return Vector((0.0, 0.0, 1.0))
        return Vector((0.0, -1.0, 0.0))

    if any(k in low for k in ("shoulder", "upperarm", "lowerarm", "hand", "wing")) or r in (
        "clavicle", "upper_arm", "lower_arm", "hand", "wing"
    ):
        if abs(d.y) >= 0.85:
            return Vector((0.0, 0.0, 1.0))
        return Vector((0.0, -1.0, 0.0))

    if abs(d.y) >= 0.92:
        return Vector((0.0, 0.0, 1.0))
    return Vector((0.0, -1.0, 0.0))


def apply_mirrored_pose_rotation(arm_obj, bone_base_name: str, left_rot_xyz):
    """
    Applies a local Euler rotation to Left<bone_base_name> and the exact sagittal-mirrored
    (YZ-plane X=0 reflection) rotation to Right<bone_base_name> so pose displacements are mirrored.
    """
    left_name = f"Left{bone_base_name}"
    right_name = f"Right{bone_base_name}"
    pb_l = arm_obj.pose.bones.get(left_name)
    pb_r = arm_obj.pose.bones.get(right_name)
    if pb_l is None or pb_r is None:
        return False

    pb_l.rotation_mode = "XYZ"
    pb_r.rotation_mode = "XYZ"
    pb_l.rotation_euler = Euler(left_rot_xyz, "XYZ")

    r_local_l = Euler(left_rot_xyz, "XYZ").to_matrix()
    r_rest_l = pb_l.bone.matrix_local.to_3x3()
    r_rest_r = pb_r.bone.matrix_local.to_3x3()

    s_x = Matrix(((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    q_world_l = r_rest_l @ r_local_l @ r_rest_l.inverted()
    q_world_r = s_x @ q_world_l @ s_x
    r_local_r = r_rest_r.inverted() @ q_world_r @ r_rest_r
    pb_r.rotation_euler = r_local_r.to_euler("XYZ")
    return True


def _add_edit_bone(arm_data, name, head, tail, parent_name=None, connect=False, roll_target=None, role=""):
    eb = arm_data.edit_bones.new(name)
    eb.head = Vector(head)
    tail_vec = Vector(tail)
    if (tail_vec - eb.head).length < 1e-4:
        tail_vec = eb.head + Vector((0.0, 0.0, 0.05))
    eb.tail = tail_vec
    if parent_name is not None:
        eb.parent = arm_data.edit_bones[parent_name]
        eb.use_connect = connect
    resolved_roll = Vector(roll_target) if roll_target is not None else _compute_stable_roll_target(name, eb.head, eb.tail, role=role)
    eb.align_roll(resolved_roll)
    return eb


def _estimate_arm_pose(mesh_obj, bounds):
    """Estimate shoulder and hand offsets from upper-torso geometry so both T-pose and A-pose meshes align cleanly."""
    h = bounds["height_z"]
    half_w = 0.5 * bounds["width_x"]

    shoulder_x = max(0.11 * h, min(0.20 * h, 0.30 * bounds["width_x"]))
    hand_x = max(shoulder_x + 0.14 * h, min(0.46 * h, max(half_w * 0.88, shoulder_x + 0.18 * h)))
    hand_z = 0.52 * h
    hand_y = 0.0

    # Sample outer arm vertices (between chest and head bottom) to adapt hand height & forward angle
    outer_verts = [
        v.co for v in mesh_obj.data.vertices
        if (0.38 * h <= v.co.z <= 0.84 * h) and (abs(v.co.x) >= shoulder_x * 1.15)
    ]
    if len(outer_verts) >= 12:
        max_abs_x = max(abs(v.x) for v in outer_verts)
        tip_verts = [v for v in outer_verts if abs(v.x) >= max_abs_x * 0.82]
        if tip_verts:
            hand_x = max(shoulder_x + 0.12 * h, min(max_abs_x * 0.96, 0.55 * h))
            avg_z = sum(v.z for v in tip_verts) / len(tip_verts)
            hand_z = max(0.35 * h, min(0.80 * h, avg_z))
            avg_y = sum(v.y for v in tip_verts) / len(tip_verts)
            hand_y = max(-0.20 * h, min(0.20 * h, avg_y))

    shoulder_z = 0.77 * h
    elbow_x = 0.5 * (shoulder_x + hand_x)
    elbow_z = 0.5 * (shoulder_z + hand_z)
    elbow_y = 0.5 * hand_y + 0.015 * h
    return shoulder_x, shoulder_z, elbow_x, elbow_y, elbow_z, hand_x, hand_y, hand_z


def _flip_joint_name_lr(name: str) -> str:
    if name.startswith("FrontLeft"):
        return "FrontRight" + name[9:]
    if name.startswith("FrontRight"):
        return "FrontLeft" + name[10:]
    if name.startswith("BackLeft"):
        return "BackRight" + name[8:]
    if name.startswith("BackRight"):
        return "BackLeft" + name[9:]
    if name.startswith("Left"):
        return "Right" + name[4:]
    if name.startswith("Right"):
        return "Left" + name[5:]
    if name.endswith("_L"):
        return name[:-2] + "_R"
    if name.endswith("_R"):
        return name[:-2] + "_L"
    if "_L_" in name:
        return name.replace("_L_", "_R_", 1)
    if "_R_" in name:
        return name.replace("_R_", "_L_", 1)
    return name


def build_humanoid_armature(mesh_obj, bounds, joints_dict=None, coordinate_space="blender_z_up"):
    h = bounds["height_z"]
    meta = bounds.get("transform_meta", {})
    cx = meta.get("center_x", 0.0)
    cy = meta.get("center_y", 0.0)
    min_z = meta.get("min_z", 0.0)
    sc = meta.get("scale", 1.0)
    mesh_matrix_rows = meta.get("mesh_matrix")
    M_mesh_total = Matrix(mesh_matrix_rows) if mesh_matrix_rows else None
    flipped_180 = bool(meta.get("facing_flipped_180", False))

    def to_vec(raw_tuple_or_vec):
        if raw_tuple_or_vec is None:
            return None
        if M_mesh_total is not None:
            v4 = M_mesh_total @ Vector((float(raw_tuple_or_vec[0]), float(raw_tuple_or_vec[1]), float(raw_tuple_or_vec[2]), 1.0))
            return Vector((v4.x, v4.y, v4.z))
        vx = (raw_tuple_or_vec[0] - cx) * sc
        vy = (raw_tuple_or_vec[1] - cy) * sc
        vz = (raw_tuple_or_vec[2] - min_z) * sc
        if flipped_180:
            vx, vy = -vx, -vy
        return Vector((vx, vy, vz))

    norm_joints = {}
    if joints_dict and isinstance(joints_dict, dict) and coordinate_space != "trimesh_unrotated":
        for k, v in joints_dict.items():
            try:
                norm_joints[k] = to_vec(v)
            except Exception:
                pass

    hip_x = max(0.065 * h, min(0.13 * h, 0.16 * bounds["width_x"]))
    shoulder_x, shoulder_z, elbow_x, elbow_y, elbow_z, hand_x, hand_y, hand_z = _estimate_arm_pose(mesh_obj, bounds)

    arm_data = bpy.data.armatures.new("Falco3DGen_Humanoid_Data")
    arm_obj = bpy.data.objects.new("Falco3DGen_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    set_active_single(arm_obj)

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        # 1. Central spine hierarchy (Unity Mecanim compatible names, facing -Y)
        hips_head = norm_joints.get("Hips") or Vector((0.0, 0.0, 0.50 * h))
        spine_head = norm_joints.get("Spine") or Vector((0.0, 0.0, 0.56 * h))
        chest_head = norm_joints.get("Chest") or Vector((0.0, 0.0, 0.67 * h))
        neck_head = norm_joints.get("Neck") or Vector((0.0, 0.0, 0.79 * h))
        head_head = norm_joints.get("Head") or Vector((0.0, 0.0, 0.85 * h))
        head_tail = head_head + Vector((0.0, 0.0, max(0.10 * h, bounds["max_z"] - head_head.z)))

        _add_edit_bone(arm_data, "Hips", hips_head, spine_head, role="root")
        _add_edit_bone(arm_data, "Spine", spine_head, chest_head, parent_name="Hips", connect=True, role="spine")
        _add_edit_bone(arm_data, "Chest", chest_head, neck_head, parent_name="Spine", connect=True, role="spine")
        _add_edit_bone(arm_data, "Neck", neck_head, head_head, parent_name="Chest", connect=True, role="neck")
        _add_edit_bone(arm_data, "Head", head_head, head_tail, parent_name="Neck", connect=True, role="head")

        # 2. Left & Right Limbs (pose-aware, coherent symmetric rolls)
        for side, sign in (("Left", 1.0), ("Right", -1.0)):
            sh_joint = norm_joints.get(f"{side}Shoulder")
            ua_joint = norm_joints.get(f"{side}UpperArm")
            la_joint = norm_joints.get(f"{side}LowerArm")
            hd_joint = norm_joints.get(f"{side}Hand")

            sh_head = sh_joint or (chest_head + Vector((sign * 0.04 * h, 0.0, 0.0)))
            sh_tail = ua_joint or Vector((sign * shoulder_x, 0.0, shoulder_z))
            ua_head = sh_tail
            la_head = la_joint or Vector((sign * elbow_x, elbow_y, elbow_z))
            hd_head = hd_joint or Vector((sign * hand_x, hand_y, hand_z))
            hd_vec = hd_head - la_head
            hd_dir = hd_vec.normalized() * (0.06 * h) if hd_vec.length > 1e-4 else Vector((sign * 0.06 * h, 0.0, -0.02 * h))
            hd_tail = hd_head + hd_dir

            _add_edit_bone(arm_data, f"{side}Shoulder", sh_head, sh_tail, parent_name="Chest", connect=False, role="clavicle")
            _add_edit_bone(arm_data, f"{side}UpperArm", ua_head, la_head, parent_name=f"{side}Shoulder", connect=True, role="upper_arm")
            _add_edit_bone(arm_data, f"{side}LowerArm", la_head, hd_head, parent_name=f"{side}UpperArm", connect=True, role="lower_arm")
            _add_edit_bone(arm_data, f"{side}Hand", hd_head, hd_tail, parent_name=f"{side}LowerArm", connect=True, role="hand")

            ul_joint = norm_joints.get(f"{side}UpperLeg")
            ll_joint = norm_joints.get(f"{side}LowerLeg")
            ft_joint = norm_joints.get(f"{side}Foot")

            ul_head = ul_joint or Vector((sign * hip_x, 0.0, hips_head.z - 0.01 * h))
            ll_head = ll_joint or Vector((sign * hip_x, 0.0, 0.27 * h))
            ft_head = ft_joint or Vector((sign * hip_x, 0.0, 0.06 * h))
            ft_tail = ft_head + Vector((0.0, -0.09 * h, -0.05 * h))

            _add_edit_bone(arm_data, f"{side}UpperLeg", ul_head, ll_head, parent_name="Hips", connect=False, role="upper_leg")
            _add_edit_bone(arm_data, f"{side}LowerLeg", ll_head, ft_head, parent_name=f"{side}UpperLeg", connect=True, role="lower_leg")
            _add_edit_bone(arm_data, f"{side}Foot", ft_head, ft_tail, parent_name=f"{side}LowerLeg", connect=True, role="foot")
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    return arm_obj


def build_armature_from_graph(mesh_obj, bounds, joints_graph_data: dict, rig_type: str = None):
    """Builds an arbitrary variable-bone-count armature dynamically from SkeletonGraph v2 data."""
    meta = bounds.get("transform_meta", {})
    cx = meta.get("center_x", 0.0)
    cy = meta.get("center_y", 0.0)
    min_z = meta.get("min_z", 0.0)
    sc = meta.get("scale", 1.0)
    mesh_matrix_rows = meta.get("mesh_matrix")
    M_mesh_total = Matrix(mesh_matrix_rows) if mesh_matrix_rows else None
    # Graphs edited in normalized Blender viewer coordinates are already in normalized space when flagged
    already_normalized = (joints_graph_data.get("coordinate_space") == "blender_normalized")
    flipped_180 = bool(meta.get("facing_flipped_180", False)) and not already_normalized

    def _to_vec(pt):
        if already_normalized:
            return Vector((float(pt[0]), float(pt[1]), float(pt[2])))
        if M_mesh_total is not None:
            v4 = M_mesh_total @ Vector((float(pt[0]), float(pt[1]), float(pt[2]), 1.0))
            return Vector((v4.x, v4.y, v4.z))
        vx = (float(pt[0]) - cx) * sc
        vy = (float(pt[1]) - cy) * sc
        vz = (float(pt[2]) - min_z) * sc
        if flipped_180:
            vx, vy = -vx, -vy
        return Vector((vx, vy, vz))

    resolved_rig = str(rig_type or joints_graph_data.get("rig_type") or "generic").lower()
    arm_data_name = "Falco3DGen_Humanoid_Data" if resolved_rig == "humanoid" else "Falco3DGen_Generic_Data"
    arm_data = bpy.data.armatures.new(arm_data_name)
    arm_obj = bpy.data.objects.new("Falco3DGen_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    set_active_single(arm_obj)

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bones_list = joints_graph_data.get("bones", [])
        by_name = {b["name"]: dict(b) for b in bones_list}

        created_set = set()

        def _ensure_bone(bname):
            if bname in created_set:
                return
            b = by_name[bname]
            pname = b.get("parent")
            if pname and pname in by_name and pname not in created_set:
                _ensure_bone(pname)
            h_vec = _to_vec(b["head"])
            t_vec = _to_vec(b["tail"])
            eb = _add_edit_bone(
                arm_data,
                bname,
                h_vec,
                t_vec,
                parent_name=pname if (pname and pname in created_set) else None,
                connect=bool(b.get("connect", False)) and (pname in created_set),
                role=str(b.get("role", "")),
            )
            roll_deg = float(b.get("roll_deg", 0.0) or 0.0)
            if abs(roll_deg) > 1e-4:
                eb.roll += math.radians(roll_deg)
            eb.use_deform = bool(b.get("deform", True))
            created_set.add(bname)

        for b_item in by_name:
            _ensure_bone(b_item)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    return arm_obj


def build_prop_armature(bounds):
    h = bounds["height_z"]
    arm_data = bpy.data.armatures.new("Falco3DGen_Prop_Data")
    arm_obj = bpy.data.objects.new("Falco3DGen_Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    set_active_single(arm_obj)

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        _add_edit_bone(arm_data, "Root", (0.0, 0.0, 0.0), (0.0, 0.0, 0.20 * h),
                       roll_target=(0.0, -1.0, 0.0))
        _add_edit_bone(arm_data, "Pivot", (0.0, 0.0, 0.20 * h), (0.0, 0.0, 0.75 * h),
                       parent_name="Root", connect=True, roll_target=(0.0, -1.0, 0.0))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    return arm_obj


def assign_prop_weights(mesh_obj, arm_obj):
    mesh_obj.parent = arm_obj
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in mesh_obj.modifiers)
    if not has_arm_mod:
        mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj

    mesh_obj.vertex_groups.clear()
    mesh_obj.vertex_groups.new(name="Root")
    pivot_vg = mesh_obj.vertex_groups.new(name="Pivot")
    all_indices = [v.index for v in mesh_obj.data.vertices]
    pivot_vg.add(all_indices, 1.0, "REPLACE")
    return len(all_indices), False


def assign_mechanical_rigid_weights(mesh_obj, arm_obj, bounds):
    """
    100% rigid per-component / hard-partition skinning for mechanical props and articulated weapons.
    Every vertex receives exactly 1 bone influence with weight 1.0 (zero soft organic blending).
    """
    mesh_obj.parent = arm_obj
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in mesh_obj.modifiers)
    if not has_arm_mod:
        mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj

    mesh_obj.vertex_groups.clear()
    bones = [b for b in arm_obj.data.bones if b.use_deform]
    if not bones:
        return 0, False
    vgroups = [mesh_obj.vertex_groups.new(name=b.name) for b in bones]

    verts = mesh_obj.data.vertices
    n_orig_verts = len(verts)
    if n_orig_verts == 0:
        return 0, False

    h = max(float(bounds.get("height_z", 1.5)), 1e-4)
    raw_co = np.empty(n_orig_verts * 3, dtype=np.float64)
    verts.foreach_get("co", raw_co)
    co_local = raw_co.reshape((-1, 3))

    arm_inv_mesh = arm_obj.matrix_world.inverted() @ mesh_obj.matrix_world
    rot3 = np.array(arm_inv_mesh.to_3x3(), dtype=np.float64)
    trans3 = np.array(arm_inv_mesh.translation[:], dtype=np.float64)
    pts_raw = co_local @ rot3.T + trans3

    weld_eps = max(2e-4 * h, 1e-5)
    weld_q = np.round(pts_raw / weld_eps).astype(np.int64)
    _, uniq_first, weld_inv = np.unique(weld_q, axis=0, return_index=True, return_inverse=True)
    n_verts = len(uniq_first)
    weld_counts = np.bincount(weld_inv, minlength=n_verts).astype(np.float64)[:, None]
    pts = np.zeros((n_verts, 3), dtype=np.float64)
    for ax in range(3):
        pts[:, ax] = np.bincount(weld_inv, weights=pts_raw[:, ax], minlength=n_verts)
    pts /= np.maximum(weld_counts, 1.0)

    heads = np.array([b.head_local[:] for b in bones], dtype=np.float64)
    tails = np.array([b.tail_local[:] for b in bones], dtype=np.float64)
    seg_vecs = tails - heads
    seg_len_sq = np.maximum(np.sum(seg_vecs * seg_vecs, axis=1), 1e-10)
    n_bones = len(bones)

    edges_obj = mesh_obj.data.edges
    n_raw_edges = len(edges_obj)
    if n_raw_edges > 0:
        raw_edges = np.empty(n_raw_edges * 2, dtype=np.int32)
        edges_obj.foreach_get("vertices", raw_edges)
        raw_pairs = raw_edges.reshape((-1, 2))
        eu_w = weld_inv[raw_pairs[:, 0]]
        ev_w = weld_inv[raw_pairs[:, 1]]
        keep_we = eu_w != ev_w
        edges = np.column_stack([eu_w[keep_we], ev_w[keep_we]])
        if len(edges) > 0:
            edges = np.unique(np.sort(edges, axis=1), axis=0)
    else:
        edges = np.empty((0, 2), dtype=np.int32)

    if len(edges) > 0:
        cc_rows = np.concatenate([edges[:, 0], edges[:, 1]])
        cc_cols = np.concatenate([edges[:, 1], edges[:, 0]])
        cc_adj = sp.coo_matrix((np.ones(len(cc_rows), dtype=np.float64), (cc_rows, cc_cols)), shape=(n_verts, n_verts)).tocsr()
        n_comp, comp_labels = csgraph.connected_components(cc_adj, directed=False)
    else:
        n_comp = 1
        comp_labels = np.zeros(n_verts, dtype=np.int32)

    assigned_bone_w = np.zeros(n_verts, dtype=np.int32)
    if n_comp >= 2:
        for cid in range(n_comp):
            cmask = (comp_labels == cid)
            c_pts = pts[cmask]
            c_cent = c_pts.mean(axis=0)
            best_bi = 0
            best_d = 1e18
            for bi in range(n_bones):
                ab = seg_vecs[bi]
                t_c = float(np.clip(np.dot(c_cent - heads[bi], ab) / seg_len_sq[bi], 0.0, 1.0))
                closest = heads[bi] + t_c * ab
                d = float(np.linalg.norm(c_cent - closest))
                if d < best_d:
                    best_d = d
                    best_bi = bi
            assigned_bone_w[cmask] = best_bi
    else:
        d_mat = np.empty((n_verts, n_bones), dtype=np.float64)
        for bi in range(n_bones):
            ab = seg_vecs[bi]
            ap = pts - heads[bi]
            t = np.clip(np.dot(ap, ab) / seg_len_sq[bi], 0.0, 1.0)
            closest = heads[bi] + t[:, None] * ab
            d_mat[:, bi] = np.linalg.norm(pts - closest, axis=1)
        assigned_bone_w = np.argmin(d_mat, axis=1)

    assigned_orig = assigned_bone_w[weld_inv]
    for bi, vg in enumerate(vgroups):
        idx_list = np.where(assigned_orig == bi)[0].tolist()
        if idx_list:
            vg.add(idx_list, 1.0, "REPLACE")

    return n_orig_verts, False


def _compute_bone_tree_topology(arm_obj, bounds):
    """
    Computes bone geometry, tree distance matrix (BFS hops along parent-child hierarchy),
    and purely geometric left/center/right side labels without relying on fixed bone names.
    """
    bones = [b for b in arm_obj.data.bones if b.use_deform]
    n_b = len(bones)
    h = max(bounds["height_z"], 1e-4)
    name_to_idx = {b.name: i for i, b in enumerate(bones)}

    heads = np.array([b.head_local[:] for b in bones], dtype=np.float64)
    tails = np.array([b.tail_local[:] for b in bones], dtype=np.float64)

    # Estimate sagittal spine midline relative to armature root bone (handles non-centered meshes cleanly)
    mid_x = 0.5 * (heads[:, 0] + tails[:, 0])
    root_indices = [i for i, b in enumerate(bones) if b.parent is None]
    anchor_x = float(mid_x[root_indices[0]]) if root_indices else float(np.median(mid_x))
    central_mask = (np.abs(heads[:, 0] - anchor_x) < 0.075 * h) & (np.abs(tails[:, 0] - anchor_x) < 0.075 * h)
    sagittal_x = float(np.median(mid_x[central_mask])) if np.any(central_mask) else anchor_x

    # Identify children count per bone to detect axial spine hubs vs lateral paired limbs
    children_of = [[] for _ in range(n_b)]
    for i, b in enumerate(bones):
        p = b.parent
        while p is not None and not p.use_deform:
            p = p.parent
        if p is not None and p.name in name_to_idx:
            children_of[name_to_idx[p.name]].append(i)

    sides = []
    for i, b in enumerate(bones):
        hx = heads[i, 0] - sagittal_x
        tx = tails[i, 0] - sagittal_x
        mx = 0.5 * (hx + tx)
        low = b.name.lower()
        is_explicit_left = low.startswith(("left", "frontleft", "backleft")) or "_l_" in low or low.endswith("_l")
        is_explicit_right = low.startswith(("right", "frontright", "backright")) or "_r_" in low or low.endswith("_r")
        if is_explicit_left:
            sides.append("left")
        elif is_explicit_right:
            sides.append("right")
        elif len(children_of[i]) >= 2 or (b.parent is None) or (abs(hx) < 0.06 * h and abs(tx) < 0.06 * h and abs(tx - hx) < 0.05 * h):
            # Axial spine / torso / head / tail hub
            sides.append("center")
        elif mx > 0.022 * h or (mx >= 0.0 and tx > 0.03 * h):
            sides.append("left")
        elif mx < -0.022 * h or (mx <= 0.0 and tx < -0.03 * h):
            sides.append("right")
        else:
            sides.append("center")

    # Build undirected tree adjacency and run all-pairs BFS distance
    adj = [[] for _ in range(n_b)]
    for i, b in enumerate(bones):
        p = b.parent
        while p is not None and not p.use_deform:
            p = p.parent
        if p is not None and p.name in name_to_idx:
            pi = name_to_idx[p.name]
            adj[i].append(pi)
            adj[pi].append(i)

    tree_dist = np.full((n_b, n_b), 99, dtype=np.int32)
    for src in range(n_b):
        tree_dist[src, src] = 0
        queue = [src]
        q_pos = 0
        while q_pos < len(queue):
            curr = queue[q_pos]
            q_pos += 1
            for nxt in adj[curr]:
                if tree_dist[src, nxt] > tree_dist[src, curr] + 1:
                    tree_dist[src, nxt] = tree_dist[src, curr] + 1
                    queue.append(nxt)

    return bones, heads, tails, sides, sagittal_x, tree_dist


def assign_defensive_geodesic_weights(mesh_obj, arm_obj, bounds, max_influences=4):
    """
    Topology-aware geodesic & normal-visibility skinning solver for arbitrary skeletal graphs.
    Enforces:
    1. Bilateral L/R sagittal separation (prevents opposite arm/leg bleed).
    2. Surface geodesic propagation (handles close limbs across air gaps via mesh connectivity).
    3. Outward surface normal visibility check (penalizes external bones facing the back of a wall).
    4. Kinematic branch isolation via armature tree hops (no torso<->distal-arm bleed, arbitrary N bones).
    5. Exact cap at `max_influences`, threshold >= 0.01, sum(weights) == 1.0, 0 unweighted vertices.
    """
    mesh_obj.parent = arm_obj
    has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in mesh_obj.modifiers)
    if not has_arm_mod:
        mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm_obj

    mesh_obj.vertex_groups.clear()
    bones, heads, tails, sides, sagittal_x, tree_dist = _compute_bone_tree_topology(arm_obj, bounds)
    if not bones:
        return 0

    vgroups = [mesh_obj.vertex_groups.new(name=b.name) for b in bones]
    verts = mesh_obj.data.vertices
    n_verts = len(verts)
    if n_verts == 0:
        return 0

    h = max(bounds.get("height_z", 1.8), 1e-4)
    raw_co = np.empty(n_verts * 3, dtype=np.float64)
    raw_no = np.empty(n_verts * 3, dtype=np.float64)
    verts.foreach_get("co", raw_co)
    verts.foreach_get("normal", raw_no)
    co_local = raw_co.reshape((-1, 3))
    no_local = raw_no.reshape((-1, 3))

    # Transform mesh vertices and normals into armature local space
    arm_inv_mesh = arm_obj.matrix_world.inverted() @ mesh_obj.matrix_world
    rot3 = np.array(arm_inv_mesh.to_3x3(), dtype=np.float64)
    trans3 = np.array(arm_inv_mesh.translation[:], dtype=np.float64)
    pts_raw = co_local @ rot3.T + trans3
    norms_raw = no_local @ rot3.T
    n_len = np.linalg.norm(norms_raw, axis=1, keepdims=True)
    norms_raw = norms_raw / np.maximum(n_len, 1e-8)

    # Weld coincident UV-seam / flat-shaded corner vertices before topological solving so split edges never tear
    n_orig_verts = n_verts
    weld_eps = max(2e-4 * h, 1e-5)
    weld_q = np.round(pts_raw / weld_eps).astype(np.int64)
    _, uniq_first, weld_inv = np.unique(weld_q, axis=0, return_index=True, return_inverse=True)
    n_verts = len(uniq_first)
    weld_counts = np.bincount(weld_inv, minlength=n_verts).astype(np.float64)[:, None]
    pts = np.zeros((n_verts, 3), dtype=np.float64)
    norms = np.zeros((n_verts, 3), dtype=np.float64)
    for ax in range(3):
        pts[:, ax] = np.bincount(weld_inv, weights=pts_raw[:, ax], minlength=n_verts)
        norms[:, ax] = np.bincount(weld_inv, weights=norms_raw[:, ax], minlength=n_verts)
    pts /= np.maximum(weld_counts, 1.0)
    norms /= np.maximum(np.linalg.norm(norms, axis=1, keepdims=True), 1e-8)

    n_bones = len(bones)
    seg_vecs = tails - heads
    seg_lens = np.linalg.norm(seg_vecs, axis=1)
    seg_len_sq = np.maximum(np.sum(seg_vecs * seg_vecs, axis=1), 1e-10)
    side_arr = np.array(sides)
    is_left_bone = (side_arr == "left")
    is_right_bone = (side_arr == "right")
    is_center_bone = (side_arr == "center")
    dist_to_center = (
        np.min(tree_dist[:, is_center_bone], axis=1)
        if np.any(is_center_bone)
        else np.zeros(n_bones, dtype=np.int32)
    )

    # Detect bones whose entire segment sits outside the mesh surface (e.g. unmodeled added tails)
    sample_step = max(1, n_verts // 4000)
    pts_sub = pts[::sample_step]
    bone_external_pen = np.ones(n_bones, dtype=np.float64)
    for bi in range(n_bones):
        ab = seg_vecs[bi]
        ap = pts_sub - heads[bi]
        t_sub = np.clip(np.dot(ap, ab) / seg_len_sq[bi], 0.0, 1.0)
        closest_sub = heads[bi] + t_sub[:, None] * ab
        min_surf_d = float(np.min(np.linalg.norm(pts_sub - closest_sub, axis=1)))
        if min_surf_d > 0.06 * h:
            bone_external_pen[bi] = 4.0

    def _compute_raw_d_seg(p_pts):
        n_p = len(p_pts)
        d_raw = np.empty((n_p, n_bones), dtype=np.float64)
        for bi in range(n_bones):
            ab = seg_vecs[bi]
            ap = p_pts - heads[bi]
            t = np.clip(np.dot(ap, ab) / seg_len_sq[bi], 0.0, 1.0)
            closest = heads[bi] + t[:, None] * ab
            d_raw[:, bi] = np.linalg.norm(p_pts - closest, axis=1)
        return d_raw

    def _compute_d_eff(p_pts, p_norms):
        n_p = len(p_pts)
        d_seg = np.empty((n_p, n_bones), dtype=np.float64)
        vis_pen = np.ones((n_p, n_bones), dtype=np.float64)
        px_rel_p = np.abs(p_pts[:, 0] - sagittal_x)
        in_medial_col = px_rel_p <= 0.14 * h
        far_lateral = px_rel_p > 0.22 * h

        for bi in range(n_bones):
            ab = seg_vecs[bi]
            ap = p_pts - heads[bi]
            t = np.clip(np.dot(ap, ab) / seg_len_sq[bi], 0.0, 1.0)
            closest = heads[bi] + t[:, None] * ab
            diff = p_pts - closest
            dist = np.linalg.norm(diff, axis=1)
            d_seg[:, bi] = dist
            cos_v = np.sum(diff * p_norms, axis=1) / np.maximum(dist, 1e-5)
            backside = cos_v < -0.25
            vis_pen[backside, bi] = 1.35
            if is_center_bone[bi]:
                vis_pen[in_medial_col, bi] *= 0.78
                vis_pen[far_lateral, bi] *= 2.5
            if bone_external_pen[bi] > 1.0:
                vis_pen[:, bi] *= bone_external_pen[bi]
        return d_seg, d_seg * vis_pen

    # Bilateral spatial soft-ramp + hard outer mask (smooth 0.6% sagittal transition, <1% contra/dual leg bleed)
    mid_inner = 0.001 * h
    mid_outer = 0.006 * h
    px_rel = pts[:, 0] - sagittal_x
    bilateral_forbidden = np.zeros((n_verts, n_bones), dtype=bool)
    bilateral_weight_mult = np.ones((n_verts, n_bones), dtype=np.float64)
    if np.any(is_left_bone) and np.any(is_right_bone):
        bilateral_forbidden |= np.outer(px_rel < -mid_outer, is_left_bone)
        bilateral_forbidden |= np.outer(px_rel > mid_outer, is_right_bone)
        ramp_l = np.clip((px_rel - (-mid_outer)) / max(mid_outer - mid_inner, 1e-5), 0.0, 1.0)
        ramp_r = np.clip((mid_outer - px_rel) / max(mid_outer - mid_inner, 1e-5), 0.0, 1.0)
        bilateral_weight_mult[:, is_left_bone] *= ramp_l[:, None]
        bilateral_weight_mult[:, is_right_bone] *= ramp_r[:, None]

    # Build topology graph (direct vertex graph for <=35k verts, topology-preserving cluster graph for dense meshes)
    edges_obj = mesh_obj.data.edges
    n_raw_edges = len(edges_obj)
    raw_edges = np.empty(n_raw_edges * 2, dtype=np.int32)
    edges_obj.foreach_get("vertices", raw_edges)
    raw_pairs = raw_edges.reshape((-1, 2))
    eu_w = weld_inv[raw_pairs[:, 0]]
    ev_w = weld_inv[raw_pairs[:, 1]]
    keep_we = eu_w != ev_w
    edges = np.column_stack([eu_w[keep_we], ev_w[keep_we]])
    if len(edges) > 0:
        edges = np.unique(np.sort(edges, axis=1), axis=0)
    n_edges = len(edges)

    # Identify connected components on welded mesh vertices to handle multi-part rigid primitive mannequins cleanly
    if n_edges > 0:
        cc_rows = np.concatenate([edges[:, 0], edges[:, 1]])
        cc_cols = np.concatenate([edges[:, 1], edges[:, 0]])
        cc_adj = sp.coo_matrix((np.ones(len(cc_rows), dtype=np.float64), (cc_rows, cc_cols)), shape=(n_verts, n_verts)).tocsr()
        n_comp, comp_labels = csgraph.connected_components(cc_adj, directed=False)
    else:
        n_comp = n_verts
        comp_labels = np.arange(n_verts, dtype=np.int32)
    comp_counts = np.bincount(comp_labels, minlength=n_comp)
    max_comp_verts = int(comp_counts.max()) if n_comp > 0 else 0

    name_to_bidx = {b.name: i for i, b in enumerate(bones)}
    branch_socket_dx = np.zeros(n_bones, dtype=np.float64)
    branch_socket_z = np.zeros(n_bones, dtype=np.float64)
    is_clavicle_bridge = np.zeros(n_bones, dtype=bool)
    bone_depth = np.zeros(n_bones, dtype=np.int32)
    for bi, b in enumerate(bones):
        depth_cnt = 0
        p_walk = b.parent
        while p_walk is not None:
            if p_walk.use_deform and p_walk.name in name_to_bidx:
                depth_cnt += 1
            p_walk = p_walk.parent
        bone_depth[bi] = depth_cnt
        curr = b
        while curr is not None and not is_center_bone[name_to_bidx.get(curr.name, bi)]:
            p = curr.parent
            while p is not None and not p.use_deform:
                p = p.parent
            if p is None or (p.name in name_to_bidx and is_center_bone[name_to_bidx[p.name]]):
                root_i = name_to_bidx[curr.name]
                r_hx = abs(heads[root_i, 0] - sagittal_x)
                r_tx = abs(tails[root_i, 0] - sagittal_x)
                branch_socket_dx[bi] = max(r_hx, r_tx)
                branch_socket_z[bi] = heads[root_i, 2]
                if bi == root_i and r_hx < 0.075 * h and r_tx >= 0.09 * h:
                    is_clavicle_bridge[bi] = True
                break
            curr = p

    if 4 <= n_comp <= 64 and max_comp_verts <= 1500:
        # Multi-part rigid primitive mode: assign each connected rigid piece cleanly to a single bone without tearing
        mids = 0.5 * (heads + tails)
        parent_idx_map = {}
        for bi, b in enumerate(bones):
            p = b.parent
            while p is not None and not p.use_deform:
                p = p.parent
            parent_idx_map[bi] = name_to_bidx[p.name] if (p is not None and p.name in name_to_bidx) else -1

        def _is_ancestor(anc_bi: int, desc_bi: int) -> bool:
            cur = desc_bi
            while cur != -1:
                if cur == anc_bi:
                    return True
                cur = parent_idx_map.get(cur, -1)
            return False

        W = np.zeros((n_verts, n_bones), dtype=np.float64)
        all_non_clav = [
            bi for bi, b in enumerate(bones)
            if not is_clavicle_bridge[bi] and b.name not in ("LeftShoulder", "RightShoulder")
        ]
        if not all_non_clav:
            all_non_clav = list(range(n_bones))
        has_lr = bool(np.any(is_left_bone) and np.any(is_right_bone))

        for c in range(n_comp):
            c_mask = (comp_labels == c)
            cp = pts[c_mask]
            c_cent = cp.mean(axis=0)
            c_min = cp.min(axis=0)
            c_max = cp.max(axis=0)
            if has_lr:
                if c_min[0] > sagittal_x:
                    cand_bones = [bi for bi in all_non_clav if sides[bi] != "right"]
                elif c_max[0] < sagittal_x:
                    cand_bones = [bi for bi in all_non_clav if sides[bi] != "left"]
                else:
                    cand_bones = [bi for bi in all_non_clav if sides[bi] == "center"]
                if not cand_bones:
                    cand_bones = list(all_non_clav)
            else:
                cand_bones = list(all_non_clav)

            c_box_center = 0.5 * (c_min + c_max)
            scores = {}
            for bi in cand_bones:
                ab = seg_vecs[bi]
                l2 = float(seg_len_sq[bi])
                t_c = float(np.clip(np.dot(c_cent - heads[bi], ab) / l2, 0.0, 1.0))
                seg_pt = heads[bi] + t_c * ab
                d_cent_seg = float(np.linalg.norm(c_cent - seg_pt))
                d_box_mid = float(np.linalg.norm(c_box_center - mids[bi]))
                d_box_head = float(np.linalg.norm(c_box_center - heads[bi]))
                scores[bi] = 0.45 * d_cent_seg + 0.35 * d_box_mid + 0.20 * d_box_head

            min_score = min(scores.values())
            pad = 0.02 * h
            in_bbox_cands = []
            for bi, sc_val in scores.items():
                if sc_val > min_score + 0.08 * h:
                    continue
                h_in = bool(np.all((heads[bi] >= c_min - pad) & (heads[bi] <= c_max + pad)))
                m_in = bool(np.all((mids[bi] >= c_min - pad) & (mids[bi] <= c_max + pad)))
                if h_in or m_in:
                    in_bbox_cands.append(bi)

            ax = int(np.argmax(c_max - c_min))
            span = max(float(c_max[ax] - c_min[ax]), 1e-6)
            u_proj = (cp[:, ax] - c_min[ax]) / span
            mid_frac = float(np.mean((u_proj >= 0.28) & (u_proj <= 0.72)))
            is_unsubdivided_strut = (mid_frac < 0.15) or (len(cp) <= 64)

            has_chain_overlap = any(
                i != j and _is_ancestor(in_bbox_cands[i], in_bbox_cands[j])
                for i in range(len(in_bbox_cands))
                for j in range(len(in_bbox_cands))
            )
            if len(in_bbox_cands) >= 2 and is_unsubdivided_strut and has_chain_overlap:
                chosen_bi = min(in_bbox_cands, key=lambda bi: (int(bone_depth[bi]), scores[bi]))
            else:
                chosen_bi = min(scores, key=scores.get)

            W[c_mask, chosen_bi] = 1.0

        # Guard strict axial torso core so nearby/hip-resting arm spheres never pull core spine/torso verts
        if np.any(is_center_bone):
            center_indices = np.where(is_center_bone)[0]
            center_z_vals = np.concatenate([heads[is_center_bone, 2], tails[is_center_bone, 2]])
            center_z_min = float(np.min(center_z_vals))
            center_z_max = float(np.max(center_z_vals))
            spine_span = max(center_z_max - center_z_min, 0.10 * h)
            mids_center = mids[center_indices]
            arm_socks = [
                branch_socket_dx[bi] for bi in range(n_bones)
                if not is_center_bone[bi] and not is_clavicle_bridge[bi]
                and branch_socket_z[bi] >= center_z_min + 0.25 * spine_span
                and branch_socket_dx[bi] > 0.05 * h
            ]
            core_half_x = min(0.101 * h, 0.78 * min(arm_socks)) if arm_socks else 0.065 * h
            assigned_bi = np.argmax(W, axis=1)
            core_mask = (
                (np.abs(pts[:, 0] - sagittal_x) <= core_half_x)
                & (pts[:, 2] >= center_z_min - 0.15 * h)
                & (pts[:, 2] <= center_z_max + 0.04 * h)
            )
            bad_core_mask = (
                core_mask
                & (~is_center_bone[assigned_bi])
                & (branch_socket_z[assigned_bi] >= center_z_min + 0.25 * spine_span)
            )
            if np.any(bad_core_mask):
                bad_pts = pts[bad_core_mask]
                d_center = np.linalg.norm(bad_pts[:, None, :] - mids_center[None, :, :], axis=2)
                nearest_c_bi = center_indices[np.argmin(d_center, axis=1)]
                W[bad_core_mask, :] = 0.0
                W[np.where(bad_core_mask)[0], nearest_c_bi] = 1.0

        W_orig = W[weld_inv]
        for bi, vg in enumerate(vgroups):
            col = W_orig[:, bi]
            nz = np.where(col >= 0.01)[0]
            for vi in nz:
                vg.add([int(vi)], float(col[vi]), "REPLACE")
        return n_orig_verts

    if n_verts <= 35000:
        node_idx_of_vert = np.arange(n_verts, dtype=np.int32)
        c_pts = pts
        c_norms = norms
        c_edges = edges
        c_bilat = bilateral_forbidden
    else:
        grid_step = max(h / 72.0, 1e-4)
        qcoords = np.floor((pts - pts.min(axis=0)) / grid_step).astype(np.int64)
        _, uniq_idx, inv = np.unique(qcoords, axis=0, return_index=True, return_inverse=True)
        n_c = len(uniq_idx)
        counts = np.bincount(inv, minlength=n_c).astype(np.float64)[:, None]
        c_pts = np.zeros((n_c, 3), dtype=np.float64)
        c_norms = np.zeros((n_c, 3), dtype=np.float64)
        for ax in range(3):
            c_pts[:, ax] = np.bincount(inv, weights=pts[:, ax], minlength=n_c)
            c_norms[:, ax] = np.bincount(inv, weights=norms[:, ax], minlength=n_c)
        c_pts /= np.maximum(counts, 1.0)
        c_norms /= np.maximum(np.linalg.norm(c_norms, axis=1, keepdims=True), 1e-8)

        ce_u = inv[edges[:, 0]]
        ce_v = inv[edges[:, 1]]
        keep_e = ce_u != ce_v
        c_edges = np.column_stack([ce_u[keep_e], ce_v[keep_e]])
        if len(c_edges) > 0:
            c_edges = np.unique(np.sort(c_edges, axis=1), axis=0)
        c_bilat = np.zeros((n_c, n_bones), dtype=bool)
        c_rel = c_pts[:, 0] - sagittal_x
        if np.any(is_left_bone) and np.any(is_right_bone):
            c_bilat |= np.outer(c_rel < -mid_outer, is_left_bone)
            c_bilat |= np.outer(c_rel > mid_outer, is_right_bone)
        node_idx_of_vert = inv

    n_nodes = len(c_pts)
    if len(c_edges) > 0:
        ew = np.linalg.norm(c_pts[c_edges[:, 0]] - c_pts[c_edges[:, 1]], axis=1)
        ew = np.maximum(ew, 1e-5)
        rows = np.concatenate([c_edges[:, 0], c_edges[:, 1]])
        cols = np.concatenate([c_edges[:, 1], c_edges[:, 0]])
        vals = np.concatenate([ew, ew])
        adj = sp.coo_matrix((vals, (rows, cols)), shape=(n_nodes, n_nodes)).tocsr()
    else:
        adj = sp.csr_matrix((n_nodes, n_nodes), dtype=np.float64)

    _, d_eff_nodes = _compute_d_eff(c_pts, c_norms)
    d_eff_masked = np.where(c_bilat, 1e6, d_eff_nodes)
    voronoi_node = np.argmin(d_eff_masked, axis=1)

    # Multi-source surface geodesic distance per bone (uniform meters)
    G_nodes = np.empty((n_nodes, n_bones), dtype=np.float64)
    for bi in range(n_bones):
        seeds = np.where((voronoi_node == bi) & (~c_bilat[:, bi]))[0]
        if len(seeds) > 8:
            thresh = np.percentile(d_eff_nodes[seeds, bi], 55)
            seeds = seeds[d_eff_nodes[seeds, bi] <= thresh]
        elif len(seeds) == 0:
            allowed_nodes = np.where(~c_bilat[:, bi])[0]
            if len(allowed_nodes) > 0:
                nearest_k = np.argsort(d_eff_nodes[allowed_nodes, bi])[:min(4, len(allowed_nodes))]
                seeds = allowed_nodes[nearest_k]
        if len(seeds) > 0:
            dist_geo = csgraph.dijkstra(adj, directed=False, indices=seeds, min_only=True)
            inf_mask = ~np.isfinite(dist_geo)
            if np.any(inf_mask):
                dist_geo[inf_mask] = d_eff_nodes[inf_mask, bi] * 2.2
            G_nodes[:, bi] = dist_geo * bone_external_pen[bi]
        else:
            G_nodes[:, bi] = d_eff_nodes[:, bi] * 2.2 * bone_external_pen[bi]

    # Map cluster geodesic back to full vertices and fuse with exact per-vertex visibility distance
    if n_verts > 35000:
        d_raw_verts, d_eff_verts = _compute_d_eff(pts, norms)
    else:
        d_raw_verts = _compute_raw_d_seg(pts)
        d_eff_verts = d_eff_nodes

    G_verts = G_nodes[node_idx_of_vert]
    comb_dist = 0.60 * d_eff_verts + 0.40 * G_verts
    comb_dist[bilateral_forbidden] = 1e6

    physical_mask = ~bilateral_forbidden
    envelope_mult = bilateral_weight_mult.copy()
    if np.any(is_center_bone):
        abs_px = np.abs(px_rel)
        d_seg_center_min = np.min(d_raw_verts[:, is_center_bone], axis=1)
        center_z_vals = np.concatenate([heads[is_center_bone, 2], tails[is_center_bone, 2]])
        center_z_min = float(np.min(center_z_vals))
        center_z_max = float(np.max(center_z_vals))
        spine_span = max(center_z_max - center_z_min, 0.10 * h)
        in_torso_pelvis_z = (pts[:, 2] >= max(0.22 * h, center_z_min - 0.22 * h)) & (pts[:, 2] <= center_z_max + 0.04 * h)

        for bi in range(n_bones):
            if is_center_bone[bi] or is_clavicle_bridge[bi]:
                continue
            sock_dx = branch_socket_dx[bi]
            is_upper_branch = branch_socket_z[bi] >= (center_z_min + 0.25 * spine_span)
            # Upper lateral limbs beyond clavicle (arms/wings): keep axial torso + pelvis core clean
            if is_upper_branch and sock_dx >= 0.085 * h:
                m_inner = min(0.101 * h, 0.78 * sock_dx)
                m_outer = min(0.130 * h, 0.95 * sock_dx)
                zone = in_torso_pelvis_z & (d_seg_center_min <= 0.28 * h)
                blk = zone & (abs_px <= m_inner)
                soft_w = np.clip((abs_px - m_inner) / max(m_outer - m_inner, 1e-5), 0.0, 1.0)
                envelope_mult[zone, bi] *= np.where(blk[zone], 0.0, soft_w[zone])
                physical_mask[blk, bi] = False
            elif dist_to_center[bi] >= 2:
                # Narrower/lower lateral limbs (distal leg parts): keep strictly clear of axial torso above pelvis
                m_inner = 0.072 * h
                m_outer = 0.095 * h
                core_trunk = (pts[:, 2] >= center_z_min + 0.04 * h) & (d_seg_center_min <= 0.16 * h)
                blk = core_trunk & (abs_px <= m_inner)
                soft_w = np.clip((abs_px - m_inner) / max(m_outer - m_inner, 1e-5), 0.0, 1.0)
                envelope_mult[core_trunk, bi] *= np.where(blk[core_trunk], 0.0, soft_w[core_trunk])
                physical_mask[blk, bi] = False

    # Uniform smooth metric Gaussian weights + excess-distance shift (prevents Voronoi snap & rank-5 pruning cliffs)
    sigmas = np.clip(0.50 * np.maximum(seg_lens, 0.04 * h), 0.045 * h, 0.090 * h)
    comb_masked = np.where(physical_mask, comb_dist, 1e6)
    d_min_row = np.min(comb_masked, axis=1, keepdims=True)
    d_min_safe = np.where(d_min_row < 1e5, d_min_row, 0.0)
    excess = np.maximum(comb_dist - 0.85 * d_min_safe, 0.0)
    W = np.exp(-(excess ** 2) / (2.0 * (sigmas[None, :] ** 2))) * envelope_mult
    W[~physical_mask] = 0.0

    # Multi-scale topology-aware Laplacian smoothing (keeps bilateral zeroing per cluster step so groin never bleeds)
    if n_verts > 35000 and len(c_edges) > 0:
        W_c = np.zeros((n_nodes, n_bones), dtype=np.float64)
        for bi in range(n_bones):
            W_c[:, bi] = np.bincount(node_idx_of_vert, weights=W[:, bi], minlength=n_nodes)
        W_c /= np.maximum(np.bincount(node_idx_of_vert, minlength=n_nodes)[:, None], 1.0)
        cu, cv = c_edges[:, 0], c_edges[:, 1]
        c_deg = np.bincount(np.concatenate([cu, cv]), minlength=n_nodes).astype(np.float64)
        inv_c_deg = 1.0 / np.maximum(c_deg, 1.0)
        for _ in range(8):
            acc_c = np.zeros_like(W_c)
            np.add.at(acc_c, cu, W_c[cv])
            np.add.at(acc_c, cv, W_c[cu])
            W_c = 0.50 * W_c + 0.50 * (acc_c * inv_c_deg[:, None])
            W_c[c_bilat] = 0.0
        W = W_c[node_idx_of_vert] * envelope_mult
        W[~physical_mask] = 0.0

    if n_edges > 0:
        u = edges[:, 0]
        v = edges[:, 1]
        edge_lens = np.linalg.norm(pts[u] - pts[v], axis=1)
        w_edge = np.exp(-((edge_lens / max(0.035 * h, 1e-5)) ** 2))
        deg_w = np.zeros(n_verts, dtype=np.float64)
        np.add.at(deg_w, u, w_edge)
        np.add.at(deg_w, v, w_edge)
        inv_deg = 1.0 / np.maximum(deg_w, 1e-8)
        blend_w = np.where(deg_w > 1e-6, 0.45, 0.0)[:, None]
        n_iters = 6
        for _ in range(n_iters):
            acc = np.zeros_like(W)
            np.add.at(acc, u, W[v] * w_edge[:, None])
            np.add.at(acc, v, W[u] * w_edge[:, None])
            W = (1.0 - blend_w) * W + blend_w * (acc * inv_deg[:, None])
            W[~physical_mask] = 0.0

    primary_b = np.argmin(comb_masked, axis=1)

    # Top-k pruning (max_influences=4), threshold >= 0.01, exact normalization
    k_cap = min(max_influences, n_bones)
    if n_bones > k_cap:
        part_idx = np.argpartition(W, -k_cap, axis=1)[:, -k_cap:]
        pruned = np.zeros_like(W)
        row_idx = np.arange(n_verts)[:, None]
        pruned[row_idx, part_idx] = W[row_idx, part_idx]
        W = pruned

    W[W < 0.01] = 0.0
    row_sums = W.sum(axis=1)
    zero_rows = row_sums <= 1e-8
    if np.any(zero_rows):
        zr = np.where(zero_rows)[0]
        W[zr, primary_b[zr]] = 1.0
        row_sums = W.sum(axis=1)
    W /= row_sums[:, None]

    # Commit non-zero weights back to all original Blender vertices (coincident seam vertices match identically)
    W_orig = W[weld_inv]
    for bi, vg in enumerate(vgroups):
        col = W_orig[:, bi]
        nz = np.where(col >= 0.01)[0]
        for vi in nz:
            vg.add([int(vi)], float(col[vi]), "REPLACE")

    return n_orig_verts


def assign_analytical_weights(mesh_obj, arm_obj, bounds, max_influences=4):
    """Compatibility alias delegating to defensive geodesic/topological weight assignment."""
    return assign_defensive_geodesic_weights(mesh_obj, arm_obj, bounds, max_influences=max_influences)


def skin_mesh_to_armature(mesh_obj, arm_obj, bounds, rig_type: str, template_type: str = None):
    if rig_type == "prop":
        return assign_prop_weights(mesh_obj, arm_obj)
    if template_type == "mechanical_prop":
        return assign_mechanical_rigid_weights(mesh_obj, arm_obj, bounds)

    weighted_verts = assign_defensive_geodesic_weights(mesh_obj, arm_obj, bounds, max_influences=4)
    return weighted_verts, True


def normalize_humanoid_bind_pose(mesh_obj, arm_obj, bounds, target_apose_deg: float = 40.0, max_delta_deg: float = 35.0) -> dict:
    """
    Opt-in non-destructive bind-pose regularizer for moderately asymmetric humanoid arms.
    Gently rotates Left/RightUpperArm toward a symmetric relaxed A-pose, bakes the deformation
    into the mesh copy, applies pose as new rest pose, and re-binds the Armature modifier.
    """
    if mesh_obj is None or arm_obj is None or getattr(mesh_obj.data, "shape_keys", None):
        return {"applied": False, "reason": "skipped_missing_or_shapekeys"}

    arm_bones = arm_obj.data.bones
    if "LeftUpperArm" not in arm_bones or "RightUpperArm" not in arm_bones:
        return {"applied": False, "reason": "missing_upper_arm_bones"}

    def _arm_metrics(side: str):
        ua = arm_bones[f"{side}UpperArm"]
        vec = (ua.tail_local - ua.head_local)
        if vec.length < 1e-5:
            return None, 0.0, 0.0
        v_dir = vec.normalized()
        down_deg = math.degrees(math.atan2(-v_dir.z, max(abs(v_dir.x), 1e-5)))
        fwd_ratio = abs(v_dir.y)
        return v_dir, down_deg, fwd_ratio

    l_dir, l_deg, l_fwd = _arm_metrics("Left")
    r_dir, r_deg, r_fwd = _arm_metrics("Right")
    if l_dir is None or r_dir is None:
        return {"applied": False, "reason": "degenerate_arm_bone"}

    asym_deg = abs(l_deg - r_deg)
    needs_norm = (
        abs(l_deg - target_apose_deg) > 15.0
        or abs(r_deg - target_apose_deg) > 15.0
        or asym_deg > 18.0
        or l_fwd > 0.30
        or r_fwd > 0.30
    )
    if not needs_norm:
        return {
            "applied": False,
            "reason": "within_apose_tolerance",
            "left_deg": round(l_deg, 2),
            "right_deg": round(r_deg, 2),
        }

    target_rad = math.radians(target_apose_deg)
    max_delta_rad = math.radians(max_delta_deg)
    deltas_deg = {}

    set_active_single(arm_obj)
    bpy.ops.object.mode_set(mode="POSE")
    try:
        for pb in arm_obj.pose.bones:
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.location = (0.0, 0.0, 0.0)

        for side, sign, cur_dir in (("Left", 1.0, l_dir), ("Right", -1.0, r_dir)):
            pb = arm_obj.pose.bones.get(f"{side}UpperArm")
            if pb is None:
                continue
            target_dir = Vector((sign * math.cos(target_rad), 0.0, -math.sin(target_rad))).normalized()
            q_diff = cur_dir.rotation_difference(target_dir)
            ang = q_diff.angle
            if ang > max_delta_rad and ang > 1e-5:
                q_diff = mathutils.Quaternion(q_diff.axis, max_delta_rad)
            deltas_deg[side.lower()] = round(math.degrees(q_diff.angle), 2)
            r_rest = pb.bone.matrix_local.to_3x3().normalized()
            r_local = r_rest.inverted() @ q_diff.to_matrix() @ r_rest
            pb.rotation_euler = r_local.to_euler("XYZ")

        bpy.context.view_layer.update()
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    arm_mod = next((m for m in mesh_obj.modifiers if m.type == "ARMATURE" and m.object == arm_obj), None)
    if arm_mod is None:
        return {"applied": False, "reason": "missing_armature_modifier"}

    set_active_single(mesh_obj)
    bpy.ops.object.modifier_apply(modifier=arm_mod.name)

    set_active_single(arm_obj)
    bpy.ops.object.mode_set(mode="POSE")
    try:
        bpy.ops.pose.armature_apply(selected=False)
        for pb in arm_obj.pose.bones:
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.location = (0.0, 0.0, 0.0)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    new_mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    new_mod.object = arm_obj
    bpy.context.view_layer.update()

    return {
        "applied": True,
        "target_apose_deg": target_apose_deg,
        "left_delta_deg": deltas_deg.get("left", 0.0),
        "right_delta_deg": deltas_deg.get("right", 0.0),
        "pre_left_deg": round(l_deg, 2),
        "pre_right_deg": round(r_deg, 2),
    }


def _set_bone_pose(arm_obj, bone_name, frame, rot_xyz=None, loc_xyz=None):
    pbone = arm_obj.pose.bones.get(bone_name)
    if pbone is None:
        return
    pbone.rotation_mode = "XYZ"
    if rot_xyz is not None:
        pbone.rotation_euler = rot_xyz
        pbone.keyframe_insert(data_path="rotation_euler", frame=frame)
    if loc_xyz is not None:
        pbone.location = loc_xyz
        pbone.keyframe_insert(data_path="location", frame=frame)


def _set_bone_world_rot_and_loc(pbone, frame: int, world_axis_angles, loc_world=None):
    """Apply sequential world-space (axis, angle_rad) rotations converted cleanly into pbone rest local space."""
    q_world = mathutils.Quaternion((1.0, 0.0, 0.0, 0.0))
    for w_axis, ang in world_axis_angles:
        if abs(ang) > 1e-6:
            q_world = mathutils.Quaternion(Vector(w_axis), ang) @ q_world

    r_rest = pbone.bone.matrix_local.to_3x3().normalized()
    r_local = r_rest.inverted() @ q_world.to_matrix() @ r_rest
    pbone.rotation_mode = "XYZ"
    pbone.rotation_euler = r_local.to_euler("XYZ")
    pbone.keyframe_insert(data_path="rotation_euler", frame=frame)

    if loc_world is not None:
        pbone.location = r_rest.inverted() @ Vector(loc_world)
        pbone.keyframe_insert(data_path="location", frame=frame)


def _infer_generic_bone_meta(arm_obj, bounds, joints_graph_data=None):
    """Build per-bone geometric role, side, chain depth, and front/back tag without fixed names."""
    meta_by_name = {}
    graph_lookup = {}
    if joints_graph_data and isinstance(joints_graph_data.get("bones"), list):
        for b in joints_graph_data["bones"]:
            graph_lookup[b["name"]] = b

    h = max(bounds.get("height_z", 1.4), 1e-4)
    all_bones = [b for b in arm_obj.data.bones if b.use_deform]
    ys = [0.5 * (b.head_local.y + b.tail_local.y) for b in all_bones]
    mid_y = sum(ys) / len(ys) if ys else 0.0
    xs = [0.5 * (b.head_local.x + b.tail_local.x) for b in all_bones if b.parent is None]
    sag_x = xs[0] if xs else 0.0

    for idx, b in enumerate(all_bones):
        g = graph_lookup.get(b.name, {})
        low = b.name.lower()
        role = str(g.get("role", "")).lower()
        side = str(g.get("side", "")).lower()

        if not side:
            if "left" in low or low.endswith("_l"):
                side = "left"
            elif "right" in low or low.endswith("_r"):
                side = "right"
            else:
                mx = 0.5 * (b.head_local.x + b.tail_local.x) - sag_x
                side = "left" if mx > 0.04 * h else ("right" if mx < -0.04 * h else "center")

        if not role:
            if b.parent is None:
                role = "root"
            elif "wing" in low:
                role = "wing"
            elif "tail" in low or "fin" in low:
                role = "tail"
            elif "foot" in low or "paw" in low or "hoof" in low:
                role = "foot"
            elif "lowerleg" in low or "shin" in low or "tibia" in low:
                role = "lower_leg"
            elif "leg" in low or "thigh" in low or "femur" in low or "limb" in low or "branch" in low:
                role = "upper_leg"
            elif "forearm" in low or "lowerarm" in low:
                role = "lower_arm"
            elif "arm" in low or "hand" in low:
                role = "upper_arm"
            elif "head" in low or "beak" in low or "jaw" in low:
                role = "head"
            elif "neck" in low:
                role = "neck"
            else:
                role = "spine"

        depth = 0
        curr = b.parent
        while curr is not None:
            depth += 1
            curr = curr.parent

        is_front = "front" in low or (0.5 * (b.head_local.y + b.tail_local.y) < mid_y - 0.02 * h)
        is_back = "back" in low or "hind" in low or (0.5 * (b.head_local.y + b.tail_local.y) > mid_y + 0.02 * h)

        meta_by_name[b.name] = {
            "role": role,
            "side": side,
            "depth": depth,
            "is_front": is_front,
            "is_back": is_back,
            "head": b.head_local.copy(),
            "tail": b.tail_local.copy(),
        }
    return meta_by_name


def _animate_generic_skeleton(arm_obj, animation: str, h: float, joints_graph_data=None, anim_params: dict = None):
    """
    Morphology-driven animation engine for non-humanoid Generic skeletons
    (quadrupeds, birds, non-human bipeds, serpents/fish, trees, custom multi-limb rigs).
    """
    anim_params = anim_params or {}
    speed_mult = max(0.25, float(anim_params.get("anim_speed", 1.0)))
    hip_mult = float(anim_params.get("hip_bounce", 1.0))
    torso_mult = float(anim_params.get("torso_dynamics", 1.0))
    limb_mult = float(anim_params.get("arm_amplitude", 1.0))
    head_mult = float(anim_params.get("head_stabilization", 1.0))

    meta = _infer_generic_bone_meta(arm_obj, {"height_z": h}, joints_graph_data=joints_graph_data)
    root_bones = [b.name for b in arm_obj.data.bones if b.parent is None and b.use_deform]
    if not root_bones:
        root_bones = [arm_obj.data.bones[0].name] if len(arm_obj.data.bones) > 0 else []

    if animation == "none":
        for pb in arm_obj.pose.bones:
            _set_bone_world_rot_and_loc(pb, 0, [], loc_world=(0.0, 0.0, 0.0))
        bpy.context.scene.frame_end = 1
        return {"animation_source": "bind_pose_only", "clips_baked": []}

    tpl_type = str((joints_graph_data or {}).get("template_type", "")).lower()
    has_mechanical = (tpl_type == "mechanical_prop") or any(m["role"] == "mechanical" for m in meta.values())
    has_wings = any(m["role"] == "wing" for m in meta.values())
    has_legs = any("leg" in m["role"] for m in meta.values())
    front_legs = [n for n, m in meta.items() if "leg" in m["role"] and m["is_front"]]
    back_legs = [n for n, m in meta.items() if "leg" in m["role"] and not m["is_front"]]
    is_quadruped = len(front_legs) >= 2 and len(back_legs) >= 2
    is_serpent = (not has_mechanical) and (not has_legs) and (not has_wings)

    step_frames = list(range(0, 61, 2))
    is_run = animation == "run"
    cycles = (2.0 if is_run else 1.0) * speed_mult

    for f in step_frames:
        phase = 2.0 * math.pi * cycles * (f / 60.0)
        s = math.sin(phase)
        c = math.cos(phase)

        for pb in arm_obj.pose.bones:
            if not pb.bone.use_deform:
                continue
            m = meta.get(pb.name, {"role": "spine", "side": "center", "depth": 1, "is_front": False})
            role = m["role"]
            side = m["side"]
            depth = m["depth"]
            is_root = pb.name in root_bones
            rots = []
            loc_w = None

            if has_mechanical:
                # Mechanical props keep root & main chassis rigid/stationary; only movable sub-parts articulate cleanly
                if role == "mechanical":
                    amp_deg = 12.0 if animation == "idle" else (24.0 if is_run else 18.0)
                    part_ph = phase + (0.6 * depth)
                    rots.append(((1.0, 0.0, 0.0), math.radians(amp_deg) * math.sin(part_ph) * limb_mult))
                _set_bone_world_rot_and_loc(pb, f, rots, loc_world=loc_w)
                continue

            if animation == "idle":
                if is_root:
                    loc_w = (0.004 * h * s * hip_mult, 0.0, 0.005 * h * c * hip_mult)
                    rots.append(((0.0, 1.0, 0.0), 0.02 * s * hip_mult))
                elif role in ("spine", "trunk"):
                    rots.append(((1.0, 0.0, 0.0), 0.03 * s * torso_mult))
                elif role in ("neck", "head"):
                    rots.append(((0.0, 0.0, 1.0), 0.06 * math.sin(0.5 * phase) * head_mult))
                    rots.append(((1.0, 0.0, 0.0), 0.03 * c * head_mult))
                elif role == "tail":
                    w_ph = phase - 0.55 * depth
                    rots.append(((0.0, 0.0, 1.0), 0.14 * math.sin(w_ph)))
                    rots.append(((1.0, 0.0, 0.0), 0.05 * math.cos(w_ph)))
                elif role == "wing":
                    sign_y = -1.0 if side == "left" else 1.0
                    rots.append(((0.0, 1.0, 0.0), sign_y * (0.05 + 0.05 * s)))

            elif animation in ("walk", "run"):
                if is_serpent:
                    # Traveling S-wave down spine/body/tail along forward locomotion
                    wave_ph = phase - 0.65 * depth
                    amp = (0.30 if is_run else 0.18) * torso_mult
                    if is_root:
                        loc_w = (0.025 * h * s * hip_mult, 0.0, 0.0)
                        rots.append(((0.0, 0.0, 1.0), amp * 0.4 * c))
                    else:
                        rots.append(((0.0, 0.0, 1.0), amp * math.sin(wave_ph)))
                else:
                    if is_root:
                        bounce = (0.035 * h if is_run else 0.018 * h) * abs(c) * hip_mult
                        sway = (0.015 * h if is_run else 0.010 * h) * s * hip_mult
                        loc_w = (sway, 0.0, -bounce)
                        rots.append(((1.0, 0.0, 0.0), (0.06 if is_run else 0.02) * math.cos(2.0 * phase)))
                        rots.append(((0.0, 0.0, 1.0), 0.05 * s * hip_mult))
                    elif role in ("spine", "trunk"):
                        rots.append(((0.0, 0.0, 1.0), -0.08 * s * torso_mult))
                        rots.append(((1.0, 0.0, 0.0), (0.05 if is_run else 0.02) * math.cos(2.0 * phase)))
                    elif role in ("neck", "head"):
                        rots.append(((0.0, 0.0, 1.0), 0.06 * math.sin(phase - 0.4) * head_mult))
                        rots.append(((1.0, 0.0, 0.0), -0.04 * math.cos(2.0 * phase) * head_mult))
                    elif role == "tail":
                        w_ph = phase - 0.55 * depth
                        rots.append(((0.0, 0.0, 1.0), 0.22 * math.sin(w_ph)))
                        rots.append(((1.0, 0.0, 0.0), 0.10 * math.cos(w_ph)))
                    elif role == "wing":
                        sign_y = -1.0 if side == "left" else 1.0
                        flap = (0.68 if is_run else 0.38) * limb_mult * math.sin(phase - 0.25 * max(0, depth - 3))
                        rots.append(((0.0, 1.0, 0.0), sign_y * (0.10 + flap)))
                    elif "leg" in role or role in ("upper_arm", "lower_arm", "foot"):
                        # Quadruped diagonal trot / gallop vs biped alternating stride
                        leg_ph = phase
                        if side == "right":
                            leg_ph += math.pi
                        if is_quadruped and m["is_front"] and animation == "walk":
                            # Diagonal trot: FrontLeft pairs with BackRight (+pi)
                            leg_ph += math.pi
                        elif is_quadruped and m["is_front"] and is_run:
                            # Bounding gallop: front pair slightly leads back pair
                            leg_ph = phase + 0.55 + (0.25 if side == "right" else 0.0)

                        amp = (0.50 if is_run else 0.36) * limb_mult
                        if "lower" in role:
                            knee_bend = -(0.22 + 0.65 * max(0.0, -math.sin(leg_ph))) * limb_mult
                            rots.append(((1.0, 0.0, 0.0), knee_bend))
                        elif role == "foot":
                            rots.append(((1.0, 0.0, 0.0), 0.18 * math.cos(leg_ph)))
                        else:
                            rots.append(((1.0, 0.0, 0.0), amp * math.cos(leg_ph)))

            elif animation == "jump":
                u = (f / 60.0 * speed_mult) % 1.0
                if u < 0.22:
                    k = 0.5 * (1.0 - math.cos(math.pi * (u / 0.22)))
                    z_off, pitch, leg_bend, wing_ang = -0.09 * h * k, 0.18 * k, 0.50 * k, -0.30 * k
                elif u < 0.55:
                    k = math.sin(math.pi * ((u - 0.22) / 0.33))
                    z_off, pitch, leg_bend, wing_ang = 0.26 * h * k, -0.14 * k, -0.25 * k, 0.85 * k
                elif u < 0.80:
                    k = math.sin(math.pi * ((u - 0.55) / 0.25))
                    z_off, pitch, leg_bend, wing_ang = -0.07 * h * k, 0.14 * k, 0.42 * k, -0.20 * k
                else:
                    z_off, pitch, leg_bend, wing_ang = 0.0, 0.0, 0.0, 0.0

                if is_root:
                    loc_w = (0.0, 0.0, z_off * hip_mult)
                    rots.append(((1.0, 0.0, 0.0), pitch * hip_mult))
                elif role in ("spine", "trunk"):
                    rots.append(((1.0, 0.0, 0.0), 0.5 * pitch * torso_mult))
                elif role == "tail":
                    rots.append(((1.0, 0.0, 0.0), -0.35 * pitch))
                elif role == "wing":
                    sign_y = -1.0 if side == "left" else 1.0
                    rots.append(((0.0, 1.0, 0.0), sign_y * wing_ang))
                elif "lower" in role:
                    rots.append(((1.0, 0.0, 0.0), -1.3 * max(0.0, leg_bend)))
                elif "leg" in role:
                    rots.append(((1.0, 0.0, 0.0), leg_bend))

            _set_bone_world_rot_and_loc(pb, f, rots, loc_world=loc_w)

    return {"animation_source": f"generic_{animation}", "clips_baked": [animation]}


def _smooth_action_fcurves(act):
    fcurves = []
    if hasattr(act, "fcurves"):
        fcurves = list(act.fcurves)
    elif hasattr(act, "layers"):
        for lyr in act.layers:
            for strip in getattr(lyr, "strips", []):
                for cbag in getattr(strip, "channelbags", []):
                    fcurves.extend(getattr(cbag, "fcurves", []))
    for fc in fcurves:
        for pt in fc.keyframe_points:
            pt.interpolation = "BEZIER"
            pt.handle_left_type = "AUTO"
            pt.handle_right_type = "AUTO"


def _bake_procedural_humanoid_pack(arm_obj, h: float, anim_params: dict = None) -> dict:
    """Bake all 8 standard humanoid clips into separate Actions and NLA tracks."""
    pack_ids = ["idle", "walk", "run", "jump", "crouch", "combat", "wave", "spin"]
    while arm_obj.animation_data.nla_tracks:
        arm_obj.animation_data.nla_tracks.remove(arm_obj.animation_data.nla_tracks[0])

    baked_actions = []
    for cid in pack_ids:
        for pb in arm_obj.pose.bones:
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.location = (0.0, 0.0, 0.0)
        act = bpy.data.actions.new(name=f"{cid}_action")
        arm_obj.animation_data.action = act
        _animate_humanoid(arm_obj, cid, h, anim_params=anim_params)
        _smooth_action_fcurves(act)
        act.use_fake_user = True
        track = arm_obj.animation_data.nla_tracks.new()
        track.name = cid
        strip = track.strips.new(cid, 0, act)
        strip.name = cid
        baked_actions.append((cid, act))

    preview_act = next((a for cid, a in baked_actions if cid == "walk"), baked_actions[0][1])
    arm_obj.animation_data.action = preview_act
    return {
        "animation_source": "procedural_all_standard",
        "clips_baked": [cid for cid, _ in baked_actions],
        "nla_tracks": [t.name for t in arm_obj.animation_data.nla_tracks],
    }


def generate_animation(
    arm_obj,
    rig_type: str,
    animation: str,
    bounds,
    anim_params: dict = None,
    use_procedural_fallback: bool = False,
    joints_graph_data: dict = None,
):
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start = 0
    scene.frame_end = 59

    anim_params = anim_params or {}
    anim_meta = {"animation_source": "procedural_fallback", "clips_baked": [animation]}

    if arm_obj is None or rig_type == "none":
        scene.frame_end = 1
        return {"animation_source": "none", "clips_baked": []}

    set_active_single(arm_obj)
    bpy.ops.object.mode_set(mode="POSE")
    try:
        if arm_obj.animation_data is None:
            arm_obj.animation_data_create()

        for pbone in arm_obj.pose.bones:
            pbone.rotation_mode = "XYZ"
            pbone.rotation_euler = (0.0, 0.0, 0.0)
            pbone.location = (0.0, 0.0, 0.0)

        h = bounds["height_z"]

        if animation == "none":
            action = bpy.data.actions.new(name="bind_pose_action")
            arm_obj.animation_data.action = action
            scene.frame_end = 1
            for pbone in arm_obj.pose.bones:
                pbone.keyframe_insert(data_path="rotation_euler", frame=0)
                pbone.keyframe_insert(data_path="location", frame=0)
            return {"animation_source": "bind_pose_only", "clips_baked": []}

        if rig_type == "prop":
            action = bpy.data.actions.new(name=f"{animation}_action")
            arm_obj.animation_data.action = action
            _animate_prop(arm_obj, animation, h)
            anim_meta = {"animation_source": f"prop_{animation}", "clips_baked": [animation]}
        elif rig_type == "generic":
            if animation == "all_standard":
                generic_pack = ["idle", "walk", "run", "jump"]
                baked_actions = []
                while arm_obj.animation_data.nla_tracks:
                    arm_obj.animation_data.nla_tracks.remove(arm_obj.animation_data.nla_tracks[0])
                for cid in generic_pack:
                    for pb in arm_obj.pose.bones:
                        pb.rotation_mode = "XYZ"
                        pb.rotation_euler = (0.0, 0.0, 0.0)
                        pb.location = (0.0, 0.0, 0.0)
                    act = bpy.data.actions.new(name=f"{cid}_action")
                    arm_obj.animation_data.action = act
                    _animate_generic_skeleton(
                        arm_obj, cid, h, joints_graph_data=joints_graph_data, anim_params=anim_params
                    )
                    fcs = []
                    if hasattr(act, "fcurves"):
                        fcs = list(act.fcurves)
                    elif hasattr(act, "layers"):
                        for lyr in act.layers:
                            for strip in getattr(lyr, "strips", []):
                                for cbag in getattr(strip, "channelbags", []):
                                    fcs.extend(getattr(cbag, "fcurves", []))
                    for fc in fcs:
                        for pt in fc.keyframe_points:
                            pt.interpolation = "BEZIER"
                            pt.handle_left_type = "AUTO"
                            pt.handle_right_type = "AUTO"
                    act.use_fake_user = True
                    track = arm_obj.animation_data.nla_tracks.new()
                    track.name = cid
                    strip = track.strips.new(cid, 0, act)
                    strip.name = cid
                    baked_actions.append((cid, act))
                preview_act = next((a for cid, a in baked_actions if cid == "walk"), baked_actions[0][1])
                arm_obj.animation_data.action = preview_act
                anim_meta = {
                    "animation_source": "generic_all_standard",
                    "clips_baked": [cid for cid, _ in baked_actions],
                    "nla_tracks": [t.name for t in arm_obj.animation_data.nla_tracks],
                }
            else:
                action = bpy.data.actions.new(name=f"{animation}_action")
                arm_obj.animation_data.action = action
                anim_meta = _animate_generic_skeleton(
                    arm_obj, animation, h, joints_graph_data=joints_graph_data, anim_params=anim_params
                )
        elif rig_type == "humanoid" and not use_procedural_fallback:
            try:
                from falco3dgen.utils.mocap_retargeter import retarget_mocap_to_armature
                bpy.ops.object.mode_set(mode="OBJECT")
                anim_meta = retarget_mocap_to_armature(arm_obj, animation, bounds, anim_params=anim_params)
                set_active_single(arm_obj)
                bpy.ops.object.mode_set(mode="POSE")
            except Exception as exc:
                print(f"[Blender Rig] Mocap retargeting fallback to procedural ({exc})")
                set_active_single(arm_obj)
                bpy.ops.object.mode_set(mode="POSE")
                if animation == "all_standard":
                    anim_meta = _bake_procedural_humanoid_pack(arm_obj, h, anim_params=anim_params)
                    anim_meta["animation_source"] = f"procedural_all_standard:{exc}"
                else:
                    action = bpy.data.actions.new(name=f"{animation}_action")
                    arm_obj.animation_data.action = action
                    _animate_humanoid(arm_obj, animation, h, anim_params=anim_params)
                    anim_meta = {"animation_source": f"procedural_fallback:{exc}", "clips_baked": [animation]}
        else:
            if animation == "all_standard":
                anim_meta = _bake_procedural_humanoid_pack(arm_obj, h, anim_params=anim_params)
            else:
                action = bpy.data.actions.new(name=f"{animation}_action")
                arm_obj.animation_data.action = action
                _animate_humanoid(arm_obj, animation, h, anim_params=anim_params)
                anim_meta = {"animation_source": "procedural_fallback", "clips_baked": [animation]}

        # Smooth all F-Curves with Auto-Bezier handles for seamless loops
        if arm_obj.animation_data and arm_obj.animation_data.action:
            act = arm_obj.animation_data.action
            fcurves = []
            if hasattr(act, "fcurves"):
                fcurves = list(act.fcurves)
            elif hasattr(act, "layers"):
                for lyr in act.layers:
                    for strip in getattr(lyr, "strips", []):
                        for cbag in getattr(strip, "channelbags", []):
                            fcurves.extend(getattr(cbag, "fcurves", []))
            for fc in fcurves:
                for pt in fc.keyframe_points:
                    pt.interpolation = 'BEZIER'
                    pt.handle_left_type = 'AUTO'
                    pt.handle_right_type = 'AUTO'
    finally:
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

    return anim_meta


def _animate_prop(arm_obj, animation: str, h: float):
    frames = [0, 15, 30, 45, 60]
    if animation == "spin":
        for f in frames:
            angle = 2.0 * math.pi * (f / 60.0)
            _set_bone_pose(arm_obj, "Pivot", f, rot_xyz=(0.0, 0.0, angle),
                           loc_xyz=(0.0, 0.0, 0.03 * h * math.sin(2.0 * angle)))
    elif animation == "jump":
        poses = {
            0: ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            12: ((0.08, 0.0, 0.0), (0.0, 0.0, -0.04 * h)),
            28: ((-0.05, 0.0, 0.0), (0.0, 0.0, 0.25 * h)),
            44: ((0.06, 0.0, 0.0), (0.0, 0.0, -0.03 * h)),
            60: ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        }
        for f, (rot, loc) in poses.items():
            _set_bone_pose(arm_obj, "Pivot", f, rot_xyz=rot, loc_xyz=loc)
    else:
        # idle / walk / run / wave fallback for prop: gentle bob + subtle tilt
        for i, f in enumerate(frames):
            t = 2.0 * math.pi * (i / 4.0)
            _set_bone_pose(
                arm_obj, "Pivot", f,
                rot_xyz=(0.05 * math.sin(t), 0.04 * math.cos(t), 0.08 * math.sin(t)),
                loc_xyz=(0.0, 0.0, 0.03 * h * math.sin(t)),
            )


def _evaluate_leg_gait(phi: float, is_run: bool = False, leg_mult: float = 1.0):
    """
    Evaluates anatomically authentic human gait kinematics for phase phi in [0, 2*pi).
    phi = 0 represents Heel Strike (Contact).
    Returns (hip_pitch, knee_flexion, foot_pitch) in radians.
    """
    p = phi % (2.0 * math.pi)
    t = p / (2.0 * math.pi)

    if not is_run:
        # --- NATURAL WALK CYCLE (unified leg X_local = [-1, 0, 0]) ---
        # +rot_x swings UpperLeg forward (-Y); -rot_x bends LowerLeg backward (+Y)
        hip_pitch = (0.38 * math.cos(p) - 0.04) * leg_mult

        if t < 0.15:
            k_prog = t / 0.15
            knee_mag = 0.08 + 0.27 * math.sin(k_prog * math.pi * 0.5)
        elif t < 0.40:
            k_prog = (t - 0.15) / 0.25
            knee_mag = 0.06 + 0.29 * (0.5 * (1.0 + math.cos(k_prog * math.pi)))
        elif t < 0.50:
            k_prog = (t - 0.40) / 0.10
            knee_mag = 0.06 + 0.26 * (0.5 * (1.0 - math.cos(k_prog * math.pi)))
        elif t < 0.72:
            k_prog = (t - 0.50) / 0.22
            knee_mag = 0.32 + 0.83 * math.sin(k_prog * math.pi * 0.5)
        elif t < 0.90:
            k_prog = (t - 0.72) / 0.18
            knee_mag = 0.18 + 0.97 * (0.5 * (1.0 + math.cos(k_prog * math.pi)))
        else:
            k_prog = (t - 0.90) / 0.10
            knee_mag = 0.08 + 0.10 * (0.5 * (1.0 + math.cos(k_prog * math.pi)))
        knee = -knee_mag

        # Foot X_local = [-1, 0, 0]: +rot_x = dorsiflexion (toes UP), -rot_x = plantarflexion (toes DOWN)
        if t < 0.08:
            f_prog = t / 0.08
            foot = 0.10 * (1.0 - f_prog)
        elif t < 0.38:
            foot = 0.0
        elif t < 0.52:
            f_prog = (t - 0.38) / 0.14
            foot = -0.38 * math.sin(f_prog * math.pi * 0.5)
        elif t < 0.65:
            f_prog = (t - 0.52) / 0.13
            foot = -0.38 * (0.5 * (1.0 + math.cos(f_prog * math.pi)))
        else:
            foot = 0.0

    else:
        # --- ATHLETIC RUN CYCLE ---
        hip_pitch = (0.52 * math.cos(p) - 0.08) * leg_mult
        if t < 0.20:
            k_prog = t / 0.20
            knee_mag = 0.15 + 0.40 * math.sin(k_prog * math.pi * 0.5)
        elif t < 0.45:
            k_prog = (t - 0.20) / 0.25
            knee_mag = 0.12 + 0.43 * (0.5 * (1.0 + math.cos(k_prog * math.pi)))
        elif t < 0.70:
            k_prog = (t - 0.45) / 0.25
            knee_mag = 0.12 + 1.33 * math.sin(k_prog * math.pi * 0.5)
        else:
            k_prog = (t - 0.70) / 0.30
            knee_mag = 0.15 + 1.30 * (0.5 * (1.0 + math.cos(k_prog * math.pi)))
        knee = -knee_mag

        if t < 0.10:
            foot = 0.08 * (1.0 - t / 0.10)
        elif t < 0.35:
            foot = 0.0
        elif t < 0.55:
            foot = -0.50 * math.sin((t - 0.35) / 0.20 * math.pi * 0.5)
        elif t < 0.68:
            foot = -0.50 * (0.5 * (1.0 + math.cos((t - 0.55) / 0.13 * math.pi)))
        else:
            foot = 0.0

    return hip_pitch, knee, foot


def _animate_humanoid(arm_obj, animation: str, h: float, anim_params: dict = None):
    anim_params = anim_params or {}
    torso_mult = anim_params.get("torso_dynamics", 1.0)
    hip_mult = anim_params.get("hip_bounce", 1.0)
    head_mult = anim_params.get("head_stabilization", 1.0)
    arm_mult = anim_params.get("arm_amplitude", 1.0)
    speed_mult = anim_params.get("anim_speed", 1.0)

    # Dense keyframe sampling (every 2 frames over 60 frames = 31 keyframes)
    step_frames = list(range(0, 61, 2))

    if animation in ("walk", "run"):
        is_run = animation == "run"
        cycles = (2.0 if is_run else 1.0) * speed_mult
        bounce_amp = (0.045 * h if is_run else 0.026 * h) * hip_mult
        sway_amp = (0.016 * h if is_run else 0.012 * h) * hip_mult
        lean_forward = 0.12 if is_run else 0.04

        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            phase2 = 2.0 * phase
            c2 = math.cos(phase2)

            # 1. HIPS: Biomechanical weight compression (recoil on impact at phase2) + lateral sway
            # Lowest Z occurs just after contact (Down pose ~ frame 7 & 37)
            bounce = -bounce_amp * (0.5 * (1.0 + math.cos(phase2 - 0.7)))
            sway = s * sway_amp
            hip_yaw = s * (0.09 * hip_mult)
            hip_roll = math.sin(phase2) * (0.04 * hip_mult)
            hip_pitch = lean_forward + c2 * 0.015
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(hip_pitch, hip_yaw, hip_roll),
                           loc_xyz=(sway, 0.0, bounce))

            # 2. SPINE & CHEST: Natural counter-torsion & rhythmic thoracic breathing
            # Chest counter-rotates opposite to Hips to balance body momentum
            spine_yaw = -s * (0.06 * torso_mult)
            spine_pitch = 0.02 + c2 * 0.015
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(spine_pitch, spine_yaw, 0.0))

            chest_yaw = -s * (0.14 * torso_mult)
            chest_pitch = 0.03 + c2 * 0.02
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(chest_pitch, chest_yaw, 0.0))

            # 3. NECK & HEAD: Vestibulo-Ocular Stabilization (head gaze locks onto horizon)
            neck_pitch = -c2 * 0.02
            neck_yaw = math.sin(phase - 0.25) * (0.03 * head_mult)
            _set_bone_pose(arm_obj, "Neck", f, rot_xyz=(neck_pitch, neck_yaw, 0.0))

            head_yaw = math.sin(phase - 0.50) * (0.06 * head_mult)
            head_pitch = -c2 * 0.025 * head_mult
            head_tilt = s * (0.02 * head_mult)
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(head_pitch, head_yaw, head_tilt))

            # 4. SHOULDERS: Natural clavicle roll and dip
            _set_bone_pose(arm_obj, "LeftShoulder", f, rot_xyz=(0.02 * c, -s * 0.03, 0.0))
            _set_bone_pose(arm_obj, "RightShoulder", f, rot_xyz=(-0.02 * c, s * 0.03, 0.0))

            # 5. ARMS: Coordinated counter-swing & elbow flexion under symmetric Z_local=-Y roll
            # (+rot_x swings arm forward -Y; +rot_x bends elbow forward -Y)
            arm_swing = (0.50 if is_run else 0.35) * arm_mult * c
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(-arm_swing, 0.0, -0.08 - 0.02 * s))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(arm_swing, 0.0, 0.08 + 0.02 * s))

            l_elbow = (0.35 if is_run else 0.22) + (0.55 if is_run else 0.35) * max(0.0, -c) * arm_mult
            r_elbow = (0.35 if is_run else 0.22) + (0.55 if is_run else 0.35) * max(0.0, c) * arm_mult
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(l_elbow, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(r_elbow, 0.0, 0.0))

            # Gentle wrist drag
            _set_bone_pose(arm_obj, "LeftHand", f, rot_xyz=(0.06 * s, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightHand", f, rot_xyz=(-0.06 * s, 0.0, 0.0))

            # 6. LEGS: Anatomically verified gait curves with 66° knee flexion and natural flat foot!
            # Left leg phase = phase (contact at 0); Right leg phase = phase + pi (contact at pi)
            l_hip, l_knee, l_foot = _evaluate_leg_gait(phase, is_run=is_run, leg_mult=arm_mult)
            r_hip, r_knee, r_foot = _evaluate_leg_gait(phase + math.pi, is_run=is_run, leg_mult=arm_mult)

            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(l_hip, -s * 0.02, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(l_knee, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftFoot", f, rot_xyz=(l_foot, 0.0, 0.0))

            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(r_hip, s * 0.02, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(r_knee, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightFoot", f, rot_xyz=(r_foot, 0.0, 0.0))

    elif animation == "idle":
        cycles = 1.0 * speed_mult
        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            s_slow = math.sin(0.5 * phase)

            # Subtle breathing expansion & weight shifting
            hips_sway = 0.008 * h * s_slow * hip_mult
            hips_breath = 0.004 * h * s
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(0.01 * s, 0.03 * s_slow, 0.015 * c),
                           loc_xyz=(hips_sway, 0.0, hips_breath))

            # Chest breathes (inhale/exhale)
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(-0.02 * s, 0.01 * s_slow, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.05 * s * torso_mult, 0.0, 0.01 * c))

            # Head looks naturally, subtle awareness
            _set_bone_pose(arm_obj, "Neck", f, rot_xyz=(0.02 * s, 0.03 * s_slow, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.04 * s, 0.09 * s_slow * head_mult, 0.02 * c))

            # Relaxed arms hanging with gentle breath pulse
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.04 * s, 0.0, -0.06 - 0.02 * s))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(0.12 + 0.03 * s, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.04 * s, 0.0, 0.06 + 0.02 * s))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.12 + 0.03 * s, 0.0, 0.0))

    elif animation == "crouch":
        for f in step_frames:
            phase = 2.0 * math.pi * speed_mult * (f / 60.0)
            squat = 0.5 * (1.0 - math.cos(phase))
            hip_drop = -0.22 * h * squat * hip_mult
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(-0.20 * squat, 0.0, 0.0),
                           loc_xyz=(0.0, 0.04 * h * squat, hip_drop))
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(-0.10 * squat * torso_mult, 0.0, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.08 * squat * torso_mult, 0.0, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.22 * squat * head_mult, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(0.85 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(0.85 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(-1.35 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(-1.35 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftFoot", f, rot_xyz=(0.45 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightFoot", f, rot_xyz=(0.45 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.35 * squat, 0.0, -0.15 * squat))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.35 * squat, 0.0, 0.15 * squat))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(0.60 * squat, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.60 * squat, 0.0, 0.0))

    elif animation == "combat":
        cycles = 1.0 * speed_mult
        for f in step_frames:
            phase = 2.0 * math.pi * cycles * (f / 60.0)
            s = math.sin(phase)
            c = math.cos(phase)
            _set_bone_pose(arm_obj, "Hips", f,
                           rot_xyz=(-0.12, 0.08 * s, 0.0),
                           loc_xyz=(0.01 * h * s, 0.0, -0.06 * h + 0.015 * h * abs(s)))
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(-0.06, -0.06 * s, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.06, -0.08 * s, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.08, 0.04 * s, 0.0))

            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.45 + 0.05 * s, 0.0, -0.35))
            _set_bone_pose(arm_obj, "LeftLowerArm", f, rot_xyz=(1.25 + 0.08 * c, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.35 - 0.05 * s, 0.0, 0.35))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(1.15 - 0.08 * c, 0.0, 0.0))

            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(0.35, 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(-0.48, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(-0.15, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(-0.32, 0.0, 0.0))

    elif animation == "jump":
        keyframes = {
            0: {"hips_loc": (0.0, 0.0, 0.0), "hips_rot": (0.0, 0.0, 0.0), "knee": -0.05, "leg": 0.02, "arm_raise": 0.0, "chest_pitch": 0.0},
            12: {"hips_loc": (0.0, 0.0, -0.10 * h), "hips_rot": (-0.22, 0.0, 0.0), "knee": -0.85, "leg": 0.45, "arm_raise": -0.35, "chest_pitch": -0.15},
            28: {"hips_loc": (0.0, 0.0, 0.28 * h), "hips_rot": (0.06, 0.0, 0.0), "knee": -0.40, "leg": 0.22, "arm_raise": 0.75, "chest_pitch": 0.10},
            44: {"hips_loc": (0.0, 0.0, -0.09 * h), "hips_rot": (-0.18, 0.0, 0.0), "knee": -0.75, "leg": 0.38, "arm_raise": -0.20, "chest_pitch": -0.12},
            60: {"hips_loc": (0.0, 0.0, 0.0), "hips_rot": (0.0, 0.0, 0.0), "knee": -0.05, "leg": 0.02, "arm_raise": 0.0, "chest_pitch": 0.0},
        }
        for f, p in keyframes.items():
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=p["hips_rot"], loc_xyz=p["hips_loc"])
            _set_bone_pose(arm_obj, "Spine", f, rot_xyz=(0.5 * p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(-0.5 * p["chest_pitch"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperLeg", f, rot_xyz=(p["leg"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightUpperLeg", f, rot_xyz=(p["leg"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftLowerLeg", f, rot_xyz=(p["knee"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightLowerLeg", f, rot_xyz=(p["knee"], 0.0, 0.0))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.20, 0.0, p["arm_raise"]))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.20, 0.0, -p["arm_raise"]))

    elif animation == "wave":
        for f in step_frames:
            phase = 2.0 * math.pi * (f / 60.0)
            wave = math.sin(2.5 * phase)
            sway = math.sin(phase)
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=(0.0, 0.05 * sway, 0.02 * math.cos(phase)), loc_xyz=(0.01 * h * sway, 0.0, 0.0))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(0.0, 0.08 * sway, 0.0))
            _set_bone_pose(arm_obj, "Head", f, rot_xyz=(0.02 * wave, 0.12 * sway, 0.04))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.05 * sway, 0.0, -0.10))
            # Dynamic high wave (RightUpperArm raised via -rot_z)
            _set_bone_pose(arm_obj, "RightShoulder", f, rot_xyz=(0.0, 0.0, -0.35))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.15, 0.0, -1.05))
            _set_bone_pose(arm_obj, "RightLowerArm", f, rot_xyz=(0.75 + 0.45 * wave, 0.0, 0.0))
            _set_bone_pose(arm_obj, "RightHand", f, rot_xyz=(0.25 * wave, 0.0, 0.0))

    elif animation == "spin":
        for f in step_frames:
            t = f / 60.0
            angle = 2.0 * math.pi * t
            _set_bone_pose(arm_obj, "Hips", f, rot_xyz=(0.0, angle, 0.0),
                           loc_xyz=(0.0, 0.0, 0.015 * h * math.sin(2.0 * angle)))
            _set_bone_pose(arm_obj, "Chest", f, rot_xyz=(-0.02, 0.05 * math.sin(2 * angle), 0.0))
            _set_bone_pose(arm_obj, "LeftUpperArm", f, rot_xyz=(0.0, 0.0, -0.10))
            _set_bone_pose(arm_obj, "RightUpperArm", f, rot_xyz=(0.0, 0.0, -0.10))


def apply_facial_blendshapes_to_mesh(mesh_obj, arm_obj, bounds: dict) -> list:
    """
    Non-destructively adds starter facial shape keys (Basis + Blink_L, Blink_R,
    JawOpen, Smile, Frown) to a humanoid mesh without modifying topology.
    """
    if mesh_obj is None or mesh_obj.type != "MESH" or len(mesh_obj.data.vertices) == 0:
        return []
    from falco3dgen.rigging.hand_face_rig import compute_facial_blendshape_deltas

    n_verts = len(mesh_obj.data.vertices)
    raw_co = np.empty(n_verts * 3, dtype=np.float64)
    mesh_obj.data.vertices.foreach_get("co", raw_co)
    pts_local = raw_co.reshape((-1, 3))

    h = float(bounds.get("height_z", 1.8) or 1.8)
    head_pos = np.array([0.0, 0.0, 0.85 * h], dtype=np.float64)
    if arm_obj is not None and "Head" in arm_obj.data.bones:
        hb = arm_obj.data.bones["Head"]
        head_world = arm_obj.matrix_world @ hb.head_local
        head_local = mesh_obj.matrix_world.inverted() @ head_world
        head_pos = np.array([head_local.x, head_local.y, head_local.z], dtype=np.float64)

    deltas = compute_facial_blendshape_deltas(
        pts_local,
        head_pos=head_pos,
        height=h,
        facing_axis=bounds.get("normalized_facing_axis", "-Y"),
    )
    if not deltas:
        return []

    if mesh_obj.data.shape_keys is None:
        mesh_obj.shape_key_add(name="Basis", from_mix=False)

    added = []
    for sk_name, delta in deltas.items():
        if sk_name in mesh_obj.data.shape_keys.key_blocks:
            sk = mesh_obj.data.shape_keys.key_blocks[sk_name]
        else:
            sk = mesh_obj.shape_key_add(name=sk_name, from_mix=False)
        sk.value = 0.0
        target_co = (pts_local + delta).astype(np.float32).ravel()
        sk.data.foreach_set("co", target_co)
        added.append(sk_name)
    mesh_obj.data.update()
    return added


def augment_humanoid_armature_hands_face(
    arm_obj,
    mesh_obj,
    bounds: dict,
    include_fingers: bool = False,
    include_face_rig: bool = False,
    include_toes: bool = False,
) -> dict:
    """
    Non-destructively appends 30 Mecanim finger bones, Jaw/LeftEye/RightEye bones,
    and/or LeftToes/RightToes bones to an existing humanoid Blender armature in normalized armature space.
    """
    if arm_obj is None or (not include_fingers and not include_face_rig and not include_toes):
        return {"finger_bones": [], "face_bones": [], "toe_bones": []}

    from falco3dgen.rigging.skeleton_graph import BoneNode, SkeletonGraph
    from falco3dgen.rigging.hand_face_rig import (
        append_humanoid_finger_bones,
        append_humanoid_face_bones,
        append_humanoid_toe_bones,
        MECANIM_FACE_BONES,
    )

    n_verts = len(mesh_obj.data.vertices)
    pts_arm = None
    if n_verts > 0:
        raw_co = np.empty(n_verts * 3, dtype=np.float64)
        mesh_obj.data.vertices.foreach_get("co", raw_co)
        co_local = raw_co.reshape((-1, 3))
        arm_inv_mesh = arm_obj.matrix_world.inverted() @ mesh_obj.matrix_world
        rot3 = np.array(arm_inv_mesh.to_3x3(), dtype=np.float64)
        trans3 = np.array(arm_inv_mesh.translation[:], dtype=np.float64)
        pts_arm = co_local @ rot3.T + trans3

    existing_bones = []
    for b in arm_obj.data.bones:
        existing_bones.append(
            BoneNode(
                id=f"bone_{b.name.lower()}",
                name=b.name,
                parent=b.parent.name if b.parent else None,
                head=[float(b.head_local.x), float(b.head_local.y), float(b.head_local.z)],
                tail=[float(b.tail_local.x), float(b.tail_local.y), float(b.tail_local.z)],
                connect=bool(b.use_connect),
                deform=bool(b.use_deform),
            )
        )
    graph = SkeletonGraph(
        bones=existing_bones,
        rig_type="humanoid",
        template_type="humanoid",
        facing_axis=bounds.get("normalized_facing_axis", "-Y"),
    )
    before_names = {b.name for b in graph.bones}

    if include_toes:
        graph = append_humanoid_toe_bones(graph)
    if include_fingers:
        graph = append_humanoid_finger_bones(graph, vertices=pts_arm)
    if include_face_rig:
        graph = append_humanoid_face_bones(graph, vertices=pts_arm)

    added_nodes = [b for b in graph.bones if b.name not in before_names]
    if not added_nodes:
        return {"finger_bones": [], "face_bones": [], "toe_bones": []}

    set_active_single(arm_obj)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        arm_data = arm_obj.data
        created = {b.name for b in arm_data.edit_bones}
        for bnode in added_nodes:
            pname = bnode.parent if (bnode.parent and bnode.parent in created) else None
            eb = _add_edit_bone(
                arm_data,
                bnode.name,
                Vector(bnode.head),
                Vector(bnode.tail),
                parent_name=pname,
                connect=bool(bnode.connect) and (pname is not None),
                role=str(bnode.role or ""),
            )
            eb.use_deform = bool(bnode.deform)
            created.add(bnode.name)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    face_set = set(MECANIM_FACE_BONES)
    toe_set = {"LeftToes", "RightToes"}
    finger_bones = [b.name for b in added_nodes if b.name not in face_set and b.name not in toe_set]
    face_bones = [b.name for b in added_nodes if b.name in face_set]
    toe_bones = [b.name for b in added_nodes if b.name in toe_set]
    return {"finger_bones": finger_bones, "face_bones": face_bones, "toe_bones": toe_bones}


def compute_rig_deformation_integrity(mesh_obj, arm_obj, bounds: dict = None, rig_type: str = "humanoid") -> dict:
    """
    Post-skinning / post-animation geometric integrity gate (Phase G0b).
    Detects catastrophic tearing/stretching during animation, head<->arm weight contamination,
    collapsed bilateral ankles, bilateral leg component splitting, and detached peripheral bones.
    """
    if mesh_obj is None or arm_obj is None or rig_type in ("none", "prop"):
        return {
            "passed": True,
            "status": "not_applicable",
            "errors": [],
            "warnings": [],
            "metrics": {},
        }

    mesh = mesh_obj.data
    n_verts = len(mesh.vertices)
    n_edges = len(mesh.edges)
    if n_verts == 0 or n_edges == 0:
        return {
            "passed": True,
            "status": "not_applicable",
            "errors": [],
            "warnings": [],
            "metrics": {},
        }

    mw = mesh_obj.matrix_world
    aw = arm_obj.matrix_world
    raw_co = np.empty(n_verts * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", raw_co)
    co_local = raw_co.reshape((-1, 3))
    rot3 = np.array(mw.to_3x3(), dtype=np.float64)
    trans3 = np.array(mw.translation[:], dtype=np.float64)
    verts_w = co_local @ rot3.T + trans3

    z_min = float(np.min(verts_w[:, 2]))
    z_max = float(np.max(verts_w[:, 2]))
    h = max(float((bounds or {}).get("height_z") or (z_max - z_min)), z_max - z_min, 1e-4)

    raw_edges = np.empty(n_edges * 2, dtype=np.int32)
    mesh.edges.foreach_get("vertices", raw_edges)
    edge_pairs = raw_edges.reshape((-1, 2))
    rest_lens = np.linalg.norm(verts_w[edge_pairs[:, 0]] - verts_w[edge_pairs[:, 1]], axis=1)
    valid_edges = rest_lens >= 1e-5
    valid_pairs = edge_pairs[valid_edges]
    valid_rest = rest_lens[valid_edges]

    # 1. Animated Edge Stretch (supports both direct action and pushed NLA tracks)
    p95_worst = 1.0
    p99_worst = 1.0
    max_worst = 1.0
    over_2x_worst_pct = 0.0
    over_5x_worst_pct = 0.0
    over_10x_worst_cnt = 0
    worst_frame = None
    evaluated_action_name = None

    scene = bpy.context.scene
    saved_frame = scene.frame_current
    ad = arm_obj.animation_data
    saved_action = ad.action if ad else None
    saved_mutes = [t.mute for t in ad.nla_tracks] if ad else []

    chosen_action = saved_action
    if chosen_action is None and ad is not None and len(ad.nla_tracks) > 0:
        priority = ("walk", "run", "jump", "combat", "crouch", "wave", "idle", "spin")
        tracks_by_name = {t.name.lower(): t for t in ad.nla_tracks}
        ordered_tracks = [tracks_by_name[p] for p in priority if p in tracks_by_name]
        ordered_tracks.extend(t for t in ad.nla_tracks if t not in ordered_tracks)
        for trk in ordered_tracks:
            for stp in trk.strips:
                if getattr(stp, "action", None) is not None:
                    chosen_action = stp.action
                    break
            if chosen_action is not None:
                break

    if chosen_action is not None:
        evaluated_action_name = chosen_action.name
        f0, f1 = chosen_action.frame_range
        span = max(float(f1 - f0), 0.0)
        if span >= 1.0:
            eval_frames = sorted({int(round(f0 + q * span)) for q in (0.0, 0.25, 0.50, 0.75, 1.0)})
        else:
            eval_frames = [int(round(f0))]
    else:
        eval_frames = [saved_frame]

    try:
        if ad is not None and saved_action is None and chosen_action is not None:
            for trk in ad.nla_tracks:
                trk.mute = True
            ad.action = chosen_action

        deps = bpy.context.evaluated_depsgraph_get()
        if len(valid_rest) > 0:
            for fr in eval_frames:
                scene.frame_set(fr)
                deps.update()
                ev = mesh_obj.evaluated_get(deps)
                em = ev.to_mesh()
                try:
                    ev_co = np.empty(len(em.vertices) * 3, dtype=np.float64)
                    em.vertices.foreach_get("co", ev_co)
                    emw = ev.matrix_world
                    erot = np.array(emw.to_3x3(), dtype=np.float64)
                    etrans = np.array(emw.translation[:], dtype=np.float64)
                    dv = ev_co.reshape((-1, 3)) @ erot.T + etrans
                    def_lens = np.linalg.norm(dv[valid_pairs[:, 0]] - dv[valid_pairs[:, 1]], axis=1)
                    ratios = def_lens / valid_rest
                    p95 = float(np.percentile(ratios, 95))
                    p99 = float(np.percentile(ratios, 99))
                    rmax = float(np.max(ratios))
                    o2 = float(np.mean(ratios > 2.0) * 100.0)
                    o5 = float(np.mean(ratios > 5.0) * 100.0)
                    o10 = int(np.sum(ratios > 10.0))
                    if p99 > p99_worst or rmax > max_worst:
                        worst_frame = fr
                    p95_worst = max(p95_worst, p95)
                    p99_worst = max(p99_worst, p99)
                    max_worst = max(max_worst, rmax)
                    over_2x_worst_pct = max(over_2x_worst_pct, o2)
                    over_5x_worst_pct = max(over_5x_worst_pct, o5)
                    over_10x_worst_cnt = max(over_10x_worst_cnt, o10)
                finally:
                    ev.to_mesh_clear()
    finally:
        if ad is not None:
            ad.action = saved_action
            for trk, mflag in zip(ad.nla_tracks, saved_mutes):
                trk.mute = mflag
        scene.frame_set(saved_frame)

    metrics = {
        "evaluated_action": evaluated_action_name,
        "worst_frame": worst_frame,
        "p95_stretch": round(p95_worst, 4),
        "p99_stretch": round(p99_worst, 4),
        "max_stretch": round(max_worst, 4),
        "edges_over_2x_pct": round(over_2x_worst_pct, 4),
        "edges_over_5x_pct": round(over_5x_worst_pct, 4),
        "edges_over_10x_count": int(over_10x_worst_cnt),
    }

    errors = []
    warnings = []
    if p99_worst > 1.80:
        errors.append("animated_p99_stretch_explosion")
    if max_worst > 12.0 and over_10x_worst_cnt >= 10:
        errors.append("animated_mesh_tearing_gt10x")
    if over_5x_worst_pct > 0.25:
        errors.append("animated_edges_5x_explosion")

    # 2. Dominant-bone array (exact O(V) pass over Blender vertex groups)
    dom_group_idx = np.full(n_verts, -1, dtype=np.int32)
    vg_names = [vg.name for vg in mesh_obj.vertex_groups]
    n_vg = len(vg_names)
    if n_vg > 0:
        dom_w = np.zeros(n_verts, dtype=np.float32)
        for vi, v in enumerate(mesh.vertices):
            best_g = -1
            best_w = 0.0
            for g in v.groups:
                if g.weight > best_w:
                    best_w = g.weight
                    best_g = g.group
            dom_group_idx[vi] = best_g
            dom_w[vi] = best_w

    bones_by_name = arm_obj.data.bones
    if rig_type == "humanoid" and n_vg > 0:
        # 2a. Head-region distal arm/hand/finger weight contamination
        head_bone = bones_by_name.get("Head")
        neck_bone = bones_by_name.get("Neck")
        if head_bone is not None and neck_bone is not None:
            bhead = aw @ head_bone.head_local
            head_mask = (verts_w[:, 2] >= z_min + 0.72 * h) & (np.abs(verts_w[:, 0] - float(bhead.x)) <= 0.14 * h)
            n_head = int(np.sum(head_mask))
            if n_head >= 16:
                distal_arm_kw = ("LowerArm", "Hand", "Thumb", "Index", "Middle", "Ring", "Little")
                is_arm_vg = np.array([any(kw in bn for kw in distal_arm_kw) for bn in vg_names], dtype=bool)
                h_dom = dom_group_idx[head_mask]
                arm_hits = int(np.sum((h_dom >= 0) & is_arm_vg[np.clip(h_dom, 0, n_vg - 1)]))
                head_arm_bleed_pct = (arm_hits / float(n_head)) * 100.0
            else:
                head_arm_bleed_pct = 0.0
            metrics["head_arm_bleed_pct"] = round(head_arm_bleed_pct, 2)
            if head_arm_bleed_pct > 3.0:
                errors.append("head_arm_weight_contamination")

        # 2b. Collapsed bilateral ankles
        lf_bone = bones_by_name.get("LeftFoot")
        rf_bone = bones_by_name.get("RightFoot")
        if lf_bone is not None and rf_bone is not None:
            lf_p = aw @ lf_bone.head_local
            rf_p = aw @ rf_bone.head_local
            ankle_sep_pct = (math.hypot(float(lf_p.x - rf_p.x), float(lf_p.y - rf_p.y)) / h) * 100.0
            metrics["ankle_separation_pct"] = round(ankle_sep_pct, 2)
            if ankle_sep_pct < 3.0:
                errors.append("collapsed_bilateral_ankles")

        # 2c. Bilateral leg component split (same welded leg component split between Left* and Right*)
        eps = max(5e-4 * h, 1e-4)
        q = np.round(verts_w / eps).astype(np.int64)
        _, _, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
        leg_orig = np.where(verts_w[:, 2] < z_min + 0.25 * h)[0]
        max_split = 0.0
        leg_comp_count = 0
        if len(leg_orig) > 0:
            n_w = int(inv.max()) + 1
            leg_mask_w = np.zeros(n_w, dtype=bool)
            leg_mask_w[inv[leg_orig]] = True
            w_pairs = inv[edge_pairs]
            keep_lp = (w_pairs[:, 0] != w_pairs[:, 1]) & leg_mask_w[w_pairs[:, 0]] & leg_mask_w[w_pairs[:, 1]]
            lp = w_pairs[keep_lp]
            w_to_orig = np.full(n_w, -1, dtype=np.int32)
            w_to_orig[inv[leg_orig]] = leg_orig.astype(np.int32)

            if len(lp) > 0:
                adj = sp.csr_matrix(
                    (np.ones(len(lp) * 2, dtype=np.int8),
                     (np.concatenate([lp[:, 0], lp[:, 1]]), np.concatenate([lp[:, 1], lp[:, 0]]))),
                    shape=(n_w, n_w),
                )
                _, labels = csgraph.connected_components(adj, directed=False, return_labels=True)
                leg_w_nodes = np.where(leg_mask_w)[0]
                is_left_vg = np.array([bn.startswith("Left") for bn in vg_names], dtype=bool)
                is_right_vg = np.array([bn.startswith("Right") for bn in vg_names], dtype=bool)

                comp_ids, comp_counts = np.unique(labels[leg_w_nodes], return_counts=True)
                for cid, ccnt in zip(comp_ids, comp_counts):
                    if int(ccnt) < 300:
                        continue
                    leg_comp_count += 1
                    c_nodes = leg_w_nodes[labels[leg_w_nodes] == cid]
                    orig_idx = w_to_orig[c_nodes]
                    c_dom = dom_group_idx[orig_idx]
                    valid_c = c_dom[c_dom >= 0]
                    if len(valid_c) == 0:
                        continue
                    lc = int(np.sum(is_left_vg[valid_c]))
                    rc = int(np.sum(is_right_vg[valid_c]))
                    tot_lr = max(lc + rc, 1)
                    split_pct = min(lc, rc) / float(tot_lr) * 100.0
                    max_split = max(max_split, split_pct)
        metrics["leg_components_below_25pct"] = int(leg_comp_count)
        metrics["max_leg_component_lr_split_pct"] = round(max_split, 2)
        if leg_comp_count >= 2 and max_split >= 15.0:
            errors.append("bilateral_leg_component_split")
        elif leg_comp_count == 1 and max_split >= 15.0:
            warnings.append("single_fused_lower_body_component")

        # 2d. Peripheral limb/eye bones detached far outside surface in empty air
        periph_names = (
            "LeftUpperArm", "LeftLowerArm", "LeftHand",
            "RightUpperArm", "RightLowerArm", "RightHand",
            "LeftEye", "RightEye",
        )
        periph_pts = []
        for pbn in periph_names:
            pb = bones_by_name.get(pbn)
            if pb is not None:
                periph_pts.append((aw @ pb.head_local)[:])
                periph_pts.append((aw @ pb.tail_local)[:])
        if periph_pts:
            sub_step = max(1, n_verts // 40000)
            tree = cKDTree(verts_w[::sub_step])
            dists, _ = tree.query(np.array(periph_pts, dtype=np.float64), k=1)
            max_periph_pct = float(np.max(dists) / h * 100.0)
            metrics["max_peripheral_surface_dist_pct"] = round(max_periph_pct, 2)
            if max_periph_pct > 4.2:
                errors.append("peripheral_bone_detached_from_mesh")

    passed = len(errors) == 0
    return {
        "passed": passed,
        "status": "ok" if passed else "failed",
        "errors": errors,
        "warnings": warnings,
        "metrics": metrics,
    }


def export_outputs(arm_obj, mesh_obj, output_dir: str, prefix: str, manifest_info: dict, bounds: dict = None):
    os.makedirs(output_dir, exist_ok=True)
    glb_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_animated.glb"))
    fbx_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_unity.fbx"))
    blend_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_blender.blend"))
    manifest_out = os.path.abspath(os.path.join(output_dir, f"{prefix}_manifest.json"))

    # Convert glTF materials (SeparateColor/WEBP) into clean PNG-backed PBR materials
    tex_dir = os.path.abspath(os.path.join(output_dir, "textures_png"))
    prepare_pbr_materials_for_export(mesh_obj, tex_dir)

    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    if arm_obj is not None:
        arm_obj.select_set(True)
        bpy.context.view_layer.objects.active = arm_obj
    else:
        bpy.context.view_layer.objects.active = mesh_obj

    nla_count = (
        len(arm_obj.animation_data.nla_tracks)
        if (arm_obj is not None and arm_obj.animation_data)
        else 0
    )
    multi_clip = (arm_obj is not None) and (
        nla_count > 1 or (manifest_info.get("animation") == "all_standard" and nla_count > 0)
    )
    has_anim = (arm_obj is not None) and (manifest_info.get("animation") != "none")

    saved_active_action = None
    if multi_clip and arm_obj is not None and arm_obj.animation_data:
        saved_active_action = arm_obj.animation_data.action
        arm_obj.animation_data.action = None
        for trk in arm_obj.animation_data.nla_tracks:
            trk.mute = False

    # 1. Animated or static GLB (playable in browser <model-viewer>)
    gltf_kwargs = dict(
        filepath=glb_out,
        export_format="GLB",
        export_animations=has_anim,
        export_nla_strips=multi_clip,
        export_skins=(arm_obj is not None),
        export_morph=True,
        export_normals=True,
        export_tangents=True,
        export_yup=True,
    )
    if "export_rest_position_armature" in bpy.ops.export_scene.gltf.get_rna_type().properties:
        gltf_kwargs["export_rest_position_armature"] = True
    bpy.ops.export_scene.gltf(**gltf_kwargs)

    # 2. Unity 3D FBX (-Z forward, Y up, no extra leaf bones, embedded PNG textures, MikkTSpace tangents)
    has_shape_keys = bool(
        mesh_obj is not None
        and mesh_obj.data.shape_keys is not None
        and len(mesh_obj.data.shape_keys.key_blocks) > 1
    )
    fbx_object_types = {"ARMATURE", "MESH"} if arm_obj is not None else {"MESH"}
    fbx_bake_nla = multi_clip
    bind_act = None
    saved_nla_state = None
    saved_fbx_action = None
    orig_fbx_elem = None
    orig_fbx_tx = None
    _fbx_bin = None
    _fbx_utils = None

    try:
        if has_anim and arm_obj is not None:
            if arm_obj.animation_data is None:
                arm_obj.animation_data_create()
            saved_fbx_action = arm_obj.animation_data.action
            saved_nla_state = [
                (
                    trk.name,
                    trk.mute,
                    [
                        (st.name, st.action, st.frame_start, st.frame_end, st.scale, st.extrapolation)
                        for st in trk.strips
                    ],
                )
                for trk in arm_obj.animation_data.nla_tracks
            ]

            bind_act = bpy.data.actions.new(name="__Falco_BindPose__")
            arm_obj.animation_data.action = bind_act
            for fr in (0, 1):
                bpy.context.scene.frame_set(fr)
                for pb in arm_obj.pose.bones:
                    pb.location = (0.0, 0.0, 0.0)
                    pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                    pb.rotation_euler = (0.0, 0.0, 0.0)
                    pb.scale = (1.0, 1.0, 1.0)
                    pb.keyframe_insert(data_path="location", frame=fr)
                    if pb.rotation_mode == "QUATERNION":
                        pb.keyframe_insert(data_path="rotation_quaternion", frame=fr)
                    else:
                        pb.keyframe_insert(data_path="rotation_euler", frame=fr)
                    pb.keyframe_insert(data_path="scale", frame=fr)
            arm_obj.animation_data.action = None

            for trk in list(arm_obj.animation_data.nla_tracks):
                arm_obj.animation_data.nla_tracks.remove(trk)

            bind_trk = arm_obj.animation_data.nla_tracks.new()
            bind_trk.name = "__Falco_BindPose__"
            bind_trk.mute = False
            bind_trk.strips.new("__Falco_BindPose__", 0, bind_act)

            if multi_clip:
                for tname, tmute, strips in saved_nla_state:
                    nt = arm_obj.animation_data.nla_tracks.new()
                    nt.name = tname
                    nt.mute = False
                    for sname, sact, sstart, _send, sscale, sextrap in strips:
                        if sact is not None:
                            st = nt.strips.new(sname, int(round(sstart)), sact)
                            st.scale = sscale
                            st.extrapolation = sextrap
            elif saved_fbx_action is not None:
                nt = arm_obj.animation_data.nla_tracks.new()
                nt.name = saved_fbx_action.name
                nt.mute = False
                f0 = int(round(saved_fbx_action.frame_range[0]))
                nt.strips.new(saved_fbx_action.name, f0, saved_fbx_action)

            fbx_bake_nla = True

            try:
                from io_scene_fbx import export_fbx_bin as _fbx_bin, fbx_utils as _fbx_utils
                orig_fbx_elem = _fbx_bin.fbx_data_object_elements
                orig_fbx_tx = _fbx_utils.ObjectWrapper.fbx_object_tx
                _in_elem = [False]

                def _patched_elem(root, ob_obj, scene_data):
                    _in_elem[0] = True
                    try:
                        return orig_fbx_elem(root, ob_obj, scene_data)
                    finally:
                        _in_elem[0] = False

                def _patched_tx(self, scene_data, rest=False, rot_euler_compat=None):
                    if _in_elem[0] and getattr(self, "is_bone", False):
                        rest = True
                    return orig_fbx_tx(self, scene_data, rest=rest, rot_euler_compat=rot_euler_compat)

                _fbx_bin.fbx_data_object_elements = _patched_elem
                _fbx_utils.ObjectWrapper.fbx_object_tx = _patched_tx
            except Exception:
                pass

        bpy.ops.export_scene.fbx(
            filepath=fbx_out,
            use_selection=False,
            global_scale=1.0,
            apply_scale_options="FBX_SCALE_UNITS",
            axis_forward="-Z",
            axis_up="Y",
            object_types=fbx_object_types,
            use_mesh_modifiers=not has_shape_keys,
            mesh_smooth_type="FACE",
            use_tspace=True,
            use_armature_deform_only=(arm_obj is not None),
            add_leaf_bones=False,
            bake_anim=has_anim,
            bake_anim_use_all_bones=has_anim,
            bake_anim_use_nla_strips=fbx_bake_nla,
            bake_anim_use_all_actions=False,
            bake_anim_step=1.0,
            bake_anim_simplify_factor=0.05 if multi_clip else 0.0,
            path_mode="COPY",
            embed_textures=True,
        )
    finally:
        if _fbx_bin is not None and orig_fbx_elem is not None:
            _fbx_bin.fbx_data_object_elements = orig_fbx_elem
        if _fbx_utils is not None and orig_fbx_tx is not None:
            _fbx_utils.ObjectWrapper.fbx_object_tx = orig_fbx_tx
        if saved_nla_state is not None and arm_obj is not None and arm_obj.animation_data is not None:
            for trk in list(arm_obj.animation_data.nla_tracks):
                arm_obj.animation_data.nla_tracks.remove(trk)
            for tname, tmute, strips in saved_nla_state:
                nt = arm_obj.animation_data.nla_tracks.new()
                nt.name = tname
                nt.mute = tmute
                for sname, sact, sstart, _send, sscale, sextrap in strips:
                    if sact is not None:
                        st = nt.strips.new(sname, int(round(sstart)), sact)
                        st.scale = sscale
                        st.extrapolation = sextrap
            arm_obj.animation_data.action = saved_fbx_action
        if bind_act is not None:
            try:
                bpy.data.actions.remove(bind_act)
            except Exception:
                pass

    # 3. Studio lights, HDRI World & AgX view transform + packed PNGs for native Blender .blend
    if multi_clip and arm_obj is not None and arm_obj.animation_data:
        # Leave only the primary preview track active in .blend NLA Editor while preserving all 8 Actions/tracks cleanly
        tracks = list(arm_obj.animation_data.nla_tracks)
        default_track = next((t.name for t in tracks if t.name == "walk"), (tracks[0].name if tracks else None))
        for trk in tracks:
            trk.mute = (trk.name != default_track)
        arm_obj.animation_data.action = None
    elif arm_obj is not None and arm_obj.animation_data and saved_active_action is not None:
        arm_obj.animation_data.action = saved_active_action

    if bounds is None:
        bbox_corners = [mesh_obj.matrix_world @ mathutils.Vector(c) for c in mesh_obj.bound_box]
        zs = [v.z for v in bbox_corners]
        bounds = {"height_z": max(max(zs) - min(zs), 0.25)}
    setup_studio_scene_for_blend(mesh_obj, bounds)
    pack_all_images()
    bpy.ops.wm.save_as_mainfile(filepath=blend_out)

    manifest_info["textures_exported"] = sorted(os.listdir(tex_dir)) if os.path.isdir(tex_dir) else []
    manifest_info["outputs"] = {
        "animated_glb": glb_out,
        "unity_fbx": fbx_out,
        "blender_blend": blend_out,
    }
    with open(manifest_out, "w", encoding="utf-8") as f:
        json.dump(manifest_info, f, indent=2)

    return glb_out, fbx_out, blend_out, manifest_out


def main():
    args = parse_args()
    reset_scene()

    anim_params = {
        "anim_speed": getattr(args, "anim_speed", 1.0),
        "torso_dynamics": getattr(args, "torso_dynamics", 1.0),
        "hip_bounce": getattr(args, "hip_bounce", 1.0),
        "head_stabilization": getattr(args, "head_stabilization", 1.0),
        "arm_amplitude": getattr(args, "arm_amplitude", 1.0),
    }

    if getattr(args, "rebake_only", False):
        try:
            in_abs = os.path.abspath(args.input_glb)
            sibling_blend = re.sub(r"_animated\.glb$", "_blender.blend", in_abs)
            if sibling_blend != in_abs and os.path.isfile(sibling_blend):
                print(f"[Blender Rig] Opening lossless sibling blend for fast rebake: {sibling_blend}")
                bpy.ops.wm.open_mainfile(filepath=sibling_blend)
            else:
                reset_scene()
                bpy.ops.import_scene.gltf(filepath=in_abs)
                pack_all_images()
            arm_obj = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
            all_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
            custom_shape_objs = set()
            if arm_obj:
                for pbone in arm_obj.pose.bones:
                    if pbone.custom_shape is not None:
                        custom_shape_objs.add(pbone.custom_shape)
                        pbone.custom_shape = None
            candidate_meshes = []
            for obj in list(all_meshes):
                is_icosphere_widget = (
                    obj in custom_shape_objs
                    or (obj.name.startswith("Icosphere") and len(obj.vertex_groups) == 0 and len(all_meshes) > 1)
                )
                if is_icosphere_widget:
                    bpy.data.objects.remove(obj, do_unlink=True)
                else:
                    candidate_meshes.append(obj)
            mesh_obj = (
                max(candidate_meshes, key=lambda o: (len(o.vertex_groups) > 0, len(o.data.vertices)))
                if candidate_meshes else None
            )

            if arm_obj and mesh_obj:
                print(f"[Blender Rig] Fast rebake on existing armature '{arm_obj.name}' with animation '{args.animation}'")
                # Purge imported GLTF actions/NLA tracks and reset pose so re-bake emits only the requested clip(s)
                if arm_obj.animation_data:
                    arm_obj.animation_data_clear()
                for act in list(bpy.data.actions):
                    bpy.data.actions.remove(act, do_unlink=True)
                for pbone in arm_obj.pose.bones:
                    pbone.rotation_mode = "XYZ"
                    pbone.rotation_euler = (0.0, 0.0, 0.0)
                    pbone.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                    pbone.location = (0.0, 0.0, 0.0)
                    pbone.scale = (1.0, 1.0, 1.0)
                bbox_corners = [mesh_obj.matrix_world @ mathutils.Vector(corner) for corner in mesh_obj.bound_box]
                xs = [v.x for v in bbox_corners]
                ys = [v.y for v in bbox_corners]
                zs = [v.z for v in bbox_corners]
                bounds = {
                    "min": (min(xs), min(ys), min(zs)),
                    "max": (max(xs), max(ys), max(zs)),
                    "center": ((min(xs)+max(xs))*0.5, (min(ys)+max(ys))*0.5, (min(zs)+max(zs))*0.5),
                    "height_z": max(zs) - min(zs),
                }
                use_proc_fb = bool(getattr(args, "use_procedural_fallback", False))
                anim_meta = generate_animation(
                    arm_obj,
                    args.rig_type,
                    args.animation,
                    bounds,
                    anim_params=anim_params,
                    use_procedural_fallback=use_proc_fb,
                )
                rig_integrity = compute_rig_deformation_integrity(
                    mesh_obj, arm_obj, bounds, rig_type=args.rig_type
                )
                bone_names_list = [b.name for b in arm_obj.data.bones]
                face_set = {"Jaw", "LeftEye", "RightEye"}
                finger_kws = ("Thumb", "Index", "Middle", "Ring", "Little")
                finger_bones_list = [bn for bn in bone_names_list if any(kw in bn for kw in finger_kws)]
                face_bones_list = [bn for bn in bone_names_list if bn in face_set]
                extra_bones_list = [bn for bn in bone_names_list if bn not in MECANIM_REQUIRED_SET] if args.rig_type == "humanoid" else []
                blendshapes_list = (
                    [kb.name for kb in mesh_obj.data.shape_keys.key_blocks[1:]]
                    if (getattr(mesh_obj.data, "shape_keys", None) and len(mesh_obj.data.shape_keys.key_blocks) > 1)
                    else []
                )
                manifest = {
                    "blender_version": bpy.app.version_string,
                    "rig_type": args.rig_type,
                    "rig_engine": "v2",
                    "rig_engine_fallback_reason": None,
                    "has_skeleton": True,
                    "has_animation": args.animation != "none",
                    "animation": args.animation,
                    "animation_source": anim_meta.get("animation_source", "mocap_bvh"),
                    "clips_baked": anim_meta.get("clips_baked", [args.animation]),
                    "mocap_license": anim_meta.get("license"),
                    "anim_params": anim_params,
                    "rebake_only": True,
                    "facing_manual_override": bool(getattr(args, "flip_facing", False)),
                    "vertex_count": len(mesh_obj.data.vertices),
                    "weighted_vertices": len(mesh_obj.data.vertices),
                    "finger_bones": finger_bones_list,
                    "face_bones": face_bones_list,
                    "blendshapes": blendshapes_list,
                    "bones": bone_names_list,
                    "extra_bones": extra_bones_list,
                    "bounds_meters": {k: round(v, 4) for k, v in bounds.items() if isinstance(v, (int, float))},
                    "transform_meta": bounds.get("transform_meta"),
                    "rig_integrity": rig_integrity,
                }
                glb_out, fbx_out, blend_out, manifest_out = export_outputs(
                    arm_obj, mesh_obj, args.output_dir, args.prefix, manifest, bounds=bounds
                )
                print(f"[Falco3DGen Blender Fast Rebake] Exported GLB: {glb_out}")
                print(f"[Falco3DGen Blender Fast Rebake] Exported Unity FBX: {fbx_out}")
                print(f"[Falco3DGen Blender Fast Rebake] Exported Blender BLEND: {blend_out}")
                print(f"[Falco3DGen Blender Fast Rebake] Manifest: {manifest_out}")
                return
        except Exception as exc:
            print(f"[Blender Rig] Fast rebake fallback due to error: {exc}")
            reset_scene()

    target_height = 1.80 if args.rig_type == "humanoid" else (1.40 if args.rig_type == "generic" else 1.50)
    mesh_obj, bounds = import_and_prepare_mesh(
        args.input_glb,
        target_height=target_height,
        flip_facing=bool(getattr(args, "flip_facing", False)),
        yaw_correction_deg=getattr(args, "yaw_correction_deg", None),
        pitch_correction_deg=getattr(args, "pitch_correction_deg", None),
        roll_correction_deg=getattr(args, "roll_correction_deg", None),
        normalize_posture=args.rig_type != "none",
    )

    joints_dict = None
    joints_graph_data = None
    coordinate_space = "blender_z_up"
    if args.rig_type != "none" and getattr(args, "joints_json", None) and os.path.isfile(args.joints_json):
        try:
            with open(args.joints_json, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict) and isinstance(loaded.get("bones"), list):
                    joints_graph_data = loaded
                    coordinate_space = loaded.get("coordinate_space", "blender_z_up")
                    joints_dict = loaded.get("joints") or {
                        b["name"]: b["head"] for b in loaded["bones"]
                    }
                    print(f"[Blender Rig] Loaded v2 joints graph ({len(loaded['bones'])} bones, space={coordinate_space}) from {args.joints_json}")
                else:
                    joints_dict = loaded.get("joints", loaded)
                    coordinate_space = loaded.get("coordinate_space", "blender_z_up") if isinstance(loaded, dict) else "blender_z_up"
                    print(f"[Blender Rig] Loaded {len(joints_dict)} computed joints from {args.joints_json}")
        except Exception as exc:
            print(f"[Blender Rig] Warning: failed to load joints JSON ({exc})")

    template_type = getattr(args, "template_type", None) or (
        joints_graph_data.get("template_type") if isinstance(joints_graph_data, dict) else None
    )
    bind_norm_res = None
    extra_rig_res = {"finger_bones": [], "face_bones": []}
    blendshapes_list = []

    rig_engine = "none"
    rig_engine_fallback_reason = None
    if args.rig_type == "none":
        arm_obj = None
        weighted_verts, used_fallback = 0, False
        anim_meta = {"animation_source": "none", "clips_baked": []}
    else:
        if args.rig_type == "prop":
            rig_engine = "prop"
            arm_obj = build_prop_armature(bounds)
        elif (
            joints_graph_data is not None
            and isinstance(joints_graph_data.get("bones"), list)
            and len(joints_graph_data["bones"]) > 0
            and coordinate_space != "trimesh_unrotated"
            and args.rig_type in ("humanoid", "generic")
        ):
            rig_engine = "v2"
            arm_obj = build_armature_from_graph(
                mesh_obj, bounds, joints_graph_data, rig_type=args.rig_type
            )
        elif args.rig_type in ("humanoid", "generic"):
            if joints_dict and isinstance(joints_dict, dict) and coordinate_space != "trimesh_unrotated":
                rig_engine = "v2"
            else:
                rig_engine = "legacy_bbox"
                rig_engine_fallback_reason = (
                    "coordinate_space == 'trimesh_unrotated': grafo giunti V2 scartato, ripiego su rigger legacy_bbox."
                    if coordinate_space == "trimesh_unrotated"
                    else "joints_json mancante o vuoto: ripiego su rigger legacy_bbox."
                )
                print(f"[Blender Rig] WARNING: fallback to legacy_bbox ({rig_engine_fallback_reason})")
            arm_obj = build_humanoid_armature(
                mesh_obj, bounds, joints_dict=joints_dict, coordinate_space=coordinate_space
            )
        else:
            rig_engine = "prop"
            arm_obj = build_prop_armature(bounds)

        if args.rig_type == "humanoid" and (
            getattr(args, "include_fingers", False) or getattr(args, "include_face_rig", False) or getattr(args, "include_toes", False)
        ):
            extra_rig_res = augment_humanoid_armature_hands_face(
                arm_obj,
                mesh_obj,
                bounds,
                include_fingers=bool(getattr(args, "include_fingers", False)),
                include_face_rig=bool(getattr(args, "include_face_rig", False)),
                include_toes=bool(getattr(args, "include_toes", False)),
            )
            print(
                f"[Blender Rig] Non-destructive additions: "
                f"toes={len(extra_rig_res.get('toe_bones', []))}, fingers={len(extra_rig_res['finger_bones'])}, face={len(extra_rig_res['face_bones'])}"
            )

        weighted_verts, used_fallback = skin_mesh_to_armature(
            mesh_obj, arm_obj, bounds, args.rig_type, template_type=template_type
        )
        if args.rig_type == "humanoid" and getattr(args, "normalize_bind_pose", False):
            try:
                bind_norm_res = normalize_humanoid_bind_pose(mesh_obj, arm_obj, bounds)
                print(f"[Blender Rig] Bind-pose normalization: {bind_norm_res}")
            except Exception as exc:
                bind_norm_res = {"applied": False, "error": str(exc)}
                print(f"[Blender Rig] Warning: bind-pose normalization failed ({exc})")
        if args.rig_type == "humanoid" and getattr(args, "include_face_rig", False):
            blendshapes_list = apply_facial_blendshapes_to_mesh(mesh_obj, arm_obj, bounds)
            print(f"[Blender Rig] Facial blendshapes added: {blendshapes_list}")
        use_proc_fb = bool(getattr(args, "use_procedural_fallback", False))
        anim_meta = generate_animation(
            arm_obj,
            args.rig_type,
            args.animation,
            bounds,
            anim_params=anim_params,
            use_procedural_fallback=use_proc_fb,
            joints_graph_data=joints_graph_data,
        )

    rig_integrity = compute_rig_deformation_integrity(
        mesh_obj, arm_obj, bounds, rig_type=args.rig_type
    )
    bone_names_list = [b.name for b in arm_obj.data.bones] if arm_obj is not None else []
    extra_bones_list = [bn for bn in bone_names_list if bn not in MECANIM_REQUIRED_SET] if args.rig_type == "humanoid" else []
    manifest = {
        "blender_version": bpy.app.version_string,
        "rig_type": args.rig_type,
        "rig_engine": rig_engine,
        "rig_engine_fallback_reason": rig_engine_fallback_reason,
        "template_type": template_type,
        "has_skeleton": arm_obj is not None,
        "has_animation": (arm_obj is not None) and (args.animation != "none"),
        "animation": "none" if arm_obj is None else args.animation,
        "animation_source": anim_meta.get("animation_source", "mocap_bvh"),
        "clips_baked": anim_meta.get("clips_baked", [] if arm_obj is None else [args.animation]),
        "mocap_license": anim_meta.get("license"),
        "anim_params": anim_params,
        "facing_axis": bounds.get("facing_axis", "-Y"),
        "facing_confidence": bounds.get("facing_confidence", 0.0),
        "facing_source": bounds.get("facing_source", "default_fallback"),
        "facing_low_confidence": bool(bounds.get("facing_low_confidence", False)),
        "facing_warning": bounds.get("facing_warning"),
        "facing_manual_override": bool(bounds.get("facing_manual_override", False)),
        "facing_flipped_180": bool(bounds.get("facing_flipped_180", False)),
        "vertex_count": len(mesh_obj.data.vertices),
        "weighted_vertices": weighted_verts,
        "used_fallback_skinning": used_fallback,
        "bind_pose_normalization": bind_norm_res or {"applied": False},
        "finger_bones": extra_rig_res.get("finger_bones", []),
        "face_bones": extra_rig_res.get("face_bones", []),
        "blendshapes": blendshapes_list,
        "bones": bone_names_list,
        "extra_bones": extra_bones_list,
        "bounds_meters": {k: round(v, 4) for k, v in bounds.items() if isinstance(v, (int, float))},
        "transform_meta": bounds.get("transform_meta"),
        "rig_integrity": rig_integrity,
    }
    glb_out, fbx_out, blend_out, manifest_out = export_outputs(
        arm_obj, mesh_obj, args.output_dir, args.prefix, manifest, bounds=bounds
    )
    print(f"[Falco3DGen Blender] Exported GLB: {glb_out}")
    print(f"[Falco3DGen Blender] Exported Unity FBX: {fbx_out}")
    print(f"[Falco3DGen Blender] Exported Blender BLEND: {blend_out}")
    print(f"[Falco3DGen Blender] Manifest: {manifest_out}")


if __name__ == "__main__":
    main()
