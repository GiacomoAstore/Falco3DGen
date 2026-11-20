# 02. Architettura del Sistema
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Topologia di Sistema e Container Docker

Il sistema Falco3DGen è orchestrato mediante Docker Compose come servizio singolo (`Falco3DGen`), eseguito in un container Linux Ubuntu 24.04 con pass-through GPU completo per l'architettura NVIDIA Blackwell (`sm_120`).

```mermaid
flowchart TD
    subgraph Host["Host Machine: Windows 11 Pro (Build 26300)"]
        Browser["Web Browser (Chrome / Brave)\nhttp://localhost:7860"]
        UnityHost["Unity Engine Editor\n(Import Assets / Testing)"]
        GPU["NVIDIA GeForce RTX 5070 Ti\n16303 MiB VRAM | Driver 621.14 | CUDA UMD 13.5"]
    end

    subgraph Docker["Docker Engine / WSL2 (docker-desktop)"]
        subgraph Container["Container: Falco3DGen-pipeline (Ubuntu 24.04.5 LTS)"]
            FastAPI["FastAPI / Gradio Server\napp.py (PID 1)"]
            PyTorch["PyTorch 2.11.0+cu130\n(sm_120 C++/CUDA extensions)"]
            BlenderProc["Blender 4.0.2 Headless\n(subprocess invocation)"]
        end
    end

    Browser -->|HTTP :7860 REST & Web UI| FastAPI
    GPU -.->|NVIDIA Container Toolkit --gpus all| PyTorch
    FastAPI -->|Subprocess call CLI| BlenderProc
    FastAPI -->|PyTorch inference| PyTorch

    subgraph Volumes["Volumi e Bind Mounts"]
        V1["./ (Repo Root) <--> /app"]
        V2["./exports <--> /app/exports"]
        V3["./tmp <--> /app/tmp"]
        V4["./hf_cache <--> /root/.cache/huggingface"]
    end
```

### Specifiche Porte, Processi e Volumi
- **Porte Esportate**: `7860:7860` (esposta sia su `0.0.0.0` che su `[::]`).
- **Processo Principale**: `python app.py --low_vram --bg_init --host 0.0.0.0 --port 7860` (`Dockerfile:58`, `docker-compose.yml:9`).
- **Processi Secondari (on-demand)**: Invocazioni CLI di Blender: `blender --background --python Falco3DGen/utils/blender_rig_pipeline.py -- <args>` (`app.py:560`).
- **Shared Memory**: `shm_size: "8gb"` configurato in `docker-compose.yml:25` per prevenire crash su data loader multi-thread.
- **Volumi Montati**:
  - `.` montato su `/app`: Consente il live code mounting e l'esecuzione diretta del codice del branch.
  - `./exports` montato su `/app/exports`: Destinazione persistente per modelli `.glb`, `.blend`, `.fbx`.
  - `./tmp` montato su `/app/tmp`: Cache temporanea di upload, maschere alpha, sezioni e preview.
  - `./hf_cache` montato su `/root/.cache/huggingface`: Cache persistente per evitare il re-download dei pesi HuggingFace (oltre 26 GB su disco).

---

## 2. Diagramma di Flusso Dati End-to-End

```mermaid
flowchart TD
    UserIn["Input Utente: Testo (Prompt) o Immagine (PNG/JPG)"] --> RouterInput{Tipo Input?}

    subgraph Stage1["1. Preprocessing & Conditioning"]
        RouterInput -->|Prompt Testuale| T2I["/api/text_to_image\nDiffusione 2D locale"]
        T2I --> RawImg["Immagine 2D RGB (512x512)"]
        RouterInput -->|File Upload| RawImg
        RawImg --> RemBG["RMBG-2.0 / BiRefNet\nAlpha Matting"]
        RemBG --> RGBA["Immagine RGBA matted (1024x1024)"]
        RGBA --> MoGe["MoGe-2 Model\nCamera & Depth Estimation"]
        MoGe --> CamParams["FOV, Distance, Camera Intrinsics/Extrinsics"]
        RGBA --> DINO["DINOv3 ViT-L/16\nFeature Extraction"]
        DINO --> VisCond["Visual Condition Tokens"]
    end

    subgraph Stage2["2. Generazione 3D Neurale (DiT Flow)"]
        VisCond & CamParams --> SparseDiT["Sparse Structure DiT\n(ss_flow_img_dit_1_3B_64)"]
        SparseDiT --> SpCoords["Sparse Occupancy Coordinates (64^3)"]
        SpCoords --> ShapeSLAT["Shape SLAT DiT (512 -> 1024)\n(slat_flow_img2shape_dit)"]
        ShapeSLAT --> ShapeFeat["Structured Latent Features (Shape)"]
        ShapeFeat --> TexSLAT["Texture SLAT DiT (1024)\n(slat_flow_imgshape2tex_dit)"]
        TexSLAT --> TexFeat["Structured Latent Features (Texture)"]
    end

    subgraph Stage3["3. Estrazione Mesh & Geometria"]
        ShapeFeat & TexFeat --> MeshDecoder["Shape & Tex Decoders\n(FlexiCubes / Marching Cubes)"]
        MeshDecoder --> RawMesh["Mesh RAW Poligonale\n(~1.5M vertici, PBR Color)"]
        RawMesh --> Decimator["Decimazione Trimesh\n(Target: 100k - 1M facce)"]
        Decimator --> BakedGLB["Asset 3D Estratto (.glb)\n/app/tmp/<session>.glb"]
    end

    subgraph Stage4["4. Rigging Dispatch & Export"]
        BakedGLB --> CategoryRouter{"Category Router\n(riggability_checker.py)"}
        CategoryRouter -->|Oggetto Rigido / Prop| StaticExport["Export Statico (.glb)\nPivot & Origine standard"]
        CategoryRouter -->|Animale / Creatura| AnimalRig["UniRig (ADR-02)\nNON IMPLEMENTATO -> Export Statico"]
        CategoryRouter -->|Umanoide Canonico / Dinamico| RigEngine{"Scelta Rigger"}
        RigEngine -->|Legacy Engine| BlenderRig["blender_rig_pipeline.py\n(Rigid / Heat Skinning)"]
        RigEngine -->|V2 Fast-Path (Congelato)| JointEst["Falco3DGen/rigging/joint_estimator.py\n(Stima 19 Joint Mecanim)"]
        JointEst -.->|Fase 3 Non Implementata| SkinningMissing["Skinning v2 Assente"]
        BlenderRig --> FinalGLB["GLB Rigged & Animato"]
        BlenderRig --> FinalBlend["Blend File con Armatura"]
        BlenderRig --> FinalFBX["FBX Unity-Ready"]
    end

    BakedGLB --> Viewport3D["Web UI <model-viewer>\nPreview Interattiva 360°"]
```

---

## 3. Alberatura del Repository e Spiegazione dei Componenti

```
Falco3DGen/
├── assets/                     # Asset statici interfaccia (immagini di esempio, icone SVG, stili CSS)
│   └── images/                 # 20+ campioni 2D usati dal carosello esempi della UI
├── configs/                    # Configurazioni YAML e dizionari per inferenza DiT e decoders
├── data_toolkit/               # Script di utilità per preprocessing dataset e conversioni
├── docs/                       # Documentazione tecnica e registri decisionali
│   ├── plans/
│   │   └── rigging-v2.md       # Piano architetturale Rigging v2 e registri ADR-01 .. ADR-09
│   └── state/                  # Snapshot completo dello stato reale del repository (questo set)
│       └── screenshots/        # Catture della Web UI (01..04)
├── exports/                    # Cartella di output montata per file esportati (.glb, .blend, .fbx)
├── hf_cache/                   # Cache montata su host per i modelli HuggingFace (~26 GB)
├── Falco3DGen/                    # Package applicativo principale
│   ├── datasets/               # Moduli loader per dataset 3D sintetici e reali
│   ├── models/                 # Definizioni PyTorch delle reti neurali (DiT, Sparse Conv, Attention)
│   ├── modules/                # Primitive volumetriche, sparse tensor, layer di proiezione
│   ├── pipelines/              # Pipeline di inferenza:
│   │   ├── base.py             # Classe base pipeline con lifecycle memoria GPU/CPU
│   │   ├── Falco3DGen_image_to_3d.py # Pipeline single-view e orchestratore principale DiT
│   │   ├── Falco3DGen_mv_image_to_3d.py # Pipeline multi-view sperimentale
│   │   ├── trellis2_image_to_3d.py # Pipeline derivata da architettura Trellis v2
│   │   └── trellis2_texturing.py # Pipeline texturing SLAT condizionata
│   ├── renderers/              # Renderer differenziabili basati su nvdiffrast e nvdiffrec
│   ├── representations/        # Rappresentazioni volumetriche (Mesh, Octree, Voxel, FlexiCubes)
│   ├── rigging/                # Sottosistema Rigging V2 nativo (Scipy/Trimesh) - FASE 2a CONGELATA:
│   │   ├── config.py           # Costanti Mecanim, pesi topologici ed envelope A-T
│   │   ├── curve_skeleton.py   # Scheletro a curve via EDT su occupancy grid e Dijkstra
│   │   ├── engine.py           # Entry-point pipeline stima joint e benchmark
│   │   ├── extremity_classifier.py # Riconoscimento geometrico 5 estremità (testa, mani, piedi)
│   │   ├── joint_estimator.py  # Calcolo stazioni anatomiche e affettamento ortogonale sub-voxel
│   │   ├── riggability_checker.py # Classificatore euristico a 3 rami (umanoide, animale, oggetto)
│   │   └── sdf_clamping.py     # Clamping difensivo dei joint all'interno dell'EDT volume
│   ├── trainers/               # Moduli di addestramento (non utilizzati a runtime d'inferenza)
│   └── utils/                  # Utilità di supporto:
│       ├── blender_rig_pipeline.py # Rigger umanoide legacy basato su script Blender headless
│       ├── lineart_detector.py # Euristica di rilevamento immagini line-art / sketch
│       ├── rig_and_animate.py  # Wrapper di invocazione rigging per le API FastAPI
│       └── text_to_image.py    # Pipeline locale di generazione 2D text-to-image
├── tests/                      # Suite di test, fixture e report di benchmark
│   ├── artifacts/              # Render PNG di debug e marker dei joint generati dai test
│   ├── fixtures/               # Mesh 3D (.glb) sintetiche e reali usate nei benchmark
│   │   └── held_out/           # Fixture di test non viste in fase di taratura (held-out set)
│   ├── baseline_rigging_report.json # Report storico del rigger legacy
│   ├── branch_classification_report.json # Validazione del Category Router
│   ├── gt_manifest.json        # Manifest crittografico SHA-256 dei ground truth
│   ├── metamorphic_report.json # Validazione invarianze (specchio, scala, rotazione, rumore)
│   ├── phase2a2_report.json    # Risultati benchmark unificato Phase 2a.2 (tuning + held-out + mannequin)
│   └── test_*.py               # File di test pytest/unittest
├── tmp/                        # Spazio temporaneo di scambio per sessioni attive e progress polling
├── app.py                      # Server backend FastAPI + Gradio Web Server (Entry-point)
├── docker-compose.yml          # Definizione del servizio Docker, volumi, risorse GPU e porte
├── Dockerfile                  # Istruzioni di build del container basato su Ubuntu 24.04 e CUDA 13.0
├── index.html                  # Frontend web a pagina singola (interfaccia utente HTML5/JS/CSS)
├── PROJECT.md                  # Note e documentazione sintetica sul progetto
└── requirements.txt            # Dipendenze Python dichiarate (con MoGe escluso per no-deps)
```

---

## 4. Comandi di Esecuzione e Bootstrap dell'Ambiente

### Avvio del Servizio Docker
L'ambiente viene avviato dalla radice del repository su host Windows tramite Docker Compose:
```powershell
docker compose up -d
```
Tale comando esegue il build dell'immagine `Falco3DGen-Falco3DGen:latest` (se non presente) e avvia il container con nome fisso `Falco3DGen-pipeline`.

### Flag e Variabili d'Ambiente Attive
All'interno del container vengono impostate le seguenti variabili (`docker-compose.yml:10-18`, `Dockerfile:3-16`):
- `LOW_VRAM=1`: Impone il caricamento dei pesi neurali in memoria GPU solo on-demand per ogni stage, scaricandoli su RAM CPU al termine per contenere il picco sotto i 16 GB di VRAM.
- `BG_INIT=1`: Inizializza i modelli in un thread background all'avvio del server senza bloccare la risposta HTTP delle pagine web e dell'endpoint `/app_config`.
- `ATTN_BACKEND=sdpa`: Forza l'utilizzo di PyTorch Scaled Dot-Product Attention nativo evitando dipendenze binarie instabili su Blackwell.
- `SPARSE_ATTN_BACKEND=sdpa`: Attiva il backend SDPA anche per i moduli di attenzione sparsi.
- `HF_HOME=/root/.cache/huggingface`: Reindirizza la directory di download dei modelli verso il volume persistente montato su `./hf_cache`.
- `NVIDIA_VISIBLE_DEVICES=all` e `NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics`: Espone l'accelerazione CUDA, OpenGL e i driver grafici all'interno del container.

### Comando Eseguito nel Container
```bash
python app.py --low_vram --bg_init --host 0.0.0.0 --port 7860
```

