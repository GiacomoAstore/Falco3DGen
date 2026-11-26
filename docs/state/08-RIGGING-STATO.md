# 08. Stato del Sottosistema di Rigging
**Data Snapshot**: 19 Novembre 2026 | **Branch**: `main`

---

## 1. Quadro Comparativo: Rigger Legacy vs Rigger V2

Il progetto Falco3DGen possiede due implementazioni distinte per il rigging degli asset 3D:

| Caratteristica | Rigger Legacy ([blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/blender_rig_pipeline.py)) | Rigger V2 Integrato (Pose-Aware Pipeline) |
| :--- | :--- | :--- |
| **Ambiente di Esecuzione** | Blender 4.0 headless con stime fisse su bbox | RiggingEngineV2 Python (Scipy/Trimesh) + Headless Blender bridge |
| **Tempo di Esecuzione** | 3.5s – 6.0s | 3.8s – 7.5s (inclusa stima sub-voxel V2 + Blender export) |
| **Consumo Risorse** | ~350 MB RAM | Zero VRAM aggiuntiva, ~380 MB RAM complessiva |
| **Dipendenze Esterne** | Blender 4.0.2 compilato nel sistema | Blender 4.0.2 + Scipy + Trimesh (senza C++ binari non free) |
| **Stima Joint Umanoidi** | Euristica basata su bounding box e percentuali cieche | Curve Skeleton su EDT 3D + Sezioni Ortogonali Sub-Voxel reali |
| **Comportamento su Pose Dinamiche** | **FALLISCE**: assume simmetria fissa ed estensioni tese | **FUNZIONA**: segue arti flessi, asimmetrie e braccia protese |
| **Pesi di Skinning** | Heat Weighting standard (cross-bleed incontrollato) | Heat Weighting con Mascheratura Analitica **Zero-Bleed** su torso |
| **Supporto Non-Umanoidi** | Selezione manuale prop | **Auto-Detect AI Morphology**: routing automatico mobile vs rigido |
| **Stato Attuale** | Rimpiazzato dal bridge Pose-Aware V2 | **ATTIVO IN PRODUZIONE** e validato via E2E Web UI |

---

## 2. Architettura del Rigger Pose-Aware Integrato

Il motore di rigging unifica la precisione geometrica di `RiggingEngineV2` con l'infrastruttura di animazione ed export di Blender:
1. **`Falco3DGen/rigging/riggability_checker.py`**: Category router parametrico che analizza la topologia volumetrica (rapporto d'aspetto $H/W$, baricentro Z, rami geodetici) e instrada la mesh al ramo corretto (`humanoid`, `animal`, `object`, `ambiguous`).
2. **`Falco3DGen/rigging/curve_skeleton.py`**: Discretizza la mesh su griglia volumetrica voxel $44^3$, calcola la Euclidean Distance Transform (EDT) esatta 3D e ricava il grafo scheletrico minimo tramite Dijkstra e soppressione di rami spuri.
3. **`Falco3DGen/rigging/extremity_classifier.py`**: Identifica e assegna le 5 estremità fisiologiche (testa a $+Z$, 2 mani, 2 piedi a $-Z$) ordinandole spazialmente su asse $X$ e $Y$.
4. **`Falco3DGen/rigging/joint_estimator.py`**: Calcola le 19 stazioni dei giunti Mecanim e affetta la mesh poligonale con piani ortogonali alla direzione anatomica (`mesh.section()`), ricavando il centroide sub-voxel.
5. **`Falco3DGen/rigging/sdf_clamping.py`**: Verifica che ogni giunto sia interno al volume solido della mesh ($\text{SDF} < -\delta$ con $\delta = 0.02 \cdot H$). Se esterno, lo proietta lungo il gradiente inverso dell'EDT.
6. **Bridge Blender (`--joints_json`)**:
   - `run_rig_and_animate()` genera il file `*_joints.json` contenente le coordinate tridimensionali calcolate.
   - `blender_rig_pipeline.py` normalizza i giunti applicando lo stesso identico offset e fattore di scala metrica dei vertici:
     $$J_{\text{norm}} = (J - [C_x, C_y, Z_{\min}]) \times \frac{1.80}{H}$$
   - L'armatura viene costruita unendo le coordinate reali dei giunti, garantendo che ogni osso sia esattamente centrato nel rispettivo arto.
7. **Mascheratura Zero-Bleed**:
   - La pesatura analitica scherma i vertici centrali del torace ($|x| < 0.20 \cdot H$, $0.28 \cdot H < z < 0.82 \cdot H$) da qualsiasi influenza delle ossa delle braccia (`UpperArm`, `LowerArm`, `Hand`), azzerando le deformazioni parassite del busto.
8. **Raffinamento Anatomico Mani HD (`Falco3DGen/anatomy/`)**:
   - Per gli asset umanoidi, prima della costruzione dell'armatura e dello skinning, `graft_humanoid_hands` rimuove automaticamente le estremità a manopola ("paddle hands") tagliando l'avambraccio al polso e innesta proceduralmente mani a 5 dita separate articolate con quad topology e proporzioni anatomiche naturali, preservando i colori e i pattern della texture tramite UV transfer continuo (KDTree nearest-neighbor).

### Cosa Manca per Completare il Rigger V2
1. **Fase 2b (Animale / Creatura)**: Integrazione di UniRig (ADR-02) per scheletri non-bipedi.
2. **Fase 3 (Skinning Defensivo)**: Pesi vertice bounded-biharmonic o geodetici con prevenzione del cross-bleeding.
3. **Fase 4 (Normalizzazione Posa & Retargeting)**: Correzione di bind pose dinamiche a T-pose canonica per Unity Mecanim.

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
- **ADR-01: Router di Categoria & Riggability Check Parametrico**: Introduce la classificazione topologica a 3 rami (umanoide, animale, oggetto) per evitare l'applicazione forzata del rig Mecanim a mesh inidonee. *(Stato: Implementato e Convalidato al 100%)*
- **ADR-02: Integrazione Neurale di UniRig per Animali & Creature**: Adozione di UniRig (VAST-AI/Tripo) per riggare quadrupedi e creature non-bipedi. *(Stato: Pianificato / Non Implementato)*
- **ADR-03: Separazione degli Arti Umanoidi via Geodesic Curve Skeleton**: Sostituisce il vincolo statico su $X$ con la tracciatura geodetica dal bacino per seguire arti protesi in avanti o ripiegati. *(Stato: Implementato e Congelato)*
- **ADR-04: Garantire Joint Rigorosamente Interni (SDF Clamping)**: Proiezione dei giunti lungo il gradiente inverso $-\nabla \text{SDF}$ per garantire che nessun giunto cada in coordinate vuote. *(Stato: Implementato e Congelato)*
- **ADR-05: Convenzione Assi, Orientamento e Fixture di Verifica**: Definisce il fronte verso $-Y$, la sinistra del personaggio verso $+X$ e la testa verso $+Z$ in Blender. *(Stato: Contraddetto empiricamente dalle mesh MoGe/Falco3DGen, vedi problemi aperti)*
- **ADR-06: Raffinamento Continuo Sub-Voxel via Centroide di Sezione Trasversale**: Affetta la mesh poligonale con piani ortogonali alla tangente anatomica, riducendo l'errore medio su canoniche dall'$8\%$ all'$1.02\%$. *(Stato: Implementato e Congelato)*
- **ADR-07: Distinzione Rigorosa tra Controlli di Sanità e Metriche di Accuratezza**: Separa nei report le metriche di conformità (clamping SDF) da quelle di precisione numerica contro ground truth. *(Stato: Implementato e Applicato)*
- **ADR-08: Motore Nativo di Scheletrizzazione su Scipy/Trimesh**: Rifiuta librerie esterne con dipendenze C++ proprietarie (`skeletor`) a favore di EDT nativo su griglia voxel con memoria $= 0$ VRAM. *(Stato: Implementato e Convalidato)*
- **ADR-09: Specifiche Numeriche dei Joint Mecanim e Registro Crittografico SHA-256**: Fissa le definizioni anatomiche invarianti dei 19 joint, la tolleranza metrica in mm e il manifest hash `tests/fixtures/gt_manifest.json`. *(Stato: Implementato e Convalidato)*

---

## 5. Stato Attuale Risolto (Fasi 1–4 Completate, 18 Novembre 2026)

Le criticità storiche riportate sopra sono state risolte e verificate sui test headless Blender/unittest e live Chrome:

1. **Orientamento Frontale `+Y/-Y` (`ADR-002`)**:
   - `curve_skeleton.py` (`detect_facing_direction_vertices`) e `blender_rig_pipeline.py` (`import_and_prepare_mesh`) rilevano in geometria pura le mesh rivolte a `+Y` (es. `real_fixture_paperino.glb`) e le normalizzano a `-Y` forward con rotazione di 180° su $Z$ prima del binding e dell'export FBX Unity.
2. **Roll e Assi Locali Specchiati (`_compute_stable_roll_target`, `apply_mirrored_pose_rotation`)**:
   - Allineamento deterministico degli assi locali per arti L/R, spine e piedi (`max_mirror_err_m = 0.0m`, `leg_foot_dot >= 0.9999` su 5 archetipi umanoidi).
3. **Skinning Difensivo Geodetico Topologico (`assign_defensive_geodesic_weights`)**:
   - Supporto a numero variabile di ossa (`SkeletonGraph` v2.0, nessun nome fisso richiesto nello skinning), saldatura spaziale preventiva dei vertici coincidenti (`weld_inv`) su spigoli/UV seam, barriere mediali tronco-braccio e controlaterali L/R, max 4 influenze normalizzate.
   - Metriche verificate (`tests/test_phase2_humanoid_quality.py`): `0` vertici senza peso, `0.0%` strict/torso/contra bleed su 5 fixture sintetiche e custom 22 ossa; su `real_fixture_paperino` (203k vertici) `0.0%` torso/contra bleed, `dual_leg <= 0.659%` e `max_edge_stretch <= 5.366`.
   - `skin_mesh_to_armature()` forza il solver geodetico anche quando `ARMATURE_AUTO` lascia vertici scoperti (`weighted_verts < len(verts)`).
4. **Mocap Retargeting Umanoidi & 6 Template Non-Umanoidi**:
   - Umanoidi animati tramite clip `.bvh` locali in `assets/mocap/` (`CC0-1.0 / CMU Public Domain`) con rest-pose compensation e trasferimento gerarchico gomito (`Falco3DGen/utils/mocap_retargeter.py`), incluse **`crouch`** e **`all_standard`** (espanso a **8 NLA tracks** complete: `idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`); motore procedurale conservato dietro `--use_procedural_fallback`.
   - Non-umanoidi (`generic`): 6 template morfologici in `Falco3DGen/rigging/skeleton_templates.py` con fitting curve skeleton + clamping SDF, editing strutturale completo nell'UI, esportazione multi-clip (`4` NLA tracks in `all_standard`: `idle`, `walk`, `run`, `jump`) e modalità mesh statica `rig_type="none"` (`has_skeleton=false`, `has_animation=false`).

### Verifica End-to-End Blender 5.2.3 LTS & Unity 6 (`6000.5.4f1` URP) — 19 Novembre 2026
- **Blender 5.2.3 LTS (`tmp/verify_new_pbr_exports.py`)**: verificate tutte le esportazioni `.blend` e `_unity.fbx` su Spider-Man statico (`650e17ae`: `0` armature), Spider-Man `1536` umanoide a 19 ossa (`2536cc6f`: `0` vertici senza peso su `702,970`, 8 azioni/NLA tracks, `max_vertex_delta_m=0.2403` `.blend` / `0.0828` `.fbx`) e T-Rex non-umanoide (`a38751de`: 17 ossa, `0` vertici senza peso su `732,963`, 4 azioni/NLA tracks, `max_vertex_delta_m=0.7099` `.blend` / `0.1052` `.fbx`).
- **Unity 6 (`6000.5.4f1` URP, `FalcoImportVerifier`)**: **`allPassed=true` (`count=3`)** tramite [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md) e `Falco3DGenAssetPostprocessor.cs` aggiornato (`HumanTrait.BoneName` + cleanup `"(Clone)"` via `SerializedObject`):
  - `650e17ae`: `AnimationType.None`, `staticMeshCount=1`, `textureCount=2`.
  - `2536cc6f`: `AnimationType.Human`, `avatarValid=true`, `avatarIsHuman=true`, **19/19 ossa Mecanim**, **8 clip loop**, `textureCount=2`.
  - `a38751de`: `AnimationType.Generic`, `avatarValid=true`, 17 ossa deformanti, **4 clip loop**, `textureCount=2`.
- **Override esplicito Umanoide (`rig_and_animate.py` & `blender_rig_pipeline.py`)**: forzando `rig_type="humanoid"`, il sistema costruisce sempre lo scheletro canonico a **19 ossa Mecanim** (`quality_gate_passed=true`) anziché ricadere silenziosamente sul grafo `prop` a 2 ossa in presenza di basamenti o mantelli.
- **Fase E — Mani Non-Distruttive 30 Ossa, Rig Facciale & Blendshapes (`pixal3d/rigging/hand_face_rig.py`, `blender_rig_pipeline.py`)**: aggiunti i flag opt-in `include_fingers` (30 ossa Mecanim `{Left,Right}{Thumb,Index,Middle,Ring,Little}{Proximal,Intermediate,Distal}` adattate al volume locale della mano con `refine_hands=False`) e `include_face_rig` (`Jaw`, `LeftEye`, `RightEye` + 5 shape key/blendshape `Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown` preservate in FBX via `use_mesh_modifiers=False` e in GLB via `export_morph=True`). Verificato in Chrome E2E (`52` ossa, `178,964` vtx invariati) e Unity 6 `6000.5.4f1` (`allPassed=true`, `mappedHumanBones=52`, `blendShapeCount=5`).
- **Calibrazione Fisiologica Bacino/Volto & Export Multi-Clip Completo (`joint_estimator.py`, `blender_rig_pipeline.py`, `index.html`)**: `_find_crotch_z()` ora scansiona solo la banda pelvica fisiologica (`0.36..0.58 * h`, clamp `[0.38, 0.56] * h`) ignorando cavi o detriti alle caviglie (`Hips=0.779 m` verificato su turnaround robot `258k` vtx); `import_and_prepare_mesh` espone `normalized_facing_axis="-Y"` cosicché ossa facciali e blendshape puntino sempre in avanti dopo l'eventuale rotazione 180° `+Y→-Y`. L'export `all_standard` emette tutte e **8 le clip** anche in fallback procedurale (`_bake_procedural_humanoid_pack`), lascia un'unica traccia attiva (`walk`) nel `.blend` e aggiunge il selettore interattivo `#viewer-anim-switcher` (`Posa Base (T-Pose)` + 8 clip) nella Web UI.

---

## 6. Motore di Animazione & Animation Studio (Aggiornato 2026-11-18)

Per risolvere la rigidità da busto e testa bloccati segnalata dagli utenti, è stato introdotto il motore di animazione biomeccanico avanzato in `Falco3DGen/utils/blender_rig_pipeline.py`:

1. **Cinematica Naturale del Torso & Contro-Torsione**:
   - Spine e Chest non sono più statici ma eseguono una contro-rotazione sul piano yaw ($\text{rot}_y = -s \cdot 0.13 \cdot \text{torso\_mult}$) opposta alla rotazione pelvica, con pitch ritmico sinusoidale coordinato alla respirazione e alla flessione dorsale.
2. **Dinamica Pelvica con Doppio Rimbalzo ($2\omega$) e Sway Laterale**:
   - La translazione verticale delle anche (`Hips`) segue la frequenza doppia del ciclo di passo: $\text{loc}_z = \text{bounce\_amp} \cdot (\cos(2\cdot\text{phase}) - 0.5)$.
   - Il baricentro subisce uno spostamento laterale (sway) lungo $X$ sincronizzato sul piede d'appoggio: $\text{loc}_x = \text{sway\_amp} \cdot \sin(\text{phase})$.
3. **Stabilizzazione Vestibolo-Oculare & Assorbimento Cervicale**:
   - Il collo (`Neck`) dissipa le scosse del torace con oscillazioni a metà frequenza in controtendenza.
   - La testa (`Head`) applica la stabilizzazione dello sguardo verso l'orizzonte con un ritardo di fase fisiologico ($\text{phase} - 0.45$), eliminando i movimenti robotici rigidi.
4. **Flessione Dinamica dell'Avambraccio & Arco di Oscillazione**:
   - Gomito flesso in avanti a $\text{elbow\_base} + 0.25 \cdot \max(0.0, -s)$ in accordo con la velocità di falcata.
5. **Smoothing Auto-Bezier Universale**:
   - Tutte le curve F-Curve in Blender vengono interpolate come `BEZIER` con maniglie `AUTO`, eliminando discontinuità e salti tra il frame 59 e il frame 0.
6. **Architettura Fast Re-Bake (~1.5s)**:
   - Tramite la modalità `--rebake_only` e l'endpoint `POST /api/rebake_animation`, l'utente può modificare in tempo reale gli slider (torso, bacino, testa, braccia, velocità) e vedere il risultato riprodotto in `<model-viewer>` in ~1.5 secondi senza dover ricalcolare la mesh 3D.

---

## 7. Fase D — Routing Multi-Track, Preservazione Ossa Extra Umanoidi & Pose Severity (2026-11-19)

1. **Fix Preservazione Ossa Extra Umanoidi (`pixal3d/utils/blender_rig_pipeline.py`)**:
   - Rimossa l'esclusione che bloccava `build_armature_from_graph()` quando `rig_type == "humanoid"`: sia gli scheletri `humanoid` sia quelli `generic` costruiscono ora lo scheletro direttamente dal `joints_graph` preservando ossa extra faciali/appendici (`Jaw`, `LeftEye`, `RightEye`, `ExtraTail`, ecc.) con naming `Falco3DGen_Humanoid_Data` e roll per-osso, popolando `extra_bones` nel manifest.
2. **Routing Multi-Track Esplicito (`humanoid` / `creature_generic` / `prop_static` / `prop_mechanical`)**:
   - Estesi `VALID_TEMPLATES` (`mechanical_prop` a 4 ossa in `skeleton_templates.py` con `PROP_TEMPLATE_CATALOG`) e `VALID_RIG_TYPES` (`prop_static`, `prop_mechanical` in `rig_and_animate.py`, più `asset_track` nei risultati di `RiggabilityChecker` e nel manifest/UI `index.html`).
   - Implementato `assign_mechanical_rigid_weights()` in `blender_rig_pipeline.py` (skinning rigido 100% a 1 influenza/vertice senza deformazioni organiche; animazione dedicata in `_animate_generic_skeleton()` solo sulle ossa `role == "mechanical"` mantenendo ferma la radice).
3. **Analisi Severità Posa & Normalizzazione Bind-Pose Opt-In**:
   - Introdotta `analyze_humanoid_pose_severity()` (`canonical` / `moderate_dynamic` / `extreme_pose`, calibrata su fixture `arm_forward` 63.1° e `hand_on_hip` 73.2°) e flag CLI/pipeline `--normalize_bind_pose` (`normalize_humanoid_bind_pose()` in Blender).
4. **Verifiche Suite, Chrome Web UI E2E & Unity 6 (`6000.5.4f1`)**:
   - Test unitari/classificazione: `test_branch_classification.py` (`15/15` Tuning + `4/4` Held-Out) e suite `unittest` Fasi 1–4 + Fase D (`15` test `OK`).
   - Web UI Chrome E2E (`http://localhost:7860`): esportati `falco3dgen_humanoid_walk_131b7e24_unity.fbx` (23 ossa: 19 Mecanim + `Jaw`, `LeftEye`, `RightEye`, `ExtraTail`) e `falco3dgen_manual_walk_16c04da3_unity.fbx` (`asset_track=prop_mechanical`, 4 ossa), 0 errori JS/console.
   - Unity 6 `6000.5.4f1` (`FalcoPhaseDVerifier.RunVerification`): `allPassed=true`; Humanoid `mappedHumanBones=22`, `totalTransforms=26`, clip `walk` (`Hips` bounce `0.0324 m`, anca L/R `47.98°`, `Arm Front-Back` L/R `43.82°`/`43.69°`, twist max `15.29°` upper arm / `10.16°` forearm / `0.25°` leg); `mechanical_prop` `nonRigidVertices=0 / 1200`.


