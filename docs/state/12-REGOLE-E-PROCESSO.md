# 12. Regole di Progetto, Governance e Flusso di Lavoro
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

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

### B. Regole di Progetto Specifiche ([GEMINI.md](file:///c:/Users/Utente/Downloads/Falco3DGen/GEMINI.md))
1. **Test Esclusivamente da Interfaccia Web (UI)**:
   - Qualsiasi test di accettazione finale end-to-end (dalla generazione da testo/immagine fino all'export e al rigging dell'utente) deve essere eseguito direttamente tramite browser web (**Google Chrome** o **Brave**) su `http://localhost:7860`.
   - È vietato convalidare l'accettazione finale bypassando la UI con script backend o chiamate CLI isolate.
2. **Deroga Tecnica per Test Algoritmici e Benchmark**:
   - È consentita da terminale l'esecuzione di test algoritmici, pytest e unit test di qualsiasi modulo (es. calcolo metriche su fixture, validazione matematica di joint, EDT ed SDF clamping) per consentire un'iterazione rapida di sviluppo senza overhead grafico.
3. **Aggiornamento Obbligatorio della Documentazione Post-Test UI**:
   - Ogni modifica sostanziale al codice convalidata su UI richiede l'aggiornamento immediato e contestuale dei documenti opportuni (`docs/state/`, `CHANGELOG.md` e `docs/plans/`), quale condizione vincolante per considerare concluso il task.

---

## 2. Flusso di Lavoro Git (Branching, Tagging e Commit)

### Convenzioni sui Branch
- **`main`**: Ramo stabile contenente il codice originario della pipeline Neurale Falco3DGen e l'interfaccia Gradio di base.
- **`feat/rigging-v2`**: Ramo dedicato allo sviluppo del nuovo motore di rigging, contenente i moduli `Falco3DGen/rigging/`, le fixture di test e gli ADR.
- **`docs/state-snapshot`**: Ramo corrente di sola lettura sul codice, creato per congelare la documentazione dello stato reale dell'intero progetto senza alterare l'applicazione.

### Convenzioni sui Commit e Tag
- I messaggi di commit seguono lo standard **Conventional Commits**:
  - `feat(...)`: Nuove funzionalità algoritmiche o architetturali.
  - `docs(...)`: Aggiunta o aggiornamento della documentazione tecnica.
  - `test(...)`: Aggiunta di fixture, suite di test metamorfici o report.
  - `fix(...)`: Correzione di bug identificati e convalidati.
- **Tag Ufficiali**:
  - `phase-2a2`: Rilascio dell'iterazione 2a.2 con benchmark unificato e manifest crittografico SHA-256.
  - `phase-2a-final`: Chiusura e congelamento formale della Fase 2a (stima joint umani, fast-path v0).

---

## 3. Processo di Approvazione del Committente

Il progetto segue un modello di governance stringente guidato dal committente:
1. **Nessuna Modifica Senza Approvazione Preventiva**: L'agent propone un documento di piano dettagliato (es. [docs/plans/rigging-v2.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/plans/rigging-v2.md)). Il codice applicativo non viene toccato finché il committente non approva esplicitamente la fase o l'iterazione.
2. **Sola Lettura sui File Legacy Protetti**: File critici come `Falco3DGen/utils/blender_rig_pipeline.py` sono stati posti sotto vincolo di non-modifica per preservare il funzionamento del sistema legacy fino al completamento e collaudo del nuovo rigger.
3. **Metriche Oggettive di Accettazione**: I report devono includere metriche non circolari (distinguendo controlli di sanità come il clamping SDF dalle metriche reali di errore rispetto a ground truth).

---

## 4. Cronologia delle Decisioni e Cambi di Rotta Strategici

```mermaid
flowchart TD
    D1["1. Avvio Progetto: Pipeline Neurale + Rigger Legacy Monolitico\n(blender_rig_pipeline.py su pose T canoniche)"] --> D2
    D2["2. Crisi di Scalabilità: Deformazioni Gravi su Pose Flesse\n(Cross-bleed fino al 34%, braccia tese assunte lungo X)"] --> D3
    D3["3. Proposta Piano Rigging V2 (4 Fasi)\n(Fase 1: Router, Fase 2: Joint, Fase 3: Skinning, Fase 4: Export)"] --> D4
    D4["4. Ampliamento Perimetro: Gestione di QUALSIASI Categoria\n(Non solo cartoon/umanoidi: router a 3 rami per oggetti, animali e umanoidi)"] --> D5
    D5["5. Iterazioni di Stima Joint Umanoidi (Fase 2a)\n- 2a: Voxel curve skeleton\n- 2a.1: Sezioni continue sub-voxel (< 2.5% H)\n- 2a.2: Test metamorfici e manifest SHA-256"] --> D6
    D6["6. Cambio di Rotta del Committente: Stop Micro-Tarature\n(Congelamento Fase 2a al tag phase-2a-final come fast-path v0)"] --> D7
    D7["7. Snapshot Documentale Globale (docs/state-snapshot)\n(Fotografia esaustiva e oggettiva del sistema oggi prima di qualsiasi sviluppo)"]
```

