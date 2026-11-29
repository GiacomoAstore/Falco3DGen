# Changelog di Falco3DGen

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.
Il formato è basato su [Keep a Changelog](https://keepachangelog.com/it/1.0.0/) e aderisce al versionamento per fasi concordato con il committente.

---

## [Unreleased] - Semplificazione UI Fasi 1–5 - 2026-11-29
### Modificato
- Completata la riorganizzazione UI in `index.html`: stepper unico, menu Esporta/Gestione file/Stato, sidebar contestuale, sorgente per immagine/testo e Studio con strumenti ossei richiudibili; gli ID e gli handler esistenti sono mantenuti.
- Il layout usa larghezze fluide e mantiene il viewer a tutta altezza. In Chrome headless isolato `test_chrome_studio_e2e.js --fast-studio --skip-cleanup` ha completato tutti i passaggi con 0 eccezioni JS e 0 errori console.
- Screenshot persistenti di Sorgente e Studio standalone acquisiti a 1366×768, 1920×1080 e 3440×1408; `scrollWidth === clientWidth` in tutte le sei viste. Altezza viewer Studio: 673, 964 e 1269 px rispettivamente.
- Ripristinato il toggle `#include-toes-check` spuntato e l'invio di `include_toes` in proposta Studio e rig. Nota storica: HEAD era più vecchio dei checkpoint UI e non rappresentava il default visto dall'utente.
- Il GLB canonico caricato nello Studio standalone propone 19 ossa anche con dita dei piedi attive; `/api/skeleton/propose` ignora `include_toes`. È un limite backend registrato in `docs/state/11-LIMITI-NOTI-E-DEBITO.md`, non corretto in questo lavoro.
- La prima esecuzione E2E ha rilevato il pulsante esempio visibile prima della risposta `/api/samples`; è stato impostato nascosto per default e il rerun è passato. I gate del manifest non sono esiti PASS di qualità. Phase E non è stata rieseguita: galleria vuota, nessun modello umanoide disponibile.

## [Unreleased] - Sincronizzazione Matrice Mesh-Ossa, Clamp Biomeccanici, Normalizzazione Upstream GLB e Restyling UI - 2026-11-28
### Aggiunto & Risolto
- **Correzione doppia normalizzazione GLB (`app.py`)**:
  - Rimossa dall'estrazione la seconda applicazione completa di yaw/pitch/roll sul file GLB statico.
  - Il preview mantiene la normale trasformazione di asse di estrazione; la normalizzazione canonica resta di competenza della pipeline rigging Blender, dove viene applicata una sola volta e sincronizzata con matrice mesh-ossa.
  - Verificato il 28-11-2026 tramite Web UI (`AI Ready | Blender Ready`) con generazione da testo, estrazione statica GLB, preview interattivo visibile e `Scarica GLB Statico` disponibile.
- **Correzione orientamento verticale definitivo (`app.py`, `blender_rig_pipeline.py`)**:
  - Corretta la matrice Z-up→glTF Y-up per preservare testa sopra i piedi e eliminare il capovolgimento/angolo 45° introdotto dalle normalizzazioni cumulative.
  - Per le esportazioni statiche (`rig_type="none"`) yaw/pitch/roll non vengono più applicati dal rigger: il manifest finale registra tutti i valori a `0.0`.
  - Verificato il 28-11-2026 via Chrome su generazione da testo, estrazione GLB ed export `.blend`; render Blender finale con altezza Z `1.5 m`, testa in alto e piedi sul suolo.
- **Normalizzazione Canonica Centralizzata (Fase 6 / Pipeline Rigging)**:
  - Il GLB estratto mantiene la sola trasformazione d'asse prevista dal formato.
  - Yaw, pitch, roll coronale e fili a piombo vengono applicati una sola volta nella pipeline Blender e propagati tramite `mesh_matrix`, evitando trasformazioni duplicate nel preview statico.
- **Sincronizzazione Matrice Mesh-Ossa & Risoluzione Dislocamento 30 cm (`falco3dgen/utils/blender_rig_pipeline.py`)**:
  - Tracciamento della matrice cumulativa totale $M_\text{total}$ (4×4) di tutte le trasformazioni applicate da Blender alla mesh (`mesh_obj`), memorizzata in `bounds["transform_meta"]["mesh_matrix"]`.
  - Applicazione esatta di $M_\text{total}$ ai punti testa e coda di tutte le ossa in `build_armature_from_graph` e `build_humanoid_armature`.
  - Eliminato il disallineamento storico di quasi 30 cm tra ossa e geometria che causava il fallimento del heat weighting (`ARMATURE_AUTO`) e il ripiegamento forzato su fallback distance skinning con stiramenti e mesh tearing 18x.
- **Risoluzione Inversione Braccia / Braccia Incrociate (`falco3dgen/utils/blender_rig_pipeline.py`)**:
  - Rimossa la funzione distruttiva `_flip_joint_name_lr`: le ossa mantengono sempre la corretta denominazione anatomica (`LeftUpperArm` rimane `LeftUpperArm`) anche quando la mesh è ruotata di 180° attorno a Z, prevenendo l'assegnazione incrociata delle tracce mocap delle braccia.
- **Clamp Biomeccanici Gomiti e Ginocchia (`falco3dgen/rigging/joint_estimator.py`)**:
  - Aggiunto clamp biomeccanico per i gomiti basato sui dati antropometrici Dempster: proiezione lungo la corda spalla-polso vincolata a 48% se i volumi di spallacci/armature collassano l'omero a un moncone.
  - Aggiunto clamp biomeccanico per le ginocchia: altezza vincolata al range $[0.25, 0.30] \times H$ ($0.275 \times H$ default) lungo l'asse anca-caviglia, rendendo il rilevamento immune a gonnellini, cotte di maglia o drappi tra le gambe.
- **Restyling Interfaccia Web & Tooltip Informativi (`index.html`)**:
  - Rimossa visivamente la "Galleria Modelli 3D Generati" (`.examples-drawer` nascosta con `display: none !important`), massimizzando lo spazio verticale del viewport 3D senza barre di scorrimento.
  - Aggiunto badge VRAM in tempo reale nell'header (`⚡ Low-VRAM (MoGe On-Demand)`) con tooltip esplicativo sull'allocazione on-demand per prevenire crash OOM su GPU con 16 GB VRAM.
  - Aggiunti tooltip completi e icone informative per tutti i parametri di configurazione (Risoluzione 1024 vs 1536, Seme #42, FOV Fotocamera Auto/Manuale, SS Guida Struttura, SS Passi Campionamento, Guida Forma, Solver Euler AAA/Cinema, Decimazione Poligoni 50k/250k/1M, Rig Dita, Rig Facciale, Inverti fronte 180°).
- **Validazione Test Suite Completa & UI Verifier E2E**:
  - 29/29 test passati in 59.730s (100% OK) su `test_phase_g2a2_yaw_normalization`, `test_phase_e_hands_face_blendshapes`, `test_r0_fix3_editor_coords`, `test_phase3_mocap_animations`, `test_phase_g1_clip_integrity`.
  - Verifica E2E con subagent Chrome browser su `http://localhost:7860` con acquisizione screenshot a schermo intero e conferma layout pulito.

---

## [Unreleased] - G2a-3: Normalizzazione Roll Coronale, Filo a Piombo Laterale & Allineamento UI a 21 Ossa - 2026-11-28
### Aggiunto
- **Normalizzazione Roll Coronale (`estimate_mesh_coronal_roll()` in `falco3dgen/rigging/curve_skeleton.py`)**:
  - Risolve il disallineamento laterale cranio-baricentro (testa diagonale rispetto ai piedi) causato da asimmetrie introdotte dalla ricostruzione 3D single-view diffusiva.
  - Rileva la pendenza laterale del piano di appoggio suole (X-slope) e l'inclinazione dell'asse corporeo cranio-piedi (angolo $\arctan2(\Delta X, \Delta Z)$).
  - Applica rotazione Y compensativa a catena nella matrice 4x4 (`M = Scale @ RotY @ RotX @ RotZ @ Trans`) con dead zone a 2.0° e clamp di sicurezza a 15.0°.
  - Centratura automatica del filo a piombo coronale lungo X (`plumb_x_offset`) per allineare il bacino e la testa esattamente sopra il baricentro medio dei piedi.
- **Propagazione Pipeline & Blender**:
  - `CurveSkeletonExtractor.extract()` ed `engine.py`: propagati campi `roll_deg`, `roll_correction_deg`, `roll_noop`, `plumb_x_offset`.
  - `rig_and_animate.py`: inoltro argomento CLI `--roll_correction_deg` verso Blender e salvataggio nel manifest JSON.
  - `blender_rig_pipeline.py`: applicazione rotazione Y e traslazione X con aggiornamento millimetrico di `center_x` in `transform_meta`.
- **Allineamento Interfaccia Web (`index.html`)**:
  - Aggiornate tutte le etichette dell'interfaccia da "19 Ossa" a "Mecanim 21 Ossa" (card Unity 3D, descrizione pipeline, selettore modalità scheletro in tab Sorgente, Anteprima ed Editor Scheletro, tooltip di conferma).
- **Test Unitari (`tests/test_phase_g2a2_yaw_normalization.py`)**:
  - Aggiunta classe `TestCoronalRollNormalization` (test no-op su T-pose verticale, rilevamento e correzione roll su mesh inclinata a 5°, guardia simmetria radiale su cilindro). Suite completa yaw/pitch/roll: **18/18 PASS in 2.727s**.

---

## [Unreleased] - Retargeting Mocap Mixamo Autentico & Standard 21 Giunti Toes - 2026-11-28
### Aggiunto
- **Retargeting Mocap FBX Autentico (`falco3dgen/utils/mocap_retargeter.py`)**:
  - Risoluzione e caricamento automatico delle animazioni Mixamo FBX reali da `assets/animazioni_mixamo` (e fallback `assets/animazioni_mixaro`) tramite `find_authentic_mocap_clip()`: `idle` (`Idle.fbx`), `walk` (`Walking.fbx`), `run` (`Fast Run.fbx`), `jump` (`Jumping.fbx`), `wave` (`Salute.fbx`), `spin` (`Picking Up.fbx`), mantenendo `crouch.bvh` per lo squat profondo ($\Delta Z > 0.12 H$).
  - Mappatura omnicomprensiva degli alias di retargeting in `BONE_ALIAS_MAP` per le 30 falangi delle dita (`mixamoriglefthandthumb1`, ecc.) e per `LeftToes`/`RightToes` (`mixamoriglefttoebase`/`mixamorigrighttoebase`).
  - Pulizia rigorosa delle action FBX importate temporaneamente da Blender (`act.user_clear()`, `bpy.data.actions.remove(act)`), prevenendo contaminazioni nel file glTF finale ed esportando esattamente le sole 8 clip NLA richieste.
- **Supporto Standard a 21 Giunti Primari Mecanim & Foot Roll (`falco3dgen/rigging/hand_face_rig.py`, `blender_rig_pipeline.py`, `rig_and_animate.py`, `app.py`)**:
  - `append_humanoid_toe_bones()`: espansione non distruttiva che appende `LeftToes` e `RightToes` come figli di `LeftFoot` e `RightFoot`, con posizionamento accurato al suolo e orientamento concorde a `facing_axis`.
  - Parametro `--include_toes` nella pipeline Blender, integrato in `build_humanoid_armature()` e `augment_humanoid_armature_hands_face()`.
  - Esposizione di `include_toes` negli endpoint REST `/api/rig_animate_export` e `/api/rebake_animation`.
- **Test Unitari e Validazione**:
  - `test_append_humanoid_toe_bones` in `tests/test_phase_e_hands_face_blendshapes.py`: 4/4 PASS in 6.085s.
  - Suite di regressione mocap/rigging in container Docker (`test_phase3_mocap_animations`, `test_phase_g1_clip_integrity`, `test_phase_g2a2_yaw_normalization`, `test_r0_fix2`, `test_r0_fix3`, `test_phase_g0b`, `test_defect_2b`): **30/30 PASS (100% OK, 1 skipped) in 168.793s**.

---

## [Unreleased] - G2a-2: Normalizzazione Yaw, Pitch Sagittale e Baricentro (Filo a Piombo) - 2026-11-28
### Aggiunto
- **Normalizzazione Yaw (`estimate_mesh_yaw_and_matrix()` in `falco3dgen/rigging/curve_skeleton.py`)**:
  - Stima angolo yaw orizzontale (rotazione attorno a Z) tramite PCA 2D sul core cilindrico del tronco (0.28–0.68 H, raggio ≤ 0.22 H centroide-relativo, rotationally invariant).
  - Guardia simmetria radiale: se rapporto anisotropia < 1.15, nessuna correzione yaw (cilindri, sfere, prop radiali).
  - Dead zone 2°: se |yaw| < 2.0°, nessuna correzione (evita rumore su mesh già allineate).
  - Ri-esecuzione del rilevamento fronte (`detect_facing_direction_with_meta`) DOPO la normalizzazione yaw per accuratezza su mesh ruotate.
  - Costruzione matrice 4×4 `mesh_raw_to_canonical` = Scale(s) @ RotX(pitch_corr) @ RotZ(total_rot) @ Translate(-cx, -cy - plumb_y, -zmin) con inversa `canonical_to_mesh_raw`.
- **Normalizzazione Pitch Sagittale e Baricentro / Filo a Piombo (`estimate_mesh_pitch_and_sagittal_balance()` in `falco3dgen/rigging/curve_skeleton.py`)**:
  - Rileva l'inclinazione corporea/dorsale dovuta a camera tilt/prospettiva singola immagine (slope piano suole piedi e vettore piedi-cranio).
  - Corregge pitch hyperextension/backward lean rotando intorno ad asse X (clamp a 18° max, dead-zone 2°).
  - Allinea l'asse di gravità/filo a piombo sagittale (centratura Y rispetto al baricentro medio piedi-bacino), riducendo tilt e delta Y (es. `cava_v2` spine tilt ridotta da 11.09° a 1.76°, sole slope a -0.70°).
  - Sincronizzazione precisa millimetrica di `transform_meta["center_y"]` per garantire coerenza con editor scheletro e test di coordinate (<= 2 mm).
- **Propagazione nella pipeline**:
  - `CurveSkeletonExtractor.extract()` include `yaw_deg`, `yaw_correction_deg`, `yaw_confidence`, `is_radial_symmetry`, `yaw_noop`, `pitch_deg`, `pitch_correction_deg`, `pitch_noop`, `plumb_y_offset`, `mesh_raw_to_canonical`, `canonical_to_mesh_raw` nel dizionario di ritorno.
  - `RiggingEngineV2.process_mesh()` propaga tutti i campi yaw e pitch nel risultato.
  - `rig_and_animate.py` estrae `yaw_correction_deg` e `pitch_correction_deg` dal risultato engine e li passa come argomenti CLI `--yaw_correction_deg` e `--pitch_correction_deg` a Blender.
  - `blender_rig_pipeline.py` applica la correzione yaw come rotazione Z PRIMA del rilevamento fronte, e pitch X + plumb shift DOPO, registrando i campi in `transform_meta`.
- **Test unitari (`tests/test_phase_g2a2_yaw_normalization.py`)**: 14 test (4 classi): recupero yaw su T-pose sintetica a 0°/±15°/±35°/±45°/±60° (errore < 2.5°), guardia radiale su cilindro, stima pitch con test di rotazione su X, guardia no-op su quadrupedi/modelli verticali, invertibilità matrice (< 1e-10), stabilità facing post-yaw, fallback su pochi vertici, completezza chiavi output, propagazione in `extract()`.
### Modificato
- `falco3dgen/rigging/curve_skeleton.py`: aggiunte funzioni `estimate_mesh_yaw_and_matrix()` ed `estimate_mesh_pitch_and_sagittal_balance()`; `extract()` ora include campi yaw e pitch nel risultato.
- `falco3dgen/rigging/engine.py`: propagati campi yaw e pitch nel dizionario di ritorno di `process_mesh()`.
- `falco3dgen/utils/rig_and_animate.py`: estratti `yaw_correction_deg` e `pitch_correction_deg` da `engine_res`, passati via CLI a Blender, registrati in manifest.
- `falco3dgen/utils/blender_rig_pipeline.py`: aggiunti argomenti `--yaw_correction_deg` e `--pitch_correction_deg`, applicazione rotazione yaw in `import_and_prepare_mesh()` prima del facing detection, rotazione pitch e shift baricentro sagittale dopo il facing, sincronizzazione di `center_y` in `transform_meta`.

---

## [Unreleased] - Migrazione Namespace pixal3d → falco3dgen - 2026-11-28
### Modificato
- **Migrazione Namespace (`pixal3d/` → `falco3dgen/`)**: Rinominato il package principale da `pixal3d/` a `falco3dgen/`. I commit `c3eaed9` e `b34c226` accorpano la rinomina del package e l'aggiornamento di import su pipeline, data_toolkit e suite di test, assieme all'aggiunta delle specifiche standard in `docs/standard_animation/`. Nessuna modifica algoritmica a rigging, stima giunti o template è stata introdotta in questi commit.
- **Baseline Test Unitari Post-Rinomina**: Eseguita suite completa (73 test) su container `falco3d-pipeline`: 69 test superati, 2 falliti per debito preesistente confermato identico sul tag `pre-rename` (`test_multiview_coherence_and_all_clips` e `test_phase_f1_topology_sanitization`), 2 test d'ambiente non eseguibili nel container backend (`test_e2e_browser` legacy e `test_rigging_metrics`). La suite mirata richiesta (`test_phase_g0b_*`, `test_phase3_*`, `test_r0_*`) registra 12/12 PASS (100%).

---

## [Unreleased] - R0 Fix-3: Sincronizzazione Coordinate Editor Scheletro & Blocco REST Studio - 2026-11-28
### Aggiunto & Corretto
- **Contratto Trasformazione `transform_meta` & Scene Graph glTF (`pixal3d/utils/blender_rig_pipeline.py`, `rig_and_animate.py`, `app.py`, `engine.py`, `skeleton_templates.py`, `skeleton_graph.py`)**:
  - Propagato `transform_meta` (`center_x`, `center_y`, `min_z`, `scale`, `target_height`, `facing_flipped_180`) nei manifest `{unity,blender}` e nelle risposte `/api/rig_animate_export` e `/api/rebake_animation`.
  - Adottato `loaded.to_mesh()` per preservare le trasformazioni dei nodi nel scene-graph glTF e vincolati `Head.tail`/`Foot.tail` entro `[z_min + 0.005*H, z_max]`.
- **Sincronia Overlay & Pausa Automatica Studio (`index.html`)**:
  - Introdotte `applyTransformMetaToSkeletonGraph()` (`coordinate_space="blender_normalized"`), `getViewerMeshGlbPath()` e `_pauseViewerToRestPose()` (rimozione `autoplay`, pausa e reset su REST pose `animationName=""`, `currentTime=0` all'ingresso in Studio).
- **Test & Verifiche (`tests/test_r0_fix3_editor_coords.py`, `tests/test_r0_fixes_chrome_e2e.js`)**:
  - Regressione Python post-clamp in Docker: **`10/10 OK` (`106.854s`)** (`test_r0_fix3_editor_coords` `2/2`, `test_r0_fix2_graph_provenance` `3/3`, `test_phase4_skeleton_editor` `4/4`, `test_defect_2b_bind_pose` `1/1`).
  - Chrome Web UI E2E (`fix3_editor_coords` su `CanonTPose`, `BronzeKnight_AnimGLB`, `RobotMV_AnimGLB` e post-export `Fix3_TransformSync`): scarto overlay **`0.049–0.056 px`** (`<= 1 px`), `maxOutsideMm = 0.0 mm`, `paused = true`, `autoplay = false`, `0` errori console.
  - Unity 6 `6000.5.4f1` URP su asset reale riesportato da Chrome con codice Fix-3 (`BronzeKnight_Fix2_Humanoid`, `transform_meta` presente): **`OK` (`mapped=52, clips=8, ForearmTwist=5.25°, HandDownUp=0.05°, legacy90x=0.06°`)**.

---

## [Unreleased] - R0 Fix-2: Provenance Grafo Scheletro, Invalidazione Stato Stale & Guardia Conflitti `400` - 2026-11-28
### Aggiunto & Corretto
- **Provenance in `SkeletonGraph` (`pixal3d/rigging/skeleton_graph.py`, `engine.py`, `skeleton_templates.py`)**: Aggiunto il campo `provenance` (`origin: "auto" | "edited"`, `template`, `rig_mode_at_propose`, `source_glb`) con passaggio automatico a `"edited"` in `_mark_modified()` e ripristino negli snapshot Undo/Redo.
- **Invalidazione Frontend & Guardia Conflitti Backend (`index.html`, `pixal3d/utils/rig_and_animate.py`, `app.py`)**:
  - `syncRigModeUI()` invalida `activeSkeletonGraph` su cambio verso modalità incompatibile (`auto -> humanoid` nella stessa sessione riproduce correttamente il percorso Mecanim a 52 ossa senza trascinare grafi `quadruped` stale).
  - `/api/rig_animate_export` restituisce HTTP `400` esplicito su conflitto tra `rig_type` esplicito e grafo `origin="auto"`, mentre per grafi `origin="edited"` dall'utente registra `graph_override` esplicito nei manifest `{unity,blender}`, nei warning e nei toast UI (Regola 8).
- **Test & Verifiche (`tests/test_r0_fix2_graph_provenance.py`, `tests/test_r0_fixes_chrome_e2e.js`)**:
  - `7/7 OK` in Docker (`test_r0_fix2_graph_provenance` `3/3` + `test_phase4_skeleton_editor` `4/4`).
  - Chrome Web UI E2E (`BronzeKnight_Fix2_Humanoid`, `0` errori console) -> `template_type="humanoid"`, `52` ossa, `8` clip, `rig_integrity.passed=true`.
  - Unity 6 `6000.5.4f1` URP: **`OK` (`mapped=52, clips=8, ForearmTwist=5.25°, HandDownUp=0.05°, avatarHuman=true`)**.

---

## [Unreleased] - R0 Fix-1: Router Sagittale, Fusione Suole & Criterio Strutturale Fusti - 2026-11-28
### Aggiunto & Corretto
- **Piano Approvato Fase R (`docs/plans/phase-r-rig-animation-studio.md`)**: Documentati architettura RigSpec/worker Blender/viewport Three.js (`R1a/R1b/R1c` + fetta verticale sottile), controlli di parità FK/IK, analisi capacità clip sintetiche `R3a`, sicurezza endpoint e piano a fette con cancelli visivi.
- **Router Indipendente da Apertura Braccia & Conteggio Strutturale Fusti (`pixal3d/rigging/curve_skeleton.py`, `pixal3d/rigging/riggability_checker.py`)**:
  - `pitch` ancorato allo span sagittale `max(extents[1], extents[2]) / 44` (pavimento `max(extents) / 88`) con raggio NMS continuo, impedendo ai T-pose larghi (`W_x > H_z`) di degradare la risoluzione plantare.
  - Introdotte `fuse_sole_ground_tips()` (`|dx| <= 0.16 * H` entro la medesima componente plantare `z_rel <= 0.18 * H`), il conteggio strutturale `num_lower_shafts` nella banda `[0.06 H, 0.18 H]` (`>= 4` voxel, `>= 2` strati Z, `>= 3` fusti richiesti dalla Regola #2 neutralizzando la soglia a rasoio `0.22 H`) e `extents[1]` (profondità `Y`) al posto di `max(X, Y)` nella Regola #1b (`5` costanti dichiarate, `0` ritarature sugli held-out).
- **Nuovi Test Permanenti (`tests/test_phase_g2a1_orientation_and_router.py`, `tests/test_r0_fixes_chrome_e2e.js`)**:
  - `test_08_r0_fix1_five_glb_control_cases` (5 casi `.glb` di controllo) e `test_09_r0_fix1_grid_phase_robustness` (invarianza per traslazione e scala a frazioni `(0, 0.25, 0.5, 0.75)` del `pitch` su `BronzeKnight`, `CanonTPose`, `CanonAPose`, `HandOnHip`, `QuadrupedDog`, `Centaur`).
  - Scenario `fix1_knight_auto` in `tests/test_r0_fixes_chrome_e2e.js` su Chrome Web UI (`http://localhost:7860`).
### Verificato
- **Unit Suite Docker**: `test_branch_classification.py` (`15/15` tuning + `4/4` held-out), `test_phase_g2a1_orientation_and_router.py` (`9/9 OK`), `test_phase4_skeleton_editor.py` (`4/4 OK`), `test_defect_2b_bind_pose` + `test_phase_g0b_rig_integrity_gate` + `test_phase_g1_clip_integrity` (`7/7 OK`).
- **Chrome Web UI (`BronzeKnight_Fix1_Auto`, `auto` senza `force_humanoid`) & Unity 6 (`6000.5.4f1`)**: UI/manifest `humanoid` 19 ossa + `8` clip (`0` errori console; gate segnala onestamente `animated_mesh_tearing_gt10x` 37 edge del debito G2b). Unity 6 `OK` su `RobotTurnaround_MV_290096` (`mapped=52, clips=8`) e `PhaseF_F1_Unity_Humanoid` (`mapped=52`).

---

## [Unreleased] - Fix Difetto 2B: Preservazione Bind Pose REST in Export FBX / Unity / GLB / `.blend` - 2026-11-27
### Aggiunto & Corretto
- **Bind Pose FBX & GLB Fedeli alla Posa REST della Mesh (`pixal3d/utils/blender_rig_pipeline.py`, `tests/unity/Falco3DGenAssetPostprocessor.cs`)**:
  - Confermato tramite A/B in Blender 5.2 + Unity 6 (`6000.5.4f1`) che Unity inizializza i `Transform` del prefab valutando `AnimStack[0]` a `t=0` (`idle`), ignorando `Lcl Rotation` se non è preceduto da uno stack di bind pose.
  - `export_outputs()` esporta `.glb` con `export_rest_position_armature=True`, poi per il solo `.fbx` antepone temporaneamente una traccia NLA 2-frame `__Falco_BindPose__` (REST identity) + `rest=True` sui `LimbNode`, ripristinando stato NLA/Action prima di salvare `.blend`. `Falco3DGenAssetPostprocessor.cs` filtra `__Falco_BindPose__` in `OnPreprocessAnimation()` mantenendo esattamente le 8 clip e 52 ossa Mecanim.
- **Test Permanente & Documentazione (`tests/test_defect_2b_bind_pose.py`, `docs/state/UNITY-CHECKLIST.md`, `docs/state/11-LIMITI-NOTI-E-DEBITO.md`)**:
  - Aggiunto test permanente `test_defect_2b_bind_pose.py` su `CanonTPose`, `CanonAPose` (che resta in A-pose senza forzatura a T) e `BronzeKnight` (`<= 1.0 mm`, `<= 3.0°`).
  - Rimisurate le 7 baseline G0 post-2B in Unity 6 (`BronzeKnight -0.53°` bind `2.46°`, `CanonTPose -1.98°` bind `0.22°`, `CanonAPose -43.06°` bind `75.49°`), sostituita la copia C# inline in `UNITY-CHECKLIST.md` con link canonico a `tests/unity/Falco3DGenAssetPostprocessor.cs`, e registrati in `11-LIMITI-NOTI-E-DEBITO.md` il fallimento noto `real_dense_203k` (Regola 7), i criteri `G2b` per il Difetto 2A (`UpperArm.head -178 mm`) e il backlog Fase H (`proc_bird`, quadrupede compatto).
### Verificato
- `test_defect_2b_bind_pose.py` (`OK`), `test_phase_g2a1_orientation_and_router.py` + `test_branch_classification.py` + `test_phase4_skeleton_editor.py` (`11/11 OK`), `test_phase2a2_unified.py` + `test_phase2_humanoid_quality.py` (`OK`), Chrome Web UI (`BronzeKnight_2B_Verify`, `BronzeKnight_2B_Humanoid`, `0` errori console app), Unity 6 `6000.5.4f1` (`Animator.enabled=false` + `test_phase_g0_unity_metrics.ps1` su 7 modelli).

---

## [Unreleased] - Fase G2a-1: Orientamento Esplicito `up_axis`, Fronte Caviglia, Fallback `legacy_bbox` Visibile & Ricalibrazione Router - 2026-11-26
### Aggiunto & Corretto
- **Orientamento Esplicito & Guardia Stretta Anti-Z-Up (`app.py`, `pixal3d/rigging/curve_skeleton.py`, `pixal3d/rigging/engine.py`)**:
  - Aggiunto `"up_axis": "Y"` al sidecar `.meta.json` (`_write_extract_sidecar`) e lettura diretta in `RiggingEngineV2` (`orientation_source: "pipeline_meta" | "gltf_spec" | "heuristic_zup_guard"` + warning).
  - La guardia anti-Z-up sui soli GLB caricati via `/api/upload_glb` non ruota male creature lunghe orizzontali Y-up (verificato su 6 casi procedurali: serpente, coccodrillo, drago centrati e poggiati a terra).
- **Rilevamento Fronte Caviglia, Confidenza & Override Manuale (`curve_skeleton.py`, `blender_rig_pipeline.py`, `rig_and_animate.py`, `app.py`, `index.html`)**:
  - Fascia caviglia a due livelli (`6.5..14% H` con `n >= 20`, fallback `7.5..30% H`) in `detect_facing_direction_with_meta()` con `facing_confidence`, `facing_source`, `facing_low_confidence`, `facing_warning` (risolve l'inversione sulla statua `real_fixture_object` con `0` regressioni sugli 8 non-umanoidi) e toggle manuale `#flip-facing-check` (`flip_facing` API + `--flip_facing` Blender). Documentato che il rilevamento presuppone `|yaw| <= 10°` (Homer `-35°` da riverificare dopo `G2a-2`).
- **Visibilità Fallback `legacy_bbox` & Ricalibrazione Principiata Router (`riggability_checker.py`, `blender_rig_pipeline.py`, `index.html`)**:
  - Esposti nel manifest e nei toast UI `rig_engine: "v2" | "legacy_bbox"` e `rig_engine_fallback_reason` su ogni ripiego su `build_humanoid_armature()`.
  - Aggiunti criteri **B1** (span laterale X su centauro vs quadrupede) e **B3** (anti-vicolo cieco su basi fuse con `alternatives=["static_export","rigid_prop","skeleton_studio"]` e sottotipo provvisorio `fused_base_humanoid_upper`), scartato **B2**, **4/4 held-out** preservati. Aggiornato `test_branch_classification.py` al percorso `.glb` di produzione (`19/19 OK`; il `19/19` precedente era su `Trimesh`).
- **Script Unity `$env:TEMP`, Documentazione & Licenze (`tests/test_phase_g0_unity_metrics.ps1`, `assets/mocap/LICENSES.json`, `docs/state/UNITY-CHECKLIST.md`)**:
  - Spostato il progetto temporaneo Unity in `$env:TEMP` fuori dal bind-mount del GC Docker; aggiunto `assets/mocap/LICENSES.json` (`CC0-1.0` procedurale, `cmu_mocap_used: false`); annotate note storiche su `Homer` (`207,146` vertici, `48.69°` bug d'indice con origine non riprodotta, skinning difettoso G0b).
### Verificato
- **Unit Suite Docker**: `test_phase_g2a1_orientation_and_router.py` (**7/7**), `test_branch_classification.py` (**19/19** su `.glb`), `test_phase4_skeleton_editor.py` (**4/4**), `test_phase2a2_unified.py` (**OK**), `test_phase2_humanoid_quality.py` (**OK** con nota trasparente su `real_dense_203k`: `0.0%` precedente su `legacy_bbox` → `strict=8.437%, torso=6.2%, crouch=10.857x` con V2 Z-up).
- **Chrome Web UI (`G2a1_Chrome_Verify`) & Unity 6 (`6000.5.4f1`)**: UI/manifest verificati con `0` errori console applicativi (`up_axis="Y"`, `orientation_source="gltf_spec"`, `rig_engine="v2"`, `52` ossa, `8` clip); `Paperino` scende in Unity 6 da `Forearm Twist bind L=118.68°` (max `96.16°`) a **`-8.40°` bind** (max `14.91°`).

---

## [Unreleased] - Fase G1: Integrità delle 8 Clip (`all_standard`), Preservazione 52 Ossa/Blendshapes in Re-Bake & Verifica Unity 6 - 2026-11-26
### Aggiunto & Corretto
- **Default `all_standard` Unificati (`app.py`, `index.html`, `pixal3d/utils/rig_and_animate.py`, `pixal3d/utils/blender_rig_pipeline.py`)**:
  - Sostituito il default/fallback `"walk"` con `"all_standard"` su `/api/rig_animate_export`, `/api/rebake_animation`, `rebakeAnimation()` in `index.html`, `run_rig_and_animate()` e `--animation` in `blender_rig_pipeline.py`.
  - `/api/rebake_animation` e `rebakeAnimation()` inoltrano `include_fingers` e `include_face_rig`; il ramo `rebake_only` preserva `bones`, `finger_bones`, `face_bones`, `extra_bones`, `blendshapes`, `mocap_license` e `bounds` studio in `export_outputs()`.
  - Aggiunta guardia `.active` in `tests/test_phase_g0_unity_metrics.ps1` affinché il daemon GC `/app/tmp` non rimuova la directory vuota dei report durante il Pass 1 Unity.
- **Test & Verifiche E2E (`tests/test_phase_g1_clip_integrity.py`, `tests/test_phase_f_lite_chrome_e2e.js`)**:
  - **`13/13` unit test verdi** in `falco3d-pipeline` (`41.299s`), inclusa la catena end-to-end default `all_standard` + `--rebake_only` su 52 ossa + 5 blendshapes (`8` clip in `.glb`, `8` tracce NLA in `.blend`).
  - **Chrome Web UI E2E (`g1_all_clips_rebake`)**: verificati i selettori di default su `all_standard`, `8` clip su `<model-viewer>`, `9` bottoni su `#viewer-anim-switcher`, `52` ossa + `30` finger + `3` face + `5` blendshapes e `rig_integrity.passed=true` (`0` errori console).
  - **Unity 6 (`6000.5.4f1` URP)**: `OK PhaseG1_AllClips_Check` con `mapped=52`, **`clips=8`**, `ForearmTwist=16.33° (delta=11.29°)`, `HandDownUp=0.25°`.

---

## [Unreleased] - Fase G0b: Gate Hard-Fail Integrità Rig & Deformazione Animata, Trasparenza `force_humanoid` - 2026-11-26
### Aggiunto & Corretto
- **Gate Post-Skinning/Animazione `compute_rig_deformation_integrity()` (`pixal3d/utils/blender_rig_pipeline.py`)**:
  - Controlla automaticamente (sia su `action` diretta sia su strip NLA `all_standard`, in export normale e `--rebake_only`): stretch animato degli edge (`p99 <= 1.80`, `edges_over_5x_pct <= 0.25%`, non-tearing `!(max > 12.0 && edges>10x >= 10)`), contaminazione testa↔arti distali (`head_arm_bleed_pct <= 3.0%` su colonna cranica centrale `z >= 72% H` per `LowerArm/Hand`/dita), collasso caviglie bilaterali (`ankle_separation_pct >= 3.0%`), split bilaterale di una stessa componente gamba sotto `25% H` (`max_leg_component_lr_split_pct < 15.0%`) e distanza superficiale massima di arti/occhi (`max_peripheral_surface_dist_pct <= 4.2%`).
  - Esporta l'esito strutturato `rig_integrity` (`passed`, `status`, `errors`, `warnings`, `metrics`) in entrambi i manifest `{unity,blender}`.
- **Override Trasparenti `force_humanoid` & Segnalazione UI/API (`pixal3d/utils/rig_and_animate.py`, `app.py`, `index.html`)**:
  - `rig_type="humanoid"` non sovrascrive più silenziosamente `quality_gate_passed=true` né scarta `pose_analysis`, `auto_warnings`, `auto_recommended_rig_type` e `requires_skeleton_editor`; imposta `forced_override=true` e, in caso di `rig_integrity.passed=false`, forza `quality_gate_passed=false` emettendo toast esplicito `⚠️ Integrità rig non superata (...)`.
- **Suite Test & E2E Chrome (`tests/test_phase_g0b_rig_integrity_gate.py`, `tests/test_phase_f_lite_chrome_e2e.js`)**:
  - `11/11 OK` in `falco3d-pipeline` (`test_phase_g0b_rig_integrity_gate` 4/4 + `test_phase_g0_metrics_contract` 4/4 + `test_phase3_mocap_animations` 3/3).
  - Chrome Web UI E2E (`http://localhost:7860`): `PhaseG0b_Homer_Rig` (`--expect-integrity-fail`) verificato `rig_integrity.passed=false`, `quality_gate_passed=false` e toast UI visivo; `PhaseG0b_Knight_Rig` (single-view pre-G2/G5) intercettato onestamente (`max=45.62x`, `periph=4.54%`); `PhaseG0b_RobotMV_Pass` (`rebake_integrity_pass`) verificato **`rig_integrity.passed=true`** (`p95=1.0569x`, `p99=1.2363x`, `edges_over_10x=0`, `head_arm_bleed=0%`, `0` errori console).

---

## [Unreleased] - Fase G0: Metriche Affidabili Unity 6, Rietichettatura Twist Storici & Licenze Mocap - 2026-11-26
### Aggiunto & Corretto
- **Verificatore Unity 6 Name-Based (`tests/unity/FalcoPhaseGUnityVerifier.cs`, `tests/unity/Falco3DGenAssetPostprocessor.cs`, `tests/test_phase_g0_unity_metrics.ps1`)**:
  - Sostituito il lookup posizionale (`muscles[44]` / `muscles[53]`, che in Unity `HumanTrait.MuscleName` corrispondono a `Left/Right Hand Down-Up` `[-80°, 80°]`) con ricerca esplicita per nome su `"Left/Right Forearm Twist In-Out"` (`[43]`/`[52]`, `[-90°, 90°]`) e `"Left/Right Hand Down-Up"` separati, protocollo batch a 2 passaggi con clone del template Pass-1 per prevenire `uds_commit filesystem error`, e hard-fail se `!avatar.isHuman`.
  - Rietichettati i valori storici `21.23°`, `20.04°`, `48.69°` e `0.0839°`/`0.0853°` in [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md) e nel `CHANGELOG` come `legacyHandDownUp90x` (`muscles[44]/[53]*90°`).
  - Rimisurati in Unity `6000.5.4f1` tutti e 7 i modelli di riferimento (`avatarValid=true`, `avatarHuman=true`, `mappedBones=52`), evidenziando `Forearm Twist In-Out = 5.62°..20.48°` su 6 modelli e un picco asimmetrico reale **`96.16°` (`Δ=69.26°`) su `Paperino_52` (sinistro)**.
- **Metrica Foot Sliding Nello Spazio Mondo & Licenze Oneste (`tests/test_phase_g0_metrics_contract.py`, `pixal3d/utils/mocap_retargeter.py`, `assets/mocap/index.json`, `docs/state/10-LICENZE-E-DIPENDENZE.md`)**:
  - Definita `compute_world_space_foot_sliding()` per clip in-place (`y_world = y_local - v_walk * t`) e chiarito che le 8 clip attuali in `assets/mocap/` sono sintetiche procedurali (`CC0-1.0`) e **non** registrazioni CMU reali; riportati i termini ufficiali CMU (uso libero anche in prodotti commerciali, vietata la rivendita diretta dei dati anche convertiti, citazione `NSF EIA-0196217`).

---

## [Unreleased] - Fase F-lite: Sanitizzazione Topologica (F1), Resilienza 3-Tier (F2, Hardening Preventivo), Quality Gate & Telemetria (F3) - 2026-11-26
### Aggiunto & Corretto
- **F1 – Sanitizzazione Topologica Pre-UV (`pixal3d/utils/aaa_pbr_baker.py`, `tests/test_phase_f1_topology_sanitization.py`)**:
  - Introdotta `_sanitize_cumesh_topology()` (Approccio 1A: `remove_duplicate_faces`, `repair_non_manifold_edges`, `remove_small_connected_components(1e-5)`, `remove_degenerate_faces`, `unify_face_orientations`, guardia `mesh.num_faces == 0` prima di `uv_unwrap()`) su entrambi i rami `remesh=True` e `remesh=False`, omettendo `fill_holes()` post-riparazione perché il benchmark A/B su Paperino iniettava `236` sliver `zero_area`. Aggiunto inoltre in Step 7 il filtro post-unwrap (`double_areas >= 2e-12`) per scartare i 2–3 triangoli zero-area creati dallo sdoppiamento UV prima dell'assembly `Trimesh`.
  - Verificato su Paperino in Blender (`bad_normals=0`, `bad_tangents=0`, `max_seam_weight_diff=0.0`, `max_seam_deformed_gap_m=0.0`) e su **Unity 6 (`6000.5.4f1` URP)** (`PhaseF_F1_Unity_Humanoid_unity.fbx`, `allPassed=true`: `Universal Render Pipeline/Lit`, 4×4096 `anisoLevel=8`, `208,542` vtx/norm/tan, `badNormals=0`, `badTangents=0`, `mappedHumanBones=52`, `blendShapeCount=5`, `97,680` seam pairs con `maxSeamWeightDiff=0.0` e `maxSeamDeformedGapM=0.0`).
- **F2 – Resilienza Baker GPU AAA a 3 Tier & Fault-Injection Gated (*Hardening Preventivo*) (`app.py`, `pixal3d/utils/aaa_pbr_baker.py`, `docker-compose.yml`, `tests/test_phase_f2_baker_resilience.py`)**:
  - **Nota esplicita**: i crash non-OOM su Dual Contouring `remesh=True` non sono stati riprodotti empiricamente; F2 è pertanto introdotto come **hardening preventivo** contro futuri OOM o guasti di remeshing/UV.
  - Introdotta `_extract_mesh_with_resilience()`: `Tier 1 (4096px AAA)` → 1 ritentativo a `4096px` su OOM dopo `_release_host_ram()` → `Tier 2a (2048px AAA)` su secondo OOM → `Tier 2b (no-remesh 4096px)` su `BakerRemeshError`/`BakerUVError` o OOM in remesh → `Tier 3 (o_voxel)` con marcatura esplicita `fallback_albedo_approx` su normal/AO.
  - Aggiunto meccanismo di fault-injection sicuro (`FALCO_BAKER_FAULT_INJECT=oom_4096|remesh_error|tier3_ovoxel` attivo **solo** con `FALCO_ALLOW_TEST_FAULT_INJECT=1`, entrambi OFF di default in `docker-compose.yml`) ed esposti `fault_injection_active` / `fault_injection_mode` su `GET /app_config`.
- **F3 – Quality Gate a 2 Livelli, Sidecar `.meta.json`, `/api/extract_meta` & Badge UI (`pixal3d/utils/aaa_pbr_baker.py`, `app.py`, `pixal3d/utils/rig_and_animate.py`, `index.html`, `tests/test_phase_f3_quality_gate_and_meta.py`)**:
  - `validate_extracted_glb()`: blocco hard-fail (`QualityGateError` propagato in toast UI `GLB scartato: ...`) su vertici `NaN/Inf`, mesh vuota o `baseColorTexture` mancante; warning non bloccanti su `zero_area_faces`, UV e risoluzione.
  - Scrittura sidecar `<glb>.meta.json`, endpoint `GET /api/extract_meta` protetto da `_resolve_glb_input()` (`allowed_roots`, blocco `../` e symlink esterni, mappatura sicura cache `/tmp/gradio/<hash>/...` -> `TMP_DIR/...` e rifiuto `ValueError`/HTTP `400` su file `/tmp/gradio/` orfani senza copia canonica in `TMP_DIR`), propagazione completa nei manifest `exports/<nome>/{unity,blender}/<nome>_manifest.json` (con `extraction_report="unavailable"` esplicito se sidecar scaduto/non trovato) e UI `#baker-status-badge` + `#fault-inject-banner` (nessun preset `Game Ready`/`Light/Prop` aggiunto).

### Verificato
- **Unit Test Docker (`falco3d-pipeline`)**: suite completa F1+F2+F3+regressioni (`21/21 OK` in `62.769s`), inclusi test di sicurezza traversal/symlink, rifiuto file `/tmp/gradio/` orfano senza copia in `TMP_DIR` e verifica `status="ok"`/`zero_area_faces=0`.
- **Collaudo E2E Web UI Chrome (`tests/test_phase_f_lite_chrome_e2e.js`, `http://localhost:7860`) & Unity 6 (`6000.5.4f1` URP)**: scenari `tier1`, `tier1_humanoid` (badge pulito `"Baker AAA 4096px · Tier 1"` senza avvisi, `zero_area_faces=0`, 52 ossa, 5 blendshapes -> `allPassed=true` in Unity 6 URP), `oom_4096`, `remesh_error`, `tier3_ovoxel` e `missing_sidecar` tutti superati con `0` errori console/JS e verifica finale `fault_injection_active: false`.

### Fuori Perimetro
- Restano esplicitamente **fuori perimetro** della Fase F-lite i debiti già noti: `tests/test_metamorphic.py` (casi **Mirror** e **Vertex Noise** ancora in `FAIL`) e `Q10` (modalità 100% offline/air-gapped).

---

## [Unreleased] - Pulizia Rami Morti, GC/Quota `/app/tmp` & Allineamento Documentazione - 2026-11-26
### Rimosso & Pulito
- **Potatura Branch Remoto & Codice Morto (`app.py`, `index.html`, `pixal3d/`, `tests/`)**:
  - Eliminato il branch remoto obsoleto `origin/feat/universal-3d-pipeline` (sviluppo consolidato esclusivamente su `main`).
  - Rimossi i moduli, endpoint e file di configurazione non più utilizzati: `trellis2_image_to_3d.py` / `trellis2_texturing.py` (`trellis2_*`), le classi morte `FlowAB2*` / `_samplers_ab2` (mantenuto solo il redirect stringa legacy in `_apply_solver_mode()`), `lineart_detector.py` + `tests/test_lineart_detector.py`, `vis_utils.py`, il vecchio grafting distruttivo `pixal3d/anatomy/` + flag/toggle `refine_hands` (sostituito dalla Fase E non distruttiva), gli endpoint morti `/api/generate_multiview` e `/api/mocap/library`, `requirements-hfdemo.txt` e `pyrefly.toml`.

### Aggiunto & Risolto
- **Garbage Collection & Quota Disco Automatica su `/app/tmp` (`pixal3d/utils/tmp_storage_gc.py`, `app.py`)**:
  - Aggiunta la rimozione immediata in blocco `finally:` delle cartelle temporanee `tmp/rig_*` e `tmp/rebake_*` in `app.py`.
  - Introdotto `pixal3d/utils/tmp_storage_gc.py` con TTL automatico **`1800s` (30m)**, quota disco LRU **`1024 MB`** (isteresi `85%`), finestra protezione file recenti `180s` + `ActivePathRegistry`, pruning bottom-up delle directory vuote (fix bug `st_mtime`), sweep `/tmp/gradio` e demone `falco3d-tmp-gc` (startup sweep + ciclo `300s`).
  - Occupazione `/app/tmp` in produzione locale ridotta da **`2,683.32 MB`** -> **`875.3 MB`** allo startup -> **`403.74 MB`** dopo Chrome E2E (`0` nuove cartelle `rig_*`).
- **Allineamento Completo Documentazione (`docs/state/00..13`, `docs/state/UNITY-CHECKLIST.md`)**:
  - Aggiornati tutti i 14 documenti in `docs/state/` e `UNITY-CHECKLIST.md` allo stato reale del 26 Novembre 2026 su `main` (correzione path `pixal3d/`, rimozione simboli eliminati e falsi allarmi Path Traversal, registrazione Bug 13 risolto, 6 regole `GEMINI.md`, chiusura `Q1–Q9` con sola `Q10` aperta).

### Verificato
- **Unit Test & E2E Chrome (`falco3d-pipeline`, `http://localhost:7860`)**:
  - **`29` unit test** delle suite core/export/Fase A–E/MV + **`10` unit test** dedicati in `tests/test_tmp_storage_gc.py` tutti verdi (`OK`).
  - Test E2E Web UI Chrome Fase E (`PHASE_E_CHROME_E2E_OK`) superato con `0` errori console e `/app/tmp` stabile a `403.74 MB`.

---

## [Unreleased] - Fix Coerenza Multi-View (`pipeline_mv`), Azimut 90°/270°, Scheletro `Hips`/Volto & Export Tutte le 8 Clip - 2026-11-26
### Corretto & Aggiunto
- **Pipeline Multi-Vista (`app.py`, `pixal3d/utils/multiview_synthesizer.py`, `pixal3d/trainers/flow_matching/mixins/image_conditioned_proj.py`, `index.html`)**:
  - Caricati i 4 denoiser ufficiali multi-vista `*_mv` da `pipeline_mv.json` in `_get_or_create_mv_pipeline()` condividendo i decoder VAE a 0 MB VRAM idle e mantenendo la fusione uniforme di training (`visibility_beta=0.0`).
  - Corretta l'inversione azimut L/R (`Left=90°` Volto ◄, `Right=270°` Volto ►), aggiunto invio file grezzi multi-vista + `normalize_multiview_rgba_views()` in singolo passaggio con pulizia righelli/speck (`_clean_alpha_main_subject`), recupero alpha nero senza doppio matting, allineamento altezza verticale tra viste T-pose e clamp FOV MV `[0.18, 0.55]` rad.
- **Scheletro Naturale & Tutte le 8 Animazioni (`pixal3d/rigging/joint_estimator.py`, `pixal3d/utils/blender_rig_pipeline.py`, `index.html`, `docs/state/UNITY-CHECKLIST.md`)**:
  - Calibrato `_find_crotch_z()` nella fascia pelvica `[0.38, 0.56]*h` ignorando cavi/detriti alle caviglie (`0.311m` -> `0.779m` sul robot turnaround) e aggiunto `normalized_facing_axis="-Y"` per orientare sempre in avanti `Jaw`/`LeftEye`/`RightEye` e blendshape.
  - Aggiunto `_bake_procedural_humanoid_pack()` per emettere tutte le **8 clip** anche su fallback procedurale, isolamento solo traccia `walk` in `.blend`, switcher UI `#viewer-anim-switcher` con `Posa Base (T-Pose)` + 8 clip, fix display angolo turntable `360/maxF` e filtro clip `Key|*` + strip prefisso in `Falco3DGenAssetPostprocessor.cs`.
- **Verifiche (`tests/test_multiview_coherence_and_all_clips.py`, Chrome E2E, Unity 6 `6000.5.4f1`)**:
  - Unit suite (`11/11 OK` su MV coherence, Fase E, Fase 2 `hand_on_hip_19`); Chrome E2E (`MV_ROBOT_8CLIPS_CHROME_E2E_OK`: robot Front+Back+Left coerente fronte/retro, `259,498` vtx, `52` ossa, `8/8` clip UI/manifest, `0` errori console); Unity 6 `6000.5.4f1` (`allPassed=true`, `mappedHumanBones=52`, `blendShapeCount=5`, `clipCount=8`).

---

## [Unreleased] - Fase E: Mani 30 Ossa Non-Distruttive, Rig Facciale & Blendshapes - 2026-11-26
### Aggiunto
- **Mani 30 Ossa & Rig Facciale Non-Distruttivi (`pixal3d/rigging/hand_face_rig.py`, `pixal3d/utils/blender_rig_pipeline.py`)**:
  - Aggiunto `append_humanoid_finger_bones()` (30 ossa Mecanim `Left/Right` × `Thumb/Index/Middle/Ring/Little` × `Proximal/Intermediate/Distal` adattate al volume della mano senza tagliare la mesh, `refine_hands=False` preservato) e `append_humanoid_face_bones()` (`Jaw`, `LeftEye`, `RightEye`).
  - Aggiunto `compute_facial_blendshape_deltas()` / `apply_facial_blendshapes_to_mesh()` con 5 shape key/blendshape (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`), esportazione FBX `use_mesh_modifiers=False` quando presenti shape key e `export_morph=True` su GLB.
  - Aggiunti i toggle UI `#include-fingers-check` e `#include-face-check` (`index.html`) e i parametri API `include_fingers` / `include_face_rig` (`app.py`, `rig_and_animate.py`).
- **Verifiche (`tests/test_phase_e_hands_face_blendshapes.py`, Chrome E2E, Unity 6 `6000.5.4f1`)**:
  - `unittest`: **3/3 OK**; Chrome Web UI E2E (`PHASE_E_CHROME_E2E_OK`): `52` ossa, `30` finger bones, `3` face bones, `5` blendshape, `178,964` vtx invariati, `0` errori JS/console.
  - Unity 6 `6000.5.4f1` URP (`FalcoPhaseEHumanoidVerifier`): `allPassed=true`, `mappedHumanBones=52`, `blendShapeCount=5`, clip `walk` (`legacyHandDownUp90x [44]/[53]*90° = 21.23°`, etichettato erroneamente twist pre-G0; `spalle=45.54°`, `anche=6.18°`).

---

## [Unreleased] - Modale Nome Modello Obbligatoria & Export Strutturati `exports/<nome>/{unity,blender}/` - 2026-11-26
### Aggiunto & Migliorato
- **Cartelle Auto-Contenute `unity/` e `blender/` & Auto-Suffisso `_v2`, `_v3`, ...** (`pixal3d/utils/rig_and_animate.py`, `app.py`):
  - Ogni export ora crea `exports/<nome_modello>/unity/` (`*_unity.fbx`, `*_manifest.json`, `*_textures/`) e `exports/<nome_modello>/blender/` (`*_blender.blend`, `*_animated.glb`, `*_manifest.json`, `*_textures/`), con sanitizzazione sicura `sanitize_model_name()` e versionamento automatico `_v2`, `_v3`, ... (`resolve_unique_export_dir()`) in caso di omonimia.
  - Aggiornati `_export_url()`, `/api/models` (scansione ricorsiva via `os.walk`) e `_resolve_glb_input()` in `app.py`.
- **Modale Obbligatoria Nome Modello in Web UI** (`index.html`):
  - Aggiunta `#export-name-modal` (`promptExportModelName()`) su `#rig-btn`, `#rebake-anim-btn` e all'avvio di `startOneClickPipeline()`, con pulsante *Conferma ed Esporta* disabilitato finché non viene inserito un nome valido e download nominati `<modello>_unity.fbx` / `<modello>_blender.blend`.
- **Verifiche (`tests/test_export_organization_and_modal.py`, Chrome Web UI E2E)**:
  - `unittest`: **8/8 OK** (`test_export_organization_and_modal.py`, `test_aaa_export_quality.py`, `test_phase_a_vram_hands_semaphore.py`).
  - Chrome Web UI E2E (`0` errori JS/console): verificato blocco conferma su input vuoto, creazione `exports/ModalHero_*/{unity,blender}/`, auto-suffisso `_v2` su secondo export omonimo e visibilità in `/api/models`.

---

## [Unreleased] - Ripristino Qualità AAA: Export PBR+AO 4K Bit-Exact, Tangenti Unity 4K URP, Default `1536` & `NAF 1024` `bf16` - 2026-11-26
### Corretto & Migliorato
- **Export Blender 4K Bit-Exact, AO & Tangenti (`pixal3d/utils/blender_rig_pipeline.py`)**:
  - Sostituita la riscrittura via buffer temporaneo `bpy.data.images.new(..., alpha=False)` (causava drift sRGB lineare fino a `0.902`) con `img.save()` diretto in `_export_bpy_image_as_png()` (**`max_diff = 0.0`** su `_albedo.png`).
  - Estratta e preservata **`Material_0_ao.png`** (`glTF Material Output -> Occlusion`): ricollegata al `.glb`, copiata in `exports/<prefix>_textures/` e cablata non distruttivamente (`Falco3DGen_AO_Multiply` `MULTIPLY 0.50`) SOLO in `setup_studio_scene_for_blend()` dopo gli export GLB/FBX.
  - Sostituiti i cicli su vertici con `mesh_obj.data.transform(Matrix...)` in `import_and_prepare_mesh()` per preservare le split normals custom anche dopo la rotazione `+Y→-Y`, e abilitati `export_normals=True, export_tangents=True` (GLB) + `mesh_smooth_type="FACE", use_tspace=True` (FBX MikkTSpace).
- **Ripristino Default `1536` & `NAF 1024` in `bfloat16` (`app.py`, `index.html`, `pixal3d/trainers/flow_matching/mixins/image_conditioned_proj.py`)**:
  - Esposto `gpu_vram_gb` in `GET /app_config`; su GPU ≥ 12 GB (RTX 5070 Ti `15.89 GB`), la Web UI imposta **`1536`** di default e `_run_naf_upsample()` esegue `NAF 1024×1024` sotto `torch.amp.autocast("cuda", dtype=torch.bfloat16)` con offload CPU immediato e allineamento dtype in `sample_features()` (cap/fallback `512` solo `< 12 GB` o OOM).
- **Postprocessor Unity 6 URP 4K Completo (`docs/state/UNITY-CHECKLIST.md`)**:
  - Aggiornato `Falco3DGenAssetPostprocessor.cs`: `importNormals=Import`, `importTangents=Import`, **`maxTextureSize=4096`** e `anisoLevel=8` su tutte le mappe, import automatico `*_ao.png` da sibling `*_textures/` collegata a `_OcclusionMap` (`_OcclusionStrength=1.0`, `_BumpScale=1.0`).
- **Verifiche (`tests/test_aaa_export_quality.py`, Chrome Web UI `1536`, Unity 6 `6000.5.4f1`)**:
  - Suite `unittest`: **`5/5 OK`** (`albedo_max_diff=0.0`, `glb_has_ao=true`, `has_ao_mix=true`, `1536`/`NAF 1024` e Fase A).
  - Chrome Web UI E2E (`02_stormtrooper_movie.jpg`): `res=1536`, `NAF 1024 bf16` (`1.40 it/s`, zero fallback), `250k` 4K Baker, `0` errori JS -> [falco3dgen_none_none_10919e28_unity.fbx](file:///c:/Users/Utente/Downloads/Falco3DGen/exports/falco3dgen_none_none_10919e28_unity.fbx) + 5 PNG 4K (screenshot [27_falco3dgen_aaa_1536_naf1024_ao_stormtrooper.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/27_falco3dgen_aaa_1536_naf1024_ao_stormtrooper.png)).
  - Unity 6 (`6000.5.4f1` URP, `FalcoAAAExportVerifier`): `allPassed=true`, `Universal Render Pipeline/Lit`, `179,295` vtx/norm/tan, `_BaseMap`/`_BumpMap`/`_MetallicGlossMap`/`_OcclusionMap` tutti `4096×4096`.

---

## [Unreleased] - Fase A: Hardening `LOW_VRAM=1` Default, `refine_hands=False` su API & Semaforo GPU - 2026-11-19
### Aggiunto & Corretto
- **Semaforo GPU con Telemetria Live & Protezione Busy (`pixal3d/utils/gpu_semaphore.py`, `app.py`)**:
  - Introdotto `GpuExecutionGate(max_concurrent=1)` basato su `threading.BoundedSemaphore` con `_state_lock` separato (telemetria non-bloccante) in sostituzione del `threading.Lock()` grezzo su `_gpu_lock`.
  - Etichettati tutti i job GPU (`preprocess`, `generate_3d`, `synthesize_multiview`, `extract_glb`), protetto `purge_system_cache()` tramite `try_acquire_job("clean_cache", timeout=1.5)` con risposta HTTP **`409 Busy`** su `POST /api/clean_cache` se la GPU è impegnata, e separato `_purge_system_cache_impl()` per evitare auto-deadlock in `_cleanup_old_tmp_files()`.
  - Esposti i campi `gpu_busy`, `gpu_active_job`, `gpu_waiting`, `gpu_max_concurrent` su `GET /app_config` (con `refine_hands_default: false`) e `GET /api/cache_status`.
- **`LOW_VRAM=1` Safe-by-Default & Allineamento `refine_hands=False` (`app.py`)**:
  - `LOW_VRAM` e il cap `naf_target_size=512` (<22 GB) in `app.py` ora assumono default **`"1"`** anche all'avvio diretto fuori Docker (`--no_low_vram` opzionale come opt-out).
  - Corretto il default di `api_rig_animate_export` (`app.py`) da `payload.get("refine_hands", True)` a **`False`**, allineando tutti e 4 i livelli (`index.html`, `app.py`, `rig_and_animate.py`, `blender_rig_pipeline.py`).
- **Verifiche (`tests/test_phase_a_vram_hands_semaphore.py`, Chrome Web UI E2E `http://localhost:7860`)**:
  - Suite `unittest` Fase A: **3/3 OK** (mutua esclusione 6 thread, `GpuBusyError`, release su eccezione, config/layer `LOW_VRAM=1` & `refine_hands=False`).
  - Web UI Chrome E2E (`0` errori JS/console): verificati `/app_config`, `/api/cache_status`, `#refine-hands-check` non spuntato, export UI `falco3dgen_humanoid_idle_14fe6762_unity.fbx` (`hand_refinement.enabled=false`) e chiamata `/api/rig_animate_export` senza chiave `refine_hands` (`hand_refinement.enabled=false`).

---

## [Unreleased] - Euler AAA 18-Step, FastCache Persistente, Fix OOM Consecutivo & Multi-View 360° - 2026-11-19
### Aggiunto & Migliorato
- **Profilo Default `Euler AAA (18 step)` & Rimozione Regressione `AB2`** (`app.py`, `index.html`):
  - Ripristinato `FlowEulerGuidanceIntervalSampler` (`_apply_solver_mode`) come solutore canonico on-manifold con 3 preset selezionabili da `#solver-mode`: **`euler_aaa` (default, 18 step)**, **`euler` (12 step veloce)** ed **`euler_ultra` (24 step cinema)**.
  - I valori legacy `"ab2"` / `"ab2_fast"` vengono automaticamente reindirizzati a `"euler_aaa"` / `"euler"` con log di avviso (risolto il degrado geometrico "squagliato/melted" causato dall'overshoot del passo variabile `AB2` con schedule `rescale_t=5.0/3.0` e `CFG=7.5`).
  - Alzata la decimazione predefinita AAA a **`250k (AAA High)`** (`value="250000"`) e calibrato `micro_normal_strength=0.20` in `to_glb_aaa()` per preservare visiere, dettagli hard-surface e riflessi senza micro-increspature sull'albedo.
- **Volume Persistente `FastCache` Nativo Linux (`falco3d_fastcache`)** (`pixal3d/models/__init__.py`, `docker-compose.yml`):
  - Pre-cast atomico a dtype nativo in `/var/cache/falco3dgen_fast` montato su volume Docker dedicato `falco3d_fastcache`: ricaricamento dei 7 checkpoint DiT/VAE in **0.4s – 4.1s (`HIT`)** invece di ~14s–52s dal bind mount Windows/9p.
  - Verificata identità numerica bit-esatta su tutti e 7 i file (`max_diff=0.0`, preservazione tensori `complex64` `rope_phases`).
- **Fix Multi-View Reale 4 Angoli, `_gpu_lock` & Zero123++ (Beta)** (`app.py`, `index.html`, `pixal3d/pipelines/pixal3d_mv_image_to_3d.py`, `pixal3d/utils/multiview_synthesizer.py`):
  - Corretto il bug in `generate_3d` dove `views_metadata` senza `path` ignorava `extra_images`; collegata `Falco3DGenMVImageTo3DPipeline` con pesi condivisi (`0 MB` extra) e `_gpu_lock` trasversale su `preprocess`, `_run_3d_generation`, `extract_glb_api` e `/api/synthesize_multiview`.
  - Esposto `#btn-auto-mv-synth` come **`✨ Viste 360° AI (Beta)`** (`Zero123++ v1.2`) con tooltip che lo consiglia per viste studio frontali piatte (preferire Singola Vista o 4 foto reali per scatti angolati).

### Corretto
- **Fix OOM Linux Consecutivo (`exitCode=137`) su Container WSL2 `15.16 GiB`** (`app.py`, `docker-compose.yml`, `pixal3d/trainers/flow_matching/mixins/image_conditioned_proj.py`):
  - Configurati `MALLOC_ARENA_MAX=2`, `MALLOC_MMAP_THRESHOLD_=131072` e `MALLOC_TRIM_THRESHOLD_=131072` in `docker-compose.yml` + helper `_release_host_ram()` (`gc.collect()` + `libc.malloc_trim(0)` + `torch.cuda.empty_cache()`) nei blocchi `finally:` di generazione, extraction, Zero123++ e `purge_system_cache()`: `RssAnon` ridotto da `10.39 GiB` post-run a **`6.05 GiB`** anche dopo due pipeline complete consecutive.
  - Impostato cap `naf_target_size=512` sulle GPU `< 22 GB` in `LOW_VRAM=1` (evitando lo stall WDDM del tensore fp32 `[1, 1024, 1024, 1024]` da `4.29 GiB`).

### Verificato (Chrome Web UI Consecutivo — Fase 1 SV + Fase 2 MV Villa — `0` Errori Console)
- **Collaudo Consecutivo nella Medesima Sessione Container (`RestartCount=0`, `OOMKilled=false`)**:
  - **Fase 1 (Single-View `02_stormtrooper_movie.jpg`, `euler_aaa` 18 step, `250k`, 4K Baker)**: build one-time FastCache + generazione `194.5s`, estrazione 4K `61.8s`, export statico `exports/falco3dgen_none_none_6d4f9483_*` `19.7s` (`24_falco3dgen_sv_euler_aaa_stormtrooper.png`, armatura/visore/addome/blaster nitidi).
  - **Fase 2 (True Multi-View 4 angoli `assets/villa/`, `euler_aaa` 18 step, `250k`, 4K Baker, 7/7 FastCache `HIT`)**: generazione `105.5s`, estrazione 4K `84.5s`, export statico `exports/falco3dgen_none_none_bfd3e31d_*` `21.1s` (`25_falco3dgen_mv_euler_aaa_villa_360.png`).

---

## [Unreleased] - Fase D: Routing Multi-Track, Preservazione Ossa Extra Umanoidi & Prova Unity 6 - 2026-11-19
### Aggiunto & Risolto
- **Fix Preservazione Ossa Extra su Rig Humanoid** (`pixal3d/utils/blender_rig_pipeline.py`):
  - Rimossa la clausola che bloccava `build_armature_from_graph()` in modalità `rig_type="humanoid"`, garantendo che ossa extra faciali/appendici (`Jaw`, `LeftEye`, `RightEye`, `ExtraTail`) dal `joints_graph` arrivino intatte su `.blend`, `.glb`, `.fbx` e manifest (`extra_bones`) con roll per-osso e nome armatura `Falco3DGen_Humanoid_Data`.
- **Routing Multi-Track (`humanoid`, `creature_generic`, `prop_static`, `prop_mechanical`) & Skinning Meccanico Rigido** (`pixal3d/rigging/skeleton_graph.py`, `pixal3d/rigging/skeleton_templates.py`, `pixal3d/utils/rig_and_animate.py`, `pixal3d/utils/blender_rig_pipeline.py`, `index.html`):
  - Introdotti `mechanical_prop` (4 ossa: `RootBase`, `MainBody`, `MovablePart1`, `MovablePart2`, in `PROP_TEMPLATE_CATALOG` separato per preservare `TEMPLATE_CATALOG`) e i preset `prop_static` / `prop_mechanical`, oltre ad `asset_track` nei manifest e nelle risposte di riggability.
  - Aggiunto `assign_mechanical_rigid_weights()` (100% rigido, 1 osso/vertice) e animazione meccanica dedicata in `_animate_generic_skeleton()`.
- **Analisi Severità Posa & Normalizzazione Bind-Pose Opt-In** (`pixal3d/rigging/riggability_checker.py`, `pixal3d/utils/blender_rig_pipeline.py`):
  - Aggiunta `analyze_humanoid_pose_severity()` (`canonical` / `moderate_dynamic` / `extreme_pose`) e il flag CLI `--normalize_bind_pose` (`normalize_humanoid_bind_pose()`).
- **Verifiche (`tests/test_phase_d_multitrack_and_humanoid_extra.py`, Chrome Web UI E2E, Unity 6 `6000.5.4f1`)**:
  - Suite `unittest` (15 test `OK`), `test_branch_classification.py` (`15/15` + `4/4`), Web UI Chrome E2E (`0` errori JS -> export `falco3dgen_humanoid_walk_131b7e24_unity.fbx` a 23 ossa + `falco3dgen_manual_walk_16c04da3_unity.fbx` `prop_mechanical`) e Unity 6 `FalcoPhaseDVerifier.RunVerification` (`allPassed=true`, `mappedHumanBones=22`/`26` transforms, clip `walk` `Hips` `0.0324 m` / anca `47.98°`, `Arm` `43.82°`/`43.69°`, twist max `15.29°`; `mechanical_prop` `nonRigidVertices=0 / 1200`).

---

## [Unreleased] - Rebranding Completo Falco3DGen & Pipeline AAA PBR GPU Baker (4K High→Low Normal + Cavity AO) - 2026-11-19
### Aggiunto
- **Rebranding Completo `Falco3DGen`** (`index.html`, `app.py`, `falco3dgen/__init__.py`, `pixal3d/utils/blender_rig_pipeline.py`, `pixal3d/utils/rig_and_animate.py`, `pixal3d/utils/mocap_retargeter.py`, `docs/`, `tests/`, `PROJECT.md`, `GEMINI.md`):
  - Rimossa ogni occorrenza visibile del vecchio nome dall'interfaccia Web, titoli, log, manifest, prefissi export (`falco3dgen_*`), nomi oggetti Blender (`Falco3DGen_Mesh`, `Falco3DGen_Armature`, luci studio e camera), metadati BVH e documentazione.
  - Introdotto l'alias di namespace simmetrico `falco3dgen` → `pixal3d` (`falco3dgen/__init__.py`, `Falco3DGenImageTo3DPipeline`, `Falco3DGenMVImageTo3DPipeline`) mantenendo piena compatibilità con i checkpoint HuggingFace `TencentARC/Pixal3D` e le estensioni CUDA compilate.
- **AAA GPU PBR Baker (`pixal3d/utils/aaa_pbr_baker.py`, `app.py`, `index.html`)**:
  - Implementato `to_glb_aaa()` su CUDA (`cumesh.cuBVH` + `nvdiffrast`) con **True High-Poly → Low-Poly Tangent-Space Normal Map Baking** (convenzione glTF 2.0 / OpenGL `+Y up`), fusione **RNM (Reoriented Normal Mapping)** di micro-rilievi calibrati (`Scharr/16` + `Sobel/4`), **Geometric Cavity + Multi-Scale DoG Ambient Occlusion** (priva di aloni neri) e dilatazione morfologica rapida dei bordi UV (`fast_uv_dilate`, ~9s su 6 mappe 4K rispetto ai 26s di `INPAINT_TELEA`).
  - Riattivata la proiezione sulla superficie High-Poly nel Dual Contouring (`remesh_project=0.9` invece di `0`) per preservare spigoli vivi e silhouette scultoree.
  - Aggiornato lo slider di decimazione predefinito in `index.html` da `1M` a **`100k (AAA Real-Time)`** (range `50k`–`1M` con etichette `AAA Real-Time` / `AAA High` / `Cinematic`), riducendo l'unwrapping UV da ~45–60s a **~4s**.
- **Smart Stage-VRAM Mode per GPU ≥ 12 GB (`app.py`, `docker-compose.yml`, `Dockerfile`)**:
  - Verificato strumentalmente che il caricamento simultaneo di tutti i 7 checkpoint + DINOv3 + MoGe-2 + BiRefNet satura `16.001 / 16.303 MB` su RTX 5070 Ti (rischio OOM/WDDM paging); mantenuto `LOW_VRAM=1` (`DiskOffloadedModel`, picco 7–9 GB su GPU con zero OOM e zero paging), ma rimosso il downgrade qualitativo di `tex_1024`: su GPU ≥ 12 GB **`naf_target_size` resta a `1024` full-res** e gli `envmap` (~80 MB) restano residenti su CUDA.

### Verificato (Test E2E Reale su Google Chrome `http://localhost:7860` & Blender)
- **Collaudo E2E su Chrome (`02_stormtrooper_movie.jpg`) — PASS (`0` console errors, `0` page errors)**:
  - UI verificata: `AI Pronto | Blender Pronto`, `0` occorrenze visibili del vecchio brand, decimazione default `100000` (`100k (AAA Real-Time)`).
  - Generazione 3D completa con `NAF 1024` senza OOM; estrazione `to_glb_aaa()` in **17s** netti su GPU (`76.751` vertici, `96.797` triangoli, 4 mappe 4096×4096 lossless PNG: `baseColorTexture`, `metallicRoughnessTexture`, `normalTexture`, `occlusionTexture`).
  - Export statico verificato esclusivamente in `exports/` (`falco3dgen_none_none_fee22335_*`: `.blend` 45.8 MB, `.fbx` 38.5 MB, `.glb` 37.7 MB, `Material_0_albedo.png`, `Material_0_normal.png` 19.0 MB, `Material_0_roughness.png`, `Material_0_metallic.png`). Screenshot salvato in `docs/state/screenshots/23_falco3dgen_aaa_stormtrooper_4k.png`.

---

## [Unreleased] - UI 100% Italiana, Opt-In Scheletro/Animazioni, Parità PBR, Fix `1536` & Verifica Unity 6 / Blender 5.2.3 - 2026-11-19
### Aggiunto
- **Raffinamento Anatomico Mani HD Umanoidi (5 Dita Separate Procedurali)** (`Falco3DGen/anatomy/hand_generator.py`, `Falco3DGen/anatomy/hand_grafting.py`, `Falco3DGen/utils/blender_rig_pipeline.py`, `app.py`, `index.html`):
  - Risolto il limite intrinseco delle dita fuse/manopola ("paddle hands") delle mesh volumetriche AI: per i modelli umanoidi (`rig_type="humanoid"`), Blender individua la linea del polso, taglia l'estremità fusa e innesta proceduralmente mani pulite a **5 dita separate** (pollice opponibile e 4 dita articolate su quad-topology manifold).
  - Preservazione automatica dei colori e delle trame dei costumi/guanti tramite texture coordinate transfer (KDTree nearest-neighbor su UV originali).
  - Parametro `--refine_hands` (default ON) in `blender_rig_pipeline.py` e `run_rig_and_animate()`, con selettore dedicato nella Web UI (`#refine-hands-check` *Mani HD (5 Dita Separate)*) e manifest arricchito (`hand_refinement: {success: true, left_hand_grafted: true, right_hand_grafted: true}`).
  - Risolta la compatibilità con le slotted actions di Blender 5.2.3 LTS per la gestione delle F-Curves durante il retargeting mocap e le animazioni procedurali.
- **Localizzazione Integrale Web UI in Italiano & Opzioni Opt-In (Default OFF)** (`index.html`, `Falco3DGen/utils/rig_and_animate.py`, `Falco3DGen/utils/blender_rig_pipeline.py`):
  - Tradotta l'intera interfaccia (`1. Crea Modello 3D`, `2. Studio Scheletro e Animazioni`, badge, controlli e dialoghi) in italiano.
  - Introdotti i selettori `#enable-skeleton-check` (*Aggiungi Scheletro (Rigging)*) e `#enable-animation-check` (*Genera Animazioni*) **entrambi disattivati di default**: l'export predefinito genera mesh statiche pure (`rig_type="none"`, `has_skeleton=false`, `has_animation=false`), mentre l'attivazione dello Studio abilita lo scheletro su richiesta.
  - Camera stabile di default in *Studio Scheletro e Animazioni* (`auto-rotate` disattivato, delta angolo orbitale verificato `thetaDelta === 0`, pulsanti vista rapida *Fronte / Retro / Sinistra / Destra / Alto / Reset*).
- **Tutte le 8 Clip Umanoidi & Pacchetto Multi-Clip `all_standard`** (`assets/mocap/index.json`, `Falco3DGen/utils/mocap_retargeter.py`, `Falco3DGen/utils/blender_rig_pipeline.py`):
  - Espanso `standard_pack` (`all_standard`) a tutte le **8 animazioni umanoidi** (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`) e **4 clip** per creature generiche (`idle`, `walk`, `run`, `jump`), esportate su NLA tracks separate in `.blend`, `.glb` e `.fbx` (`action=None`, `bake_anim_use_nla_strips=True`, `bake_anim_use_all_actions=False`).
- **Parità PBR Lossless `.glb` / `.fbx` / `.blend` Studio HDRI** (`app.py`, `Falco3DGen/utils/blender_rig_pipeline.py`):
  - `extract_glb_api` esporta GLB con texture PNG lossless (`extension_webp=False`) ed è stata rimossa la decimazione silenziosa a `250000` in `setTargetEngine('unity')`.
  - `prepare_pbr_materials_for_export` converte i materiali glTF (eliminando i nodi `Separate Color` incompatibili con FBX e le texture WEBP) in PNG **4096×4096** (`_albedo`, `_metallic`, `_roughness`) impacchettati.
  - `setup_studio_scene_for_blend` configura nei file `.blend` la scena HDRI (`assets/hdri/forest.exr`), 3 luci studio, Camera centrata e profilo `AgX` senza inquinare gli export `.fbx`.
- **Pulsante Unificato di Pulizia Workspace & Repository Essenziale su `main`** (`app.py`, `index.html`, `.gitignore`, `tests/test_chrome_studio_e2e.js`):
  - Esteso `purge_system_cache` (`POST /api/clean_cache`) e `get_cache_status` (`GET /api/cache_status`) per eliminare con un click (`#btn-clear-cache` *Pulisci File* e `#btn-clean-gallery` *Pulisci Tutti i File*) tutti i file generati in `tmp/`, `exports/` (PNG, GLB, FBX, BLEND) e le clip runtime autorigeneranti in `assets/mocap/` (`*.bvh`, `index.json`), liberando la VRAM e aggiornando dinamicamente la galleria tramite il nuovo endpoint `GET /api/samples` (zero richieste HTTP 404 su repository pulito).
  - Rimossi da Git e aggiunti a `.gitignore` tutti i PNG dimostrativi, screenshot, artefatti di test, HDRI non utilizzati e clip `.bvh` autogenerate (su `main` restano solo i 3 HDRI `.exr` necessari a runtime: `forest.exr`, `sunset.exr`, `courtyard.exr`).
- **Consolidamento Repository su `main`**:
  - Unito `feat/skeleton-animation-studio-v2` su `main` (`git merge --ff-only`, commit `a3d0a78`) ed eliminati tutti i branch locali secondari.

### Corretto
- **Stabilità VRAM `1536_cascade` & Fedeltà Colori/Immagine** (`Falco3DGen/trainers/flow_matching/mixins/image_conditioned_proj.py`, `Falco3DGen/pipelines/Falco3DGen_image_to_3d.py`, `Falco3DGen_mv_image_to_3d.py`, `app.py`):
  - Campionamento sparso della proiezione 3D sulle sole coordinate attive (`sparse_coords`), riducendo la VRAM della griglia di proiezione `96³` da ~14.5 GB a ~0.4 GB.
  - Cache `_LAST_DINO_EXTRACTION` indicizzata con `hashlib.blake2b` sui byte effettivi dell'immagine anziché `id()` Python (eliminando riusi spuri di feature/colori), pulizia cache garantita in `finally:` e auto-matting `_needs_background_matting` in `_run_3d_generation`.
- **Override Esplicito Umanoide 19 Ossa & Mapping Unity 6** (`rig_and_animate.py`, `blender_rig_pipeline.py`, `docs/state/UNITY-CHECKLIST.md`):
  - Forzando `rig_type="humanoid"`, il sistema genera sempre lo scheletro canonico a 19 ossa Mecanim invece di ripiegare sul grafo `prop` a 2 ossa in presenza di basamenti.
  - In `Falco3DGenAssetPostprocessor.cs`, sostituito il dizionario con nomi spaziati con `UnityEngine.HumanTrait.BoneName` + rimozione `"(Clone)"` via `SerializedObject` su `m_HumanDescription.m_Skeleton`.

### Verificato (Chrome Web UI, Blender 5.2.3 LTS & Unity 6 `6000.5.4f1` URP)
- **`tests/test_phase3_mocap_animations.py`**: **3/3 OK** (`Ran 3 tests in 12.859s`) dopo rimozione manuale di `assets/mocap/*.bvh` e `index.json` (rigenerazione automatica da zero verificata per tutte le 8 clip `all_standard`).
- **Regola Destinazione Esclusiva Export (`exports/`)** (`GEMINI.md`, `docs/state/07-EXPORT-BLENDER-UNITY.md`):
  - Stabilita come vincolo inderogabile di progetto la generazione e il salvataggio di tutti gli export (FBX, GLB, BLEND, manifest e cartelle texture) **esclusivamente nella cartella `exports/` del repository**.
  - Vietata qualsiasi copia o dispersione automatica di file verso cartelle di progetti esterni (es. cartella Unity `Assets\VFX`) o cartelle di sistema (`Downloads`, `Desktop`).
- **`tests/test_chrome_studio_e2e.js --fast-studio`**: **PASSED** in Google Chrome con `0` eccezioni JS, `0` errori console/404; verificata presenza e default attivo di `#refine-hands-check` (*Mani HD (5 Dita Separate)*), export mocap `crouch` con raffinamento dita, export quadruped walk, e flag `--skip-cleanup` per preservazione asset.
- **Modello Spider-Man HD con 5 Dita Separate esportato**: generato ed esportato con successo il modello Spider-Man con raffinamento mani bilaterale (`spiderman_5dita_unity.fbx`, `spiderman_5dita_animated.glb`, `spiderman_5dita_blender.blend`) con 19 ossa Mecanim e mani anatomiche quad-mesh a 5 dita direttamente in `C:\Users\Utente\Desktop\Unity\Games\GetStarted\Assets\VFX\` e in `C:\Users\Utente\Downloads\`.
- **Test E2E su Chrome + Blender 5.2.3 LTS**: validati Spider-Man `1536` statico (`650e17ae`: `702,970` vertici, `0` armature), Spider-Man `1536` Umanoide a 19 ossa / 8 clip (`2536cc6f`: `0` vertici scoperti, render Studio Cycles, reimport FBX) e T-Rex non-umanoide (`a38751de`: `732,963` vertici, 17 ossa, 4 clip).
- **Verifica Unity 6 (`6000.5.4f1` URP — `FalcoImportVerifier`)**: **`allPassed=true` (`count=3`)** su `650e17ae` (`None`, `textureCount=2`), `2536cc6f` (`Human`, **19/19 ossa Mecanim**, **8 clip loop**, `textureCount=2`) e `a38751de` (`Generic`, 17 ossa, **4 clip loop**, `textureCount=2`).

---

## [Unreleased] - Fasi 1–5: Skeleton & Animation Studio v2, Mocap Retargeting, Skinning Geodetico e Editor Non-Umanoidi - 2026-11-18
### Aggiunto
- **Contratto `SkeletonGraph` v2.0 & Manifest Arricchito (`Falco3DGen/rigging/skeleton_graph.py`)**:
  - Formato a grafo con numero variabile di ossa (`id`, `name`, `parent`, `head`, `tail`, `source_type`, `role`, `side`), operazioni strutturali complete (`move_joint`, `add_child_bone`, `subdivide_bone`, `add_chain`, `remove_bone` single/branch, `rename_bone`, `reparent_bone`), Undo/Redo, validazione topologica in tempo reale e downgrade automatico da `humanoid` a `generic` se viene rimossa/rinominata un'ossa Mecanim obbligatoria.
  - Manifest estesi con `rig_type`, `resolved_rig_type`, `template_type`, `joints_origin` (`auto`/`manuale`/`auto+corretto`), `confidence`, `quality_gate_passed`, `fallback_reason`, `animation_source`.
- **Qualità Scheletro Umanoide & Skinning Difensivo Geodetico (`Falco3DGen/utils/blender_rig_pipeline.py`)**:
  - Roll e assi locali specchiati L/R (`max_mirror_err_m = 0.0m`, `leg_foot_dot >= 0.9999` su 5 fixture umanoidi).
  - Normalizzazione globale `+Y -> -Y` in `import_and_prepare_mesh` e `ADR-002` (ibrido rest-pose + fallback manuale).
  - Skinning difensivo geodetico/topologico agnostico ai nomi delle ossa con **saldatura spaziale dei vertici coincidenti (`weld_inv`)** su spigoli/UV seam, barriere mediali/bilaterali per arto, max 4 influenze e normalizzazione esatta (`0.0%` bleed su torso/controlaterale across synthetic + 22-bone skeletons e `dual_leg <= 0.659%` su `real_fixture_paperino` 203k vertici).
- **Libreria Mocap Locale BVH, Retargeting & Animazioni Generic (`assets/mocap/`, `Falco3DGen/utils/mocap_retargeter.py`)**:
  - 8 clip `.bvh` canoniche loopable a 30 FPS (`idle`, `walk`, `run`, `jump`, **`crouch`**, `combat`, `wave`, `spin`) + `index.json` con audit licenze esplicito (`CC0-1.0 / CMU Public Domain` ridistribuibili; Mixamo marcato esplicitamente non ridistribuibile, supportato solo per clip locali utente via alias `mixamorig:*`).
  - Retargeting Blender con compensazione esatta della rest-pose e trasferimento gerarchico gomito/polso per evitare compenetrazioni su A-pose; pacchetto multi-clip **`all_standard`** (5 NLA tracks Unity/Blender) e modalità **`none`** (bind pose pulita). Motore procedurale legacy mantenuto dietro flag `--use_procedural_fallback`.
  - Motore di animazione morfologico `_animate_generic_skeleton` guidato da `role`/`side` per quadrupedi, volatili, serpenti/pesci e creature custom (`none`, `idle`, `walk`, `run`, `jump`).
- **Template Non-Umanoidi, Endpoint Editor & Rinnovo UI Skeleton & Animation Studio (`Falco3DGen/rigging/skeleton_templates.py`, `app.py`, `index.html`)**:
  - 6 template morfologici (`humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) con auto-fit su curve skeleton + bounding box fallback + `SDFClamper`.
  - Nuovi endpoint `POST /api/skeleton/propose`, `POST /api/skeleton/edit`, `POST /api/skeleton/clamp_point`, `POST /api/upload_glb`, `GET /api/mocap/library`.
  - UI rinnovata a 2 modalità (`1. Crea Modello 3D` e `2. Skeleton & Animation Studio` standalone/inline), overlay SVG 3D->2D sincronizzato con `<model-viewer>`, drag giunti con simmetria X, click superficie SDF (`positionAndNormalFromPoint`), toolbar strutturale e Undo/Redo.
  - Verificato end-to-end in Google Chrome reale (`tests/test_chrome_studio_e2e.js`: 7/7 step PASSED con 0 errori JS, screenshot `01..06` in `docs/state/screenshots/`).
- **Documentazione & Unity Checklist (`docs/state/UNITY-CHECKLIST.md`)**:
  - Checklist manuale Unity Humanoid/Generic + script `Falco3DGenAssetPostprocessor.cs` (marcato **`NON VERIFICATO`** in assenza di Unity Editor locale).
### Corretto (Live Chrome DevTools Verification)
- **Sync stato UI Studio (`index.html`)**:
  - Reset automatico di `#skeleton-template-select` e modalità `auto` al caricamento di un nuovo `.glb` in `uploadGlbToStudio()` / `startExtraction()`, impedendo il riutilizzo del template precedente (es. `humanoid` su quadrupede/volatile).
  - Ripristino sincronizzato di `#rig-type` / `#rig-mode-selector` (`humanoid` / `manual`) dopo `Undo`/`Redo`/`Reset` in `applySkeletonEdit()`, mantenendo `rig_type: humanoid` e `mocap_bvh` nel re-bake successivo.
  - Helper `setViewerAnimatedGlb()` che imposta `viewer.animationName` sul clip selezionato ed allarga `#skeleton-template-select` a `230px` (evitando troncature).
- **Re-bake veloce Blender (`Falco3DGen/utils/blender_rig_pipeline.py`)**:
  - In `--rebake_only`: pulizia di scene residuali (`reset_scene()`), NLA tracks/`bpy.data.actions` precedenti e widget glTF `Icosphere`, selezionando la mesh principale skinned (`vertex_count: 8656`) e preservando unicamente le clip appena generate.
- **Tooling Chrome 158 (`scripts/launch_chrome.js`)**:
  - Supporto alla verifica HTTP + `DevToolsActivePort` su Chrome 136+/158 (`chrome://inspect`) senza aprire WebSocket concorrenti bloccanti.

### Corretto (Qualità Scheletro, Facing +Y/-Y, Retargeting A-Pose & Animazioni Multi-Parte)
- **Rilevamento facing `+Y/-Y` e centratura giunti (`Falco3DGen/rigging/curve_skeleton.py`, `joint_estimator.py`, `sdf_clamping.py`)**:
  - `detect_facing_direction_vertices` distingue protusioni plantari bipedi reali da quadrupedi/volatili (`dog`/`bird` rilevati correttamente su `-Y`).
  - `JointEstimator` usa centroidi medi lungo il tubo brachiale (`ua_off` proporzionale al torso, taglio perpendicolare a `init_arm_dir`, esclusione rigonfiamenti ascellari) e `SDFClamper.clamp_joints` riapplica simmetria bilaterale X post-clamp (`max_mirror_err_m = 0.0` su 5 archetipi).
- **Template non-umanoidi adattivi (`Falco3DGen/rigging/skeleton_templates.py`)**:
  - Template `bird` allineato alle ali (`nz = 0.62`, `LeftWingShoulder z = 1.057`) con aggancio geometrico adattivo per ali/coda di volatili e colonne zampe di quadrupedi, forzando `X = center[0]` sulle ossa mediane (`side == "center"`).
- **Retargeting mocap A-Pose & skinning rigido multi-parte (`Falco3DGen/utils/mocap_retargeter.py`, `blender_rig_pipeline.py`, `assets/mocap/*.bvh`)**:
  - Retargeting virtual-T-pose uniforme (`rt0_virtual_map`) per `UpperArm`/`LowerArm`/`Hand` con propagazione esatta `tgt_world_out`, migliorando lo slancio delle braccia in `jump`.
  - Nuovo percorso Multi-Part Rigid Primitive Skinning (`4 <= n_comp <= 64`, `max_comp_verts <= 1500`) con filtro sagittale bounding-box (`core_half_x`) per mesh a blocchi/primitive, preservando lo skinning geodesico per mesh dense continue (`0.0%` bleed su torso/stretta/contralaterale, `5.317` stretch max su `203k` vertici) e uso automatico del file `*_blender.blend` lossless in `--rebake_only`.
- **Verifica visiva multi-frame & Chrome live**:
  - Suite `tests/test_phase1_foundations.py`–`test_phase4_skeleton_editor.py` (`12/12 OK`), `tests/test_branch_classification.py` (`15/15` tuning, `4/4` held-out), contact sheet Cycles (`docs/state/screenshots/anim_sheet_*.png`) e collaudo video end-to-end su Chrome (`http://localhost:7860/`) post-riavvio su umanoide (`crouch`/`jump`/`walk`), quadrupede (`walk`) e volatile (`walk`).

---

## [Unreleased] - Riorganizzazione Maschera Iniziale UI Cyber-Studio 2.0 & Workflow 1-Click Unity/Blender, Animation Studio Biomeccanico - 2026-11-17
### Aggiunto
- **Riorganizzazione Maschera Iniziale (UI) & Workflow 1-Click per Unity3D e Blender**:
  - **Dock Selettore Target Engine Intelligente (`#target-card-unity`, `#target-card-blender`)**:
    - Selezione rapida del motore di destinazione (Unity 3D vs Blender Studio) nella sidebar sinistra e nella dashboard centrale.
    - Pre-calibrazione automatica di scheletro umanoide Mecanim a 19 ossa, ottimizzazione simmetrica T-pose e target di decimazione mesh (250k facce per real-time game engine, 1M facce per Blender studio mesh).
    - Badge di stato dinamico `#active-target-badge` e box esplicativo contestuale `#target-engine-desc`.
  - **Pipeline Diretta 1-Click (`#oneclick-unity-btn`, `#oneclick-blender-btn`, `#studio-oneclick-unity-btn`, `#studio-oneclick-blender-btn`)**:
    - Funzione unificata `startOneClickPipeline(targetEngine)` che concatena in automatico:
      1. Generazione latente 3D (`generate_3d`)
      2. Estrazione mesh GLB decimata (`extract_glb_api`)
      3. Auto-rigging e gait kinematics biomeccanica in Blender (`/api/rig_animate_export`)
      4. Passaggio istantaneo allo Step 3 con anteprima 3D interattiva e trigger automatico del download del file `.fbx` (Unity) o `.blend` (Blender).
    - **Riduzione dei click necessari**: da 5 click sequenziali distribuiti su 3 step a **1 singolo click diretto**.
  - **Banner 1-Click integrato nel Multi-View Studio Card (`#oneclick-banner`)**:
    - Pulsanti rapidi luminescenti con gradienti dedicati (Teal Cyan per Unity, Vibrant Orange per Blender).
  - **Chips Ispirazione Prompt Rapidi**:
    - Chip interattivi a click singolo (`⚔️ Cyber Knight`, `🤖 Mecha Android`, `🦅 Cyber Falcon`, `🧙 Battle Mage`, `👾 Retro Hero`) con auto-popolazione del prompt e forzatura A/T-Pose per rigging.
  - **Preservazione Integrale di Tutti gli ID e Flussi Manuali**:
    - Piena compatibilità mantenuta per `#generate-btn`, `#extract-btn`, `#rig-btn`, `#download-fbx-btn`, `#download-blend-btn`, `#download-anim-glb-btn`, `#download-btn` e per la suite `test_e2e_browser.py`.

- **Animation Studio Interattivo & Motore di Animazione Biomeccanico**:
  - Motore di animazione biomeccanica avanzato in Blender ispirato ai principi di cinematica naturale e pattern di *BlenderGPT*:
    - **Contro-torsione attiva del busto**: rotazione differenziale e opposizione di fase di `Spine` e `Chest` rispetto a `Hips` per eliminare la rigidità da "tronco bloccato".
    - **Doppio rimbalzo pelvico ($2\omega$) e sway laterale**: calcolo del baricentro con rimbalzo verticale a frequenza doppia per ciclo di passo e spostamento trasversale lungo l'asse $X$ sull'arto portante.
    - **Stabilizzazione vestibolo-oculare della testa**: assorbimento armonico delle vibrazioni cervicali con `Neck` e ritardo di fase fisiologico della `Head` per mantenere lo sguardo stabile.
    - **Coordinazione e flessione gomiti**: oscillazione coordinata di spalle e braccia con flessione dinamica dell'avambraccio durante l'avanzamento.
    - **Smoothing Bezier Auto**: applicazione automatica di curve F-Curve con maniglie auto-bezier (`BEZIER`, `AUTO`) per transizioni perfettamente loopabili e fluide.
    - **Preset di movimento specializzati**: `walk` (passo naturale), `run` (scatto atletico), `idle` (respiro e sway organico), `combat` (guardia marziale dinamica), `jump` (salto e compressione), `wave` (saluto dinamico), `spin` (rotazione 360°).
  - **Fast Re-Bake Sub-Secondario (~1.5s)**:
    - Nuovo endpoint `POST /api/rebake_animation` che opera direttamente sull'armatura e sul GLB esistente senza dover rieseguire la diffusion né il remeshing voxel della mesh.
    - Modalità `--rebake_only` in `blender_rig_pipeline.py` che preserva la geometria e i pesi di skinning, sostituendo istantaneamente l'Action di animazione in 1.1 - 1.5 secondi.
  - **Interfaccia Web UI "Animation Studio" (`#animation-studio-section`)**:
    - Nuova card dedicata integrata nello Step 3 (`3. RESULT & RIG`) con badge `FAST RE-BAKE ~1.5s`.
    - Dropdown di selezione preset (`#studio-anim-preset`) sincronizzato con il selettore generale.
    - 5 slider interattivi con readout in tempo reale:
      - *Dinamica Busto / Torsione* (`#studio-torso`, 0.0 - 2.5x)
      - *Rimbalzo Bacino (2ω) & Sway* (`#studio-hip`, 0.0 - 2.5x)
      - *Stabilizzazione & Gaze Testa* (`#studio-head`, 0.0 - 2.5x)
      - *Ampiezza Braccia & Gomiti* (`#studio-arm`, 0.2 - 2.5x)
      - *Cadenza / Velocità* (`#studio-speed`, 0.5 - 2.0x)
    - Pulsante *"⚡ Ricalcola Animazione"* (`#rebake-anim-btn`) per rigenerare e visualizzare l'animazione al volo in `<model-viewer>` senza ricaricare la pagina.
    - Pulsante di reset rapido (`#reset-anim-sliders-btn`) per ripristinare i valori biomeccanici consigliati (1.0x).
  - **Collaudo Web UI E2E Completo via Subagent Browser**:
    - Eseguito test su `http://localhost:7860` con browser Google Chrome su modello umanoide: testato ricalcolo Walk Cycle e ricalcolo Run Cycle con torsione del busto calibrata a 1.5x in ~1.5s; confermata la fluidità del movimento, l'assenza di blocchi al busto/testa e la corretta riproduzione nel visualizzatore 3D (screenshot salvato in `docs/state/screenshots/09_animation_studio_biomechanic_motion_verified.png`).
- **Revisione Anatomica Completa Gait Cycle (Perry Gait Analysis / Animator's Survival Kit)**:
  - Sostituite le formule trigonometriche grezze con curve a 8 stazioni biomeccaniche canoniche in `_evaluate_leg_gait()` (`Falco3DGen/utils/blender_rig_pipeline.py`):
    - **Flessione reale del ginocchio**: picco di **65.4°** (1.14 rad) in fase di swing per staccare il piede dal terreno, e flessione di carico (loading response) a **20°** sull'impatto. Eliminata l'iperestensione a bastone rigido (< 7°).
    - **Cinematica naturale di caviglia e piede**: atterraggio sobrio di tallone (-5.7°), pianta completamente piatta (0°) durante il carico, spinta di avampiede (+21°), eliminando la torsione a spatola con suola esposta.
    - **Oscillazione incrociata verificata delle braccia**: assi locali calibrati empiricamente in Blender per oscillazione antero-posteriore coordinata (±20.1°) e flessione costante in avanti dei gomiti (da 12.6° a 32.7°).
  - **Collaudo Web UI Visivo E2E**: verificato il passo naturale con screenshot `docs/state/screenshots/10_perry_gait_natural_motion_verified.png`.
  - **Stabilizzazione Daemon Chrome (`scripts/launch_chrome.js`)**: introdotta modalità `--daemon` con `stdio: 'ignore'` per mantenere attivo Chrome DevTools in background senza chiusure da broken pipe.
### Rimosso / Pulizia Rebranding
- **Eliminazione File di Licenza Legacy**:
  - Rimossi i file di root `LICENSE` (licenza MIT originaria Tencent) e `NOTICE` (avviso di copyright e terze parti Falco3DGen Tencent).
- **Bonifica Completa Riferimenti UI e Documenti**:
  - Eliminati da `index.html` (sidebar sinistra) i pulsanti con link esterni a `Falco3DGen` (`Project Page`) e `TencentARC/Falco3DGen-Server` (`Free Deploy Server`).
  - Aggiornati i titoli e le descrizioni in `PROJECT.md` e `CHANGELOG.md` per completare il rebranding a **Falco3DGen** e rimuovere ogni riferimento residuo.
  - Verificato con successo via browser subagent e Chrome DevTools Protocol su `http://localhost:7860`: nessun riferimento o link a Falco3DGen/Tencent nel DOM, layout della sidebar integro e pulito.

### Aggiunto
- **Meccanismo di Purge Cache Multi-Livello**:
  - Funzione backend `purge_system_cache(scope, max_age_sec)` in `app.py` che scansiona ed elimina ricorsivamente file e cartelle orfane (`render_*.jpg`, `state_*.npz`, `rig_*`, `_progress/`) in `TMP_DIR`.
  - Flush memoria GPU VRAM con `gc.collect()`, `torch.cuda.empty_cache()` e `torch.cuda.ipc_collect()`.
  - Nuovi endpoint REST: `POST /api/clean_cache` e `GET /api/cache_status`.
  - Controlli utente nell'header della Web UI: pulsante `#btn-clear-cache` ("Purge Cache") e badge dinamico con dimensione occupata in MB.
- **Text-to-Image Illimitato e Gratuito (Zero Crediti)**:
  - Eliminazione dei fallback su endpoint HuggingFace a pagamento con token di fatturazione (che sollevavano HTTP 402 "Payment Required").
  - Catena multi-provider gratuita con gestione intelligente dei cooldown e retry su Pollinations (Flux, Turbo, Default).
- **Router Intelligente di Riconoscimento Morfologia (Mobile vs Rigido)**:
  - Opzione default `Auto-Detect (AI Morphology)` nel dropdown `#rig-type` della Web UI.
  - Routing algoritmico basato su `RiggingEngineV2`:
    - Riconosce automaticamente oggetti rigidi / arredi / prop (`branch: "c"`), impostando il pivot alla base $[0, 0, Z_{\min}]$, azzerando l'armatura e generando asset statici per Unity (`.fbx` Generic) e Blender (`.blend`).
    - Riconosce personaggi articolati umanoidi (`branch: "a"` e `"b"`), calcolando i giunti 3D precisi e passando alla scheletrizzazione.
- **Correzione Posizione Scheletro (Pose-Aware Fitting)**:
  - Eliminazione delle stazioni e percentuali fisse cieche in `blender_rig_pipeline.py`.
  - Supporto per l'argomento `--joints_json` in `blender_rig_pipeline.py`.
  - Normalizzazione geometrica coerente dei giunti 3D calcolati sul volume reale della mesh (allineamento sub-millimetrico a coordinate e vertici Blender).
  - Gestione pose dinamiche e asimmetriche (es. braccio proteso in avanti, mano sul fianco, gamba flessa) con posizionamento indipendente di ciascun osso.
  - Mascheratura Zero-Bleed: isolamento dei pesi delle ossa delle braccia rispetto ai vertici centrali del torso per prevenire strappi della geometria.
- **Suite di Test E2E Web UI via Chrome CDP & Subagent Browser Live**:
  - Script di collaudo `tests/test_ui_acceptance.js` che pilota Chrome CDP su porta 9225, validando status pill, cache purge, Text-to-Image, auto-detect rigging e verifica download FBX/BLEND (screenshot `docs/state/screenshots/05_e2e_acceptance_verified.png`).
  - Sessione di test interattiva end-to-end con subagent `browser` (Chrome DevTools): generata mesh 3D da testo, selezionata da carosello, renderizzata in `<model-viewer>`, eseguito auto-rigging morfologico e abilitati tutti i download per Unity e Blender (screenshot `docs/state/screenshots/06_browser_subagent_e2e_verified.png`).
  - Collaudo Multi-View Image-to-3D con 4 proiezioni ortogonali reali della Villa (`fronte.png`, `destro.png`, `retro.png`, `sinistro.png`) eseguito interamente via Web UI: fusione 360° via Flow Matching, estrazione mesh GLB (`result_1794925806539.glb`), classificazione automatica corretta come oggetto rigido statico (`Prop / Rigid Object`) ed esportazione FBX Unity e Blender Scene (screenshot `docs/state/screenshots/07_villa_multiview_e2e_verified.png`).
  - **Controllo Esplicito Utente "Considera come Umanoide" (`#force-humanoid-check`)**: Aggiunto flag nell'interfaccia utente con styling glassmorphic e descrizione dinamica. Quando attivo, forza la classificazione come Umanoide e monta appropriatamente lo scheletro Mecanim a 19 ossa indipendentemente da mantelli o elementi a terra; disattivato esporta come prop statico. Collaudato con successo via subagent `browser` sul guerriero umanoide (screenshot `docs/state/screenshots/08_humanoid_flag_skeleton_e2e_verified.png`).
  - Risolto bug del falso positivo "sedia/arredo" in `Falco3DGen/rigging/riggability_checker.py`: ora la presenza di un tronco superiore umanoide (testa, spalle, braccia) ha priorità sui punti di contatto inferiori multipli.

---

## [Snapshot-Docs] - Snapshot di Documentazione di Stato (Branch `docs/state-snapshot`) - 2026-11-17
### Aggiunto
- Suite completa di 14 documenti descrittivi dello stato attuale del sistema in `docs/state/`:
  - `00-INDICE.md`: Mappa e sitemap dei documenti.
  - `01-SINTESI.md`: Sintesi esecutiva in una pagina (funzionalità, rischi, domande aperte).
  - `02-ARCHITETTURA.md`: Topologia Docker, diagrammi Mermaid, alberatura repository e comandi.
  - `03-TECNOLOGIE.md`: Versioni dello stack, hardware RTX 5070 Ti, Blackwell `sm_120`, inventario pesi HuggingFace.
  - `04-PIPELINE.md`: Analisi dettagliata dei 7 stage generativi e di rigging.
  - `05-FUNZIONI.md`: Matrice di tutte le feature UI e API REST con prova di verifica e stato.
  - `06-UI-GRAFICA.md`: Analisi UI glassmorphic, 4 screenshot documentati ed elementi grezzi.
  - `07-EXPORT-BLENDER-UNITY.md`: Dettaglio formati esportati (.glb, .blend, .fbx), compatibilità e convenzioni assi/scale.
  - `08-RIGGING-STATO.md`: Confronto rigger legacy vs v2, indice ADR-01..09, tabella benchmark e problemi aperti.
  - `09-TEST-E-QUALITA.md`: Censimento test unitari/metamorfici, inventario fixture e gap di copertura.
  - `10-LICENZE-E-DIPENDENZE.md`: Analisi legale modelli (DINOv3 non-commerciale, RMBG-2.0 CC-BY-NC, Blender GPL).
  - `11-LIMITI-NOTI-E-DEBITO.md`: Catalogo bug riproducibili, valori hardcoded, censimento TODO/FIXME e sicurezza.
  - `12-REGOLE-E-PROCESSO.md`: Regole vincolanti (`GEMINI.md`), flusso git, governance e cronologia decisioni.
  - `13-DOMANDE-APERTE.md`: Elenco di 10 decisioni di business e architetturali pendenti.
- 4 Screenshot di alta qualità a 1920x1080 acquisiti via Chrome headless in `docs/state/screenshots/`.
- Questo file `CHANGELOG.md` retroattivo nella radice del repository.

---

## [phase-2a-final] - Chiusura e Congelamento Fase 2a (Fast-Path Umanoide v0) - 2026-11-17
**Commit Base**: `47fa461` | **Autore**: Giacomo
### Modificato
- Congelamento formale dell'algoritmo di stima giunti umanoidi al commit `47fa461`.
- Chiusura delle iterazioni di micro-taratura su singoli personaggi (Paperino) per focalizzazione su perimetro multi-categoria generale.
- Dichiarazione dello stato della Fase 2a come *"sperimentale fast-path v0"* in attesa delle decisioni sul motore di skinning (Fase 3).

---

## [phase-2a2] - Rilascio Fase 2a.2 (Test Metamorfici e Ground Truth Manifest) - 2026-11-17
**Commit**: `47fa461`, `174c1ba`, `5d26310` | **Autore**: Giacomo
### Aggiunto
- Suite di test metamorfici `tests/test_metamorphic.py` per validare le invarianze su specchio ($X \to -X$), scala ($\times 1.5$), rotazione yaw ($5^\circ$) e rumore gaussiano vertici.
- Manifest crittografico SHA-256 `tests/fixtures/gt_manifest.json` per garantire l'immutabilità delle annotazioni ground truth.
- 4 fixture di validazione held-out in `tests/fixtures/held_out/` per testare modelli mai visti in fase di taratura.
- Generatore parametrico di manichini sintetici `tests/test_mannequin_generator.py` con benchmark su 30 campioni randomizzati.
- Documento di specifica anatomica ADR-09 in `docs/plans/rigging-v2.md`.
### Migliorato
- Clamping difensivo con proiezione vettoriale lungo il gradiente inverso dell'EDT 3D (`Falco3DGen/rigging/sdf_clamping.py`).
- Rilevamento delle stazioni toraciche (Hips, Spine, Chest, Neck, Head) con vincolo di simmetria condizionato alla reale planarità della mesh.

---

## [phase-2a1] - Iterazione Correttiva 2a.1 (Raffinamento Sub-Voxel Continuo) - 2026-11-17
**Commit**: `7ee2fc9` | **Autore**: Giacomo
### Aggiunto
- Algoritmo di affettamento planare continuo sub-voxel ortogonale alla tangente anatomica dell'arto (`ADR-06`), abbattendo l'errore medio su pose canoniche dall'8% all'1.02% H.
- Suite di test di regressione unificata `tests/test_phase2a1_unified.py`.
- Documento di specifica architetturale ADR-06, ADR-07 e ADR-08 in `docs/plans/rigging-v2.md`.

---

## [phase-2a0] - Implementazione Iniziale Motore Rigging V2 - 2026-11-16
**Commit**: `bc0cae2` | **Autore**: Giacomo
### Aggiunto
- Moduli core del rigger nativo Python in `Falco3DGen/rigging/` (senza dipendenze C++ proprietarie):
  - `curve_skeleton.py`: Scheletro a curve via EDT su occupancy grid e Dijkstra.
  - `extremity_classifier.py`: Riconoscimento delle 5 estremità topologiche (testa, mani, piedi).
  - `joint_estimator.py`: Calcolo preliminare delle stazioni Mecanim.
  - `sdf_clamping.py`: Clamping di sicurezza all'interno del volume solido.
  - `riggability_checker.py`: Category router per smistamento di umanoidi, animali e oggetti.
- Suite di fixture sintetiche canoniche e dinamiche in `tests/fixtures/`.
- Architecture Decision Records da ADR-01 ad ADR-05 in `docs/plans/rigging-v2.md`.

---

## [0.2.0] - Pipeline End-to-End con Auto-Rigging Legacy e 3D Export - 2026-11-16
**Commit**: `b5afaf2` | **Autore**: Giacomo
### Aggiunto
- Pipeline completa di generazione 3D single-view e text-to-image basata su architettura Trellis/Falco3DGen.
- Rigger legacy basato su script Blender 4.0 headless `Falco3DGen/utils/blender_rig_pipeline.py`.
- Esportazione multi-formato coordinata: `.glb` animato, `.fbx` per Unity Mecanim e `.blend` nativo con texture impacchettate.
- Interfaccia utente web responsive glassmorphic in `index.html` con integrazione `<model-viewer>`.
- Ambiente di esecuzione containerizzato Docker e `docker-compose.yml` ottimizzato per NVIDIA RTX 5070 Ti (Blackwell `sm_120`).

---

## [0.1.0] - Initial Commit - 2026-11-13
**Commit**: `96a2be9` | **Autore**: GiacomoAstore
### Aggiunto
- Struttura iniziale del repository Falco3DGen con moduli per modelli DiT, sparse tensor e dataset.

