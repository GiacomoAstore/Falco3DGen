# 11. Limiti Noti, Debito Tecnico e Rischi di Sistema
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Catalogo Sistematico dei Bug Noti e Stato di Risoluzione

### Bug 17: Doppia Rotazione Canonica GLB in Anteprima
- **Stato**: **RISOLTO (28 Novembre 2026)** — La commit `25dabe53a4b1fb7464dfcb8d097f8ab160b08480` aveva aggiunto a `_extract_glb_impl()` una normalizzazione canonica completa (yaw/pitch/roll/filo a piombo) sul GLB estratto. Lo stesso GLB veniva poi nuovamente normalizzato dal rigging Blender, creando una doppia trasformazione e potenziali inversioni/ribaltamenti nel preview.
- **Soluzione**: rimossa la normalizzazione canonica dal percorso statico GLB in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py); il preview conserva la trasformazione d'asse già prevista per il formato estratto, mentre yaw/pitch/roll restano applicati una volta nella pipeline Blender con sincronizzazione `mesh_matrix`.
- **Verifica**: estrazione GLB completata via Web UI su `http://localhost:7860` con badge `AI Ready | Blender Ready`, preview 3D statico interattivo e pulsante `Scarica GLB Statico` disponibile; suite G2a-2/G2a-3: `17 PASS`, `1 skipped` (fixture GLB non presente).
### Bug 18: Modello Statico Capovolto/Angolo 45°
- **Stato**: **RISOLTO (28 Novembre 2026)** — La matrice d'asse del GLB poteva negare l'altezza verticale e gli export statici ereditavano pitch/yaw/roll del rigger.
- **Soluzione**: matrice d'asse corretta in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py) e `normalize_posture=False` per `rig_type="none"` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py).
- **Verifica finale**: Web UI `AI Ready | Blender Ready`, estrazione ed export statico completati; `orientation_final_v1.blend` renderizzato in Blender 5.2.3 con testa in alto, piedi a terra, height Z `1.5 m`, yaw/pitch/roll statici `0.0`.

### Bug 1: Inversione dell'Asse Frontale (+Y vs -Y)
- **Stato**: **RISOLTO (Fase 2 / `ADR-002`)** — Rilevamento geometrico puro (`detect_facing_direction_vertices`) e normalizzazione globale a `-Y` forward in `import_and_prepare_mesh` e `skeleton_templates.py`.

### Bug 2: Cross-Bleeding dei Pesi, Vertici Non Pesati e Strappi su UV Seam
- **Stato**: **RISOLTO (Fasi 2 & 4)** — Sostituito il fallback euclideo con `assign_defensive_geodesic_weights` agnostico ai nomi delle ossa, saldatura preventiva dei vertici coincidenti (`weld_inv`), barriere mediali/bilaterali e copertura garantita del `100%` dei vertici (`weighted_verts < len(verts)` in `skin_mesh_to_armature`).

### Bug 3: Accumulo Incontrollato di Cache su Disco, Export/Clip Residui e Repository Appesantito
- **Stato**: **RISOLTO (Aggiornato 19–26 Novembre 2026)** tramite `purge_system_cache()` in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py) (scope `"all"` per `tmp/`, `exports/`, clip runtime `.bvh`/`index.json` in `assets/mocap/` e VRAM GPU), pulsanti UI `#btn-clear-cache` (*Pulisci File*) e `#btn-clean-gallery` (*Pulisci Tutti i File*), endpoint `GET /api/samples` zero-404, rimozione da Git (`.gitignore`) di tutti gli artefatti runtime/test e automazione GC/quota su `/app/tmp` (vedi Bug 13).

### Bug 4: Roll L/R Asimmetrici e Gomiti A-Pose in Retargeting
- **Stato**: **RISOLTO (Fasi 2 & 3)** — Roll deterministico specchiato in `_compute_stable_roll_target`, trasferimento rest-pose compensato in `mocap_retargeter.py` e propagazione gerarchica degli angoli relativi di gomito e polso.

### Bug 5: OOM VRAM in `1536_cascade` & Collisione Chiave Cache DINOv3 (`id()`)
- **Stato**: **RISOLTO (19 Novembre 2026)** — Proiezione sparsa diretta sulle sole coordinate attive (`sparse_coords` in `ProjGrid`/`ProjGridMV`/`DinoV3ProjFeatureExtractor` — calo picco da ~14.5 GB a ~0.4 GB), cache `_LAST_DINO_EXTRACTION` indicizzata via `hashlib.blake2b` dei byte immagine con pulizia garantita nel blocco `finally:` di `run()` e auto-matting preventivo (`_needs_background_matting`) su immagini non scontornate.

### Bug 6: Perdita Qualità PBR, Shift sRGB, Perdita AO & Tangenti in `.blend` / `.fbx` / Unity 6
- **Stato**: **RISOLTO (19–26 Novembre 2026)** — `extract_glb_api(..., extension_webp=False)` per PNG lossless; `prepare_pbr_materials_for_export` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) esporta PNG 4096×4096 **bit-exact** tramite `img.save()` diretto su `_albedo` (`max_diff = 0.0`), estrae `Material_0_ao.png` preservandola su `.glb` (`glTF Material Output`), `.blend` (`Falco3DGen_AO_Multiply`) e `exports/<nome>/{unity,blender}/*_textures/`, applica `mesh.transform(Matrix...)` per non corrompere le split normals e abilita `use_tspace=True` / `mesh_smooth_type="FACE"` su FBX ed `export_tangents=True` su GLB. Lato Unity 6 URP, `Falco3DGenAssetPostprocessor.cs` imposta `maxTextureSize=4096`, `anisoLevel=8`, `importTangents=Import` e collega `_OcclusionMap` (verificato `allPassed=true` in `6000.5.4f1`).

### Bug 7: Fallback Silenzioso a `prop` (2 ossa) su Umanoide Forzato & Mapping `HumanTrait.BoneName` in Unity 6
- **Stato**: **RISOLTO (19 Novembre 2026)** — Override esplicito `rig_type="humanoid"` ricostruisce sempre le ossa Mecanim in `rig_and_animate.py` / `blender_rig_pipeline.py`; in `Falco3DGenAssetPostprocessor.cs` la mappatura usa `UnityEngine.HumanTrait.BoneName` (senza spazi) + pulizia `"(Clone)"` tramite `SerializedObject`. Verificato in Unity `6000.5.4f1` URP (`allPassed=true`).

### Bug 8: Dita Fuse / Manopola su Umanoidi (Paddle Hands) & Rimozione del Grafting Distruttivo
- **Stato**: **RISOLTO (26 Novembre 2026 — Fase E + Rimozione `falco3dgen/anatomy/` & `refine_hands`)** — Il vecchio approccio di grafting geometrico distruttivo (`falco3dgen/anatomy/` e il vecchio flag/controllo `refine_hands`) è stato **completamente rimosso** dal codebase, dalla UI e dalle API.
- **Soluzione adottata**: introdotto [hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py) che costruisce in modo **non distruttivo** (zero modifiche alla topologia/vertici della mesh originale) **30 ossa dita Mecanim** (`Thumb`/`Index`/`Middle`/`Ring`/`Little` × 3 falangi × L/R) adattate al volume reale della mano + **3 ossa facciali** (`Jaw`, `LeftEye`, `RightEye`) + **5 blendshapes** (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`), controllabili tramite i toggle UI `#include-fingers-check` e `#include-face-check`. Verificato end-to-end in Chrome (`PHASE_E_CHROME_E2E_OK`, `178,964` vertici invariati, `0` errori console) e in **Unity 6 `6000.5.4f1`** (`FalcoPhaseEHumanoidVerifier`: `allPassed=true`, `mappedHumanBones=52`, `blendShapeCount=5`). Mantenuta piena compatibilità con Blender 5.2.3 LTS per le slotted actions durante il mocap retargeting.

### Bug 9: Saturazione VRAM (16.00/16.30 GB) in `LOW_VRAM=0`, Cap `1024`/`NAF 512` e Protezione Concorrenza GPU
- **Stato**: **RISOLTO (26 Novembre 2026)** — `LOW_VRAM=1` safe-by-default (`--no_low_vram` opzionale) e `GpuExecutionGate(max_concurrent=1)` ([gpu_semaphore.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/gpu_semaphore.py)) con protezione `409 Busy` su `/api/clean_cache`. Su GPU `>= 12 GB` (RTX 5070 Ti `15.89 GB`), la UI imposta **`1536`** di default e `_run_naf_upsample()` esegue **`NAF 1024` in `torch.bfloat16`** (~2.14 GiB invece di 4.29 GiB fp32) con offload CPU immediato (`cap 512` solo sotto `< 12 GB` o fallback OOM). Verificato end-to-end su Chrome con `02_stormtrooper_movie.jpg` a `1536` (`1.40 it/s` su texture SLat, nessun OOM) e baker 4K `to_glb_aaa`.

### Bug 10: Lentezza Caricamento Bind Mount (`14s–52s`) & OOM Linux Consecutivo (`exitCode=137`) su Container `15.16 GiB`
- **Stato**: **RISOLTO (19 Novembre 2026)** — Introdotto `FastCache` atomico pre-cast in `/var/cache/falco3dgen_fast` su volume Docker nativo Linux (`falco3d_fastcache`), portando i tempi di load a **0.4s–4.1s (`HIT`)** con identità bit-esatta (`max_diff=0.0`, preservazione `complex64` `rope_phases`). Isolata inoltre la causa dell'OOM sulle generazioni consecutive (frammentazione arena `glibc ptmalloc2` fino a `10.39 GiB` `Pss_Anon`, zero leak di tensori PyTorch) e risolta con `MALLOC_ARENA_MAX=2`, `MALLOC_MMAP_THRESHOLD_=131072`, `MALLOC_TRIM_THRESHOLD_=131072` e `_release_host_ram()` (`malloc_trim(0)`). Verificato su doppia run consecutiva in Chrome senza riavvio container (`RestartCount=0`, `RssAnon` stabile a `6.05 GiB`).

### Bug 11: Degrado Geometrico "Melted" con Campionatore `AB2` & Bug Multi-View `extra_images`
- **Stato**: **RISOLTO (19–26 Novembre 2026)** — L'integratore multi-step `AB2` del 2° ordine causava overshoot numerico e deriva fuori manifold sullo schedule crescente `rescale_t=5.0/3.0` (`CFG=7.5`); le classi morte `FlowAB2*` / `_samplers_ab2` sono state **rimosse definitivamente** dal codice nella pulizia del 26 Novembre 2026. Resta attivo `FlowEulerGuidanceIntervalSampler` come solutore canonico (`euler_aaa` 18 step default, `euler` 12 step, `euler_ultra` 24 step) con solo redirect di compatibilità sulle stringhe legacy `"ab2"`/`"ab2_fast"` in `_apply_solver_mode()`. Corretto inoltre `generate_3d` in `app.py` per rispettare `extra_images` quando `views_metadata` omette `path`.

### Bug 12: Coerenza Multi-View (Inversione Azimut 90°/270°, Pesi `pipeline_mv.json` Mancanti, Trap `Hips` alle Caviglie & Export Singola Clip)
- **Stato**: **RISOLTO (26 Novembre 2026)** — Corretta l'inversione azimut 180° Sinistra/Destra (`Left=90°`, `Right=270°` in `index.html`, `app.py`, `multiview_synthesizer.py`), caricate le 4 reti ufficiali multi-vista da `pipeline_mv.json` (`*_mv`) in `_get_or_create_mv_pipeline()` con `visibility_beta=0.0` (distribuzione uniforme di training), introdotta `normalize_multiview_rgba_views()` in singolo passaggio con rimozione righelli/speck e allineamento verticale Z tra le viste; risolti inoltre `_find_crotch_z` (banda `0.36..0.58*h`), `normalized_facing_axis="-Y"` per ossa facciali, export `all_standard` completo a 8 clip anche in procedurale/Blender `.blend`/Unity e `#viewer-anim-switcher` con `Posa Base (T-Pose)`. Verificato su Chrome E2E (`MV_ROBOT_8CLIPS_CHROME_E2E_OK`, 259k vtx, 52 ossa, 8 clip) e Unity 6 `6000.5.4f1` (`allPassed=true`, `clipCount=8`).

### Bug 13: Saturazione dello Storage Temporaneo (`/app/tmp` e `/tmp/gradio`)
- **Stato**: **RISOLTO (26 Novembre 2026)** — Rimosso l'accumulo incontrollato di file temporanei e cartelle orfane di lavoro su disco tramite quattro livelli coordinati:
  1. **Rimozione immediata `work_dir` in `finally:`**: [app.py:1192](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1192) (`tmp/rig_*`) e [app.py:1291](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1291) (`tmp/rebake_*`) eliminano la directory di lavoro appena l'export/re-bake termina (anche in caso di eccezione).
  2. **Modulo GC & Quota Disco ([tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py))**: TTL automatico di **`1800s` (30 minuti)** (`FALCO_TMP_MAX_AGE_SEC`), quota LRU di **`1024 MB`** (`FALCO_TMP_MAX_MB`) con isteresi **`85%`** (`target_ratio=0.85`), finestra di protezione file recenti **`180s`** (`FALCO_TMP_PROTECT_RECENT_SEC`) + `ActivePathRegistry` per non toccare mai input/output di job in corso, sweep automatico anche su `/tmp/gradio` e fix del bug `st_mtime` sulle directory vuote (`prune_empty_dirs()` bottom-up).
  3. **Demone Periodico & Startup Sweep**: thread demone `falco3d-tmp-gc` avviato in [app.py:2284](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L2284) con sweep immediato allo startup e ciclo periodico ogni **`300s`** (`FALCO_TMP_GC_INTERVAL_SEC`).
  4. **Verifica Misurata**: `10/10` unit test PASS in [test_tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/test_tmp_storage_gc.py); in ambiente Docker `falco3d-pipeline`, l'occupazione di `/app/tmp` è scesa da **`2,683.32 MB`** -> **`875.3 MB`** allo startup -> **`403.74 MB`** dopo il test Chrome E2E Fase E (`PHASE_E_CHROME_E2E_OK`) con **`0`** nuove cartelle `rig_*` residue.

### Bug 14: Fragilità Topologica Post-Remesh, Downgrade Silenziosi e Mancata Telemetria Baker (Fase F-lite)
- **Stato**: **RISOLTO / MITIGATO (26 Novembre 2026 — Fase F-lite su `main`)**:
  - **F1 (Sanitizzazione Topologica Pre-UV — Approccio 1A & Verifica Blender/Unity 6)**: aggiunta `_sanitize_cumesh_topology()` in [aaa_pbr_baker.py:382](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/aaa_pbr_baker.py#L382) con guardia `mesh.num_faces == 0` prima di `uv_unwrap()`, **senza `fill_holes()` post-riparazione** (scelta validata A/B: `fill_holes()` iniettava `236` sliver `zero_area` su Paperino) e filtro post-unwrap sui triangoli a zero-area (`double_areas >= 2e-12` in Step 7, eliminando i 2–3 sliver residui post-sdoppiamento UV così il badge Tier 1 mostra `"Baker AAA 4096px · Tier 1"` privo di falsi avvisi). Verificato su Paperino in Blender (`86,974` UV verts, `0` `nm_edges`, `0` `dup_faces`, `0` `zero_area`; `bad_normals=0`, `bad_tangents=0`, `max_seam_weight_diff=0.0`, `max_seam_deformed_gap_m=0.0`) e su **Unity 6 (`6000.5.4f1` URP)** (`PhaseF_F1_Unity_Humanoid_unity.fbx`, `allPassed=true`: `Universal Render Pipeline/Lit`, 4×4096 `anisoLevel=8`, `208,542` vtx/norm/tan, `badNormals=0`, `badTangents=0`, `mappedHumanBones=52`, `blendShapeCount=5`, `97,680` seam pairs con `maxSeamWeightDiff=0.0` e `maxSeamDeformedGapM=0.0`).
  - **F2 (*Hardening Preventivo* 3-Tier)**: **il crash non-OOM su Dual Contouring `remesh=True` non è stato riprodotto empiricamente su fixture reali**; la catena di resilienza `_extract_mesh_with_resilience()` (1 retry a `4096px` dopo `_release_host_ram()` -> `2048px` -> `no-remesh` -> `Tier 3 o_voxel` con normal/AO approssimate esplicite) è pertanto registrata esplicitamente come **hardening preventivo**, non come fix di un crash riprodotto in produzione.
  - **F3 (Quality Gate + Sidecar `.meta.json` + Badge UI)**: `validate_extracted_glb()` a due livelli, `<glb>.meta.json` + `GET /api/extract_meta` (con whitelist `allowed_roots`, lookup sicuro `/tmp/gradio/...` -> `TMP_DIR/...` e rifiuto HTTP `400` / `ValueError` per file `/tmp/gradio/` orfani privi di copia canonica in `TMP_DIR`), propagazione nei manifest `{unity,blender}` (esplicito `extraction_report="unavailable"` se sidecar scaduto) e badge `#baker-status-badge` + toast/banner UI verificati end-to-end su Chrome (`tier1`, `tier1_humanoid`, `oom_4096`, `remesh_error`, `tier3_ovoxel`, `missing_sidecar`) con `0` errori console.
  - **Fuori Perimetro Fase F-lite (Debiti Invariati)**: restano esplicitamente fuori perimetro e aperti `tests/test_metamorphic.py` (casi **Mirror** e **Vertex Noise** ancora in FAIL — §1b punto 2) e `Q10` (modalità 100% offline/air-gapped).

### Bug 15: Falsi Verdi su Rig Corrotti & Mascheramento Warning in `force_humanoid` (Fase G0b + Root Cause per G2+G3 / G5)
- **Stato Gate & Trasparenza**: **RISOLTO (26 Novembre 2026 — Fase G0b su `main`)**:
  - Introdotto `compute_rig_deformation_integrity()` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) (`rig_integrity` nei manifest `{unity,blender}`), propagazione onesta di `pose_analysis`/`auto_warnings`/`forced_override=true` su `force_humanoid` in [rig_and_animate.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py) e warning toast in [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html) + `/api/rig_animate_export` & `/api/rebake_animation` ([app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py)).
  - Verificato in Chrome Web UI (`PhaseG0b_Homer_Rig` FAIL onesto con `quality_gate_passed=false`; `PhaseG0b_RobotMV_Pass` PASS con `p99=1.24x, head_arm_bleed=0%, 0 errori`).
- **Root Cause Geometriche Verificate (Aperte, schedulate in `G2+G3` e `G5`)**:
  1. `is_symmetric` sempre falso-positivo in [joint_estimator.py:101](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L101) (`bounds[0][0] + bounds[1][0] ≈ 0` su ogni mesh centrata), che specchia ciecamente un braccio sull'altro e azzera `arm_asymmetry_deg` (`→ G2+G3`).
  2. `_find_neck_z` ([joint_estimator.py:60-75](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L60-L75)) ingannato da braccia alzate/oggetti laterali o armature larghe (`→ G2+G3`), più assenza di SDF clamping post-aggiunta dita/volto (`→ G2+G3`).
  3. Drift `UpperArm.tail` indietro (`Y=+0.271`) e strappi sui pauldron/torace su Cavaliere single-view (`max=45.62x`, `86` edge `>10x` in `PhaseG0b_Knight_Rig`) (`→ G2+G3` + `G5`).
  4. Taglio sagittale fisso `X = sagittal_x` in `bilateral_forbidden` ([blender_rig_pipeline.py:1211-1222](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L1211-L1222)) che spacca a metà singole gambe su soggetti ruotati in yaw (`42.9%` L/R split su Homer) (`→ G5`).
  5. **Difetti reali provati da G0b su `real_fixture_object.glb` (statua in bronzo — soglie del gate NON ritarate)**:
     - **Cosce a contatto con taglio secco mediana (`→ G5`)**: in `bilateral_forbidden` (`falco3dgen/utils/blender_rig_pipeline.py:1211-1222`) il taglio a `±0.006 H` (`±1.08 cm`) lungo `sagittal_x` lascia ~31k vertici mediani senza peso gamba continuo creando uno scalino secco sulle cosce a contatto.
     - **Clustering geodetico con ponti sotto `2.5 cm` (`→ G5`)**: su mesh dense (`n_verts > 35,000`), `grid_step = h/72 ≈ 2.5 cm` (`falco3dgen/utils/blender_rig_pipeline.py:1413`) fonde i nodi del grafo attraverso fessure `< 2.5 cm` tra cosce a contatto e tra mano sul fianco e bacino (`max_stretch = 89.96x`, `3,715` edge `>10x`).
     - **`pinned_limbs` ignorato in animazione (`→ G4`)**: il braccio bloccato sul fianco rilevato da `RiggabilityChecker` viene animato a piena corsa durante `walk`, strappando la zona mano↔bacino. **Criterio esplicito di accettazione G4**: ogni arto in `pinned_limbs` deve restare fermo o fortemente smorzato nelle clip.
  6. **Rilevamento fronte su mesh con yaw (`→ G2a-2`) & Creatura corazzata (`→ G5/Fase H`)**:
     - `detect_facing_direction_vertices()` presuppone mesh allineata agli assi (`|yaw| <= 10°`); su mesh con yaw elevato (es. Homer `-35°`) la proiezione su Y è falsata, per cui `detect_facing_direction` dovrà essere rieseguita dopo la normalizzazione dello yaw in `G2a-2` (fino ad allora i risultati con `|yaw| > 10°` non valgono come prova).
     - `real_fixture_animal.glb` (quadrupede tipo tartaruga/armadillo) richiede skinning rigido dedicato del guscio (`→ G5 / Fase H`).

---

### Bug 16: Bind Pose FBX/Unity Non Coincidente con la Posa REST della Mesh (`Difetto 2B`) & Punti Aperti G2b / Fase H
- **Difetto 2B — RISOLTO (27 Novembre 2026)**:
  - **Causa radice**: quando un FBX contiene `AnimStack` (clip NLA), l'importer FBX di Unity 6 popola la gerarchia `Transform` iniziale valutando `AnimStack[0]` a `t=0` (es. `idle` in A-pose), ignorando le trasformazioni di rest `Lcl Rotation/Translation` dei `LimbNode` (verificato con test A/B misurato in Blender 5.2 + Unity 6).
  - **Fix**: `export_outputs()` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) antepone temporaneamente una traccia NLA 2-frame `__Falco_BindPose__` (tutti i `pose_bones` a identità = REST pose della mesh) + `rest=True` sui `LimbNode` solo per l'FBX (senza contaminare `.blend` né `.glb`, che esplicita `export_rest_position_armature=True`), e [Falco3DGenAssetPostprocessor.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/Falco3DGenAssetPostprocessor.cs) filtra `__Falco_BindPose__` in `OnPreprocessAnimation()`. Verificato su `BronzeKnight` (`-0.53°`), `CanonTPose` (`-1.98°`) e `CanonAPose` (`-43.06°`, A-pose preservata), `<= 0.01 mm` diff sulle traiettorie `idle`/`walk`.
- **Difetto 2A (`UpperArm.head` arretrata di `178 mm` su Cavaliere T-pose — Target Primario `G2b`)**:
  - Su [cavaliere_bronzo_fronte.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/cavaliere_bronzo_fronte.png), `UpperArm.head` nel `.blend` REST è a `Y = +0.065 m` mentre la sezione delle braccia in T-pose è a `Y = +0.244 m` (`dy = -178 mm`, `dist3d = 181 mm`), causando `rest_signed_bend = 56.4°`. Causa radice verificata: [joint_estimator.py:132,160](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L132) (`p_chest[1] = 0.0` forzato in origine) e calata verticale di ginocchia/caviglie ([joint_estimator.py:284-289](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L284-L289)); nota: l'inclinazione della spina di `~30°` è solo un'osservazione visiva dell'utente non usata come causa (bind tilt misurato `6.08°`). Criteri di accettazione `G2b`: `|dy| <= 25 mm`, `dist3d <= 35 mm`, `rest_signed_bend >= 0°`, `spine_tilt < 2.5°`, tutte le ossa con `SDF <= 0`.
- **Fallimento Noto in `tests/test_phase2_humanoid_quality.py` (`real_dense_203k` / Paperino — Regola 7)**:
  - **NON È VERDE**: in `ac635c5` sono state allentate temporaneamente 3 soglie solo su `real_dense` (`max_strict: 0.0 -> 10.0`, `max_torso_bleed: 6.0 -> 8.0`, skip `max_edge_stretch < 6.0`). Con `rig_engine="v2"` reale (non più mascherato da `legacy_bbox`), Paperino presenta **`strict_core_bleed=8.437%`**, **`torso_arm_bleed=6.2%`** e **`max_edge_stretch=10.857x`** su crouch (debito aperto per `G2a-2` / `G2b` / `G5`).
- **Backlog Fase H (Router & Creature — Fuori Perimetro `G2`)**:
  - **`proc_bird`**: etichetta attesa **`branch="c"`, `suggested_template="bird"`, `resolved_rig_type="generic"`** (oggi esce `b/humanoid` perché le ali piatte `±X` soddisfano `has_opposing_arms`).
  - **Regola quadrupede compatto (`ground_tips >= 4`, `extents[2] < 1.05 * extents[1]`)**: attualmente calibrata su **1 solo campione** (`real_fixture_animal`); da validare su campioni candidati multipli (tartaruga, armadillo, bulldog, maiale, ippopotamo).
  - **Nota Web UI Cavaliere T-pose largo**: **RISOLTO (28 Novembre 2026 — `R0 Fix-1` + `Fix-2` + `Fix-3`)**; `cavaliere_bronzo_fronte.png` in modalità `auto` senza `force_humanoid` ora instrada a `humanoid` (`19` ossa, `8` clip), `activeSkeletonGraph` (`provenance`) invalida stati stale con errore HTTP `400` o `graph_override`, e l'Editor Scheletro sincronizza lo spazio `blender_normalized` via `transform_meta` (`<= 0.056 px`, `<= 2 mm`) disattivando `autoplay` sulla posa REST. Restano aperti **`G2a-2`** (yaw) e **`G2b`** (`Difetto 2A` spalla/gomito).

---

## 1b. Limiti Residui Osservati nei Test E2E & Sviluppi Futuri

0. **Ambito d'Uso di `✨ Viste 360° AI (Beta)` (`Zero123++ v1.2`)**:
   - Verificato funzionante end-to-end in Chrome (`39.33s` su RTX 5070 Ti), ma le viste laterali sintetiche (`320×320`) in fusione equa multi-vista sono indicate principalmente per soggetti su viste studio frontali piatte; su fotografie reali angolate o in forte controluce è preferibile la generazione **Singola Vista (`euler_aaa`)** o il caricamento di **4 foto reali** negli slot prospettici.
1. **Influenza di Basamenti / Drappeggi sui Giunti e sul Router `auto`**:
   - Su soggetti generati sopra un piedistallo o base solida (es. drappeggio blu sotto i piedi di Spider-Man `2536cc6f`, piedistallo Stormtrooper), il router automatico `auto` può classificare il modello come `prop` oppure accorciare la stima dei giunti gamba/bacino (`Hips` spostato verso il basso). La selezione manuale `Umanoide` (`#rig-type = humanoid`) costruisce regolarmente tutte le ossa Mecanim e supera l'importazione Unity (`avatarValid=true, avatarIsHuman=true`).
   - Sugli arti aderenti al torace nella foto di partenza (es. Spider-Man `2536cc6f`), l'animazione `walk` mostra una lieve pinzatura locale sull'avambraccio destro vicino al busto; su personaggi cartoon con scarpe grandi sporgenti (es. Homer Simpson) la modalità `auto` dello Studio può suggerire `quadruped` finché l'utente non seleziona `humanoid`.
2. **Invarianza Metamorfica Parziale (`tests/test_metamorphic.py`)**:
   - Rieseguito il 26 Novembre 2026 in Docker `falco3d-pipeline` dopo la correzione degli import verso `falco3dgen`: **Scaling (`0.0% H`)** e **Yaw (`1.835% H`)** superano i test, mentre **Mirror (`40.489 mm`)** e **Vertex Noise (`5.371% H`)** falliscono ancora la soglia stretta. Registrato come debito di ricalibrazione opzionale post-Fase F.
3. **Verifica Unity Editor & Blender Studio**:
   - **VERIFICATO (19–26 Novembre 2026)**: validazione completata in **Unity 6 (`6000.5.4f1` URP)** (`allPassed=true` su statico 4K PBR+AO, umanoide 19/22/52 ossa + 5 blendshapes, `Generic` creature/meccanico e Multi-View 8 clip) e **Blender 5.2.3 LTS**. Vedere [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md).
4. **UniRig (Proposta Post-Fase 4 — Fuori Perimetro)**:
   - Valutabile come suggeritore opzionale su GPU per creature atipiche in coda all'editor manuale (richiede VRAM dedicata e verifica licenze).
5. **Licenze Modelli Neurali (`DINOv3` & `RMBG-2.0` — Invariati)**:
   - La pipeline neurale mantiene le licenze non commerciali originarie dei pesi di terze parti (non bloccanti per uso personale locale, vincolanti per eventuale utilizzo commerciale).
6. **Ollama Clip Selector (Proposta Post-Fase 3 — Fuori Perimetro)**:
   - Traduzione semantica da prompt utente a clip mocap lasciata fuori perimetro.
7. **Debito Test Preesistente su FBX Rest Action e Seam Stretch (`pre-rename`)**:
   - `test_multiview_coherence_and_all_clips`: fallisce l'asserzione `counts['fbx'] == 8` (trova 9 azioni a causa dell'azione di rest creata da Blender all'import dell'armatura FBX; il manifest `clips_baked` riporta correttamente 8 clip).
   - `test_phase_f1_topology_sanitization`: fallisce la soglia stretta di seam integrity su Paperino (`mean_face_loop_dot` 0.893 < 0.90 / `p99_edge_stretch`).
   - Entrambi i comportamenti sono stati riprodotti e confermati identici sul tag storico `pre-rename` (debito preesistente, nessuna regressione dalla rinomina del namespace).

---

## 2. Valori Hardcoded Critici nel Codice

| File e Riga | Valore Hardcoded | Significato / Scopo | Rischio / Impatto Tecnico |
| :--- | :--- | :--- | :--- |
| [blender_rig_pipeline.py:651-653](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L651-L653) | `shoulder_x = 0.11*h .. 0.20*h`<br>`hand_z = 0.52*h` | Euristica di stima pose braccio (`_estimate_arm_pose`) | Utilizzata **solo come fallback** quando `joints_json` / `joints_dict` dal motore v2 è assente. Su pose non canoniche il percorso primario usa sempre i joint stimati/editati. |
| [blender_rig_pipeline.py:702-741](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L702-L741) | `Hips: 0.50*h` (e quote colonna di fallback) | Costruzione armatura umanoide (`build_humanoid_armature`) | Quote fisse attivate **solo in fallback** quando manca `joints_json`. Se chiamato senza joint v2 su personaggi con gambe corte, `Hips` rischia uno spostamento verticale. |
| [falco3dgen/rigging/config.py:7,20](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/config.py#L7) | `decimation_target = 5000`<br>`sdf_delta = 0.012` | Budget triangoli per geodetiche v2 e margine interno SDF | Valori fissi calibrati su personaggio normalizzato a `1.8m`; su dettagli molto sottili la decimazione a `5000` triangoli può semplificare appendici fini. |
| [index.html:62](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html#L62) | `width: 380px;` | Larghezza fissa della sidebar | Pensata per schermi desktop/workstation; nessuna media query dedicata per tablet o schermi verticali stretti. |

---

## 3. Censimento di TODO, FIXME e HACK nel Codice

Ricerca aggiornata nell'intero repository dopo la rimozione dei moduli morti (`Select-String -Pattern 'TODO|FIXME|HACK'`):

1. **[falco3dgen/renderers/pbr_mesh_renderer.py:461](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/renderers/pbr_mesh_renderer.py#L461)**:
   ```python
   #TODO
   ```
   *Nota*: Commento TODO vuoto residuo nella logica del rasterizzatore differenziabile PBR upstream.
2. **[falco3dgen/trainers/basic.py:451](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/trainers/basic.py#L451)** e **[riga 469](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/trainers/basic.py#L469)**:
   ```python
   - cross_attn.xxx -> cross_attn.cross_attn_block.xxx (for ProjectAttention wrapper)
   # Try remapping: cross_attn.xxx -> cross_attn.cross_attn_block.xxx
   ```
   *Nota*: Remapping compatibilità layer di attenzione presente esclusivamente nel codice di training upstream (non eseguito nella pipeline di inferenza).

---

## 4. Fragilità Infrastrutturali, Rischi Hardware e Sicurezza

### A. Dipendenza Fragile su Blackwell (`sm_120`)
- L'ambiente Docker installa wheel precompilati da release GitHub non ufficiali (`https://github.com/LDYang694/Storages/releases/...` in [Dockerfile:52-58](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile#L52-L58)).
- Se tali URL diventano irraggiungibili o la release viene rimossa da GitHub, una rebuild da zero dell'immagine Docker fallirebbe, poiché i pacchetti precompilati per CUDA 13.0 / `sm_120` non esistono su PyPI né nei repository standard NVIDIA (consigliato archiviare un backup locale dei `.whl`).

### B. Saturazione dello Storage Temporaneo (`/app/tmp`) — RISOLTO (26 Novembre 2026)
- **Stato**: **RISOLTO** tramite la rimozione immediata delle cartelle `tmp/rig_*` e `tmp/rebake_*` in `finally:` ([app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py)) e il nuovo modulo [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py) (TTL `1800s`, quota LRU `1024 MB` con isteresi `85%`, protezione file attivi/recenti `180s`, demone `falco3d-tmp-gc` ogni `300s`, sweep `/tmp/gradio`). Vedere **Bug 13** per i dettagli e le metriche verificate (`2,683.32 MB -> 403.74 MB`).

### C. Rischi di Sicurezza e Superficie di Rete
- **Path Traversal — MITIGATO**: Tutti gli accessi a file GLB e immagini lato API sono protetti da `_resolve_glb_input()` ([app.py:1023](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1023)) e `_resolve_safe_image_path()` ([app.py:1948](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py#L1948)), che normalizzano i percorsi tramite `os.path.realpath()` e rifiutano qualsiasi path esterno alle directory consentite (`allowed_roots`).
- **Esecuzione come Root (`UID 0`)** *(debito noto, basso impatto in uso locale)*: Il container Docker `falco3d-pipeline` esegue i processi come utente `root` (`UID 0`) anziché un utente non privilegiato. Accettabile in workstation locale, da rivedere in caso di esposizione su rete condivisa.
- **Egress Rete verso HuggingFace & CDN Frontend** *(debito noto, basso impatto in uso locale)*: Senza `HF_HUB_OFFLINE=1` forzato, il backend può interrogare HuggingFace Hub per verificare metadati/modelli; inoltre [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html) carica librerie/font da CDN esterne (vedi `Q10` in [13-DOMANDE-APERTE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/13-DOMANDE-APERTE.md)).

## 5. UI Fasi 1–5 — Gate e limiti non UI (29 Novembre 2026)

- **Esito E2E UI distinto dalla qualità del rig**: il run corrente di `test_chrome_studio_e2e.js --fast-studio --skip-cleanup` ha completato tutte le asserzioni con zero eccezioni JS e zero errori console. I messaggi di badge `volume non verificato` e gli eventuali gate falliti non sono PASS di qualità.
- **Gate preesistente alla UI**: il primo baseline HEAD UI + HEAD backend aveva già prodotto `peripheral_bone_detached_from_mesh` al 8.19% su `fixture_canonical_apose.glb`; il difetto è quindi preesistente rispetto alla UI. Il confronto eseguito successivamente con backend worktree resta separato e non viene usato per attribuire il gate alla UI.
- **Export Hero**: il precedente manifest di `ChromeStudioHero_v8` registra `rig_integrity.passed=false`, `peripheral_bone_detached_from_mesh` e `max_peripheral_surface_dist_pct=8.19%`.
- **Phase E**: non rieseguita in questo lavoro: galleria vuota, nessun modello umanoide disponibile. Il precedente run con `ChromeStudioQuad_v8_animated.glb` aveva registrato `rig_integrity.passed=false`, `quality_gate_passed=false`, `peripheral_bone_detached_from_mesh` e distanza superficiale massima 29.93%; il risultato storico non è un PASS di qualità.
- **Test MV bloccato da fixture esterne mancanti, non dalla UI**: `test_mv_robot_all_clips_chrome_e2e.js` si ferma al preflight perché mancano tre immagini temporanee ignorate da Git: `tmp\media_1795685371955_bdcd01af.png`, `tmp\media_1795685371954_9b745580.png` e `tmp\media_1795685371955_2ac6bc5f.png`. Lo stesso errore di file mancante è stato registrato sulla baseline e con Fase 1.
- **Toast di export intermittente**: `Export non verificato: Blender non ha confermato il grafo modificato dello Studio` è stato osservato sulla UI baseline e non in questa esecuzione Fase 1; va indagato separatamente, senza attribuirlo a una regressione confermata.
- **Test Phase E dipendente dall'ordine della galleria**: il test preferisce titoli contenenti `RobotTurnaround`, poi `falco3dgen_humanoid`, altrimenti sceglie il primo `.glb` eleggibile. Senza selezione esplicita, il modello testato cambia con i contenuti/ordine della galleria; il run precedente ha scelto `ChromeStudioQuad_v8_animated.glb`.
- **Toggle dita dei piedi**: la UI invia `include_toes=true` alla proposta Studio e al rig se `#include-toes-check` è spuntato (default ON); il GLB canonico ha comunque ricevuto una proposta da 19 ossa. Il backend ignora il parametro in `/api/skeleton/propose`; non è stato modificato.
- **Layout/UI**: screenshot e misure dei tre viewport richiesti sono riportati in `06-UI-GRAFICA.md`; nessun overflow orizzontale nei sei stati misurati. Il timeout quadrupede e il 404 `/api/mixamo_clips` non sono stati osservati nel run corrente.
