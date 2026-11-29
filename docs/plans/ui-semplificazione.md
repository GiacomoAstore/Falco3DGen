# Piano: Semplificazione Web UI Falco3DGen

**Data:** 29 Novembre 2026
**Stato:** Fasi 1–5 implementate e verificate nell'interfaccia; Fase 6 esclusa
**Branch:** `main`
**Perimetro:** esclusivamente `index.html`, CSS/JavaScript UI, testi, layout e documentazione UI. Nessuna modifica a `app.py`, pipeline AI, baker, rigger, endpoint o esportazione.

## 1. Esito dell'analisi

### Problemi osservati

- Esistono due navigazioni concorrenti: `#step-1..3` e `#mode-tab-generate` / `#mode-tab-skeleton-studio`.
- La barra laterale espone contemporaneamente destinazione, modalita rig, risoluzione, seed, FOV, motore avanzato e opzioni rig.
- Le azioni 1-Click esistono sia in barra laterale sia nel viewer dello Studio.
- `#generate-btn`, `#extract-btn`, `#rig-btn` rimangono esposti indipendentemente dalla fase.
- Pulisci File e Pulisci Tutti i File competono con le azioni primarie.
- Low-VRAM, Baker e server status occupano separatamente la barra superiore.
- Lo Studio espone sempre la toolbar strutturale a nove azioni.
- Testi secondari e stati disabilitati non rispettano uniformemente i limiti di contrasto e leggibilita.
- La sidebar e 380 px fissa e manca il collasso responsive per laptop 1366x768.

### Stato UI gia presente nel worktree

Prima dell'inizio formale della Fase 0 erano gia presenti modifiche locali parziali:

- La seconda navigazione modalita e stata resa invisibile in CSS.
- E stato aggiunto un selettore Semplice/Avanzata.
- Alcuni controlli tecnici e pulizia file sono stati nascosti in modalita semplice.
- La toolbar strutturale e stata resa richiudibile solo da CSS in semplice.

Queste modifiche sono parziali e non approvate come redesign completo. Prima dell'esecuzione saranno rivalutate per evitare:

- perdita dei necessari ID DOM;
- rottura degli E2E;
- allineamento solo visivo con handler/backend ancora duplicati;
- cambiamento involontario dei gate rig/export.

## 2. Elementi critici e handler mappati

### Navigation e step

- `#step-1`, `#step-2`, `#step-3`
- `#panel-1`, `#panel-2`, `#panel-3`
- `#mode-tab-generate`, `#mode-tab-skeleton-studio`
- funzione `enterGeneratorMode()`
- funzione `enterSkeletonStudioMode(autoProposeIfReady)`
- funzione `setStep(num)`

### Azioni principali

- `#generate-btn`: avvio generazione
- `#extract-btn`: estrazione GLB
- `#rig-btn`: rigging/export
- `#oneclick-unity-btn`, `#oneclick-blender-btn`
- `#studio-oneclick-unity-btn`, `#studio-oneclick-blender-btn`
- `startRigAndAnimate(options)`
- `startOneClickPipeline(targetEngine)`

### Studio Scheletro

- `#studio-upload-glb-btn`, `#studio-upload-glb-input`
- `#skeleton-template-select`
- `#skel-validation-badge`
- `#skel-fallback-banner`
- `#skeleton-editor-hud`
- `#skeleton-structural-toolbar`
- `#skeleton-canvas-overlay`
- `#skel-symmetry-check`, `#skel-surface-place-check`
- `#guided-markers-btn`
- `#viewer-anim-switcher`, `#viewer-anim-buttons`

### Rig e export

- `#enable-skeleton-check`
- `#enable-animation-check`
- `#rig-type`
- `#rig-mode-selector`
- `#include-fingers-check`
- `#include-face-check`
- `#include-toes-check`
- `#allow-out-of-volume-export-check`
- `#export-name-modal`
- `#rebake-anim-btn`

### Stato e gestione file

- `#server-status-pill`
- `#baker-status-badge`
- `#btn-clear-cache`
- `#btn-clean-gallery`
- `/api/cache_status`

## 3. Dipendenze nei test E2E

### test_chrome_studio_e2e.js

Usa direttamente o indirettamente:

- `#server-status-pill`
- `#mode-tab-skeleton-studio`
- `#rig-mode-selector`
- `#generate-btn`
- `#extract-btn`
- `#skeleton-template-select`
- `#studio-upload-glb-input`
- `#skeleton-editor-hud`
- `#skeleton-structural-toolbar`
- `#skel-validation-badge`
- `#skel-add-chain-btn`
- `#skel-undo-btn`
- `#skel-redo-btn`
- `#include-fingers-check`
- `#include-face-check`
- `#rig-btn`
- `#export-name-modal`
- `#export-name-input`
- `#viewer-anim-switcher`
- `#btn-clear-cache`

### test_phase_e_chrome_e2e.js

Usa direttamente:

- `#server-status-pill`
- `#examples-grid`
- `#include-fingers-check`
- `#include-face-check`
- `#rig-type`
- `#rig-btn`
- `#export-name-modal`

Il test imposta anche rig e animazioni dalla UI prima dell'export.

### test_mv_robot_all_clips_chrome_e2e.js

Usa direttamente:

- `#server-status-pill`
- `#slot-left`, `#slot-right`
- `#radar-status-text`
- `#generate-btn`
- `#panel-2`, `#extract-btn`
- `#panel-3`, `#rig-controls`, `#rig-btn`
- `#include-fingers-check`
- `#include-face-check`
- `#rig-type`
- `#export-name-modal`
- `#viewer-anim-switcher`
- `#viewer-anim-buttons`

## 4. Approccio critico 1: Unificazione 1-Click/export

### Alternativa A - Wrapper UI unico

Mantieni gli stessi ID nei pulsanti esistenti ma ne nascondi i duplicati centrali. Aggiungi un unico menu Esporta che delega agli stessi handler `startRigAndAnimate()` / `startOneClickPipeline()`.

**Pro**

- Aggiornamento rapido e contenuto.
- Nessun cambiamento degli endpoint.
- Compatibile con la maggior parte dei test.

**Contro**

- Alcuni pulsanti possono restare duplicati nel DOM.
- Serve una forte gestione dei handler per evitare due azioni concorrenti.

### Alternativa B - Ristrutturazione DOM completa

Crea un unico menu Esporta e rimuovi dal DOM i vecchi 1-Click, sostituendoli con alias ID.

**Pro**

- UI semantica pulita.
- Nessuna duplicazione visuale o concettuale.

**Contro**

- I test che cercano gli ID esistenti possono rompersi.
- Richiede aggiornamenti coordinati dei test e maggiore rischio di regressione.

### Scelta proposta

Alternativa A nella prima fase: conservare tutti gli ID richiesti dai test, nascondere/traslocare i duplicati e delegarli alla stessa funzione. Eliminazione vera dal DOM solo dopo verifica e aggiornamento test.

## 5. Approccio critico 2: Modalita Semplice/Avanzata

### Alternativa A - CSS visibility/presets

Nasconde i controlli avanzati tramite classi sul `body` e conserva gli stessi valori DOM.

**Pro**

- Basso rischio per handler JavaScript.
- Valori avanzati restano disponibili senza migrazioni.
- Compatibile con test e default esistenti.

**Contro**

- Il DOM resta complesso.
- Alcuni pannelli possono essere visibilmente inconsistente senza logica JS contestuale.

### Alternativa B - Stato React-like frontend

Ristruttura il rendering dei pannelli e ricrea i campi in base alla modalita.

**Pro**

- DOM e stato UI più coerenti.

**Contro**

- Richiesta invasiva per SPA vanilla.
- Alto rischio di perdita binding/test.

### Scelta proposta

Alternativa A, estesa con una sola funzione di sincronizzazione della classe UI e del step corrente. Modalita avanzata chiara, modalita semplice in stato persistente.

## 6. Approccio critico 3: Navigazione

### Alternativa A - Nascondere il secondo tab

Il nuovo stepper resta la sola navigazione visibile; i vecchi tab restano nel DOM ma non competono visivamente.

**Pro**

- Preserva Studio standalone e test.
- Minimo rischio di regressione.

**Contro**

- Non elimina davvero la doppia navigazione dal DOM.

### Alternativa B - Reindirizzare i vecchi tab allo stepper

Nasconde i vecchi tab e li collega agli step: Studio -> passo 3, Generazione -> passo 1.

**Pro**

- Navigazione concettualmente unica.

**Contro**

- Possibile conflitto con handler E2E che cercano i vecchi ID.

### Scelta proposta

Alternativa B con compatibilita: i vecchi tab rimangono nel DOM ma sono nascosti e conservano handler verso il nuovo step corrente.

## 7. Piano per fase

### Fase 1 - Navigazione e azioni

- Sostituire visivamente la doppia navigazione.
- Conservare `#step-1..3` come unica nav.
- Raggruppare export in menu Esporta con handler esistenti.
- Nascondere duplicati 1-Click.
- Spostare Pulisci File in Gestione file.
- Ridurre Low-VRAM/Baker/server in Stato.

### Fase 2 - Sidebar contestuale

- Passo 1: destinazione, modalita rig, preset.
- Passo 2: render e estrazione.
- Passo 3: tipo scheletro, export e opzioni rig.
- Avanzate richiudibile per tecnici.

### Fase 3 - Sorgente

- Upload principale più grande.
- Viste extra dietro + Aggiungi altre viste.
- Da immagine / Da testo visivamente separati.
- Radar come contatore.
- Viste 360 Beta tra viste aggiuntive.

### Fase 4 - Rig

- Messaggio iniziale risultato scheletro.
- Modifica ossa richiudibile.
- Azioni distruttive separate.
- Viewer ingrandito.
- Clip switcher leggibile.

### Fase 5 - Stile

- Responsive 1366/1280 e mobile.
- Contrasto minimo.
- Colori semantici.
- Stato disabilitato leggibile.
- Testo minimo 12 px.

### Fase 6 - Modalita avanzata

Opzionale; implementazione consigliata solo dopo approvazione esplicita separata.

## 8. Rischi

- Test E2E potrebbero assumere la visibilita degli elementi e fallire per nascita CSS.
- L'ordine delle operazioni stop_on_editor_required deve restare invariato.
- Non alterare i toggle rig/Fase E o i loro default.
- Non cambiare le opzioni di estrazione 1536/Euler AAA/NAF 1024.
- Non spostare export fuori da exports.
- Un redesign troppo invasivo potrebbe perdere il Studio standalone.
- Nella modifica UI non dichiarare PASS su gate volume/rig falliti.

## 9. Verifica richiesta per ogni fase

Per il metodo aggiornato, usare Chrome headless con profilo temporaneo e porta CDP separata dalla sessione dell'utente; verificare `/app_config` e `#server-status-pill`.

Dopo ogni fase, eseguire il controllo concordato via Web UI:

1. `tests/test_chrome_studio_e2e.js --fast-studio --skip-cleanup`.
2. Verificare zero eccezioni/console; non eseguire Phase E né il test MV se la galleria non contiene fixture adatte.
3. Per la Fase 1 acquisire Sorgente e Studio standalone ai viewport 1366×768, 1920×1080 e 3440×1408; misurare `scrollWidth`, `clientWidth` e altezza utile del viewer.

## 10. Esito dell'esecuzione UI (29 Novembre 2026)

- Implementate le Fasi 1–5 nell'interfaccia; modalità Semplice/Avanzata esistente lasciata invariata, Fase 6 saltata.
- Scelta meno invasiva: conservati gli ID e gli handler esistenti, con menu e comandi di navigazione che li riusano; nessun test o backend modificato.
- `#include-toes-check` ripristinato checked; `include_toes` inviato dalla UI alla proposta Studio e al rig. Con `fixture_canonical_apose.glb` la proposta è stata di 19 ossa: il backend ignora `include_toes` in `/api/skeleton/propose`.
- Il test Chrome headless isolato è passato dopo aver reso nascosto per default il pulsante esempio, evitando che appaia prima del completamento di `/api/samples`; 0 errori console.
- Misure overflow: 1366/1366, 1920/1920 e 3440/3440 px per Sorgente e Studio. Viewer: 673, 964 e 1269 px.
- Screenshot persistenti: `docs/state/screenshots/06_phase1_source_1366x768.png` fino a `11_phase1_studio_3440x1408.png`.
- Phase E non rieseguita: galleria vuota, nessun modello umanoide disponibile. I gate rig restano riportati come fallimenti/limiti e non sono stati forzati.
3. Verificare la modale nome obbligatoria.
4. Verificare export Unity/Blender esclusivamente sotto `exports/<nome>/`.
5. Verificare gate trasparenti in caso di volume/rig_integrity negativo.
6. Aggiornare `docs/state/06-UI-GRAFICA.md`, `CHANGELOG.md`, `docs/plans/STATO-LAVORO.md`.
7. Creare uno commit Conventional per fase su `main`.

## 10. Assunzioni

- Il primo intervento resta solo visivo: nessun handler backend viene modificato.
- Gli ID DOM esistenti restano presenti finche i test non vengono aggiornati deliberatamente.
- Modalita Semplice/Avanzata e considerata opzionale e verra implementata solo dopo approvazione separata.
- Gli export con gate fallito restano override-only e trasparenti.
