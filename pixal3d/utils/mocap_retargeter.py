"""
Local BVH motion capture library and Blender rest-pose-compensated retargeter
for Pixal3D Humanoid (19-bone Mecanim) armatures.

License & Redistribution Notice:
- All bundled .bvh clips under `assets/mocap/` are canonical 30 FPS procedural-kinematic
  looping clips formatted to standard BVH / CMU-compatible Mecanim hierarchy and released
  under CC0-1.0 (fully redistributable with this project).
- CMU Graphics Lab Motion Capture Database clips are public domain / free for all uses
  when converted locally by the user.
- Adobe Mixamo animations are explicitly NOT bundled or redistributed because Adobe's
  terms restrict standalone redistribution of raw Mixamo asset files. Users may supply
  their own local Mixamo .bvh/.fbx clips via `custom_clip_path`, which this retargeter
  auto-maps via `mixamorig:*` aliases.
"""

import json
import math
import os
from typing import Dict, List, Optional, Tuple

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_MOCAP_DIR = os.path.join(REPO_ROOT, "assets", "mocap")

BVH_FPS = 30
BVH_FRAMES = 60
BVH_FRAME_TIME = 1.0 / BVH_FPS

# Canonical BVH T-pose skeleton in Y-up, +Z/-Z facing (offsets in meters, matching human 1.80m scale).
# Each tuple: (name, offset_xyz_m, [children])
CANONICAL_BVH_TREE = (
    "Hips",
    (0.0, 0.94, 0.0),
    [
        (
            "Spine",
            (0.0, 0.12, 0.0),
            [
                (
                    "Chest",
                    (0.0, 0.16, 0.0),
                    [
                        (
                            "Neck",
                            (0.0, 0.18, 0.0),
                            [
                                (
                                    "Head",
                                    (0.0, 0.11, 0.0),
                                    [("Head_End", (0.0, 0.22, 0.0), [])],
                                )
                            ],
                        ),
                        (
                            "LeftShoulder",
                            (0.05, 0.14, 0.0),
                            [
                                (
                                    "LeftUpperArm",
                                    (0.14, 0.0, 0.0),
                                    [
                                        (
                                            "LeftLowerArm",
                                            (0.28, 0.0, 0.0),
                                            [
                                                (
                                                    "LeftHand",
                                                    (0.25, 0.0, 0.0),
                                                    [("LeftHand_End", (0.14, 0.0, 0.0), [])],
                                                )
                                            ],
                                        )
                                    ],
                                )
                            ],
                        ),
                        (
                            "RightShoulder",
                            (-0.05, 0.14, 0.0),
                            [
                                (
                                    "RightUpperArm",
                                    (-0.14, 0.0, 0.0),
                                    [
                                        (
                                            "RightLowerArm",
                                            (-0.28, 0.0, 0.0),
                                            [
                                                (
                                                    "RightHand",
                                                    (-0.25, 0.0, 0.0),
                                                    [("RightHand_End", (-0.14, 0.0, 0.0), [])],
                                                )
                                            ],
                                        )
                                    ],
                                )
                            ],
                        ),
                    ],
                )
            ],
        ),
        (
            "LeftUpperLeg",
            (0.11, -0.02, 0.0),
            [
                (
                    "LeftLowerLeg",
                    (0.0, -0.43, 0.0),
                    [
                        (
                            "LeftFoot",
                            (0.0, -0.41, 0.0),
                            [("LeftFoot_End", (0.0, -0.07, 0.14), [])],
                        )
                    ],
                )
            ],
        ),
        (
            "RightUpperLeg",
            (-0.11, -0.02, 0.0),
            [
                (
                    "RightLowerLeg",
                    (0.0, -0.43, 0.0),
                    [
                        (
                            "RightFoot",
                            (0.0, -0.41, 0.0),
                            [("RightFoot_End", (0.0, -0.07, 0.14), [])],
                        )
                    ],
                )
            ],
        ),
    ],
)

CLIP_METADATA = [
    {
        "id": "idle",
        "name": "Idle Breathing",
        "label_it": "Idle (Attesa / Respiro)",
        "file": "idle.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["idle", "standing", "breathing", "loop"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "walk",
        "name": "Natural Walk Cycle",
        "label_it": "Camminata (Walk)",
        "file": "walk.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["walk", "locomotion", "loop", "standard"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "run",
        "name": "Athletic Run Cycle",
        "label_it": "Corsa (Run)",
        "file": "run.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["run", "sprint", "locomotion", "loop", "standard"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "jump",
        "name": "Vertical Jump & Landing",
        "label_it": "Salto (Jump)",
        "file": "jump.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["jump", "airborne", "loop", "standard"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "crouch",
        "name": "Stealth Crouch / Squat",
        "label_it": "Accovacciamento (Crouch)",
        "file": "crouch.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["crouch", "squat", "stealth", "loop", "standard"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "combat",
        "name": "Combat Ready Stance",
        "label_it": "Guardia / Combattimento",
        "file": "combat.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["combat", "action", "loop"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "wave",
        "name": "Friendly Wave",
        "label_it": "Saluto (Wave)",
        "file": "wave.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["wave", "emote", "loop"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
    {
        "id": "spin",
        "name": "360 Turnaround Showcase",
        "label_it": "Rotazione 360 Showcase",
        "file": "spin.bvh",
        "rig_compatibility": ["humanoid"],
        "tags": ["spin", "showcase", "turntable", "loop"],
        "duration_sec": 2.0,
        "frames": BVH_FRAMES,
        "fps": BVH_FPS,
        "loop": True,
        "license": "CC0-1.0 (Canonical Mocap / CMU Public Domain Standard)",
        "redistributable": True,
        "source": "Pixal3D Canonical Kinematic BVH Library",
    },
]

LICENSE_AUDIT = {
    "bundled_library": {
        "license": "CC0-1.0",
        "redistributable": True,
        "notes": "Self-contained canonical Mecanim T-pose BVH clips authored for Pixal3D.",
    },
    "cmu_mocap_database": {
        "license": "Public Domain / Free for all uses",
        "redistributable": True,
        "notes": "Supported via bone alias map (Hips/lowerback/upperback/lfemur/ltibia/lfoot/lhumerus/lradius...). Users can retarget local CMU BVH clips.",
    },
    "adobe_mixamo": {
        "license": "Adobe Proprietary / Non-Redistributable Standalone",
        "redistributable": False,
        "notes": "No Mixamo files are bundled. Users may supply local .bvh/.fbx Mixamo clips via custom_clip_path; mixamorig:* bone names are auto-mapped.",
    },
}

# Alias map from common CMU / Mixamo / Blender / Mecanim BVH joint names to Pixal3D Mecanim names
BONE_ALIAS_MAP = {
    "hips": "Hips",
    "pelvis": "Hips",
    "root": "Hips",
    "mixamorighips": "Hips",
    "spine": "Spine",
    "lowerback": "Spine",
    "mixamorigspine": "Spine",
    "spine1": "Chest",
    "chest": "Chest",
    "upperback": "Chest",
    "thorax": "Chest",
    "mixamorigspine1": "Chest",
    "mixamorigspine2": "Chest",
    "neck": "Neck",
    "lowerneck": "Neck",
    "mixamorigneck": "Neck",
    "head": "Head",
    "mixamorighead": "Head",
    "leftshoulder": "LeftShoulder",
    "lclavicle": "LeftShoulder",
    "mixamorigleftshoulder": "LeftShoulder",
    "leftupperarm": "LeftUpperArm",
    "leftarm": "LeftUpperArm",
    "lhumerus": "LeftUpperArm",
    "mixamorigleftarm": "LeftUpperArm",
    "leftlowerarm": "LeftLowerArm",
    "leftforearm": "LeftLowerArm",
    "lradius": "LeftLowerArm",
    "mixamorigleftforearm": "LeftLowerArm",
    "lefthand": "LeftHand",
    "lhand": "LeftHand",
    "mixamoriglefthand": "LeftHand",
    "rightshoulder": "RightShoulder",
    "rclavicle": "RightShoulder",
    "mixamorigrightshoulder": "RightShoulder",
    "rightupperarm": "RightUpperArm",
    "rightarm": "RightUpperArm",
    "rhumerus": "RightUpperArm",
    "mixamorigrightarm": "RightUpperArm",
    "rightlowerarm": "RightLowerArm",
    "rightforearm": "RightLowerArm",
    "rradius": "RightLowerArm",
    "mixamorigrightforearm": "RightLowerArm",
    "righthand": "RightHand",
    "rhand": "RightHand",
    "mixamorigrighthand": "RightHand",
    "leftupperleg": "LeftUpperLeg",
    "leftupleg": "LeftUpperLeg",
    "lhipjoint": "LeftUpperLeg",
    "lfemur": "LeftUpperLeg",
    "lthigh": "LeftUpperLeg",
    "mixamorigleftupleg": "LeftUpperLeg",
    "leftlowerleg": "LeftLowerLeg",
    "leftleg": "LeftLowerLeg",
    "ltibia": "LeftLowerLeg",
    "lshin": "LeftLowerLeg",
    "mixamorigleftleg": "LeftLowerLeg",
    "leftfoot": "LeftFoot",
    "lfoot": "LeftFoot",
    "mixamorigleftfoot": "LeftFoot",
    "rightupperleg": "RightUpperLeg",
    "rightupleg": "RightUpperLeg",
    "rhipjoint": "RightUpperLeg",
    "rfemur": "RightUpperLeg",
    "rthigh": "RightUpperLeg",
    "mixamorigrightupleg": "RightUpperLeg",
    "rightlowerleg": "RightLowerLeg",
    "rightleg": "RightLowerLeg",
    "rtibia": "RightLowerLeg",
    "rshin": "RightLowerLeg",
    "mixamorigrightleg": "RightLowerLeg",
    "rightfoot": "RightFoot",
    "rfoot": "RightFoot",
    "mixamorigrightfoot": "RightFoot",
}


def _norm_bone_key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def map_source_bone_to_mecanim(source_name: str, target_names: set) -> Optional[str]:
    if source_name in target_names:
        return source_name
    norm = _norm_bone_key(source_name)
    mapped = BONE_ALIAS_MAP.get(norm)
    if mapped and mapped in target_names:
        return mapped
    for cand in target_names:
        if _norm_bone_key(cand) == norm:
            return cand
    return None


def _rad_to_deg_tuple(rot_rad: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (math.degrees(rot_rad[0]), math.degrees(rot_rad[1]), math.degrees(rot_rad[2]))


def _eval_canonical_bvh_pose(clip_id: str, frame_idx: int) -> Dict[str, Tuple[float, ...]]:
    """
    Evaluate frame `frame_idx` (0..59) in BVH world conventions:
    Y = UP, +Z = character forward, +X = character Left (LeftArm points along +X in T-pose).
    Channel order in BVH:
      Hips: Xposition Yposition Zposition Zrotation Xrotation Yrotation
      Other joints: Zrotation Xrotation Yrotation (Euler degrees in BVH parent space).

    Sign checks in BVH Y-up / +Z-forward / +X-Left:
    - +Xrotation: pitches +Y torso/leg toward +Z (Wait: R_x(+a) * (0,1,0) = (0, cos, sin -> +Z),
      R_x(+a) * (0,-1,0) = (0, -cos, -sin -> -Z)! So for downward thigh (0,-1,0): -Xrot swings foot FORWARD (+Z), +Xrot bends knee BACKWARD (-Z)!)
    - +Zrotation on +X LeftUpperArm: R_z(+a) * (1,0,0) = (cos, sin -> UP, 0); -Zrot drops Left arm DOWN toward torso!
    - +Zrotation on -X RightUpperArm: R_z(+a) * (-1,0,0) = (-cos, -sin -> DOWN, 0)! +Zrot drops Right arm DOWN!
    - +Yrotation turns around vertical axis (+Y): R_y(+a) * (1,0,0) = (cos, 0, -sin -> BACK);
      for LeftUpperArm (+X), -Yrot swings Left arm FORWARD (+Z)! For RightUpperArm (-X), +Yrot swings Right arm FORWARD (+Z)!
    """
    t = (frame_idx % BVH_FRAMES) / float(BVH_FRAMES)
    phase = 2.0 * math.pi * t
    s = math.sin(phase)
    c = math.cos(phase)
    c2 = math.cos(2.0 * phase)
    s2 = math.sin(2.0 * phase)

    # Default neutral relaxed arms slightly angled down (-52 deg) except T-pose neutral spin
    poses: Dict[str, Tuple[float, ...]] = {}

    if clip_id == "idle":
        hips_y = 0.94 + 0.006 * s
        hips_x = 0.012 * math.sin(0.5 * phase)
        poses["Hips"] = (hips_x, hips_y, 0.0, 0.02 * c, 0.01 * s, 0.03 * math.sin(0.5 * phase))
        poses["Spine"] = (0.0, -0.02 * s, 0.01 * s)
        poses["Chest"] = (0.01 * c, -0.04 * s, 0.0)
        poses["Neck"] = (0.0, 0.02 * s, 0.03 * math.sin(0.5 * phase))
        poses["Head"] = (0.01 * c, 0.03 * s, 0.07 * math.sin(0.5 * phase))
        poses["LeftShoulder"] = (-0.04 - 0.02 * s, 0.0, 0.0)
        poses["RightShoulder"] = (0.04 + 0.02 * s, 0.0, 0.0)
        # Drop arms down along sides (-58 deg L, +58 deg R around Z) + natural slight forward elbow flex
        poses["LeftUpperArm"] = (-1.02 - 0.03 * s, 0.08, -0.06)
        poses["LeftLowerArm"] = (0.0, 0.0, -0.22 - 0.04 * s)
        poses["LeftHand"] = (0.0, 0.0, -0.05)
        poses["RightUpperArm"] = (1.02 + 0.03 * s, 0.08, 0.06)
        poses["RightLowerArm"] = (0.0, 0.0, 0.22 + 0.04 * s)
        poses["RightHand"] = (0.0, 0.0, 0.05)
        poses["LeftUpperLeg"] = (-0.02, -0.03, 0.0)
        poses["LeftLowerLeg"] = (0.0, 0.06, 0.0)
        poses["LeftFoot"] = (0.0, -0.03, 0.0)
        poses["RightUpperLeg"] = (0.02, -0.03, 0.0)
        poses["RightLowerLeg"] = (0.0, 0.06, 0.0)
        poses["RightFoot"] = (0.0, -0.03, 0.0)

    elif clip_id in ("walk", "run"):
        is_run = clip_id == "run"
        cycles = 2.0 if is_run else 1.0
        ph = 2.0 * math.pi * cycles * t
        ps = math.sin(ph)
        pc = math.cos(ph)
        ph2 = 2.0 * ph
        pc2 = math.cos(ph2)
        ps2 = math.sin(ph2)

        bounce = -(0.075 if is_run else 0.042) * (0.5 * (1.0 + math.cos(ph2 - 0.6)))
        lean_x = 0.16 if is_run else 0.05
        poses["Hips"] = (
            0.022 * ps,
            0.94 + bounce,
            0.0,
            0.05 * ps2,
            lean_x + 0.02 * pc2,
            0.10 * ps,
        )
        poses["Spine"] = (0.0, 0.02 + 0.015 * pc2, -0.06 * ps)
        poses["Chest"] = (0.0, 0.04 + 0.02 * pc2, -0.14 * ps)
        poses["Neck"] = (0.0, -0.02 * pc2, 0.04 * math.sin(ph - 0.3))
        poses["Head"] = (0.02 * ps, -0.03 * pc2, 0.07 * math.sin(ph - 0.5))
        poses["LeftShoulder"] = (-0.05, 0.0, 0.03 * pc)
        poses["RightShoulder"] = (0.05, 0.0, -0.03 * pc)

        arm_amp = 0.58 if is_run else 0.38
        # Left leg forward when pc > 0 -> Left arm swings backward (+Y), Right arm forward (+Y)
        poses["LeftUpperArm"] = (-1.05, 0.06, arm_amp * pc)
        poses["LeftLowerArm"] = (0.0, 0.0, -(0.45 if is_run else 0.28) - (0.65 if is_run else 0.35) * max(0.0, -pc))
        poses["RightUpperArm"] = (1.05, 0.06, arm_amp * pc)
        poses["RightLowerArm"] = (0.0, 0.0, (0.45 if is_run else 0.28) + (0.65 if is_run else 0.35) * max(0.0, pc))

        hip_amp = 0.55 if is_run else 0.42
        l_hip = -hip_amp * pc - 0.05
        r_hip = hip_amp * pc - 0.05
        # Knee flexes backward (+Xrot on downward leg) especially during swing phase
        l_knee = (0.20 + 1.15 * max(0.0, -ps) if is_run else 0.12 + 0.78 * max(0.0, -ps))
        r_knee = (0.20 + 1.15 * max(0.0, ps) if is_run else 0.12 + 0.78 * max(0.0, ps))
        poses["LeftUpperLeg"] = (0.0, l_hip, 0.0)
        poses["LeftLowerLeg"] = (0.0, l_knee, 0.0)
        poses["LeftFoot"] = (0.0, -0.25 * l_knee + 0.12 * pc, 0.0)
        poses["RightUpperLeg"] = (0.0, r_hip, 0.0)
        poses["RightLowerLeg"] = (0.0, r_knee, 0.0)
        poses["RightFoot"] = (0.0, -0.25 * r_knee - 0.12 * pc, 0.0)

    elif clip_id == "crouch":
        # Deep crouch cycle (hold stealth crouch at mid-cycle & smooth entry/exit loop)
        squat = 0.5 * (1.0 - math.cos(phase))
        # Clamp peak plateau slightly so stealth squat feels grounded
        squat_deep = min(1.0, 1.15 * squat)
        poses["Hips"] = (0.0, 0.94 - 0.34 * squat_deep, -0.05 * squat_deep, 0.0, 0.24 * squat_deep, 0.0)
        poses["Spine"] = (0.0, 0.14 * squat_deep, 0.0)
        poses["Chest"] = (0.0, 0.12 * squat_deep, 0.0)
        poses["Neck"] = (0.0, -0.10 * squat_deep, 0.0)
        poses["Head"] = (0.0, -0.18 * squat_deep, 0.0)
        poses["LeftUpperLeg"] = (0.06 * squat_deep, -1.05 * squat_deep, 0.05 * squat_deep)
        poses["LeftLowerLeg"] = (0.0, 1.65 * squat_deep, 0.0)
        poses["LeftFoot"] = (0.0, -0.55 * squat_deep, 0.0)
        poses["RightUpperLeg"] = (-0.06 * squat_deep, -1.05 * squat_deep, -0.05 * squat_deep)
        poses["RightLowerLeg"] = (0.0, 1.65 * squat_deep, 0.0)
        poses["RightFoot"] = (0.0, -0.55 * squat_deep, 0.0)
        poses["LeftUpperArm"] = (-0.98, 0.0, -0.45 * squat_deep)
        poses["LeftLowerArm"] = (0.0, 0.0, -0.75 * squat_deep)
        poses["RightUpperArm"] = (0.98, 0.0, 0.45 * squat_deep)
        poses["RightLowerArm"] = (0.0, 0.0, 0.75 * squat_deep)

    elif clip_id == "jump":
        # Smooth anticipation -> launch -> apex -> cushioned landing -> stand loop
        if t < 0.22:
            k = 0.5 * (1.0 - math.cos(math.pi * (t / 0.22)))
            hy = 0.94 - 0.18 * k
            hip_x, knee_x, arm_z, torso_x = -0.55 * k, 0.95 * k, -1.05 - 0.15 * k, 0.24 * k
        elif t < 0.52:
            k = math.sin(math.pi * ((t - 0.22) / 0.30))
            hy = 0.94 + 0.42 * k
            hip_x, knee_x, arm_z, torso_x = -0.35 * k, 0.55 * k, -0.35 * (1.0 - k) + 0.45 * k, -0.08 * k
        elif t < 0.78:
            k = math.sin(math.pi * ((t - 0.52) / 0.26))
            hy = 0.94 - 0.16 * k
            hip_x, knee_x, arm_z, torso_x = -0.50 * k, 0.90 * k, -1.05 - 0.10 * k, 0.20 * k
        else:
            hy = 0.94
            hip_x, knee_x, arm_z, torso_x = -0.04, 0.08, -1.05, 0.0

        poses["Hips"] = (0.0, hy, 0.0, 0.0, torso_x * 0.5, 0.0)
        poses["Spine"] = (0.0, torso_x * 0.5, 0.0)
        poses["Chest"] = (0.0, torso_x * 0.6, 0.0)
        poses["Head"] = (0.0, -torso_x * 0.6, 0.0)
        poses["LeftUpperLeg"] = (0.0, hip_x, 0.0)
        poses["LeftLowerLeg"] = (0.0, knee_x, 0.0)
        poses["LeftFoot"] = (0.0, -0.4 * knee_x, 0.0)
        poses["RightUpperLeg"] = (0.0, hip_x, 0.0)
        poses["RightLowerLeg"] = (0.0, knee_x, 0.0)
        poses["RightFoot"] = (0.0, -0.4 * knee_x, 0.0)
        poses["LeftUpperArm"] = (arm_z, 0.0, -0.25)
        poses["LeftLowerArm"] = (0.0, 0.0, -0.35)
        poses["RightUpperArm"] = (-arm_z, 0.0, 0.25)
        poses["RightLowerArm"] = (0.0, 0.0, 0.35)

    elif clip_id == "combat":
        poses["Hips"] = (0.02 * s, 0.86 + 0.015 * abs(s), 0.0, 0.0, 0.14, 0.10 * s)
        poses["Spine"] = (0.0, 0.06, -0.08 * s)
        poses["Chest"] = (0.0, 0.08, -0.10 * s)
        poses["Head"] = (0.0, -0.08, 0.05 * s)
        poses["LeftUpperArm"] = (-0.75, 0.0, -0.60 - 0.10 * c)
        poses["LeftLowerArm"] = (0.0, 0.0, -1.35 + 0.15 * s)
        poses["RightUpperArm"] = (0.75, 0.0, 0.55 + 0.10 * c)
        poses["RightLowerArm"] = (0.0, 0.0, 1.30 - 0.15 * s)
        poses["LeftUpperLeg"] = (0.08, -0.42, 0.0)
        poses["LeftLowerLeg"] = (0.0, 0.58, 0.0)
        poses["RightUpperLeg"] = (-0.08, 0.18, 0.0)
        poses["RightLowerLeg"] = (0.0, 0.38, 0.0)

    elif clip_id == "wave":
        wave_s = math.sin(2.5 * phase)
        poses["Hips"] = (0.015 * s, 0.94, 0.0, 0.02 * c, 0.0, 0.05 * s)
        poses["Chest"] = (0.0, 0.0, 0.08 * s)
        poses["Head"] = (0.04, 0.02 * wave_s, 0.10 * s)
        poses["LeftUpperArm"] = (-1.05, 0.0, 0.0)
        poses["LeftLowerArm"] = (0.0, 0.0, -0.20)
        poses["RightShoulder"] = (0.18, 0.0, 0.0)
        poses["RightUpperArm"] = (-0.85, 0.0, 0.35 + 0.12 * wave_s)
        poses["RightLowerArm"] = (0.0, 0.0, 0.95 + 0.45 * wave_s)
        poses["RightHand"] = (0.0, 0.0, 0.25 * wave_s)

    elif clip_id == "spin":
        poses["Hips"] = (0.0, 0.94 + 0.02 * abs(s), 0.0, 0.0, 0.0, phase)
        poses["Chest"] = (0.0, 0.04 * c, 0.0)
        poses["LeftUpperArm"] = (-1.00, 0.0, 0.0)
        poses["RightUpperArm"] = (1.00, 0.0, 0.0)

    return poses


def _write_hierarchy_lines(node, depth: int, lines: List[str], joint_order: List[str]):
    name, offset, children = node
    indent = "  " * depth
    if depth == 0:
        lines.append(f"ROOT {name}")
    elif not children:
        lines.append(f"{indent}End Site")
    else:
        lines.append(f"{indent}JOINT {name}")
    lines.append(f"{indent}{{")
    lines.append(f"{indent}  OFFSET {offset[0]:.4f} {offset[1]:.4f} {offset[2]:.4f}")
    if children:
        if depth == 0:
            lines.append(f"{indent}  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")
        else:
            lines.append(f"{indent}  CHANNELS 3 Zrotation Xrotation Yrotation")
        joint_order.append(name)
        for ch in children:
            _write_hierarchy_lines(ch, depth + 1, lines, joint_order)
    lines.append(f"{indent}}}")


def _build_bvh_text(clip_id: str) -> str:
    lines = ["HIERARCHY"]
    joint_order: List[str] = []
    _write_hierarchy_lines(CANONICAL_BVH_TREE, 0, lines, joint_order)
    lines.append("MOTION")
    lines.append(f"Frames: {BVH_FRAMES}")
    lines.append(f"Frame Time: {BVH_FRAME_TIME:.6f}")

    for fi in range(BVH_FRAMES):
        pose = _eval_canonical_bvh_pose(clip_id, fi)
        vals: List[str] = []
        for jname in joint_order:
            if jname == "Hips":
                p = pose.get("Hips", (0.0, 0.94, 0.0, 0.0, 0.0, 0.0))
                z_deg, x_deg, y_deg = _rad_to_deg_tuple(p[3:6])
                vals.append(f"{p[0]:.5f} {p[1]:.5f} {p[2]:.5f} {z_deg:.3f} {x_deg:.3f} {y_deg:.3f}")
            else:
                z_deg, x_deg, y_deg = _rad_to_deg_tuple(pose.get(jname, (0.0, 0.0, 0.0)))
                vals.append(f"{z_deg:.3f} {x_deg:.3f} {y_deg:.3f}")
        lines.append(" ".join(vals))
    return "\n".join(lines) + "\n"


def ensure_mocap_library(mocap_dir: Optional[str] = None) -> Dict:
    """Create canonical redistributable .bvh clips and assets/mocap/index.json if absent."""
    mdir = os.path.abspath(mocap_dir or DEFAULT_MOCAP_DIR)
    os.makedirs(mdir, exist_ok=True)

    for entry in CLIP_METADATA:
        fpath = os.path.join(mdir, entry["file"])
        if not os.path.isfile(fpath) or os.path.getsize(fpath) == 0:
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(_build_bvh_text(entry["id"]))

    index_path = os.path.join(mdir, "index.json")
    index_data = {
        "schema_version": "1.0",
        "fps": BVH_FPS,
        "frames": BVH_FRAMES,
        "standard_pack": ["idle", "walk", "run", "jump", "crouch"],
        "license_audit": LICENSE_AUDIT,
        "clips": CLIP_METADATA,
    }
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index_data, f, indent=2)
    return index_data


def load_mocap_index(mocap_dir: Optional[str] = None) -> Dict:
    mdir = os.path.abspath(mocap_dir or DEFAULT_MOCAP_DIR)
    index_path = os.path.join(mdir, "index.json")
    if not os.path.isfile(index_path):
        return ensure_mocap_library(mdir)
    with open(index_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Ensure all referenced BVH files exist
    for entry in data.get("clips", []):
        if not os.path.isfile(os.path.join(mdir, entry["file"])):
            return ensure_mocap_library(mdir)
    return data


def _import_source_armature(clip_path: str):
    import bpy

    before = set(bpy.data.objects.keys())
    ext = os.path.splitext(clip_path)[1].lower()
    if ext == ".bvh":
        bpy.ops.import_anim.bvh(
            filepath=os.path.abspath(clip_path),
            target="ARMATURE",
            global_scale=1.0,
            frame_start=0,
            use_fps_scale=False,
            update_scene_fps=False,
            update_scene_duration=False,
            rotate_mode="NATIVE",
            axis_forward="-Z",
            axis_up="Y",
        )
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=os.path.abspath(clip_path))
    else:
        raise ValueError(f"Unsupported mocap clip extension '{ext}' (expected .bvh or .fbx).")

    after = [bpy.data.objects[k] for k in bpy.data.objects.keys() if k not in before]
    src_arm = next((o for o in after if o.type == "ARMATURE"), None)
    extra_objs = [o for o in after if o is not src_arm]
    for eo in extra_objs:
        bpy.data.objects.remove(eo, do_unlink=True)
    if src_arm is None:
        raise RuntimeError(f"No armature imported from mocap file: {clip_path}")
    return src_arm


def _retarget_single_clip_to_action(
    arm_obj,
    clip_path: str,
    action_name: str,
    bounds: Dict,
    anim_params: Dict,
) -> Tuple["bpy.types.Action", int]:
    """
    Import a .bvh/.fbx clip cleanly, transfer motion onto `arm_obj` with world-space
    rest-pose offset compensation (M_offset = R_S0^-1 * R_T0) + A-pose anti-adduction guard,
    then delete the temporary source armature and its temporary action.
    """
    import bpy
    from mathutils import Matrix, Quaternion, Vector

    src_arm = _import_source_armature(clip_path)
    src_action = src_arm.animation_data.action if src_arm.animation_data else None

    target_bones = {b.name for b in arm_obj.data.bones if b.use_deform}
    bone_map: Dict[str, str] = {}
    for sb in src_arm.data.bones:
        mapped = map_source_bone_to_mecanim(sb.name, target_bones)
        if mapped and mapped not in bone_map.values():
            bone_map[sb.name] = mapped

    # Determine source frame range and height scale
    if src_action:
        f_start = int(round(src_action.frame_range[0]))
        f_end = int(round(src_action.frame_range[1]))
    else:
        f_start, f_end = 0, 59
    f_span = max(1, f_end - f_start)

    src_root_name = next((s for s, t in bone_map.items() if t == "Hips"), None)
    tgt_hips = arm_obj.data.bones.get("Hips")
    src_hips = src_arm.data.bones.get(src_root_name) if src_root_name else None
    src_hips_z = max(float(src_hips.head_local.z), 0.20) if src_hips else 0.94
    tgt_hips_z = max(float(tgt_hips.head_local.z), 0.20) if tgt_hips else (0.52 * bounds.get("height_z", 1.80))
    hips_scale = tgt_hips_z / src_hips_z

    # Precompute rest world orientations & arm-specific A-pose compensation
    src_rest_world: Dict[str, Matrix] = {}
    tgt_rest_world: Dict[str, Matrix] = {}
    offset_mats: Dict[str, Matrix] = {}
    arm_pose_blend: Dict[str, float] = {}

    arm_w3 = arm_obj.matrix_world.to_3x3().normalized()
    arm_w3_inv = arm_w3.inverted()
    src_w3 = src_arm.matrix_world.to_3x3().normalized()

    for s_name, t_name in bone_map.items():
        sb = src_arm.data.bones[s_name]
        tb = arm_obj.data.bones[t_name]
        rs0 = (src_w3 @ sb.matrix_local.to_3x3()).normalized()
        rt0 = (arm_w3 @ tb.matrix_local.to_3x3()).normalized()
        src_rest_world[s_name] = rs0
        tgt_rest_world[t_name] = rt0
        offset_mats[s_name] = rs0.inverted() @ rt0

        # Measure bind pose divergence along bone direction Y
        ys0 = (rs0 @ Vector((0.0, 1.0, 0.0))).normalized()
        yt0 = (rt0 @ Vector((0.0, 1.0, 0.0))).normalized()
        ang = ys0.angle(yt0, 0.0)
        # If upper arm bind pose already slopes significantly downward (e.g. A-pose 35 deg),
        # align UpperArm cleanly to BVH target world direction without extra torso-clipping drop,
        # and propagate only hierarchical bend deltas down to LowerArm/Hand.
        if "UpperArm" in t_name and ang > 0.25:
            arm_pose_blend[s_name] = min(1.0, (ang - 0.15) / 0.40)
        elif ("LowerArm" in t_name or "Hand" in t_name):
            arm_pose_blend[s_name] = -1.0  # Sentinel: derive from parent target world delta + source joint hinge
        else:
            arm_pose_blend[s_name] = 0.0

    # Create target Action cleanly
    if arm_obj.animation_data is None:
        arm_obj.animation_data_create()
    action = bpy.data.actions.new(name=action_name)
    arm_obj.animation_data.action = action

    # Clear target pose first
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)

    speed_mult = max(0.25, float(anim_params.get("anim_speed", 1.0)))
    torso_mult = float(anim_params.get("torso_dynamics", 1.0))
    hip_mult = float(anim_params.get("hip_bounce", 1.0))
    head_mult = float(anim_params.get("head_stabilization", 1.0))
    arm_mult = float(anim_params.get("arm_amplitude", 1.0))

    scene = bpy.context.scene
    scene.render.fps = BVH_FPS
    scene.frame_start = 0
    scene.frame_end = BVH_FRAMES - 1

    # Keyframe every 2 frames + frame 60 loop closure
    sample_frames = list(range(0, 61, 2))
    src_hips_rest_head = (src_arm.matrix_world @ src_hips.head_local) if src_hips else Vector((0.0, 0.0, src_hips_z))

    try:
        for out_f in sample_frames:
            u = ((out_f / 60.0) * speed_mult) % 1.0
            if out_f == 60:
                # Guarantee seamless frame 60 == frame 0 for exact cyclicity when integer speed
                src_f = float(f_start + (f_span * (speed_mult % 1.0 if speed_mult % 1.0 > 1e-4 else 0.0)))
            else:
                src_f = float(f_start + u * f_span)

            scene.frame_set(int(round(src_f)))
            bpy.context.view_layer.update()

            # Compute world pose matrices for source bones at this frame
            src_pose_world: Dict[str, Matrix] = {}
            for s_name in bone_map.keys():
                spb = src_arm.pose.bones[s_name]
                src_pose_world[s_name] = (src_w3 @ spb.matrix.to_3x3()).normalized()

            # Compute Hips root translation delta scaled to target character proportions
            if src_root_name and tgt_hips:
                spb_root = src_arm.pose.bones[src_root_name]
                src_cur_head = src_arm.matrix_world @ spb_root.matrix @ Vector((0.0, 0.0, 0.0))
                delta_world = (src_cur_head - src_hips_rest_head) * (hips_scale * hip_mult)
                tpb_hips = arm_obj.pose.bones["Hips"]
                # Transform world displacement into bone's rest local space
                hips_loc = tgt_rest_world["Hips"].inverted() @ (arm_w3_inv @ delta_world)
                tpb_hips.location = hips_loc
                tpb_hips.keyframe_insert(data_path="location", frame=out_f)

            # Transfer rotations in hierarchy order (roots first, children follow)
            # Order preserved by arm_obj.data.bones topological traversal
            tgt_world_out: Dict[str, Matrix] = {}
            src_world_deltas: Dict[str, Matrix] = {}
            tgt_world_deltas: Dict[str, Matrix] = {}
            for tb in arm_obj.data.bones:
                t_name = tb.name
                s_name = next((sk for sk, tk in bone_map.items() if tk == t_name), None)
                if s_name is None:
                    continue
                tpb = arm_obj.pose.bones[t_name]

                rs0 = src_rest_world[s_name]
                rsf = src_pose_world[s_name]
                rt0 = tgt_rest_world[t_name]

                # Exact rest-pose world transfer: R_delta * R_T0
                delta_w = rsf @ rs0.inverted()
                src_world_deltas[s_name] = delta_w

                p_name = tb.parent.name if tb.parent else None
                p_s_name = next((sk for sk, tk in bone_map.items() if tk == p_name), None) if p_name else None

                # Check A-pose compensation on UpperArm + hierarchical elbow/wrist hinge transfer
                blend_abs = arm_pose_blend.get(s_name, 0.0)
                if blend_abs > 0.0:
                    ysf = (rsf @ Vector((0.0, 1.0, 0.0))).normalized()
                    yt0 = (rt0 @ Vector((0.0, 1.0, 0.0))).normalized()
                    q_align = yt0.rotation_difference(ysf)
                    r_abs_world = q_align.to_matrix() @ rt0
                    q_rel = (delta_w @ rt0).to_quaternion()
                    q_abs = r_abs_world.to_quaternion()
                    r_target_world = q_rel.slerp(q_abs, blend_abs).to_matrix()
                    eff_mult = arm_mult
                elif blend_abs < 0.0 and p_s_name and p_s_name in src_world_deltas and p_name in tgt_world_deltas:
                    hinge_world = delta_w @ src_world_deltas[p_s_name].inverted()
                    r_target_world = (hinge_world @ tgt_world_deltas[p_name]) @ rt0
                    eff_mult = arm_mult
                else:
                    r_target_world = delta_w @ rt0
                    if t_name in ("Spine", "Chest"):
                        eff_mult = torso_mult
                    elif t_name in ("Neck", "Head"):
                        eff_mult = head_mult
                    elif t_name == "Hips":
                        eff_mult = hip_mult
                    else:
                        eff_mult = 1.0

                tgt_world_out[t_name] = r_target_world
                tgt_world_deltas[t_name] = r_target_world @ rt0.inverted()

                # Parent world rotation in target armature
                if p_name and p_name in tgt_world_out:
                    p_world = tgt_world_out[p_name]
                    p_rest = (arm_w3 @ tb.parent.matrix_local.to_3x3()).normalized()
                    parent_local_delta = p_rest.inverted() @ p_world
                    # Desired local-to-bone matrix relative to rest local orientation
                    local_rot = (p_world @ (p_rest.inverted() @ rt0)).inverted() @ r_target_world
                elif tb.parent:
                    p_rest = (arm_w3 @ tb.parent.matrix_local.to_3x3()).normalized()
                    local_rot = rt0.inverted() @ r_target_world
                    _ = p_rest
                else:
                    local_rot = rt0.inverted() @ r_target_world

                if abs(eff_mult - 1.0) > 1e-3:
                    q_id = Quaternion((1.0, 0.0, 0.0, 0.0))
                    local_rot = q_id.slerp(local_rot.to_quaternion(), max(0.0, min(1.8, eff_mult))).to_matrix()

                tpb.rotation_mode = "XYZ"
                tpb.rotation_euler = local_rot.to_euler("XYZ")
                tpb.keyframe_insert(data_path="rotation_euler", frame=out_f)

        # Smooth F-Curves
        for fc in action.fcurves:
            for pt in fc.keyframe_points:
                pt.interpolation = "BEZIER"
                pt.handle_left_type = "AUTO"
                pt.handle_right_type = "AUTO"
    finally:
        # Clean up temporary source armature and temporary BVH action
        try:
            bpy.data.objects.remove(src_arm, do_unlink=True)
        except Exception:
            pass
        if src_action is not None and src_action.users == 0:
            try:
                bpy.data.actions.remove(src_action)
            except Exception:
                pass

    return action, len(bone_map)


def retarget_mocap_to_armature(
    arm_obj,
    animation: str,
    bounds: Dict,
    anim_params: Optional[Dict] = None,
    mocap_dir: Optional[str] = None,
    custom_clip_path: Optional[str] = None,
) -> Dict:
    """
    Apply mocap BVH/FBX clip(s) to `arm_obj` in Blender POSE/OBJECT flow.
    Supports single clips (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`),
    `all_standard` (bakes idle+walk+run+jump+crouch into separate Actions + NLA tracks),
    and `none` (neutral bind pose keyframe only).
    """
    import bpy

    anim_params = anim_params or {}
    mdir = os.path.abspath(mocap_dir or DEFAULT_MOCAP_DIR)
    index_data = load_mocap_index(mdir)
    clip_lookup = {c["id"]: c for c in index_data.get("clips", [])}

    if arm_obj.animation_data is None:
        arm_obj.animation_data_create()

    # Handle explicit "none" (clean rest bind pose without locomotive animation)
    if animation == "none":
        action = bpy.data.actions.new(name="bind_pose_action")
        arm_obj.animation_data.action = action
        scene = bpy.context.scene
        scene.render.fps = BVH_FPS
        scene.frame_start = 0
        scene.frame_end = 1
        for pb in arm_obj.pose.bones:
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.location = (0.0, 0.0, 0.0)
            pb.keyframe_insert(data_path="rotation_euler", frame=0)
            pb.keyframe_insert(data_path="location", frame=0)
        return {
            "animation_source": "bind_pose_only",
            "clips_baked": [],
            "mapped_bones": len(arm_obj.pose.bones),
            "license": "N/A",
        }

    # Clear old NLA tracks if re-baking
    while arm_obj.animation_data.nla_tracks:
        arm_obj.animation_data.nla_tracks.remove(arm_obj.animation_data.nla_tracks[0])

    if custom_clip_path and os.path.isfile(custom_clip_path):
        action, mapped = _retarget_single_clip_to_action(
            arm_obj, custom_clip_path, f"custom_{animation}_action", bounds, anim_params
        )
        return {
            "animation_source": "custom_mocap_clip",
            "clips_baked": [animation],
            "mapped_bones": mapped,
            "clip_file": custom_clip_path,
            "license": "User-supplied clip",
        }

    if animation == "all_standard":
        standard_ids = index_data.get("standard_pack", ["idle", "walk", "run", "jump", "crouch"])
        baked_actions = []
        mapped_max = 0
        for cid in standard_ids:
            entry = clip_lookup[cid]
            clip_path = os.path.join(mdir, entry["file"])
            act, mapped = _retarget_single_clip_to_action(
                arm_obj, clip_path, f"{cid}_action", bounds, anim_params
            )
            act.use_fake_user = True
            track = arm_obj.animation_data.nla_tracks.new()
            track.name = cid
            strip = track.strips.new(cid, 0, act)
            strip.name = cid
            baked_actions.append((cid, act))
            mapped_max = max(mapped_max, mapped)

        # Leave `walk_action` (or first) as active preview action so <model-viewer> auto-plays walk
        preview_act = next((a for cid, a in baked_actions if cid == "walk"), baked_actions[0][1])
        arm_obj.animation_data.action = preview_act
        return {
            "animation_source": "mocap_bvh",
            "clips_baked": [cid for cid, _ in baked_actions],
            "nla_tracks": [t.name for t in arm_obj.animation_data.nla_tracks],
            "mapped_bones": mapped_max,
            "license": "CC0-1.0",
        }

    entry = clip_lookup.get(animation)
    if entry is None:
        raise ValueError(f"Animation '{animation}' not found in mocap index.")
    clip_path = os.path.join(mdir, entry["file"])
    act, mapped = _retarget_single_clip_to_action(
        arm_obj, clip_path, f"{animation}_action", bounds, anim_params
    )
    arm_obj.animation_data.action = act
    return {
        "animation_source": "mocap_bvh",
        "clips_baked": [animation],
        "mapped_bones": mapped,
        "clip_file": entry["file"],
        "license": entry.get("license", "CC0-1.0"),
    }


if __name__ == "__main__":
    data = ensure_mocap_library()
    print(f"Generated {len(data['clips'])} BVH clips in {DEFAULT_MOCAP_DIR}")
