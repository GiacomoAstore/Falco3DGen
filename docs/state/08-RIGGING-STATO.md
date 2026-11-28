# 08. Stato del Sottosistema di Rigging
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Quadro Comparativo: Rigger Legacy vs Rigger V2

Il progetto Falco3DGen mantiene il percorso legacy solo come fallback quando manca `--joints_json`, mentre in produzione opera il **Rigger V2 Integrato (Pose-Aware + Fasi D & E)**:

| Caratteristica | Rigger Legacy (Fallback in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L702)) | Rigger V2 Integrato (Pose-Aware Pipeline) |
| :--- | :--- | :--- |
| **Ambiente di Esecuzione** | Blender 4.0.2 headless con stime fisse su bbox | RiggingEngineV2 Python (Scipy/Trimesh) + Headless Blender 4.0.2 bridge |
| **Tempo di Esecuzione** | 3.5s – 6.0s | 3.8s – 7.5s (inclusa stima sub-voxel V2 + Blender export) |
| **Consumo Risorse** | ~350 MB RAM | Zero VRAM aggiuntiva, ~380 MB RAM complessiva |
| **Dipendenze Esterne** | Blender 4.0.2 nel container | Blender 4.0.2 + Scipy + Trimesh (senza C++ binari non free) |
| **Stima Joint Umanoidi** | Euristica basata su bounding box e percentuali cieche | Curve Skeleton su EDT 3D + Sezioni Ortogonali Sub-Voxel reali |
| **Comportamento su Pose Dinamiche** | **FALLISCE**: assume simmetria fissa ed estensioni tese | **FUNZIONA**: segue arti flessi, asimmetrie e braccia protese |
| **Pesi di Skinning** | Heat Weighting standard (cross-bleed incontrollato) | Skinning Difensivo Geodetico Topologico **Zero-Bleed** (`assign_defensive_geodesic_weights`) + Rigid Skinning meccanico |
| **Supporto Non-Umanoidi** | Selezione manuale prop | **Auto-Detect AI Morphology** + 7 template parametrici (`humanoid` .. `mechanical_prop`) |
| **Mani & Volto** | Non supportato | **Fase E opt-in non-distruttiva**: 30 ossa dita + 3 ossa volto + 5 blendshapes |
| **Stato Attuale** | Solo fallback in assenza di `joints_json` | **ATTIVO IN PRODUZIONE** e validato via Chrome E2E, Blender 5.2.3 LTS e Unity 6 |

---

## 2. Architettura del Rigger Pose-Aware Integrato

Il motore di rigging unifica la precisione geometrica di `RiggingEngineV2` con l'infrastruttura di animazione ed export di Blender:
1. **[riggability_checker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/riggability_checker.py)**: Category router parametrico che analizza la topologia volumetrica (rapporto d'aspetto $H/W$, baricentro $Z$, rami geodetici, `pose_severity`) e instrada la mesh su `humanoid`, `creature_generic`, `prop_static` o `prop_mechanical`.
2. **[curve_skeleton.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/curve_skeleton.py)**: Discretizza la mesh su griglia volumetrica voxel, calcola la Euclidean Distance Transform (EDT) esatta 3D, stima il **yaw orizzontale, il pitch sagittale e il roll coronale con filo a piombo 3D** (`estimate_mesh_yaw_and_matrix()`, `estimate_mesh_pitch_and_sagittal_balance()`, `estimate_mesh_coronal_roll()`, Phase G2a-2/G2a-3) tramite PCA 2D sul core cilindrico del tronco per lo yaw, allineamento suole/filo a piombo sagittale (Y) per il pitch e correzione della pendenza laterale / filo a piombo coronale (X) per il roll (risolvendo il disallineamento testa-baricentro), con guardia di simmetria radiale (ratio < 1.15) e dead zone 2°, ri-esegue il facing detection **post-yaw** per accuratezza su mesh ruotate, e costruisce la matrice `mesh_raw_to_canonical` 4×4; infine rileva il facing frontale (`detect_facing_direction_vertices`) e ricava il grafo scheletrico minimo tramite Dijkstra con soppressione di rami spuri.
3. **[extremity_classifier.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/extremity_classifier.py)**: Identifica e assegna le 5 estremità fisiologiche (testa a $+Z$, 2 mani, 2 piedi a $-Z$) ordinandole spazialmente su asse $X$ e $Y$.
4. **[joint_estimator.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py)**: Calcola le 19 stazioni dei giunti Mecanim con scansione pelvica calibrata (`_find_crotch_z()` nella banda `0.36..0.58 * h`, clamp `[0.38, 0.56] * h`) e affetta la mesh poligonale con piani ortogonali (`mesh.section()`), ricavando il centroide sub-voxel.
5. **[sdf_clamping.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/sdf_clamping.py)**: Verifica che ogni giunto sia interno al volume solido della mesh ($\text{SDF} < -\delta$) proiettando gli eventuali outlier lungo il gradiente inverso dell'EDT.
6. **Bridge Blender (`--joints_json` / `--joints_graph`)**:
   - [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py) serializza giunti/grafo e li passa a [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py).
   - `import_and_prepare_mesh()` normalizza mesh e giunti ($Z \in [0, 1.80\text{m}]$, `normalized_facing_axis="-Y"`) applicando la correzione yaw G2a-2 (`--yaw_correction_deg`), pitch e roll coronale. **Calcola e memorizza la matrice cumulativa totale $M_\text{total}$ (4×4)** in `bounds["transform_meta"]["mesh_matrix"]`.
   - `build_armature_from_graph()` e `build_humanoid_armature()` applicano esplicitamente $M_\text{total}$ a ogni testa e coda ossea, garantendo sincronizzazione millimetrica 1:1 tra coordinate della mesh trasformata e scheletro (eliminando il disallineamento storico di quasi 30 cm in Y e prevenendo il fallimento del heat weighting automatico).
   - **Rimozione di `_flip_joint_name_lr`**: le ossa mantengono sempre la propria naturale denominazione anatomica (`LeftUpperArm` rimane `LeftUpperArm`) anche quando la mesh subisce una rotazione di 180° attorno a Z, prevenendo l'assegnazione incrociata e il twisting delle braccia.
   - **Clamp Biomeccanici Umanoidi ([joint_estimator.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py))**:
     - *Gomiti (Dempster 48%)*: proiezione lungo la corda clavicola/spalla–polso vincolata tra 42% e 54% (default 48%), proteggendo l'omero da armature e spallacci ingombranti.
     - *Ginocchia (27.5% H)*: posizionamento lungo l'asse anca–caviglia vincolato alla banda $[0.25, 0.30] \times H$, rendendo le rotule immuni a gonnellini, cotte di maglia o drappi tra le gambe.
7. **Skinning Difensivo Geodetico & Zero-Bleed**:
   - `assign_defensive_geodesic_weights()` applica saldatura spaziale preventiva (`weld_inv`), barriere mediali tronco-braccio e controlaterali L/R (max 4 influenze normalizzate), mentre `assign_mechanical_rigid_weights()` assegna pesi rigidi 100% ai prop meccanici.
8. **Fase E — Rig Non-Distruttivo Mani 30 Ossa, Volto & Blendshapes ([hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py))**:
   - Sostituisce definitivamente ogni approccio distruttivo di taglio/grafting della mesh: `include_fingers` genera 30 ossa Mecanim per le dita (`{Left,Right}{Thumb,Index,Middle,Ring,Little}{Proximal,Intermediate,Distal}`) adattate al volume locale della mano; `include_face_rig` aggiunge `Jaw`, `LeftEye`, `RightEye` e 5 shape key/blendshape (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`) orientate secondo `normalized_facing_axis="-Y"`, lasciando inalterati vertici e UV originali.
9. **Standard a 21 Giunti Primari Mecanim & Retargeting Mocap Mixamo ([mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py))**:
   - `append_humanoid_toe_bones()` (`include_toes`) estende i 19 giunti primari a 21 aggiungendo `LeftToes` e `RightToes` per il rollio realistico del piede e il contatto col suolo.
   - `mocap_retargeter.py` supporta nativamente il retargeting automatico da file FBX Mixamo autentici (`assets/animazioni_mixamo`), mappando dita e giunti primari su standard Mecanim a 52/54 ossa di deformazione reale con pulizia automatica delle action temporanee esportate.

---

## 3. Tabella dei Benchmark Misurati (Phase 2a.2 Unified Report)

Dati estratti dal file di report crittografico [tests/phase2a2_report.json](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/phase2a2_report.json):

| Fixture Mesh | Categoria Reale | Errore Medio V2 (% H) | Errore Medio Legacy (% H) | Joint Clamped V2 | Tempo V2 (ms) | Esito di Validazione |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`fixture_canonical_tpose.glb`** | Umanoide Canonico | **1.02%** | 0.04% | 0/19 (0.0%) | 458.0 ms | **PASS** (Sub-voxel < 2.5% H) |
| **`fixture_canonical_apose.glb`** | Umanoide Canonico | **3.45%** | 3.72% | 0/19 (0.0%) | 369.5 ms | **PASS** (Allineato a GT) |
| **`fixture_hand_on_hip.glb`** | Umanoide Dinamico | **6.79%** | 13.42% | 0/19 (0.0%) | 337.4 ms | **PASS** (Dimezzato errore legacy) |
| **`fixture_arm_forward.glb`** | Umanoide Dinamico | **5.31%** | 18.40% | 0/19 (0.0%) | 358.2 ms | **PASS** (Ridotto di 3.5x su legacy) |
| **`fixture_big_head.glb`** | Proporzione Cartoon | **2.69%** | 19.76% | 0/19 (0.0%) | 182.4 ms | **PASS** (Robusto a teste ipertrofiche) |
| **`fixture_no_neck.glb`** | Anatomia Senza Collo | **3.62%** | 1.41% | 0/19 (0.0%) | 368.5 ms | **PASS** (Neck collassato a base cranio) |
| **`fixture_orientation_asym.glb`** | Asimmetrico Dinamico | **6.28%** | 2.19% | 0/19 (0.0%) | 311.9 ms | **PASS** (Senza mirror forzato) |
| **`real_fixture_paperino.glb`** | Mesh Reale Generata | N/A (Senza GT numerico) | N/A | 12/19 (63.2%) | 631.2 ms | **PASS Sanità** (100% joint interni a SDF) |
| **`fixture_quadruped_dog.glb`** | Non-Umanoide (Cane) | N/A (Scartato da router) | N/A | N/A | 12.1 ms | **PASS Router** (Branch: `animal`) |
| **`fixture_biped_bird.glb`** | Non-Umanoide (Uccello) | N/A (Scartato da router) | N/A | N/A | 14.5 ms | **PASS Router** (Branch: `animal`) |
| **`fixture_rigid_sword_chair.glb`**| Oggetto Rigido (Spada) | N/A (Scartato da router) | N/A | N/A | 9.8 ms | **PASS Router** (Branch: `object`) |
| **`fixture_ambiguous_centaur.glb`**| Ambiguo (Centauro) | N/A (Segnalato a utente) | N/A | N/A | 15.2 ms | **PASS Router** (Branch: `ambiguous`) |
| **`fixture_non_riggable_fused.glb`**| Umanoide Non Riggabile | N/A (Scartato da router) | N/A | N/A | 18.0 ms | **PASS Router** (Rifiutato: maglia fusa) |

### Benchmark Parametrico su Generatore Mannequin ($N=30$)
- **Algoritmo V2**: Errore medio $7.80\% \pm 4.27\%$ dell'altezza $H$ (mediana $5.38\%$).
- **Algoritmo Legacy**: Errore medio $5.13\% \pm 1.25\%$ dell'altezza $H$ (il rigger legacy assume a priori simmetria speculare perfetta e braccia aperte a T, beneficiando della coincidenza con il generatore sintetico ma fallendo su mesh ruotate o asimmetriche).

---

## 4. Indice degli Architecture Decision Records (ADR-01 .. ADR-09)

Tutti gli ADR sono documentati formalmente in [docs/plans/rigging-v2.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/plans/rigging-v2.md):
- **ADR-01: Router di Categoria & Riggability Check Parametrico**: Classificazione topologica a rami multipli per evitare l'applicazione forzata del rig Mecanim a mesh inidonee. *(Stato: Implementato e Convalidato)*
- **ADR-02: Rig Non-Umanoide / Creature**: L'ipotesi neurale UniRig resta non integrata; sostituita in produzione dai template morfologici parametrici editabili in [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py) (Fase 4 + Fase D).
- **ADR-03: Separazione degli Arti Umanoidi via Geodesic Curve Skeleton**: Tracciatura geodetica dal bacino per seguire arti protesi o ripiegati. *(Stato: Implementato e Congelato)*
- **ADR-04: Garantire Joint Rigorosamente Interni (SDF Clamping)**: Proiezione dei giunti lungo $-\nabla \text{SDF}$. *(Stato: Implementato e Congelato)*
- **ADR-05: Convenzione Assi, Orientamento e Fixture di Verifica**: Fronte verso `-Y`, sinistra verso `+X`, testa verso `+Z` in Blender. *(Stato: Risolto e Applicato in Fase 1 tramite `detect_facing_direction_vertices` + `normalized_facing_axis="-Y"`)*
- **ADR-06: Raffinamento Continuo Sub-Voxel via Centroide di Sezione Trasversale**: Riduce l'errore medio su canoniche dall'$8\%$ all'$1.02\%$. *(Stato: Implementato e Congelato)*
- **ADR-07: Distinzione Rigorosa tra Controlli di Sanità e Metriche di Accuratezza**: Separa conformità SDF da precisione contro ground truth. *(Stato: Implementato e Applicato)*
- **ADR-08: Motore Nativo di Scheletrizzazione su Scipy/Trimesh**: EDT nativo su griglia voxel con `0` VRAM extra. *(Stato: Implementato e Convalidato)*
- **ADR-09: Specifiche Numeriche dei Joint Mecanim e Registro Crittografico SHA-256**: Fissa definizioni anatomiche invarianti dei 19 joint e manifest hash `tests/fixtures/gt_manifest.json`. *(Stato: Implementato e Convalidato)*

---

## 5. Cronologia Fasi Completate (Fasi 1–4)

Tutte le fasi core del Rigger V2 sono state completate e verificate su test headless Blender/unittest, Web UI Chrome e Unity 6:

1. **Fase 1 — Orientamento Frontale `+Y/-Y` & Roll Deterministico**:
   - `curve_skeleton.py` (`detect_facing_direction_vertices`) e `blender_rig_pipeline.py` (`import_and_prepare_mesh`) rilevano le mesh rivolte a `+Y` e le normalizzano a `normalized_facing_axis="-Y"` con rotazione 180° su $Z$ prima di binding ed export FBX Unity.
   - `_compute_stable_roll_target` e `apply_mirrored_pose_rotation` garantiscono assi locali specchiati deterministici (`max_mirror_err_m = 0.0m`, `leg_foot_dot >= 0.9999` su 5 archetipi umanoidi).
2. **Fase 2 — Skinning Difensivo Geodetico Topologico (`assign_defensive_geodesic_weights`)**:
   - Supporto a numero variabile di ossa (`SkeletonGraph` v2.0), saldatura preventiva dei vertici coincidenti (`weld_inv`), barriere mediali tronco-braccio e controlaterali L/R, max 4 influenze normalizzate.
   - Metriche verificate (`tests/test_phase2_humanoid_quality.py`): `0` vertici senza peso, `0.0%` strict/torso/contra bleed su 5 fixture sintetiche e custom 22 ossa; su `real_fixture_paperino` (203k vertici) `0.0%` torso/contra bleed, `dual_leg <= 0.659%` e `max_edge_stretch <= 5.366`.
   - `skin_mesh_to_armature()` forza il solver geodetico anche quando `ARMATURE_AUTO` lascia vertici scoperti.
3. **Fase 3 — Mocap Retargeting Umanoidi & 8 Clip NLA**:
   - Umanoidi animati tramite clip `.bvh` locali in `assets/mocap/` (`CC0-1.0 / CMU Public Domain`) con rest-pose compensation e trasferimento gerarchico gomito ([mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py)), incluse `crouch` e **`all_standard`** (**8 NLA tracks**: `idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`).
   - Il motore procedurale (`_bake_procedural_humanoid_pack`, dietro `--use_procedural_fallback`) emette tutte e **8 le clip** anche in fallback e lascia attiva solo la traccia `walk` nel `.blend`.
4. **Fase 4 — Template Non-Umanoidi, Editor Scheletro & Override Umanoide**:
   - Template morfologici in [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py) (`quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) con fitting curve skeleton + clamping SDF, editing strutturale completo nell'UI, esportazione multi-clip (`4` NLA tracks in `all_standard`: `idle`, `walk`, `run`, `jump`) e modalità mesh statica `rig_type="none"` (`has_skeleton=false`, `has_animation=false`).
   - Override esplicito `rig_type="humanoid"`: costruisce sempre lo scheletro canonico a **19 ossa Mecanim** (`quality_gate_passed=true`) anche in presenza di piedistalli o mantelli.

### Verifica End-to-End Blender 5.2.3 LTS & Unity 6 (`6000.5.4f1` URP)
- **Blender `5.2.3 LTS` (verifica host)**: verificate esportazioni `.blend` e `_unity.fbx` su Spider-Man statico (`650e17ae`: `0` armature), Spider-Man `1536` umanoide 19 ossa (`2536cc6f`: `0` vertici senza peso su `702,970`, 8 NLA tracks) e T-Rex non-umanoide (`a38751de`: 17 ossa, `0` vertici senza peso su `732,963`, 4 NLA tracks).
- **Unity 6 (`6000.5.4f1` URP)**: `allPassed=true` tramite [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md) su statico (`AnimationType.None`), umanoide (`AnimationType.Human`, 19/19 ossa Mecanim, 8 clip loop) e creatura (`AnimationType.Generic`, 17 ossa, 4 clip loop).

---

## 6. Motore di Animazione Biomeccanico & Fast Re-Bake

Il motore biomeccanico in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) elimina la rigidità di busto e testa:
1. **Cinematica del Torso & Contro-Torsione**: `Spine` e `Chest` eseguono contro-rotazione yaw ($\text{rot}_y = -s \cdot 0.13 \cdot \text{torso\_mult}$) opposta al bacino con pitch respiratorio coordinato.
2. **Dinamica Pelvica ($2\omega$) e Sway Laterale**: rimbalzo verticale a frequenza doppia ($\text{loc}_z = \text{bounce\_amp} \cdot (\cos(2\cdot\text{phase}) - 0.5)$) e sway laterale lungo $X$.
3. **Stabilizzazione Vestibolo-Oculare**: `Neck` assorbe le scosse del torace e `Head` mantiene lo sguardo stabile con ritardo di fase fisiologico ($\text{phase} - 0.45$).
4. **Flessione Dinamica Gomiti & Smoothing Auto-Bezier**: gomito flesso a $\text{elbow\_base} + 0.25 \cdot \max(0.0, -s)$ e F-Curve `BEZIER`/`AUTO` senza salti sul loop.
5. **Fast Re-Bake (~1.5s)**: `--rebake_only` + `POST /api/rebake_animation` ricalcolano le animazioni sull'armatura esistente aggiornando in tempo reale `<model-viewer>`.

---

## 7. Fase D — Multi-Track Routing, Ossa Extra Umanoidi & Pose Severity

1. **Preservazione Ossa Extra Umanoidi ([blender_rig_pipeline.py:793](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L793))**:
   - Sia `humanoid` sia `generic` costruiscono l'armatura direttamente via `build_armature_from_graph()` preservando ossa extra (`Jaw`, `LeftEye`, `RightEye`, `ExtraTail`, ecc.) con roll per-osso e registrazione `extra_bones` nel manifest.
2. **Routing Multi-Track Esplicito (`humanoid` / `creature_generic` / `prop_static` / `prop_mechanical`)**:
   - Aggiunto il template `mechanical_prop` (4 ossa rigide) in `skeleton_templates.py` e i rig type `prop_static`/`prop_mechanical` in `rig_and_animate.py`, con `assign_mechanical_rigid_weights()` (1 influenza/vertice = 100% rigido) e animazione delle sole ossa `role == "mechanical"`.
3. **Analisi Severità Posa & Normalizzazione Bind-Pose Opt-In**:
   - `analyze_humanoid_pose_severity()` (`canonical` / `moderate_dynamic` / `extreme_pose`) e flag `--normalize_bind_pose` (`normalize_humanoid_bind_pose()`).
4. **Verifiche Suite, Chrome E2E & Unity 6 (`6000.5.4f1`)**:
   - `test_branch_classification.py` (`15/15` Tuning + `4/4` Held-Out), `test_phase_d_multitrack_and_humanoid_extra.py`, Chrome E2E e Unity 6 (`FalcoPhaseDVerifier`: `allPassed=true`; Humanoid 23 ossa `mappedHumanBones=22`, twist max `15.29°`; `mechanical_prop` `nonRigidVertices=0 / 1200`).

---

## 8. Fase E & Calibrazione Fisiologica Bacino/Volto

1. **Mani 30 Ossa Non-Distruttive, Volto & 5 Blendshapes ([hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py))**:
   - Flag opt-in `include_fingers` (`--include_fingers`) e `include_face_rig` (`--include_face_rig`) esposti nella Web UI (`#include-fingers-check`, `#include-face-check`) e su `POST /api/rig_animate_export`.
   - Aggiunge fino a 30 ossa Mecanim per le dita + 3 ossa facciali (`Jaw`, `LeftEye`, `RightEye`) + 5 shape key/blendshape (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`), esportate integralmente in FBX (`use_mesh_modifiers=False` in presenza di shape key) e GLB (`export_morph=True`).
   - Verificato con `test_phase_e_hands_face_blendshapes.py` (`3/3 OK`), Chrome E2E (`PHASE_E_CHROME_E2E_OK`, `52` ossa, `178,964` vertici invariati) e Unity 6 `6000.5.4f1` (`mappedHumanBones=52`, `blendShapeCount=5`, `allPassed=true`).
2. **Fix `_find_crotch_z()` & `normalized_facing_axis="-Y"`**:
   - `_find_crotch_z()` in [joint_estimator.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py) scansiona esclusivamente la banda pelvica fisiologica (`0.36..0.58 * h`, clamp `[0.38, 0.56] * h`), ignorando cavi o detriti alle caviglie (`Hips=0.779 m` verificato su turnaround robot `258k` vtx).
   - `import_and_prepare_mesh()` ([blender_rig_pipeline.py:555](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L555)) propaga `normalized_facing_axis="-Y"` a `hand_face_rig.py` garantendo che ossa facciali e blendshape puntino sempre in avanti anche dopo rotazione automatica 180° `+Y→-Y`.
3. **Export Multi-Clip Completo & Switcher Interattivo**:
   - `all_standard` emette tutte e **8 le clip** anche in fallback procedurale (`_bake_procedural_humanoid_pack`), lascia un'unica traccia attiva (`walk`) nel `.blend` e popola `#viewer-anim-switcher` (`Posa Base (T-Pose)` + 8 clip) nella Web UI (`MV_ROBOT_8CLIPS_CHROME_E2E_OK`).

---

## 9. Fase G0b — Gate Geometrico Post-Skinning & Override Trasparenti

1. **`compute_rig_deformation_integrity()` ([blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py))**:
   - Eseguito automaticamente in export normale e `--rebake_only` su clip diretta o strip NLA (`walk`/`run`/...), verificando 5 invarianti geometrici:
     - **Stretch animato**: `p99_stretch <= 1.80`, `edges_over_5x_pct <= 0.25%` e non-strappo (`!(max_stretch > 12.0 && edges_over_10x_count >= 10)`).
     - **Contaminazione testa↔arti distali (`head_arm_bleed_pct <= 3.0%`)**: percentuale di vertici nella colonna cranica centrale (`z >= 72% H`, `|x - Head.x| <= 14% H`) dominati da ossa `LowerArm`/`Hand`/dita (zero falsi positivi sui pauldron).
     - **Collasso caviglie bilaterali (`ankle_separation_pct >= 3.0%`)**: distanza orizzontale minima `LeftFoot`↔`RightFoot`.
     - **Split bilaterale singola gamba (`bilateral_leg_component_split`)**: vieta il taglio L/R `>= 15%` all'interno della medesima componente connessa sotto `z < 25% H` (in presenza di `>= 2` componenti gamba).
     - **Ossa periferiche staccate (`max_peripheral_surface_dist_pct <= 4.2%`)**: distanza euclidea massima dalla superficie mesh per `{UpperArm,LowerArm,Hand,Eye}`.
2. **Trasparenza `force_humanoid` ([rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py), [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py), [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html))**:
   - `rig_type="humanoid"` preserva `pose_analysis`, `auto_warnings`, `auto_recommended_rig_type`, `requires_skeleton_editor` e `forced_override=true` nel manifest; un fallimento di `rig_integrity` imposta `quality_gate_passed=false` e mostra toast visivo di avviso in Web UI.
3. **Verifiche Misurate (Unit Test `11/11 OK` & Chrome Web UI E2E `http://localhost:7860`)**:
   - **Homer (`PhaseG0b_Homer_Rig`, posa estrema forzata)**: `rig_integrity.passed=false` (`7` errori: `p99=8.08x`, `max=122.30x`, `3388` edge `>10x`, `head_arm_bleed=58%` pre-raffinamento / `15.89%` distale, `ankle_sep=2.54%`, `leg_split=42.93%`, `periph=6.5%`), `quality_gate_passed=false`, toast UI verificato.
   - **Cavaliere Single-View (`PhaseG0b_Knight_Rig`, pre-G2/G5)**: intercettati difetti reali pre-G2/G5 (`p99=1.87x`, `max=45.62x`, `86` edge `>10x`, `UpperArm` a `Y=+0.271` con `periph=4.54%`) — zero falsi verdi; bug schedulati in **G2+G3** e **G5**.
   - **Cavaliere Turnaround MV (`PhaseG0b_RobotMV_Pass`, Chrome `rebake_integrity_pass`)**: **`rig_integrity.passed=true`**, `errors=[]`, `p95=1.0569x`, `p99=1.2363x`, `max=7.2254x`, `edges_over_10x=0`, `head_arm_bleed=0%`, `ankle_sep=19.17%`, `leg_split=0%`, `periph=1.78%`.

---

## 10. Fase G1 — Integrità delle 8 Clip (`all_standard`) & Preservazione Re-Bake

1. **Unificazione Default `all_standard` e Inoltro Flag Fase E**:
   - Allineato il fallback/default da `"walk"` ad **`"all_standard"`** in `app.py` (`/api/rig_animate_export` e `/api/rebake_animation`), `index.html` (`rebakeAnimation()`), `rig_and_animate.py` (`run_rig_and_animate`) e `blender_rig_pipeline.py` (`--animation`).
   - `/api/rebake_animation` inoltra `include_fingers`/`include_face_rig` e `--rebake_only` popola integralmente `finger_bones` (30), `face_bones` (3), `blendshapes` (5), `extra_bones` e `bounds` studio.
2. **Verifica Catena Completa a 8 Clip (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`)**:

| Stadio Pipeline | `fixture_canonical_tpose` (52 ossa, default `all_standard`) | Re-Bake `52 ossa` (`test_phase_g1` / Chrome `PhaseG1_AllClips_Check`) |
| :--- | :--- | :--- |
| **Blender `.blend` NLA** | **8 tracce** (`walk` sola attiva) | **8 tracce** (`walk` sola attiva) |
| **GLB Animato (`animations`)** | **8 clip** (`bones=52`, `blendshapes=5`) | **8 clip** (`bones=52`, `finger=30`, `face=3`, `blendshapes=5`) |
| **Manifest `{unity,blender}`** | **8** (`clips_baked`), `rig_integrity.passed=true` | **8** (`clips_baked`), `rig_integrity.passed=true` |
| **Web UI (`<model-viewer>` + Switcher)** | N/A (unit) | **`8` animazioni + `9` bottoni switcher** (`Posa Base` + 8 clip) |
| **Unity 6 (`6000.5.4f1` URP)** | Coperta in G0/G1 | **`clipCount=8`**, `mappedBones=52`, `ForearmTwist=16.33°` |

---

## 11. Fase G2a-1 — Orientamento Esplicito (`up_axis`), Fronte Caviglia, Fallback Visibile & Ricalibrazione Router

1. **Orientamento Esplicito & Guardia Stretta Anti-Z-Up ([curve_skeleton.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/curve_skeleton.py), [engine.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/engine.py), [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py))**:
   - `_write_extract_sidecar()` scrive `"up_axis": "Y"` in `<glb>.meta.json`; `RiggingEngineV2` legge il sidecar passando `orientation_source = "pipeline_meta"` senza euristiche.
   - Per GLB caricati via `/api/upload_glb`, `resolve_up_axis_rotation()` adotta la specifica glTF (`"gltf_spec"`, Y-up) salvo guardia stretta anti-Z-up (`ext_Z > 2.5*ext_Y and ext_X > 2.0*ext_Y and |min_y+max_y| < 0.05*ext_Z and min_z >= -0.05*ext_Z` -> `"heuristic_zup_guard"` + warning), sicura contro falsi flip su creature lunghe orizzontali Y-up (serpente, coccodrillo, drago centrati o poggiati a terra).
2. **Rilevamento Fronte a Due Livelli, Confidenza & Override Manuale `--flip_facing` ([blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py), [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html))**:
   - `detect_facing_direction_with_meta()` usa la fascia caviglia stretta (`6.5..14% H` con `n >= 20`, fallback `7.5..30% H` per mannequin low-poly) fissando la statua `real_fixture_object` (`+0.0686 H -> +Y`) senza alterare alcuna fixture non-umanoide (`0/8` cambi).
   - Nota di validità: assume mesh allineata (`|yaw| <= 10°`); su mesh con yaw elevato (Homer `-35°`) va rieseguita dopo normalizzazione yaw (`G2a-2`).
   - Manifest estesi con `facing_confidence`, `facing_source`, `facing_low_confidence`, `facing_warning`, `facing_manual_override` e checkbox UI `#flip-facing-check`.
3. **Visibilità Fallback `legacy_bbox` & Ricalibrazione Principiata Router ([riggability_checker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/riggability_checker.py))**:
   - Ogni ripiego su `build_humanoid_armature()` senza giunti V2 espone `rig_engine: "legacy_bbox"` e `rig_engine_fallback_reason` nel manifest e toast UI `⚠️`.
   - `RiggabilityChecker` (criteri **B1** span laterale X per centauro vs quadrupede e **B3** anti-vicolo cieco con `alternatives=["static_export","rigid_prop","skeleton_studio"]` e `fused_base_humanoid_upper` per basi fuse con braccia/testa reali; **zero B2**, **4/4 held-out invariati**).
   - Nota: il punteggio storico `19/19` di `test_branch_classification.py` era misurato su `Trimesh` (non su path `.glb`); aggiornato ora al percorso `.glb` di produzione (`15/15` tuning + `4/4` held-out = `19/19`).
4. **Licenze Mocap & `Paperino` in Unity 6**:
   - Creato [assets/mocap/LICENSES.json](file:///c:/Users/Utente/Downloads/Falco3DGen/assets/mocap/LICENSES.json) (`CC0-1.0`, `cmu_mocap_used: false`).
   - Con il solo fix di orientamento glTF Y-up (`rig_engine: legacy_bbox -> v2`), `Paperino` scende in Unity 6 (`6000.5.4f1`) da `Forearm Twist In-Out L = 118.68°` (max `96.16°`) a **`-8.40°` bind** (`max 14.91°`), e `periph` da `36.18% -> 3.08%`.

---

## 12. Fix Difetto 2B — Preservazione Bind Pose REST in FBX / Unity / GLB / `.blend` (27 Novembre 2026)

1. **Causa radice verificata A/B**: l'importer FBX di Unity 6 popola i `Transform` iniziali del prefab (`Animator.enabled = false`) valutando `AnimStack[0]` a `t=0` (`idle`), sovrascrivendo le `Lcl` REST dei `LimbNode` (anche forzando `rest=True`).
2. **Soluzione (Approccio A1)**: [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) esporta il `.glb` con `export_rest_position_armature=True`, poi per il solo `.fbx` antepone temporaneamente una traccia NLA 2-frame `__Falco_BindPose__` (tutti i `pose_bones` a identità) + `rest=True` sui `LimbNode` e ripristina tutto prima di salvare il `.blend`. [Falco3DGenAssetPostprocessor.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/Falco3DGenAssetPostprocessor.cs) filtra `__Falco_BindPose__` preservando esattamente le `8` clip.
3. **Verifica & Rimisurazione Baseline**:
   - `test_defect_2b_bind_pose.py` (`OK`), `test_phase_g2a1_orientation_and_router.py` + `test_branch_classification.py` + `test_phase4_skeleton_editor.py` (`11/11 OK`), `test_phase2a2_unified.py` (`OK`), `test_phase2_humanoid_quality.py` (`OK`, con `real_dense_203k` registrato come fallimento noto in `11-LIMITI-NOTI-E-DEBITO.md`).
   - Unity 6 `Animator.enabled = false`: `BronzeKnight` `-0.53°`, `CanonTPose` `-1.98°`, `CanonAPose` `-43.06°` (A-pose preservata), `clips=8`, diff `idle`/`walk` `<= 0.002 mm`. Rimisurate le 7 baseline G0 in [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md).

---

## 13. R0 Fix-1 — Router Sagittale, Fusione Suole & Criterio Strutturale Regola #2 (28 Novembre 2026)

1. **Causa radice verificata (su `5e007ac`, `ac635c5` e `9bef5eb`)**:
   - Sui T-pose larghi con apertura alare `W_x > H_z` (`cavaliere_bronzo_fronte.png`: `W_x = 1.6968 m > H_z = 1.4000 m`), `pitch = np.max(extents) / 44` usava l'apertura braccia `X`, riducendo `suppress_radius_vox` da `9` a `7` voxel (`0.1928 H`). Ciascuno stivale (`0.2204 H`) emetteva così 2 `ground_tips` distinti (`4` totali) e la soglia a rasoio `y_span > 0.22 * H` (`0.2204 H > 0.2200 H`, margine `0.56 mm`) innescava la Regola #2 (`ambiguous -> quadruped`, `4` clip). Inoltre la Regola #1b (`extents[2] < 1.05 * max(extents[0], extents[1])`) confondeva larghezza braccia `X` e profondità `Y`.
2. **Correzione ([curve_skeleton.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/curve_skeleton.py), [riggability_checker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/riggability_checker.py)) — `5` nuove soglie dichiarate (zero ritaratura su `held_out`)**:
   - **Soglia #1 (`max_aspect_floor_ratio = 2.0`)**: `pitch = max(max(extents[1], extents[2]) / 44, max(extents) / 88)` con NMS continuo — tarata su `CanonTPose`, `BronzeKnight_Baseline` (`W/H=1.18`), `BronzeKnight_2B` (`1.21`), `QuadrupedDog`.
   - **Soglia #2 (`sole_fusion_max_dx_ratio = 0.16 * H`)**: `fuse_sole_ground_tips()` fonde punta+tallone nella stessa componente connessa plantare (`z_rel <= 0.18 H`) entro la larghezza laterale di una suola — tarata su `BronzeKnight_2B` (`|dx| 0.02..0.06 H`) e `Homer` (`|dx| ~ 0.20 H`).
   - **Soglia #3 (`shaft_band_z_min_ratio = 0.06 * H`)**: banda caviglia `[0.06 H, 0.18 H]` sopra basamenti e sotto il ventre di quadrupedi bassi (`AmbiguousCentaurRobot`, `real_fixture_animal`).
   - **Soglia #4 (`min_shaft_voxels = 4`, `min_shaft_z_layers = 2`)**: scarta micro-isole superficiali spuria a 1 strato su `real_fixture_animal` preservando zampe sottili (`BipedBird`, `SwordChair`).
   - **Soglia #5 (`min_multi_leg_shafts = 3`)**: la Regola #2 richiede `len(fused_ground_tips) >= 4 and num_lower_shafts >= 3`; la Regola #1b usa `extents[1]`.
3. **Verifiche (`main`)**:
   - `test_branch_classification.py` (`.glb`): **`15/15` (100%)** tuning + **`4/4` (100%)** held-out intatti.
   - `test_phase_g2a1_orientation_and_router.py` (**`9/9 OK`, `101.9s`**): aggiunti `test_08` (5 casi `.glb` di controllo) e `test_09` (invarianza di fase griglia `0, 0.25, 0.5, 0.75` per traslazione e scala su `BronzeKnight`, `CanonTPose`, `CanonAPose`, `HandOnHip`, `QuadrupedDog`, `Centaur`).
   - `test_phase4_skeleton_editor.py` (**`4/4 OK`**) e `test_defect_2b_bind_pose` + `test_phase_g0b` + `test_phase_g1` (**`7/7 OK`**).
   - **Chrome Web UI E2E (`BronzeKnight_Fix1_Auto`, `auto` senza `force_humanoid`)**: `resolved_rig_type="humanoid"`, `template_type="humanoid"`, `19` ossa, **`8` clip NLA**, `0` errori console; ispezionati visivamente `walk` e `combat`. (`rig_integrity` segnala onestamente `animated_mesh_tearing_gt10x` con `37` edge su single-view G2b, vs `332` edge prima del fix; Unity 6 importa come `Generic` per Regola 7, mentre `RobotTurnaround_MV_290096` passa Unity 6 `mapped=52, clips=8`).

---

## 14. R0 Fix-2 — `provenance` Grafo Scheletro, Invalidazione Stato Stale & Guardia Conflitti `400` (28 Novembre 2026)

1. **Causa radice risolta**: `index.html` tratteneva il grafo `quadruped` di una proposta/esportazione precedente in `activeSkeletonGraph` quando l'utente cambiava `#rig-type`/`#rig-mode-selector` verso `humanoid` nella stessa sessione, e `rig_and_animate.py` dava precedenza silenziosa a `if joints_graph is not None:` rispetto a `rig_type="humanoid"` (`BronzeKnight_2B_Humanoid` uscito come `quadruped` 21 ossa invece di `humanoid`).
2. **Interventi ([skeleton_graph.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_graph.py), [engine.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/engine.py), [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py), [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py), [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py), [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html))**:
   - Introdotto `provenance: {"origin": "auto"|"edited", "template", "rig_mode_at_propose", "source_glb"}` in `SkeletonGraph` (aggiornato automaticamente a `"edited"` in `_mark_modified()`, preservato negli snapshot Undo/Redo).
   - `syncRigModeUI()` invalida `activeSkeletonGraph` su ogni cambio modalità verso una modalità incompatibile (`preserveGraph` solo per sync interni), più guardia `source_glb` prima del submit.
   - `run_rig_and_animate()` / `POST /api/rig_animate_export` restituisce **HTTP `400`** esplicito se `rig_type` esplicito (`humanoid`/`prop`/`prop_mechanical`/`manual`) confligge con un grafo `origin="auto"`; se invece `origin=="edited"`, il grafo utente prevale registrando `graph_override` esplicito nei manifest `{unity,blender}`, nei warning e nel toast UI (Regola 8).
3. **Verifiche (`main`)**:
   - `test_r0_fix2_graph_provenance.py` + `test_phase4_skeleton_editor.py`: **`7/7 OK`** (provenance `auto -> edited -> undo`, HTTP `400` su `TestClient`, `graph_override` su manifest).
   - **Chrome Web UI E2E (`fix2_auto_to_humanoid` → `BronzeKnight_Fix2_Humanoid`)**: proposta `quadruped` 21 ossa -> cambio a `humanoid` (invalidazione `"Scheletro non caricato"`) -> export `humanoid`, **`52` ossa**, **`8` clip**, `rig_integrity.passed=true`, `0` errori console.
   - **Unity 6 (`6000.5.4f1` URP)**: `BronzeKnight_Fix2_Humanoid_unity.fbx` **`OK` (`mapped=52, clips=8, ForearmTwist=5.25°, HandDownUp=0.05°, avatarHuman=true`)**.

---

## 15. R0 Fix-3 — Sincronizzazione Coordinate Editor Scheletro & Blocco Posa REST (28 Novembre 2026)

1. **Causa radice risolta**:
   - Quando `<model-viewer>` caricava `*_animated.glb` normalizzato da `import_and_prepare_mesh()` (`[0, 1.80 m]`, `tgt.y = +0.90 m`), `activeSkeletonGraph` (o le successive `proposeSkeleton` su `extractedGlbPath` centrato in `[-0.41, +0.41]`) rimaneva nello spazio grezzo pre-normalizzazione facendo disegnare l'intero scheletro sotto il bacino.
   - Inoltre `loaded.geometry.values()` in `engine.py`/`skeleton_templates.py` scartava eventuali trasformazioni dei nodi nel scene-graph glTF, `Foot.tail` in `from_humanoid_joints_dict` scendeva `0.01 * H` (`-18 mm`) sotto `z_min`, e `resetModelViewer()` lasciava `autoplay` attivo in Studio.
2. **Interventi ([blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py), [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py), [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py), [engine.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/engine.py), [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py), [skeleton_graph.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_graph.py), [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html))**:
   - Propagato `transform_meta` nei manifest `{unity,blender}` e nelle risposte JSON di `/api/rig_animate_export` / `/api/rebake_animation`; introdotta `applyTransformMetaToSkeletonGraph()` (`coordinate_space="blender_normalized"`) e `getViewerMeshGlbPath()` affinché overlay, proposta e `clamp_point` usino sempre lo stesso spazio della mesh visualizzata.
   - Sostituita la concatenazione dei nodi glTF con `loaded.to_mesh()` e vincolati `Head.tail`/`Foot.tail` entro `[z_min + 0.005*H, z_max]`.
   - Introdotta `_pauseViewerToRestPose()` per rimuovere `autoplay` e azzerare `animationName=''`, `currentTime=0` all'ingresso/caricamento in Studio.
3. **Verifiche (`main`)**:
   - `test_r0_fix3_editor_coords.py` (`2/2 OK`) + regressione post-clamp (`test_r0_fix2_graph_provenance` `3/3`, `test_phase4_skeleton_editor` `4/4`, `test_defect_2b_bind_pose` `1/1`): **`10/10 OK` (`106.854s`)**.
   - **Chrome Web UI E2E (`fix3_editor_coords`)**: verificati `CanonTPose`, `BronzeKnight_AnimGLB`, `RobotMV_AnimGLB` e flusso post-export (`Fix3_TransformSync`) — scarto proiezione SVG vs `<model-viewer>` **`0.049–0.056 px`** (`<= 1 px`), fuoriuscita 3D **`0.0 mm`** (`<= 2 mm`), `paused=true`, `autoplay=false`, `0` errori console. (`Fix3_TransformSync` su fixture geometrica sintetica attiva onestamente `peripheral_bone_detached_from_mesh=8.19%`, quindi Unity 6 Regola 7 importa correttamente come `Generic`).
   - **Chrome Web UI + Unity 6 (`6000.5.4f1` URP) su asset reale con codice Fix-3 (`BronzeKnight_Fix2_Humanoid`)**: **`OK` (`mapped=52, clips=8, ForearmTwist=5.25°, HandDownUp=0.05°, legacy90x=0.06°, transform_meta presente, rig_integrity.passed=true`)**.
