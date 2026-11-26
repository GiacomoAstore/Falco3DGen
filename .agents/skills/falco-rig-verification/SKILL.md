---
name: falco-rig-verification
description: >-
  Multi-stage verification runbook for rigged and animated Falco3DGen exports across
  Blender deformation integrity checks, Unity 6 two-pass Mecanim verification, and
  Chrome Web UI E2E testing. Use whenever verifying rigging fixes, skinning quality,
  animation exports, or investigating visual mesh distortion in exported characters.
---

# Falco3DGen Rig & Animation Verification

Use this runbook after modifying rigging, skinning, animation retargeting, or export logic.
Never stop at static `quality_gate` or `avatarHuman=true`: both can pass on visually broken rigs.

## Step 1: Blender Deformation & Rig Integrity Check
1. Inspect the generated manifest (`rig_integrity` object) and/or run `compute_rig_deformation_integrity` inside Blender (`docker exec falco3d-pipeline blender --background --python-expr ...`) on the `.blend` export.
2. Verify all hard criteria pass:
   - `passed === true` (`errors.length === 0`)
   - `p99_stretch <= 1.80` and `edges_over_10x_count < 10` (or `max_stretch <= 12.0`) and `edges_over_5x_pct <= 0.25%`
   - `head_arm_bleed_pct <= 3.0%` (distal forearm/hand/finger bones in central cranial column)
   - `ankle_separation_pct >= 3.0%` and `max_peripheral_surface_dist_pct <= 4.2%`
   - No `bilateral_leg_component_split` (`>= 15%` L/R split inside the same connected leg component below `25% H`)
3. If `force_humanoid=true` was used on an unsuitable pose, confirm `quality_gate_passed === false` and `morphology_detection.pose_analysis` warnings are preserved honestly in the manifest.

## Step 2: Unity 6 Batch Verification (2-Pass Clean Template)
1. Always run `tests/test_phase_g0_unity_metrics.ps1` (never delete FBX files in-place inside a reused Unity `Library/`, which triggers `uds_commit filesystem error` on `6000.5.4f1`).
2. Confirm `FalcoPhaseGUnityVerifier` resolves muscles dynamically via `HumanTrait.MuscleName`:
   - `avatarValid === true`, `avatarHuman === true`, `mappedBones >= 19`
   - `Forearm Twist In-Out` (`muscles[43]/[52]`) reported separately from `Hand Down-Up` (`muscles[44]/[53]`).

## Step 3: Chrome Web UI E2E & Visual Frame Inspection
1. Prepare the browser automatically (never ask the user):
   `powershell -ExecutionPolicy Bypass -File scripts/ensure_browser_ready.ps1`
2. Verify `http://localhost:7860/app_config` (`models_ready: true`, `blender_available: true`).
3. Run the Chrome Web UI E2E flow (`tests/test_phase_f_lite_chrome_e2e.js` or interactive UI), check console errors, inspect warning toasts/badges, and visually inspect rendered/viewport animation frames before reporting completion.
