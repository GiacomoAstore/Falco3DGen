# 09. Suite di Test e Garanzia della Qualità
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Mappa dei Test Automatizzati Esistenti

Tutti i test risiedono nella cartella `tests/` e coprono validazioni unitarie/algoritmiche su fixture geometriche e moduli Python, verifiche di export Blender/PBR/rigging, test di gestione risorse (`GpuExecutionGate`, `tmp_storage_gc`) e test end-to-end su browser Chrome reale (`http://localhost:7860`).

| File di Test | Cosa Testa | Stato Oggi | Comando per Eseguirlo | Tempo Tipico | Report Generato |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`tests/test_phase_a_vram_hands_semaphore.py`** | Semaforo GPU `GpuExecutionGate`, risposta `409 Busy`, `LOW_VRAM=1` safe-by-default | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase_a_vram_hands_semaphore.py` | 0.5s | Output console unittest |
| **`tests/test_aaa_export_quality.py`** | Export PBR 4K bit-exact (`max_diff=0.0`), estrazione/cablaggio `*_ao.png`, tangenti, default `1536` e `NAF 1024 bf16` | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_aaa_export_quality.py` | 4.5s | Output console unittest |
| **`tests/test_export_organization_and_modal.py`** | Sanitizzazione nome modello, struttura `exports/<nome>/{unity,blender}/`, auto-suffisso `_v2`, scansione `/api/models` | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_export_organization_and_modal.py` | 0.4s | Output console unittest |
| **`tests/test_phase_d_multitrack_and_humanoid_extra.py`** | Routing multi-track (`humanoid`, `creature_generic`, `prop_static`, `prop_mechanical`), ossa extra umanoidi e skinning rigido meccanico | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase_d_multitrack_and_humanoid_extra.py` | 1.8s | Output console unittest |
| **`tests/test_phase_e_hands_face_blendshapes.py`** | Fase E: 30 ossa dita non-distruttive + `Jaw`/`LeftEye`/`RightEye` + 5 blendshapes facciali (`Blink_L/R`, `JawOpen`, `Smile`, `Frown`) | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase_e_hands_face_blendshapes.py` | 1.2s | Output console unittest |
| **`tests/test_multiview_coherence_and_all_clips.py`** | Coerenza multi-vista (`pipeline_mv.json`, azimut 90°/270°, normalizzazione RGBA), `_find_crotch_z`, asse volto `-Y` ed export 8 clip complete | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_multiview_coherence_and_all_clips.py` | 2.1s | Output console unittest |
| **`tests/test_tmp_storage_gc.py`** | `falco3dgen/utils/tmp_storage_gc.py`: TTL 30m, quota LRU 1024 MB (isteresi 85%), finestra protezione 180s, `ActivePathRegistry`, pruning dir vuote e sweep `/tmp/gradio` | **PASS** (10/10) | `docker exec falco3d-pipeline python -m unittest tests/test_tmp_storage_gc.py` | 0.2s | Output console unittest |
| **`tests/test_phase1_foundations.py`** | Fondazioni Fase 1 (cache purge, export statico default, riggability base) | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase1_foundations.py` | 1.0s | Output console unittest |
| **`tests/test_phase2_humanoid_quality.py`** | Qualità rig umanoide Fase 2 (`-Y` forward, skinning geodetico difensivo, roll L/R, 19 ossa Mecanim) | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase2_humanoid_quality.py` | 6.0s | Output console unittest |
| **`tests/test_phase3_mocap_animations.py`** | Retargeting mocap BVH (`mocap_retargeter.py`), compensazione rest-pose e pacchetto `all_standard` | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase3_mocap_animations.py` | 3.5s | Output console unittest |
| **`tests/test_phase4_skeleton_editor.py`** | Editor scheletro 3D interattivo (6 template + `mechanical_prop`, serializzazione `joints_graph`, re-bake) | **PASS** | `docker exec falco3d-pipeline python -m unittest tests/test_phase4_skeleton_editor.py` | 2.8s | Output console unittest |
| **`tests/test_branch_classification.py`** | Category Router a 3 rami su 15 fixture di tuning e 4 di held-out | **PASS** (19/19, 100%) | `docker exec falco3d-pipeline python tests/test_branch_classification.py` | 5.8s | `tests/branch_classification_report.json` |
| **`tests/test_metamorphic.py`** | Invarianza a specchio ($X \to -X$), scala ($\times 1.5$), rotazione yaw ($5^\circ$) e rumore vertici ($\sigma=0.005 H$) — import corretto verso `falco3dgen` | **PARZIALE (2/4 PASS, 2/4 FAIL)** | `docker exec falco3d-pipeline python tests/test_metamorphic.py` | 4.2s | `tests/metamorphic_report.json` |
| **`tests/test_phase2a2_unified.py`** | Benchmark unificato Phase 2a.2 (tuning set, held-out, mannequin $N=30$, manifest SHA-256) | **PASS** (Overall Pass: True) | `docker exec falco3d-pipeline python tests/test_phase2a2_unified.py` | 18.5s | `tests/phase2a2_report.json` |
| **`tests/test_mannequin_generator.py`** | Generatore procedurale di mannequin umanoidi con pose e proporzioni randomizzate | **PASS** | `docker exec falco3d-pipeline python tests/test_mannequin_generator.py` | 3.1s | Output console |
| **`tests/test_rigging_metrics.py`** | Benchmark baseline del rigger e misura del cross-bleed pesi via Blender | **PASS** | `docker exec falco3d-pipeline blender --background --python tests/test_rigging_metrics.py` | 3.8s | `tests/baseline_rigging_report.json` |
| **`tests/test_phase2a1_unified.py`** | Test di regressione per l'iterazione 2a.1 (sub-voxel refinement) | **PASS** | `docker exec falco3d-pipeline python tests/test_phase2a1_unified.py` | 12.0s | `tests/phase2a1_report.json` |
| **`tests/test_phase2a.py`** | Test preliminare Phase 2a (voxel curve skeleton iniziale) | **PASS** | `docker exec falco3d-pipeline python tests/test_phase2a.py` | 8.5s | `tests/phase2a_report.json` |
| **`tests/test_chrome_studio_e2e.js`** | Test E2E Chrome reale sulla Web UI Studio (`http://localhost:7860`): flusso completo editor, rig ed export | **PASS** | `node tests/test_chrome_studio_e2e.js` (con Chrome CDP 9222) | ~45s | Output console & export verificati |
| **`tests/test_phase_e_chrome_e2e.js`** | Test E2E Chrome reale Fase E (`PHASE_E_CHROME_E2E_OK`): 52 ossa (30 dita + 3 volto), 5 blendshapes, 0 errori console, GC `/app/tmp` verificato | **PASS** | `node tests/test_phase_e_chrome_e2e.js` (con Chrome CDP 9222) | ~35s | Output console + `exports/` |
| **`tests/test_mv_robot_all_clips_chrome_e2e.js`** | Test E2E Chrome reale Multi-View (`MV_ROBOT_8CLIPS_CHROME_E2E_OK`): Front+Back+Left, 52 ossa, 5 blendshapes, 8 clip + switcher UI | **PASS** | `node tests/test_mv_robot_all_clips_chrome_e2e.js` (con Chrome CDP 9222) | ~180s | Output console + `exports/` |
| **`tests/test_e2e_browser.py`** | Vecchio harness headless Python con polling progress (superato dagli E2E Chrome `.js`) | **NON VERIFICATO** | Script locale (richiede server 7860 e browser CDP) | ~45s | Output console |

### Dettaglio Onesto su `tests/test_metamorphic.py` (Esecuzione 26 Novembre 2026)
Dopo la correzione degli import legacy verso il package reale `falco3dgen`, la riesecuzione in container Docker `falco3d-pipeline` ha prodotto il seguente esito:
- **Scaling ($\times 1.5$)**: **PASS** (`0.0% H` errore massimo).
- **Yaw ($5^\circ$)**: **PASS** (`1.835% H` errore massimo).
- **Mirror ($X \to -X$)**: **FAIL** (`40.489 mm` errore residuo di simmetria).
- **Vertex Noise ($\sigma = 0.005 H$)**: **FAIL** (`5.371% H`, oltre la soglia di accettazione).

Questo debito di robustezza metamorfica è registrato in [11-LIMITI-NOTI-E-DEBITO.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/11-LIMITI-NOTI-E-DEBITO.md) ed è pianificato come intervento opzionale di ricalibrazione post-Fase F.

---

## 2. Inventario delle Fixture Disponibili (`tests/fixtures/`)

Le fixture sono memorizzate come file `.glb` standard accompagnati dal rispettivo file JSON di annotazione ground truth dei joint anatomici e protetti crittograficamente da hash SHA-256 in [tests/fixtures/gt_manifest.json](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/fixtures/gt_manifest.json).

### A. Fixture Sintetiche di Tuning (12 Mesh)
1. `fixture_canonical_tpose.glb`: Bipede standard in T-pose simmetrica (baseline per errore sub-voxel).
2. `fixture_canonical_apose.glb`: Bipede in A-pose naturale con braccia a 45°.
3. `fixture_hand_on_hip.glb`: Bipede con braccio sinistro flesso a toccare il fianco ($X \approx 0$).
4. `fixture_arm_forward.glb`: Bipede con braccio sinistro proteso in avanti lungo asse Y.
5. `fixture_big_head.glb`: Personaggio cartoon con testa ipertrofica (raggio cranio $> 0.35 H$).
6. `fixture_no_neck.glb`: Personaggio con testa incassata direttamente nel tronco senza collo.
7. `fixture_orientation_asym.glb`: Posa asimmetrica con inclinazione pelvica e un braccio sollevato.
8. `fixture_quadruped_dog.glb`: Mesh canina a 4 zampe per test del router.
9. `fixture_biped_bird.glb`: Uccello bipede stilizzato per test creature non-umanoidi.
10. `fixture_rigid_sword_chair.glb`: Spada conficcata in un trono (oggetto rigido inanimato).
11. `fixture_ambiguous_centaur_robot.glb`: Caso ibrido bipede/quadrupede per validare la richiesta di chiarimento all'utente (`ambiguous`).
12. `fixture_non_riggable_fused.glb`: Umanoide con arti e testa fusi in un unico blocco solido (scartato come non riggabile).

### B. Fixture Held-Out (Non Viste in Fase di Taratura)
Situate in `tests/fixtures/held_out/`:
- `held_out_alien_humanoid.glb`: Umanoide extraterrestre con proporzioni allungate.
- `held_out_spider_robot.glb`: Robot multi-arto inanimato/prop.
- `held_out_floating_drone.glb`: Drone fluttuante rigido.
- `held_out_slender_creature.glb`: Creatura snella dinamica.

### C. Fixture Reali Generate dalla Pipeline
- `real_fixture_paperino.glb`: Mesh reale di Paperino generata dal modello single-view (10 MB, ~100k vertici). Ramo atteso provvisorio `c` (`fused_base_humanoid_upper`, `requires_skeleton_editor=True`, `quality_gate_passed=False`, alternative `["static_export", "rigid_prop", "skeleton_studio"]`, `label_status: "provisional"` in attesa di conferma visiva utente): base inferiore fusa indivisibile (in `walk` `rig_integrity` strappa a `97.80x`) con parte superiore umanoide valida.
- `real_fixture_animal.glb`: Creatura quadrupede corazzata tipo tartaruga/armadillo generata da pipeline (3.7 MB), con 4 zampe corte e tozze, testa laterale e cresta di protuberanze sul guscio. Ramo atteso `c`, template `quadruped`, `requires_skeleton_editor=True` (skinning rigido del guscio tracciato per G5/Fase H).
- `real_fixture_object.glb`: Statua umana in bronzo (37.5 MB, uomo in piedi, braccio destro piegato con mano sul fianco, sinistro lungo il corpo, gambe chiuse e a contatto, capelli ricci, spalle alla camera frontale glTF `-Z`). Ramo atteso `b` (umanoide con arto bloccato/mano sul fianco), template `humanoid` (nota: l'etichetta storica "oggetto solido" / ramo `c` era errata e dovuta al falso `gnd=0` da mesh sdraiata).

> [!NOTE]
> Il punteggio storico `19/19` di [test_branch_classification.py](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/test_branch_classification.py) era misurato su oggetti `Trimesh` in memoria (dove scattava l'euristica dimensionale, lasciando `real_fixture_object`, `real_fixture_animal`, `real_fixture_paperino` e `fixture_quadruped_dog` sdraiati) e non copriva il percorso `.glb` di produzione (`rig_and_animate.py` / `estimate_humanoid_joints(glb_path)`).

---

## 3. Copertura Raggiunta vs Cosa NON è Ancora Coperto

### Aree Ora Coperte (Colmate rispetto allo snapshot precedente)
- **Skinning Geodetico V2, Fase D & Fase E**: coperti da `test_phase2_humanoid_quality.py`, `test_phase_d_multitrack_and_humanoid_extra.py` e `test_phase_e_hands_face_blendshapes.py` (copertura 100% vertici, barriere mediali/bilaterali, skinning rigido meccanico, 30 ossa dita non-distruttive + 5 blendshapes).
- **Import ed Esecuzione in Unity 6 (`6000.5.4f1` URP) & Blender 5.2.3 LTS**: validati con script di verifica automatizzati (`FalcoImportVerifier`, `FalcoPhaseDVerifier`, `FalcoAAAExportVerifier`, `FalcoPhaseEHumanoidVerifier`) su mesh statiche 4K PBR+AO, umanoidi 19/22/52 ossa + 5 blendshapes, `Generic` creature/meccanici e pacchetti da 8 clip animate (dettagli in [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md)).
- **Test End-to-End Web UI su Chrome Reale**: coperti da `test_chrome_studio_e2e.js`, `test_phase_e_chrome_e2e.js` e `test_mv_robot_all_clips_chrome_e2e.js` con controllo a zero errori console JS.

### Cosa NON è Coperto da Test Automatizzati
1. **CI Automatizzata GPU su Push (GitHub Actions / Runner)**: Non esiste una pipeline CI remota che esegua automaticamente i test unitari, i test Chrome E2E o la generazione neurale su GPU ad ogni push/commit; tutte le suite vengono lanciate manualmente in locale sul container `falco3d-pipeline`.
2. **Stress Test di Concorrenza HTTP Multi-Utente**: La mutua esclusione del semaforo GPU (`GpuExecutionGate`) è testata a livello unitario su 6 thread (`test_phase_a_vram_hands_semaphore.py`), ma mancano benchmark di carico HTTP prolungati sotto decine di richieste simultanee (fuori ambito per l'uso locale singolo utente).
3. **Casi Limite di Input Grafico Malformato**: Non esistono test sistematici su immagini ultra-risoluzione (> 8K), file corrotti/troncati o profili colore/canali alpha non standard.
4. **Linting, Type-Checking Statico e Formattazione Automatica**: Assenti (vedi sezione seguente).

---

## 4. Stato di Linting, Type-Checking e Formattazione

- **Type-Checking (Mypy / Pyright)**: **ASSENTE**. Nessun tool di type-checking statico è configurato. Nel codice (`app.py`, `falco3dgen/`) sono presenti type hints parziali (`Optional`, `Dict`, `Tuple`), ma non vengono validati sistematicamente.
- **Linter (Flake8 / Ruff / Pylint)**: **ASSENTE**. Nessun file di configurazione (`.flake8`, `ruff.toml`, `pyproject.toml`) è presente nella radice del progetto. Lo stile del codice presenta formattazione mista (indentazioni a 4 spazi, righe lunghe oltre 120 caratteri).
- **Formatters (Black / isort)**: **ASSENTE**. Nessun hook pre-commit o script di formattazione automatica attivo.
