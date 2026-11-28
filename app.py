import os
import gc
import ctypes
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
import pathlib
import uuid
import urllib.parse
from datetime import datetime
from typing import *
from PIL import Image

import threading

from falco3dgen.utils.gpu_semaphore import GpuBusyError, GpuExecutionGate

# Lock for model initialization and bounded GPU execution semaphore (shared across Gradio & FastAPI)
init_lock = threading.Lock()
_gpu_lock = GpuExecutionGate(max_concurrent=1)

try:
    _LIBC = ctypes.CDLL("libc.so.6")
except Exception:
    _LIBC = None


def _release_host_ram() -> None:
    """Force Python GC, trim freed glibc heap pages back to Linux, and release cached CUDA blocks."""
    gc.collect()
    if _LIBC is not None:
        try:
            _LIBC.malloc_trim(0)
        except Exception:
            pass
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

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
import gradio as gr
from gradio.data_classes import FileData
from fastapi import File, Form, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from falco3dgen.modules.sparse import SparseTensor
from falco3dgen.pipelines import (
    Falco3DGenImageTo3DPipeline as Pixal3DImageTo3DPipeline,
    Falco3DGenMVImageTo3DPipeline as Pixal3DMVImageTo3DPipeline,
)
from falco3dgen.pipelines.samplers import (
    FlowEulerGuidanceIntervalSampler,
)
from falco3dgen.renderers import EnvMap
from falco3dgen.utils import render_utils
from falco3dgen.utils.multiview_synthesizer import synthesize_multiview_zero123plus
from falco3dgen.utils.rig_and_animate import find_blender_executable, run_rig_and_animate, sanitize_model_name
from falco3dgen.utils.text_to_image import generate_image_from_text
from falco3dgen.utils.aaa_pbr_baker import (
    BakerRemeshError,
    BakerUVError,
    QualityGateError,
    get_active_fault_injection,
    is_cuda_oom_error,
    validate_extracted_glb,
)
from falco3dgen.utils.tmp_storage_gc import (
    ActivePathRegistry,
    DEFAULT_TMP_GC_INTERVAL_SEC,
    DEFAULT_TMP_MAX_AGE_SEC,
    DEFAULT_TMP_MAX_MB,
    DEFAULT_TMP_PROTECT_RECENT_SEC,
    enforce_tmp_retention,
    start_background_tmp_gc,
)
_active_tmp_paths = ActivePathRegistry()
_tmp_gc_lock = threading.Lock()
from falco3dgen.rigging import (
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

# Detect physical GPU VRAM to keep AAA texture NAF 1024 & envmaps on GPU on >=12GB GPUs (e.g. RTX 5070 Ti 16GB)
_GPU_VRAM_GB = (
    torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    if torch.cuda.is_available()
    else 0.0
)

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
        # Full 1024 NAF on >=12 GB GPUs (executed in bf16 + immediate CPU offload in LOW_VRAM=1); cap to 512 only <12 GB
        "naf_target_size": 1024 if (_GPU_VRAM_GB >= 12.0 or os.environ.get("LOW_VRAM", "1").strip().lower() in ("0", "false", "no")) else 512,
    },
}

# ============================================================================
# Model Loading
# ============================================================================

def build_image_cond_model(config: dict):
    from falco3dgen.trainers.flow_matching.mixins.image_conditioned_proj import DinoV3ProjFeatureExtractor
    model = DinoV3ProjFeatureExtractor(**config)
    model.eval()
    return model

def build_mv_image_cond_model(config: dict):
    from falco3dgen.trainers.flow_matching.mixins.image_conditioned_proj import DinoV3ProjMultiViewFeatureExtractor
    cfg = dict(config)
    cfg.setdefault("multiview_fusion", "average")
    model = DinoV3ProjMultiViewFeatureExtractor(**cfg)
    model.eval()
    return model

def load_moge_model(device="cuda", model_name=MOGE_MODEL_NAME):
    from moge.model.v2 import MoGeModel
    moge_model = MoGeModel.from_pretrained(model_name).to(device)
    moge_model.eval()
    return moge_model

# Global instances (lazy loaded or loaded at start)
pipeline = None
mv_pipeline = None
moge_model = None
envmap = None
models_initializing = False
models_error = None
LOW_VRAM = os.environ.get("LOW_VRAM", "1").strip().lower() not in ("0", "false", "no")
_samplers_euler = None
mv_init_lock = threading.Lock()


def _init_sampler_variants():
    global _samplers_euler
    if _samplers_euler is not None:
        return
    if pipeline is None:
        return
    ss_smin = getattr(pipeline.sparse_structure_sampler, "sigma_min", 1e-5)
    sh_smin = getattr(pipeline.shape_slat_sampler, "sigma_min", 1e-5)
    tx_smin = getattr(pipeline.tex_slat_sampler, "sigma_min", 1e-5)
    _samplers_euler = (
        FlowEulerGuidanceIntervalSampler(sigma_min=ss_smin),
        FlowEulerGuidanceIntervalSampler(sigma_min=sh_smin),
        FlowEulerGuidanceIntervalSampler(sigma_min=tx_smin),
    )


def _apply_solver_mode(
    target_pipe,
    solver_mode: str,
    ss_steps: int,
    shape_steps: int,
    tex_steps: int,
) -> Tuple[int, int, int]:
    """Configure 1st-order Euler Flow Matching ODE solver and step budget tiers."""
    _init_sampler_variants()
    raw_mode = (solver_mode or "euler_aaa").strip().lower()
    if raw_mode in ("ab2", "ab2_fast"):
        mode = "euler_aaa" if raw_mode == "ab2" else "euler"
        print(f"[Sampler] Legacy solver_mode='{raw_mode}' redirected to '{mode}' (Euler stays on-manifold with rescale_t).")
    else:
        mode = raw_mode

    if _samplers_euler is not None:
        target_pipe.sparse_structure_sampler = _samplers_euler[0]
        target_pipe.shape_slat_sampler = _samplers_euler[1]
        target_pipe.tex_slat_sampler = _samplers_euler[2]

    if mode == "euler_ultra":
        return max(int(ss_steps), 24), max(int(shape_steps), 24), max(int(tex_steps), 24)
    if mode == "euler_aaa":
        return max(int(ss_steps), 18), max(int(shape_steps), 18), max(int(tex_steps), 18)
    return int(ss_steps), int(shape_steps), int(tex_steps)


def _get_or_create_mv_pipeline() -> Pixal3DMVImageTo3DPipeline:
    """
    Create `Falco3DGenMVImageTo3DPipeline` loading the official multi-view flow denoisers
    from `pipeline_mv.json` (`*_mv`) while sharing the 3 VAE decoders and DINOv3/NAF backbones
    with `pipeline` (`LOW_VRAM=1` uses DiskOffloadedModel proxies with 0 MB extra idle VRAM).
    """
    global mv_pipeline
    if mv_pipeline is not None:
        return mv_pipeline
    with mv_init_lock:
        if mv_pipeline is not None:
            return mv_pipeline
        init_models()
        from huggingface_hub import hf_hub_download
        import falco3dgen.models as falco_models

        model_path = "TencentARC/Pixal3D"
        mv_models = dict(pipeline.models)
        mv_args = dict(getattr(pipeline, "_pretrained_args", {}) or {})
        mv_flow_keys = (
            "sparse_structure_flow_model",
            "shape_slat_flow_model_512",
            "shape_slat_flow_model_1024",
            "tex_slat_flow_model_1024",
        )
        try:
            cfg_file = hf_hub_download(model_path, "pipeline_mv.json")
            with open(cfg_file, "r", encoding="utf-8") as cf:
                loaded_args = json.load(cf).get("args", {})
            if loaded_args:
                mv_args = loaded_args
            ckpt_map = mv_args.get("models", {})
            for k in mv_flow_keys:
                ckpt_rel = ckpt_map.get(k)
                if ckpt_rel:
                    print(f"[Pipeline-MV] Loading official MV denoiser '{k}' -> {ckpt_rel}")
                    mv_models[k] = falco_models.from_pretrained(f"{model_path}/{ckpt_rel}")
        except Exception as exc:
            print(f"[Pipeline-MV] Warning: failed loading dedicated *_mv flow weights ({exc}); using single-view weights.")

        mv_pipe = Pixal3DMVImageTo3DPipeline()
        mv_pipe.models = mv_models
        for m in mv_pipe.models.values():
            m.eval()
        mv_pipe.sparse_structure_sampler = pipeline.sparse_structure_sampler
        mv_pipe.shape_slat_sampler = pipeline.shape_slat_sampler
        mv_pipe.tex_slat_sampler = pipeline.tex_slat_sampler
        mv_pipe.sparse_structure_sampler_params = mv_args.get("sparse_structure_sampler", {}).get("params", pipeline.sparse_structure_sampler_params)
        mv_pipe.shape_slat_sampler_params = mv_args.get("shape_slat_sampler", {}).get("params", pipeline.shape_slat_sampler_params)
        mv_pipe.tex_slat_sampler_params = mv_args.get("tex_slat_sampler", {}).get("params", pipeline.tex_slat_sampler_params)
        mv_pipe.shape_slat_normalization = mv_args.get("shape_slat_normalization", pipeline.shape_slat_normalization)
        mv_pipe.tex_slat_normalization = mv_args.get("tex_slat_normalization", pipeline.tex_slat_normalization)
        mv_pipe.rembg_model = pipeline.rembg_model
        mv_pipe.low_vram = pipeline.low_vram
        mv_pipe.default_pipeline_type = mv_args.get("default_pipeline_type", pipeline.default_pipeline_type)
        mv_pipe.pbr_attr_layout = pipeline.pbr_attr_layout
        mv_pipe._device = pipeline._device
        mv_pipe._pretrained_args = mv_args

        print("[ImageCond-MV] Building shared DinoV3ProjMultiViewFeatureExtractor models (0 MB extra backbone)...")
        mv_pipe.image_cond_model_ss = build_mv_image_cond_model(IMAGE_COND_CONFIGS["ss"])
        mv_pipe.image_cond_model_shape_512 = build_mv_image_cond_model(IMAGE_COND_CONFIGS["shape_512"])
        mv_pipe.image_cond_model_shape_1024 = build_mv_image_cond_model(IMAGE_COND_CONFIGS["shape_1024"])
        mv_pipe.image_cond_model_tex_1024 = build_mv_image_cond_model(IMAGE_COND_CONFIGS["tex_1024"])

        if not LOW_VRAM:
            for attr in ('image_cond_model_ss', 'image_cond_model_shape_512',
                         'image_cond_model_shape_1024', 'image_cond_model_tex_1024'):
                getattr(mv_pipe, attr).cuda()

        mv_pipeline = mv_pipe
        return mv_pipeline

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
        print(f"[Pipeline] Loading Falco3DGen Generative Weights (from {model_path})...")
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
        _envmap_device = 'cuda' if (not LOW_VRAM or _GPU_VRAM_GB >= 12.0) else 'cpu'
        envmap = {
            'forest': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/forest.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
            'sunset': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/sunset.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
            'courtyard': EnvMap(torch.tensor(cv2.cvtColor(cv2.imread(os.path.join(_base, 'assets/hdri/courtyard.exr'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGR2RGB), dtype=torch.float32, device=_envmap_device)),
        }
        _init_sampler_variants()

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

def _clean_alpha_main_subject(alpha: np.ndarray, min_rel_area: float = 0.015) -> np.ndarray:
    """Drop tiny disconnected segmentation specks (turnaround rulers, text, dots) from alpha."""
    from scipy.ndimage import label

    binary = alpha > 128
    labeled, ncomp = label(binary)
    if ncomp <= 1:
        return alpha
    counts = np.bincount(labeled.ravel())[1:]
    max_area = int(counts.max()) if counts.size > 0 else 0
    if max_area <= 0:
        return alpha
    thresh = max(32, int(max_area * float(min_rel_area)))
    keep = np.zeros(ncomp + 1, dtype=bool)
    for cid, area in enumerate(counts, start=1):
        if int(area) >= thresh:
            keep[cid] = True
    cleaned = alpha.copy()
    cleaned[~keep[labeled]] = 0
    return cleaned


def _extract_clean_rgba(image_input: Union[str, Image.Image], pipe, manage_vram: bool = True) -> Image.Image:
    """
    Extract a single-pass clean RGBA subject without double-matting black-canvas preprocessed PNGs
    and without keeping turnaround ruler/text/dot artifacts.
    """
    im = Image.open(image_input) if isinstance(image_input, str) else image_input
    max_size = max(im.size)
    if max_size > 1024:
        sc = 1024.0 / max_size
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.Resampling.LANCZOS)

    if im.mode == "RGBA":
        arr = np.array(im)
        alpha = arr[:, :, 3]
        if not np.all(alpha == 255):
            arr[:, :, 3] = _clean_alpha_main_subject(alpha)
            return Image.fromarray(arr, mode="RGBA")

    rgb_im = im.convert("RGB")
    rgb_np = np.array(rgb_im)
    corners = np.concatenate([
        rgb_np[:4, :4].reshape(-1, 3),
        rgb_np[:4, -4:].reshape(-1, 3),
        rgb_np[-4:, :4].reshape(-1, 3),
        rgb_np[-4:, -4:].reshape(-1, 3),
    ], axis=0)
    # Recover alpha directly when input already comes from preprocess_image (black canvas), avoiding double matting
    if int(corners.max()) <= 8 and int(rgb_np.max()) > 16:
        from scipy.ndimage import binary_fill_holes

        fg = rgb_np.max(axis=2) > 10
        fg = binary_fill_holes(fg)
        alpha = (fg.astype(np.uint8) * 255)
        alpha = _clean_alpha_main_subject(alpha)
        rgba_np = np.dstack([rgb_np, alpha])
        return Image.fromarray(rgba_np, mode="RGBA")

    if manage_vram and pipe.low_vram:
        pipe.rembg_model.to(pipe.device)
    try:
        out = pipe.rembg_model(rgb_im)
    finally:
        if manage_vram and pipe.low_vram:
            pipe.rembg_model.cpu()
    arr = np.array(out.convert("RGBA"))
    arr[:, :, 3] = _clean_alpha_main_subject(arr[:, :, 3])
    return Image.fromarray(arr, mode="RGBA")


def _crop_center_rgba(rgba_img: Image.Image, target_h_frac: Optional[float] = None, keep_height_match: bool = True) -> Tuple[Image.Image, float]:
    """
    Center an RGBA subject on a square transparent canvas.
    When target_h_frac is supplied (auxiliary multi-view angles near horizontal),
    the square canvas size is locked so the subject's vertical Z-span matches View 0.
    """
    arr = np.array(rgba_img)
    alpha = arr[:, :, 3]
    ys, xs = np.where(alpha > 180)
    if len(xs) == 0:
        ys, xs = np.where(alpha > 20)
    if len(xs) == 0:
        sz = max(rgba_img.size)
        canvas = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        canvas.paste(rgba_img, ((sz - rgba_img.width) // 2, (sz - rgba_img.height) // 2))
        return canvas, 0.85

    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    fg_w = max(x1 - x0 + 1, 1)
    fg_h = max(y1 - y0 + 1, 1)
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)

    if target_h_frac is not None and keep_height_match:
        size = int(round(max(fg_h / max(float(target_h_frac), 0.2), fg_w * 1.06)))
    else:
        size = int(round(max(fg_w, fg_h) * 1.10))
    size = max(size, 32)

    half = size // 2
    crop_box = (
        int(round(cx - half)),
        int(round(cy - half)),
        int(round(cx - half)) + size,
        int(round(cy - half)) + size,
    )
    cropped = rgba_img.crop(crop_box)
    h_frac = float(fg_h) / float(size)
    return cropped, h_frac


def normalize_multiview_rgba_views(views_list: List[Dict], pipe) -> List[Image.Image]:
    """
    Single-pass RGBA extraction & joint vertical-scale normalization across all turnaround views.
    Ensures View 0 (Front) and auxiliary views share matching subject vertical height & centering.
    """
    if not views_list:
        return []
    use_low_vram = bool(getattr(pipe, "low_vram", False))
    needs_rembg = any(
        not (isinstance(v.get("image"), Image.Image) and v["image"].mode == "RGBA" and not np.all(np.array(v["image"])[:, :, 3] == 255))
        for v in views_list
    )
    if use_low_vram and needs_rembg and getattr(pipe, "rembg_model", None) is not None:
        pipe.rembg_model.to(pipe.device)
    raw_rgbas: List[Image.Image] = []
    try:
        for v in views_list:
            raw_rgbas.append(_extract_clean_rgba(v["image"], pipe, manage_vram=False))
    finally:
        if use_low_vram and needs_rembg and getattr(pipe, "rembg_model", None) is not None:
            pipe.rembg_model.cpu()

    front_norm, target_h_frac = _crop_center_rgba(raw_rgbas[0], target_h_frac=None, keep_height_match=False)
    out = [front_norm]
    for idx in range(1, len(raw_rgbas)):
        elev = abs(float(views_list[idx].get("elevation", 0.0)))
        norm_i, _ = _crop_center_rgba(
            raw_rgbas[idx],
            target_h_frac=target_h_frac,
            keep_height_match=(elev <= 15.0),
        )
        out.append(norm_i)
    return out


def build_views_bundle(views_list: List[Dict], pipe, device="cuda") -> dict:
    """
    Constructs views bundle for pipeline.run_mv() from list of dicts:
    [{"image": PIL.Image or path, "azimuth": float, "elevation": float, "camera_angle_x": float, "distance": float, "name": str}]
    """
    ref_dist = float(views_list[0].get("distance", 3.0))
    ref_cam_angle = float(views_list[0].get("camera_angle_x", 0.34906585))
    mesh_scale = float(views_list[0].get("mesh_scale", 1.0))

    already_normalized = all(
        isinstance(v.get("image"), Image.Image) and v.get("normalized_rgba")
        for v in views_list
    )
    rgba_images = (
        [v["image"] for v in views_list]
        if already_normalized
        else normalize_multiview_rgba_views(views_list, pipe)
    )

    c2w_matrices = []
    cam_angles = []
    cam_dists = []

    grid_point = torch.tensor([-1.0, 0.0, 0.0])
    target_point = torch.tensor([0 - WILD_EXTEND_PIXEL, WILD_IMAGE_RESOLUTION - 1 + WILD_EXTEND_PIXEL])

    for v in views_list:
        cam_angle_v = float(v.get("camera_angle_x", ref_cam_angle))
        if v.get("distance") is not None:
            dist = float(v["distance"])
        elif abs(cam_angle_v - ref_cam_angle) < 1e-4:
            dist = ref_dist
        else:
            dist = distance_from_fov(
                cam_angle_v,
                grid_point,
                target_point,
                mesh_scale,
                WILD_IMAGE_RESOLUTION,
            )["distance_from_x"]
        azim = float(v.get("azimuth", 0.0))
        elev = float(v.get("elevation", 0.0))
        c2w = build_c2w_matrix(azim, elev, dist)
        c2w_matrices.append(c2w)
        cam_angles.append(cam_angle_v)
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
                        if os.path.realpath(dp) == os.path.realpath(PROGRESS_DIR):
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
        "tmp_quota_mb": round(DEFAULT_TMP_MAX_MB, 2),
        "tmp_ttl_sec": int(DEFAULT_TMP_MAX_AGE_SEC),
        "tmp_gc_interval_sec": int(DEFAULT_TMP_GC_INTERVAL_SEC),
        "tmp_quota_pct": round((tmp_bytes / (1024 * 1024)) / max(DEFAULT_TMP_MAX_MB, 1.0) * 100.0, 1),
        "exports_size_mb": round(exp_bytes / (1024 * 1024), 2),
        "exports_files_count": exp_count,
        "mocap_size_mb": round(mocap_bytes / (1024 * 1024), 2),
        "mocap_files_count": mocap_count,
        "total_disk_mb": round(total_bytes / (1024 * 1024), 2),
        "total_files_count": total_count,
        "vram_allocated_mb": vram_alloc_mb,
        "vram_reserved_mb": vram_res_mb,
        **_gpu_lock.status(),
    }


def _purge_system_cache_impl(scope: str = "all", max_age_sec: int = 0) -> Dict[str, Any]:
    """Internal cache/VRAM cleanup implementation assuming GPU gate ownership when needed."""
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
    if scope in ("all", "vram"):
        if torch.cuda.is_available():
            mem_before = torch.cuda.memory_allocated()
            _release_host_ram()
            torch.cuda.ipc_collect()
            mem_after = torch.cuda.memory_allocated()
            vram_freed_mb = round(max(0.0, (mem_before - mem_after) / (1024 * 1024)), 2)
        else:
            _release_host_ram()

    freed_disk_bytes = tmp_freed_bytes + exports_freed_bytes + mocap_freed_bytes
    return {
        "status": "ok",
        "scope": scope,
        "disk_freed_mb": round(freed_disk_bytes / (1024 * 1024), 2),
        "tmp_freed_mb": round(tmp_freed_bytes / (1024 * 1024), 2),
        "exports_freed_mb": round(exports_freed_bytes / (1024 * 1024), 2),
        "mocap_freed_mb": round(mocap_freed_bytes / (1024 * 1024), 2),
        "files_deleted_count": files_deleted_count,
        "vram_freed_mb": vram_freed_mb,
    }


def purge_system_cache(scope: str = "all", max_age_sec: int = 0) -> Dict[str, Any]:
    """Purge generated/temporary files (tmp, exports, runtime mocap clips) and/or flush GPU VRAM."""
    with _gpu_lock.try_acquire_job("clean_cache", timeout=1.5):
        res = _purge_system_cache_impl(scope=scope, max_age_sec=max_age_sec)
    res["cache_status"] = get_cache_status()
    return res


def _cleanup_old_tmp_files(
    max_age_sec: int = DEFAULT_TMP_MAX_AGE_SEC,
    protected_extra: Optional[Iterable[str]] = None,
):
    """Remove temporary files older than max_age_sec and enforce LRU disk quota on TMP_DIR without touching user exports."""
    # Called inside _run_3d_generation_impl while _gpu_lock is already held; avoid recursive lock acquisition.
    _purge_system_cache_impl(scope="tmp", max_age_sec=max_age_sec)
    prot = set(_active_tmp_paths.snapshot())
    if protected_extra:
        for p in protected_extra:
            if p:
                prot.add(str(p))
    with _tmp_gc_lock:
        enforce_tmp_retention(
            tmp_dir=TMP_DIR,
            max_age_sec=max_age_sec,
            max_mb=DEFAULT_TMP_MAX_MB,
            protect_recent_sec=DEFAULT_TMP_PROTECT_RECENT_SEC,
            extra_dirs=("/tmp/gradio",),
            protected_prefixes=prot,
            keep_dirs=(PROGRESS_DIR,),
        )


def _enforce_tmp_quota_safe(protected_extra: Optional[Iterable[str]] = None) -> None:
    prot = set(_active_tmp_paths.snapshot())
    if protected_extra:
        for p in protected_extra:
            if p:
                prot.add(str(p))
    with _tmp_gc_lock:
        enforce_tmp_retention(
            tmp_dir=TMP_DIR,
            max_age_sec=DEFAULT_TMP_MAX_AGE_SEC,
            max_mb=DEFAULT_TMP_MAX_MB,
            protect_recent_sec=DEFAULT_TMP_PROTECT_RECENT_SEC,
            extra_dirs=("/tmp/gradio",),
            protected_prefixes=prot,
            keep_dirs=(PROGRESS_DIR,),
        )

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
import falco3dgen.pipelines.samplers.flow_euler as _fe_module
_fe_module.tqdm = _TqdmProgressInterceptor
import falco3dgen.utils.render_utils as _ru_module
_ru_module.tqdm = _TqdmProgressInterceptor
import o_voxel.postprocess as _ovp_module
_ovp_module.tqdm = _TqdmProgressInterceptor
import falco3dgen.utils.aaa_pbr_baker as _aaa_baker_module
_aaa_baker_module.tqdm = _TqdmProgressInterceptor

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
    active_fi = get_active_fault_injection()
    return JSONResponse({
        "low_vram": LOW_VRAM,
        "gpu_vram_gb": round(_GPU_VRAM_GB, 2),
        "models_ready": pipeline is not None,
        "models_initializing": models_initializing,
        "models_error": models_error,
        "blender_available": find_blender_executable() is not None,
        "fault_injection_active": active_fi is not None,
        "fault_injection_mode": active_fi,
        **_gpu_lock.status(),
    })

def _resolve_glb_input(glb_ref: str) -> str:
    raw = urllib.parse.unquote((glb_ref or "").strip().split("?", 1)[0])
    if "file=" in raw:
        raw = raw.split("file=", 1)[1]
    elif raw.startswith(("http://", "https://")):
        raw = urllib.parse.urlparse(raw).path
    raw = raw.strip()
    if not raw:
        raise ValueError("Percorso GLB vuoto.")

    posix_raw = raw.replace("\\", "/")
    if ".." in pathlib.PurePosixPath(posix_raw).parts:
        raise ValueError(f"Path traversal non consentito: {glb_ref}")
    if not raw.lower().endswith(".glb"):
        raise ValueError(f"Estensione file non consentita (ammesso solo .glb): {glb_ref}")

    app_root = os.path.dirname(os.path.abspath(__file__))
    gradio_root = os.path.realpath(os.environ.get("GRADIO_TEMP_DIR") or "/tmp/gradio")
    allowed_roots = (
        os.path.realpath(TMP_DIR),
        os.path.realpath(EXPORTS_DIR),
        os.path.realpath(os.path.join(app_root, "assets")),
        os.path.realpath(os.path.join(app_root, "tests", "fixtures")),
        gradio_root,
    )

    def _is_allowed(real_path: str) -> bool:
        return any(real_path.startswith(root + os.sep) for root in allowed_roots)

    def _check_candidate(cand_path: str) -> Optional[str]:
        if os.path.lexists(cand_path):
            real_p = os.path.realpath(cand_path)
            if not _is_allowed(real_p):
                raise ValueError(f"Percorso fuori dalle directory consentite: {glb_ref}")
            if os.path.isfile(real_p) and real_p.lower().endswith(".glb"):
                return real_p
        return None

    def _resolve_gradio_to_tmp(real_p: str) -> str:
        if real_p.startswith(gradio_root + os.sep):
            tmp_hit = _check_candidate(os.path.join(TMP_DIR, os.path.basename(real_p)))
            if tmp_hit:
                return tmp_hit
            raise ValueError(f"File Gradio cache privo di copia canonica in tmp: {glb_ref}")
        return real_p

    # Reject real filesystem paths outside allowed_roots before applying virtual web URL prefix mappings (/tmp/, /exports/, /assets/)
    if os.path.isabs(raw) and os.path.lexists(raw):
        real_abs = os.path.realpath(raw)
        if not _is_allowed(real_abs):
            raise ValueError(f"Percorso assoluto fuori dalle directory consentite: {glb_ref}")
        if os.path.isfile(real_abs):
            return _resolve_gradio_to_tmp(real_abs)

    # Map web URL prefixes (/tmp/, /exports/, /assets/) when not already an allowed physical path
    if posix_raw.startswith("/tmp/") and not posix_raw.startswith("/tmp/gradio/") and not os.path.realpath(raw).startswith(allowed_roots[0] + os.sep):
        rel = posix_raw[len("/tmp/"):]
        hit = _check_candidate(os.path.join(TMP_DIR, rel))
        if hit:
            return hit
        raise FileNotFoundError(f"File GLB non trovato in tmp: {glb_ref}")
    if posix_raw.startswith("/exports/") and not os.path.realpath(raw).startswith(allowed_roots[1] + os.sep):
        rel = posix_raw[len("/exports/"):]
        hit = _check_candidate(os.path.join(EXPORTS_DIR, rel))
        if hit:
            return hit
        raise FileNotFoundError(f"File GLB non trovato in exports: {glb_ref}")
    if posix_raw.startswith("/assets/") and not os.path.realpath(raw).startswith(allowed_roots[2] + os.sep):
        rel = posix_raw[len("/assets/"):]
        hit = _check_candidate(os.path.join(app_root, "assets", rel))
        if hit:
            return hit
        raise FileNotFoundError(f"File GLB non trovato in assets: {glb_ref}")

    if os.path.isabs(raw):
        real_abs = os.path.realpath(raw)
        if not _is_allowed(real_abs):
            raise ValueError(f"Percorso assoluto fuori dalle directory consentite: {glb_ref}")
        if os.path.isfile(real_abs):
            return _resolve_gradio_to_tmp(real_abs)
        raise FileNotFoundError(f"File GLB non trovato nella cartella di lavoro: {glb_ref}")

    # Relative paths (e.g. exports/..., tests/fixtures/..., Model/blender/Model.glb)
    if "/" in posix_raw:
        for base_dir in (app_root, EXPORTS_DIR, TMP_DIR):
            hit = _check_candidate(os.path.join(base_dir, posix_raw.lstrip("/")))
            if hit:
                return hit
        raise FileNotFoundError(f"File GLB non trovato nella cartella di lavoro: {glb_ref}")

    # Bare filename lookup inside allowed workspace directories
    for d in (TMP_DIR, EXPORTS_DIR, os.path.join(app_root, "tests", "fixtures"), os.path.join(app_root, "assets")):
        hit = _check_candidate(os.path.join(d, raw))
        if hit:
            return hit

    if os.path.isdir(EXPORTS_DIR):
        for root_dir, _, files in os.walk(EXPORTS_DIR):
            if raw in files:
                hit = _check_candidate(os.path.join(root_dir, raw))
                if hit:
                    return hit
    raise FileNotFoundError(f"File GLB non trovato nella cartella di lavoro: {glb_ref}")


def _export_url(path_str: str) -> str:
    """Convert an exported artifact path under EXPORTS_DIR into a /exports/... relative URL."""
    rel = os.path.relpath(os.path.abspath(path_str), os.path.abspath(EXPORTS_DIR)).replace("\\", "/")
    return f"/exports/{rel}"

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
    try:
        res = await asyncio.to_thread(purge_system_cache, scope=scope)
    except GpuBusyError as exc:
        return JSONResponse(
            {"status": "busy", "error": str(exc), **_gpu_lock.status()},
            status_code=409,
        )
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

    animation = payload.get("animation") or "all_standard"
    anim_params = payload.get("anim_params", None)
    joints_graph = payload.get("joints_graph", None)
    template_type = payload.get("template_type", None)
    joints_origin = payload.get("joints_origin", None)
    stop_on_editor_required = bool(payload.get("stop_on_editor_required", False))
    use_procedural_fallback = bool(payload.get("use_procedural_fallback", False))
    include_fingers = bool(payload.get("include_fingers", False))
    include_face_rig = bool(payload.get("include_face_rig", False))
    include_toes = bool(payload.get("include_toes", False))
    flip_facing = bool(payload.get("flip_facing", False))
    raw_model_name = (payload.get("model_name") or "").strip() or None
    if raw_model_name is not None:
        clean_name = sanitize_model_name(raw_model_name, fallback="")
        if not clean_name:
            return JSONResponse({"error": "Nome del modello non valido."}, status_code=400)
        job_prefix = clean_name
    else:
        job_prefix = f"falco3dgen_{rig_type}_{animation}_{uuid.uuid4().hex[:8]}"

    try:
        input_glb = _resolve_glb_input(glb_ref)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    work_dir = os.path.join(TMP_DIR, f"rig_{uuid.uuid4().hex[:8]}")
    try:
        with _active_tmp_paths.track(work_dir, input_glb):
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
                include_fingers=include_fingers,
                include_face_rig=include_face_rig,
                include_toes=include_toes,
                flip_facing=flip_facing,
                model_name=raw_model_name,
            )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        await asyncio.to_thread(_enforce_tmp_quota_safe, (input_glb,))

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
            "alternatives": res.get("alternatives", []),
            "up_axis": manifest_data.get("up_axis"),
            "orientation_source": manifest_data.get("orientation_source"),
            "orientation_warning": manifest_data.get("orientation_warning"),
            "facing_confidence": manifest_data.get("facing_confidence"),
            "facing_source": manifest_data.get("facing_source"),
            "facing_low_confidence": manifest_data.get("facing_low_confidence", False),
            "facing_warning": manifest_data.get("facing_warning"),
            "joints_graph": res.get("joints_graph"),
        })

    return JSONResponse({
        "requires_skeleton_editor": False,
        "model_name": res.get("model_name"),
        "export_folder": res.get("model_name"),
        "animated_glb_url": _export_url(res["animated_glb"]),
        "animated_glb_path": os.path.abspath(res["animated_glb"]),
        "unity_fbx_url": _export_url(res["unity_fbx"]),
        "blender_blend_url": _export_url(res["blender_blend"]),
        "manifest_url": _export_url(res["manifest"]),
        "manifest": manifest_data,
        "transform_meta": manifest_data.get("transform_meta"),
        "morphology_detection": manifest_data.get("morphology_detection", {}),
        "rig_type": rig_type,
        "resolved_rig_type": manifest_data.get("resolved_rig_type", rig_type),
        "rig_engine": manifest_data.get("rig_engine", "v2"),
        "rig_engine_fallback_reason": manifest_data.get("rig_engine_fallback_reason"),
        "up_axis": manifest_data.get("up_axis"),
        "orientation_source": manifest_data.get("orientation_source"),
        "orientation_warning": manifest_data.get("orientation_warning"),
        "facing_confidence": manifest_data.get("facing_confidence"),
        "facing_source": manifest_data.get("facing_source"),
        "facing_low_confidence": manifest_data.get("facing_low_confidence", False),
        "facing_warning": manifest_data.get("facing_warning"),
        "alternatives": manifest_data.get("alternatives", []),
        "template_type": manifest_data.get("template_type"),
        "joints_origin": manifest_data.get("joints_origin", "auto"),
        "confidence": manifest_data.get("confidence", 1.0),
        "quality_gate_passed": manifest_data.get("quality_gate_passed", True),
        "rig_integrity": manifest_data.get("rig_integrity"),
        "fallback_reason": manifest_data.get("fallback_reason"),
        "graph_override": manifest_data.get("graph_override"),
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
    animation = payload.get("animation") or "all_standard"
    anim_params = payload.get("anim_params", {})
    force_humanoid = payload.get("force_humanoid", None)
    rig_type = payload.get("rig_type")
    if not rig_type:
        rig_type = "prop" if force_humanoid is False else "humanoid"
    template_type = payload.get("template_type")
    use_procedural_fallback = bool(payload.get("use_procedural_fallback", False))
    include_fingers = bool(payload.get("include_fingers", False))
    include_face_rig = bool(payload.get("include_face_rig", False))
    include_toes = bool(payload.get("include_toes", False))
    flip_facing = bool(payload.get("flip_facing", False))
    raw_model_name = (payload.get("model_name") or "").strip() or None
    if raw_model_name is not None:
        clean_name = sanitize_model_name(raw_model_name, fallback="")
        if not clean_name:
            return JSONResponse({"error": "Nome del modello non valido."}, status_code=400)
        job_prefix = clean_name
    else:
        job_prefix = f"falco3dgen_{rig_type}_{animation}_{uuid.uuid4().hex[:8]}"

    try:
        input_glb = _resolve_glb_input(glb_ref)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    work_dir = os.path.join(TMP_DIR, f"rebake_{uuid.uuid4().hex[:8]}")
    try:
        with _active_tmp_paths.track(work_dir, input_glb):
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
                include_fingers=include_fingers,
                include_face_rig=include_face_rig,
                include_toes=include_toes,
                flip_facing=flip_facing,
                rebake_only=True,
                model_name=raw_model_name,
            )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        await asyncio.to_thread(_enforce_tmp_quota_safe, (input_glb,))

    manifest_data = res.get("manifest_data", {})
    return JSONResponse({
        "model_name": res.get("model_name"),
        "export_folder": res.get("model_name"),
        "animated_glb_url": _export_url(res["animated_glb"]),
        "animated_glb_path": os.path.abspath(res["animated_glb"]),
        "unity_fbx_url": _export_url(res["unity_fbx"]),
        "blender_blend_url": _export_url(res["blender_blend"]),
        "manifest_url": _export_url(res["manifest"]),
        "manifest": manifest_data,
        "transform_meta": manifest_data.get("transform_meta"),
        "resolved_rig_type": manifest_data.get("resolved_rig_type", rig_type),
        "rig_engine": manifest_data.get("rig_engine", "v2"),
        "rig_engine_fallback_reason": manifest_data.get("rig_engine_fallback_reason"),
        "up_axis": manifest_data.get("up_axis"),
        "orientation_source": manifest_data.get("orientation_source"),
        "orientation_warning": manifest_data.get("orientation_warning"),
        "facing_confidence": manifest_data.get("facing_confidence"),
        "facing_source": manifest_data.get("facing_source"),
        "facing_low_confidence": manifest_data.get("facing_low_confidence", False),
        "facing_warning": manifest_data.get("facing_warning"),
        "quality_gate_passed": manifest_data.get("quality_gate_passed", True),
        "rig_integrity": manifest_data.get("rig_integrity"),
        "fallback_reason": manifest_data.get("fallback_reason"),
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
            from falco3dgen.rigging.skeleton_templates import _load_mesh_in_blender_zup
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
    with _gpu_lock.acquire_job("preprocess"):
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
    solver_mode: str = "euler_aaa",
) -> Dict:
    init_models()
    with _gpu_lock.acquire_job("generate_3d"):
        return _run_3d_generation_impl(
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
            solver_mode=solver_mode,
        )


def _run_3d_generation_impl(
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
    solver_mode: str = "euler_aaa",
) -> Dict:
    protected_inputs = [v.get("image") for v in (views_list or []) if isinstance(v, dict) and isinstance(v.get("image"), str)]
    _cleanup_old_tmp_files(protected_extra=protected_inputs)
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
            # Standard single-image pipeline (canonical Falco3DGen high-fidelity path)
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

            ss_steps, shape_steps, tex_steps = _apply_solver_mode(
                pipeline, solver_mode, ss_sampling_steps, shape_slat_sampling_steps, tex_slat_sampling_steps
            )
            ss_sampler_override = {"steps": ss_steps, "guidance_strength": ss_guidance_strength,
                                   "guidance_rescale": ss_guidance_rescale, "rescale_t": ss_rescale_t}
            shape_sampler_override = {"steps": shape_steps, "guidance_strength": shape_slat_guidance_strength,
                                      "guidance_rescale": shape_slat_guidance_rescale, "rescale_t": shape_slat_rescale_t}
            tex_sampler_override = {"steps": tex_steps, "guidance_strength": tex_slat_guidance_strength,
                                    "guidance_rescale": tex_slat_guidance_rescale, "rescale_t": tex_slat_rescale_t}

            pipeline_type = f"{hr_resolution}_cascade"
            print(f"[Pipeline] Single-view run (res={hr_resolution}, solver={solver_mode}, steps={ss_steps}/{shape_steps}/{tex_steps})")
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
            print(f"[Preprocess-MV] Normalizing {len(views_list)} views with joint height alignment & stray-speck removal...")
            norm_rgbas = normalize_multiview_rgba_views(views_list, pipeline)
            for idx, rgba_im in enumerate(norm_rgbas):
                views_list[idx]["image"] = rgba_im
                views_list[idx]["normalized_rgba"] = True
            main_rgba = norm_rgbas[0]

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
                # Flatten canonical RGBA onto pure black before MoGe-2 so background RGB never leaks
                black_bg = Image.new("RGBA", main_rgba.size, (0, 0, 0, 255))
                moge_front = Image.alpha_composite(black_bg, main_rgba).convert("RGB")
                camera_params = get_camera_params_wild_moge(
                    moge_front, device="cuda",
                    mesh_scale=WILD_MESH_SCALE, extend_pixel=WILD_EXTEND_PIXEL,
                    image_resolution=WILD_IMAGE_RESOLUTION,
                )
                clamped_fov = max(0.18, min(0.55, float(camera_params["camera_angle_x"])))
                if abs(clamped_fov - float(camera_params["camera_angle_x"])) > 1e-6:
                    grid_point = torch.tensor([-1.0, 0.0, 0.0])
                    camera_params["camera_angle_x"] = clamped_fov
                    camera_params["distance"] = distance_from_fov(
                        clamped_fov, grid_point,
                        torch.tensor([0 - WILD_EXTEND_PIXEL, WILD_IMAGE_RESOLUTION - 1 + WILD_EXTEND_PIXEL]),
                        WILD_MESH_SCALE, WILD_IMAGE_RESOLUTION
                    )["distance_from_x"]
                    print(f"[Camera-MV] Clamped turnaround FOV to {math.degrees(clamped_fov):.2f}° ({clamped_fov:.4f} rad), dist={camera_params['distance']:.4f}")

            main_v["camera_angle_x"] = camera_params["camera_angle_x"]
            main_v["distance"] = camera_params["distance"]
            main_v["mesh_scale"] = camera_params["mesh_scale"]

            mv_pipe = _get_or_create_mv_pipeline()
            ss_steps, shape_steps, tex_steps = _apply_solver_mode(
                mv_pipe, solver_mode, ss_sampling_steps, shape_slat_sampling_steps, tex_slat_sampling_steps
            )
            views_bundle = build_views_bundle(views_list, mv_pipe)
            _update_progress("Pre-elaborazione e stima fotocamera", 1, 1)

            ss_sampler_override = {"steps": ss_steps, "guidance_strength": ss_guidance_strength,
                                   "guidance_rescale": ss_guidance_rescale, "rescale_t": ss_rescale_t}
            shape_sampler_override = {"steps": shape_steps, "guidance_strength": shape_slat_guidance_strength,
                                      "guidance_rescale": shape_slat_guidance_rescale, "rescale_t": shape_slat_rescale_t}
            tex_sampler_override = {"steps": tex_steps, "guidance_strength": tex_slat_guidance_strength,
                                    "guidance_rescale": tex_slat_guidance_rescale, "rescale_t": tex_slat_rescale_t}

            pipeline_type = f"{hr_resolution}_cascade"
            print(f"[Pipeline-MV] Multi-view run V={len(views_list)} ({', '.join(views_bundle['view_names'])}, solver={solver_mode}, steps={ss_steps}/{shape_steps}/{tex_steps})")
            mesh_list, (shape_slat, tex_slat, res) = mv_pipe.run_mv(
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
        if LOW_VRAM and _GPU_VRAM_GB < 12.0:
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
            if envmap is not None and _GPU_VRAM_GB < 12.0:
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
        _release_host_ram()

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
    solver_mode: str = "euler_aaa",
) -> Dict:
    img_path = image["path"] if isinstance(image, dict) else str(image)
    views_list = [{
        "image": img_path,
        "azimuth": 0.0,
        "elevation": 0.0,
        "name": "front"
    }]

    non_front_frames = []
    if views_metadata:
        try:
            meta = json.loads(views_metadata)
            frames = meta.get("frames", meta if isinstance(meta, list) else [])
            for fr in frames:
                if fr.get("name") == "front":
                    continue
                if len(non_front_frames) == 0 and float(fr.get("azimuth", 0.0)) == 0.0 and not fr.get("name"):
                    continue
                non_front_frames.append(fr)
        except Exception as e:
            print(f"[Warning] Failed to parse views_metadata: {e}")

    if non_front_frames:
        upload_cursor = 0
        default_angles = [90.0, 180.0, 270.0]
        default_names = ["left", "back", "right"]
        for idx, fr in enumerate(non_front_frames):
            v_path = fr.get("path") or fr.get("file_path") or fr.get("image") or ""
            if isinstance(v_path, str) and v_path.startswith("/tmp/"):
                v_path = os.path.join(TMP_DIR, os.path.basename(v_path))
            resolved_path = v_path if (v_path and os.path.exists(v_path)) else ""
            if not resolved_path and extra_images and upload_cursor < len(extra_images):
                extra_fd = extra_images[upload_cursor]
                upload_cursor += 1
                candidate = extra_fd["path"] if isinstance(extra_fd, dict) else str(extra_fd)
                if candidate and os.path.exists(candidate):
                    resolved_path = candidate
            if resolved_path:
                entry = {
                    "image": resolved_path,
                    "azimuth": float(fr.get("azimuth", default_angles[idx] if idx < len(default_angles) else (idx + 1) * 90.0)),
                    "elevation": float(fr.get("elevation", 0.0)),
                    "name": fr.get("name", default_names[idx] if idx < len(default_names) else f"view_{len(views_list)}"),
                }
                if fr.get("camera_angle_x") is not None:
                    entry["camera_angle_x"] = float(fr["camera_angle_x"])
                views_list.append(entry)
    elif extra_images:
        angles = [90.0, 180.0, 270.0]
        names = ["left", "back", "right"]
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
        solver_mode=solver_mode,
    )


def _resolve_safe_image_path(ref: str) -> str:
    """Resolve an image URL or filesystem path safely within workspace/tmp/gradio."""
    clean = urllib.parse.unquote((ref or "").strip())
    if not clean:
        raise FileNotFoundError("Percorso immagine vuoto.")
    if clean.startswith(("http://", "https://")):
        parsed = urllib.parse.urlparse(clean)
        clean = parsed.path
    if "/gradio_api/file=" in clean:
        clean = clean.split("/gradio_api/file=", 1)[1]
    elif clean.startswith("/file="):
        clean = clean[len("/file="):]

    if clean.startswith("/tmp/") and not clean.startswith("/tmp/gradio/"):
        candidate = os.path.join(TMP_DIR, os.path.basename(clean))
    elif clean.startswith("/assets/"):
        candidate = os.path.join(ASSETS_DIR, os.path.relpath(clean.lstrip("/"), "assets"))
    elif os.path.isabs(clean):
        candidate = clean
    else:
        candidate = os.path.join(BASE_DIR, clean)

    resolved = os.path.realpath(candidate)
    allowed_roots = (os.path.realpath(BASE_DIR), os.path.realpath(TMP_DIR), os.path.realpath("/tmp/gradio"))
    if not any(resolved == root or resolved.startswith(root + os.sep) for root in allowed_roots):
        raise ValueError(f"Percorso immagine non consentito: {clean}")
    if not os.path.isfile(resolved):
        raise FileNotFoundError(f"Immagine non trovata: {resolved}")
    return resolved


def _synth_mv_locked(pil_img: Image.Image, seed: int, steps: int) -> Dict[str, Any]:
    init_models()
    with _gpu_lock.acquire_job("synthesize_multiview"):
        try:
            return synthesize_multiview_zero123plus(
                pil_img,
                out_dir=TMP_DIR,
                rembg_model=pipeline.rembg_model,
                seed=seed,
                num_inference_steps=steps,
            )
        finally:
            _release_host_ram()


@app.post("/api/synthesize_multiview")
async def api_synthesize_multiview(request: Request):
    """
    Synthesize 360° multi-angle RGBA views from a single front image using Zero123++ v1.2.
    Accepts either multipart/form-data (`file`, `seed`, `steps`) or JSON (`image_path`/`image_url`, `seed`, `steps`).
    """
    ctype = (request.headers.get("content-type") or "").lower()
    pil_img = None
    seed = 42
    steps = 28

    try:
        if "multipart/form-data" in ctype:
            form = await request.form()
            up_file = form.get("file")
            if up_file is None:
                return JSONResponse({"error": "File immagine mancante nella richiesta multipart."}, status_code=400)
            raw = await up_file.read()
            pil_img = Image.open(io.BytesIO(raw))
            seed = int(form.get("seed") or 42)
            steps = int(form.get("steps") or 28)
        else:
            payload = await request.json()
            img_ref = payload.get("image_path") or payload.get("image_url") or ""
            seed = int(payload.get("seed", 42))
            steps = int(payload.get("steps", 28))
            img_path = _resolve_safe_image_path(img_ref)
            pil_img = Image.open(img_path)
    except (FileNotFoundError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": f"Input non valido: {exc}"}, status_code=400)

    try:
        res = await asyncio.to_thread(_synth_mv_locked, pil_img, seed, steps)
        return JSONResponse({"status": "ok", **res})
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": f"Sintesi 360° non riuscita: {exc}"}, status_code=500)

def generate_pbr_normal_map(base_color_img: Image.Image, strength: float = 0.45) -> Optional[Image.Image]:
    """
    Fallback calibrated Tangent-Space Normal Map (glTF / OpenGL format: +X right, +Y up, +Z out)
    from base color luminance using normalized Scharr (/16) + Sobel (/4) kernels.
    """
    if base_color_img is None:
        return None
    try:
        from falco3dgen.utils.aaa_pbr_baker import compute_calibrated_micro_normal
        img_rgb = np.array(base_color_img.convert("RGB"), dtype=np.uint8)
        n_ts = compute_calibrated_micro_normal(img_rgb, valid_mask=None, strength=strength)
        normal_u8 = np.clip((n_ts * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
        return Image.fromarray(normal_u8, mode="RGB")
    except Exception as exc:
        print(f"[NormalMap] Error creating normal map: {exc}")
        return None

def generate_pbr_ao_map(base_color_img: Image.Image) -> Optional[Image.Image]:
    """
    Fallback calibrated Ambient Occlusion / Cavity map (Difference-of-Gaussians, halo-free).
    glTF 2.0 expects the occlusion factor in the Red channel.
    """
    if base_color_img is None:
        return None
    try:
        from falco3dgen.utils.aaa_pbr_baker import compute_calibrated_ao_map
        img_rgb = np.array(base_color_img.convert("RGB"), dtype=np.uint8)
        ao_rgb = compute_calibrated_ao_map(img_rgb, geom_cavity=None, valid_mask=None)
        return Image.fromarray(ao_rgb, mode="RGB")
    except Exception as exc:
        print(f"[AOMap] Error creating AO map: {exc}")
        return None

@app.api()
@spaces.GPU(duration=240)
def extract_glb_api(state_path: str, decimation_target: int, texture_size: int, session_id: str = "") -> FileData:
    init_models()
    with _gpu_lock.acquire_job("extract_glb"):
        try:
            return _extract_glb_impl(state_path, decimation_target, texture_size, session_id)
        except QualityGateError as exc:
            raise gr.Error(str(exc))


def _write_extract_sidecar(glb_path: str, extract_meta: Dict[str, Any], quality_gate: Dict[str, Any]) -> str:
    """Atomically write `<glb_path>.meta.json` sidecar with resilience + quality gate telemetry."""
    meta_path = f"{glb_path}.meta.json"
    tmp_meta = f"{meta_path}.tmp"
    payload = {
        "schema_version": 1,
        "glb_filename": os.path.basename(glb_path),
        "up_axis": "Y",
        "created_at": datetime.now().isoformat(),
        "baker_tier": extract_meta.get("baker_tier"),
        "degraded": bool(extract_meta.get("degraded", False)),
        "oom_retried": bool(extract_meta.get("oom_retried", False)),
        "texture_size_requested": extract_meta.get("texture_size_requested"),
        "texture_size_used": extract_meta.get("texture_size_used"),
        "remesh_used": bool(extract_meta.get("remesh_used", True)),
        "topology_sanitized": bool(extract_meta.get("topology_sanitized", False)),
        "normal_source": extract_meta.get("normal_source"),
        "ao_source": extract_meta.get("ao_source"),
        "fallback_reason": extract_meta.get("fallback_reason"),
        "fault_injected": extract_meta.get("fault_injected"),
        "quality_gate": quality_gate,
    }
    with open(tmp_meta, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp_meta, meta_path)
    return meta_path


def _extract_mesh_with_resilience(
    mesh,
    res: int,
    decimation_target: int,
    texture_size: int,
    pipeline_obj,
    fault_inject: Optional[str] = None,
) -> Tuple[Any, Dict[str, Any]]:
    """
    Preventive 3-tier PBR mesh extraction resilience:
    - Tier 1 (`tier1_aaa_full`): to_glb_aaa(remesh=True, texture_size_requested)
    - OOM at >2048: flush VRAM + ONE retry at texture_size_requested (`tier1_aaa_oom_retry`),
      then Tier 2a (`tier2_aaa_oom_2048`, remesh=True, 2048px)
    - Non-OOM remesh/UV error: Tier 2b (`tier2_aaa_no_remesh`, remesh=False, texture_size_requested)
    - Tier 3 (`tier3_ovoxel_fallback`): o_voxel.postprocess.to_glb (up to 2048px) with explicit approx normal/AO marker
    """
    from falco3dgen.utils.aaa_pbr_baker import to_glb_aaa

    req_tex = int(texture_size)
    aabb = [[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]]

    def _call_aaa(tex_sz: int, remesh_flag: bool):
        return to_glb_aaa(
            vertices=mesh.vertices,
            faces=mesh.faces,
            attr_volume=mesh.attrs,
            coords=mesh.coords,
            attr_layout=pipeline_obj.pbr_attr_layout,
            grid_size=res,
            aabb=aabb,
            decimation_target=decimation_target,
            texture_size=int(tex_sz),
            remesh=remesh_flag,
            remesh_band=1,
            remesh_project=0.9,
            micro_normal_strength=0.20,
            use_tqdm=True,
        )

    def _run_tier3(reason_text: str, tex_limit: int = 2048, oom_retried: bool = False):
        tex_t3 = min(req_tex, int(tex_limit))
        print(f"[Extract] {reason_text} — running Tier 3 o_voxel.postprocess.to_glb (texture_size={tex_t3})...")
        _release_host_ram()
        glb_out = o_voxel.postprocess.to_glb(
            vertices=mesh.vertices,
            faces=mesh.faces,
            attr_volume=mesh.attrs,
            coords=mesh.coords,
            attr_layout=pipeline_obj.pbr_attr_layout,
            grid_size=res,
            aabb=aabb,
            decimation_target=decimation_target,
            texture_size=tex_t3,
            remesh=True,
            remesh_band=1,
            remesh_project=0.9,
            use_tqdm=True,
        )
        return glb_out, {
            "baker_tier": "tier3_ovoxel_fallback",
            "used_aaa_baker": False,
            "degraded": True,
            "oom_retried": bool(oom_retried),
            "texture_size_requested": req_tex,
            "texture_size_used": int(tex_t3),
            "remesh_used": True,
            "topology_sanitized": False,
            "normal_source": "fallback_albedo_approx",
            "ao_source": "fallback_albedo_approx",
            "fallback_reason": f"Fallback Tier 3: normal/AO approssimate ({reason_text})",
            "fault_injected": fault_inject,
        }

    # --- Tier 1 ---
    try:
        if fault_inject == "oom_4096" and req_tex > 2048:
            raise torch.cuda.OutOfMemoryError("Injected fault: simulated CUDA OOM at 4096")
        if fault_inject == "remesh_error":
            raise BakerRemeshError("Injected fault: simulated Dual Contouring remesh failure")
        if fault_inject == "tier3_ovoxel":
            raise RuntimeError("Injected fault: simulated Tier 1+2 baker failure")

        glb_out = _call_aaa(req_tex, True)
        print(f"[Extract] Tier 1 AAA GPU PBR Baker completed (texture_size={req_tex}, remesh=True).")
        return glb_out, {
            "baker_tier": "tier1_aaa_full",
            "used_aaa_baker": True,
            "degraded": False,
            "oom_retried": False,
            "texture_size_requested": req_tex,
            "texture_size_used": req_tex,
            "remesh_used": True,
            "topology_sanitized": True,
            "normal_source": "aaa_high_to_low_rnm",
            "ao_source": "aaa_geometric_cavity_dog",
            "fallback_reason": None,
            "fault_injected": fault_inject,
        }
    except Exception as exc1:
        if is_cuda_oom_error(exc1):
            if req_tex > 2048:
                print(f"[Extract] CUDA OOM at {req_tex}px — flushing VRAM and retrying ONCE at {req_tex}px...")
                _release_host_ram()
                try:
                    if fault_inject == "oom_4096":
                        raise torch.cuda.OutOfMemoryError("Injected fault: persistent CUDA OOM on 4096 retry")
                    glb_out = _call_aaa(req_tex, True)
                    print(f"[Extract] Tier 1 4K OOM retry succeeded at {req_tex}px.")
                    return glb_out, {
                        "baker_tier": "tier1_aaa_oom_retry",
                        "used_aaa_baker": True,
                        "degraded": False,
                        "oom_retried": True,
                        "texture_size_requested": req_tex,
                        "texture_size_used": req_tex,
                        "remesh_used": True,
                        "topology_sanitized": True,
                        "normal_source": "aaa_high_to_low_rnm",
                        "ao_source": "aaa_geometric_cavity_dog",
                        "fallback_reason": f"CUDA OOM recuperato al retry {req_tex}px dopo flush VRAM",
                        "fault_injected": fault_inject,
                    }
                except Exception as exc_retry:
                    if is_cuda_oom_error(exc_retry):
                        print(f"[Extract] Persistent CUDA OOM at {req_tex}px — downgrading to Tier 2a (2048px AAA)...")
                        _release_host_ram()
                        try:
                            glb_out = _call_aaa(2048, True)
                            return glb_out, {
                                "baker_tier": "tier2_aaa_oom_2048",
                                "used_aaa_baker": True,
                                "degraded": True,
                                "oom_retried": True,
                                "texture_size_requested": req_tex,
                                "texture_size_used": 2048,
                                "remesh_used": True,
                                "topology_sanitized": True,
                                "normal_source": "aaa_high_to_low_rnm",
                                "ao_source": "aaa_geometric_cavity_dog",
                                "fallback_reason": f"CUDA OOM persistente a {req_tex}px dopo retry: downgrade a 2048px AAA",
                                "fault_injected": fault_inject,
                            }
                        except Exception as exc2a:
                            return _run_tier3(f"Tier 2a 2048px fallito ({exc2a})", tex_limit=1024, oom_retried=True)
                    return _run_tier3(f"Retry {req_tex}px fallito ({exc_retry})", tex_limit=2048, oom_retried=True)
            return _run_tier3(f"CUDA OOM a {req_tex}px ({exc1})", tex_limit=min(req_tex, 1024), oom_retried=False)

        if isinstance(exc1, (BakerRemeshError, BakerUVError)):
            print(f"[Extract] Remesh/UV error ({exc1}) — trying Tier 2b AAA without remesh at {req_tex}px...")
            _release_host_ram()
            try:
                glb_out = _call_aaa(req_tex, False)
                return glb_out, {
                    "baker_tier": "tier2_aaa_no_remesh",
                    "used_aaa_baker": True,
                    "degraded": True,
                    "oom_retried": False,
                    "texture_size_requested": req_tex,
                    "texture_size_used": req_tex,
                    "remesh_used": False,
                    "topology_sanitized": True,
                    "normal_source": "aaa_high_to_low_rnm",
                    "ao_source": "aaa_geometric_cavity_dog",
                    "fallback_reason": f"Errore remesh/UV: {exc1} -> fallback AAA no-remesh",
                    "fault_injected": fault_inject,
                }
            except Exception as exc2b:
                return _run_tier3(f"Tier 2b no-remesh fallito ({exc2b})", tex_limit=2048, oom_retried=False)

        import traceback
        traceback.print_exc()
        return _run_tier3(f"{type(exc1).__name__}: {exc1}", tex_limit=2048, oom_retried=False)


def _extract_glb_impl(state_path: str, decimation_target: int, texture_size: int, session_id: str = "") -> FileData:
    _reset_progress(session_id)
    _update_progress("Decodifica rappresentazione latente 3D", 0, 1)

    mesh = None
    try:
        shape_slat, tex_slat, res = unpack_state(state_path)
        mesh = pipeline.decode_latent(shape_slat, tex_slat, res)[0]
        del shape_slat, tex_slat
        torch.cuda.empty_cache()
        _update_progress("Decodifica rappresentazione latente 3D", 1, 1)

        glb, extract_meta = _extract_mesh_with_resilience(
            mesh=mesh,
            res=res,
            decimation_target=decimation_target,
            texture_size=texture_size,
            pipeline_obj=pipeline,
            fault_inject=get_active_fault_injection(),
        )
        used_aaa_baker = bool(extract_meta.get("used_aaa_baker", False))
        del mesh
        mesh = None
        # Proper rotation (det = +1): preserves tangent-space handedness of Normal Map
        rot = np.array([
            [-1,  0,  0,  0],
            [ 0,  0, -1,  0],
            [ 0, -1,  0,  0],
            [ 0,  0,  0,  1],
        ], dtype=np.float64)
        glb.apply_transform(rot)

        # Apply canonical posture normalization (yaw, pitch, roll, plumb line balance, floor grounding)
        # so the GLB is already perfectly upright and centered in Tab 2 (Anteprima) preview.
        try:
            from falco3dgen.rigging.curve_skeleton import estimate_mesh_yaw_and_matrix
            norm_verts = np.asarray(glb.vertices, dtype=np.float64)
            mesh_h = max(float(glb.bounds[1][2] - glb.bounds[0][2]), 1e-4)
            yaw_matrix_res = estimate_mesh_yaw_and_matrix(norm_verts, target_height=mesh_h)
            canon_mat = np.array(yaw_matrix_res.get("mesh_raw_to_canonical"), dtype=np.float64)
            glb.apply_transform(canon_mat)
            extract_meta["posture_normalized"] = True
            extract_meta["yaw_correction_deg"] = yaw_matrix_res.get("yaw_correction_deg", 0.0)
            extract_meta["pitch_correction_deg"] = yaw_matrix_res.get("pitch_correction_deg", 0.0)
            extract_meta["roll_correction_deg"] = yaw_matrix_res.get("roll_correction_deg", 0.0)
            extract_meta["plumb_y_offset"] = yaw_matrix_res.get("plumb_y_offset", 0.0)
            extract_meta["plumb_x_offset"] = yaw_matrix_res.get("plumb_x_offset", 0.0)
            print(f"[Extract] Canonically posture-normalized GLB preview: yaw={extract_meta['yaw_correction_deg']:.2f}°, pitch={extract_meta['pitch_correction_deg']:.2f}°, roll={extract_meta['roll_correction_deg']:.2f}°.")
        except Exception as _norm_exc:
            print(f"[Extract] Warning applying canonical posture normalization: {_norm_exc}")

        # Attach fallback calibrated Normal/AO maps only if AAA GPU baker was not used
        if not used_aaa_baker:
            try:
                if hasattr(glb, "visual") and getattr(glb.visual, "material", None) is not None:
                    mat = glb.visual.material
                    base_tex = getattr(mat, "baseColorTexture", None)
                    if base_tex is not None:
                        normal_tex = generate_pbr_normal_map(base_tex, strength=0.45)
                        if normal_tex is not None:
                            mat.normalTexture = normal_tex
                        else:
                            extract_meta["normal_source"] = "none"
                        ao_tex = generate_pbr_ao_map(base_tex)
                        if ao_tex is not None:
                            mat.occlusionTexture = ao_tex
                        else:
                            extract_meta["ao_source"] = "none"
                        print("[Extract] Attached fallback calibrated Tangent Normal Map and AO to GLB material.")
                    else:
                        extract_meta["normal_source"] = "none"
                        extract_meta["ao_source"] = "none"
                else:
                    extract_meta["normal_source"] = "none"
                    extract_meta["ao_source"] = "none"
            except Exception as _pbr_exc:
                extract_meta["normal_source"] = "none"
                extract_meta["ao_source"] = "none"
                print(f"[Extract] Warning generating fallback PBR normal/AO maps: {_pbr_exc}")

        quality_gate = validate_extracted_glb(glb, texture_size_requested=int(texture_size))
        out_glb = os.path.join(TMP_DIR, f"result_{int(time.time()*1000)}.glb")
        meta_path = f"{out_glb}.meta.json"
        with _active_tmp_paths.track(state_path, out_glb, meta_path):
            # Export lossless PNG PBR textures inside GLB so Web preview, Blender and Unity keep identical full quality
            glb.export(out_glb, extension_webp=False)
            _write_extract_sidecar(out_glb, extract_meta, quality_gate)
            _enforce_tmp_quota_safe((state_path, out_glb, meta_path))
        _finish_progress()
        return FileData(path=out_glb)
    finally:
        del mesh
        _release_host_ram()


@app.get("/api/extract_meta")
async def api_extract_meta(glb_path: str = ""):
    """Return `.meta.json` extraction telemetry for a GLB file, or explicit `unavailable` status."""
    try:
        resolved = _resolve_glb_input(glb_path)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)

    sidecar_path = f"{resolved}.meta.json"
    if os.path.isfile(sidecar_path):
        try:
            with open(sidecar_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return JSONResponse({"available": True, **data})
        except Exception:
            pass

    parent_dir = os.path.dirname(resolved)
    if os.path.isdir(parent_dir):
        for fname in sorted(os.listdir(parent_dir)):
            if fname.endswith("_manifest.json"):
                try:
                    with open(os.path.join(parent_dir, fname), "r", encoding="utf-8") as f:
                        mdata = json.load(f)
                    rep = mdata.get("extraction_report") if isinstance(mdata, dict) else None
                    if isinstance(rep, dict):
                        return JSONResponse({"available": True, **rep})
                except Exception:
                    pass

    return JSONResponse({
        "available": False,
        "status": "unavailable",
        "baker_tier": "unavailable",
        "degraded": None,
        "reason": "sidecar .meta.json scaduto o non trovato",
    })

@app.get("/api/models")
async def api_list_models():
    """List 3D models available in exports/ and tmp/ for gallery carousel."""
    models = []
    seen = set()
    
    # Check exports/ recursively (supports exports/<model>/{unity,blender}/ and flat legacy exports)
    if os.path.exists(EXPORTS_DIR):
        abs_exp = os.path.abspath(EXPORTS_DIR)
        for root_dir, _, files in os.walk(abs_exp):
            for fname in sorted(files):
                if fname.lower().endswith((".glb", ".gltf")):
                    fpath = os.path.join(root_dir, fname)
                    rel = os.path.relpath(fpath, abs_exp).replace("\\", "/")
                    try:
                        st = os.stat(fpath)
                        models.append({
                            "id": rel,
                            "name": fname,
                            "rel_path": f"exports/{rel}",
                            "url": f"/exports/{rel}",
                            "size_bytes": st.st_size,
                            "modified": st.st_mtime,
                            "source": "exports"
                        })
                        seen.add(rel)
                    except OSError:
                        pass
        models.sort(key=lambda m: m.get("modified", 0), reverse=True)
                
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
                        help="Enable low-VRAM mode (default: enabled): models lazy-load to GPU per stage.")
    parser.add_argument("--no_low_vram", action="store_true",
                        help="Disable low-VRAM mode and keep pipeline models resident on GPU (>=24GB VRAM).")
    parser.add_argument("--bg_init", action="store_true",
                        help="Initialize/download models in a background thread so UI starts immediately.")
    parser.add_argument("--host", type=str, default=os.environ.get("GRADIO_SERVER_NAME", "0.0.0.0"),
                        help="Server bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("GRADIO_SERVER_PORT", "7860")),
                        help="Server bind port (default: 7860)")
    parser.add_argument("--share", action="store_true",
                        help="Enable Gradio public share link.")
    args, remaining = parser.parse_known_args()
    if args.no_low_vram:
        LOW_VRAM = False
    elif args.low_vram:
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
    
    start_background_tmp_gc(
        TMP_DIR,
        max_age_sec=DEFAULT_TMP_MAX_AGE_SEC,
        max_mb=DEFAULT_TMP_MAX_MB,
        interval_sec=DEFAULT_TMP_GC_INTERVAL_SEC,
        protect_recent_sec=DEFAULT_TMP_PROTECT_RECENT_SEC,
        extra_dirs=("/tmp/gradio",),
        get_protected=_active_tmp_paths.snapshot,
        keep_dirs=(PROGRESS_DIR,),
        lock=_tmp_gc_lock,
    )

    app.launch(server_name=args.host, server_port=args.port, show_error=True, share=args.share, allowed_paths=[TMP_DIR, EXPORTS_DIR])