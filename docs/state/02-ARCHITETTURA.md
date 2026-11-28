# 02. Architettura del Sistema
**Data Snapshot**: 26 Novembre 2026 | **Branch**: main

---

## 1. Topologia di Sistema e Container Docker

Il sistema Falco3DGen è orchestrato mediante Docker Compose come servizio singolo (`falco3d` in [docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml)), eseguito nel container Linux `falco3d-pipeline` (Ubuntu 24.04) con pass-through GPU completo per l'architettura NVIDIA Blackwell (`sm_120`). Le verifiche PBR/render e di importazione finale sull'host Windows usano **Blender 5.2.3 LTS** e **Unity 6 (`6000.5.4f1` URP)**.

```mermaid
flowchart TD
    subgraph Host["Host Machine: Windows 11 Pro (Build 26300)"]
        Browser["Web Browser (Chrome / Brave)\nhttp://localhost:7860"]
        UnityHost["Unity 6 (6000.5.4f1 URP)\nImport FBX / Avatar 52 ossa / PBR 4K"]
        BlenderHost["Blender 5.2.3 LTS (Host)\nVerifiche PBR & Render Esterni"]
        GPU["NVIDIA GeForce RTX 5070 Ti\n16303 MiB VRAM | Driver 621.14 | CUDA UMD 13.5"]
    end

    subgraph Docker["Docker Engine / WSL2 (docker-desktop)"]
        subgraph Container["Container: falco3d-pipeline (Ubuntu 24.04.5 LTS)"]
            FastAPI["FastAPI / Gradio Server\napp.py (PID 1)"]
            GateGC["GpuExecutionGate(max_concurrent=1)\n+ tmp_storage_gc (TTL 30m / LRU 1024 MB)"]
            PyTorch["PyTorch 2.11.0+cu130\n(sm_120 C++/CUDA extensions)"]
            BlenderProc["Blender 4.0.2 Headless\n(subprocess rigging & export)"]
        end
    end

    Browser -->|HTTP :7860 REST & Web UI| FastAPI
    FastAPI --> GateGC
    GPU -.->|NVIDIA Container Toolkit --gpus all| PyTorch
    GateGC -->|Serialized PyTorch inference| PyTorch
    FastAPI -->|Subprocess CLI| BlenderProc

    subgraph Volumes["Volumi e Bind Mounts"]
        V1["./ (Repo Root) <--> /app"]
        V2["./exports <--> /app/exports"]
        V3["./tmp <--> /app/tmp"]
        V4["./hf_cache <--> /root/.cache/huggingface"]
        V5["Docker Volume: falco3d_fastcache <--> /var/cache/falco3dgen_fast"]
    end

    V2 -.-> UnityHost
    V2 -.-> BlenderHost
```

### Specifiche Porte, Processi e Volumi
- **Servizio & Container**: servizio Compose `falco3d`, container `falco3d-pipeline` ([docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml#L2-L6)).
- **Porte Esportate**: `7860:7860` (esposta su `0.0.0.0` e `[::]`).
- **Processo Principale**: `python app.py --low_vram --bg_init --host 0.0.0.0 --port 7860` ([Dockerfile](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile#L75), [docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml#L7)).
- **Concorrenza GPU & Garbage Collection**:
  - [gpu_semaphore.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/gpu_semaphore.py): `GpuExecutionGate(max_concurrent=1)` serializza tutti i job GPU (`generate`, `extract_glb`, `text_to_image`, `synthesize_multiview`) esponendo stato coda non bloccante.
  - [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py): daemon periodico e hook post-job per `/app/tmp` (TTL 30 minuti, quota LRU `1024 MB`, rimozione immediata delle `work_dir` `rig_*`/`rebake_*`, pruning directory vuote e sweep `/tmp/gradio`).
- **Processi Secondari (on-demand)**: Invocazioni CLI di Blender 4.0.2 headless da [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py#L390-L465):
  `blender --background --python falco3dgen/utils/blender_rig_pipeline.py -- <args>`
- **Shared Memory**: `shm_size: "8gb"` ([docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml#L35)).
- **Volumi Montati** ([docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml#L22-L27)):
  - `.` $\leftrightarrow$ `/app`: Live code mounting del repository (`main`).
  - `./exports` $\leftrightarrow$ `/app/exports`: Destinazione esclusiva e persistente degli asset esportati, organizzati in `exports/<nome>/unity/` e `exports/<nome>/blender/`.
  - `./tmp` $\leftrightarrow$ `/app/tmp`: Workspace temporaneo gestito da `tmp_storage_gc.py`.
  - `./hf_cache` $\leftrightarrow$ `/root/.cache/huggingface`: Cache persistente dei pesi HuggingFace (Pixal3D SV/MV, MoGe-2, DINOv3, RMBG-2.0, BiRefNet, Zero123++ v1.2).
  - `falco3d_fastcache` $\leftrightarrow$ `/var/cache/falco3dgen_fast`: Volume Docker nativo Linux ad alte prestazioni (`FALCO_FAST_CKPT_CACHE`) per lo swap rapido su disco dei checkpoint (`DiskOffloadedModel`) evitando la latenza del bridge filesystem Windows/WSL2.

---

## 2. Diagramma di Flusso Dati End-to-End

```mermaid
flowchart TD
    UserIn["Input Utente: Prompt Testuale / Immagine Singola / Multi-Vista 4 Angoli"] --> RouterInput{Modalita Input?}

    subgraph Stage1["1. Preprocessing, Auto-MV & Conditioning"]
        RouterInput -->|Prompt Testuale| T2I["/api/text_to_image\nfalco3dgen/utils/text_to_image.py"]
        T2I --> RawImg["Immagine 2D RGB"]
        RouterInput -->|Immagine Singola| RawImg
        RawImg -->|Opzionale Auto-MV Beta| Zero123["Zero123++ v1.2\nmultiview_synthesizer.py\n(6 viste 320x320 -> 4 angoli)"]
        RouterInput -->|Upload 4 Viste Reali| MVImgs["Set 4 Viste (Fronte/Retro/Dx/Sx)"]
        Zero123 --> MVImgs
        RawImg --> RemBG["RMBG-2.0 / BiRefNet\nAlpha Matting"]
        MVImgs --> RemBG
        RemBG --> RGBA["Immagini RGBA Centrate (1.1x)"]
        RGBA --> MoGe["MoGe-2 ViT-L\nCamera & Depth Estimation"]
        RGBA --> DINO["DINOv3 ViT-L/16 + NAF 1024 bf16\n(GPU >= 12 GB)"]
    end

    subgraph Stage2["2. Generazione 3D Neurale (GpuExecutionGate max_concurrent=1)"]
        MoGe & DINO --> PipeChoice{Single-View o Multi-Vista?}
        PipeChoice -->|Single-View| SVDiT["falco3dgen_image_to_3d.py\n1536 default | euler_aaa 18 step"]
        PipeChoice -->|Multi-Vista 4 Angoli| MVDiT["falco3dgen_mv_image_to_3d.py\n4 denoiser ufficiali *_mv (pipeline_mv.json)"]
        SVDiT --> Latents["Sparse Coords + Shape SLAT + Texture SLAT"]
        MVDiT --> Latents
    end

    subgraph Stage3["3. Estrazione Mesh & Baking PBR AAA 4K"]
        Latents --> Decoders["Shape & Tex VAE Decoders\n(FlexiCubes / Dual Contouring)"]
        Decoders --> Baker["falco3dgen/utils/aaa_pbr_baker.py (to_glb_aaa)\n4K PNG Lossless + High->Low Normal + Cavity AO + UV Dilation"]
        Baker --> PreviewGLB["Asset 3D Estratto (.glb)\n/app/tmp/<session>.glb"]
    end

    subgraph Stage4["4. Rigging Universale v2 (Fasi A-E) & Export Organizzato"]
        PreviewGLB --> Viewport3D["Web UI <model-viewer>\nPreview 360 & Skeleton Studio Interattivo"]
        PreviewGLB --> CatRouter{"Category Router & Templates\nriggability_checker.py + skeleton_templates.py"}
        CatRouter -->|Prop Statico| PropExport["Export Statico (Pivot -Y)\nNessuna Armatura"]
        CatRouter -->|Prop Meccanico| MechRig["Template mechanical_prop\n(4 ossa rigide 100%)"]
        CatRouter -->|Non-Umanoide: Quadruped/Bird/Biped/Serpent/Tree| NonHumRig["SkeletonGraph + CurveSkeleton + SDFClamper\n(5 template Generic)"]
        CatRouter -->|Umanoide Mecanim| HumRig["JointEstimator Sub-Voxel (19 ossa)\n+ Fase E hand_face_rig.py\n(+30 dita, Jaw/Occhi = 52 ossa + 5 blendshapes)"]
        MechRig & NonHumRig & HumRig --> BlenderEngine["falco3dgen/utils/blender_rig_pipeline.py (Blender 4.0.2)\nSkinning Geodetico/Difensivo v2\n+ Fase D mocap_retargeter.py (8 clip BVH NLA)"]
        PropExport & BlenderEngine --> OutUnity["exports/<nome>/unity/\nFBX + PBR PNG 4K + Manifest JSON"]
        PropExport & BlenderEngine --> OutBlender["exports/<nome>/blender/\nBLEND + GLB + Texture PBR 4K"]
    end
```

---

## 3. Alberatura del Repository e Spiegazione dei Componenti

La cartella fisica del package applicativo è `falco3dgen/` ([falco3dgen/\_\_init\_\_.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/__init__.py)), mentre [falco3dgen/pipelines/\_\_init\_\_.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/__init__.py) conserva gli alias `Pixal3DImageTo3DPipeline` e `Pixal3DMVImageTo3DPipeline` per i checkpoint `TencentARC/Pixal3D`.

```text
Falco3DGen/
├── assets/                          # Asset statici, HDRI, sample e libreria mocap
│   ├── hdri/                        # Environment map EXR (courtyard, forest, sunset)
│   ├── internet_samples/            # Campioni 2D di riferimento per test UI
│   ├── mocap/                       # 8 clip BVH canoniche CC0-1.0 (idle..spin) + index.json
│   └── villa/                       # 4 viste ortogonali (fronte, retro, destro, sinistro) per test MV
├── configs/                         # Configurazioni YAML/JSON per inferenza DiT e decoder
├── data_toolkit/                    # Script di utilità per preprocessing dataset
├── docs/                            # Documentazione tecnica e piani architetturali
│   ├── plans/                       # ADR-001, ADR-002, piano-tecnico-scientifico, rigging-v2, STATO-LAVORO
│   ├── specifications/              # Specifiche contrattuali dei giunti (joint_definitions.md)
│   └── state/                       # Snapshot aggiornato dello stato reale (00..13 + UNITY-CHECKLIST.md)
│       └── screenshots/             # Evidenze visuali Web UI, Skeleton Studio, Blender 5.2.3 & PBR 4K
├── exports/                         # Cartella esclusiva export: exports/<nome>/{unity,blender}/
├── falco3dgen/                      # Package Python applicativo principale
│   ├── __init__.py
│   ├── datasets/                    # Loader per dataset 3D volumetrici e PBR
│   ├── models/                      # Reti PyTorch (DiT, Sparse Conv, SC-VAE, Flow Matching)
│   ├── modules/                     # Attention (SDPA/RoPE), Sparse Tensor, image_feature_extractor
│   ├── pipelines/                   # Pipeline di inferenza attive:
│   │   ├── base.py                  # Lifecycle GPU/CPU, DiskOffloadedModel & fastcache
│   │   ├── falco3dgen_image_to_3d.py    # Pipeline single-view (1536 default, euler_aaa, NAF 1024 bf16)
│   │   ├── falco3dgen_mv_image_to_3d.py # Pipeline multi-vista 4 angoli con i 4 denoiser ufficiali *_mv
│   │   ├── rembg/                   # Wrapper BiRefNet / rimozione sfondo
│   │   └── samplers/                # FlowEulerSampler (modalità euler / euler_aaa) + CFG mixins
│   ├── renderers/                   # Renderer differenziabili (mesh, PBR, voxel via nvdiffrast)
│   ├── representations/             # Rappresentazioni Mesh e Voxel
│   ├── rigging/                     # Motore Auto-Rigging Universale v2 (Fasi A–E):
│   │   ├── config.py                # Costanti Mecanim, assi canonici -Y e tolleranze
│   │   ├── curve_skeleton.py        # Scheletro a curve EDT 3D + Dijkstra
│   │   ├── engine.py                # Entry-point stima scheletro e orchestrazione v2
│   │   ├── extremity_classifier.py  # Classificazione geometrica 5 estremità (testa, mani, piedi)
│   │   ├── hand_face_rig.py         # Fase E: 30 ossa dita non-distruttive + Jaw/Occhi + 5 blendshapes
│   │   ├── joint_estimator.py       # Stima sub-voxel 19 giunti Mecanim core
│   │   ├── riggability_checker.py   # Category Router (umanoide, creatura, prop)
├── hf_cache/                        # Cache montata su host per checkpoint HuggingFace
│   │   ├── sdf_clamping.py          # Clamping difensivo dei giunti dentro l'EDT volume
│   │   ├── skeleton_graph.py        # Contratto grafo ossa universale serializzabile (ADR-001)
│   │   └── skeleton_templates.py    # 6 template morfologici + prop + mechanical_prop
│   ├── trainers/                    # Moduli training e DinoV3Proj(MultiView)FeatureExtractor
│   └── utils/                       # Utilità runtime, baking PBR, rigging, mocap e gestione risorse:
│       ├── aaa_pbr_baker.py         # to_glb_aaa: 4K PNG lossless, High->Low Normal, Cavity AO, UV dilate
│       ├── blender_rig_pipeline.py  # Script Blender 4.0.2 headless: skinning geodetico v2, NLA, export
│       ├── gpu_semaphore.py         # GpuExecutionGate(max_concurrent=1) con telemetria coda
│       ├── mesh_utils.py            # Utilità geometriche e normalizzazione mesh
│       ├── mocap_retargeter.py      # Fase D: retargeting 8 clip BVH + mapping CMU/Mixamo
│       ├── multiview_synthesizer.py # Auto-MV Beta via Zero123++ v1.2 (6 tile 320x320 -> 4 angoli)
│       ├── render_utils.py          # Helper rendering anteprime
│       ├── rig_and_animate.py       # Orchestratore subprocess Blender, cleanup immediato work_dir
│       ├── text_to_image.py         # Pipeline locale text-to-image
│       └── tmp_storage_gc.py        # GC automatico /app/tmp (TTL 30m, LRU 1024 MB, /tmp/gradio)
├── scripts/                         # Automazione browser host (ensure_browser_ready.ps1, launch_chrome.js)
├── tests/                           # Suite unit test, fixture sintetiche/reali e test E2E Chrome
├── tmp/                             # Area temporanea montata su /app/tmp (gestita da tmp_storage_gc.py)
├── app.py                           # Server backend FastAPI + Gradio (Entry-point)
├── CHANGELOG.md                     # Registro modifiche secondo Keep a Changelog
├── docker-compose.yml               # Definizione servizio falco3d, container falco3d-pipeline e volumi
├── Dockerfile                       # Build Ubuntu 24.04 + PyTorch 2.11+cu130 + wheel sm_120 + Blender 4.0.2
├── GEMINI.md                        # Regole vincolanti di progetto (Regole 1–6)
├── index.html                       # Frontend Web UI italiana glassmorphic + Skeleton Studio
├── inference.py                     # Script inferenza CLI single-view
├── inference_mv.py                  # Script inferenza CLI multi-vista
└── requirements.txt                 # Dipendenze Python core
```

---

## 4. Comandi di Esecuzione e Bootstrap dell'Ambiente

### Avvio del Servizio Docker
Dalla radice del repository su host Windows:
```powershell
docker compose up -d
```
Avvia il servizio `falco3d` creando/eseguendo il container `falco3d-pipeline` e montando il volume dedicato `falco3d_fastcache`.

### Flag e Variabili d'Ambiente Attive
Configurate in [docker-compose.yml](file:///c:/Users/Utente/Downloads/Falco3DGen/docker-compose.yml#L10-L21) e [Dockerfile](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile#L3-L15):
- `LOW_VRAM=1`: Caricamento on-demand dei pesi su GPU con offload su CPU/disco (`DiskOffloadedModel`) per mantenere il picco entro 16 GB VRAM.
- `BG_INIT=1`: Inizializzazione asincrona dei modelli in background all'avvio del server.
- `ATTN_BACKEND=sdpa` e `SPARSE_ATTN_BACKEND=sdpa`: Backend PyTorch Scaled Dot-Product Attention nativo compatibile con Blackwell `sm_120`.
- `HF_HOME=/root/.cache/huggingface`: Cache persistente dei pesi montata su `./hf_cache`.
- `FALCO_FAST_CKPT_CACHE=/var/cache/falco3dgen_fast`: Cache veloce su volume nativo Linux `falco3d_fastcache` per ridurre i tempi di swap dei denoiser SV/MV.
- `MALLOC_ARENA_MAX=2`, `MALLOC_MMAP_THRESHOLD_=131072`, `MALLOC_TRIM_THRESHOLD_=131072`: Tuning allocatore glibc per rilasciare rapidamente la RAM host dopo l'offload dei tensori.
- `NVIDIA_VISIBLE_DEVICES=all` e `NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics`: Pass-through CUDA e OpenGL.

### Comando Eseguito nel Container
```bash
python app.py --low_vram --bg_init --host 0.0.0.0 --port 7860
```
