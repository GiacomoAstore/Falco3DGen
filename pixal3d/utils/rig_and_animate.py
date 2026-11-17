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


VALID_RIG_TYPES = ("auto", "humanoid", "prop")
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
    rig_type: str = "auto",
    animation: str = "walk",
    joints_data: Optional[Dict] = None,
    timeout: int = 180,
    force_humanoid: Optional[bool] = None,
    anim_params: Optional[Dict] = None,
    rebake_only: bool = False,
) -> Dict:
    """Run headless Blender to rig, animate, and export GLB / Unity FBX / BLEND."""
    if force_humanoid is True:
        rig_type = "humanoid"
    elif force_humanoid is False:
        rig_type = "prop"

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

    # 1. AI Morphology & Riggability Router
    morphology_info = {}
    resolved_rig_type = rig_type

    if force_humanoid is True or rig_type == "humanoid":
        resolved_rig_type = "humanoid"
        morphology_info = {
            "branch": "forced_humanoid",
            "policy": "user_override_humanoid",
            "reason": "Flag Umanoide abilitato dall'utente: forzata generazione e montaggio dello scheletro Mecanim a 19 ossa.",
            "can_rig": True
        }
        if joints_data is None:
            try:
                from pixal3d.rigging import estimate_humanoid_joints
                engine_res = estimate_humanoid_joints(input_glb)
                joints_data = engine_res.get("joints")
            except Exception as exc:
                print(f"[Rig & Animate] Joint estimation note: {exc}")
    elif force_humanoid is False or rig_type == "prop":
        resolved_rig_type = "prop"
        morphology_info = {
            "branch": "c",
            "policy": "user_override_prop",
            "reason": "Flag Umanoide disattivato dall'utente: esportazione come oggetto rigido statico senza scheletro.",
            "can_rig": False
        }
    elif rig_type == "auto":
        try:
            from pixal3d.rigging import estimate_humanoid_joints
            engine_res = estimate_humanoid_joints(input_glb)
            riggability = engine_res.get("riggability", {})
            can_rig = bool(riggability.get("can_rig", False))
            branch = riggability.get("branch", "c")
            morphology_info = {
                "branch": branch,
                "policy": riggability.get("policy", ""),
                "reason": riggability.get("reason", ""),
                "can_rig": can_rig,
                "pinned_limbs": riggability.get("pinned_limbs", []),
                "num_primary_limbs": riggability.get("num_primary_limbs", 0),
            }
            if can_rig and branch in ("a", "b"):
                resolved_rig_type = "humanoid"
                if joints_data is None:
                    joints_data = engine_res.get("joints")
            else:
                resolved_rig_type = "prop"
        except Exception as exc:
            print(f"[Rig & Animate] Auto-detection note: {exc}. Defaulting to humanoid.")
            resolved_rig_type = "humanoid"

    joints_file = None
    if joints_data and resolved_rig_type == "humanoid":
        joints_file = os.path.join(output_dir, f"{prefix}_joints.json")
        try:
            with open(joints_file, "w", encoding="utf-8") as jf:
                json.dump({"joints": joints_data}, jf, indent=2)
        except Exception:
            joints_file = None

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
        resolved_rig_type,
        "--animation",
        animation,
    ]
    if joints_file and os.path.isfile(joints_file):
        cmd.extend(["--joints_json", os.path.abspath(joints_file)])
    if anim_params:
        for p_name in ("anim_speed", "torso_dynamics", "hip_bounce", "head_stabilization", "arm_amplitude"):
            if p_name in anim_params and anim_params[p_name] is not None:
                cmd.extend([f"--{p_name}", str(float(anim_params[p_name]))])
    if rebake_only:
        cmd.append("--rebake_only")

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

    manifest_data["morphology_detection"] = morphology_info
    manifest_data["resolved_rig_type"] = resolved_rig_type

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
