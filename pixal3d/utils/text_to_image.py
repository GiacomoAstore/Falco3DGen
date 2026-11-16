"""
Zero-VRAM Text-to-Image generator for Pixal3D's Text -> 3D pipeline stage.
Generates clean studio-lit reference images suitable for BiRefNet + Pixal3D Image-to-3D.
"""

import io
import json
import os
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


def _fetch_pollinations(full_prompt: str, seed: int, timeout: int, use_flux: bool = True) -> bytes:
    encoded = urllib.parse.quote(full_prompt, safe="")
    model_param = "&model=flux" if use_flux else ""
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=1024&height=1024&seed={int(seed)}&nologo=true{model_param}"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Pixal3D/1.0)"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _fetch_hf_inference(full_prompt: str, timeout: int, token: str) -> bytes:
    url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
    payload = json.dumps({"inputs": full_prompt}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "Pixal3D/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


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
    """Generate a 1024x1024 PNG reference image from text with 0 MB local VRAM usage."""
    full_prompt = build_3d_friendly_prompt(prompt, character_tpose=character_tpose)
    errors = []

    hf_token: Optional[str] = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN")

    for label, fn in (
        ("Pollinations Flux", lambda: _fetch_pollinations(full_prompt, seed, timeout, use_flux=True)),
        ("Pollinations Default", lambda: _fetch_pollinations(full_prompt, seed, timeout, use_flux=False)),
    ):
        try:
            raw = fn()
            return _decode_and_save_png(raw, output_path)
        except Exception as exc:
            errors.append(f"{label}: {exc}")

    if hf_token:
        try:
            raw = _fetch_hf_inference(full_prompt, timeout, hf_token)
            return _decode_and_save_png(raw, output_path)
        except Exception as exc:
            errors.append(f"HF Inference: {exc}")

    raise RuntimeError(
        "Text-to-Image generation failed across online providers. "
        "Upload a reference image directly or check network/HF_TOKEN. Details: "
        + " | ".join(errors)
    )
