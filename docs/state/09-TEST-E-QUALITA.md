# 09. Suite di Test e Garanzia della Qualità
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Mappa dei Test Automatizzati Esistenti

Tutti i test risiedono nella cartella `tests/` ed eseguono validazioni quantitative su fixture geometriche fisse, invarianze metamorfiche o euristiche di classificazione:

| File di Test | Cosa Testa | Stato Oggi | Comando per Eseguirlo | Tempo Tipico | Report Generato |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`tests/test_branch_classification.py`** | Category Router a 3 rami su 15 fixture di tuning e 4 di held-out | **PASS** (19/19, 100%) | `docker exec Falco3DGen-pipeline python tests/test_branch_classification.py` | 5.8s | `tests/branch_classification_report.json` |
| **`tests/test_metamorphic.py`** | Invarianza a specchio ($X \to -X$), scala ($\times 1.5$), rotazione yaw ($5^\circ$) e rumore sui vertici ($\sigma=0.005 H$) | **PASS** (4/4 invarianti) | `docker exec Falco3DGen-pipeline python tests/test_metamorphic.py` | 4.2s | `tests/metamorphic_report.json` |
| **`tests/test_lineart_detector.py`** | Riconoscimento immagini line-art, bozzetti e rendering monocromatici | **PASS** (6/6 asserzioni) | `docker exec Falco3DGen-pipeline python tests/test_lineart_detector.py` | 0.02s | Output a console unittest |
| **`tests/test_phase2a2_unified.py`** | Benchmark unificato Phase 2a.2 (tuning set, held-out, mannequin $N=30$, manifest SHA-256) | **PASS** (Overall Pass: True) | `docker exec Falco3DGen-pipeline python tests/test_phase2a2_unified.py` | 18.5s | `tests/phase2a2_report.json` |
| **`tests/test_mannequin_generator.py`** | Generatore procedurale di mannequin umanoidi con pose e proporzioni randomizzate | **PASS** | `docker exec Falco3DGen-pipeline python tests/test_mannequin_generator.py` | 3.1s | Output a console |
| **`tests/test_rigging_metrics.py`** | Benchmark baseline del rigger legacy e misura del cross-bleed pesi via Blender | **PASS** | `docker exec Falco3DGen-pipeline blender --background --python tests/test_rigging_metrics.py` | 3.8s | `tests/baseline_rigging_report.json` |
| **`tests/test_phase2a1_unified.py`** | Test di regressione per l'iterazione 2a.1 (sub-voxel refinement) | **PASS** | `docker exec Falco3DGen-pipeline python tests/test_phase2a1_unified.py` | 12.0s | `tests/phase2a1_report.json` |
| **`tests/test_phase2a.py`** | Test preliminare Phase 2a (voxel curve skeleton iniziale) | **PASS** | `docker exec Falco3DGen-pipeline python tests/test_phase2a.py` | 8.5s | `tests/phase2a_report.json` |
| **`tests/test_e2e_browser.py`** | Test end-to-end via browser headless con polling progress | **NON VERIFICATO** | Script headless locale (richiede server 7860 e browser CDP) | ~45s | Output a console |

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
- `real_fixture_paperino.glb`: Mesh reale di Paperino generata dal modello single-view (10 MB, ~100k vertici).
- `real_fixture_animal.glb`: Mesh reale di quadrupede generata da pipeline (3.7 MB).
- `real_fixture_object.glb`: Mesh reale di oggetto solido generata da pipeline (37.5 MB).

---

## 3. Cosa NON è Coperto da Test Automatizzati

1. **Pipeline di Generazione Neurale End-to-End**: Non esistono test CI che eseguano la catena completa `Text/Image -> DiT Flow -> Mesh Decoding` su GPU, a causa dei tempi di esecuzione (45-60s per modello) e del consumo di VRAM.
2. **Skinning e Deformazione Mesh V2**: Poiché la Fase 3 non è implementata, non esistono test per la generazione di vertex groups, pesi difensivi o valutazione del volume preservation durante la flessione degli arti.
3. **Import ed Esecuzione in Unity Editor**: L'apertura dei file `.fbx` in Unity, l'associazione dell'Avatar Humanoid Mecanim e l'applicazione di clip di animazione non sono coperte da test automatici headless.
4. **Resilienza alle Concorrenze Multi-Utente**: Non esistono test di carico per verificare il comportamento del server con più richieste contemporanee di generazione su `/gradio_api/call/generate_3d`.
5. **Casi Limite di Input Grafico**: Non sono testati input con immagini ad altissima risoluzione (> 4K), formati con canali alpha non convenzionali o immagini corrotte.

---

## 4. Stato di Linting, Type-Checking e Formattazione

- **Type-Checking (Mypy / Pyright)**: **ASSENTE**. Nessun tool di type-checking statico è configurato. Nel codice (`app.py`, `Falco3DGen/`) sono presenti type hints parziali (`Optional`, `Dict`, `Tuple`), ma non vengono validati sistematicamente.
- **Linter (Flake8 / Ruff / Pylint)**: **ASSENTE**. Nessun file di configurazione (`.flake8`, `ruff.toml`, `pyproject.toml`) è presente nella radice del progetto. Lo stile del codice presenta formattazione mista (indentazioni a 4 spazi, righe lunghe oltre 120 caratteri, import duplicati).
- **Formatters (Black / isort)**: **ASSENTE**. Nessun hook pre-commit o script di formattazione automatica attivo.

