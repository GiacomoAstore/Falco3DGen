# Regole di Progetto Falco3DGen

## 1. Test Esclusivamente da Interfaccia Web (UI)
- **Regola Obbligatoria**: Da ora in avanti, **TUTTI i test di generazione, preprocessing, rigging ed export devono essere eseguiti direttamente tramite l'interfaccia utente (Web UI)** all'indirizzo `http://localhost:7860`, utilizzando il browser (**Google Chrome** o **Brave**).
- **Vietato**: Eseguire test di generazione o export tramite script CLI/backend bypassando l'interfaccia utente, a meno di esplicita richiesta dell'utente.
- **Flusso del Test**:
  1. Verificare che il server sia raggiungibile e che `#server-status-pill` mostri `AI Ready | Blender Ready`.
  2. Aprire/guidare la pagina nel browser.
  3. Caricare l'immagine o inserire il testo attraverso i controlli della Web UI.
  4. Cliccare i pulsanti di generazione (`#generate-btn`, `#extract-btn`, `#rig-btn`) dall'interfaccia.
  5. Verificare visivamente il risultato, i frame di preview 3D, gli errori di console del browser e i download.

## 2. Deroga tecnica per test algoritmici e benchmark
- **Ammessi da Terminale**: L'esecuzione di test algoritmici, pytest e unit test di qualsiasi modulo (es. calcolo metriche su fixture, validazione matematica di joint ed SDF) può avvenire da riga di comando per iterazione tecnica rapida.
- **Resta Obbligatorio via Web UI (Chrome/Brave)**: Qualsiasi test di accettazione finale end-to-end (dalla generazione dell'immagine/testo fino all'export e al rigging dell'utente) deve essere eseguito direttamente tramite browser all'indirizzo `http://localhost:7860`.

## 3. Aggiornamento Obbligatorio della Documentazione Post-Test UI
- **Regola Obbligatoria**: Ogni volta che viene apportata una modifica sensata e sostanziale al codice (nuove funzionalità, correzioni di bug, modifiche alla pipeline o all'architettura) e **dopo che tale modifica è stata collaudata con successo direttamente sull'interfaccia utente (Web UI)** tramite browser Chrome/Brave secondo la Regola 1, l'assistente **DEVE aggiornare contestualmente i documenti di progetto opportuni**:
  - `docs/state/`: aggiornare i documenti specialistici pertinenti (es. `04-PIPELINE.md` per cambiamenti di flusso/tempi, `05-FUNZIONI.md` per nuovi endpoint o cambi di stato, `07-EXPORT-BLENDER-UNITY.md` per parametri di export, `08-RIGGING-STATO.md` per il rigger, `11-LIMITI-NOTI-E-DEBITO.md` per bug risolti o nuovi debiti).
  - `CHANGELOG.md`: registrare sinteticamente la modifica, la data e l'impatto nella sezione `[Unreleased]`.
  - `docs/plans/`: aggiornare piani e Architecture Decision Records (ADR) se la modifica impatta decisioni strutturali o requisiti concordati.
- **Vincolo di Completamento**: Nessun task o iterazione di codice può essere dichiarata conclusa se la documentazione corrispondente non riflette fedelmente il nuovo stato verificato.

## 4. Gestione Totalmente Automatica del Browser (Zero Intervento Utente)
- **Regola Obbligatoria**: Prima di delegare qualsiasi test al subagent `browser` o iniziare un collaudo Web UI, l'assistente DEVE eseguire autonomamente `powershell -ExecutionPolicy Bypass -File scripts/ensure_browser_ready.ps1` (o verificare che la porta 9222 sia attiva) per garantire che Google Chrome (o Brave) sia aperto a schermo con remote debugging attivo.
- **Divieto Assoluto**: È TASSATIVAMENTE VIETATO chiedere all'utente di avviare il browser, navigare su `chrome://inspect`, abilitare porte di debug o gestire processi orfani. Qualsiasi avvio, ripristino o apertura di finestra deve avvenire in modo trasparente, autonomo e istantaneo da parte dell'assistente.

## 5. Destinazione Esclusiva degli Export (`exports/`)
- **Regola Obbligatoria**: Tutti i file esportati dalla pipeline (FBX, GLB, BLEND, texture PNG, manifest JSON) devono essere generati e salvati **esclusivamente nella cartella `exports/` del progetto** (`exports/`).
- **Divieto Assoluto**: È tassativamente vietato copiare, trasferire o esportare file in cartelle esterne al repository (es. cartelle Unity esterne, cartella Downloads dell'utente, Desktop o altre cartelle di sistema). Nessuno script o comando deve inquinare percorsi fuori da `exports/`. Sarà l'utente a prelevare o importare i file esportati secondo le proprie necessità.

## 6. Sviluppo Esclusivamente sul Branch `main`
- **Regola Obbligatoria**: Tutte le modifiche, i test e i commit devono essere eseguiti **direttamente sul branch `main`**.
- **Divieto Assoluto**: È tassativamente vietato creare o staccare nuovi branch (es. `git checkout -b`, `git switch -c`, `git branch <nome>`), salvo esplicita richiesta dell'utente.

## 7. Zero Falsi Verdi su Rigging e Deformazione Animata
- **Regola Obbligatoria**: Non dichiarare MAI superato (`PASS`) un export riggato o animato basandosi solo sul `quality_gate` statico (zero-area/NaN/texture) o su `avatarHuman=true` / `mappedBones>=19` di Unity.
- **Criterio Minimo**: Un rig è accettabile solo se supera anche il controllo di deformazione e integrità anatomica post-skinning (`rig_integrity`: stretch animato degli edge, giunti/extra-bones dentro il volume SDF, assenza di contaminazione testa↔braccia e split bilaterale di singole componenti gamba) **e**, quando si valuta la qualità visiva o di rigging, previa ispezione dei fotogrammi/render animati.

## 8. Override Trasparenti e Lookup Dinamico delle Metriche
- **Override Non Distruttivi**: Quando un override manuale (es. `force_humanoid=true`) forza il rigging su una posa o geometria rifiutata dall'analisi automatica, il manifest e l'interfaccia NON devono falsificare `quality_gate_passed=true` né scartare `pose_analysis`, `fallback_reason` o `riggability.warnings`.
- **Niente Indici Anatomici Hardcoded**: Negli script di verifica Unity/Blender, indici di muscoli, ossa o canali vanno risolti dinamicamente per nome (es. `HumanTrait.MuscleName`), mai con numeri magici fissi (caso storico: indice `44`/`53` letto come Forearm Twist invece di `Hand Down-Up`).

## 9. Standard Rig e Animazioni e Gate (`docs/standard_animation/`)
- Prima di toccare scheletro, pesi o clip leggi `docs/standard_animation/layers.md`; non caricare altri file della cartella se non richiesto dallo strato corrente.
- **Mai creare, validare o dichiarare PASS animazioni su un rig difettoso**: se scatta un gate di `layers.md` (ossa obbligatorie mancanti non riparabili, `rig_integrity` o `quality_gate_passed` falliti, `pose_severity=extreme_pose`, `requires_skeleton_editor=true`) fermati e riferisci in una riga.
- Sorgente clip prima di R3a e Cancelli Visivi #1/#2 della Fase R spettano all'utente: l'agente non decide e non supera.
- Nessun `git push`, nessun nuovo branch; i tag sono ammessi solo se previsti dal piano (es. `pre-rename`).


