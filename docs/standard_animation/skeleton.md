# skeleton.md: scheletro standard umanoide (nomenclatura Unity Mecanim / Falco3DGen)

Usa **gli stessi nomi dei bone che Falco3DGen genera oggi** (`HumanTrait.BoneName` di Unity, senza spazi, senza prefissi).
Non rinominare mai: Unity mappa l'Avatar Humanoid su questi nomi (verificato `avatarValid=true`).

| Livello | Ossa | Come si ottiene in Falco3DGen |
|---|---|---|
| **Base** | **21** (19 Mecanim essenziali + `LeftToes`/`RightToes`) | default, rig umanoide |
| + Dita | +30 → 51 | flag `include_fingers` (`#include-fingers-check`) |
| + Volto | +3 → 54 | flag `include_face_rig` (`#include-face-check`) |
| + Blendshape | 5 shape key | insieme al volto |

## Gerarchia
```
Hips
├── Spine
│   └── Chest
│       ├── Neck
│       │   └── Head
│       │       ├── Jaw            (opz., volto)
│       │       ├── LeftEye        (opz., volto)
│       │       └── RightEye       (opz., volto)
│       ├── LeftShoulder
│       │   └── LeftUpperArm
│       │       └── LeftLowerArm
│       │           └── LeftHand
│       │               └── dita (opz.), vedi sotto
│       └── RightShoulder  (specchio)
├── LeftUpperLeg
│   └── LeftLowerLeg
│       └── LeftFoot
│           └── LeftToes           (OBBLIGATORIO in questo standard)
└── RightUpperLeg  (specchio)
```
Conteggio base: Hips, Spine, Chest, Neck, Head (5) + 2×(Shoulder, UpperArm, LowerArm, Hand) (8) + 2×(UpperLeg, LowerLeg, Foot, Toes) (8) = **21**.
`Toes` è opzionale per Unity (Avatar Humanoid valido anche senza), ma **obbligatorio qui**: serve al rollio del piede, a distinguere appoggio/stacco e al controllo di penetrazione nel suolo.
Se un osso obbligatorio manca: vedi `missing_bones.md` (riparare o STOP).

### Dita (30 ossa, Fase E)
Schema: `{Left|Right}{Thumb|Index|Middle|Ring|Little}{Proximal|Intermediate|Distal}`
Esempi: `LeftThumbProximal`, `RightIndexIntermediate`, `LeftLittleDistal`.
Corrispondenza anatomica: Proximal = MCP, Intermediate = PIP, Distal = DIP (le tabelle di questo standard usano MCP/PIP/DIP).

### Ossa NON presenti (non inventarle)
`UpperChest`, `HeadTop_End`, `*_End`, bone `Root`. Se servono (es. `Root` per il root motion) vanno aggiunte come ossa extra non-Mecanim (il rigger le preserva in `extra_bones`).

### Equivalenze con Mixamo (retargeting)
| Falco3DGen | Mixamo |
|---|---|
| Spine / Chest | Spine / Spine1 (Spine2 non mappata) |
| UpperArm / LowerArm | Arm / ForeArm |
| UpperLeg / LowerLeg | UpLeg / Leg |
| Toes | ToeBase |
| Little* | Pinky* |
| Thumb/Index.. Proximal/Intermediate/Distal | Thumb1/2/3, Index1/2/3, ... |
`mocap_retargeter.py` ha già una mappa alias `mixamorig:*` per clip fornite dall'utente (`custom_clip_path`).

## Convenzioni (identiche a ADR-05 / pipeline)
- Blender: **Z su, fronte -Y, sinistra +X**; testa a +Z.
- Altezza normalizzata: **Z ∈ [0, 1.80 m]**, origine X/Y al centro del piede.
- Export Unity FBX: -Z forward, +Y up.
- Specchio L/R esatto: `max_mirror_err_m = 0.0`, `leg_foot_dot ≥ 0.9999`.

## Posizioni dei giunti (H = 1.80 m, tolleranza ±10%)
| Giunto | Quota (frazione di H) | Note |
|---|---|---|
| Head (base cranio) | 0.90 | |
| Neck | 0.85 | |
| LeftUpperArm / RightUpperArm (spalla) | 0.80 | X = ±0.115 H |
| Chest | 0.72 | |
| Spine | 0.62 | |
| Hips (giunto anca) | 0.50 – 0.56 | `_find_crotch_z` clamp [0.38, 0.56] H |
| Ginocchio | 0.285 | |
| Caviglia (Foot head) | 0.04 | |
| Base dita (Toes head = Foot tail) | 0.02 | ~0.10 H davanti alla caviglia (-Y) |
| Punta (Toes tail) | 0.01 | +0.05 H oltre la base delle dita |

| Segmento | Lunghezza |
|---|---|
| UpperLeg | 0.245 H |
| LowerLeg | 0.246 H |
| Foot (caviglia → base dita) | 0.10 H |
| Toes | 0.05 H |
| Piede intero (tallone → punta) | 0.15 H |
| UpperArm | 0.186 H |
| LowerArm | 0.146 H |
| Hand | 0.108 H |
| Larghezza spalle (tra UpperArm.head) | 0.23 H |
| Larghezza anche (tra UpperLeg.head) | 0.10 H |

Per personaggi stilizzati (cartoon, testa grande) la stima joint è già robusta (fixture `big_head`: errore 2.69% H). Non forzare le proporzioni: rispetta quelle della mesh e scala le ampiezze delle animazioni sulle lunghezze reali dei segmenti.

## Criteri di accettazione dei giunti (già nel software, vedi `validation.md`)
- Tutti i giunti **interni al volume** (SDF ≤ 0).
- `UpperArm.head`: scarto da sezione braccia in T-pose `|dy| ≤ 25 mm`, `dist3d ≤ 35 mm` (criterio G2b).
- `rest_signed_bend ≥ 0°` su ginocchia/gomiti, `spine_tilt < 2.5°`.
- Errore medio giunti su canoniche: < 2.5% H (T-pose), < 7% H (pose dinamiche).

## Pose di riposo
- **A-pose o T-pose** (il software normalizza con `--normalize_bind_pose`, opzionale; `pose_severity`: `canonical` / `moderate_dynamic` / `extreme_pose`).
- Se `pose_severity = extreme_pose` (braccia incrociate, incollate al busto): **non** lanciare le animazioni; correggere prima i marker nello Skeleton Studio.
- Tutti i bone con rotazione 0 e location 0 in rest pose.

## Pesi (skin weights)
`Toes`: vertici oltre la base delle dita, geodetici, nessun bleed sulla gamba opposta.
Il software usa `assign_defensive_geodesic_weights` (zero-bleed, max 4 influenze, somma 1, 100% vertici coperti). Requisiti:
- `0` vertici senza peso
- `0%` strict/torso/contra bleed
- `dual_leg ≤ 0.7%`, `max_edge_stretch ≤ 5.4`
- Gli stessi limiti sono verificati in animazione da `rig_integrity` (vedi `validation.md`).

## Export (già implementato, non reimplementare)
- Cartella: **solo** `exports/<nome>/{unity,blender}/`
- FBX: `<nome>_unity.fbx`; Blend/GLB: in `blender/`
- Clip: NLA tracks `idle, walk, run, jump, crouch, combat, wave, spin` (umanoidi), 4 clip per creature (`idle, walk, run, jump`)

## Mappa assi (da compilare dopo il test in `validation.md`)
```
Asse di flessione ginocchio:  <X|Y|Z> segno + = flessione
Asse di flessione anca:       ...
Asse di flessione gomito:     ...
Asse flessione spalla:        ...
Asse di rotazione spina (yaw): ...
```
Il roll dei bone è deterministico (`_compute_stable_roll_target`): la mappa è la stessa per tutti i personaggi generati, si scrive una volta sola.
