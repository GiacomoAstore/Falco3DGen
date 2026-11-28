# 03. Tecnologie e Modelli AI
**Data Snapshot**: 26 Novembre 2026 | **Branch**: main

---

## 1. Tabella delle Versioni dello Stack Tecnologico

I valori seguenti riflettono l'ambiente verificato su host Windows e nel container `falco3d-pipeline`.

| Componente | Ambiente | Versione Esatta | Prova / Comando di Verifica | Note / Vincoli di Compatibilità |
| :--- | :--- | :--- | :--- | :--- |
| **Host OS** | Host (Fisico) | Windows 11 Pro 10.0.26300 (Build 26300) | `[System.Environment]::OSVersion` | Windows 64-bit con WSL2 attivo |
| **Container OS** | Container | Ubuntu 24.04.5 LTS (Noble Numbat) | `cat /etc/os-release` | Base image `ubuntu:24.04` |
| **GPU Hardware** | Host / Container | NVIDIA GeForce RTX 5070 Ti (16303 MiB) | `nvidia-smi` | Architettura Blackwell (`sm_120`), Compute 12.0 |
| **Driver NVIDIA** | Host | 621.14 (WDDM 3.2) | `nvidia-smi` | KMD Version 621.14 |
| **CUDA UMD** | Host | 13.5 | `nvidia-smi` | Supporto runtime CUDA fino a 13.5 |
| **Python** | Container | 3.12.3 (CPython) | `python --version` | Standard Ubuntu 24.04 repository |
| **PyTorch** | Container | 2.11.0+cu130 | `python -c "import torch..."` | Wheel cu130 compilato per Blackwell `sm_120` |
| **TorchVision** | Container | 0.26.0+cu130 | `python -c "import torchvision..."` | Allineato a PyTorch 2.11 |
| **CUDA Runtime** | Container | 13.0 | `torch.version.cuda` | Runtime PyTorch interno |
| **Blender (Pipeline)** | Container | **4.0.2** | `blender --version` | Headless da apt (`/usr/bin/blender`), esegue `falco3dgen/utils/blender_rig_pipeline.py` |
| **Blender (Verifica Host)** | Host (Windows) | **5.2.3 LTS** | Verifica esterna PBR/render | Usato su host per ispezione qualitativa `.blend`/`.glb`/`.fbx` |
| **Unity Engine (Verifica Host)** | Host (Windows) | **Unity 6 (`6000.5.4f1` URP)** | Import & checklist C# | Target di verifica per FBX, Avatar Humanoid 52 ossa, blendshapes e PBR 4K |
| **FastAPI** | Container | 0.163.1 | `pip list` | Routing REST per generazione, rigging, Skeleton Studio e export |
| **Gradio** | Container | 6.17.3 | `pip list` | Web server e gestione upload file |
| **Trimesh** | Container | 4.10.1 | `pip list` | Motore geometria, raycasting, export GLB e validazione mesh |
| **SciPy** | Container | 1.18.1 | `pip list` | EDT 3D, grafi sparsi, Dijkstra per `curve_skeleton.py` e `sdf_clamping.py` |
| **NumPy** | Container | 2.2.6 | `pip list` | Calcolo vettoriale e matrici di trasformazione |
| **xFormers** | Container | **ASSENTE** | `import xformers` $\to$ `ModuleNotFoundError` | Sostituito da PyTorch SDPA (`ATTN_BACKEND=sdpa`) |

### Estensioni C++/CUDA Specifiche per Blackwell (`sm_120`)
Nel container sono installati wheel binari precompilati per `sm_120` + Python 3.12 + CUDA 13.0 ([Dockerfile](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile#L50-L58)):
- `cumesh`: `0.0.1+torch2.11.0.cu130` (BVH CUDA e decimation/remeshing per baking PBR AAA)
- `flex_gemm`: `1.0.0+torch2.11.0.cu130` (operazioni sparse GEMM e `grid_sample_3d`)
- `NATTEN`: `0.21.6+torch2110cu130` (Neighborhood Attention Transformer)
- `nvdiffrast`: `0.4.0+torch2.11.0.cu130` (Differentiable Rasterization per baking normal/PBR)
- `nvdiffrec_render`: `0.0.0+torch2.11.0.cu130`
- `o_voxel`: `0.0.1+torch2.11.0.cu130` (Operazioni sparse su voxel Octree / Dual Contouring)
- `utils3d`: `0.0.2`

### Moduli Runtime Chiave di Falco3DGen (`falco3dgen/`)
- **Concorrenza GPU**: [gpu_semaphore.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/gpu_semaphore.py) (`GpuExecutionGate(max_concurrent=1)`) impedisce sovrapposizioni OOM tra job GPU con telemetria coda non bloccante.
- **Gestione Storage Temporaneo**: [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py) applica TTL 30 minuti (`1800s`), quota LRU `1024 MB` su `/app/tmp`, rimozione immediata delle `work_dir` `rig_*`/`rebake_*` e sweep `/tmp/gradio`.
- **Fast Checkpoint Cache**: Volume Docker `falco3d_fastcache` montato su `/var/cache/falco3dgen_fast` (`FALCO_FAST_CKPT_CACHE`) per accelerare il caricamento dei modelli offloaded (`DiskOffloadedModel`) in `LOW_VRAM=1`.
- **Profilo Generazione AAA Default**: Risoluzione `1536`, solver `euler_aaa` (18 step), upsampler `NAF 1024 bf16` abilitato automaticamente su GPU $\ge 12\text{ GB}$ VRAM ([app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L158-L160)) e baking PBR 4K PNG lossless con High$\to$Low Tangent Normal e Cavity AO ([aaa_pbr_baker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/aaa_pbr_baker.py)).
- **Auto-Rigging Universale & Mocap**: [skeleton_graph.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_graph.py), [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py) (6 archetipi + `prop` / `mechanical_prop`), [hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py) (Fase E: 30 ossa dita + Jaw/Occhi + 5 blendshapes) e [mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py) (Fase D: 8 clip BVH).

---

## 2. Inventario dei Modelli AI in Uso

Tutti i pesi dei modelli risiedono in `/root/.cache/huggingface/hub` (bind-mount `./hf_cache` su host).

| Modello Neurale | Repo HuggingFace / Sorgente | Dimensione Disco | Tipo Licenza Dichiarata | Percorso Pesi nel Container | VRAM a Runtime (Allocata) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Pixal3D DiT Suite (SV + MV)** | `TencentARC/Pixal3D` | ~23+ GB (SV + MV) | Apache 2.0 / Open-Source | `/root/.cache/huggingface/hub/models--TencentARC--Pixal3D/` | 10.5 – 14.5 GB (in `LOW_VRAM=1` caricato a tappe) |
| ↳ *4 Denoiser Single-View (`ss`, `shape 512/1024`, `tex 1024`)* | `TencentARC/Pixal3D` (`pipeline.json`) | (incluso sopra) | Apache 2.0 | `.../ckpts/*_bf16.safetensors` | Caricati singolarmente per stage su GPU |
| ↳ *4 Denoiser Multi-Vista ufficiali (`*_mv`)* | `TencentARC/Pixal3D` (`pipeline_mv.json`) | (incluso sopra) | Apache 2.0 | `sparse_structure_flow_model`, `shape_slat_flow_model_512`, `shape_slat_flow_model_1024`, `tex_slat_flow_model_1024` (`*_mv`) | 0 MB extra idle VRAM (condivide VAE & DINOv3/NAF) |
| ↳ *3 VAE Decoders (`ss_dec`, `shape_dec`, `tex_dec`)* | `TencentARC/Pixal3D` | (incluso sopra) | Apache 2.0 | `.../ckpts/*_fp16.safetensors` | Condivisi tra pipeline SV e MV |
| **Zero123++ v1.2 (Auto-MV Beta)** | `sudo-ai/zero123plus-v1.2` (+ `sudo-ai/zero123plus-pipeline`) | ~5.19 GB | **Apache 2.0** | `/root/.cache/huggingface/hub/models--sudo-ai--zero123plus-v1.2/` | ~4.5 – 6.0 GB on-demand, scaricato a fine sintesi |
| **MoGe-2 ViT-L** | `Ruicheng/moge-2-vitl` | ~1.3 GB | Apache 2.0 | `/root/.cache/huggingface/hub/models--Ruicheng--moge-2-vitl/` | ~1.8 GB (offloaded su CPU dopo stima camera) |
| **DINOv3 ViT-L/16 (+ NAF 1024 bf16)** | `camenduru/dinov3-vitl16-pretrain-lvd1689m` | ~1.2 GB | **Non-Commercial / Research** | `/root/.cache/huggingface/hub/models--camenduru--dinov3-vitl16.../` | ~1.5 – 2.8 GB (in `bf16` + immediate CPU offload) |
| **RMBG-2.0** | `camenduru/RMBG-2.0` | ~844 MB | **CC-BY-NC 4.0** | `/root/.cache/huggingface/hub/models--camenduru--RMBG-2.0/` | ~1.1 GB (scaricato su CPU dopo matting) |
| **ResNet-18 (timm)** | `timm/resnet18.a1_in1k` | ~45 MB | Apache 2.0 | `/root/.cache/huggingface/hub/models--timm--resnet18.a1_in1k/` | < 200 MB |
| **BiRefNet** | `ZhengPeng7/BiRefNet` | Metadati / fallback | MIT | `/root/.cache/huggingface/hub/models--ZhengPeng7--BiRefNet/` | Fallback matting permissivo |

### Stato della Memoria GPU a Riposo e Sotto Carico
- **VRAM Totale Rilevata**: 16303 MiB (~16 GB su RTX 5070 Ti).
- **VRAM Occupata all'Avvio (`--low_vram`)**: ~1.5 GB (incluso display host Windows).
- **VRAM Picco durante Generazione 3D AAA (`1536` + `NAF 1024 bf16`)**: 11.5 – 14.5 GB, serializzata da `GpuExecutionGate(max_concurrent=1)` per prevenire collisioni OOM.
