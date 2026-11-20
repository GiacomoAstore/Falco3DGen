"""
Falco3DGen Line-Art & Monochrome Input Detector (Fase 1).
Analyzes 2D reference images using multi-factor computer vision heuristics:
1. Saturation distribution & chromatic fill ratio.
2. Histogram bimodality & tonal gradient continuity (separating line-art from B&W photos / gray renders / marble statues / black cats).
3. Colored line-art detection (thin colored line drawings with empty fill).
4. Flat-color anime protection (ensuring cel-shaded colored art is never flagged as line-art).

Produces a non-blocking informational notice:
"Immagine monocromatica: il risultato potrebbe non avere colori."
"""

import os
from typing import Dict, Any, Union
import numpy as np
import cv2
from PIL import Image


CLASSIFICATION_PHOTO_COLOR = "PHOTO_COLOR"
CLASSIFICATION_LINEART_MONOCHROME = "LINEART_MONOCHROME"
CLASSIFICATION_LINEART_COLORED = "LINEART_COLORED"
CLASSIFICATION_PHOTO_GRAYSCALE = "PHOTO_GRAYSCALE"
CLASSIFICATION_SKETCH = "SKETCH"

GENERIC_MONOCHROME_WARNING = "Immagine monocromatica: il risultato potrebbe non avere colori."


def analyze_image_type(image_input: Union[str, np.ndarray, Image.Image]) -> Dict[str, Any]:
    """
    Analyzes an input image for chromatic saturation, tonal gradients, and drawing line structure.

    Args:
        image_input: File path, numpy array (BGR or RGB), or PIL Image.

    Returns:
        Dict with classification, metrics, and optional non-blocking warning.
    """
    if isinstance(image_input, str):
        if not os.path.isfile(image_input):
            raise FileNotFoundError(f"Image file not found: {image_input}")
        img = cv2.imread(image_input, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ValueError(f"Failed to read image with OpenCV: {image_input}")
    elif isinstance(image_input, Image.Image):
        img = np.array(image_input)
        if img.ndim == 3 and img.shape[2] == 3:
            img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        elif img.ndim == 3 and img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGRA)
    elif isinstance(image_input, np.ndarray):
        img = image_input.copy()
    else:
        raise TypeError(f"Unsupported image input type: {type(image_input)}")

    if img.ndim == 2:
        bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        alpha = None
    elif img.shape[2] == 4:
        bgr = img[:, :, :3]
        alpha = img[:, :, 3]
    else:
        bgr = img[:, :, :3]
        alpha = None

    h, w = bgr.shape[:2]
    total_pixels = h * w
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    # 1. Foreground extraction (detect canvas vs content)
    if alpha is not None:
        fg_mask = alpha > 15
    else:
        border_pixels = np.concatenate([
            gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]
        ])
        if np.mean(border_pixels > 240) > 0.70:
            fg_mask = gray < 245
        elif np.mean(border_pixels < 15) > 0.70:
            fg_mask = gray > 15
        else:
            fg_mask = np.ones((h, w), dtype=bool)

    if np.count_nonzero(fg_mask) < 20:
        fg_mask = np.ones((h, w), dtype=bool)

    fg_gray = gray[fg_mask]
    stroke_fraction = float(np.count_nonzero(fg_mask) / max(total_pixels, 1))

    # 2. Chromatic Saturation Analysis (HSV)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1].astype(np.float32) / 255.0
    fg_sat = sat[fg_mask]

    mean_sat = float(np.mean(fg_sat))
    color_pixel_pct = float(np.count_nonzero(fg_sat > 0.18) / max(len(fg_sat), 1))

    # 3. Tonal Continuity & Mid-Tone Spread
    mid_tone_pct = float(np.count_nonzero((fg_gray >= 70) & (fg_gray <= 210)) / max(len(fg_gray), 1))
    gray_std = float(np.std(fg_gray))

    # 4. Gradient Edge Density
    sobel_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    sobel_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad_mag = cv2.magnitude(sobel_x, sobel_y)
    fg_grad = grad_mag[fg_mask]
    edge_density = float(np.count_nonzero(fg_grad > 35.0) / max(len(fg_grad), 1))

    # 5. Classification Logic
    is_lineart = False
    warning = None

    # Check for colored line-art (thin colored strokes on white background, low fill fraction)
    if stroke_fraction < 0.12 and edge_density > 0.12:
        classification = CLASSIFICATION_LINEART_COLORED
        is_lineart = True
        warning = GENERIC_MONOCHROME_WARNING

    elif color_pixel_pct >= 0.08 or (mean_sat >= 0.15 and stroke_fraction >= 0.12):
        # Image contains filled chromatic content (e.g. flat color anime, photo)
        classification = CLASSIFICATION_PHOTO_COLOR
        is_lineart = False
        warning = None

    elif mid_tone_pct >= 0.22 or (gray_std > 50.0 and stroke_fraction > 0.35):
        # Grayscale photo, marble statue, clay render, or black cat with continuous lighting
        classification = CLASSIFICATION_PHOTO_GRAYSCALE
        is_lineart = False
        warning = GENERIC_MONOCHROME_WARNING

    elif mid_tone_pct < 0.15 and (edge_density > 0.04 or stroke_fraction < 0.35):
        # Monochromatic line-art / coloring book
        classification = CLASSIFICATION_LINEART_MONOCHROME
        is_lineart = True
        warning = GENERIC_MONOCHROME_WARNING

    else:
        # Low saturation sketch
        classification = CLASSIFICATION_SKETCH
        is_lineart = True
        warning = GENERIC_MONOCHROME_WARNING

    return {
        "classification": classification,
        "is_lineart": is_lineart,
        "mean_saturation": round(mean_sat, 4),
        "color_pixel_pct": round(color_pixel_pct, 4),
        "mid_tone_pct": round(mid_tone_pct, 4),
        "edge_density": round(edge_density, 4),
        "stroke_fraction": round(stroke_fraction, 4),
        "warning": warning,
    }
