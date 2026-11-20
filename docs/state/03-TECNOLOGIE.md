# 03. Tecnologie e Modelli AI
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Tabella delle Versioni dello Stack Tecnologico

Tutti i valori sottostanti sono stati verificati tramite comandi diretti eseguiti su host e all'interno del container `Falco3DGen-pipeline`.

| Componente | Ambiente | Versione Esatta | Prova / Comando di Verifica | Note / Vincoli di Compatibilità |
| :--- | :--- | :--- | :--- | :--- |
| **Host OS** | Host (Fisico) | Windows 11 Pro 10.0.26300 (Build 26300) | `[System.Environment]::OSVersion` | Windows 64-bit con WSL2 attivo |
| **Container OS** | Container | Ubuntu 24.04.5 LTS (Noble Numbat) | `cat /etc/os-release` | Base image `ubuntu:24.04` |
| **GPU Hardware** | Host / Container | NVIDIA GeForce RTX 5070 Ti (16303 MiB) | `nvidia-smi` | Architettura Blackwell (`sm_120`), Compute 12.0 |
| **Driver NVIDIA** | Host | 621.14 (WDDM 3.2) | `nvidia-smi` | KMD Version 621.14 |
| **CUDA UMD** | Host | 13.5 | `nvidia-smi` | Supporto runtime CUDA fino a 13.5 |
| **Python** | Container | 3.12.3 (CPython) | `python --version` | Standard Ubuntu 24.04 repository |
| **PyTorch** | Container | 2.11.0+cu130 | `python -c "import torch..."` | Nightly/Preview cu130 compilato per Blackwell |
| **TorchVision** | Container | 0.26.0+cu130 | `python -c "import torchvision..."` | Allineato a PyTorch 2.11 |
| **CUDA Runtime** | Container | 13.0 | `torch.version.cuda` | Runtime PyTorch interno |
| **Blender** | Container | 4.0.2 | `blender --version` | Installato da repository apt (`/usr/bin/blender`) |
| **FastAPI** | Container | 0.163.1 | `pip list` | Routing REST per text-to-image e rigging |
| **Gradio** | Container | 6.17.3 | `pip list` | Web server e data-classes per upload file |
| **Trimesh** | Container | 4.10.1 | `pip list` | Motore di geometria, raycasting e export mesh |
| **SciPy** | Container | 1.18.1 | `pip list` | EDT 3D, grafi sparsi, Dijkstra per curve skeleton |
| **NumPy** | Container | 2.2.6 | `pip list` | Calcolo vettoriale e matrici di trasformazione |
| **xFormers** | Container | **ASSENTE** | `import xformers` -> `ModuleNotFoundError` | Sostituito da PyTorch SDPA (`ATTN_BACKEND=sdpa`) |

### Estensioni C++/CUDA Specifiche per Blackwell (`sm_120`)
PyTorch $\le 2.4$ standard e i wheel binari distribuiti su PyPI per architetture Ada/Hopper (`sm_89`/`sm_90`) non sono compatibili con il set di istruzioni Blackwell. Nel container sono installati wheel proprietari precompilati per `sm_120` (`Dockerfile:38-46`):
- `cumesh`: `0.0.1+torch2.11.0.cu130`
- `flex_gemm`: `1.0.0+torch2.11.0.cu130`
- `NATTEN`: `0.21.6+torch2110cu130` (Neighborhood Attention Transformer)
- `nvdiffrast`: `0.4.0+torch2.11.0.cu130` (Differentiable Rasterization)
- `nvdiffrec_render`: `0.0.0+torch2.11.0.cu130`
- `o_voxel`: `0.0.1+torch2.11.0.cu130` (Operazioni sparse su voxel Octree)
- `utils3d`: `0.0.2`

---

## 2. Inventario dei Modelli AI in Uso

Tutti i pesi dei modelli sono ospitati nella directory `/root/.cache/huggingface/hub` (montata su `./hf_cache` nell'host).

| Modello Neurale | Repo HuggingFace / Sorgente | Dimensione Disco | Tipo Licenza Dichiarata | Percorso Pesi nel Container | VRAM a Runtime (Allocata) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Falco3DGen DiT Suite** | `TencentARC/Falco3DGen` | 23.0 GB | Apache 2.0 / Open-Source | `/root/.cache/.../models--TencentARC--Falco3DGen/snapshots/*/ckpts/` | 10.5 - 13.8 GB (in low_vram scaricato a tappe) |
| ↳ *ss_flow_img_dit_1_3B_64_bf16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../ss_flow_img_dit_1_3B_64_bf16.safetensors` | Caricato durante Stage 3 (Sparse DiT) |
| ↳ *slat_flow_img2shape_dit_1_3B_512_bf16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../slat_flow_img2shape_dit_1_3B_512_bf16.safetensors` | Caricato durante Stage 4 (Shape SLAT 512) |
| ↳ *slat_flow_img2shape_dit_1_3B_1024_bf16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../slat_flow_img2shape_dit_1_3B_1024_bf16.safetensors` | Caricato durante Stage 4 (Shape SLAT 1024) |
| ↳ *slat_flow_imgshape2tex_dit_1_3B_1024_bf16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../slat_flow_imgshape2tex_dit_1_3B_1024_bf16.safetensors` | Caricato durante Stage 5 (Texture SLAT) |
| ↳ *ss_dec_conv3d_16l8_fp16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../ss_dec_conv3d_16l8_fp16.safetensors` | Decoder volumetrico |
| ↳ *shape_dec_next_dc_f16c32_fp16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../shape_dec_next_dc_f16c32_fp16.safetensors` | Decoder mesh FlexiCubes/Marching Cubes |
| ↳ *tex_dec_next_dc_f16c32_fp16* | TencentARC | (incluso sopra) | Apache 2.0 | `.../tex_dec_next_dc_f16c32_fp16.safetensors` | Texture PBR color decoder |
| **MoGe-2 ViT-L** | `Ruicheng/moge-2-vitl` | 1.3 GB | Apache 2.0 | `/root/.cache/.../models--Ruicheng--moge-2-vitl/` | ~1.8 GB (in low_vram scaricato dopo stima) |
| **DINOv3 ViT-L/16** | `camenduru/dinov3-vitl16-pretrain-lvd1689m` | 1.2 GB | **Non-Commercial / Research** | `/root/.cache/.../models--camenduru--dinov3-vitl16.../` | ~1.5 GB |
| **RMBG-2.0** | `camenduru/RMBG-2.0` | 844 MB | **CC-BY-NC 4.0** | `/root/.cache/.../models--camenduru--RMBG-2.0/` | ~1.1 GB (scaricato su CPU dopo matting) |
| **ResNet-18 (timm)** | `timm/resnet18.a1_in1k` | 45 MB | Apache 2.0 | `/root/.cache/.../models--timm--resnet18.a1_in1k/` | < 200 MB |
| **BiRefNet (Metadati)**| `ZhengPeng7/BiRefNet` | 92 KB | MIT | `/root/.cache/.../models--ZhengPeng7--BiRefNet/` | Fallback / Inizializzazione |

### Stato della Memoria GPU a Riposo
- **VRAM Totale Rilevata**: 16303 MiB (~16 GB).
- **VRAM Occupata all'Avvio (con flag `--low_vram`)**: 1546 MiB (condivisa tra il display host Windows e il container idle).
- **VRAM Picco durante Generazione 3D**: Tra 11.2 GB e 14.1 GB (documentato nei log di test durante la fase Shape SLAT 1024).

