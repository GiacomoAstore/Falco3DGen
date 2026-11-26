# 11. Limiti Noti, Debito Tecnico e Rischi di Sistema
**Data Snapshot**: 19 Novembre 2026 | **Branch**: `main`

---

## 1. Catalogo Sistematico dei Bug Noti e Stato di Risoluzione

### Bug 1: Inversione dell'Asse Frontale (+Y vs -Y)
- **Stato**: **RISOLTO (Fase 2 / `ADR-002`)** — Rilevamento geometrico puro (`detect_facing_direction_vertices`) e normalizzazione globale a `-Y` forward in `import_and_prepare_mesh` e `skeleton_templates.py`.

### Bug 2: Cross-Bleeding dei Pesi, Vertici Non Pesati e Strappi su UV Seam
- **Stato**: **RISOLTO (Fasi 2 & 4)** — Sostituito il fallback euclideo con `assign_defensive_geodesic_weights` agnostico ai nomi delle ossa, saldatura preventiva dei vertici coincidenti (`weld_inv`), barriere mediali/bilaterali e copertura garantita del `100%` dei vertici (`weighted_verts < len(verts)` in `skin_mesh_to_armature`).

### Bug 3: Accumulo Incontrollato di Cache su Disco, Export/Clip Residui e Repository Appesantito
- **Stato**: **RISOLTO (Aggiornato 19 Novembre 2026)** tramite `purge_system_cache()` in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py) (scope `"all"` per `tmp/`, `exports/`, clip runtime `.bvh`/`index.json` in `assets/mocap/` e VRAM GPU), pulsanti UI `#btn-clear-cache` (*Pulisci File*) e `#btn-clean-gallery` (*Pulisci Tutti i File*), endpoint `GET /api/samples` zero-404 e rimozione da Git (`.gitignore`) di tutti i PNG demo, screenshot, artefatti di test e clip `.bvh` autorigeneranti (nel repository restano tracciati esclusivamente codice, configurazioni, documenti e i 3 HDRI `.exr` richiesti a runtime).

### Bug 4: Roll L/R Asimmetrici e Gomiti A-Pose in Retargeting
- **Stato**: **RISOLTO (Fasi 2 & 3)** — Roll deterministico specchiato in `_compute_stable_roll_target`, trasferimento rest-pose compensato in `mocap_retargeter.py` e propagazione gerarchica degli angoli relativi di gomito e polso.

### Bug 5: OOM VRAM in `1536_cascade` & Collisione Chiave Cache DINOv3 (`id()`)
- **Stato**: **RISOLTO (19 Novembre 2026)** — Proiezione sparsa diretta sulle sole coordinate attive (`sparse_coords` in `ProjGrid`/`ProjGridMV`/`DinoV3ProjFeatureExtractor` — calo picco da ~14.5 GB a ~0.4 GB), cache `_LAST_DINO_EXTRACTION` indicizzata via `hashlib.blake2b` dei byte immagine con pulizia garantita nel blocco `finally:` di `run()` e auto-matting preventivo (`_needs_background_matting`) su immagini non scontornate.

### Bug 6: Perdita Qualità PBR, Shift sRGB, Perdita AO & Tangenti in `.blend` / `.fbx` / Unity 6
- **Stato**: **RISOLTO (19–26 Novembre 2026)** — `extract_glb_api(..., extension_webp=False)` per PNG lossless; `prepare_pbr_materials_for_export` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/pixal3d/utils/blender_rig_pipeline.py) esporta PNG 4096×4096 **bit-exact** tramite `img.save()` diretto su `_albedo` (`max_diff = 0.0`), estrae `Material_0_ao.png` preservandola su `.glb` (`glTF Material Output`), `.blend` (`Falco3DGen_AO_Multiply`) e `exports/<prefix>_textures/`, applica `mesh.transform(Matrix...)` per non corrompere le split normals e abilita `use_tspace=True` / `mesh_smooth_type="FACE"` su FBX ed `export_tangents=True` su GLB. Lato Unity 6 URP, `Falco3DGenAssetPostprocessor.cs` imposta `maxTextureSize=4096`, `anisoLevel=8`, `importTangents=Import` e collega `_OcclusionMap` (verificato `allPassed=true` in `6000.5.4f1`).

### Bug 7: Fallback Silenzioso a `prop` (2 ossa) su Umanoide Forzato & Mapping `HumanTrait.BoneName` in Unity 6
- **Stato**: **RISOLTO (19 Novembre 2026)** — Override esplicito `rig_type="humanoid"` ricostruisce sempre le 19 ossa Mecanim in `rig_and_animate.py` / `blender_rig_pipeline.py`; in `Falco3DGenAssetPostprocessor.cs` la mappatura usa `UnityEngine.HumanTrait.BoneName` (senza spazi) + pulizia `"(Clone)"` tramite `SerializedObject`. Verificato in Unity `6000.5.4f1` URP (`allPassed=true`, `count=3`).

### Bug 8: Dita Fuse / Manopola su Umanoidi (Paddle Hands) & Limiti del Grafting Procedurale
- **Stato**: **ANALIZZATO & DISATTIVATO DI DEFAULT (19 Novembre 2026)** — Le mesh volumetriche generate via AI (Marching Cubes a risoluzione standard) producono estremità a manopola ("paddle hands") per via della griglia di campionamento neurale. È stato sperimentato un modulo di innesto procedurale BMesh (`hand_generator.py` / `hand_grafting.py`), ma la sintesi geometrica a base di prismi e anelli estrusi risulta troppo rigida, sproporzionata e visivamente stridente rispetto al corpo organico dello sculpt neurale (generando un effetto "mano robotica a rastrello").
- **Soluzione adottata**: il flag `--refine_hands` (`#refine-hands-check`) e l'endpoint `POST /api/rig_animate_export` ([app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py)) sono allineati su **OFF (`False`) di default** su tutti e 4 i livelli (UI HTML, API FastAPI, `rig_and_animate.py`, `blender_rig_pipeline.py`), preservando la mesh nativa integra e le proporzioni originali (verificato in Fase A sia da UI Chrome che da API con chiave `refine_hands` omessa -> `hand_refinement.enabled=false`). La separazione non distruttiva delle dita tramite rig scheletrico dedicato sarà affrontata in Fase E. Aggiunta piena compatibilità con Blender 5.2.3 LTS per le slotted actions durante il mocap retargeting.

### Bug 9: Saturazione VRAM (16.00/16.30 GB) in `LOW_VRAM=0`, Cap `1024`/`NAF 512` e Protezione Concorrenza GPU
- **Stato**: **RISOLTO (26 Novembre 2026)** — `LOW_VRAM=1` safe-by-default (`--no_low_vram` opzionale) e `GpuExecutionGate(max_concurrent=1)` (`pixal3d/utils/gpu_semaphore.py`) con protezione `409 Busy` su `/api/clean_cache`. Su GPU `>= 12 GB` (RTX 5070 Ti `15.89 GB`), la UI ripristina **`1536`** di default e `_run_naf_upsample()` esegue **`NAF 1024` in `torch.bfloat16`** (~2.14 GiB invece di 4.29 GiB fp32) con offload CPU immediato (`cap 512` solo sotto `< 12 GB` o fallback OOM). Verificato end-to-end su Chrome con `02_stormtrooper_movie.jpg` a `1536` (`1.40 it/s` su texture SLat, nessun OOM) e baker 4K `to_glb_aaa`.

### Bug 10: Lentezza Caricamento Bind Mount (`14s–52s`) & OOM Linux Consecutivo (`exitCode=137`) su Container `15.16 GiB`
- **Stato**: **RISOLTO (19 Novembre 2026)** — Introdotto `FastCache` atomico pre-cast in `/var/cache/falco3dgen_fast` su volume Docker nativo Linux (`falco3d_fastcache`), portando i tempi di load a **0.4s–4.1s (`HIT`)** con identità bit-esatta (`max_diff=0.0`, preservazione `complex64` `rope_phases`). Isolata inoltre la causa dell'OOM sulle generazioni consecutive (frammentazione arena `glibc ptmalloc2` fino a `10.39 GiB` `Pss_Anon`, zero leak di tensori PyTorch) e risolta con `MALLOC_ARENA_MAX=2`, `MALLOC_MMAP_THRESHOLD_=131072`, `MALLOC_TRIM_THRESHOLD_=131072` e `_release_host_ram()` (`malloc_trim(0)`). Verificato su doppia run consecutiva in Chrome senza riavvio container (`RestartCount=0`, `RssAnon` stabile a `6.05 GiB`).

### Bug 11: Degrado Geometrico "Melted" con Campionatore `AB2` & Bug Multi-View `extra_images`
- **Stato**: **RISOLTO (19 Novembre 2026)** — L'integratore multi-step `AB2` del 2° ordine causava overshoot numerico e deriva fuori manifold sullo schedule crescente `rescale_t=5.0/3.0` (`CFG=7.5`); ripristinato `FlowEulerGuidanceIntervalSampler` come default in **`euler_aaa` (18 step)** con redirect dei preset legacy `ab2`/`ab2_fast` in `_apply_solver_mode()`. Corretto inoltre `generate_3d` in `app.py` per rispettare `extra_images` quando `views_metadata` omette `path` ed eseguita verifica E2E Multi-View su `assets/villa/` (`0` errori console).

### Bug 12: Coerenza Multi-View (Inversione Azimut 90°/270°, Pesi `pipeline_mv.json` Mancanti, Trap `Hips` alle Caviglie & Export Singola Clip)
- **Stato**: **RISOLTO (26 Novembre 2026)** — Corretta l'inversione azimut 180° Sinistra/Destra (`Left=90°`, `Right=270°` in `index.html`, `app.py`, `multiview_synthesizer.py`), caricate le 4 reti ufficiali multi-vista da `pipeline_mv.json` (`*_mv`) in `_get_or_create_mv_pipeline()` con `visibility_beta=0.0` (distribuzione uniforme di training), introdotta `normalize_multiview_rgba_views()` in singolo passaggio con rimozione righelli/speck e allineamento verticale Z tra le viste; risolti inoltre `_find_crotch_z` (banda `0.36..0.58*h`), `normalized_facing_axis="-Y"` per ossa facciali, export `all_standard` completo a 8 clip anche in procedurale/Blender `.blend`/Unity e `#viewer-anim-switcher` con `Posa Base (T-Pose)`. Verificato su Chrome E2E (`MV_ROBOT_8CLIPS_CHROME_E2E_OK`, 259k vtx, 52 ossa, 8 clip) e Unity 6 `6000.5.4f1` (`allPassed=true`, `clipCount=8`).

---

## 1b. Limiti Residui Osservati nei Test E2E & Sviluppi Futuri

0. **Ambito d'Uso di `✨ Viste 360° AI (Beta)` (`Zero123++ v1.2`)**:
   - Verificato funzionante end-to-end in Chrome (`39.33s` su RTX 5070 Ti), ma le viste laterali sintetiche (`320×320`) in fusione equa multi-vista sono indicate principalmente per soggetti su viste studio frontali piatte; su fotografie reali angolate o in forte controluce è preferibile la generazione **Singola Vista (`euler_aaa`)** o il caricamento di **4 foto reali** negli slot prospettici.

1. **Influenza di Basamenti / Drappeggi sui Giunti e sul Router `auto`**:
   - Su soggetti generati sopra un piedistallo o base solida (es. drappeggio blu sotto i piedi di Spider-Man `2536cc6f`, piedistallo Stormtrooper), il router automatico `auto` può classificare il modello come `prop` oppure accorciare la stima dei giunti gamba/bacino (`Hips` spostato verso il basso). La selezione manuale `Umanoide` (`#rig-type = humanoid`) costruisce regolarmente tutte e 19 le ossa Mecanim e supera l'importazione Unity (`avatarValid=true, avatarIsHuman=true`).
   - Sugli arti aderenti al torace nella foto di partenza (es. Spider-Man `2536cc6f`), l'animazione `walk` mostra una lieve pinzatura locale sull'avambraccio destro vicino al busto; su personaggi cartoon con scarpe grandi sporgenti (es. Homer Simpson) la modalità `auto` dello Studio può suggerire `quadruped` finché l'utente non seleziona `humanoid`.
2. **Verifica Unity Editor & Blender Studio**:
   - **VERIFICATO (19 Novembre 2026)**: validazione completata in **Unity 6 (`6000.5.4f1` URP)** (`unity_verify_report.json` — `allPassed=true`, `count=3` su statico, umanoide 19 ossa/8 clip e `Generic` non-umanoide 17 ossa/4 clip) e **Blender 5.2.3 LTS** (`tmp/blender_pbr_verify_report.json`). Vedere [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md).
3. **UniRig (Proposta Post-Fase 4 — Fuori Perimetro)**:
   - Valutabile come suggeritore opzionale su GPU per creature atipiche in coda all'editor manuale (richiede VRAM dedicata e verifica licenze).
4. **Licenze Modelli Neurali (`DINOv3` & `RMBG-2.0` — Invariati)**:
   - La pipeline neurale mantiene le licenze non commerciali originarie dei pesi di terze parti.
5. **Ollama Clip Selector (Proposta Post-Fase 3 — Fuori Perimetro)**:
   - Traduzione semantica da prompt utente a clip mocap lasciata fuori perimetro.

---

## 2. Valori Hardcoded Critici nel Codice (Storico)

| File e Riga | Valore Hardcoded | Significato / Scopo | Rischio / Impatto Tecnico |
| :--- | :--- | :--- | :--- |
| [blender_rig_pipeline.py:163-166](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/blender_rig_pipeline.py#L163) | `shoulder_x = 0.11*h .. 0.20*h`<br>`hand_z = 0.52*h`, `hand_y = 0.0` | Proporzioni fisse dell'arto superiore | Assume che la mano si trovi sempre ad altezza bacino ($0.52 H$) e a $Y=0$. Fallisce se il braccio è sollevato o proteso in avanti. |
| [blender_rig_pipeline.py:203-211](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/utils/blender_rig_pipeline.py#L203) | `Hips: 0.50*h`, `Spine: 0.56*h`<br>`Chest: 0.67*h`, `Neck: 0.77*h`, `Head: 0.82*h` | Quote Z della colonna vertebrale | Calcolate come frazioni percentuali fisse dell'altezza totale. Su personaggi nani, cartoon o con gambe corte, `Hips` viene posizionato a metà busto. |
| [Falco3DGen/rigging/config.py:18](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/rigging/config.py#L18) | `VOXEL_GRID_RESOLUTION = 44` | Dimensione griglia volumetrica EDT | Griglia fissa $44^3$. Su dettagli fini (dita, orecchie sottili) la risoluzione è insufficiente e produce collasso del curve skeleton. |
| [app.py:512-520](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L512) | `os.path.join(TMP_DIR, glb_ref)` | Risoluzione percorso file GLB | Concatenazione diretta di parametri utente senza verifica di path traversal (vedi sezione Sicurezza). |
| [index.html:59](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html#L59) | `width: 380px;` | Larghezza fissa della sidebar | Nessuna media query per schermi tablet o schermi verticali. |

---

## 3. Censimento di TODO, FIXME e HACK nel Codice

Ricerca eseguita nell'intero repository (`Select-String -Pattern 'TODO|FIXME|HACK'`):

1. **[Falco3DGen/pipelines/trellis2_image_to_3d.py:104](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/pipelines/trellis2_image_to_3d.py#L104)**:
   ```python
   # HACK: Replace dinov3 model source with camenduru mirror
   ```
   *Nota*: Dimostra che il modello DINOv3 non è ottenuto dal repository ufficiale Meta bensì da un mirror non verificato di terze parti (`camenduru/dinov3-vitl16-pretrain-lvd1689m`).
2. **[Falco3DGen/renderers/pbr_mesh_renderer.py:461](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/renderers/pbr_mesh_renderer.py#L461)**:
   ```python
   #TODO
   ```
   *Nota*: Commento TODO vuoto lasciato nella logica di rendering PBR del rasterizzatore differenziabile.
3. **[Falco3DGen/trainers/basic.py:451](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/trainers/basic.py#L451)** e **[riga 469](file:///c:/Users/Utente/Downloads/Falco3DGen/Falco3DGen/trainers/basic.py#L469)**:
   ```python
   # cross_attn.xxx -> cross_attn.cross_attn_block.xxx (for ProjectAttention wrapper)
   # Try remapping: cross_attn.xxx -> cross_attn.cross_attn_block.xxx
   ```
   *Nota*: Remapping dei nomi dei layer di attenzione per caricare pesi di checkpoint eterogenei.

---

## 4. Fragilità Infrastrutturali, Rischi Hardware e Sicurezza

### A. Dipendenza Fragile su Blackwell (`sm_120`)
- L'ambiente Docker installa wheel precompilati da release GitHub non ufficiali (`https://github.com/LDYang694/Storages/releases/...` in `Dockerfile:38-46`).
- Se tali URL diventano irraggiungibili o la release viene cancellata su GitHub, la build del container Docker fallirà irreparabilmente, poiché i pacchetti non esistono su PyPI né nei repository standard NVIDIA.

### B. Saturazione dello Storage Temporaneo (`/app/tmp`)
- Ogni generazione produce file multipli: immagini matted (`preprocessed_*.png`), file JSON di progress, mesh intermedie e render GLB.
- Non esiste alcun meccanismo di garbage collection, pulizia temporizzata o limite di quota su disco. La cartella `/app/tmp` cresce indefinitamente fino all'esaurimento dello spazio disco dell'host.

### C. Rischi di Sicurezza (Path Traversal ed Egress Rete)
- **Path Traversal**: Negli endpoint `/api/rig_animate_export` ([app.py:554](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L554)), il parametro `glb_path` o `image_path` viene passato direttamente a `os.path.join(TMP_DIR, glb_path)`. Un attaccante potrebbe passare stringhe relative (`../../etc/...`) per manipolare o leggere file arbitrari nel container.
- **Esecuzione come Root**: Il container Docker esegue tutti i processi (incluso il server web accessibile dall'esterno) come utente `root` (`UID 0`), privo di un utente dedicato non privilegiato.
- **Egress Rete Silenzioso**: Il server esegue chiamate esterne verso l'hub di HuggingFace per verificare e aggiornare i metadati dei modelli se la cache locale non è rigidamente bloccata in modalità offline (`HF_HUB_OFFLINE=1`).

