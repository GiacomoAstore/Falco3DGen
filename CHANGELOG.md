# Changelog di Falco3DGen

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.
Il formato è basato su [Keep a Changelog](https://keepachangelog.com/it/1.0.0/) e aderisce al versionamento per fasi concordato con il committente.

---

## [Unreleased] - UI 100% Italiana, Opt-In Scheletro/Animazioni, Parità PBR, Fix `1536` & Verifica Unity 6 / Blender 5.2.3 - 2026-11-19
### Aggiunto
- **Localizzazione Integrale Web UI in Italiano & Opzioni Opt-In (Default OFF)** (`index.html`, `pixal3d/utils/rig_and_animate.py`, `pixal3d/utils/blender_rig_pipeline.py`):
  - Tradotta l'intera interfaccia (`1. Crea Modello 3D`, `2. Studio Scheletro e Animazioni`, badge, controlli e dialoghi) in italiano.
  - Introdotti i selettori `#enable-skeleton-check` (*Aggiungi Scheletro (Rigging)*) e `#enable-animation-check` (*Genera Animazioni*) **entrambi disattivati di default**: l'export predefinito genera mesh statiche pure (`rig_type="none"`, `has_skeleton=false`, `has_animation=false`), mentre l'attivazione dello Studio abilita lo scheletro su richiesta.
  - Camera stabile di default in *Studio Scheletro e Animazioni* (`auto-rotate` disattivato, delta angolo orbitale verificato `thetaDelta === 0`, pulsanti vista rapida *Fronte / Retro / Sinistra / Destra / Alto / Reset*).
- **Tutte le 8 Clip Umanoidi & Pacchetto Multi-Clip `all_standard`** (`assets/mocap/index.json`, `pixal3d/utils/mocap_retargeter.py`, `pixal3d/utils/blender_rig_pipeline.py`):
  - Espanso `standard_pack` (`all_standard`) a tutte le **8 animazioni umanoidi** (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`) e **4 clip** per creature generiche (`idle`, `walk`, `run`, `jump`), esportate su NLA tracks separate in `.blend`, `.glb` e `.fbx` (`action=None`, `bake_anim_use_nla_strips=True`, `bake_anim_use_all_actions=False`).
- **Parità PBR Lossless `.glb` / `.fbx` / `.blend` Studio HDRI** (`app.py`, `pixal3d/utils/blender_rig_pipeline.py`):
  - `extract_glb_api` esporta GLB con texture PNG lossless (`extension_webp=False`) ed è stata rimossa la decimazione silenziosa a `250000` in `setTargetEngine('unity')`.
  - `prepare_pbr_materials_for_export` converte i materiali glTF (eliminando i nodi `Separate Color` incompatibili con FBX e le texture WEBP) in PNG **4096×4096** (`_albedo`, `_metallic`, `_roughness`) impacchettati.
  - `setup_studio_scene_for_blend` configura nei file `.blend` la scena HDRI (`assets/hdri/forest.exr`), 3 luci studio, Camera centrata e profilo `AgX` senza inquinare gli export `.fbx`.
- **Pulsante Unificato di Pulizia Workspace & Repository Essenziale su `main`** (`app.py`, `index.html`, `.gitignore`, `tests/test_chrome_studio_e2e.js`):
  - Esteso `purge_system_cache` (`POST /api/clean_cache`) e `get_cache_status` (`GET /api/cache_status`) per eliminare con un click (`#btn-clear-cache` *Pulisci File* e `#btn-clean-gallery` *Pulisci Tutti i File*) tutti i file generati in `tmp/`, `exports/` (PNG, GLB, FBX, BLEND) e le clip runtime autorigeneranti in `assets/mocap/` (`*.bvh`, `index.json`), liberando la VRAM e aggiornando dinamicamente la galleria tramite il nuovo endpoint `GET /api/samples` (zero richieste HTTP 404 su repository pulito).
  - Rimossi da Git e aggiunti a `.gitignore` tutti i PNG dimostrativi, screenshot, artefatti di test, HDRI non utilizzati e clip `.bvh` autogenerate (su `main` restano solo i 3 HDRI `.exr` necessari a runtime: `forest.exr`, `sunset.exr`, `courtyard.exr`).
- **Consolidamento Repository su `main`**:
  - Unito `feat/skeleton-animation-studio-v2` su `main` (`git merge --ff-only`, commit `a3d0a78`) ed eliminati tutti i branch locali secondari.

### Corretto
- **Stabilità VRAM `1536_cascade` & Fedeltà Colori/Immagine** (`pixal3d/trainers/flow_matching/mixins/image_conditioned_proj.py`, `pixal3d/pipelines/pixal3d_image_to_3d.py`, `pixal3d_mv_image_to_3d.py`, `app.py`):
  - Campionamento sparso della proiezione 3D sulle sole coordinate attive (`sparse_coords`), riducendo la VRAM della griglia di proiezione `96³` da ~14.5 GB a ~0.4 GB.
  - Cache `_LAST_DINO_EXTRACTION` indicizzata con `hashlib.blake2b` sui byte effettivi dell'immagine anziché `id()` Python (eliminando riusi spuri di feature/colori), pulizia cache garantita in `finally:` e auto-matting `_needs_background_matting` in `_run_3d_generation`.
- **Override Esplicito Umanoide 19 Ossa & Mapping Unity 6** (`rig_and_animate.py`, `blender_rig_pipeline.py`, `docs/state/UNITY-CHECKLIST.md`):
  - Forzando `rig_type="humanoid"`, il sistema genera sempre lo scheletro canonico a 19 ossa Mecanim invece di ripiegare sul grafo `prop` a 2 ossa in presenza di basamenti.
  - In `Pixal3DAssetPostprocessor.cs`, sostituito il dizionario con nomi spaziati con `UnityEngine.HumanTrait.BoneName` + rimozione `"(Clone)"` via `SerializedObject` su `m_HumanDescription.m_Skeleton`.

### Verificato (Chrome Web UI, Blender 5.2.3 LTS & Unity 6 `6000.5.4f1` URP)
- **`tests/test_phase3_mocap_animations.py`**: **3/3 OK** (`Ran 3 tests in 12.859s`) dopo rimozione manuale di `assets/mocap/*.bvh` e `index.json` (rigenerazione automatica da zero verificata per tutte le 8 clip `all_standard`).
- **`tests/test_chrome_studio_e2e.js --fast-studio`**: **PASSED** con `0` eccezioni JS, `0` errori console/404, verifica camera ferma in Studio, export crouch/walk e pulizia completa UI via `#btn-clear-cache` (`238` file / `1396.21 MB` rimossi -> `Pulisci File (0 MB)`, `models=0`).
- **Test E2E su Chrome + Blender 5.2.3 LTS**: validati Spider-Man `1536` statico (`650e17ae`: `702,970` vertici, `0` armature), Spider-Man `1536` Umanoide a 19 ossa / 8 clip (`2536cc6f`: `0` vertici scoperti, render Studio Cycles, reimport FBX) e T-Rex non-umanoide (`a38751de`: `732,963` vertici, 17 ossa, 4 clip).
- **Verifica Unity 6 (`6000.5.4f1` URP — `FalcoImportVerifier`)**: **`allPassed=true` (`count=3`)** su `650e17ae` (`None`, `textureCount=2`), `2536cc6f` (`Human`, **19/19 ossa Mecanim**, **8 clip loop**, `textureCount=2`) e `a38751de` (`Generic`, 17 ossa, **4 clip loop**, `textureCount=2`).

---

## [Unreleased] - Fasi 1–5: Skeleton & Animation Studio v2, Mocap Retargeting, Skinning Geodetico e Editor Non-Umanoidi - 2026-11-18
### Aggiunto
- **Contratto `SkeletonGraph` v2.0 & Manifest Arricchito (`pixal3d/rigging/skeleton_graph.py`)**:
  - Formato a grafo con numero variabile di ossa (`id`, `name`, `parent`, `head`, `tail`, `source_type`, `role`, `side`), operazioni strutturali complete (`move_joint`, `add_child_bone`, `subdivide_bone`, `add_chain`, `remove_bone` single/branch, `rename_bone`, `reparent_bone`), Undo/Redo, validazione topologica in tempo reale e downgrade automatico da `humanoid` a `generic` se viene rimossa/rinominata un'ossa Mecanim obbligatoria.
  - Manifest estesi con `rig_type`, `resolved_rig_type`, `template_type`, `joints_origin` (`auto`/`manuale`/`auto+corretto`), `confidence`, `quality_gate_passed`, `fallback_reason`, `animation_source`.
- **Qualità Scheletro Umanoide & Skinning Difensivo Geodetico (`pixal3d/utils/blender_rig_pipeline.py`)**:
  - Roll e assi locali specchiati L/R (`max_mirror_err_m = 0.0m`, `leg_foot_dot >= 0.9999` su 5 fixture umanoidi).
  - Normalizzazione globale `+Y -> -Y` in `import_and_prepare_mesh` e `ADR-002` (ibrido rest-pose + fallback manuale).
  - Skinning difensivo geodetico/topologico agnostico ai nomi delle ossa con **saldatura spaziale dei vertici coincidenti (`weld_inv`)** su spigoli/UV seam, barriere mediali/bilaterali per arto, max 4 influenze e normalizzazione esatta (`0.0%` bleed su torso/controlaterale across synthetic + 22-bone skeletons e `dual_leg <= 0.659%` su `real_fixture_paperino` 203k vertici).
- **Libreria Mocap Locale BVH, Retargeting & Animazioni Generic (`assets/mocap/`, `pixal3d/utils/mocap_retargeter.py`)**:
  - 8 clip `.bvh` canoniche loopable a 30 FPS (`idle`, `walk`, `run`, `jump`, **`crouch`**, `combat`, `wave`, `spin`) + `index.json` con audit licenze esplicito (`CC0-1.0 / CMU Public Domain` ridistribuibili; Mixamo marcato esplicitamente non ridistribuibile, supportato solo per clip locali utente via alias `mixamorig:*`).
  - Retargeting Blender con compensazione esatta della rest-pose e trasferimento gerarchico gomito/polso per evitare compenetrazioni su A-pose; pacchetto multi-clip **`all_standard`** (5 NLA tracks Unity/Blender) e modalità **`none`** (bind pose pulita). Motore procedurale legacy mantenuto dietro flag `--use_procedural_fallback`.
  - Motore di animazione morfologico `_animate_generic_skeleton` guidato da `role`/`side` per quadrupedi, volatili, serpenti/pesci e creature custom (`none`, `idle`, `walk`, `run`, `jump`).
- **Template Non-Umanoidi, Endpoint Editor & Rinnovo UI Skeleton & Animation Studio (`pixal3d/rigging/skeleton_templates.py`, `app.py`, `index.html`)**:
  - 6 template morfologici (`humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) con auto-fit su curve skeleton + bounding box fallback + `SDFClamper`.
  - Nuovi endpoint `POST /api/skeleton/propose`, `POST /api/skeleton/edit`, `POST /api/skeleton/clamp_point`, `POST /api/upload_glb`, `GET /api/mocap/library`.
  - UI rinnovata a 2 modalità (`1. Crea Modello 3D` e `2. Skeleton & Animation Studio` standalone/inline), overlay SVG 3D->2D sincronizzato con `<model-viewer>`, drag giunti con simmetria X, click superficie SDF (`positionAndNormalFromPoint`), toolbar strutturale e Undo/Redo.
  - Verificato end-to-end in Google Chrome reale (`tests/test_chrome_studio_e2e.js`: 7/7 step PASSED con 0 errori JS, screenshot `01..06` in `docs/state/screenshots/`).
- **Documentazione & Unity Checklist (`docs/state/UNITY-CHECKLIST.md`)**:
  - Checklist manuale Unity Humanoid/Generic + script `Pixal3DAssetPostprocessor.cs` (marcato **`NON VERIFICATO`** in assenza di Unity Editor locale).
### Corretto (Live Chrome DevTools Verification)
- **Sync stato UI Studio (`index.html`)**:
  - Reset automatico di `#skeleton-template-select` e modalità `auto` al caricamento di un nuovo `.glb` in `uploadGlbToStudio()` / `startExtraction()`, impedendo il riutilizzo del template precedente (es. `humanoid` su quadrupede/volatile).
  - Ripristino sincronizzato di `#rig-type` / `#rig-mode-selector` (`humanoid` / `manual`) dopo `Undo`/`Redo`/`Reset` in `applySkeletonEdit()`, mantenendo `rig_type: humanoid` e `mocap_bvh` nel re-bake successivo.
  - Helper `setViewerAnimatedGlb()` che imposta `viewer.animationName` sul clip selezionato ed allarga `#skeleton-template-select` a `230px` (evitando troncature).
- **Re-bake veloce Blender (`pixal3d/utils/blender_rig_pipeline.py`)**:
  - In `--rebake_only`: pulizia di scene residuali (`reset_scene()`), NLA tracks/`bpy.data.actions` precedenti e widget glTF `Icosphere`, selezionando la mesh principale skinned (`vertex_count: 8656`) e preservando unicamente le clip appena generate.
- **Tooling Chrome 158 (`scripts/launch_chrome.js`)**:
  - Supporto alla verifica HTTP + `DevToolsActivePort` su Chrome 136+/158 (`chrome://inspect`) senza aprire WebSocket concorrenti bloccanti.

### Corretto (Qualità Scheletro, Facing +Y/-Y, Retargeting A-Pose & Animazioni Multi-Parte)
- **Rilevamento facing `+Y/-Y` e centratura giunti (`pixal3d/rigging/curve_skeleton.py`, `joint_estimator.py`, `sdf_clamping.py`)**:
  - `detect_facing_direction_vertices` distingue protusioni plantari bipedi reali da quadrupedi/volatili (`dog`/`bird` rilevati correttamente su `-Y`).
  - `JointEstimator` usa centroidi medi lungo il tubo brachiale (`ua_off` proporzionale al torso, taglio perpendicolare a `init_arm_dir`, esclusione rigonfiamenti ascellari) e `SDFClamper.clamp_joints` riapplica simmetria bilaterale X post-clamp (`max_mirror_err_m = 0.0` su 5 archetipi).
- **Template non-umanoidi adattivi (`pixal3d/rigging/skeleton_templates.py`)**:
  - Template `bird` allineato alle ali (`nz = 0.62`, `LeftWingShoulder z = 1.057`) con aggancio geometrico adattivo per ali/coda di volatili e colonne zampe di quadrupedi, forzando `X = center[0]` sulle ossa mediane (`side == "center"`).
- **Retargeting mocap A-Pose & skinning rigido multi-parte (`pixal3d/utils/mocap_retargeter.py`, `blender_rig_pipeline.py`, `assets/mocap/*.bvh`)**:
  - Retargeting virtual-T-pose uniforme (`rt0_virtual_map`) per `UpperArm`/`LowerArm`/`Hand` con propagazione esatta `tgt_world_out`, migliorando lo slancio delle braccia in `jump`.
  - Nuovo percorso Multi-Part Rigid Primitive Skinning (`4 <= n_comp <= 64`, `max_comp_verts <= 1500`) con filtro sagittale bounding-box (`core_half_x`) per mesh a blocchi/primitive, preservando lo skinning geodesico per mesh dense continue (`0.0%` bleed su torso/stretta/contralaterale, `5.317` stretch max su `203k` vertici) e uso automatico del file `*_blender.blend` lossless in `--rebake_only`.
- **Verifica visiva multi-frame & Chrome live**:
  - Suite `tests/test_phase1_foundations.py`–`test_phase4_skeleton_editor.py` (`12/12 OK`), `tests/test_branch_classification.py` (`15/15` tuning, `4/4` held-out), contact sheet Cycles (`docs/state/screenshots/anim_sheet_*.png`) e collaudo video end-to-end su Chrome (`http://localhost:7860/`) post-riavvio su umanoide (`crouch`/`jump`/`walk`), quadrupede (`walk`) e volatile (`walk`).

---

## [Unreleased] - Riorganizzazione Maschera Iniziale UI Cyber-Studio 2.0 & Workflow 1-Click Unity/Blender, Animation Studio Biomeccanico - 2026-11-17
### Aggiunto
- **Riorganizzazione Maschera Iniziale (UI) & Workflow 1-Click per Unity3D e Blender**:
  - **Dock Selettore Target Engine Intelligente (`#target-card-unity`, `#target-card-blender`)**:
    - Selezione rapida del motore di destinazione (Unity 3D vs Blender Studio) nella sidebar sinistra e nella dashboard centrale.
    - Pre-calibrazione automatica di scheletro umanoide Mecanim a 19 ossa, ottimizzazione simmetrica T-pose e target di decimazione mesh (250k facce per real-time game engine, 1M facce per Blender studio mesh).
    - Badge di stato dinamico `#active-target-badge` e box esplicativo contestuale `#target-engine-desc`.
  - **Pipeline Diretta 1-Click (`#oneclick-unity-btn`, `#oneclick-blender-btn`, `#studio-oneclick-unity-btn`, `#studio-oneclick-blender-btn`)**:
    - Funzione unificata `startOneClickPipeline(targetEngine)` che concatena in automatico:
      1. Generazione latente 3D (`generate_3d`)
      2. Estrazione mesh GLB decimata (`extract_glb_api`)
      3. Auto-rigging e gait kinematics biomeccanica in Blender (`/api/rig_animate_export`)
      4. Passaggio istantaneo allo Step 3 con anteprima 3D interattiva e trigger automatico del download del file `.fbx` (Unity) o `.blend` (Blender).
    - **Riduzione dei click necessari**: da 5 click sequenziali distribuiti su 3 step a **1 singolo click diretto**.
  - **Banner 1-Click integrato nel Multi-View Studio Card (`#oneclick-banner`)**:
    - Pulsanti rapidi luminescenti con gradienti dedicati (Teal Cyan per Unity, Vibrant Orange per Blender).
  - **Chips Ispirazione Prompt Rapidi**:
    - Chip interattivi a click singolo (`⚔️ Cyber Knight`, `🤖 Mecha Android`, `🦅 Cyber Falcon`, `🧙 Battle Mage`, `👾 Retro Hero`) con auto-popolazione del prompt e forzatura A/T-Pose per rigging.
  - **Preservazione Integrale di Tutti gli ID e Flussi Manuali**:
    - Piena compatibilità mantenuta per `#generate-btn`, `#extract-btn`, `#rig-btn`, `#download-fbx-btn`, `#download-blend-btn`, `#download-anim-glb-btn`, `#download-btn` e per la suite `test_e2e_browser.py`.

- **Animation Studio Interattivo & Motore di Animazione Biomeccanico**:
  - Motore di animazione biomeccanica avanzato in Blender ispirato ai principi di cinematica naturale e pattern di *BlenderGPT*:
    - **Contro-torsione attiva del busto**: rotazione differenziale e opposizione di fase di `Spine` e `Chest` rispetto a `Hips` per eliminare la rigidità da "tronco bloccato".
    - **Doppio rimbalzo pelvico ($2\omega$) e sway laterale**: calcolo del baricentro con rimbalzo verticale a frequenza doppia per ciclo di passo e spostamento trasversale lungo l'asse $X$ sull'arto portante.
    - **Stabilizzazione vestibolo-oculare della testa**: assorbimento armonico delle vibrazioni cervicali con `Neck` e ritardo di fase fisiologico della `Head` per mantenere lo sguardo stabile.
    - **Coordinazione e flessione gomiti**: oscillazione coordinata di spalle e braccia con flessione dinamica dell'avambraccio durante l'avanzamento.
    - **Smoothing Bezier Auto**: applicazione automatica di curve F-Curve con maniglie auto-bezier (`BEZIER`, `AUTO`) per transizioni perfettamente loopabili e fluide.
    - **Preset di movimento specializzati**: `walk` (passo naturale), `run` (scatto atletico), `idle` (respiro e sway organico), `combat` (guardia marziale dinamica), `jump` (salto e compressione), `wave` (saluto dinamico), `spin` (rotazione 360°).
  - **Fast Re-Bake Sub-Secondario (~1.5s)**:
    - Nuovo endpoint `POST /api/rebake_animation` che opera direttamente sull'armatura e sul GLB esistente senza dover rieseguire la diffusion né il remeshing voxel della mesh.
    - Modalità `--rebake_only` in `blender_rig_pipeline.py` che preserva la geometria e i pesi di skinning, sostituendo istantaneamente l'Action di animazione in 1.1 - 1.5 secondi.
  - **Interfaccia Web UI "Animation Studio" (`#animation-studio-section`)**:
    - Nuova card dedicata integrata nello Step 3 (`3. RESULT & RIG`) con badge `FAST RE-BAKE ~1.5s`.
    - Dropdown di selezione preset (`#studio-anim-preset`) sincronizzato con il selettore generale.
    - 5 slider interattivi con readout in tempo reale:
      - *Dinamica Busto / Torsione* (`#studio-torso`, 0.0 - 2.5x)
      - *Rimbalzo Bacino (2ω) & Sway* (`#studio-hip`, 0.0 - 2.5x)
      - *Stabilizzazione & Gaze Testa* (`#studio-head`, 0.0 - 2.5x)
      - *Ampiezza Braccia & Gomiti* (`#studio-arm`, 0.2 - 2.5x)
      - *Cadenza / Velocità* (`#studio-speed`, 0.5 - 2.0x)
    - Pulsante *"⚡ Ricalcola Animazione"* (`#rebake-anim-btn`) per rigenerare e visualizzare l'animazione al volo in `<model-viewer>` senza ricaricare la pagina.
    - Pulsante di reset rapido (`#reset-anim-sliders-btn`) per ripristinare i valori biomeccanici consigliati (1.0x).
  - **Collaudo Web UI E2E Completo via Subagent Browser**:
    - Eseguito test su `http://localhost:7860` con browser Google Chrome su modello umanoide: testato ricalcolo Walk Cycle e ricalcolo Run Cycle con torsione del busto calibrata a 1.5x in ~1.5s; confermata la fluidità del movimento, l'assenza di blocchi al busto/testa e la corretta riproduzione nel visualizzatore 3D (screenshot salvato in `docs/state/screenshots/09_animation_studio_biomechanic_motion_verified.png`).
- **Revisione Anatomica Completa Gait Cycle (Perry Gait Analysis / Animator's Survival Kit)**:
  - Sostituite le formule trigonometriche grezze con curve a 8 stazioni biomeccaniche canoniche in `_evaluate_leg_gait()` (`pixal3d/utils/blender_rig_pipeline.py`):
    - **Flessione reale del ginocchio**: picco di **65.4°** (1.14 rad) in fase di swing per staccare il piede dal terreno, e flessione di carico (loading response) a **20°** sull'impatto. Eliminata l'iperestensione a bastone rigido (< 7°).
    - **Cinematica naturale di caviglia e piede**: atterraggio sobrio di tallone (-5.7°), pianta completamente piatta (0°) durante il carico, spinta di avampiede (+21°), eliminando la torsione a spatola con suola esposta.
    - **Oscillazione incrociata verificata delle braccia**: assi locali calibrati empiricamente in Blender per oscillazione antero-posteriore coordinata (±20.1°) e flessione costante in avanti dei gomiti (da 12.6° a 32.7°).
  - **Collaudo Web UI Visivo E2E**: verificato il passo naturale con screenshot `docs/state/screenshots/10_perry_gait_natural_motion_verified.png`.
  - **Stabilizzazione Daemon Chrome (`scripts/launch_chrome.js`)**: introdotta modalità `--daemon` con `stdio: 'ignore'` per mantenere attivo Chrome DevTools in background senza chiusure da broken pipe.
### Rimosso / Pulizia Rebranding
- **Eliminazione File di Licenza Legacy**:
  - Rimossi i file di root `LICENSE` (licenza MIT originaria Tencent) e `NOTICE` (avviso di copyright e terze parti Pixal3D Tencent).
- **Bonifica Completa Riferimenti UI e Documenti**:
  - Eliminati da `index.html` (sidebar sinistra) i pulsanti con link esterni a `pixal3d` (`Project Page`) e `TencentARC/Pixal3D-Server` (`Free Deploy Server`).
  - Aggiornati i titoli e le descrizioni in `PROJECT.md` e `CHANGELOG.md` per completare il rebranding a **Falco3DGen** e rimuovere ogni riferimento residuo.
  - Verificato con successo via browser subagent e Chrome DevTools Protocol su `http://localhost:7860`: nessun riferimento o link a Pixal3D/Tencent nel DOM, layout della sidebar integro e pulito.

### Aggiunto
- **Meccanismo di Purge Cache Multi-Livello**:
  - Funzione backend `purge_system_cache(scope, max_age_sec)` in `app.py` che scansiona ed elimina ricorsivamente file e cartelle orfane (`render_*.jpg`, `state_*.npz`, `rig_*`, `_progress/`) in `TMP_DIR`.
  - Flush memoria GPU VRAM con `gc.collect()`, `torch.cuda.empty_cache()` e `torch.cuda.ipc_collect()`.
  - Nuovi endpoint REST: `POST /api/clean_cache` e `GET /api/cache_status`.
  - Controlli utente nell'header della Web UI: pulsante `#btn-clear-cache` ("Purge Cache") e badge dinamico con dimensione occupata in MB.
- **Text-to-Image Illimitato e Gratuito (Zero Crediti)**:
  - Eliminazione dei fallback su endpoint HuggingFace a pagamento con token di fatturazione (che sollevavano HTTP 402 "Payment Required").
  - Catena multi-provider gratuita con gestione intelligente dei cooldown e retry su Pollinations (Flux, Turbo, Default).
- **Router Intelligente di Riconoscimento Morfologia (Mobile vs Rigido)**:
  - Opzione default `Auto-Detect (AI Morphology)` nel dropdown `#rig-type` della Web UI.
  - Routing algoritmico basato su `RiggingEngineV2`:
    - Riconosce automaticamente oggetti rigidi / arredi / prop (`branch: "c"`), impostando il pivot alla base $[0, 0, Z_{\min}]$, azzerando l'armatura e generando asset statici per Unity (`.fbx` Generic) e Blender (`.blend`).
    - Riconosce personaggi articolati umanoidi (`branch: "a"` e `"b"`), calcolando i giunti 3D precisi e passando alla scheletrizzazione.
- **Correzione Posizione Scheletro (Pose-Aware Fitting)**:
  - Eliminazione delle stazioni e percentuali fisse cieche in `blender_rig_pipeline.py`.
  - Supporto per l'argomento `--joints_json` in `blender_rig_pipeline.py`.
  - Normalizzazione geometrica coerente dei giunti 3D calcolati sul volume reale della mesh (allineamento sub-millimetrico a coordinate e vertici Blender).
  - Gestione pose dinamiche e asimmetriche (es. braccio proteso in avanti, mano sul fianco, gamba flessa) con posizionamento indipendente di ciascun osso.
  - Mascheratura Zero-Bleed: isolamento dei pesi delle ossa delle braccia rispetto ai vertici centrali del torso per prevenire strappi della geometria.
- **Suite di Test E2E Web UI via Chrome CDP & Subagent Browser Live**:
  - Script di collaudo `tests/test_ui_acceptance.js` che pilota Chrome CDP su porta 9225, validando status pill, cache purge, Text-to-Image, auto-detect rigging e verifica download FBX/BLEND (screenshot `docs/state/screenshots/05_e2e_acceptance_verified.png`).
  - Sessione di test interattiva end-to-end con subagent `browser` (Chrome DevTools): generata mesh 3D da testo, selezionata da carosello, renderizzata in `<model-viewer>`, eseguito auto-rigging morfologico e abilitati tutti i download per Unity e Blender (screenshot `docs/state/screenshots/06_browser_subagent_e2e_verified.png`).
  - Collaudo Multi-View Image-to-3D con 4 proiezioni ortogonali reali della Villa (`fronte.png`, `destro.png`, `retro.png`, `sinistro.png`) eseguito interamente via Web UI: fusione 360° via Flow Matching, estrazione mesh GLB (`result_1794925806539.glb`), classificazione automatica corretta come oggetto rigido statico (`Prop / Rigid Object`) ed esportazione FBX Unity e Blender Scene (screenshot `docs/state/screenshots/07_villa_multiview_e2e_verified.png`).
  - **Controllo Esplicito Utente "Considera come Umanoide" (`#force-humanoid-check`)**: Aggiunto flag nell'interfaccia utente con styling glassmorphic e descrizione dinamica. Quando attivo, forza la classificazione come Umanoide e monta appropriatamente lo scheletro Mecanim a 19 ossa indipendentemente da mantelli o elementi a terra; disattivato esporta come prop statico. Collaudato con successo via subagent `browser` sul guerriero umanoide (screenshot `docs/state/screenshots/08_humanoid_flag_skeleton_e2e_verified.png`).
  - Risolto bug del falso positivo "sedia/arredo" in `pixal3d/rigging/riggability_checker.py`: ora la presenza di un tronco superiore umanoide (testa, spalle, braccia) ha priorità sui punti di contatto inferiori multipli.

---

## [Snapshot-Docs] - Snapshot di Documentazione di Stato (Branch `docs/state-snapshot`) - 2026-11-17
### Aggiunto
- Suite completa di 14 documenti descrittivi dello stato attuale del sistema in `docs/state/`:
  - `00-INDICE.md`: Mappa e sitemap dei documenti.
  - `01-SINTESI.md`: Sintesi esecutiva in una pagina (funzionalità, rischi, domande aperte).
  - `02-ARCHITETTURA.md`: Topologia Docker, diagrammi Mermaid, alberatura repository e comandi.
  - `03-TECNOLOGIE.md`: Versioni dello stack, hardware RTX 5070 Ti, Blackwell `sm_120`, inventario pesi HuggingFace.
  - `04-PIPELINE.md`: Analisi dettagliata dei 7 stage generativi e di rigging.
  - `05-FUNZIONI.md`: Matrice di tutte le feature UI e API REST con prova di verifica e stato.
  - `06-UI-GRAFICA.md`: Analisi UI glassmorphic, 4 screenshot documentati ed elementi grezzi.
  - `07-EXPORT-BLENDER-UNITY.md`: Dettaglio formati esportati (.glb, .blend, .fbx), compatibilità e convenzioni assi/scale.
  - `08-RIGGING-STATO.md`: Confronto rigger legacy vs v2, indice ADR-01..09, tabella benchmark e problemi aperti.
  - `09-TEST-E-QUALITA.md`: Censimento test unitari/metamorfici, inventario fixture e gap di copertura.
  - `10-LICENZE-E-DIPENDENZE.md`: Analisi legale modelli (DINOv3 non-commerciale, RMBG-2.0 CC-BY-NC, Blender GPL).
  - `11-LIMITI-NOTI-E-DEBITO.md`: Catalogo bug riproducibili, valori hardcoded, censimento TODO/FIXME e sicurezza.
  - `12-REGOLE-E-PROCESSO.md`: Regole vincolanti (`GEMINI.md`), flusso git, governance e cronologia decisioni.
  - `13-DOMANDE-APERTE.md`: Elenco di 10 decisioni di business e architetturali pendenti.
- 4 Screenshot di alta qualità a 1920x1080 acquisiti via Chrome headless in `docs/state/screenshots/`.
- Questo file `CHANGELOG.md` retroattivo nella radice del repository.

---

## [phase-2a-final] - Chiusura e Congelamento Fase 2a (Fast-Path Umanoide v0) - 2026-11-17
**Commit Base**: `47fa461` | **Autore**: Giacomo
### Modificato
- Congelamento formale dell'algoritmo di stima giunti umanoidi al commit `47fa461`.
- Chiusura delle iterazioni di micro-taratura su singoli personaggi (Paperino) per focalizzazione su perimetro multi-categoria generale.
- Dichiarazione dello stato della Fase 2a come *"sperimentale fast-path v0"* in attesa delle decisioni sul motore di skinning (Fase 3).

---

## [phase-2a2] - Rilascio Fase 2a.2 (Test Metamorfici e Ground Truth Manifest) - 2026-11-17
**Commit**: `47fa461`, `174c1ba`, `5d26310` | **Autore**: Giacomo
### Aggiunto
- Suite di test metamorfici `tests/test_metamorphic.py` per validare le invarianze su specchio ($X \to -X$), scala ($\times 1.5$), rotazione yaw ($5^\circ$) e rumore gaussiano vertici.
- Manifest crittografico SHA-256 `tests/fixtures/gt_manifest.json` per garantire l'immutabilità delle annotazioni ground truth.
- 4 fixture di validazione held-out in `tests/fixtures/held_out/` per testare modelli mai visti in fase di taratura.
- Generatore parametrico di manichini sintetici `tests/test_mannequin_generator.py` con benchmark su 30 campioni randomizzati.
- Documento di specifica anatomica ADR-09 in `docs/plans/rigging-v2.md`.
### Migliorato
- Clamping difensivo con proiezione vettoriale lungo il gradiente inverso dell'EDT 3D (`pixal3d/rigging/sdf_clamping.py`).
- Rilevamento delle stazioni toraciche (Hips, Spine, Chest, Neck, Head) con vincolo di simmetria condizionato alla reale planarità della mesh.

---

## [phase-2a1] - Iterazione Correttiva 2a.1 (Raffinamento Sub-Voxel Continuo) - 2026-11-17
**Commit**: `7ee2fc9` | **Autore**: Giacomo
### Aggiunto
- Algoritmo di affettamento planare continuo sub-voxel ortogonale alla tangente anatomica dell'arto (`ADR-06`), abbattendo l'errore medio su pose canoniche dall'8% all'1.02% H.
- Suite di test di regressione unificata `tests/test_phase2a1_unified.py`.
- Documento di specifica architetturale ADR-06, ADR-07 e ADR-08 in `docs/plans/rigging-v2.md`.

---

## [phase-2a0] - Implementazione Iniziale Motore Rigging V2 - 2026-11-16
**Commit**: `bc0cae2` | **Autore**: Giacomo
### Aggiunto
- Moduli core del rigger nativo Python in `pixal3d/rigging/` (senza dipendenze C++ proprietarie):
  - `curve_skeleton.py`: Scheletro a curve via EDT su occupancy grid e Dijkstra.
  - `extremity_classifier.py`: Riconoscimento delle 5 estremità topologiche (testa, mani, piedi).
  - `joint_estimator.py`: Calcolo preliminare delle stazioni Mecanim.
  - `sdf_clamping.py`: Clamping di sicurezza all'interno del volume solido.
  - `riggability_checker.py`: Category router per smistamento di umanoidi, animali e oggetti.
- Suite di fixture sintetiche canoniche e dinamiche in `tests/fixtures/`.
- Architecture Decision Records da ADR-01 ad ADR-05 in `docs/plans/rigging-v2.md`.

---

## [0.2.0] - Pipeline End-to-End con Auto-Rigging Legacy e 3D Export - 2026-11-16
**Commit**: `b5afaf2` | **Autore**: Giacomo
### Aggiunto
- Pipeline completa di generazione 3D single-view e text-to-image basata su architettura Trellis/Pixal3D.
- Rigger legacy basato su script Blender 4.0 headless `pixal3d/utils/blender_rig_pipeline.py`.
- Esportazione multi-formato coordinata: `.glb` animato, `.fbx` per Unity Mecanim e `.blend` nativo con texture impacchettate.
- Interfaccia utente web responsive glassmorphic in `index.html` con integrazione `<model-viewer>`.
- Ambiente di esecuzione containerizzato Docker e `docker-compose.yml` ottimizzato per NVIDIA RTX 5070 Ti (Blackwell `sm_120`).

---

## [0.1.0] - Initial Commit - 2026-11-13
**Commit**: `96a2be9` | **Autore**: GiacomoAstore
### Aggiunto
- Struttura iniziale del repository Pixal3D con moduli per modelli DiT, sparse tensor e dataset.
