# 10. Quadro Legale, Licenze e Dipendenze
**Data Snapshot**: 26 Novembre 2026 | **Branch**: main

---

> [!IMPORTANT]
> **Perimetro d'Uso Attuale (Uso Personale Locale)**: Falco3DGen è sviluppato e utilizzato oggi esclusivamente in locale per scopi personali (generazione e verifica asset AAA su Unity 6 URP e Blender). **In questo perimetro di uso personale non commerciale, le licenze Non-Commercial di DINOv3 e RMBG-2.0 NON sono bloccanti.** Tuttavia, esse **restano giuridicamente vincolanti e bloccanti** in caso di qualsiasi futura monetizzazione, distribuzione commerciale o erogazione SaaS.

---

## 1. Tabella delle Licenze di Componenti Software, Modelli AI e Asset

| Componente / Modello / Asset | Licenza Dichiarata | Repository / Sorgente Ufficiale | Uso Personale Locale | Uso Commerciale Futuro | Obblighi e Restrizioni Principali |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Pixal3D / Trellis Core** | Apache 2.0 / MIT (Codice) | [TencentARC/Pixal3D](https://huggingface.co/TencentARC/Pixal3D) | **SÌ** | **DUBBIO** | Codice permissivo; i pesi (SV + `*_mv`) sono addestrati su dataset misti (es. Objaverse) con licenze varie (`CC-BY`). |
| **Zero123++ v1.2 (Auto-MV Beta)** | **Apache 2.0** | [sudo-ai/zero123plus-v1.2](https://huggingface.co/sudo-ai/zero123plus-v1.2) | **SÌ** | **SÌ** | Licenza permissiva; usato in [multiview_synthesizer.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/multiview_synthesizer.py). Conservare avviso di licenza e copyright. |
| **Clip BVH Bundled (`assets/mocap/`)** | **CC0-1.0 (Sintetiche Procedurali Falco3DGen)** | [assets/mocap/index.json](file:///c:/Users/Utente/Downloads/Falco3DGen/assets/mocap/index.json) | **SÌ** | **SÌ** | 8 clip sinusoidali/procedural-kinematic generate internamente da `_eval_canonical_bvh_pose()` (**NON** sono registrazioni CMU reali). |
| **CMU Graphics Lab MoCap (Valutato per Fase G4)** | **CMU Terms (No rivendita dati)** | [mocap.cs.cmu.edu](http://mocap.cs.cmu.edu/) | **SÌ** | **SÌ (solo in prodotti finiti)** | Uso libero in ricerca e prodotti commerciali (giochi/software); **vietata la rivendita diretta dei dati di movimento anche in forma convertita** (`BVH`/`FBX`). Richiesta citazione `NSF EIA-0196217`. |
| **DINOv3 ViT-L/16** | **Meta Non-Commercial / Research** | [camenduru/dinov3-vitl16](https://huggingface.co/camenduru/dinov3-vitl16-pretrain-lvd1689m) | **SÌ (Non bloccante)** | **NO (SOLO RICERCA)** | Vincolante solo per uso commerciale/SaaS; Meta vieta la monetizzazione diretta senza licenza dedicata. |
| **RMBG-2.0** | **Creative Commons CC-BY-NC 4.0** | [briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0) | **SÌ (Non bloccante)** | **NO (SOLO RICERCA)** | Vincolante solo per uso commerciale; Bria AI richiede licenza enterprise per scopi di lucro. |
| **MoGe-2 ViT-L** | Apache 2.0 | [Ruicheng/moge-2-vitl](https://huggingface.co/Ruicheng/moge-2-vitl) | **SÌ** | **SÌ** | Licenza permissiva; conservare copyright e avviso di licenza. |
| **BiRefNet** | MIT | [ZhengPeng7/BiRefNet](https://github.com/ZhengPeng7/BiRefNet) | **SÌ** | **SÌ** | Alternativa permissiva a RMBG-2.0 già compatibile con [BiRefNet.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/rembg/BiRefNet.py). |
| **Blender 4.0.2 (container) / 5.2.3 LTS (host)** | **GNU GPL v2 / v3** | [Blender Foundation](https://www.blender.org) | **SÌ** | **CONDIZIONATO** | L'invocazione via CLI isola il backend; lo script [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) che importa `bpy` ricade sotto GPL se ridistribuito. |
| **PyTorch 2.11 / torchvision** | Modified BSD | [pytorch.org](https://pytorch.org) | **SÌ** | **SÌ** | Permissivo; obbligo di preservazione copyright. |
| **Trimesh** | MIT | [github.com/mikedh/trimesh](https://github.com/mikedh/trimesh) | **SÌ** | **SÌ** | Permissivo. |
| **SciPy / NumPy** | BSD 3-Clause | [scipy.org](https://scipy.org) | **SÌ** | **SÌ** | Permissivo. |
| **FastAPI / Starlette** | MIT | [tiangolo/fastapi](https://github.com/tiangolo/fastapi) | **SÌ** | **SÌ** | Permissivo. |
| **Gradio** | Apache 2.0 | [gradio-app/gradio](https://github.com/gradio-app/gradio) | **SÌ** | **SÌ** | Permissivo. |
| **NATTEN / nvdiffrast** | BSD 3-Clause / NVIDIA License | [NVIDIA / SHI-Labs](https://github.com/NVlabs/nvdiffrast) | **SÌ** | **SÌ (con attribuzione)** | Obbligo di attribuzione NVIDIA / SHI-Labs. |
| **UniRig (Valutato, non integrato)** | Apache 2.0 (codice) / Non-comm (pesi) | [VAST-AI/UniRig](https://github.com/VAST-AI-Research/UniRig) | **SÌ** | **DUBBIO** | Non installato né usato; sostituito dai template morfologici nativi in [skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py). |
| **SMPL / SMPL-X (Scartato)** | **Proprietaria Max Planck Institute** | [smpl-x.is.tue.mpg.de](https://smpl-x.is.tue.mpg.de) | **NO (Accademico)** | **NO (VIETATO)** | Scartato fin da principio per costi e restrizioni di licenza. |

---

## 2. Analisi di Rischio Legale (Uso Personale vs Futuro Uso Commerciale)

### A. DINOv3 (Meta Non-Commercial License)
Il visual feature extractor [camenduru/dinov3-vitl16-pretrain-lvd1689m](https://huggingface.co/camenduru/dinov3-vitl16-pretrain-lvd1689m) alimenta il condizionamento proiettivo in [falco3dgen_image_to_3d.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py) e [falco3dgen_mv_image_to_3d.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_mv_image_to_3d.py).
- **Impatto Uso Personale Locale**: **Non bloccante** per sperimentazione e produzione personale locale non commerciale.
- **Impatto Uso Commerciale**: **Bloccante**; qualsiasi monetizzazione o distribuzione commerciale richiede la sostituzione del backbone (es. DINOv2 Apache 2.0 o OpenCLIP MIT) e riallineamento del condizionamento.

### B. RMBG-2.0 (Bria AI — CC-BY-NC 4.0)
Il modello `RMBG-2.0` è distribuito sotto `Creative Commons Attribution-NonCommercial 4.0 International (CC-BY-NC 4.0)`.
- **Impatto Uso Personale Locale**: **Non bloccante** in ambito strettamente personale non commerciale.
- **Impatto Uso Commerciale**: **Bloccante** senza contratto enterprise Bria AI. L'alternativa permissiva pronta all'uso è `BiRefNet` (licenza MIT) già supportata dal modulo [BiRefNet.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/rembg/BiRefNet.py).

### C. Asset BVH (`assets/mocap/`), CMU Graphics Lab & Compatibilità Mixamo
- Le 8 clip attualmente incluse nel repository (`idle.bvh`, `walk.bvh`, `run.bvh`, `jump.bvh`, `crouch.bvh`, `combat.bvh`, `wave.bvh`, `spin.bvh`) sono **clip sintetiche procedurali** generate analiticamente da `_eval_canonical_bvh_pose()` in [mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py) sotto **CC0-1.0** ([index.json](file:///c:/Users/Utente/Downloads/Falco3DGen/assets/mocap/index.json#L15-L34)) e **non** costituiscono registrazioni mocap reali CMU.
- **CMU Graphics Lab Motion Capture Database** (`mocap.cs.cmu.edu`, finanziato da `NSF EIA-0196217`): uso gratuito in ricerca e inclusione libera in prodotti commerciali (videogiochi/software), ma **è vietata la rivendita diretta dei dati di movimento, anche in forma convertita (`BVH`/`FBX`)**, e va inclusa la relativa citazione in caso di utilizzo effettivo.
- **Nessun asset Adobe Mixamo** è incluso nel repository: [mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py) fornisce solo una mappa di alias automatica (`mixamorig:*`) qualora l'utente fornisca localmente proprie clip `.bvh`/`.fbx` tramite `custom_clip_path`.

### D. Analisi GPL di Blender (`bpy` e sottoprocesso)
- L'eseguibile Blender (`4.0.2` nel container) e le API interne `bpy` sono licenziati sotto GNU GPL v2+.
- Falco3DGen invoca Blender come processo CLI separato da [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py#L390-L465):
  `blender --background --python falco3dgen/utils/blender_rig_pipeline.py -- <args>`
- Secondo le linee guida FSF, l'invocazione tramite `subprocess.run` con scambio file su disco mantiene `app.py` e il resto del backend separati dal copyleft GPL.
- Lo script [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py), importando direttamente `bpy`, ricade sotto licenza GPL v2+ solo in caso di ridistribuzione a terzi del software.

---

## 3. Zone d'Ombra e Requisiti di Attribuzione

1. **Dataset di Addestramento di Pixal3D (Objaverse / Cap3D)**:
   - I modelli generativi 3D DiT (`TencentARC/Pixal3D`) sono addestrati su grandi dataset 3D derivati da Objaverse (licenze miste `CC-BY 4.0`, `CC-BY-NC`, `CC0`); per uso personale locale non emergono blocchi operativi, ma rimane un punto da valutare legalmente prima di eventuali rilasci commerciali.
2. **Requisiti di Attribuzione**:
   - In caso di ridistribuzione, includere gli avvisi di licenza e crediti per:
     - Tencent ARC (`TencentARC/Pixal3D` / Trellis)
     - Sudo AI (`sudo-ai/zero123plus-v1.2`, Apache 2.0)
     - Microsoft Research (`MoGe-2`, Apache 2.0)
     - NVIDIA Corporation (`nvdiffrast`, `nvdiffrec`) e SHI-Labs (`NATTEN`)
     - Falco3DGen Synthetic Procedural BVH (`assets/mocap/`, CC0-1.0)
     - Eventuali clip CMU Graphics Lab MoCap (se integrate: citazione `NSF EIA-0196217`)
     - Trimesh Community (`Trimesh`, MIT)
