# 01. Sintesi Esecutiva dello Stato di Falco3DGen
**Data Snapshot**: 26 Novembre 2026 | **Branch**: main

---

## 1. Cos'è il Prodotto
Falco3DGen è una pipeline locale e applicazione web di intelligenza artificiale generativa pensata per **uso personale locale AAA** nella creazione di asset 3D PBR pronti per **Unity 6 (`6000.5.4f1` URP)** e **Blender** (container headless Blender 4.0.2; verifiche PBR/render esterne su host Windows con Blender 5.2.3 LTS). Il package Python applicativo risiede direttamente in `falco3dgen/` (con alias di dispatch `Pixal3DImageTo3DPipeline` / `Pixal3DMVImageTo3DPipeline` in [falco3dgen/pipelines/\_\_init\_\_.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/__init__.py) per i `pipeline.json` di HuggingFace). Basato su Rectified Flow Transformers (`TencentARC/Pixal3D`) con condizionamento visivo multi-risoluzione DINOv3 + `NAF 1024 bf16` e stima camera/profondità MoGe-2, il sistema gira nel container Docker `falco3d-pipeline` ottimizzato per GPU NVIDIA Blackwell (`sm_120`, RTX 5070 Ti 16 GB) ed espone una Web UI italiana glassmorphic con viewport `<model-viewer>` e Skeleton Studio interattivo.

## 2. Cosa Funziona End-to-End Oggi (Verificato)
1. **Container, Concorrenza GPU & Garbage Collection Storage**:
   - Container `falco3d-pipeline` (Ubuntu 24.04, PyTorch `2.11.0+cu130`, wheel `sm_120`, Blender `4.0.2` headless, volume Docker `falco3d_fastcache` montato su `/var/cache/falco3dgen_fast`).
   - Serializzazione sicura dei job GPU tramite `GpuExecutionGate(max_concurrent=1)` in [gpu_semaphore.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/gpu_semaphore.py) con telemetria coda non bloccante.
   - Pulizia automatica dello storage temporaneo tramite [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py): TTL 30 minuti (`1800s`), quota LRU `1024 MB` su `/app/tmp`, rimozione immediata delle `work_dir` `rig_*`/`rebake_*` al termine del job e sweep di `/tmp/gradio`.
2. **Text-to-Image Locale**: Endpoint `/api/text_to_image` genera immagini 2D tramite [text_to_image.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/text_to_image.py) con anteprima diretta in UI.
3. **Generazione Mesh 3D AAA (Single-View & Multi-Vista 4 Angoli)**:
   - Modalità Single-View ([falco3dgen_image_to_3d.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_image_to_3d.py)) e Multi-Vista reale a 4 angoli ([falco3dgen_mv_image_to_3d.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/pipelines/falco3dgen_mv_image_to_3d.py)) basata sui **4 denoiser ufficiali `*_mv`** caricati da `pipeline_mv.json`, con condivisione a 0 MB extra idle VRAM dei 3 decoder VAE e dei backbone DINOv3/NAF.
   - Preset qualitativo AAA di default: risoluzione `1536`, solver `euler_aaa` (18 step) e upsampler `NAF 1024 bf16` automatico su GPU $\ge 12\text{ GB}$ VRAM.
   - Sintesi automatica multi-vista 360° da singola immagine (Beta) tramite `Zero123++ v1.2` in [multiview_synthesizer.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/multiview_synthesizer.py).
4. **Baking PBR 4K Lossless & Export Organizzato Unity/Blender**:
   - Baker CUDA dedicato `to_glb_aaa` in [aaa_pbr_baker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/aaa_pbr_baker.py): texture **4K PNG lossless**, Tangent-Space Normal Map OpenGL High-Poly $\to$ Low-Poly (CuMesh BVH + `nvdiffrast`), Cavity + DoG Ambient Occlusion e UV island seam dilation rapida.
   - Output strutturato esclusivamente in `exports/<nome>/unity/` (FBX + PBR PNG 4K + manifest) e `exports/<nome>/blender/` (BLEND + GLB + texture), collaudato esternamente in **Blender 5.2.3 LTS** e **Unity 6 (`6000.5.4f1` URP)**.
5. **Auto-Rigging Universale v2 Completo (Fasi A–E)**:
   - Classificazione 3 rami ([riggability_checker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/riggability_checker.py)), orientamento frontale canonico `-Y` verificato e stima sub-voxel dei giunti ([joint_estimator.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py)).
   - Grafi scheletrici universali ([skeleton_graph.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_graph.py)) con **6 template morfologici** (`humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) + `prop` e `mechanical_prop` ([skeleton_templates.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/skeleton_templates.py)).
   - **Skinning geodetico/difensivo v2** in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py), eliminando il cross-bleeding del vecchio heat weighting.
   - **Fase D (Mocap Multi-Track)**: 8 clip BVH canoniche (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`) in `assets/mocap/` con retargeting via [mocap_retargeter.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/mocap_retargeter.py).
   - **Fase E (Mani, Volto & Blendshapes)**: modulo non-distruttivo [hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py) che aggiunge 30 ossa dita Mecanim + `Jaw`, `LeftEye`, `RightEye` (52 ossa totali) e 5 blendshapes facciali (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`).
6. **Web UI Italiana & Skeleton Studio Interattivo**: Modifica interattiva dei giunti 3D, selezione template/clip e verifica E2E automatizzata su Chrome (`PHASE_E_CHROME_E2E_OK`).

## 3. Cosa NON Funziona Oggi / Limiti Residui
Skinning geodetico v2, orientamento canonico `-Y`, multi-vista 4 angoli, PBR 4K Unity/Blender, Fase D/E e GC `/app/tmp` sono **tutti funzionanti oggi**. Restano i seguenti limiti residui noti:
1. **Sintesi Auto-MV Zero123++ v1.2 (Beta)**: Le tile 320×320 sintetizzate da singola immagine possono introdurre lievi divergenze di dettaglio o palette rispetto a 4 viste fotografiche/render reali.
2. **Pose Dinamiche Estreme / Arti Fusi**: Su personaggi con braccia fortemente incrociate o incollate al busto, la normalizzazione verso A/T-pose può richiedere un aggiustamento manuale dei marker nello Skeleton Studio prima del bake finale.
3. **Creature Non-Umanoidi Atipiche**: Il rigging non-umanoide si affida ai 6 template morfologici + curve skeleton geometrico (nessun modello neurale di rigging esterno come UniRig); morfologie molto asimmetriche beneficiano dell'editing manuale nello Skeleton Studio.
4. **Ricalibrazione `test_metamorphic.py`**: Alcune soglie storiche della suite metamorfica richiedono aggiornamento rispetto alle nuove stime v2 (mentre 29 unit test core, 10 unit test GC e la suite E2E Chrome Fase E risultano verdi).
5. **Modalità 100% Air-Gapped / Offline**: I checkpoint AI risiedono in `./hf_cache`, ma il primo bootstrap dei pesi e alcune risorse CDN della UI richiedono accesso di rete finché non si definisce la policy offline (Q10).

## 4. Rischi Primari (Contesto Uso Personale Locale AAA)
1. **Dipendenza da Wheel Precompilate Blackwell (`sm_120`)**: I binari `cumesh`, `flex_gemm`, `nvdiffrast`, `nvdiffrec_render`, `o_voxel` e `NATTEN` nel [Dockerfile](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile) vengono scaricati da release GitHub esterne; una loro rimozione impedirebbe un rebuild da zero senza backup locale dei `.whl`.
2. **Vincoli di Licenza in Caso di Futuro Uso Commerciale**: `DINOv3` (Meta Non-Commercial) e `RMBG-2.0` (CC-BY-NC 4.0) **non sono bloccanti per l'uso personale locale**, ma impedirebbero qualsiasi futura distribuzione commerciale o SaaS senza sostituzione (es. DINOv2 Apache 2.0 + BiRefNet MIT).
3. **Margine VRAM Stretto su RTX 5070 Ti (16 GB)**: La modalità `1536` + `NAF 1024 bf16` e la sintesi Zero123++ portano il picco tra 11.5 e 14.5 GB; `LOW_VRAM=1` e `GpuExecutionGate(max_concurrent=1)` prevengono OOM interni, ma processi pesanti aperti in parallelo sull'host (es. Unity + Blender aperti durante la generazione) possono ridurre il margine disponibile.
4. **Overhead Sottoprocesso Blender 4.0.2 Headless**: Ogni operazione di rigging/re-bake avvia un processo CLI Blender (3–8s di overhead); la pulizia delle `work_dir` è ora immediata, ma un crash di Blender in fase di skinning resta un punto da monitorare.
5. **Dipendenza da Risorse Esterne al Primo Avvio / UI CDN**: In assenza di connettività Internet completa, il caricamento di CDN frontend (`<model-viewer>`) o di pesi non ancora presenti in `hf_cache` può fallire.
6. **Qualità Sintesi Auto-MV Beta**: L'uso di Zero123++ v1.2 su concept art fortemente stilizzate può degradare la nitidezza del retro rispetto al workflow multi-vista nativo a 4 immagini reali.
7. **Drift Test Metamorfici**: Mantenere soglie non ricalibrate in `tests/test_metamorphic.py` riduce il valore del segnale di regressione automatica sul rigger umanoide.

## 5. Stato delle Decisioni (Domande Aperte)
Delle 10 domande architetturali originarie tracciate in [13-DOMANDE-APERTE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/13-DOMANDE-APERTE.md), **9 su 10 (Q1–Q9) sono ormai decise e implementate su `main`**:
- **Target, Hardware & Qualità (Q1, Q6, Q7)**: Uso personale locale AAA per **Unity 6 URP + Blender**, hardware target 16 GB VRAM (`RTX 5070 Ti`), profilo qualità `1536` + `euler_aaa` (18 step) + `NAF 1024 bf16` + PBR 4K lossless.
- **Distribuzione & Licenze NC (Q2)**: Uso personale locale confermato (le licenze NC di DINOv3/RMBG-2.0 non sono bloccanti nel perimetro personale locale, ma restano vincolanti per un futuro uso commerciale).
- **Rigging, Fase E, Template & Assi (Q3, Q4, Q5, Q8)**: Avatar Unity Humanoid completo vs Generic (Q3), 30 ossa dita + Jaw/Occhi + 5 blendshapes Fase E (Q4), UniRig escluso a favore dei 6 template morfologici + `prop`/`mechanical_prop` e Skeleton Studio interattivo (Q5), orientamento canonico `-Y` (Q8).
- **Policy Storage & GC `/app/tmp` (Q9)**: Pulizia automatica via [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py) (TTL 30m, quota LRU 1024 MB, rimozione immediata `rig_*`/`rebake_*`) e destinazione esclusiva degli export in `exports/<nome>/{unity,blender}/`.

Resta **una sola domanda aperta**:
- **Q10 (Modalità 100% Offline / Air-Gapped vs Cache Locale + CDN UI)**: decidere se congelare anche le dipendenze frontend (`<model-viewer>`, font) e archiviare localmente le wheel `sm_120` per un funzionamento completamente air-gapped, oppure mantenere l'assetto corrente (cache HuggingFace locale + CDN UI ammesse).
