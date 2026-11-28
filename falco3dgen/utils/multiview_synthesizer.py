"""
Falco3DGen Automatic 360-Degree Multi-View Synthesizer (Zero123++ v1.2).

Synthesizes consistent multi-angle RGBA views from a single input image to eliminate
single-view blind-side hallucinations (Janus effect / blurred back) when fed into
`Falco3DGenMVImageTo3DPipeline`.

Zero123++ v1.2 official camera configuration:
- Output canvas: 640x960 (3 rows x 2 cols of 320x320 tiles in row-major order)
- Horizontal FOV: 30 deg (0.5235987756 rad)
- Poses (azimuth_deg, elevation_deg):
    Tile (0, 0) -> ( 30°, +20°)  front_right
    Tile (0, 1) -> ( 90°, -10°)  right
    Tile (1, 0) -> (150°, +20°)  back_right
    Tile (1, 1) -> (210°, -10°)  back
    Tile (2, 0) -> (270°, +20°)  left
    Tile (2, 1) -> (330°, -10°)  front_left
"""

import gc
import math
import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image


ZERO123_MODEL_ID = "sudo-ai/zero123plus-v1.2"
ZERO123_CUSTOM_PIPELINE = "sudo-ai/zero123plus-pipeline"
ZERO123_FOV_RAD = math.radians(30.0)

# Official 3x2 row-major tile metadata (640x960 grid -> 320x320 per tile)
ZERO123_TILES: List[Dict[str, Any]] = [
    {"row": 0, "col": 0, "name": "front_left",  "slot": None,    "azimuth": 30.0,  "elevation": 20.0},
    {"row": 0, "col": 1, "name": "left",        "slot": "left",  "azimuth": 90.0,  "elevation": -10.0},
    {"row": 1, "col": 0, "name": "back_left",   "slot": None,    "azimuth": 150.0, "elevation": 20.0},
    {"row": 1, "col": 1, "name": "back",        "slot": "back",  "azimuth": 210.0, "elevation": -10.0},
    {"row": 2, "col": 0, "name": "right",       "slot": "right", "azimuth": 270.0, "elevation": 20.0},
    {"row": 2, "col": 1, "name": "front_right", "slot": None,    "azimuth": 330.0, "elevation": -10.0},
]

_SYNTH_LOCK = threading.Lock()


def _tight_crop_rgba_110(rgba_img: Image.Image, target_size: int = 512) -> Image.Image:
    """
    Center and crop RGBA subject onto a square canvas with 1.1x padding,
    matching `Pixal3DImageTo3DPipeline.preprocess_image()` framing.
    """
    rgba = rgba_img.convert("RGBA")
    arr = np.array(rgba)
    alpha = arr[:, :, 3]
    coords = np.argwhere(alpha > int(0.8 * 255))
    if len(coords) < 16:
        coords = np.argwhere(alpha > 32)
    if len(coords) >= 16:
        y0, x0 = int(coords[:, 0].min()), int(coords[:, 1].min())
        y1, x1 = int(coords[:, 0].max()), int(coords[:, 1].max())
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        size = max(int(max(x1 - x0, y1 - y0) * 1.1), 32)
        half = size // 2
        cropped = rgba.crop((int(cx - half), int(cy - half), int(cx + (size - half)), int(cy + (size - half))))
    else:
        w, h = rgba.size
        size = max(w, h)
        cropped = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        cropped.paste(rgba, ((size - w) // 2, (size - h) // 2))

    if cropped.size != (target_size, target_size):
        cropped = cropped.resize((target_size, target_size), Image.Resampling.LANCZOS)
    return cropped


def _extract_rgba(image: Image.Image, rembg_model=None) -> Image.Image:
    """Ensure image has a clean foreground alpha mask."""
    if image.mode == "RGBA":
        alpha = np.array(image.getchannel(3))
        if int(alpha.min()) < 245:
            return image
    rgb = image.convert("RGB")
    if rembg_model is not None:
        orig_dev = None
        try:
            if hasattr(rembg_model, "model") and hasattr(rembg_model.model, "parameters"):
                orig_dev = next(rembg_model.model.parameters()).device
            if hasattr(rembg_model, "to"):
                rembg_model.to("cuda" if torch.cuda.is_available() else "cpu")
            out = rembg_model(rgb).convert("RGBA")
            arr = np.array(out)
            if np.count_nonzero(arr[:, :, 3] > 128) > (arr.shape[0] * arr.shape[1] * 0.005):
                return out
        finally:
            if orig_dev is not None and orig_dev.type == "cpu" and hasattr(rembg_model, "cpu"):
                rembg_model.cpu()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()

    # Fallback if image is already matted onto black canvas and rembg found nothing
    rgb_arr = np.array(rgb)
    alpha_fb = np.where(rgb_arr.max(axis=-1) > 12, 255, 0).astype(np.uint8)
    rgba_arr = np.dstack([rgb_arr, alpha_fb])
    return Image.fromarray(rgba_arr, mode="RGBA")


def _prepare_zero123_input(front_image: Image.Image, rembg_model=None, size: int = 512) -> Image.Image:
    """
    Prepare centered square RGBA image matted onto clean pure white (255, 255, 255)
    for Zero123++ v1.2 conditioning.
    """
    rgba = _extract_rgba(front_image, rembg_model=rembg_model)
    cropped = _tight_crop_rgba_110(rgba, target_size=size)
    white_bg = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    white_bg.alpha_composite(cropped)
    return white_bg.convert("RGB")


def _recover_backlit_shadow(tile_rgba: Image.Image, front_ref_rgb: Image.Image) -> Image.Image:
    """
    Soft studio albedo shadow recovery for Zero123++ synthesized tiles.
    When an input photo is backlit (e.g. bright sky behind bright armor), Zero123++ can cast
    very dark directional shadows onto the synthesized rear/side views. Gently lift L* in CIE-LAB
    to match studio albedo continuity without altering chrominance or specular highlights.
    """
    front_arr = np.array(front_ref_rgb.convert("RGB"), dtype=np.uint8)
    fg_front = front_arr.min(axis=-1) < 245
    front_lab = cv2.cvtColor(front_arr, cv2.COLOR_RGB2LAB)
    l_front = float(np.median(front_lab[:, :, 0][fg_front] if np.any(fg_front) else front_lab[:, :, 0]))

    arr = np.array(tile_rgba.convert("RGBA"), dtype=np.uint8)
    fg_tile = arr[:, :, 3] > 128
    if not np.any(fg_tile):
        return tile_rgba

    tile_lab = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2LAB)
    l_tile = float(np.median(tile_lab[:, :, 0][fg_tile]))

    if l_tile < 0.72 * l_front and l_tile > 8.0:
        target_l = min(0.85 * l_front, 210.0)
        num = math.log(max(target_l / 255.0, 1e-3))
        den = min(math.log(max(l_tile / 255.0, 1e-3)), -1e-3)
        gamma = float(np.clip(num / den, 0.45, 0.90))
        l_norm = tile_lab[:, :, 0].astype(np.float32) / 255.0
        l_lifted = np.clip((l_norm ** gamma) * 255.0, 0, 255).astype(np.uint8)
        tile_lab[:, :, 0] = np.where(fg_tile, l_lifted, tile_lab[:, :, 0])
        rgb_out = cv2.cvtColor(tile_lab, cv2.COLOR_LAB2RGB)
        arr[:, :, :3] = rgb_out
        return Image.fromarray(arr, mode="RGBA")
    return tile_rgba


def _postprocess_tile_to_rgba(
    tile_rgb: Image.Image,
    rembg_model=None,
    target_size: int = 1024,
    front_ref_rgb: Optional[Image.Image] = None,
) -> Image.Image:
    """Upscale, remove neutral studio background, recover deep shadows, and normalize to 1.1x square RGBA."""
    # Upscale 320x320 slightly to 512x512 before BiRefNet segmentation for crisper mask edges
    up = tile_rgb.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS)
    rgba = _extract_rgba(up, rembg_model=rembg_model)
    cropped = _tight_crop_rgba_110(rgba, target_size=target_size)
    if front_ref_rgb is not None:
        cropped = _recover_backlit_shadow(cropped, front_ref_rgb)
    return cropped


def synthesize_multiview_zero123plus(
    front_image: Image.Image,
    out_dir: str,
    rembg_model=None,
    seed: int = 42,
    num_inference_steps: int = 28,
    guidance_scale: float = 4.0,
    tile_target_size: int = 1024,
    device: str = "cuda",
) -> Dict[str, Any]:
    """
    Run Zero123++ v1.2 on a single front image, extract the 6 synthesized poses as cleanly
    matted 1.1x-framed RGBA PNGs, and release 100% of Zero123++ VRAM/RAM upon return.
    """
    from diffusers import DiffusionPipeline, EulerAncestralDiscreteScheduler

    os.makedirs(out_dir, exist_ok=True)
    t_start = time.perf_counter()

    with _SYNTH_LOCK:
        cond_img = _prepare_zero123_input(front_image, rembg_model=rembg_model, size=512)

        pipe = None
        grid_img = None
        try:
            print(f"[Zero123++] Loading '{ZERO123_MODEL_ID}' (fp16) for 360° synthesis...")
            pipe = DiffusionPipeline.from_pretrained(
                ZERO123_MODEL_ID,
                custom_pipeline=ZERO123_CUSTOM_PIPELINE,
                torch_dtype=torch.float16,
            )
            pipe.scheduler = EulerAncestralDiscreteScheduler.from_config(
                pipe.scheduler.config,
                timestep_spacing="trailing",
            )
            pipe.set_progress_bar_config(disable=True)
            pipe.to(device)

            gen = torch.Generator(device=device).manual_seed(int(seed))
            with torch.inference_mode():
                result = pipe(
                    cond_img,
                    num_inference_steps=int(num_inference_steps),
                    guidance_scale=float(guidance_scale),
                    generator=gen,
                )
            grid_img = result.images[0]
        finally:
            if pipe is not None:
                del pipe
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        w, h = grid_img.size
        if (w, h) != (640, 960):
            raise RuntimeError(f"Unexpected Zero123++ grid resolution {(w, h)}; expected (640, 960).")

        job_tag = uuid.uuid4().hex[:8]
        grid_fname = f"mv_synth_{job_tag}_grid.png"
        grid_path = os.path.abspath(os.path.join(out_dir, grid_fname))
        grid_img.save(grid_path)

        tile_w, tile_h = w // 2, h // 3  # 320 x 320
        all_views: List[Dict[str, Any]] = []
        slot_views: Dict[str, Dict[str, Any]] = {}

        # Move rembg to GPU once for batch matting all 6 tiles quickly, then restore CPU
        orig_rembg_dev = None
        if rembg_model is not None:
            try:
                if hasattr(rembg_model, "model") and hasattr(rembg_model.model, "parameters"):
                    orig_rembg_dev = next(rembg_model.model.parameters()).device
                if hasattr(rembg_model, "to"):
                    rembg_model.to(device)
            except Exception:
                orig_rembg_dev = None

        try:
            for meta in ZERO123_TILES:
                r, c = meta["row"], meta["col"]
                crop_box = (c * tile_w, r * tile_h, (c + 1) * tile_w, (r + 1) * tile_h)
                raw_tile = grid_img.crop(crop_box)
                rgba_tile = _postprocess_tile_to_rgba(
                    raw_tile,
                    rembg_model=rembg_model,
                    target_size=tile_target_size,
                    front_ref_rgb=cond_img,
                )
                fname = f"mv_synth_{job_tag}_{meta['name']}.png"
                fpath = os.path.abspath(os.path.join(out_dir, fname))
                rgba_tile.save(fpath)

                entry = {
                    "name": meta["name"],
                    "slot": meta["slot"],
                    "azimuth": float(meta["azimuth"]),
                    "elevation": float(meta["elevation"]),
                    "camera_angle_x": float(ZERO123_FOV_RAD),
                    "path": fpath,
                    "url": f"/tmp/{fname}",
                }
                all_views.append(entry)
                if meta["slot"] is not None:
                    slot_views[meta["slot"]] = entry
        finally:
            if rembg_model is not None and orig_rembg_dev is not None and orig_rembg_dev.type == "cpu":
                try:
                    rembg_model.cpu()
                except Exception:
                    pass
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        elapsed = time.perf_counter() - t_start
        print(f"[Zero123++] Synthesized 6 canonical 360° views in {elapsed:.2f}s (VRAM cleanly freed).")

        return {
            "views": [slot_views["right"], slot_views["back"], slot_views["left"]],
            "slot_views": slot_views,
            "all_views": all_views,
            "grid_path": grid_path,
            "grid_url": f"/tmp/{grid_fname}",
            "duration_sec": round(elapsed, 2),
        }
