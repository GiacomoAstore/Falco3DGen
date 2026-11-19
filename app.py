import os
import gc
import subprocess
import argparse
import math
import time
import shutil
import cv2
import torch
import numpy as np
import base64
import io
import json
import asyncio
import uuid
import urllib.parse
from datetime import datetime
from typing import *
from PIL import Image

import threading

# Lock for model initialization
init_lock = threading.Lock()

os.environ['OPENCV_IO_ENABLE_OPENEXR'] = '1'
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "max_split_size_mb:256")
os.environ.setdefault("ATTN_BACKEND", "flash_attn")
os.environ["FLEX_GEMM_AUTOTUNE_CACHE_PATH"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'autotune_cache.json')
os.environ["FLEX_GEMM_AUTOTUNER_VERBOSE"] = '1'

try:
    import spaces
except ImportError:
    class _DummySpaces:
        @staticmethod
        def GPU(*args, **kwargs):
            def _decorator(fn):
                return fn
            return _decorator
    spaces = _DummySpaces()

from gradio import Server
from gradio.data_classes import FileData
from fastapi import File, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from pixal3d.modules.sparse import SparseTensor
from pixal3d.pipelines import Pixal3DImageTo3DPipeline
from pixal3d.renderers import EnvMap
from pixal3d.utils import render_utils
from pixal3d.utils.rig_and_animate import find_blender_executable, run_rig_and_animate
from pixal3d.utils.text_to_image import generate_image_from_text
from pixal3d.utils.mocap_retargeter import load_mocap_index
from pixal3d.rigging import (
    SkeletonGraph,
    clamp_viewer_point_to_mesh,
    propose_skeleton_for_mesh,
)
import o_voxel

# ============================================================================
# Constants & Defaults
# ============================================================================

MAX_SEED = np.iinfo(np.int32).max
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(BASE_DIR, 'tmp')
EXPORTS_DIR = os.path.join(BASE_DIR, 'exports')
ASSETS_DIR = os.path.join(BASE_DIR, 'assets')
MOCAP_DIR = os.path.join(ASSETS_DIR, 'mocap')
os.makedirs(TMP_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

STEPS = 8

# Cascade parameters
CASCADE_LR_RESOLUTION = 512
CASCADE_MAX_NUM_TOKENS = 49152

# MoGe defaults
MOGE_MODEL_NAME = "Ruicheng/moge-2-vitl"
WILD_MESH_SCALE = 1.0
WILD_EXTEND_PIXEL = 0
WILD_IMAGE_RESOLUTION = 512

# Image Cond Model configs
IMAGE_COND_CONFIGS = {
    "ss": {
        "model_name": "camenduru/dinov3-vitl16-pretrain-lvd1689m",
        "image_size": 512,
        "grid_resolution": 16,
    },
    "shape_512": {
        "model_name": "camenduru/dinov3-vitl16-pretrain-lvd1689m",
        "image_size": 512,
        "grid_resolution": 32,
        "use_naf_upsample": True,
        "naf_target_size": 512,
    },
    "shape_1024": {
        "model_name": "camenduru/dinov3-vitl16-pretrain-lvd1689m",
        "image_size": 1024,
        "grid_resolution": 64,
        "use_naf_upsample": True,
        "naf_target_size": 512,
    },
    "tex_1024": {
        "model_name": "camenduru/dinov3-vitl16-pretrain-lvd1689m",
        "image_size": 1024,
        "grid_resolution": 64,
        "use_naf_upsample": True,
        "naf_target_size": 512 if os.environ.get("LOW_VRAM", "0") == "1" else 1024,
    },
}

# ============================================================================
# Model Loading
# ============================================================================

def build_image_cond_model(config: dict):
    from pixal3d.trainers.flow_matching.mixins.image_conditioned_proj import DinoV3ProjFeatureExtractor
    model = DinoV3ProjFeatureExtractor(**config)
    model.eval()
    return model

def load_moge_model(device="cuda", model_name=MOGE_MODEL_NAME):
    from moge.model.v2 import MoGeModel
    moge_model = MoGeModel.from_pretrained(model_name).to(device)
    moge_model.eval()
    return moge_model

# Global instances (lazy loaded or loaded at start)
pipeline = None
moge_model = None
envmap = None
models_initializing = False
models_error = None
LOW_VRAM = os.environ.get("LOW_VRAM", "0") == "1"

def _init_models_safe():
    global models_initializing, models_error
    models_initializing = True
    models_error = None
    try:
        init_models()
    except Exception as exc:
        models_error = str(exc)
        print(f"[Init] Model initialization failed: {exc}")
    finally:
        models_initializing = False

def init_models():
    global pipeline, moge_model, envmap
    with init_lock:
        if pipeline is not None:
            return

        # GPU / CUDA Diagnostics (runs when GPU is allocated)
        import subprocess as _sp
        print("=" * 60)
        print("[Diagnostics] PyTorch version:", torch.__version__)
        print("[Diagnostics] CUDA available:", torch.cuda.is_available())
        if torch.cuda.is_available():
            print("[Diagnostics] CUDA version:", torch.version.cuda)
            print("[Diagnostics] cuDNN version:", torch.backends.cudnn.version())
            for i in range(torch.cuda.device_count()):
                name = torch.cuda.get_device_name(i)
                cap = torch.cuda.get_device_capability(i)
                mem = torch.cuda.get_device_properties(i).total_memory / 1024**3
                print(f"[Diagnostics] GPU {i}: {name}, sm_{cap[0]}{cap[1]}, {mem:.1f} GB")
        try:
            res = _sp.run(["nvidia-smi", "--query-gpu=name,compute_cap,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=10)
            print("[Diagnostics] nvidia-smi:", res.stdout.strip())
        except Exception as e:
            print(f"[Diagnostics] nvidia-smi failed: {e}")
        print("=" * 60)

        model_path = "TencentARC/Pixal3D"
        print(f"[Pipeline] Loading from {model_path}...")
        pipeline = Pixal3DImageTo3DPipeline.from_pretrained(model_path)
        
        print("[ImageCond] Building DinoV3ProjFeatureExtractor models...")
        pipeline.image_cond_model_ss = build_image_cond_model(IMAGE_COND_CONFIGS["ss"])
        pipeline.image_cond_model_shape_512 = build_image_cond_model(IMAGE_COND_CONFIGS["shape_512"])
        pipeline.image_cond_model_shape_1024 = build_image_cond_model(IMAGE_COND_CONFIGS["shape_1024"])
        pipeline.image_cond_model_tex_1024 = build_image_cond_model(IMAGE_COND_CONFIGS["tex_1024"])
        
        cond_attrs = ['image_cond_model_ss', 'image_cond_model_shape_512',
                      'image_cond_model_shape_1024', 'image_cond_model_tex_1024']
        if LOW_VRAM:
            # Low-VRAM mode: models stay on CPU, loaded to GPU on-demand per stage.
            print("[NAF] Pre-downloading NAF upsampler weights (CPU only)...")
            for attr in cond_attrs:
                m = getattr(pipeline, attr, None)
                if m is not None and getattr(m, 'use_naf_upsample', False):
                    m._load_naf()
            pipeline._device = torch.device("cuda")
            pipeline.low_vram = True
            print("[Pipeline] Low-VRAM mode enabled.")
        else:
            # Standard mode: all models loaded to GPU at once.
            pipeline.low_vram = False
            pipeline.cuda()
            for attr in cond_attrs:
                getattr(pipeline, attr).cuda()
            print("[NAF] Pre-loading NAF upsampler model...")
            for attr in cond_attrs:
                m = getattr(pipeline, attr, None)
                if m is not None and getattr(m, 'use_naf_upsample', False):
                    m._load_naf()
            print("[Pipeline] Standard mode (all models on GPU).")
                
        print("[MoGe-2] Loading model for camera estimation...")
        if LOW_VRAM:
            # Low-VRAM: load MoGe to CPU, move to GPU on-demand per request.
            moge_model = load_moge_model(device="cpu")
            print("[MoGe-2] Low-VRAM mode: MoGe stays on CPU, loaded to GPU on-demand.")
        else:
            moge_model = load_moge_model(device="cuda")
        
        print("[EnvMap] Loading environment maps...")
        _base = os.path.dirname(os.path.abspath(__file__))
        _envmap_device = 'cpu' if LOW_VRAM else 'cuda'
        envmap = {
            'forest': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/forest.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
            'sunset': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/sunset.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
            'courtyard': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/courtyard.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
        }

# ============================================================================
# Utilities
# ============================================================================

def compute_f_pixels(camera_angle_x: float, resolution: int) -> float:
    focal_length = 16.0 / torch.tan(torch.tensor(camera_angle_x / 2.0))
    f_pixels = focal_length * resolution / 32.0
    return float(f_pixels.item())

def distance_from_fov(camera_angle_x, grid_point, target_point, mesh_scale, image_resolution):
    rotation_matrix = torch.tensor([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
    gp = grid_point.to(torch.float32) @ rotation_matrix.T
    gp = gp / mesh_scale / 2
    xw, yw, zw = gp[0].item(), gp[1].item(), gp[2].item()
    xt, yt = float(target_point[0].item()), float(target_point[1].item())
    f_pixels = compute_f_pixels(camera_angle_x, image_resolution)
    x_ndc = xt - image_resolution / 2.0
    y_ndc = -(yt - image_resolution / 2.0)
    distance_x = f_pixels * xw / x_ndc - yw
    return {"distance_from_x": float(distance_x), "f_pixels": float(f_pixels)}

def get_camera_params_wild_moge(image_input: Union[str, Image.Image], device="cuda", mesh_scale=1.0, extend_pixel=0, image_resolution=512):
    if isinstance(image_input, Image.Image):
        pil_image = image_input.convert("RGB")
    else:
        pil_image = Image.open(image_input).convert("RGB")
    width, height = pil_image.size
    image_np = np.array(pil_image, dtype=np.float32) / 255.0
    image_tensor = torch.from_numpy(image_np).permute(2, 0, 1).to(device)
    if LOW_VRAM:
        moge_model.to(device)
    with torch.inference_mode():
        output = moge_model.infer(image_tensor)
    if LOW_VRAM:
        moge_model.cpu()
        torch.cuda.empty_cache()
    intrinsics = output["intrinsics"].squeeze().cpu().numpy()
    fx_normalized = intrinsics[0, 0]
    fx = fx_normalized * width
    camera_angle_x = 2 * math.atan(width / (2 * fx))

    grid_point = torch.tensor([-1.0, 0.0, 0.0])
    distance = distance_from_fov(
        camera_angle_x, grid_point,
        torch.tensor([0 - extend_pixel, image_resolution - 1 + extend_pixel]),
        mesh_scale, image_resolution
    )["distance_from_x"]
    return {'camera_angle_x': camera_angle_x, 'distance': distance, 'mesh_scale': mesh_scale}

# ============================================================================
# Multi-View Geometry & Bundle Helpers
# ============================================================================

def build_c2w_matrix(azimuth_deg: float, elevation_deg: float, distance: float) -> np.ndarray:
    """Generate 4x4 camera-to-world matrix following Blender/NeRF convention (Z-up)."""
    azim = math.radians(azimuth_deg)
    elev = math.radians(elevation_deg)
    x = distance * math.sin(azim) * math.cos(elev)
    y = -distance * math.cos(azim) * math.cos(elev)
    z = distance * math.sin(elev)
    pos = np.array([x, y, z], dtype=np.float32)
    forward = -pos / (np.linalg.norm(pos) + 1e-8)
    z_cam = -forward
    up_world = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    if abs(np.dot(forward, up_world)) > 0.999:
        up_world = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    x_cam = np.cross(forward, up_world)
    x_cam /= (np.linalg.norm(x_cam) + 1e-8)
    y_cam = np.cross(z_cam, x_cam)
    y_cam /= (np.linalg.norm(y_cam) + 1e-8)
    c2w = np.eye(4, dtype=np.float32)
    c2w[:3, 0] = x_cam
    c2w[:3, 1] = y_cam
    c2w[:3, 2] = z_cam
    c2w[:3, 3] = pos
    return c2w

def load_rgba_pil(image_input: Union[str, Image.Image], pipe) -> Image.Image:
    """Read image as RGBA, matting it with rembg if no valid alpha channel."""
    if isinstance(image_input, str):
        im = Image.open(image_input)
    else:
        im = image_input
    if im.mode == 'RGBA':
        alpha = np.array(im.getchannel(3))
        if not np.all(alpha == 255):
            return im
    # Matting
    if pipe.low_vram:
        pipe.rembg_model.to(pipe.device)
    out = pipe.rembg_model(im.convert('RGB'))
    if pipe.low_vram:
        pipe.rembg_model.cpu()
    return out.convert('RGBA')

def build_views_bundle(views_list: List[Dict], pipe, device="cuda") -> dict:
    """
    Constructs views bundle for pipeline.run_mv() from list of dicts:
    [{"image": PIL.Image or path, "azimuth": float, "elevation": float, "camera_angle_x": float, "distance": float, "name": str}]
    """
    ref_dist = float(views_list[0].get("distance", 3.0))
    ref_cam_angle = float(views_list[0].get("camera_angle_x", 0.34906585))
    mesh_scale = float(views_list[0].get("mesh_scale", 1.0))

    c2w_matrices = []
    cam_angles = []
    cam_dists = []
    rgba_images = []

    for v in views_list:
        im = load_rgba_pil(v["image"], pipe)
        rgba_images.append(im)
        dist = float(v.get("distance", ref_dist))
        azim = float(v.get("azimuth", 0.0))
        elev = float(v.get("elevation", 0.0))
        c2w = build_c2w_matrix(azim, elev, dist)
        c2w_matrices.append(c2w)
        cam_angles.append(float(v.get("camera_angle_x", ref_cam_angle)))
        cam_dists.append(dist)

    transform_matrix = torch.tensor(np.array(c2w_matrices), dtype=torch.float32)[None]  # [1, V, 4, 4]
    camera_angle_x = torch.tensor(cam_angles, dtype=torch.float32)[None]                # [1, V]
    camera_distance = torch.tensor(cam_dists, dtype=torch.float32)[None]                # [1, V]

    def to_cond(img, sz):
        resized = img.resize((sz, sz), Image.Resampling.LANCZOS)
        alpha = torch.tensor(np.array(resized.getchannel(3))).float() / 255.0
        rgb = torch.tensor(np.array(resized.convert("RGB"))).permute(2, 0, 1).float() / 255.0
        return rgb * alpha.unsqueeze(0)

    images = {
        512: torch.stack([to_cond(im, 512) for im in rgba_images], dim=0)[None],
        1024: torch.stack([to_cond(im, 1024) for im in rgba_images], dim=0)[None],
    }

    return {
        "images": images,
        "camera_angle_x": camera_angle_x,
        "camera_distance": camera_distance,
        "transform_matrix": transform_matrix,
        "mesh_scale": mesh_scale,
        "view_names": [v.get("name", f"view_{i}") for i, v in enumerate(views_list)],
    }

def _is_mocap_runtime_file(fname: str) -> bool:
    """Return True for auto-regenerated mocap runtime files (.bvh and index.json)."""
    low = fname.lower()
    return low.endswith(".bvh") or low == "index.json"


def _dir_stats(directory: str, file_filter: Optional[Callable[[str], bool]] = None) -> Tuple[int, int]:
    """Return (total_bytes, file_count) for files inside directory matching file_filter."""
    total_bytes = 0
    file_count = 0
    if not os.path.isdir(directory):
        return 0, 0
    try:
        for root, _dirs, files in os.walk(directory):
            for fname in files:
                if file_filter and not file_filter(fname):
                    continue
                fp = os.path.join(root, fname)
                try:
                    total_bytes += os.path.getsize(fp)
                    file_count += 1
                except OSError:
                    pass
    except OSError:
        pass
    return total_bytes, file_count


def _purge_dir_contents(
    target_dir: str,
    max_age_sec: int = 0,
    file_filter: Optional[Callable[[str], bool]] = None,
) -> Tuple[int, int]:
    """Delete files (and empty subdirectories when unfiltered) inside target_dir."""
    freed_bytes = 0
    deleted_count = 0
    if not os.path.isdir(target_dir):
        return 0, 0
    now = time.time()
    try:
        for root, dirs, files in os.walk(target_dir, topdown=False):
            for fname in files:
                if file_filter and not file_filter(fname):
                    continue
                fp = os.path.join(root, fname)
                try:
                    st = os.stat(fp)
                    if max_age_sec > 0 and (now - st.st_mtime) < max_age_sec:
                        continue
                    sz = st.st_size
                    os.remove(fp)
                    freed_bytes += sz
                    deleted_count += 1
                except OSError:
                    pass
            if file_filter is None:
                for dname in dirs:
                    dp = os.path.join(root, dname)
                    try:
                        if max_age_sec > 0 and (now - os.stat(dp).st_mtime) < max_age_sec:
                            continue
                        if not os.listdir(dp):
                            os.rmdir(dp)
                    except OSError:
                        pass
    except OSError:
        pass
    return freed_bytes, deleted_count


def get_cache_status() -> Dict[str, Any]:
    """Calculate disk usage across TMP_DIR, EXPORTS_DIR, runtime mocap clips, and GPU VRAM."""
    tmp_bytes, tmp_count = _dir_stats(TMP_DIR)
    exp_bytes, exp_count = _dir_stats(EXPORTS_DIR)
    mocap_bytes, mocap_count = _dir_stats(MOCAP_DIR, file_filter=_is_mocap_runtime_file)

    vram_alloc_mb = 0.0
    vram_res_mb = 0.0
    if torch.cuda.is_available():
        vram_alloc_mb = round(torch.cuda.memory_allocated() / (1024 * 1024), 2)
        vram_res_mb = round(torch.cuda.memory_reserved() / (1024 * 1024), 2)

    total_bytes = tmp_bytes + exp_bytes + mocap_bytes
    total_count = tmp_count + exp_count + mocap_count
    return {
        "tmp_size_mb": round(tmp_bytes / (1024 * 1024), 2),
        "tmp_files_count": tmp_count,
        "exports_size_mb": round(exp_bytes / (1024 * 1024), 2),
        "exports_files_count": exp_count,
        "mocap_size_mb": round(mocap_bytes / (1024 * 1024), 2),
        "mocap_files_count": mocap_count,
        "total_disk_mb": round(total_bytes / (1024 * 1024), 2),
        "total_files_count": total_count,
        "vram_allocated_mb": vram_alloc_mb,
        "vram_reserved_mb": vram_res_mb,
    }


def purge_system_cache(scope: str = "all", max_age_sec: int = 0) -> Dict[str, Any]:
    """Purge generated/temporary files (tmp, exports, runtime mocap clips) and/or flush GPU VRAM."""
    tmp_freed_bytes = 0
    exports_freed_bytes = 0
    mocap_freed_bytes = 0
    files_deleted_count = 0

    if scope in ("all", "tmp", "disk"):
        b, c = _purge_dir_contents(TMP_DIR, max_age_sec=max_age_sec)
        tmp_freed_bytes += b
        files_deleted_count += c

    if scope in ("all", "exports"):
        b, c = _purge_dir_contents(EXPORTS_DIR, max_age_sec=max_age_sec)
        exports_freed_bytes += b
        files_deleted_count += c

    if scope == "all":
        b, c = _purge_dir_contents(MOCAP_DIR, max_age_sec=max_age_sec, file_filter=_is_mocap_runtime_file)
        mocap_freed_bytes += b
        files_deleted_count += c

    os.makedirs(TMP_DIR, exist_ok=True)
    os.makedirs(os.path.join(TMP_DIR, "_progress"), exist_ok=True)
    os.makedirs(EXPORTS_DIR, exist_ok=True)

    vram_freed_mb = 0.0
    if scope in ("all", "vram") and torch.cuda.is_available():
        mem_before = torch.cuda.memory_allocated()
        gc.collect()
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()
        mem_after = torch.cuda.memory_allocated()
        vram_freed_mb = round(max(0.0, (mem_before - mem_after) / (1024 * 1024)), 2)

    freed_disk_bytes = tmp_freed_bytes + exports_freed_bytes + mocap_freed_bytes
    status = get_cache_status()
    return {
        "status": "ok",
        "scope": scope,
        "disk_freed_mb": round(freed_disk_bytes / (1024 * 1024), 2),
        "tmp_freed_mb": round(tmp_freed_bytes / (1024 * 1024), 2),
        "exports_freed_mb": round(exports_freed_bytes / (1024 * 1024), 2),
        "mocap_freed_mb": round(mocap_freed_bytes / (1024 * 1024), 2),
        "files_deleted_count": files_deleted_count,
        "vram_freed_mb": vram_freed_mb,
        "cache_status": status,
    }


def _cleanup_old_tmp_files(max_age_sec: int = 3600):
    """Remove temporary files older than max_age_sec from TMP_DIR without touching user exports."""
    purge_system_cache(scope="tmp", max_age_sec=max_age_sec)

def pack_state(shape_slat, tex_slat, res):
    state_data = {
        'shape_slat_feats': shape_slat.feats.cpu().numpy(),
        'tex_slat_feats': tex_slat.feats.cpu().numpy(),
        'coords': shape_slat.coords.cpu().numpy(),
        'res': res,
    }
    import random
    state_path = os.path.join(TMP_DIR, f"state_{int(time.time()*1000)}_{random.randint(0,9999):04d}.npz")
    np.savez_compressed(state_path, **state_data)
    return state_path

def unpack_state(state_path):
    data = np.load(state_path)
    shape_slat = SparseTensor(
        feats=torch.from_numpy(data['shape_slat_feats']).cuda(),
        coords=torch.from_numpy(data['coords']).cuda(),
    )
    tex_slat = shape_slat.replace(torch.from_numpy(data['tex_slat_feats']).cuda())
    return shape_slat, tex_slat, int(data['res'])

# ============================================================================
# Progress Tracking (file-based, cross-process safe for @spaces.GPU)
# ============================================================================

from fastapi.responses import JSONResponse
from fastapi import Request

PROGRESS_DIR = os.path.join(TMP_DIR, '_progress')
os.makedirs(PROGRESS_DIR, exist_ok=True)

_thread_local = threading.local()

def _progress_file(session_id: str) -> str:
    """Return path to a session's progress JSON file."""
    return os.path.join(PROGRESS_DIR, f"{session_id}.json")

def _reset_progress(session_id: str):
    _thread_local.active_session = session_id
    _write_progress_file(session_id, {"stage": "Inizializzazione...", "step": 0, "total": 0, "done": False})

def _update_progress(stage: str, step: int, total: int):
    session_id = getattr(_thread_local, 'active_session', '')
    if session_id:
        _write_progress_file(session_id, {"stage": stage, "step": step, "total": total, "done": False})

def _finish_progress():
    session_id = getattr(_thread_local, 'active_session', '')
    if session_id:
        _write_progress_file(session_id, {"done": True})

def _write_progress_file(session_id: str, data: dict):
    """Atomically write progress JSON to a file (cross-process safe)."""
    path = _progress_file(session_id)
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, 'w') as f:
            json.dump(data, f)
        os.replace(tmp_path, path)  # atomic on POSIX
    except Exception:
        pass

# Monkey-patch tqdm to intercept progress
import tqdm as _tqdm_module

_original_tqdm = _tqdm_module.tqdm

class _TqdmProgressInterceptor(_original_tqdm):
    """Wraps tqdm to push progress updates to SSE."""
    def __init__(self, *args, **kwargs):
        self._stage_desc = kwargs.get('desc', 'Elaborazione...')
        super().__init__(*args, **kwargs)
    
    def set_description(self, desc=None, refresh=True):
        self._stage_desc = desc or 'Elaborazione...'
        super().set_description(desc, refresh)
    
    def update(self, n=1):
        super().update(n)
        _update_progress(self._stage_desc, self.n, self.total or 0)

# Patch tqdm globally
_tqdm_module.tqdm = _TqdmProgressInterceptor
# Also patch the direct import in the sampler module and render_utils
import pixal3d.pipelines.samplers.flow_euler as _fe_module
_fe_module.tqdm = _TqdmProgressInterceptor
import pixal3d.utils.render_utils as _ru_module
_ru_module.tqdm = _TqdmProgressInterceptor
import o_voxel.postprocess as _ovp_module
_ovp_module.tqdm = _TqdmProgressInterceptor

# ============================================================================
# API Implementation
# ============================================================================

app = Server()

@app.get("/")
async def homepage():
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())

@app.get("/app_config")
async def get_config():
    """Return server configuration and pipeline readiness for frontend."""
    return JSONResponse({
        "low_vram": LOW_VRAM,
        "models_ready": pipeline is not None,
        "models_initializing": models_initializing,
        "models_error": models_error,
        "blender_available": find_blender_executable() is not None,
    })

def _resolve_glb_input(glb_ref: str) -> str:
    raw = urllib.parse.unquote((glb_ref or "").strip().split("?", 1)[0])
    if "file=" in raw:
        raw = raw.split("file=", 1)[1]
    elif raw.startswith(("http://", "https://")):
        raw = urllib.parse.urlparse(raw).path

    app_root = os.path.dirname(os.path.abspath(__file__))
    allowed_roots = (
        os.path.realpath(TMP_DIR),
        os.path.realpath(EXPORTS_DIR),
        os.path.realpath(os.path.join(app_root, "assets")),
        os.path.realpath(os.path.join(app_root, "tests", "fixtures")),
    )
    candidates = []
    if raw:
        candidates.append(os.path.realpath(raw))
        candidates.append(os.path.realpath(os.path.join(app_root, raw.lstrip("/"))))
        base = os.path.basename(raw)
        if base:
            candidates.append(os.path.realpath(os.path.join(TMP_DIR, base)))
            candidates.append(os.path.realpath(os.path.join(EXPORTS_DIR, base)))
            candidates.append(os.path.realpath(os.path.join(app_root, "tests", "fixtures", base)))

    for cand in candidates:
        if any(cand.startswith(root + os.sep) for root in allowed_roots):
            if os.path.isfile(cand) and cand.lower().endswith(".glb"):
                return cand
    raise FileNotFoundError(f"File GLB non trovato nella cartella di lavoro: {glb_ref}")

@app.post("/api/text_to_image")
async def api_text_to_image(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    prompt = (payload.get("prompt") or "").strip()
    character_tpose = bool(payload.get("character_tpose", True))
    seed = int(payload.get("seed", 42))
    if not prompt:
        return JSONResponse({"error": "Inserisci una descrizione testuale."}, status_code=400)

    filename = f"t2i_{uuid.uuid4().hex[:10]}.png"
    out_path = os.path.abspath(os.path.join(TMP_DIR, filename))
    try:
        await asyncio.to_thread(
            generate_image_from_text,
            prompt=prompt,
            output_path=out_path,
            character_tpose=character_tpose,
            seed=seed,
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)

    return JSONResponse({
        "image_url": f"/tmp/{filename}",
        "file_path": out_path,
    })

@app.post("/api/clean_cache")
async def api_clean_cache(request: Request):
    """Purge temporary disk files and flush GPU VRAM."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    scope = body.get("scope", "all")
    res = await asyncio.to_thread(purge_system_cache, scope=scope)
    return JSONResponse(res)

@app.get("/api/cache_status")
async def api_cache_status():
    """Report temporary disk cache usage and GPU VRAM stats."""
    status = await asyncio.to_thread(get_cache_status)
    return JSONResponse(status)

@app.post("/api/rig_animate_export")
async def api_rig_animate_export(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    glb_ref = payload.get("glb_path") or ""
    force_humanoid = payload.get("force_humanoid", None)
    rig_type = payload.get("rig_type")
    if not rig_type:
        if force_humanoid is True:
            rig_type = "humanoid"
        elif force_humanoid is False:
            rig_type = "prop"
        else:
            rig_type = "auto"

    animation = payload.get("animation", "walk")
    anim_params = payload.get("anim_params", None)
    joints_graph = payload.get("joints_graph", None)
    template_type = payload.get("template_type", None)
    joints_origin = payload.get("joints_origin", None)
    stop_on_editor_required = bool(payload.get("stop_on_editor_required", False))
    use_procedural_fallback = bool(payload.get("use_procedural_fallback", False))

    try:
        input_glb = _resolve_glb_input(glb_ref)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    job_prefix = f"falco3dgen_{rig_type}_{animation}_{uuid.uuid4().hex[:8]}"
    work_dir = os.path.join(TMP_DIR, f"rig_{uuid.uuid4().hex[:8]}")
    try:
        res = await asyncio.to_thread(
            run_rig_and_animate,
            input_glb=input_glb,
            output_dir=work_dir,
            exports_dir=EXPORTS_DIR,
            prefix=job_prefix,
            rig_type=rig_type,
            animation=animation,
            force_humanoid=force_humanoid if "rig_type" not in payload else None,
            anim_params=anim_params,
            joints_graph=joints_graph,
            template_type=template_type,
            joints_origin=joints_origin,
            stop_on_editor_required=stop_on_editor_required,
            use_procedural_fallback=use_procedural_fallback,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    manifest_data = res.get("manifest_data", {})
    if res.get("requires_skeleton_editor"):
        return JSONResponse({
            "requires_skeleton_editor": True,
            "animated_glb_url": None,
            "unity_fbx_url": None,
            "blender_blend_url": None,
            "manifest_url": None,
            "manifest": manifest_data,
            "morphology_detection": manifest_data.get("morphology_detection", {}),
            "rig_type": rig_type,
            "resolved_rig_type": res.get("resolved_rig_type", "generic"),
            "suggested_template": res.get("suggested_template", "quadruped"),
            "joints_origin": res.get("joints_origin", "auto"),
            "confidence": res.get("confidence", 0.0),
            "quality_gate_passed": res.get("quality_gate_passed", False),
            "fallback_reason": res.get("fallback_reason"),
            "joints_graph": res.get("joints_graph"),
        })

    return JSONResponse({
        "requires_skeleton_editor": False,
        "animated_glb_url": f"/exports/{os.path.basename(res['animated_glb'])}",
        "unity_fbx_url": f"/exports/{os.path.basename(res['unity_fbx'])}",
        "blender_blend_url": f"/exports/{os.path.basename(res['blender_blend'])}",
        "manifest_url": f"/exports/{os.path.basename(res['manifest'])}",
        "manifest": manifest_data,
        "morphology_detection": manifest_data.get("morphology_detection", {}),
        "rig_type": rig_type,
        "resolved_rig_type": manifest_data.get("resolved_rig_type", rig_type),
        "template_type": manifest_data.get("template_type"),
        "joints_origin": manifest_data.get("joints_origin", "auto"),
        "confidence": manifest_data.get("confidence", 1.0),
        "quality_gate_passed": manifest_data.get("quality_gate_passed", True),
        "fallback_reason": manifest_data.get("fallback_reason"),
        "joints_graph": res.get("joints_graph"),
    })

@app.post("/api/rebake_animation")
async def api_rebake_animation(request: Request):
    """Re-bake animation on an existing rigged GLB or mesh using mocap/biomechanical engine."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    glb_ref = payload.get("glb_path") or ""
    animation = payload.get("animation", "walk")
    anim_params = payload.get("anim_params", {})
    force_humanoid = payload.get("force_humanoid", None)
    rig_type = payload.get("rig_type")
    if not rig_type:
        rig_type = "prop" if force_humanoid is False else "humanoid"
    template_type = payload.get("template_type")
    use_procedural_fallback = bool(payload.get("use_procedural_fallback", False))

    try:
        input_glb = _resolve_glb_input(glb_ref)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    job_prefix = f"falco3dgen_{rig_type}_{animation}_{uuid.uuid4().hex[:8]}"
    work_dir = os.path.join(TMP_DIR, f"rebake_{uuid.uuid4().hex[:8]}")
    try:
        res = await asyncio.to_thread(
            run_rig_and_animate,
            input_glb=input_glb,
            output_dir=work_dir,
            exports_dir=EXPORTS_DIR,
            prefix=job_prefix,
            rig_type=rig_type,
            animation=animation,
            force_humanoid=force_humanoid if "rig_type" not in payload else None,
            anim_params=anim_params,
            template_type=template_type,
            use_procedural_fallback=use_procedural_fallback,
            rebake_only=True,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    manifest_data = res.get("manifest_data", {})
    return JSONResponse({
        "animated_glb_url": f"/exports/{os.path.basename(res['animated_glb'])}",
        "unity_fbx_url": f"/exports/{os.path.basename(res['unity_fbx'])}",
        "blender_blend_url": f"/exports/{os.path.basename(res['blender_blend'])}",
        "manifest_url": f"/exports/{os.path.basename(res['manifest'])}",
        "manifest": manifest_data,
        "resolved_rig_type": manifest_data.get("resolved_rig_type", rig_type),
    })


@app.post("/api/skeleton/propose")
async def api_skeleton_propose(request: Request):
    """Analyze a GLB mesh and propose a fitted skeleton template (humanoid or 5 non-humanoid templates)."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    glb_ref = payload.get("glb_path") or ""
    template_type = payload.get("template_type", "auto")
    try:
        input_glb = _resolve_glb_input(glb_ref)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    try:
        res = await asyncio.to_thread(propose_skeleton_for_mesh, input_glb, template_type=template_type)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    return JSONResponse({
        "status": "ok",
        **res,
        "history": {"undo": [], "redo": []},
    })


@app.post("/api/skeleton/edit")
async def api_skeleton_edit(request: Request):
    """Apply structural/positional skeleton edits with integrity validation, Mecanim guard and Undo/Redo."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    graph_dict = payload.get("joints_graph")
    action = (payload.get("action") or "").strip()
    params = payload.get("params") or {}
    history = payload.get("history") or {}
    if not isinstance(graph_dict, dict):
        return JSONResponse({"error": "Oggetto joints_graph mancante o non valido."}, status_code=400)

    try:
        graph = SkeletonGraph.from_dict(graph_dict, default_rig_type=graph_dict.get("rig_type", "generic"))
        graph._undo_stack = list(history.get("undo", []))[-24:]
        graph._redo_stack = list(history.get("redo", []))[-24:]
        before_rig = graph.rig_type

        if action == "move_joint":
            new_pos = list(params["new_pos"])
            if params.get("clamp_to_mesh") and payload.get("glb_path"):
                input_glb = _resolve_glb_input(payload["glb_path"])
                c_res = await asyncio.to_thread(
                    clamp_viewer_point_to_mesh,
                    input_glb,
                    new_pos,
                    params.get("normal"),
                    params.get("coordinate_space", "blender_z_up"),
                    float(params.get("inward_depth_frac", 0.04)),
                )
                new_pos = c_res["clamped_point_zup"]
            graph.move_joint(
                bone_name=params["bone_name"],
                new_pos=new_pos,
                target=params.get("target", "head"),
                symmetry=bool(params.get("symmetry", False)),
                sync_connected=bool(params.get("sync_connected", True)),
            )
        elif action == "add_child_bone":
            graph.add_child_bone(
                parent_name=params["parent_name"],
                name=params.get("name", ""),
                tail_pos=params.get("tail_pos"),
                head_pos=params.get("head_pos"),
                role=params.get("role", "appendage"),
                side=params.get("side"),
                connect=bool(params.get("connect", True)),
            )
        elif action == "subdivide_bone":
            graph.subdivide_bone(
                bone_name=params["bone_name"],
                new_mid_name=params.get("new_mid_name"),
                ratio=float(params.get("ratio", 0.5)),
            )
        elif action == "add_chain":
            graph.add_chain(
                parent_name=params["parent_name"],
                chain_prefix=params.get("chain_prefix", "Chain"),
                num_segments=int(params.get("num_segments", 3)),
                direction=tuple(params.get("direction", (0.0, 1.0, -0.15))),
                total_length=float(params.get("total_length", 0.45)),
                role=params.get("role", "tail"),
                side=params.get("side"),
            )
        elif action == "remove_bone":
            graph.remove_bone(
                bone_name=params["bone_name"],
                mode=params.get("mode", "single_reparent"),
            )
        elif action == "rename_bone":
            graph.rename_bone(
                old_name=params["old_name"],
                new_name=params["new_name"],
            )
        elif action == "reparent_bone":
            graph.reparent_bone(
                bone_name=params["bone_name"],
                new_parent_name=params.get("new_parent_name"),
            )
        elif action == "undo":
            graph.undo()
        elif action == "redo":
            graph.redo()
        elif action == "validate":
            pass
        else:
            return JSONResponse({"error": f"Azione di modifica scheletro non riconosciuta: '{action}'."}, status_code=400)

        mesh_for_val = None
        if params.get("validate_sdf") and payload.get("glb_path"):
            from pixal3d.rigging.skeleton_templates import _load_mesh_in_blender_zup
            input_glb = _resolve_glb_input(payload["glb_path"])
            mesh_for_val, _, _ = await asyncio.to_thread(_load_mesh_in_blender_zup, input_glb)

        validation = graph.validate(mesh=mesh_for_val)
    except (KeyError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    return JSONResponse({
        "status": "ok",
        "joints_graph": graph.to_dict(),
        "validation": validation,
        "downgraded_to_generic": before_rig == "humanoid" and graph.rig_type == "generic",
        "fallback_reason": graph.fallback_reason,
        "can_undo": graph.can_undo(),
        "can_redo": graph.can_redo(),
        "history": {
            "undo": graph._undo_stack[-24:],
            "redo": graph._redo_stack[-24:],
        },
    })


@app.post("/api/skeleton/clamp_point")
async def api_skeleton_clamp_point(request: Request):
    """Push a surface click point from <model-viewer> inward using mesh normal + SDFClamper."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    glb_ref = payload.get("glb_path") or ""
    point = payload.get("point")
    if not isinstance(point, list) or len(point) != 3:
        return JSONResponse({"error": "Atteso punto [x, y, z]."}, status_code=400)

    normal = payload.get("normal")
    coordinate_space = payload.get("coordinate_space", "gltf_yup")
    inward_depth_frac = float(payload.get("inward_depth_frac", 0.06))

    try:
        input_glb = _resolve_glb_input(glb_ref)
        res = await asyncio.to_thread(
            clamp_viewer_point_to_mesh,
            input_glb,
            point,
            normal,
            coordinate_space,
            inward_depth_frac,
        )
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    return JSONResponse({"status": "ok", **res})


@app.post("/api/upload_glb")
async def api_upload_glb(file: UploadFile = File(...)):
    """Upload a local .glb file into TMP_DIR so standalone Skeleton & Animation Studio can rig/animate it."""
    orig_name = os.path.basename(file.filename or "uploaded_model.glb")
    if not orig_name.lower().endswith(".glb"):
        return JSONResponse({"error": "Solo i file .glb sono supportati."}, status_code=400)

    content = await file.read()
    if len(content) < 20 or len(content) > 150 * 1024 * 1024:
        return JSONResponse({"error": "Dimensione file .glb non valida (max 150 MB)."}, status_code=400)
    if content[:4] != b"glTF":
        return JSONResponse({"error": "Header glTF/GLB non valido."}, status_code=400)

    safe_stem = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in os.path.splitext(orig_name)[0])[:48]
    out_name = f"uploaded_{uuid.uuid4().hex[:8]}_{safe_stem or 'model'}.glb"
    out_path = os.path.abspath(os.path.join(TMP_DIR, out_name))
    with open(out_path, "wb") as f:
        f.write(content)

    return JSONResponse({
        "status": "ok",
        "glb_path": out_path,
        "glb_url": f"/tmp/{out_name}",
        "filename": out_name,
        "size_bytes": len(content),
    })


@app.get("/api/mocap/library")
async def api_mocap_library():
    """Return local mocap BVH catalog and explicit license metadata."""
    data = await asyncio.to_thread(load_mocap_index)
    return JSONResponse(data)

@app.get("/progress")
async def progress_poll(request: Request):
    """Polling endpoint for real-time progress updates during generation."""
    session_id = request.query_params.get("session_id", "")
    path = _progress_file(session_id)
    try:
        with open(path, 'r') as f:
            data = json.load(f)
        return JSONResponse(data)
    except (FileNotFoundError, json.JSONDecodeError):
        return JSONResponse({"stage": "In attesa...", "step": 0, "total": 0, "done": False})

@app.api()
@spaces.GPU(duration=30)
def preprocess(image: FileData) -> FileData:
    init_models()
    img_path = image["path"] if isinstance(image, dict) else str(image)
    img = Image.open(img_path)
    processed = pipeline.preprocess_image(img)
    out_path = os.path.join(TMP_DIR, f"preprocessed_{int(time.time()*1000)}.png")
    processed.save(out_path)
    return FileData(path=out_path)

def _needs_background_matting(pil_img: Image.Image) -> bool:
    """Return True if an input image is not already matted onto a clean near-black studio canvas."""
    arr = np.asarray(pil_img)
    if arr.ndim < 3 or arr.shape[0] < 8 or arr.shape[1] < 8:
        return True
    if arr.shape[2] == 4:
        alpha = arr[:, :, 3]
        if not np.all(alpha == 255):
            return True
    rgb = arr[:, :, :3]
    corners = np.concatenate([
        rgb[:4, :4].reshape(-1, 3),
        rgb[:4, -4:].reshape(-1, 3),
        rgb[-4:, :4].reshape(-1, 3),
        rgb[-4:, -4:].reshape(-1, 3),
    ], axis=0)
    # pipeline.preprocess_image(..., bg_color=(0, 0, 0)) always pads with 0,0,0 corners
    if int(corners.max()) > 12:
        return True
    return False


def _run_3d_generation(
    views_list: List[Dict],
    seed: int,
    resolution: int,
    ss_sampling_steps: int = 12,
    ss_guidance_strength: float = 7.5,
    ss_guidance_rescale: float = 0.7,
    ss_rescale_t: float = 5.0,
    shape_slat_sampling_steps: int = 12,
    shape_slat_guidance_strength: float = 7.5,
    shape_slat_guidance_rescale: float = 0.5,
    shape_slat_rescale_t: float = 3.0,
    tex_slat_sampling_steps: int = 12,
    tex_slat_guidance_strength: float = 1.0,
    tex_slat_guidance_rescale: float = 0.0,
    tex_slat_rescale_t: float = 3.0,
    manual_fov: float = -1.0,
    fov_unit: str = "deg",
    session_id: str = "",
) -> Dict:
    init_models()
    _cleanup_old_tmp_files()
    _reset_progress(session_id)
    _update_progress("Pre-elaborazione e stima fotocamera", 0, 1)

    torch.manual_seed(seed)
    hr_resolution = int(resolution)

    if not views_list:
        raise ValueError("Nessuna immagine di input fornita per la generazione 3D.")

    main_v = views_list[0]
    main_img = main_v["image"]
    if isinstance(main_img, str):
        main_img = Image.open(main_img)

    mesh_list = None
    mesh = None
    try:
        if len(views_list) == 1:
            # Standard single-image pipeline (canonical Pixal3D high-fidelity path)
            pil_img = main_img if isinstance(main_img, Image.Image) else Image.open(main_img)
            if _needs_background_matting(pil_img):
                print("[Preprocess] Auto-matting un-preprocessed single-view input before 3D synthesis...")
                pil_img = pipeline.preprocess_image(pil_img)
            if manual_fov > 0:
                if fov_unit == "rad":
                    camera_angle_x = float(manual_fov)
                    fov_deg = math.degrees(manual_fov)
                else:
                    camera_angle_x = math.radians(manual_fov)
                    fov_deg = float(manual_fov)
                grid_point = torch.tensor([-1.0, 0.0, 0.0])
                distance = distance_from_fov(
                    camera_angle_x, grid_point,
                    torch.tensor([0 - WILD_EXTEND_PIXEL, WILD_IMAGE_RESOLUTION - 1 + WILD_EXTEND_PIXEL]),
                    WILD_MESH_SCALE, WILD_IMAGE_RESOLUTION
                )["distance_from_x"]
                camera_params = {'camera_angle_x': camera_angle_x, 'distance': distance, 'mesh_scale': WILD_MESH_SCALE}
                print(f"[Camera] Using manual FOV: {fov_deg:.2f}° ({camera_angle_x:.4f} rad), distance: {distance:.4f}")
            else:
                camera_params = get_camera_params_wild_moge(
                    pil_img, device="cuda",
                    mesh_scale=WILD_MESH_SCALE, extend_pixel=WILD_EXTEND_PIXEL,
                    image_resolution=WILD_IMAGE_RESOLUTION,
                )
            _update_progress("Pre-elaborazione e stima fotocamera", 1, 1)

            ss_sampler_override = {"steps": ss_sampling_steps, "guidance_strength": ss_guidance_strength,
                                   "guidance_rescale": ss_guidance_rescale, "rescale_t": ss_rescale_t}
            shape_sampler_override = {"steps": shape_slat_sampling_steps, "guidance_strength": shape_slat_guidance_strength,
                                      "guidance_rescale": shape_slat_guidance_rescale, "rescale_t": shape_slat_rescale_t}
            tex_sampler_override = {"steps": tex_slat_sampling_steps, "guidance_strength": tex_slat_guidance_strength,
                                    "guidance_rescale": tex_slat_guidance_rescale, "rescale_t": tex_slat_rescale_t}

            pipeline_type = f"{hr_resolution}_cascade"
            mesh_list, (shape_slat, tex_slat, res) = pipeline.run(
                pil_img,
                camera_params=camera_params,
                seed=seed,
                sparse_structure_sampler_params=ss_sampler_override,
                shape_slat_sampler_params=shape_sampler_override,
                tex_slat_sampler_params=tex_sampler_override,
                preprocess_image=False,
                return_latent=True,
                pipeline_type=pipeline_type,
                max_num_tokens=CASCADE_MAX_NUM_TOKENS,
            )
        else:
            main_rgba = load_rgba_pil(main_img, pipeline)
            main_v["image"] = main_rgba

            if manual_fov > 0:
                if fov_unit == "rad":
                    camera_angle_x = float(manual_fov)
                    fov_deg = math.degrees(manual_fov)
                else:
                    camera_angle_x = math.radians(manual_fov)
                    fov_deg = float(manual_fov)
                grid_point = torch.tensor([-1.0, 0.0, 0.0])
                distance = distance_from_fov(
                    camera_angle_x, grid_point,
                    torch.tensor([0 - WILD_EXTEND_PIXEL, WILD_IMAGE_RESOLUTION - 1 + WILD_EXTEND_PIXEL]),
                    WILD_MESH_SCALE, WILD_IMAGE_RESOLUTION
                )["distance_from_x"]
                camera_params = {'camera_angle_x': camera_angle_x, 'distance': distance, 'mesh_scale': WILD_MESH_SCALE}
                print(f"[Camera] Using manual FOV: {fov_deg:.2f}° ({camera_angle_x:.4f} rad), distance: {distance:.4f}")
            else:
                camera_params = get_camera_params_wild_moge(
                    main_rgba, device="cuda",
                    mesh_scale=WILD_MESH_SCALE, extend_pixel=WILD_EXTEND_PIXEL,
                    image_resolution=WILD_IMAGE_RESOLUTION,
                )

            main_v["camera_angle_x"] = camera_params["camera_angle_x"]
            main_v["distance"] = camera_params["distance"]
            main_v["mesh_scale"] = camera_params["mesh_scale"]

            views_bundle = build_views_bundle(views_list, pipeline)
            _update_progress("Pre-elaborazione e stima fotocamera", 1, 1)

            ss_sampler_override = {"steps": ss_sampling_steps, "guidance_strength": ss_guidance_strength,
                                   "guidance_rescale": ss_guidance_rescale, "rescale_t": ss_rescale_t}
            shape_sampler_override = {"steps": shape_slat_sampling_steps, "guidance_strength": shape_slat_guidance_strength,
                                      "guidance_rescale": shape_slat_guidance_rescale, "rescale_t": shape_slat_rescale_t}
            tex_sampler_override = {"steps": tex_slat_sampling_steps, "guidance_strength": tex_slat_guidance_strength,
                                    "guidance_rescale": tex_slat_guidance_rescale, "rescale_t": tex_slat_rescale_t}

            pipeline_type = f"{hr_resolution}_cascade"
            mesh_list, (shape_slat, tex_slat, res) = pipeline.run_mv(
                views_bundle,
                seed=seed,
                sparse_structure_sampler_params=ss_sampler_override,
                shape_slat_sampler_params=shape_sampler_override,
                tex_slat_sampler_params=tex_sampler_override,
                return_latent=True,
                pipeline_type=pipeline_type,
                max_num_tokens=CASCADE_MAX_NUM_TOKENS,
            )

        mesh = mesh_list[0]
        state_path = pack_state(shape_slat, tex_slat, res)
        del shape_slat, tex_slat
        torch.cuda.empty_cache()

        _update_progress("Rendering anteprime multi-angolo", 0, 1)
        mesh.simplify(16777216)
        cam_dist = camera_params['distance']
        near = max(0.01, cam_dist - 2.0)
        far = cam_dist + 10.0
        if LOW_VRAM:
            for v in envmap.values():
                v.image = v.image.cuda()
                if hasattr(v, '_nvdiffrec_envlight'):
                    del v._nvdiffrec_envlight
        renders = render_utils.render_proj_aligned_video(
            mesh, camera_angle_x=camera_params['camera_angle_x'],
            distance=cam_dist, resolution=1024,
            num_frames=STEPS, envmap=envmap,
            near=near, far=far,
        )
        del mesh, mesh_list
        mesh = None
        mesh_list = None
        _update_progress("Rendering anteprime multi-angolo", 1, 1)

        # Save renders and return paths
        render_files = {}
        for mode_key, frames in renders.items():
            mode_files = []
            for i, frame in enumerate(frames):
                p = os.path.abspath(os.path.join(TMP_DIR, f"render_{mode_key}_{i}_{int(time.time()*1000)}.jpg"))
                Image.fromarray(frame).save(p, quality=85)
                mode_files.append(FileData(path=p))
            render_files[mode_key] = mode_files

        _finish_progress()
        return {
            "render_paths": render_files,
            "state_path": os.path.abspath(state_path),
            "camera_angle_x": camera_params['camera_angle_x'],
            "distance": camera_params['distance'],
        }
    finally:
        if LOW_VRAM:
            if moge_model is not None:
                try:
                    moge_model.cpu()
                except Exception:
                    pass
            if envmap is not None:
                for v in envmap.values():
                    if hasattr(v, '_nvdiffrec_envlight'):
                        try:
                            del v._nvdiffrec_envlight
                        except Exception:
                            pass
                    try:
                        v.image = v.image.cpu()
                    except Exception:
                        pass
        del mesh, mesh_list
        gc.collect()
        torch.cuda.empty_cache()

@app.api()
@spaces.GPU(duration=120)
def generate_3d(
    image: FileData, 
    seed: int, 
    resolution: int,
    ss_guidance_strength: float = 7.5,
    ss_guidance_rescale: float = 0.7,
    ss_sampling_steps: int = 12,
    ss_rescale_t: float = 5.0,
    shape_slat_guidance_strength: float = 7.5,
    shape_slat_guidance_rescale: float = 0.5,
    shape_slat_sampling_steps: int = 12,
    shape_slat_rescale_t: float = 3.0,
    tex_slat_guidance_strength: float = 1.0,
    tex_slat_guidance_rescale: float = 0.0,
    tex_slat_sampling_steps: int = 12,
    tex_slat_rescale_t: float = 3.0,
    manual_fov: float = -1.0,
    fov_unit: str = "deg",
    session_id: str = "",
    extra_images: Optional[List[FileData]] = None,
    views_metadata: Optional[str] = "",
) -> Dict:
    img_path = image["path"] if isinstance(image, dict) else str(image)
    views_list = [{
        "image": img_path,
        "azimuth": 0.0,
        "elevation": 0.0,
        "name": "front"
    }]

    if views_metadata:
        try:
            meta = json.loads(views_metadata)
            frames = meta.get("frames", meta if isinstance(meta, list) else [])
            for fr in frames:
                if fr.get("name") == "front" or fr.get("azimuth", 0.0) == 0.0:
                    continue
                v_path = fr.get("path") or fr.get("file_path") or fr.get("image")
                if v_path and os.path.exists(v_path):
                    views_list.append({
                        "image": v_path,
                        "azimuth": float(fr.get("azimuth", 0.0)),
                        "elevation": float(fr.get("elevation", 0.0)),
                        "name": fr.get("name", f"view_{len(views_list)}")
                    })
        except Exception as e:
            print(f"[Warning] Failed to parse views_metadata: {e}")

    if extra_images and not views_metadata:
        angles = [90.0, 180.0, 270.0]
        names = ["right", "back", "left"]
        for idx, extra_fd in enumerate(extra_images):
            extra_path = extra_fd["path"] if isinstance(extra_fd, dict) else str(extra_fd)
            if extra_path and os.path.exists(extra_path):
                azim = angles[idx] if idx < len(angles) else (idx + 1) * 90.0
                name = names[idx] if idx < len(names) else f"view_{idx+1}"
                views_list.append({
                    "image": extra_path,
                    "azimuth": azim,
                    "elevation": 0.0,
                    "name": name
                })

    return _run_3d_generation(
        views_list=views_list,
        seed=seed,
        resolution=resolution,
        ss_sampling_steps=ss_sampling_steps,
        ss_guidance_strength=ss_guidance_strength,
        ss_guidance_rescale=ss_guidance_rescale,
        ss_rescale_t=ss_rescale_t,
        shape_slat_sampling_steps=shape_slat_sampling_steps,
        shape_slat_guidance_strength=shape_slat_guidance_strength,
        shape_slat_guidance_rescale=shape_slat_guidance_rescale,
        shape_slat_rescale_t=shape_slat_rescale_t,
        tex_slat_sampling_steps=tex_slat_sampling_steps,
        tex_slat_guidance_strength=tex_slat_guidance_strength,
        tex_slat_guidance_rescale=tex_slat_guidance_rescale,
        tex_slat_rescale_t=tex_slat_rescale_t,
        manual_fov=manual_fov,
        fov_unit=fov_unit,
        session_id=session_id,
    )

@app.post("/api/generate_multiview")
async def api_generate_multiview(request: Request):
    """Direct REST endpoint for multi-view 3D generation."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Corpo JSON non valido."}, status_code=400)

    views_in = payload.get("views", [])
    if not views_in:
        return JSONResponse({"error": "È richiesta almeno una vista nella lista 'views'."}, status_code=400)

    views_list = []
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for idx, v in enumerate(views_in):
        img_ref = v.get("image") or v.get("path") or v.get("url") or ""
        if img_ref.startswith("/tmp/"):
            img_ref = os.path.join(TMP_DIR, os.path.basename(img_ref))
        elif img_ref.startswith("/assets/"):
            img_ref = os.path.join(base_dir, img_ref.lstrip("/"))
        elif not os.path.isabs(img_ref):
            candidate = os.path.join(base_dir, img_ref)
            if os.path.exists(candidate):
                img_ref = candidate
        if not os.path.exists(img_ref):
            return JSONResponse({"error": f"File immagine non trovato: {img_ref}"}, status_code=400)
        
        views_list.append({
            "image": img_ref,
            "azimuth": float(v.get("azimuth", 0.0 if idx == 0 else 90.0 * idx)),
            "elevation": float(v.get("elevation", 0.0)),
            "name": v.get("name", f"view_{idx}")
        })

    seed = int(payload.get("seed", 42))
    resolution = int(payload.get("resolution", 1024))
    manual_fov = float(payload.get("manual_fov", -1.0))
    fov_unit = payload.get("fov_unit", "deg")
    session_id = payload.get("session_id", uuid.uuid4().hex[:8])

    try:
        res = await asyncio.to_thread(
            _run_3d_generation,
            views_list=views_list,
            seed=seed,
            resolution=resolution,
            ss_sampling_steps=int(payload.get("ss_sampling_steps", 12)),
            ss_guidance_strength=float(payload.get("ss_guidance_strength", 7.5)),
            shape_slat_sampling_steps=int(payload.get("shape_slat_sampling_steps", 12)),
            shape_slat_guidance_strength=float(payload.get("shape_slat_guidance_strength", 7.5)),
            manual_fov=manual_fov,
            fov_unit=fov_unit,
            session_id=session_id,
        )
        render_urls = {}
        for mode, fds in res.get("render_paths", {}).items():
            render_urls[mode] = [f"/tmp/{os.path.basename(fd['path'] if isinstance(fd, dict) else fd.path)}" for fd in fds]

        return JSONResponse({
            "render_urls": render_urls,
            "state_path": res.get("state_path"),
            "camera_angle_x": res.get("camera_angle_x"),
            "distance": res.get("distance"),
            "session_id": session_id,
        })
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(exc)}, status_code=500)

@app.api()
@spaces.GPU(duration=240)
def extract_glb_api(state_path: str, decimation_target: int, texture_size: int, session_id: str = "") -> FileData:
    init_models()
    _reset_progress(session_id)
    _update_progress("Decodifica rappresentazione latente 3D", 0, 1)

    mesh = None
    try:
        shape_slat, tex_slat, res = unpack_state(state_path)
        mesh = pipeline.decode_latent(shape_slat, tex_slat, res)[0]
        del shape_slat, tex_slat
        torch.cuda.empty_cache()
        _update_progress("Decodifica rappresentazione latente 3D", 1, 1)

        try:
            glb = o_voxel.postprocess.to_glb(
                vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs,
                coords=mesh.coords, attr_layout=pipeline.pbr_attr_layout,
                grid_size=res, aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
                decimation_target=decimation_target, texture_size=texture_size,
                remesh=True, remesh_band=1, remesh_project=0, use_tqdm=True,
            )
        except RuntimeError as exc:
            if "out of memory" in str(exc).lower() and texture_size > 2048:
                print(f"[Extract] CUDA OOM at texture_size={texture_size}, retrying with 2048...")
                gc.collect()
                torch.cuda.empty_cache()
                glb = o_voxel.postprocess.to_glb(
                    vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs,
                    coords=mesh.coords, attr_layout=pipeline.pbr_attr_layout,
                    grid_size=res, aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
                    decimation_target=decimation_target, texture_size=2048,
                    remesh=True, remesh_band=1, remesh_project=0, use_tqdm=True,
                )
            else:
                raise
        del mesh
        mesh = None
        rot = np.array([
            [-1,  0,  0,  0],
            [ 0,  0, -1,  0],
            [ 0, -1,  0,  0],
            [ 0,  0,  0,  1],
        ], dtype=np.float64)
        glb.apply_transform(rot)

        out_glb = os.path.join(TMP_DIR, f"result_{int(time.time()*1000)}.glb")
        # Export lossless PNG PBR textures inside GLB so Web preview, Blender and Unity keep identical full quality
        glb.export(out_glb, extension_webp=False)
        _finish_progress()
        return FileData(path=out_glb)
    finally:
        del mesh
        gc.collect()
        torch.cuda.empty_cache()

@app.get("/api/models")
async def api_list_models():
    """List 3D models available in exports/ and tmp/ for gallery carousel."""
    models = []
    seen = set()
    
    # Check exports/
    if os.path.exists(EXPORTS_DIR):
        for fname in sorted(os.listdir(EXPORTS_DIR), reverse=True):
            if fname.lower().endswith((".glb", ".gltf")):
                fpath = os.path.join(EXPORTS_DIR, fname)
                try:
                    st = os.stat(fpath)
                    models.append({
                        "id": fname,
                        "name": fname,
                        "url": f"/exports/{fname}",
                        "size_bytes": st.st_size,
                        "modified": st.st_mtime,
                        "source": "exports"
                    })
                    seen.add(fname)
                except OSError:
                    pass
                
    # Check tmp/ for result_*.glb
    if os.path.exists(TMP_DIR):
        for fname in sorted(os.listdir(TMP_DIR), reverse=True):
            if fname.lower().startswith(("result_", "uploaded_")) and fname.lower().endswith(".glb") and fname not in seen:
                fpath = os.path.join(TMP_DIR, fname)
                try:
                    st = os.stat(fpath)
                    models.append({
                        "id": fname,
                        "name": fname,
                        "url": f"/tmp/{fname}",
                        "size_bytes": st.st_size,
                        "modified": st.st_mtime,
                        "source": "tmp"
                    })
                    seen.add(fname)
                    if len(models) >= 30:
                        break
                except OSError:
                    pass

    return JSONResponse({"models": models, "count": len(models)})


@app.get("/api/samples")
async def api_list_samples():
    """List optional 2D reference samples and multi-view example presence on disk."""
    img_dir = os.path.join(ASSETS_DIR, "images")
    samples = []
    if os.path.isdir(img_dir):
        for fname in sorted(os.listdir(img_dir)):
            if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                samples.append(f"assets/images/{fname}")

    mv_dir = os.path.join(ASSETS_DIR, "mv_images", "example")
    mv_required = (
        "view00_azim000.png",
        "view01_azim090.png",
        "view02_azim180.png",
        "view03_azim270.png",
    )
    has_mv_example = os.path.isdir(mv_dir) and all(
        os.path.isfile(os.path.join(mv_dir, name)) for name in mv_required
    )
    return JSONResponse({"samples": samples, "has_mv_example": has_mv_example})


# Mount assets, tmp, and exports for direct access
app.mount("/assets", StaticFiles(directory="assets"), name="assets")
app.mount("/tmp", StaticFiles(directory=TMP_DIR), name="tmp")
app.mount("/exports", StaticFiles(directory=EXPORTS_DIR), name="exports")

if __name__ == "__main__":
    import sys
    import importlib.util
    parser = argparse.ArgumentParser(description="Falco3DGen Demo Server")
    parser.add_argument("--low_vram", action="store_true",
                        help="Enable low-VRAM mode: models lazy-load to GPU per stage.")
    parser.add_argument("--bg_init", action="store_true",
                        help="Initialize/download models in a background thread so UI starts immediately.")
    parser.add_argument("--host", type=str, default=os.environ.get("GRADIO_SERVER_NAME", "0.0.0.0"),
                        help="Server bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("GRADIO_SERVER_PORT", "7860")),
                        help="Server bind port (default: 7860)")
    parser.add_argument("--share", action="store_true",
                        help="Enable Gradio public share link.")
    args, remaining = parser.parse_known_args()
    if args.low_vram:
        LOW_VRAM = True

    # Install utils3d only if missing
    if importlib.util.find_spec("utils3d") is None:
        subprocess.run([
            sys.executable, "-m", "pip", "install", "--no-deps",
            "https://github.com/LDYang694/Storages/releases/download/20260430/utils3d-0.0.2-py3-none-any.whl"
        ], check=True)
    
    bg_init = args.bg_init or os.environ.get("BG_INIT", "0") == "1"
    if bg_init:
        threading.Thread(target=_init_models_safe, daemon=True).start()
    else:
        init_models()
    
    app.launch(server_name=args.host, server_port=args.port, show_error=True, share=args.share, allowed_paths=[TMP_DIR, EXPORTS_DIR])