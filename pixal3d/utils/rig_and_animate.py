"""
Python wrapper around headless Blender for Pixal3D auto-rigging,
procedural animation baking, and direct Unity (.fbx) + Blender (.blend) export.
"""

import glob
import json
import os
import shutil
import subprocess
from typing import Dict, Optional


VALID_RIG_TYPES = ("humanoid", "prop")
VALID_ANIMATIONS = ("walk", "run", "idle", "jump", "wave", "spin")


def find_blender_executable() -> Optional[str]:
    """Locate Blender binary via BLENDER_PATH, PATH, or standard install directories."""
    env_path = os.environ.get("BLENDER_PATH", "").strip()
    if env_path and os.path.isfile(env_path):
        return env_path

    which_path = shutil.which("blender")
    if which_path:
        return which_path

    if os.name == "nt":
        candidates = glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe")
        if candidates:
            candidates.sort(reverse=True)
            return candidates[0]
    else:
        for candidate in ("/opt/blender/blender", "/usr/local/bin/blender", "/usr/bin/blender"):
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate

    return None


def run_rig_and_animate(
    input_glb: str,
    output_dir: str,
    exports_dir: Optional[str] = None,
    prefix: str = "pixal3d_asset",
    rig_type: str = "humanoid",
    animation: str = "walk",
    timeout: int = 180,
) -> Dict:
    """Run headless Blender to rig, animate, and export GLB / Unity FBX / BLEND."""
    if rig_type not in VALID_RIG_TYPES:
        raise ValueError(f"Unsupported rig_type '{rig_type}'. Must be one of {VALID_RIG_TYPES}.")
    if animation not in VALID_ANIMATIONS:
        raise ValueError(f"Unsupported animation '{animation}'. Must be one of {VALID_ANIMATIONS}.")
    if not os.path.isfile(input_glb):
        raise FileNotFoundError(f"Input GLB does not exist: {input_glb}")

    blender_bin = find_blender_executable()
    if not blender_bin:
        raise FileNotFoundError(
            "Blender executable not found. Install Blender or set BLENDER_PATH environment variable."
        )

    pipeline_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_rig_pipeline.py")
    if not os.path.isfile(pipeline_script):
        raise FileNotFoundError(f"Missing Blender pipeline script: {pipeline_script}")

    os.makedirs(output_dir, exist_ok=True)
    cmd = [
        blender_bin,
        "--background",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        pipeline_script,
        "--",
        "--input_glb",
        os.path.abspath(input_glb),
        "--output_dir",
        os.path.abspath(output_dir),
        "--prefix",
        prefix,
        "--rig_type",
        rig_type,
        "--animation",
        animation,
    ]

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        stderr_tail = (proc.stderr or "")[-1500:]
        stdout_tail = (proc.stdout or "")[-1500:]
        raise RuntimeError(
            f"Blender rigging failed (exit code {proc.returncode}).\n"
            f"STDOUT:\n{stdout_tail}\nSTDERR:\n{stderr_tail}"
        )

    expected_files = {
        "animated_glb": os.path.abspath(os.path.join(output_dir, f"{prefix}_animated.glb")),
        "unity_fbx": os.path.abspath(os.path.join(output_dir, f"{prefix}_unity.fbx")),
        "blender_blend": os.path.abspath(os.path.join(output_dir, f"{prefix}_blender.blend")),
        "manifest": os.path.abspath(os.path.join(output_dir, f"{prefix}_manifest.json")),
    }
    for key, fpath in expected_files.items():
        if not os.path.isfile(fpath) or os.path.getsize(fpath) == 0:
            raise RuntimeError(f"Expected Blender export '{key}' missing or empty: {fpath}")

    manifest_data = {}
    try:
        with open(expected_files["manifest"], "r", encoding="utf-8") as f:
            manifest_data = json.load(f)
    except Exception:
        pass

    result_paths = dict(expected_files)
    if exports_dir:
        os.makedirs(exports_dir, exist_ok=True)
        abs_out = os.path.abspath(output_dir)
        abs_exp = os.path.abspath(exports_dir)
        if abs_out != abs_exp:
            for key in ("animated_glb", "unity_fbx", "blender_blend", "manifest"):
                dst = os.path.join(abs_exp, os.path.basename(expected_files[key]))
                shutil.copy2(expected_files[key], dst)
                result_paths[key] = dst

    result_paths["manifest_data"] = manifest_data
    return result_paths
