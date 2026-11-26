# 04. Pipeline di Generazione 3D e Rigging
**Data Snapshot**: 19 Novembre 2026 | **Branch**: `main`

---

## Panoramica della Pipeline
La pipeline converte immagini singole (`Falco3DGenImageTo3DPipeline`) o multi-angolazione (`Falco3DGenMVImageTo3DPipeline`, pesi DiT/VAE e DINOv3 condivisi a 0 MB extra) in modelli 3D poligonali completi di mappe PBR 4K lossless e scheletro di animazione opzionale. L'accesso alla GPU è serializzato tramite `GpuExecutionGate(max_concurrent=1)` (`pixal3d/utils/gpu_semaphore.py`) su `_gpu_lock` in `app.py` (con telemetria non-bloccante `gpu_busy`/`gpu_active_job`/`gpu_waiting` su `GET /app_config` e `GET /api/cache_status`, e guardia HTTP `409 Busy` su `POST /api/clean_cache`), `LOW_VRAM=1` attivo di default anche fuori Docker (`--no_low_vram` opzionale), `refine_hands=False` di default su tutti e 4 i livelli (UI, API `app.py`, orchestratore e Blender), caricamento pesi da `DiskOffloadedModel` supportato da **FastCache nativo Linux** (`/var/cache/falco3dgen_fast` su volume persistente `falco3d_fastcache`, `max_diff=0.0`, hit in **0.4s–4.1s**) e rilascio memoria host `_release_host_ram()` (`gc.collect()` + `malloc_trim(0)`).

---

## Analisi Dettagliata Stage-by-Stage

### Stage 1: Input & Preprocessing (Rimozione Sfondo e Alpha Matting)
- **Implementazione**: `preprocess(image)` in [app.py:609](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L609) che invoca `pipeline.preprocess_image()` in [Falco3DGen/pipelines/Falco3DGen_image_to_3d.py:143](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/pipelines/Falco3DGen_image_to_3d.py#L143).
- **Modello Utilizzato**: `RMBG-2.0` (o `BiRefNet` come fallback).
- **Formato Input**: Immagine arbitraria (PNG, JPG, WEBP) o file caricato via multipart HTTP.
- **Formato Output**: Immagine RGBA a 1024x1024 con sfondo trasparente pulito (`preprocessed_<timestamp>.png` in `/app/tmp`).
- **Tempo Tipico**: 1.2s – 2.5s (in modalità `--low_vram`, il modello viene spostato su GPU e riscaricato su CPU).
- **Punto di Fallimento**: Immagini a basso contrasto, sfondi complessi con colori simili al soggetto o immagini con soggetti multipli (RMBG isola solo l'oggetto centrale o fonde contorni sottili come antenne o spade).

---

### Stage 2: Stima Camera ed Estrinseci (MoGe-2)
- **Implementazione**: `get_camera_params_wild_moge()` in [app.py:254](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L254).
- **Modello Utilizzato**: `Ruicheng/moge-2-vitl` (1.3 GB).
- **Formato Input**: Immagine RGBA pre-processata.
- **Formato Output**: Dizionario con parametri ottici: `camera_angle_x` (FOV orizzontale in radianti), `distance` (distanza della camera dal centroide), `mesh_scale` (fattore di scala metrica).
- **Tempo Tipico**: 2.0s – 3.2s.
- **Punto di Fallimento**: 
  - **Inversione Assi / Viste Insolite**: MoGe-2 stima la camera assumendo una prospettiva standard frontale. Su soggetti visti di tre quarti o dall'alto, la stima della distanza può collassare a valori limite ($\text{dist} < 1.0$), producendo schiacciamento prospettico sul volume 3D.
  - Se l'utente imposta il FOV manuale via UI (`#fov-auto` disattivato), MoGe viene bypassato parzialmente ma il bounding box può risultare eccentrico.

---

### Stage 3: Sparse Structure Generation (Sparse DiT Flow)
- **Implementazione**: `sample_sparse_structure()` in [Falco3DGen/pipelines/Falco3DGen_image_to_3d.py:309](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/pipelines/Falco3DGen_image_to_3d.py#L309).
- **Modello Utilizzato**: `ss_flow_img_dit_1_3B_64_bf16` con condizionamento DINOv3 ViT-L/16.
- **Parametri**: `solver_mode` (`euler_aaa` default **18 step** `FlowEulerGuidanceIntervalSampler`, `euler` 12 step, `euler_ultra` 24 step), `ss_guidance_strength` (default 7.5), `rescale_t` (5.0). Nota: `ab2`/`ab2_fast` sono deprecati e reindirizzati a Euler perché causano overshoot sullo schedule `rescale_t`.
- **Formato Input**: Token visivi DINOv3 e parametri camera intrinseci/estrinseci (o bundle `V` viste multi-angolazione).
- **Formato Output**: Coordinate sparse di occupazione volumetrica $\text{coords} \in \mathbb{R}^{N \times 3}$ su griglia discreta $64^3$.
- **Tempo Tipico Verificato (18 step `euler_aaa`, RTX 5070 Ti)**: ~7.5s campionamento SS + 3.7s load `FastCache (HIT)`.
- **Punto di Fallimento**: Se `ss_guidance_strength` è troppo alto (> 8.5) o i campionamenti sono inferiori a 8, la struttura sparsa genera "isole fantasma" o buchi nella geometria interna.

---

### Stage 4: Structured Latent / Shape Generation (Shape SLAT Cascade)
- **Implementazione**: `sample_shape_slat_cascade()` in [Falco3DGen/pipelines/Falco3DGen_image_to_3d.py:398](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/pipelines/Falco3DGen_image_to_3d.py#L398).
- **Modello Utilizzato**: Cascata a due stadi: `slat_flow_img2shape_dit_1_3B_512_bf16` seguito da `slat_flow_img2shape_dit_1_3B_1024_bf16`.
- **Parametri**: `solver_mode` (`euler_aaa` default **18 step**), `shape_slat_guidance_strength` (default 7.5), `rescale_t` (3.0), `resolution` (`1024` / `1536`).
- **Formato Input**: Coordinate di occupazione sparsa dello Stage 3 e feature visive condizionate (`sparse_coords`).
- **Formato Output**: Tensore sparso latente continuo di geometria strutturata `slat_features`.
- **Tempo Tipico Verificato (`euler_aaa` 18 step, FastCache HIT)**: ~4.3s Shape LR 512 + ~25s Shape HR 1024.
- **Punto di Fallimento**: Picco di allocazione memoria GPU (fino a 13.8 GB). Se il container esegue concorrenza o la risoluzione è forzata a 1024 con texture contemporanea, si rischia CUDA OOM.

---

### Stage 5: Texture Generation (Texture SLAT DiT Flow)
- **Implementazione**: `sample_tex_slat()` in [Falco3DGen/pipelines/Falco3DGen_image_to_3d.py:518](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/pipelines/Falco3DGen_image_to_3d.py#L518).
- **Modello Utilizzato**: `slat_flow_imgshape2tex_dit_1_3B_1024_bf16`.
- **Parametri**: `solver_mode` (`euler_aaa` default **18 step**). Su GPU ≥ 12 GB (`RTX 5070 Ti 16 GB`), la risoluzione predefinita UI resta **`1536`** e `_run_naf_upsample()` esegue `NAF 1024×1024` in **`torch.bfloat16`** (~2.14 GiB anziché 4.29 GiB fp32) con offload immediato `naf_model.cpu()` e fallback automatico a `512` solo in caso di `< 12 GB` VRAM o OOM.
- **Formato Input**: Immagini RGBA originali, geometria latente estratta allo Stage 4, coordinate spaziali sparse.
- **Formato Output**: Tensore continuo dei canali colore/albedo `tex_features`.
- **Tempo Tipico Verificato (`euler_aaa` 18 step, MV `V=4`)**: ~14.5s campionamento texture SLat (~1.24 it/s) + 8 frame preview in ~5s (`105.5s` totali end-to-end generazione MV 18 step con FastCache HIT).
- **Punto di Fallimento**: Parti non visibili nell'immagine 2D di input (il retro del modello) vengono allucinate per simmetria statistica. In soggetti con texture asimmetriche, il retro può presentare cuciture sfocate o duplicazioni di loghi/occhi.

---

### Stage 6: Decodifica Volumetrica, Remesh AAA & GPU PBR Baking (`to_glb_aaa`)
- **Implementazione**: `decode_latent()` in `pixal3d/pipelines/pixal3d_image_to_3d.py`, `extract_glb_api()` in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1538) e `to_glb_aaa()` in [aaa_pbr_baker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/pixal3d/utils/aaa_pbr_baker.py).
- **Algoritmo**:
  1. `shape_dec_next_dc_f16c32_fp16` + `tex_dec_next_dc_f16c32_fp16` estraggono la mesh High-Poly FlexiCubes e il volume PBR.
  2. Dual Contouring remesh con **`remesh_project=0.9`** (aggancio fedele dei vertici alla superficie High-Poly) e decimazione predefinita a **`250k` triangoli (`AAA High`)** (range UI `50k`–`1M`).
  3. **UV Unwrapping** su mesh decimata seguito da rasterizzazione GPU `nvdiffrast` a **4096×4096**.
  4. **True High-Poly → Low-Poly Tangent-Space Normal Map Baking** su CUDA tramite `cumesh.cuBVH` + frame TBN ortonormale (convenzione OpenGL/glTF `+Y up`), fuso con micro-rilievi calibrati via **RNM (Reoriented Normal Mapping)** (`micro_normal_strength=0.20`).
  5. **Geometric Cavity + Multi-Scale DoG Ambient Occlusion** (glTF 2.0) e **UV seam dilation** rapida (`fast_uv_dilate`) su tutte le mappe PBR (BaseColor, Metallic, Roughness, Normal, AO).
- **Parametri UI**: `decimation_target` (`50k`–`1M` facce, default `250k (AAA High)`), `texture_size` (`4096` con fallback automatico `2048` in caso di OOM).
- **Formato Output**: File binario glTF 2.0 lossless PNG (`extension_webp=False`) con 4 texture 4K embedded (`baseColorTexture`, `metallicRoughnessTexture`, `normalTexture`, `occlusionTexture`) salvato in `/app/tmp/result_<timestamp>.glb`.
- **Tempo Tipico Verificato (RTX 5070 Ti a `250k`)**: **`61.8s`** complessivi Single-View (~22s decode + ~38s `to_glb_aaa` 4K), **`84.5s`** Multi-View complesso (`assets/villa/`).
- **Gestione VRAM & RAM Host (`Smart Stage-VRAM Mode`)**: Con `LOW_VRAM=1` (`DiskOffloadedModel` + `FastCache` su volume ext4 `falco3d_fastcache`), ogni stage gira su GPU con 7–9 GB di picco; su GPU ≥ 12 GB (RTX 5070 Ti 16 GB) `tex_1024` usa **`NAF 1024` in `bfloat16`** con offload CPU immediato (cap `512` solo sotto `< 12 GB`) e gli `envmap` (~80 MB) restano su CUDA; lato RAM host `MALLOC_ARENA_MAX=2` + `MMAP/TRIM=131072` + `_release_host_ram()` mantengono `RssAnon ~6.0 GiB` stabili su run consecutive.

---

### Stage 7: Category Routing, Pose-Aware Rigging & Universal Export
- **Implementazione**: `api_rig_animate_export()` in [app.py:644](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L644) e `run_rig_and_animate()` in [Falco3DGen/utils/rig_and_animate.py:43](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/rig_and_animate.py#L43).
- **Rami Operativi Verificati (Auto-Detect AI Morphology)**:
  1. **Ramo Umanoide Canonico/Dinamico (Pose-Aware Fitting)**:
     - `RiggingEngineV2` (`Falco3DGen/rigging/engine.py`) esegue l'estrazione volumetrica del curve-skeleton, stima i 19 giunti anatomici sub-voxel e applica il clamping SDF difensivo.
     - I giunti calcolati vengono serializzati in JSON e passati a Blender tramite `--joints_json`.
     - `blender_rig_pipeline.py` normalizza i giunti in perfetto accordo metrico con i vertici della mesh ($Z \in [0, 1.80\text{m}]$), posizionando ciascun osso nella reale postura tridimensionale (eliminando la simmetria speculare cieca e adattandosi a braccia protese, mani sui fianchi e asimmetrie).
     - La pesatura analitica gaussiana applica il vincolo **Zero-Bleed**: i vertici centrali del torso sono schermati dai gruppi di vertici delle braccia, evitando lacerazioni del torace.
     - Genera clip procedurali di animazione (walk, run, idle, jump, wave, spin) ed esporta per Unity (`.fbx` Mecanim compatibile) e Blender (`.blend`).
  2. **Ramo Oggetto Rigido / Prop**:
     - `RiggabilityChecker` rileva topologie monoblocco, arredi o assenza di arti a contatto col suolo (`branch: "c"`).
     - Viene impostato il pivot alla base d'appoggio $[0, 0, Z_{\min}]$, la gerarchia ossea complessa viene esclusa (Root/Pivot essenziali) e la mesh viene esportata come asset statico rigido (.fbx Generic e .blend) pronto per scene e motori di gioco.
  3. **Ramo Creature / Animali**:
     - I quadrupedi e i volatili vengono catalogati come non umanoidi ed esportati come modelli statici puliti o instradati su rig generici.
- **Tempo Tipico**: 3.5s – 8.0s (inclusa stima giunti sub-voxel ed esecuzione headless Blender 4.0.2).
- **Esportazioni Generate per Ciascun Job**:
  - `*_animated.glb`: visualizzabile e animabile direttamente nel browser via `<model-viewer autoplay>`.
  - `*_unity.fbx`: conforme standard Mecanim, Forward -Z, Up Y, scale units 1.0, texture embedded.
  - `*_blender.blend`: file nativo Blender con texture compattate (`pack_all_images`).
  - `*_manifest.json`: metadati completi di job, diagnosi di morfologia AI e metriche dei vertici.

---

### Stage 8: Animation Studio & Fast Biomechanical Re-Bake (~1.5s)
- **Implementazione**: `api_rebake_animation()` in [app.py:698](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L698), `run_rig_and_animate(rebake_only=True)` in [Falco3DGen/utils/rig_and_animate.py:41](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/rig_and_animate.py#L41) e `--rebake_only` in [Falco3DGen/utils/blender_rig_pipeline.py:748](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/blender_rig_pipeline.py#L748).
- **Obiettivo**: Consentire all'utente di calibrare, variare e rigenerare le animazioni $N$ volte in tempo reale senza dover rieseguire la diffusion né il remeshing voxel della mesh poligonale.
- **Motore Biomeccanico**:
  - **Dinamica Torso / Contro-torsione**: Rotazione differenziale di `Spine` e `Chest` in contro-fase rispetto a `Hips` (fino a $\pm 0.18$ rad) per eliminare la rigidità da busto bloccato.
  - **Doppio Bounce Pelvico ($2\omega$) e Sway**: Rimbalzo verticale a frequenza doppia per ciclo di passo completo ($2\cdot \text{phase}$) e spostamento laterale del peso lungo l'asse $X$ sull'arto portante.
  - **Stabilizzazione Vestibolo-Oculare della Testa**: Assorbimento armonico delle oscillazioni cervicali (`Neck`) e ritardo di fase fisiologico ($\text{phase} - 0.45$) su `Head` per mantenere lo sguardo orientato in avanti.
  - **Flessione Dinamica Gomiti**: Oscillazione coordinata dell'omero con flessione dell'avambraccio durante l'avanzamento (`max(0.0, -s)`).
  - **Interpolazione Bezier Auto**: Tutte le F-Curve vengono lisciate con maniglie Bezier automatiche (`BEZIER`, `AUTO`) garantendo cicli perfettamente loopabili.
- **Parametri di Calibrazione UI (Animation Studio)**:
  - `torso_dynamics` (0.0x - 2.5x, default 1.0x)
  - `hip_bounce` (0.0x - 2.5x, default 1.0x)
  - `head_stabilization` (0.0x - 2.5x, default 1.0x)
  - `arm_amplitude` (0.2x - 2.5x, default 1.0x)
  - `anim_speed` (0.5x - 2.0x, default 1.0x)
- **Tempo Tipico di Re-Bake**: **1.1s – 1.8s** (sub-secondario / istantaneo su GLB pre-riggato).
- **Esito Verificato**: Visualizzazione immediata in `<model-viewer>` senza ricaricare la pagina; aggiornamento sincronizzato dei link di download FBX (Unity Mecanim), BLEND (Blender 4.0+) e Animated GLB.

