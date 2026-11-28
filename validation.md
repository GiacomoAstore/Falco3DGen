# validation.md: validazione

Tre livelli. Eseguirli in quest'ordine; se uno fallisce, **non** passare al successivo.

## Livello 0: ossa obbligatorie (strato L1 di `layers.md`)
Lista: 21 ossa di `missing_bones.md`. Esito atteso: `REQUIRED_BONES: OK`. Se `MISSING` → `missing_bones.md`. **Nessuna clip viene creata finché non è OK.**

## Livello 1: controlli già presenti in Falco3DGen (usarli, non riscriverli)
| Controllo | Dove | Soglie |
|---|---|---|
| `rig_integrity` (`compute_rig_deformation_integrity()` in `blender_rig_pipeline.py`) | eseguito automaticamente in export e re-bake | `p99_stretch ≤ 1.80`; `edges_over_5x_pct ≤ 0.25%`; nessuno strappo (`max > 12` con `≥ 10` edge `> 10x`); `head_arm_bleed_pct ≤ 3.0%`; `ankle_separation_pct ≥ 3.0%`; `bilateral_leg_component_split` < 15%; `max_peripheral_surface_dist_pct ≤ 4.2%` |
| Manifest `quality_gate_passed` | `exports/<nome>/…/manifest.json` | deve essere `true` |
| `pose_severity` | `analyze_humanoid_pose_severity()` | se `extreme_pose` → prima Skeleton Studio |
| Joint interni | `sdf_clamping.py` | tutti `SDF ≤ 0` |
| Unity (lookup **per nome**) | `tests/unity/FalcoPhaseGUnityVerifier.cs`, `UNITY-CHECKLIST.md` | `avatarValid=true`, `mappedHumanBones` = 21 (base con Toes) / 51 (+dita) / 54 (+volto), twist < 75°, `allPassed=true` |
| Foot sliding (walk/run in place) | `compute_world_space_foot_sliding()` (`tests/test_phase_g0_metrics_contract.py`) | ≤ 15 mm sul ciclo in appoggio; loop ≤ 0.5° / ≤ 1.0 mm; 0 frame con penetrazione Z < -2.0 mm |
| Test unitari | `tests/test_phase2_humanoid_quality.py`, `tests/test_phase_e_hands_face_blendshapes.py`, `tests/test_phase3_mocap_animations.py` | tutti PASS |

Comandi (nel container):
```
docker exec falco3d-pipeline python -m unittest tests/test_phase2_humanoid_quality.py
docker exec falco3d-pipeline python -m unittest tests/test_phase3_mocap_animations.py
docker exec falco3d-pipeline python -m unittest tests/test_phase_e_hands_face_blendshapes.py
```

## Livello 2: controlli aggiuntivi sulle animazioni (script `bpy`)
Controlli che il software **non** fa ancora: iperestensione, limiti articolari, loop, piede sotto il suolo.
Da lanciare in headless sul `.blend` esportato (**solo se L1-L3 sono PASS**; output max 10 righe):
```
docker exec falco3d-pipeline blender --background exports/<nome>/blender/<nome>.blend --python tests/validate_anim_standard.py
```
(salvare lo script qui sotto come `tests/validate_anim_standard.py`; non è stato eseguito: adattarlo alla Blender 4.0.2 del container se serve.)

```python
import bpy, math

ARM_NAME = None     # None = prima armatura trovata
CLIPS = {           # nome action -> (frame_start, frame_end, loop)
    "walk": (0, 24, True),
    "run":  (0, 16, True),
    "idle": (0, 120, True),
}
FOOT_TAIL_MIN = -0.002  # m: 0 frame con penetrazione suolo Z < -2.0 mm (metrica R3a)
FOOT_HEAD_MIN = 0.02    # m, la caviglia non scende sotto questa quota

REQUIRED = [
    "Hips","Spine","Chest","Neck","Head",
    "LeftShoulder","LeftUpperArm","LeftLowerArm","LeftHand",
    "RightShoulder","RightUpperArm","RightLowerArm","RightHand",
    "LeftUpperLeg","LeftLowerLeg","LeftFoot","LeftToes",
    "RightUpperLeg","RightLowerLeg","RightFoot","RightToes",
]

scene = bpy.context.scene
arm = bpy.data.objects[ARM_NAME] if ARM_NAME else next(o for o in scene.objects if o.type == "ARMATURE")

# GATE: ossa obbligatorie. Senza queste NON si valida nessuna animazione.
missing = [n for n in REQUIRED if n not in arm.pose.bones]
if missing:
    print("REQUIRED_BONES: MISSING " + ",".join(missing))
    print("GATE 1 FALLITO -> missing_bones.md")
    raise SystemExit(1)
print("REQUIRED_BONES: OK")

def bone_dir(pb):
    return (arm.matrix_world.to_3x3() @ (pb.tail - pb.head)).normalized()

def hinge(parent, child):
    t, s = bone_dir(arm.pose.bones[parent]), bone_dir(arm.pose.bones[child])
    ang = math.degrees(t.angle(s))
    sign = 1.0 if t.cross(s).x >= 0 else -1.0   # + = ginocchio che si piega all'indietro
    return ang, sign

def check_frames(f0, f1):
    errs = []
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        for side in ("Left", "Right"):
            ang, sign = hinge(f"{side}UpperLeg", f"{side}LowerLeg")
            if sign < 0 and ang > 0.5:      # tolleranza R3a: 0.5°
                errs.append(f"f{f}: {side}LowerLeg iperesteso {ang:.1f}°")
            if ang > 140:
                errs.append(f"f{f}: {side}LowerLeg flessione {ang:.1f}° > 140°")
            ang, _ = hinge(f"{side}UpperArm", f"{side}LowerArm")
            if ang > 150:
                errs.append(f"f{f}: {side}LowerArm flessione {ang:.1f}° > 150°")
            foot = arm.pose.bones[f"{side}Foot"]
            toes = arm.pose.bones[f"{side}Toes"]
            zt = (arm.matrix_world @ toes.tail).z      # punta delle dita
            zh = (arm.matrix_world @ foot.head).z      # caviglia
            if zt < FOOT_TAIL_MIN or zh < FOOT_HEAD_MIN:
                errs.append(f"f{f}: {side} piede sotto il suolo (caviglia {zh:.3f}, punta {zt:.3f})")
    return errs

def check_loop(f0, f1, tol_deg=0.5, tol_loc=0.001):
    errs = []
    scene.frame_set(f0)
    first = {pb.name: pb.matrix_basis.copy() for pb in arm.pose.bones}
    scene.frame_set(f1)
    for pb in arm.pose.bones:
        m0, m1 = first[pb.name], pb.matrix_basis
        dq = m0.to_quaternion().rotation_difference(m1.to_quaternion())
        if math.degrees(dq.angle) > tol_deg or (m0.translation - m1.translation).length > tol_loc:
            errs.append(f"loop: {pb.name} frame {f1} != frame {f0}")
    return errs

all_errs = []
for name, (f0, f1, loop) in CLIPS.items():
    act = bpy.data.actions.get(name)
    if act is None:
        all_errs.append(f"clip mancante: {name}")
        continue
    arm.animation_data.action = act
    all_errs += [f"[{name}] {e}" for e in check_frames(f0, f1)]
    if loop:
        all_errs += [f"[{name}] {e}" for e in check_loop(f0, f1)]

print("VALIDATION_OK" if not all_errs else "\n".join(all_errs[:10]) + f"\n(+{max(0, len(all_errs)-10)} altri)")
```
Nota: se le clip sono tracce NLA e non action libere, assegnare l'action della strip, oppure lanciare il controllo sul GLB/FBX reimportato. Le durate nel dict `CLIPS` vanno allineate a quelle reali delle clip generate (vedi `software_context.md`).

## Livello 3: collaudo di accettazione (Regola 1 di GEMINI.md)
Il collaudo finale si fa **da Web UI** (`http://localhost:7860`, Chrome/Brave), non da CLI:
1. Eseguire `scripts/ensure_browser_ready.ps1` (Regola 4).
2. `#server-status-pill` = `AI Ready | Blender Ready`.
3. Carica modello → `#rig-btn` (o 1-Click) → clip `all_standard` → switcher `#viewer-anim-switcher`.
4. Console browser: **0 errori**; `rig_integrity.passed = true`; 8 clip nello switcher.
4b. **Ispezione visiva** (Regola 7): guardare frame chiave animati nel viewer (contatto, passing, apice del salto, mano nel grab): nessuno strappo, nessun arto nel torace, piedi non sotto il suolo. Senza questa ispezione **non** dichiarare PASS.
4c. Se si è usato un override: esito `OVERRIDE`, non `PASS` (Regola 8).
5. Export solo in `exports/<nome>/{unity,blender}/` (Regola 5).
6. Aggiornare `docs/state/` e `CHANGELOG.md` (Regola 3).

## Mappa assi (una tantum)
Per ogni giunto principale, ruotare il bone di +30° su ciascun asse locale in pose mode:
1. Quale asse flette il ginocchio all'indietro e con quale segno?
2. Ripetere per gomito, anca, spalla, spina.
3. Scrivere il risultato in `skeleton.md` (sezione "Mappa assi").
4. Verificare che L e R siano speculari.

## Errori frequenti e cause (note, dal debito tecnico del progetto)
| Sintomo | Causa probabile | Dove intervenire |
|---|---|---|
| Spalla/braccio arretrato nel rig | `UpperArm.head` stimato male (`p_chest[1] = 0` forzato) | `joint_estimator.py` (G2b) |
| Strappi su pauldron/torace | skinning su pose dinamiche | G2+G3, G5 |
| Braccia che trascinano la testa | `head_arm_bleed` alto | pesi, barriere mediali |
| Gambe che si fondono | maglia fusa non riggabile | router → ramo `c`, Skeleton Studio |
| Ginocchio che piega in avanti | roll bone invertito | `_compute_stable_roll_target` |
| Pop al loop | frame N ≠ frame 0 | duplicare key 0 al frame N, esportare 0..N-1 |
| Piede che scivola | velocità root ≠ stride/durata | stride = 0.8 H, velocità = stride/durata |
