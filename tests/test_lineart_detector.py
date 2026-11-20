"""
Unit tests for Falco3DGen Line-Art & Monochrome Detector (Fase 1 updated).
Verifies:
1. Paperino-Felice.png -> LINEART_MONOCHROME with generic warning.
2. Flat-color anime -> PHOTO_COLOR with ZERO warning (must not trigger!).
3. Black & white photo -> PHOTO_GRAYSCALE with generic informational warning (not line-art).
4. Gray 3D render (clay) -> PHOTO_GRAYSCALE with generic informational warning.
5. White marble statue / black cat -> PHOTO_GRAYSCALE (rich tonal gradients).
6. Colored line-art (blueprint / colored lines on white) -> LINEART_COLORED with generic warning.
"""

import os
import sys
import unittest
import numpy as np
import cv2

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from Falco3DGen.utils.lineart_detector import (
    analyze_image_type,
    CLASSIFICATION_LINEART_MONOCHROME,
    CLASSIFICATION_LINEART_COLORED,
    CLASSIFICATION_PHOTO_COLOR,
    CLASSIFICATION_PHOTO_GRAYSCALE,
    CLASSIFICATION_SKETCH,
    GENERIC_MONOCHROME_WARNING,
)


class TestLineArtDetector(unittest.TestCase):

    def test_paperino_real_user_image(self):
        paperino_path = r"C:\Users\Utente\Downloads\Paperino-Felice.png"
        if not os.path.isfile(paperino_path):
            paperino_path = os.path.join(REPO_ROOT, "tmp", "paperino_ready_for_3d.png")

        if os.path.isfile(paperino_path):
            res = analyze_image_type(paperino_path)
            print(f"\n[Paperino Real] -> {res['classification']}, warning: {res['warning']}")
            self.assertTrue(res["is_lineart"])
            self.assertEqual(res["classification"], CLASSIFICATION_LINEART_MONOCHROME)
            self.assertEqual(res["warning"], GENERIC_MONOCHROME_WARNING)

    def test_flat_color_anime_must_not_trigger(self):
        # Anime characters have cel-shaded flat colors (yellow skin/hair, blue shirt, red ribbons)
        # with high contrast dark outlines. Must be classified as PHOTO_COLOR with NO warning!
        img = np.full((300, 300, 3), 255, dtype=np.uint8)
        # Fill yellow face
        cv2.circle(img, (150, 150), 80, (0, 215, 255), -1) # Yellow BGR
        # Fill blue clothing
        cv2.rectangle(img, (50, 230), (250, 300), (255, 100, 0), -1) # Blue BGR
        # Black outlines
        cv2.circle(img, (150, 150), 80, (0, 0, 0), 4)
        cv2.rectangle(img, (50, 230), (250, 300), (0, 0, 0), 4)

        res = analyze_image_type(img)
        print(f"[Flat-Color Anime] -> {res['classification']}, warning: {res['warning']}")
        self.assertFalse(res["is_lineart"])
        self.assertEqual(res["classification"], CLASSIFICATION_PHOTO_COLOR)
        self.assertIsNone(res["warning"])

    def test_black_and_white_photo(self):
        # B&W photography has continuous smooth tonal distribution from 0 to 255
        x = np.linspace(0, 255, 300, dtype=np.uint8)
        grad = np.tile(x, (300, 1))
        # Add texture / sinusoidal lighting
        sin_vals = (127.0 + 60.0 * np.sin(np.linspace(0, 10, 300))).astype(np.uint8)
        sinus = np.tile(sin_vals[:, None], (1, 300))
        bw_photo = cv2.addWeighted(grad, 0.6, sinus, 0.4, 0)
        img = cv2.cvtColor(bw_photo, cv2.COLOR_GRAY2BGR)

        res = analyze_image_type(img)
        print(f"[B&W Photo] -> {res['classification']}, warning: {res['warning']}")
        self.assertFalse(res["is_lineart"])
        self.assertEqual(res["classification"], CLASSIFICATION_PHOTO_GRAYSCALE)
        self.assertEqual(res["warning"], GENERIC_MONOCHROME_WARNING)

    def test_gray_clay_3d_render(self):
        # 3D clay render has a smooth shaded sphere in gray tones (80 to 220)
        img = np.full((300, 300, 3), 40, dtype=np.uint8) # Dark backdrop
        for r in range(100, 0, -2):
            shade = int(80 + (100 - r) * 1.4)
            cv2.circle(img, (150, 150), r, (shade, shade, shade), 2)

        res = analyze_image_type(img)
        print(f"[Gray 3D Render] -> {res['classification']}, warning: {res['warning']}")
        self.assertFalse(res["is_lineart"])
        self.assertEqual(res["classification"], CLASSIFICATION_PHOTO_GRAYSCALE)
        self.assertEqual(res["warning"], GENERIC_MONOCHROME_WARNING)

    def test_natural_monochrome_object_statue_or_cat(self):
        # White marble statue: highlight at 240, shadow at 60, rich continuous midtones
        y, x = np.ogrid[:300, :300]
        dist_from_center = np.sqrt((x - 150)**2 + (y - 150)**2)
        statue = np.clip(220 - dist_from_center * 1.2, 40, 235).astype(np.uint8)
        img = cv2.cvtColor(statue, cv2.COLOR_GRAY2BGR)

        res = analyze_image_type(img)
        print(f"[Marble Statue] -> {res['classification']}, warning: {res['warning']}")
        self.assertFalse(res["is_lineart"])
        self.assertEqual(res["classification"], CLASSIFICATION_PHOTO_GRAYSCALE)

    def test_colored_lineart_blueprint(self):
        # White paper with thin blue or red lines (architectural blueprint or manga draft)
        img = np.full((300, 300, 3), 255, dtype=np.uint8)
        # Thin blue lines (B=220, G=40, R=20)
        cv2.line(img, (20, 20), (280, 280), (220, 40, 20), 2)
        cv2.rectangle(img, (60, 60), (240, 240), (220, 40, 20), 2)
        cv2.circle(img, (150, 150), 50, (220, 40, 20), 2)

        res = analyze_image_type(img)
        print(f"[Colored Line-Art] -> {res['classification']}, warning: {res['warning']}")
        self.assertTrue(res["is_lineart"])
        self.assertEqual(res["classification"], CLASSIFICATION_LINEART_COLORED)
        self.assertEqual(res["warning"], GENERIC_MONOCHROME_WARNING)


if __name__ == "__main__":
    unittest.main()

