# 04. Pipeline di Generazione 3D e Rigging
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## Panoramica della Pipeline
La pipeline converte immagini singole (o generate via prompt testuale) in modelli 3D poligonali completi di texture PBR e scheletro di animazione. L'esecuzione è governata dalla classe `Pixal3DImageTo3DPipeline` (`pixal3d/pipelines/pixal3d_image_to_3d.py`) orchestrata tramite endpoint REST esposti in `app.py`.

---

## Analisi Dettagliata Stage-by-Stage

### Stage 1: Input & Preprocessing (Rimozione Sfondo e Alpha Matting)
- **Implementazione**: `preprocess(image)` in [app.py:609](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L609) che invoca `pipeline.preprocess_image()` in [pixal3d/pipelines/pixal3d_image_to_3d.py:143](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/pixal3d_image_to_3d.py#L143).
- **Modello Utilizzato**: `RMBG-2.0` (o `BiRefNet` come fallback).
- **Formato Input**: Immagine arbitraria (PNG, JPG, WEBP) o file caricato via multipart HTTP.
- **Formato Output**: Immagine RGBA a 1024x1024 con sfondo trasparente pulito (`preprocessed_<timestamp>.png` in `/app/tmp`).
- **Tempo Tipico**: 1.2s – 2.5s (in modalità `--low_vram`, il modello viene spostato su GPU e riscaricato su CPU).
- **Punto di Fallimento**: Immagini a basso contrasto, sfondi complessi con colori simili al soggetto o immagini con soggetti multipli (RMBG isola solo l'oggetto centrale o fonde contorni sottili come antenne o spade).

---

### Stage 2: Stima Camera ed Estrinseci (MoGe-2)
- **Implementazione**: `get_camera_params_wild_moge()` in [app.py:254](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L254).
- **Modello Utilizzato**: `Ruicheng/moge-2-vitl` (1.3 GB).
- **Formato Input**: Immagine RGBA pre-processata.
- **Formato Output**: Dizionario con parametri ottici: `camera_angle_x` (FOV orizzontale in radianti), `distance` (distanza della camera dal centroide), `mesh_scale` (fattore di scala metrica).
- **Tempo Tipico**: 2.0s – 3.2s.
- **Punto di Fallimento**: 
  - **Inversione Assi / Viste Insolite**: MoGe-2 stima la camera assumendo una prospettiva standard frontale. Su soggetti visti di tre quarti o dall'alto, la stima della distanza può collassare a valori limite ($\text{dist} < 1.0$), producendo schiacciamento prospettico sul volume 3D.
  - Se l'utente imposta il FOV manuale via UI (`#fov-auto` disattivato), MoGe viene bypassato parzialmente ma il bounding box può risultare eccentrico.

---

### Stage 3: Sparse Structure Generation (Sparse DiT Flow)
- **Implementazione**: `sample_sparse_structure()` in [pixal3d/pipelines/pixal3d_image_to_3d.py:309](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/pixal3d_image_to_3d.py#L309).
- **Modello Utilizzato**: `ss_flow_img_dit_1_3B_64_bf16` con condizionamento DINOv3 ViT-L/16.
- **Parametri**: `ss_sampling_steps` (default 12), `ss_guidance_strength` (default 7.5).
- **Formato Input**: Token visivi DINOv3 e parametri camera intrinseci/estrinseci.
- **Formato Output**: Coordinate sparse di occupazione volumetrica $\text{coords} \in \mathbb{R}^{N \times 3}$ su griglia discreta $64^3$.
- **Tempo Tipico**: 3.5s – 5.0s.
- **Punto di Fallimento**: Se `ss_guidance_strength` è troppo alto (> 8.5) o i campionamenti sono inferiori a 8, la struttura sparsa genera "isole fantasma" o buchi nella geometria interna.

---

### Stage 4: Structured Latent / Shape Generation (Shape SLAT Cascade)
- **Implementazione**: `sample_shape_slat_cascade()` in [pixal3d/pipelines/pixal3d_image_to_3d.py:398](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/pixal3d_image_to_3d.py#L398).
- **Modello Utilizzato**: Cascata a due stadi: `slat_flow_img2shape_dit_1_3B_512_bf16` seguito da `slat_flow_img2shape_dit_1_3B_1024_bf16`.
- **Parametri**: `shape_slat_sampling_steps` (default 12), `shape_slat_guidance_strength` (default 7.5), `resolution` (512 o 1024).
- **Formato Input**: Coordinate di occupazione sparsa dello Stage 3 e feature visive condizionate.
- **Formato Output**: Tensore sparso latente continuo di geometria strutturata `slat_features`.
- **Tempo Tipico**: 14.0s – 22.0s (lo stage più costoso per calcolo e VRAM).
- **Punto di Fallimento**: Picco di allocazione memoria GPU (fino a 13.8 GB). Se il container esegue concorrenza o la risoluzione è forzata a 1024 con texture contemporanea, si rischia CUDA OOM.

---

### Stage 5: Texture Generation (Texture SLAT DiT Flow)
- **Implementazione**: `sample_tex_slat()` in [pixal3d/pipelines/pixal3d_image_to_3d.py:518](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/pixal3d_image_to_3d.py#L518).
- **Modello Utilizzato**: `slat_flow_imgshape2tex_dit_1_3B_1024_bf16`.
- **Parametri**: `tex_slat_sampling_steps` (default 12).
- **Formato Input**: Immagine RGBA originale, geometria latente estratta allo Stage 4, coordinate spaziali sparse.
- **Formato Output**: Tensore continuo dei canali colore/albedo `tex_features`.
- **Tempo Tipico**: 10.0s – 16.0s.
- **Punto di Fallimento**: Parti non visibili nell'immagine 2D di input (il retro del modello) vengono allucinate per simmetria statistica. In soggetti con texture asimmetriche, il retro può presentare cuciture sfocate o duplicazioni di loghi/occhi.

---

### Stage 6: Decodifica Volumetrica ed Estrazione Mesh Poligonale
- **Implementazione**: `decode_latent()` in [pixal3d/pipelines/pixal3d_image_to_3d.py:583](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/pixal3d_image_to_3d.py#L583) e `extract_glb_api()` in [app.py:978](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L978).
- **Algoritmo**: `shape_dec_next_dc_f16c32_fp16` con Marching Cubes differenziabile / FlexiCubes, seguito da decimazione poligonale Trimesh e baking della texture atlas.
- **Parametri UI**: `decimation_target` (da 100k a 1M facce, default 1M), `texture_size` (1024 o 2048).
- **Formato Input**: `slat_features` + `tex_features`.
- **Formato Output**: File binario glTF 2.0 compatto (`.glb`) con texture embedded salvato in `/app/tmp/<session>.glb`.
- **Tempo Tipico**: 4.0s – 8.0s.
- **Punto di Fallimento**:
  - Topologie non-manifold o vertici isolati prodotti da FlexiCubes su geometrie sottilissime.
  - La decimazione con `trimesh.simplify_quadratic_decimation` può collassare dita o accessori se il target è impostato troppo basso (< 150k).

---

### Stage 7: Category Routing, Pose-Aware Rigging & Universal Export
- **Implementazione**: `api_rig_animate_export()` in [app.py:644](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L644) e `run_rig_and_animate()` in [pixal3d/utils/rig_and_animate.py:43](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/rig_and_animate.py#L43).
- **Rami Operativi Verificati (Auto-Detect AI Morphology)**:
  1. **Ramo Umanoide Canonico/Dinamico (Pose-Aware Fitting)**:
     - `RiggingEngineV2` (`pixal3d/rigging/engine.py`) esegue l'estrazione volumetrica del curve-skeleton, stima i 19 giunti anatomici sub-voxel e applica il clamping SDF difensivo.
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
