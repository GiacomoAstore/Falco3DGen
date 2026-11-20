# 10. Quadro Legale, Licenze e Dipendenze
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Tabella delle Licenze di Componenti Software e Modelli AI

La tabella sottostante elenca tutti i componenti software, le librerie core e i modelli neurali impiegati nel sistema Falco3DGen, con l'indicazione della compatibilità con l'utilizzo commerciale in prodotti software o servizi SaaS:

| Componente / Modello | Licenza Dichiarata | Repository / Sorgente Ufficiale | Uso Commerciale | Obblighi e Restrizioni Principali |
| :--- | :--- | :--- | :--- | :--- |
| **Falco3DGen / Trellis Core** | Apache 2.0 / MIT (Codice) | [TencentARC/Falco3DGen](https://huggingface.co/TencentARC/Falco3DGen) | **DUBBIO** | Codice open source permissivo; i pesi sono addestrati su dataset misti (es. Objaverse) con licenze varie (CC-BY). |
| **DINOv3 ViT-L/16** | **Meta Non-Commercial / Research** | [camenduru/dinov3-vitl16](https://huggingface.co/camenduru/dinov3-vitl16-pretrain-lvd1689m) | **NO (SOLO RICERCA)** | **BLOCCANTE**: Meta vieta esplicitamente l'uso commerciale, la rivendita o l'integrazione a fini di lucro senza licenza commerciale diretta. |
| **RMBG-2.0** | **Creative Commons CC-BY-NC 4.0** | [briaai/RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0) | **NO (SOLO RICERCA)** | **BLOCCANTE**: Bria AI vieta l'uso commerciale senza acquisto di licenza enterprise commerciale a pagamento. |
| **MoGe-2 ViT-L** | Apache 2.0 | [Ruicheng/moge-2-vitl](https://huggingface.co/Ruicheng/moge-2-vitl) | **SÌ** | Licenza permissiva; richiede conservazione del copyright e avviso di licenza. |
| **BiRefNet** | MIT | [ZhengPeng7/BiRefNet](https://github.com/ZhengPeng7/BiRefNet) | **SÌ** | Licenza permissiva; utilizzabile commercialmente come alternativa a RMBG. |
| **Blender 4.0.2** | **GNU GPL v2 / v3** | [Blender Foundation](https://www.blender.org) | **CONDIZIONATO** | Software copyleft. L'invocazione via CLI è ammessa; gli script che importano `bpy` ricadono sotto GPL. |
| **PyTorch 2.11 / torchvision** | Modified BSD | [pytorch.org](https://pytorch.org) | **SÌ** | Permissivo; obbligo di preservazione copyright. |
| **Trimesh** | MIT | [github.com/mikedh/trimesh](https://github.com/mikedh/trimesh) | **SÌ** | Permissivo. |
| **SciPy / NumPy** | BSD 3-Clause | [scipy.org](https://scipy.org) | **SÌ** | Permissivo. |
| **FastAPI / Starlette** | MIT | [tiangolo/fastapi](https://github.com/tiangolo/fastapi) | **SÌ** | Permissivo. |
| **Gradio** | Apache 2.0 | [gradio-app/gradio](https://github.com/gradio-app/gradio) | **SÌ** | Permissivo. |
| **NATTEN / nvdiffrast** | BSD 3-Clause / Nvidia Proprietary | [NVIDIA / SHI-Labs](https://github.com/NVlabs/nvdiffrast) | **SÌ (con attribuzione)** | Obbligo di attribuzione NVIDIA. |
| **UniRig (Valutato in ADR-02)**| Apache 2.0 (codice) / Non-comm (pesi) | [VAST-AI/UniRig](https://github.com/VAST-AI-Research/UniRig) | **DUBBIO** | Il codice è Apache 2.0 ma i checkpoint ufficiali sono soggetti a restrizioni del dataset di addestramento. |
| **SMPL / SMPL-X (Scartato)** | **Proprietaria Max Planck Institute** | [smpl-x.is.tue.mpg.de](https://smpl-x.is.tue.mpg.de) | **NO (VIETATO)** | Esclusivamente no-profit / accademico. Licenze commerciali a costi proibitivi (> $10k-$50k/anno). |

---

## 2. Analisi di Rischio Legale e Commerciale

### A. Rischio Critico #1: DINOv3 (Meta Non-Commercial License)
Il visual feature extractor [camenduru/dinov3-vitl16-pretrain-lvd1689m](https://huggingface.co/camenduru/dinov3-vitl16-pretrain-lvd1689m) è una colonna portante della pipeline di condizionamento (`Falco3DGen/pipelines/Falco3DGen_image_to_3d.py:180`). Il modello pre-addestrato originale da Meta AI è concesso unicamente per scopi di ricerca accademica non commerciale.
- **Impatto**: Qualsiasi monetizzazione diretta (abbonamento, licenza software a pagamento o servizio API) basata su DINOv3 espone il titolare a violazione di proprietà intellettuale.
- **Alternative Permissive**: Sostituzione con DINOv2 standard (licenza Apache 2.0) o OpenCLIP ViT-L/14 (MIT).

### B. Rischio Critico #2: RMBG-2.0 (Bria AI)
Il modello di rimozione sfondo `RMBG-2.0` è distribuito da Bria AI con licenza `Creative Commons Attribution-NonCommercial 4.0 International (CC-BY-NC 4.0)`.
- **Impatto**: È vietato l'uso in ambienti di produzione commerciali o per generare asset destinati alla vendita commerciale senza stipulare un contratto enterprise con Bria AI.
- **Alternative Permissive**: Utilizzo esclusivo di `BiRefNet` (licenza MIT) o `DIS` (MIT).

### C. Analisi GPL di Blender (`bpy` e sottoprocesso)
- L'eseguibile di Blender e le sue API interne (`bpy`) sono licenziate sotto GNU GPL v2+.
- Nel backend di Falco3DGen, Blender viene invocato come processo separato e isolato da linea di comando:
  `blender --background --python Falco3DGen/utils/blender_rig_pipeline.py -- <args>`
- Secondo le linee guida della Free Software Foundation (FSF), l'invocazione di uno strumento CLI tramite meccanismi standard del sistema operativo (`subprocess.run`) con passaggio di file su disco non rende l'intero applicativo host (`app.py`, FastAPI) un'opera derivata soggetta a copyleft GPL.
- **Tuttavia**, lo script `Falco3DGen/utils/blender_rig_pipeline.py` che viene eseguito *dentro* il runtime di Blender e che importa direttamente `import bpy` è legalmente soggetto alla licenza GPL v2+. Se il codice dell'applicazione viene distribuito a terzi (on-premise), quello specifico script deve essere distribuito con licenza compatibile GPL. Se il software viene erogato come SaaS (remoto via cloud), l'obbligo di ridistribuzione non sussiste (GPLv2 non include la clausola di rete dell'AGPL).

---

## 3. Zone d'Ombra e Requisiti di Attribuzione

1. **Dataset di Addestramento di Falco3DGen (Objaverse / Cap3D)**:
   - I modelli generativi 3D DiT sono stati addestrati su insiemi massivi di mesh 3D derivati da Objaverse, che include modelli 3D con licenze miste (`CC-BY 4.0`, `CC-BY-NC`, `CC0`). Esiste una zona d'ombra giurisprudenziale sul copyright dei pesi addestrati su contenuti con licenza attribuzione o non-commerciale.
2. **Requisiti di Attribuzione Obbligatori**:
   - Qualsiasi rilascio del software deve includere i file di licenza e i crediti per:
     - Microsoft Research (MoGe-2)
     - NVIDIA Corporation (nvdiffrast, nvdiffrec)
     - Tencent ARC (Falco3DGen / Trellis)
     - Mikedh / Trimesh Community (Trimesh)

