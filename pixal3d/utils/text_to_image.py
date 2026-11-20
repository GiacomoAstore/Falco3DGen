"""
Zero-VRAM Text-to-Image generator for Falco3DGen's Text -> 3D pipeline stage.
Generates clean studio-lit reference images suitable for BiRefNet + Falco3DGen Image-to-3D.
"""

import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from PIL import Image


def build_3d_friendly_prompt(prompt: str, character_tpose: bool = True) -> str:
    clean = (prompt or "").strip()
    if not clean:
        raise ValueError("Text prompt cannot be empty.")

    if character_tpose:
        suffix = (
            "full body character standing upright in symmetrical A-pose, front view, "
            "clear separated arms and legs, studio lighting, clean plain solid white background, "
            "sharp silhouette, high detail 3D character turnaround reference, no ground shadow"
        )
    else:
        suffix = (
            "isolated single 3D object, centered three-quarter product view, studio lighting, "
            "clean plain solid white background, crisp PBR textures, high detail, no clutter"
        )
    return f"{clean}, {suffix}"


def _fetch_pollinations(full_prompt: str, seed: int, timeout: int, model: Optional[str] = "flux") -> bytes:
    encoded = urllib.parse.quote(full_prompt, safe="")
    model_param = f"&model={model}" if model else ""
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=1024&height=1024&seed={int(seed)}&nologo=true{model_param}"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"},
        method="GET",
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 402 and attempt == 0:
                body = e.read().decode('utf-8', errors='ignore')
                m = re.search(r'Retry after (\d+)s', body)
                if m:
                    wait_s = min(int(m.group(1)) + 1, 46)
                    time.sleep(wait_s)
                    continue
            raise


def _decode_and_save_png(raw_bytes: bytes, output_path: str) -> str:
    img = Image.open(io.BytesIO(raw_bytes))
    img = img.convert("RGB")
    parent = os.path.dirname(os.path.abspath(output_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def generate_image_from_text(
    prompt: str,
    output_path: str,
    character_tpose: bool = True,
    seed: int = 42,
    timeout: int = 45,
) -> str:
    """Generate a 1024x1024 PNG reference image from text with 0 MB local VRAM and zero paid credits."""
    full_prompt = build_3d_friendly_prompt(prompt, character_tpose=character_tpose)
    errors = []

    # Free, unlimited provider chain (no credit tokens or paid subscriptions required)
    providers = [
        ("Pollinations Flux", lambda: _fetch_pollinations(full_prompt, seed, timeout, model="flux")),
        ("Pollinations Turbo", lambda: _fetch_pollinations(full_prompt, seed, timeout, model="turbo")),
        ("Pollinations Default", lambda: _fetch_pollinations(full_prompt, seed, timeout, model=None)),
    ]

    for label, fn in providers:
        try:
            raw = fn()
            if raw and len(raw) > 1024:
                return _decode_and_save_png(raw, output_path)
            errors.append(f"{label}: Empty or truncated image response ({len(raw)} bytes)")
        except Exception as exc:
            errors.append(f"{label}: {exc}")

    raise RuntimeError(
        f"Text-to-Image generation failed across free providers: {'; '.join(errors)}. "
        "Please check internet connection or retry with an alternative prompt."
    )
