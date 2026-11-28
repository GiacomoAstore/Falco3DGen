# 12. Regole di Progetto, Governance e Flusso di Lavoro
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Regole Vincolanti Attive di Progetto

Il lavoro sul codice e sulla documentazione di Falco3DGen è governato da regole vincolanti inderogabili:

### A. Regola Globale: Ragionamento Obbligatorio Prima dell'Azione
Ogni intervento dell'assistente AI deve seguire rigorosamente la sequenza formale ed esplicita:
$$\text{Analisi} \longrightarrow \text{Piano} \longrightarrow \text{Esecuzione} \longrightarrow \text{Verifica}$$
- **Divieto di Soluzione Improvvisata**: Prima di modificare file o lanciare comandi, l'agent deve esplicitare il problema reale, i vincoli noti, almeno due approcci alternativi (pro/contro) e la motivazione della scelta.
- **Scomposizione in Passi**: I task complessi devono essere numerati preventivamente.
- **Root Cause Obbligatoria per Bug Fix**: È vietato modificare codice senza aver prima dichiarato la causa radice provata (log, lettura codice, riproduzione). Vietato il pattern *"provo e vedo se funziona"*.
- **Divieto di Scorciatoie su Ambiguità**: Se una specifica è incompleta, è obbligatorio chiedere chiarimenti o dichiarare l'assunzione adottata.

### B. Le 6 Regole di Progetto Vigenti ([GEMINI.md](file:///c:/Users/Utente/Downloads/Falco3DGen/GEMINI.md))

1. **Regola 1 — Test Esclusivamente da Interfaccia Web (UI)**:
   - Tutti i test di generazione, preprocessing, rigging ed export di accettazione finale devono essere eseguiti direttamente tramite l'interfaccia utente Web UI su `http://localhost:7860`, utilizzando **Google Chrome** o **Brave**.
   - È vietato convalidare generazione o export tramite script CLI/backend bypassando la UI (salvo richiesta esplicita dell'utente).
   - Flusso obbligatorio: verifica `#server-status-pill` (`AI Ready | Blender Ready`) -> caricamento input in UI -> click sui pulsanti `#generate-btn`, `#extract-btn`, `#rig-btn` -> verifica visiva preview 3D, console browser (0 errori) e download.
2. **Regola 2 — Deroga Tecnica per Test Algoritmici e Benchmark**:
   - È consentita da terminale l'esecuzione di test algoritmici, `unittest`/`pytest` e benchmark di modulo (es. calcolo metriche su fixture, validazione matematica joint/SDF, test GC/semaforo) per iterazione tecnica rapida.
   - Resta obbligatorio via Web UI (Chrome/Brave) qualsiasi test di accettazione finale end-to-end.
3. **Regola 3 — Aggiornamento Obbligatorio della Documentazione Post-Test UI**:
   - Dopo ogni modifica sostanziale al codice collaudata con successo via Web UI, l'assistente deve aggiornare contestualmente i documenti di progetto pertinenti (`docs/state/`, `CHANGELOG.md`, `docs/plans/`).
   - Nessuna iterazione di codice può essere dichiarata conclusa finché la documentazione non riflette fedelmente lo stato verificato.
4. **Regola 4 — Gestione Totalmente Automatica del Browser (Zero Intervento Utente)**:
   - Prima di delegare qualsiasi test al browser o iniziare un collaudo Web UI, l'assistente deve eseguire autonomamente `powershell -ExecutionPolicy Bypass -File scripts/ensure_browser_ready.ps1` ([ensure_browser_ready.ps1](file:///c:/Users/Utente/Downloads/Falco3DGen/scripts/ensure_browser_ready.ps1)) o verificare che la porta `9222` (CDP) sia attiva per garantire Chrome/Brave aperto con remote debugging pronto.
   - È tassativamente vietato chiedere all'utente di avviare il browser, aprire `chrome://inspect`, abilitare porte di debug o gestire processi orfani.
5. **Regola 5 — Destinazione Esclusiva degli Export (`exports/`)**:
   - Tutti i file esportati dalla pipeline (`.fbx`, `.glb`, `.blend`, texture `.png`, manifest `.json`) devono essere salvati **esclusivamente** dentro la cartella `exports/` del repository (`exports/<nome>/{unity,blender}/`).
   - È tassativamente vietato copiare, trasferire o esportare file in cartelle esterne al repository (es. progetti Unity esterni, Desktop, Downloads o cartelle di sistema).
6. **Regola 6 — Sviluppo Esclusivamente sul Branch `main`**:
   - Tutte le modifiche, i test e i commit devono essere eseguiti **direttamente sul branch `main`**.
   - È tassativamente vietato creare o staccare nuovi branch (`git checkout -b`, `git switch -c`, `git branch <nome>`), salvo esplicita richiesta dell'utente.

---

## 2. Flusso di Lavoro Git (Branching, Tagging e Commit)

### Modello Solo-`main`
- **`main`**: Unico branch operativo attivo del repository (in conformità alla **Regola 6** di [GEMINI.md](file:///c:/Users/Utente/Downloads/Falco3DGen/GEMINI.md)). Contiene integralmente la pipeline Neurale Falco3DGen, il motore di rigging v2 (Fasi 1–4 + Fase D + Fase E), il baker PBR 4K AAA, la pipeline Multi-View `pipeline_mv.json`, il GC `/app/tmp` e la documentazione aggiornata.
- **Pulizia Rami Remoti/Obsoleti (26 Novembre 2026)**: Il vecchio ramo remoto `origin/feat/universal-3d-pipeline` è stato eliminato definitivamente. I vecchi branch storici di sviluppo/snapshot non sono più attivi; ogni nuova modifica confluisce linearmente su `main`.

### Convenzioni sui Commit e Tag
- I messaggi di commit seguono lo standard **Conventional Commits**:
  - `feat(...)`: Nuove funzionalità algoritmiche, UI o architetturali.
  - `docs(...)`: Aggiunta o aggiornamento della documentazione tecnica.
  - `test(...)`: Aggiunta di fixture, suite di test o verifiche E2E.
  - `fix(...)`: Correzione di bug identificati e convalidati.
  - `chore(...)`: Pulizia rami/codice morto, manutenzione dipendenze o storage.
- **Tag Storici Preservati**:
  - `phase-2a2`: Rilascio storico dell'iterazione 2a.2 con benchmark unificato e manifest crittografico SHA-256.
  - `phase-2a-final`: Congelamento storico della Fase 2a (stima joint umani, fast-path v0).

---

## 3. Processo di Approvazione e Qualità

Il progetto segue un modello di governance guidato dal committente:
1. **Pianificazione Esplicita per Fasi**: Gli interventi architetturali complessi sono preceduti da un documento di piano in `docs/plans/` (es. [docs/plans/rigging-v2.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/plans/rigging-v2.md)) e approvati dal committente prima dell'implementazione.
2. **Evoluzione Controllata del Pipeline Blender**: [falco3dgen/utils/blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py) (un tempo congelato come legacy) è oggi evoluto e protetto da una suite multi-livello (unit test Python/Blender, Chrome Web UI E2E e verificatori automatici Unity 6 `6000.5.4f1`).
3. **Metriche Oggettive di Accettazione**: Ogni iterazione richiede evidenze misurabili (test unitari verdi, `0` errori JS su Chrome reale, metriche PBR/rigging in Unity 6 / Blender 5.2.3 LTS e tracciamento nel [CHANGELOG.md](file:///c:/Users/Utente/Downloads/Falco3DGen/CHANGELOG.md)).

---

## 4. Cronologia delle Decisioni e Cambi di Rotta Strategici

```mermaid
flowchart TD
    D1["1. Avvio Progetto: Pipeline Neurale + Rigger Monolitico\n(blender_rig_pipeline.py su pose T canoniche)"] --> D2
    D2["2. Rigging V2 & Studio 3D (Fasi 1-4)\n(Router multi-categoria, skinning geodetico v2, mocap BVH, editor scheletro 3D)"] --> D3
    D3["3. Rebranding Falco3DGen & Qualità AAA PBR 4K\n(Baker GPU 4K bit-exact + Cavity AO, default 1536, NAF 1024 bf16, FastCache)"] --> D4
    D4["4. Hardening & Fasi D/E\n(LOW_VRAM=1, GpuExecutionGate, multi-track, 52 ossa dita/volto + 5 blendshapes)"] --> D5
    D5["5. Coerenza Multi-View & Export 8 Clip\n(pipeline_mv.json, azimut 90/270, exports/nome/unity+blender, Unity 6 verificato)"] --> D6
    D6["6. Pulizia Codice Morto, GC /app/tmp & Allineamento su main\n(Rimozione rami/moduli morti, tmp_storage_gc.py, docs/state 100% allineati)"]
```
