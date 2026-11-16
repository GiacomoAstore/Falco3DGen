# Regole di Progetto Pixal3D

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

