# 04. Pipeline di Generazione 3D e Rigging
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## Panoramica della Pipeline
La pipeline converte immagini singole (`Pixal3DImageTo3DPipeline`) o multi-angolazione (`Pixal3DMVImageTo3DPipeline`, che carica i 4 denoiser ufficiali `*_mv` da `pipeline_mv.json` condividendo i 3 decoder VAE e i backbone DINOv3/NAF con `0 MB` di VRAM idle extra) in modelli 3D poligonali completi di mappe PBR 4K lossless e scheletro/animazioni opzionali (incluso rig non-distruttivo Fase E per dita e volto).

L'accesso alla GPU è serializzato tramite `GpuExecutionGate(max_concurrent=1)` ([gpu_semaphore.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/gpu_semaphore.py)) su `_gpu_lock` in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py) (con telemetria non-bloccante `gpu_busy`/`gpu_active_job`/`gpu_waiting` su `GET /app_config` e `GET /api/cache_status`, e guardia HTTP `409 Busy` su `POST /api/clean_cache`). `LOW_VRAM=1` è attivo di default anche fuori Docker (`--no_low_vram` opzionale), il caricamento pesi da `DiskOffloadedModel` è accelerato da **FastCache nativo Linux** (`/var/cache/falco3dgen_fast` su volume persistente `falco3d_fastcache`, `max_diff=0.0`, hit in **0.4s–4.1s**) con rilascio memoria host `_release_host_ram()` (`gc.collect()` + `malloc_trim(0)`). Lo storage temporaneo `/app/tmp` è governato dal sottosistema di GC e quota LRU in [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py).

---

## Analisi Dettagliata Stage-by-Stage

### Stage 1: Input & Preprocessing (Rimozione Sfondo e Alpha Matting)
- **Implementazione**: `preprocess(image)` in [app.py:1529](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1529) che invoca `pipeline.preprocess_image()` in [falco3dgen_image_to_3d.py:144](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py#L144).
- **Modello Utilizzato**: `RMBG-2.0` (o `BiRefNet` come fallback).
- **Formato Input**: Immagine arbitraria (PNG, JPG, WEBP) o file caricato via multipart HTTP.
- **Formato Output**: Immagine RGBA a 1024×1024 con sfondo trasparente pulito (`preprocessed_<timestamp>.png` in `/app/tmp`).
- **Tempo Tipico**: 1.2s – 2.5s (in modalità `--low_vram`, il modello viene spostato su GPU e riscaricato su CPU).
- **Punto di Fallimento**: Immagini a basso contrasto, sfondi complessi con colori simili al soggetto o immagini con soggetti multipli (RMBG isola solo l'oggetto centrale o fonde contorni sottili come antenne o spade).

---

### Stage 2: Stima Camera ed Estrinseci (MoGe-2) & Preparazione Multi-View
- **Implementazione Single-View**: `get_camera_params_wild_moge()` in [app.py:429](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L429).
  - **Modello Utilizzato**: `Ruicheng/moge-2-vitl` (1.3 GB).
  - **Formato Output**: Dizionario con parametri ottici (`camera_angle_x`, `distance`, `mesh_scale`).
  - **Tempo Tipico**: 2.0s – 3.2s.
  - **Punto di Fallimento**: Su soggetti visti di tre quarti o dall'alto la stima della distanza può collassare ($\text{dist} < 1.0$) causando schiacciamento prospettico; disattivando `#fov-auto` è possibile imporre un FOV manuale.
- **Implementazione Multi-View (`V` angoli via `/gradio_api/call/generate_3d`)**:
  - La UI invia il bundle di viste tramite `generate_3d()` ([app.py:1840](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1840)) passando `views_list`/`extra_images` (non esiste più un endpoint separato per il multi-view).
  - **`normalize_multiview_rgba_views()`** ([app.py:597](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L597)): esegue la normalizzazione congiunta delle viste RGBA (allineamento altezze/scala del soggetto fra Front/Left/Back/Right) e filtra eventuali detriti di margine tramite `_clean_alpha_main_subject`.
  - **`_get_or_create_mv_pipeline()`** ([app.py:244](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L244)): istanzia `Pixal3DMVImageTo3DPipeline` ([falco3dgen_mv_image_to_3d.py:8](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_mv_image_to_3d.py#L8)) caricando i **4 denoiser ufficiali `*_mv`** dichiarati in `pipeline_mv.json` (`sparse_structure_flow_model`, `shape_slat_flow_model_512`, `shape_slat_flow_model_1024`, `tex_slat_flow_model_1024`) e riutilizzando i 3 decoder VAE e i backbone DINOv3/NAF della pipeline principale. L'esecuzione avviene tramite `mv_pipe.run_mv()` ([falco3dgen_mv_image_to_3d.py:161](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_mv_image_to_3d.py#L161)).

---

### Stage 3: Sparse Structure Generation (Sparse DiT Flow)
- **Implementazione**: `sample_sparse_structure()` in [falco3dgen_image_to_3d.py:317](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py#L317).
- **Modello Utilizzato**: `ss_flow_img_dit_1_3B_64_bf16` (o variante `*_mv` in Multi-View) con condizionamento DINOv3 ViT-L/16.
- **Parametri**: `solver_mode` gestito da `_apply_solver_mode()` ([app.py:216](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L216)) con `FlowEulerGuidanceIntervalSampler` (`euler_aaa` default **18 step**, `euler` 12 step, `euler_ultra` 24 step; eventuali stringhe legacy `ab2`/`ab2_fast` vengono reindirizzate automaticamente a `euler_aaa`/`euler`), `ss_guidance_strength` (default 7.5), `rescale_t` (5.0).
- **Formato Input**: Token visivi DINOv3 e parametri camera intrinseci/estrinseci (o bundle `V` viste multi-angolazione normalizzate).
- **Formato Output**: Coordinate sparse di occupazione volumetrica $\text{coords} \in \mathbb{R}^{N \times 3}$ su griglia discreta $64^3$.
- **Tempo Tipico Verificato (18 step `euler_aaa`, RTX 5070 Ti)**: ~7.5s campionamento SS + 3.7s load `FastCache (HIT)`.
- **Punto di Fallimento**: Con `ss_guidance_strength > 8.5` o `< 8` step possono comparire "isole fantasma" o buchi interni.

---

### Stage 4: Structured Latent / Shape Generation (Shape SLAT Cascade)
- **Implementazione**: `sample_shape_slat_cascade()` in [falco3dgen_image_to_3d.py:406](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py#L406).
- **Modello Utilizzato**: Cascata a due stadi `slat_flow_img2shape_dit_1_3B_512_bf16` seguito da `slat_flow_img2shape_dit_1_3B_1024_bf16` (o rispettive varianti `*_mv` da `pipeline_mv.json`).
- **Parametri**: `solver_mode` (`euler_aaa` default **18 step**), `shape_slat_guidance_strength` (default 7.5), `rescale_t` (3.0), `resolution` (`512` / `1024` / `1536`, default UI `1536` su GPU ≥ 12 GB).
- **Formato Input**: Coordinate di occupazione sparsa dello Stage 3 e feature visive condizionate (`sparse_coords`).
- **Formato Output**: Tensore sparso latente continuo di geometria strutturata `slat_features`.
- **Tempo Tipico Verificato (`euler_aaa` 18 step, FastCache HIT)**: ~4.3s Shape LR 512 + ~25s Shape HR 1024.
- **Punto di Fallimento**: Picco di allocazione GPU fino a 13.8 GB (mitigato da `LOW_VRAM=1` e `GpuExecutionGate(max_concurrent=1)`).

---

### Stage 5: Texture Generation (Texture SLAT DiT Flow)
- **Implementazione**: `sample_tex_slat()` in [falco3dgen_image_to_3d.py:526](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py#L526).
- **Modello Utilizzato**: `slat_flow_imgshape2tex_dit_1_3B_1024_bf16` (o variante `*_mv` da `pipeline_mv.json`).
- **Parametri**: `solver_mode` (`euler_aaa` default **18 step**). Su GPU ≥ 12 GB (`RTX 5070 Ti 16 GB`), la risoluzione predefinita UI resta **`1536`** e `_run_naf_upsample()` esegue `NAF 1024×1024` in **`torch.bfloat16`** (~2.14 GiB anziché 4.29 GiB fp32) con offload immediato `naf_model.cpu()` e fallback automatico a `512` solo in caso di `< 12 GB` VRAM o OOM.
- **Formato Input**: Immagini RGBA originali, geometria latente estratta allo Stage 4, coordinate spaziali sparse.
- **Formato Output**: Tensore continuo dei canali colore/albedo `tex_features`.
- **Tempo Tipico Verificato (`euler_aaa` 18 step, MV `V=4`)**: ~14.5s campionamento texture SLat (~1.24 it/s) + 8 frame preview in ~5s (`105.5s` totali end-to-end generazione MV 18 step con FastCache HIT).
- **Punto di Fallimento**: In Single-View le parti non visibili (retro) vengono allucinate per simmetria statistica; in Multi-View reale con 3–4 viste l'ambiguità è eliminata.

---

### Stage 6: Decodifica Volumetrica, Remesh AAA & GPU PBR Baking (`to_glb_aaa`) — Resilienza Fase F-lite
- **Implementazione**: `decode_latent()` in [falco3dgen_image_to_3d.py:591](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py#L591), `extract_glb_api()` / `_extract_mesh_with_resilience()` / `_extract_glb_impl()` in [app.py:2147-2425](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L2147) e `_sanitize_cumesh_topology()` / `to_glb_aaa()` / `validate_extracted_glb()` in [aaa_pbr_baker.py:42-450](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/aaa_pbr_baker.py#L42).
- **Algoritmo**:
  1. `shape_dec_next_dc_f16c32_fp16` + `tex_dec_next_dc_f16c32_fp16` estraggono la mesh High-Poly FlexiCubes e il volume PBR.
  2. **Sanitizzazione Topologica Pre-UV (F1 — Approccio 1A)**: prima di `uv_unwrap()`, `_sanitize_cumesh_topology()` esegue `remove_duplicate_faces()`, `repair_non_manifold_edges()`, `remove_small_connected_components(1e-5)`, `remove_degenerate_faces()`, `unify_face_orientations()` e guardia `mesh.num_faces == 0`, **senza** `fill_holes()` post-riparazione (scelta empirica A/B: evita l'iniezione di ~236 sliver degenerati e mantiene cuciture sane con `max_seam_weight_diff=0.0`).
  3. **UV Unwrapping & GPU PBR Baking 4K**: Dual Contouring remesh (`remesh_project=0.9`, target default `250k` triangoli), `uv_unwrap()` e rasterizzazione GPU `nvdiffrast` a **4096×4096**, **True High-Poly → Low-Poly Normal Map** (`cumesh.cuBVH` + RNM `micro_normal_strength=0.20`), **Geometric Cavity + DoG AO** e `fast_uv_dilate`.
  4. **Catena di Resilienza a 3 Tier (`_extract_mesh_with_resilience` — F2, *hardening preventivo*)**: nessun downgrade avviene mai in silenzio:
     - **Tier 1 (`tier1_aaa_full`)**: `to_glb_aaa(..., remesh=True, texture_size=4096)`. Su CUDA OOM (`>2048px`), esegue `_release_host_ram()` e **un ritentativo a `4096px`** prima di degradare.
     - **Tier 2a (`tier2_aaa_oom_2048`)**: su secondo CUDA OOM a `4096px`, downgrade a `2048px` AAA preservando `remesh=True`, Normal Map High→Low e Cavity AO (`degraded=true`, `oom_retried=true`).
     - **Tier 2b (`tier2_aaa_no_remesh`)**: su `BakerRemeshError` / `BakerUVError` o CUDA OOM in `remesh=True`, ritenta `to_glb_aaa(..., remesh=False, texture_size=requested)` sanitizzato.
     - **Tier 3 (`tier3_ovoxel_fallback`)**: fallback finale a `o_voxel.postprocess.to_glb` + mappe PBR approssimate (`normal_source="fallback_albedo_approx"`, `ao_source="fallback_albedo_approx"`) segnalate esplicitamente all'utente in badge e toast.
  5. **Quality Gate & Sidecar `<glb>.meta.json` (F3)**: `validate_extracted_glb()` verifica a due livelli i vertici (`NaN/Inf` / mesh vuota / assenza `baseColorTexture` → `QualityGateError` hard-fail in UI `GLB scartato: ...`) e le metriche non bloccanti (`zero_area_faces`, UV `[0,1]`, risoluzione texture vs richiesta → `warnings`). Esporta poi `result_<ts>.glb` (lossless PNG `extension_webp=False`) e il sidecar `result_<ts>.glb.meta.json` in `/app/tmp`, servito via `GET /api/extract_meta` (con risoluzione sicura della cache `/tmp/gradio/<hash>/...` -> `TMP_DIR/...`).
- **Parametri UI**: `decimation_target` (`50k`–`1M` facce, default `250k (AAA High)`), `texture_size` (`4096` di default; downgrade tracciato in badge/toast/manifest).
- **Formato Output**: File binario glTF 2.0 lossless PNG (`extension_webp=False`) con 4 texture embedded (`baseColorTexture`, `metallicRoughnessTexture`, `normalTexture`, `occlusionTexture`) salvato in `/app/tmp/result_<timestamp>.glb` + `<glb>.meta.json`.
- **Separazione della normalizzazione (28-11-2026)**: `_extract_glb_impl()` applica esclusivamente la trasformazione geometrica necessaria per la convenzione d'asse del modello estratto. Non applica più direttamente yaw/pitch/roll canonici al GLB statico: quella normalizzazione viene eseguita una sola volta dalla pipeline Blender tramite `estimate_mesh_yaw_and_matrix()` e `import_and_prepare_mesh()`, evitando doppie rotazioni che ribaltavano o inclinavano il preview.
- **Gate statico orientamento (28-11-2026)**: `import_and_prepare_mesh()` riceve `normalize_posture=False` quando `rig_type="none"`. Gli export statici applicano solo conversione/centering/scala: yaw, pitch e roll restano a zero e non possono introdurre angoli o capovolgimenti sul `.blend`/GLB statico.
- **Tempo Tipico Verificato (RTX 5070 Ti a `250k`)**: **`61.8s`** complessivi Single-View (~22s decode + ~38s `to_glb_aaa` 4K), **`84.5s`** Multi-View complesso (`assets/villa/`).
- **Gestione VRAM & RAM Host (`Smart Stage-VRAM Mode`)**: Con `LOW_VRAM=1` (`DiskOffloadedModel` + `FastCache` su volume ext4 `falco3d_fastcache`), ogni stage gira su GPU con 7–9 GB di picco; su GPU ≥ 12 GB `tex_1024` usa **`NAF 1024` in `bfloat16`** con offload CPU immediato e gli `envmap` (~80 MB) restano su CUDA; lato RAM host `MALLOC_ARENA_MAX=2` + `MMAP/TRIM=131072` + `_release_host_ram()` mantengono `RssAnon ~6.0 GiB` stabili su run consecutive.

---

### Stage 7: Category Routing, Pose-Aware Rigging, Fase E & Universal Export
- **Implementazione**: `api_rig_animate_export()` in [app.py:1123](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1123), `run_rig_and_animate()` in [rig_and_animate.py:85](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py#L85) e [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py).
- **Rami Operativi Verificati (`humanoid`, `creature_generic`, `prop_static`, `prop_mechanical`)**:
  1. **Ramo Umanoide Canonico/Dinamico (Pose-Aware Fitting + Fase E)**:
     - `RiggingEngineV2` ([engine.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/engine.py)) esegue l'estrazione volumetrica del curve-skeleton, la **normalizzazione 3-assi (yaw, pitch sagittale, roll coronale e baricentro/filo a piombo)** (`estimate_mesh_yaw_and_matrix()`, `estimate_mesh_pitch_and_sagittal_balance()`, `estimate_mesh_coronal_roll()`, Phase G2a-2/G2a-3: PCA 2D su core cilindrico per yaw, allineamento piano suole e asse piedi-cranio per pitch, correzione inclinazione laterale cranio-piedi per roll, ri-allineamento filo a piombo sagittale Y e coronale X, matrice `mesh_raw_to_canonical` 4×4), stima i 19/21 giunti anatomici sub-voxel (con calibrazione fisiologica `_find_crotch_z()` nella banda `0.36..0.58 * h`) e applica il clamping SDF difensivo.
     - `blender_rig_pipeline.py` normalizza mesh e giunti ($Z \in [0, 1.80\text{m}]$, `normalized_facing_axis="-Y"`) applicando la correzione yaw G2a-2 (`--yaw_correction_deg`) come rotazione Z prima del facing detection, la correzione pitch (`--pitch_correction_deg`) e il bilanciamento baricentro sagittale Y dopo il facing, la correzione roll coronale (`--roll_correction_deg`) e centratura X dopo il pitch, sincronizzando millimetricamente `transform_meta` (`center_x`, `center_y`), quindi costruisce l'armatura via `build_armature_from_graph()` preservando eventuali ossa extra e applica lo skinning difensivo geodetico topologico (`assign_defensive_geodesic_weights`).
     - **Fase E opt-in non-distruttiva & Toes** ([hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py)): `include_fingers` aggiunge 30 ossa Mecanim per le dita adattate al volume della mano senza tagliare la mesh; `include_face_rig` aggiunge `Jaw`, `LeftEye`, `RightEye` e 5 blendshapes (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`); `include_toes` aggiunge `LeftToes` e `RightToes` per il rollio del piede completando lo standard a 21 giunti primari Mecanim.
     - Genera fino a **8 clip NLA** (`all_standard`: `idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`) via mocap FBX Mixamo autentico da `assets/animazioni_mixamo` (con fallback su mocap BVH o procedurale `_bake_procedural_humanoid_pack`).
  2. **Ramo Creatura / Non-Umanoide (`creature_generic`)**:
     - Template morfologici (`quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) in [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py), editabili nello Studio Scheletro con export fino a **4 clip** (`idle`, `walk`, `run`, `jump`).
  3. **Ramo Prop Statico (`prop_static` / `none`) & Prop Meccanico (`prop_mechanical`)**:
     - Gli asset statici (`rig_type="none"`, opzione predefinita UI) escono privi di armatura con pivot alla base $[0, 0, Z_{\min}]$.
     - I prop meccanici (`mechanical_prop`, 4 ossa) applicano skinning rigido 100% (`assign_mechanical_rigid_weights`, 1 influenza/vertice) sulle sole parti mobili.
- **Tempo Tipico**: 3.5s – 8.0s (inclusa stima giunti sub-voxel ed esecuzione headless Blender `4.0.2` nel container).
- **Esportazioni Generate in `exports/<nome_modello>/{unity,blender}/`**:
  - `unity/`: `<nome>_unity.fbx` (Forward `-Z`, Up `Y`, scale `1.0`, texture 4K PNG, blendshape preservate con `use_mesh_modifiers=False`), `<nome>_manifest.json`, `<nome>_textures/`.
  - `blender/`: `<nome>_blender.blend` (HDRI `forest.exr`, 3 luci, Camera, `AgX`, texture impacchettate), `<nome>_animated.glb` (`export_morph=True`), `<nome>_manifest.json`, `<nome>_textures/`.
- **Pulizia Automatica Temporanei**: la directory `tmp/rig_<uuid>` viene sempre rimossa nel blocco `finally:` di `api_rig_animate_export()` ([app.py:1192](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1192)) seguita da `_enforce_tmp_quota_safe()`.

---

### Stage 8: Animation Studio & Fast Biomechanical Re-Bake (~1.5s)
- **Implementazione**: `api_rebake_animation()` in [app.py:1236](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1236), `run_rig_and_animate(rebake_only=True)` in [rig_and_animate.py:85](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py#L85) e `--rebake_only` in [blender_rig_pipeline.py:73](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L73).
- **Obiettivo**: Calibrare e rigenerare le animazioni in tempo reale sull'armatura esistente senza rieseguire la diffusion né il remeshing.
- **Motore Biomeccanico**:
  - **Dinamica Torso / Contro-torsione**: rotazione differenziale di `Spine` e `Chest` in contro-fase rispetto a `Hips` (fino a $\pm 0.18$ rad).
  - **Doppio Bounce Pelvico ($2\omega$) e Sway**: rimbalzo verticale a frequenza doppia ($2\cdot \text{phase}$) e spostamento laterale lungo $X$.
  - **Stabilizzazione Vestibolo-Oculare della Testa**: assorbimento cervicale (`Neck`) e ritardo di fase ($\text{phase} - 0.45$) su `Head`.
  - **Flessione Dinamica Gomiti & Interpolazione Auto-Bezier**: curve `BEZIER`/`AUTO` perfettamente loopabili.
- **Parametri UI (Animation Studio)**: `torso_dynamics` (`0.0x–2.5x`), `hip_bounce` (`0.0x–2.5x`), `head_stabilization` (`0.0x–2.5x`), `arm_amplitude` (`0.2x–2.5x`), `anim_speed` (`0.5x–2.0x`).
- **Tempo Tipico di Re-Bake**: **1.1s – 1.8s**; anche `tmp/rebake_<uuid>` viene eliminata immediatamente nel `finally:` ([app.py:1291](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1291)).

---

## Gestione Storage Temporaneo, GC & Quota (`/app/tmp`)
Per impedire la saturazione del disco locale causata da file intermedi (`.npz`, frame preview, GLB temporanei, directory di lavoro Blender), il backend integra [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py):
- **Rimozione immediata `work_dir`**: `tmp/rig_*` e `tmp/rebake_*` vengono eliminate subito in `finally:` al termine di `api_rig_animate_export()` ([app.py:1192](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1192)) e `api_rebake_animation()` ([app.py:1291](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1291)).
- **Scadenza TTL (`DEFAULT_TMP_MAX_AGE_SEC = 1800`, 30 min)**: `enforce_tmp_retention()` elimina i file più vecchi di 30 minuti sia in `/app/tmp` sia in `/tmp/gradio`, eseguendo poi `prune_empty_dirs()` bottom-up.
- **Quota disco LRU (`DEFAULT_TMP_MAX_MB = 1024`) con isteresi 85% (`target_ratio = 0.85`)**: se `/app/tmp` supera `1024 MB`, i file più vecchi non protetti vengono evictati in ordine LRU fino a scendere a `<= 870.4 MB` (`85%`). I file in uso da job attivi sono protetti tramite `ActivePathRegistry` (`_active_tmp_paths.track(...)`) e finestra recente `DEFAULT_TMP_PROTECT_RECENT_SEC = 180` (3 min). Gli export utente in `exports/` non vengono mai toccati dal GC automatico.
- **Demone Periodico & Startup Sweep**: `start_background_tmp_gc()` ([app.py:2284](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L2284)) avvia il thread `falco3d-tmp-gc` che esegue uno sweep immediato all'avvio e ripete il controllo ogni **5 minuti** (`DEFAULT_TMP_GC_INTERVAL_SEC = 300`).
- **Telemetria API & UI**: `GET /api/cache_status` espone `tmp_size_mb`, `tmp_quota_mb`, `tmp_ttl_sec`, `tmp_gc_interval_sec` e `tmp_quota_pct`, visualizzati nel tooltip live del pulsante `#btn-clear-cache` nella Web UI.
