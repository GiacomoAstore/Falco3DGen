# 13. Registro delle Decisioni e Domande Aperte
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

> [!NOTE]
> **Sintesi Stato Decisionale (26 Novembre 2026)**: Delle 10 domande architetturali originarie, **9 (`Q1–Q9`) sono state DECISE e IMPLEMENTATE su `main`**. Resta formalmente aperta **una sola domanda (`Q10`)**, relativa all'eventuale modalità 100% air-gapped offline.

---

## 1. Decisioni di Business, Target Utente e Licenze

### Q1. Destinazione d'Uso Primaria dell'Applicazione — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Strumento workstation per **uso personale locale AAA** orientato a pipeline **Unity 6 (`6000.5.4f1` URP)** e **Blender Studio (`5.2.3 LTS`)**, con export organizzati in `exports/<nome>/{unity,blender}/` pronti all'importazione diretta (statici, umanoidi Mecanim 52 ossa + blendshapes, creature `Generic` e `mechanical_prop`).

### Q2. Modello di Distribuzione e Vincoli di Licenza — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Esecuzione **locale on-premise in Docker** (`falco3d-pipeline`) per uso personale. In questo perimetro le licenze non commerciali di **DINOv3** e **RMBG-2.0** non sono bloccanti. Resta invariato il vincolo che, prima di qualsiasi eventuale rilascio commerciale o SaaS, tali modelli andrebbero sostituiti con alternative permissive (es. DINOv2 / BiRefNet).

---

## 2. Decisioni Tecniche e Requisiti di Rigging

### Q3. Requisiti Unity Mecanim: Humanoid vs Generic — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Adottato **routing multi-track** completo (`humanoid`, `creature_generic`, `prop_static`, `prop_mechanical` in Fase D):
  - Gli umanoidi esportano sempre un Avatar **`Humanoid`** Mecanim valido (`19` ossa base fino a `52` con dita/volto) con opzione `--normalize_bind_pose` e analisi severità posa (`analyze_humanoid_pose_severity`).
  - Creature non-umanoidi e oggetti meccanici articolati esportano come rig **`Generic`** (con skinning geodetico o rigido al 100% per `mechanical_prop`).
  - Gli oggetti statici esportano con `AnimationType.None`.

### Q4. Livello di Dettaglio dello Scheletro (Dita e Volto) — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Implementato in **Fase E** ([hand_face_rig.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/hand_face_rig.py)) un sistema **non distruttivo** (zero modifiche ai vertici originali, dopo la rimozione definitiva del vecchio grafting `falco3dgen/anatomy/`): **30 ossa dita Mecanim** (3 falangi × 5 dita × L/R) + **3 ossa facciali** (`Jaw`, `LeftEye`, `RightEye`) + **5 blendshapes** (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`), attivabili tramite i toggle UI `#include-fingers-check` e `#include-face-check` e verificati in Unity 6 `6000.5.4f1` (`mappedHumanBones=52`, `blendShapeCount=5`).

### Q5. Motore Neurale per Animali e Creature (UniRig) — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: **UniRig escluso dal perimetro operativo**. Il supporto a creature e animali è risolto dal motore geometrico multi-template v2 (`quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`) combinato con l'**Editor Scheletro 3D interattivo** in Web UI (Fase 4).

---

## 3. Vincoli Hardware, Prestazioni e Pipeline

### Q6. Budget Hardware di Riferimento (VRAM Minima Target) — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Calibrato su GPU consumer **16 GB VRAM** (riferimento: **RTX 5070 Ti `15.89 GB` Blackwell `sm_120`**) con:
  - `LOW_VRAM=1` safe-by-default e `GpuExecutionGate(max_concurrent=1)` (`409 Busy` su pulizia cache durante job GPU);
  - `FastCache` persistente su volume Docker nativo (`falco3d_fastcache`, load `0.4s–4.1s`);
  - `NAF 1024` in `torch.bfloat16` su GPU `>= 12 GB` (fallback `512` sotto `12 GB` o su OOM);
  - tuning `glibc` (`MALLOC_ARENA_MAX=2` + `malloc_trim(0)`) per prevenire OOM consecutivi nel container WSL2.

### Q7. Trade-Off Velocità vs Precisione Geometrica — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Default orientato alla **massima fedeltà AAA**: risoluzione **`1536`**, solutore on-manifold **`euler_aaa` (18 step)** (con `FlowEulerGuidanceIntervalSampler` dopo la rimozione del codice morto `FlowAB2*`), target **`250k` poly** e Baker GPU PBR 4K lossless + High->Low Normal + Cavity AO (`to_glb_aaa`). L'utente può comunque selezionare `euler` (12 step veloce) o `euler_ultra` (24 step cinema) da UI.

### Q8. Convenzione Assi e Allineamento Frontale — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Formalizzata e implementata (`ADR-002`) la **normalizzazione globale a `-Y` forward** in Blender tramite rilevamento geometrico `detect_facing_direction_vertices()` + `normalized_facing_axis="-Y"` per ossa facciali/blendshape, con export FBX Unity standard **`-Z` Forward / `+Y` Up** e correzione dell'inversione azimut Multi-View (`Left=90°`, `Right=270°`).

---

## 4. Gestione Dati, Storage e Connettività

### Q9. Policy di Conservazione File e Spazio Disco — `DECISA / IMPLEMENTATA`
- **Decisione su `main`**: Implementata gestione automatica completa in [tmp_storage_gc.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/tmp_storage_gc.py) e [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py):
  - rimozione immediata in `finally:` delle cartelle di lavoro `tmp/rig_*` e `tmp/rebake_*`;
  - TTL automatico **`1800s` (30 minuti)** e quota disco LRU **`1024 MB`** (isteresi `85%`, protezione file attivi/recenti `180s` + `ActivePathRegistry`) su `/app/tmp` e sweep `/tmp/gradio`, eseguiti allo startup e ogni `300s` dal demone `falco3d-tmp-gc`;
  - destinazione esclusiva degli export permanenti in `exports/<nome>/{unity,blender}/` (Regola 5) + pulsanti UI manuali *Pulisci File* / *Pulisci Tutti i File*.

### Q10. Esecuzione 100% Offline / Air-Gapped vs CDN/HuggingFace — `APERTA` (Unica Domanda Aperta)
- **Domanda**: L'ambiente deve poter operare in totale isolamento di rete (*air-gapped* 100% offline), vendoring in locale le librerie frontend (Three.js, font/icone) e bloccando rigidamente HuggingFace con `HF_HUB_OFFLINE=1`?
- **Stato / Default Corrente su `main`**: La cache locale dei pesi HuggingFace viene già riutilizzata dal bind mount, ma **`HF_HUB_OFFLINE=1` non è forzato** (ammessi check metadati/download on-demand come Zero123++) e [index.html](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html) carica ancora asset/librerie frontend da CDN esterne. Finché non emerge un requisito air-gapped, il default corrente resta sufficiente per la workstation locale.

---

## 5. Decisioni Opzionali Post-Fase F (Backlog Non Bloccante)

| Tema | Contesto | Azione Opzionale |
| :--- | :--- | :--- |
| **Backup Locale Wheel Blackwell (`sm_120`)** | I 6 `.whl` CUDA 13.0 / `sm_120` in [Dockerfile:52-58](file:///c:/Users/Utente/Downloads/Falco3DGen/Dockerfile#L52-L58) dipendono da una release GitHub esterna (`LDYang694/Storages`). | Salvare una copia offline dei file `.whl` in un archivio locale (fuori Git) per garantire rebuild riproducibili nel tempo. |
| **Ricalibrazione `tests/test_metamorphic.py`** | Dopo il fix import `falco3dgen`, Scaling (`0.0% H`) e Yaw (`1.835% H`) passano, mentre Mirror (`40.489 mm`) e Noise (`5.371% H`) falliscono. | Indagare e ridurre l'asimmetria residua L/R e la sensibilità al rumore superficiale nello stimatore joint v2. |
