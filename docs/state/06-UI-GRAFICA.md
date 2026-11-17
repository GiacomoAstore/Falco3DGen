# 06. Interfaccia Grafica Web (UI)
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Architettura dell'Interfaccia Web (`index.html`)

L'interfaccia utente è una Single Page Application (SPA) realizzata in HTML5, CSS3 moderno e Vanilla JavaScript, integrata con il client Gradio (`@gradio/client`) e servita direttamente da FastAPI via `GET /` ([app.py:484](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L484)).

### Struttura a Pannelli e Navigazione
Il layout principale è diviso orizzontalmente in due blocchi:
1. **Sidebar di Configurazione Sinistra** (`.sidebar`, larghezza fissa `380px`): contiene il logo, i selettori di risoluzione/seed/FOV, i parametri avanzati espandibili a fisarmonica, i controlli di rig e i pulsanti di download export.
2. **Main Content Destro** (`.main-content`): ospita la barra di navigazione a step in alto (`#step-1: Input Studio`, `#step-2: Multi-View`, `#step-3: 3D Studio & Export`) e tre pannelli a visibilità alternata (`.panel.active`):
   - **Pannello 1 (`#panel-1`)**: Studio di acquisizione input con tab alternativi per upload immagine 2D singola, prompt text-to-image e carosello orizzontale di campioni/modelli preesistenti.
   - **Pannello 2 (`#panel-2`)**: Viewport 3D interattivo PBR basato sul web component Google `<model-viewer>` con overlay dei controlli di visualizzazione (wireframe, reset camera).
   - **Pannello 3 (`#panel-3`)**: Griglia di acquisizione prospettica per multi-view (frontale, retro, sinistra, destra).

---

## 2. Flusso Utente Reale (Click-per-Click)

1. **Caricamento Pagina**: Il browser contatta `http://localhost:7860`. Lo script contatta `/app_config` aggiornando la pill di stato `#server-status-pill` (`AI Ready | Blender Ready`). Viene invocato `/api/models` per popolare il carosello orizzontale in basso con i file `.glb` già estratti.
2. **Definizione Input**:
   - *Via Immagine*: L'utente trascina un file su `#drop-zone` o clicca per aprire il file picker. Il frontend invoca `preprocess` via Gradio Client, mostrando la maschera ritagliata.
   - *Via Testo*: L'utente clicca sul tab `#tab-text`, digita un prompt (es. *"cyberpunk female warrior, t-pose"*), spunta la checkbox `#tpose-check` e clicca `#generate-btn`. Il backend genera il PNG 512x512 via `/api/text_to_image` e carica automaticamente l'immagine nello slot.
3. **Configurazione Parametri**:
   - L'utente seleziona la risoluzione (512 o 1024 voxel).
   - Espande `#advanced-settings` cliccando su `#adv-chevron` per tarare `ss_gs`, `ss_steps`, `shape_gs` o impostare il target di decimazione (100k - 1M facce).
4. **Avvio Generazione 3D**:
   - L'utente clicca sul pulsante `#extract-btn` ("Start Generation").
   - Il frontend mostra l'overlay `#loading-overlay`, attiva il progress listener su `/progress?session_id=...` e invoca `generate_3d`.
5. **Visualizzazione e Ispezione**:
   - Al completamento, il frontend commuta automaticamente allo Step 3 (`#panel-2`), nasconde il loading e assegna l'URL del nuovo GLB a `<model-viewer id="model-viewer-element">`. L'utente ruota il modello con il mouse o attiva `#wireframe-btn`.
6. **Auto-Rigging ed Esportazione**:
   - La sidebar scopre la sezione `#rig-controls`. L'utente sceglie `#rig-type` (`Humanoid (19 Bones)` o `Rigid Object / Prop`) e la preset animation `#anim-preset` (`Walk`, `Run`, `Idle`, `Spin`).
   - Clicca `#rig-btn`. Al termine dell'elaborazione Blender, compaiono i bottoni `#download-glb-btn`, `#download-blend-btn` e `#download-fbx-btn`.

---

## 3. Tema Grafico e Stile Visivo (Glassmorphic)

- **Palette Cromatica Principale**:
  - Sfondo primario (`--bg`): `#0b0f1a` (Dark Obsidian Navy).
  - Superfici card (`--surface`): `#161c2d` con trasparenze `rgba(255,255,255,0.03)` (`--glass`).
  - Colore accento primario (`--primary`): `#818cf8` / `#6366f1` (Pastel Indigo).
  - Colore accento secondario (`--accent`): `#10b981` (Emerald Green).
  - Testi (`--text` / `--text-dim`): `#f1f5f9` (Light Slate) e `#94a3b8` (Muted Slate).
- **Tipografia**: Famiglia principale `Plus Jakarta Sans` con fallback di sistema per il corpo del testo; `Outfit` con pesi 600-800 per header e titoli dei pannelli.
- **Iconografia**: Pacchetto icone SVG vettoriali `lucide@latest` caricato da CDN.

---

## 4. Integrazione 3D Viewer (`<model-viewer>`)

Il viewport 3D sfrutta la libreria standard Google `<model-viewer>` v4.0.0 (`index.html:1234`):
- **Controlli**: `camera-controls`, `auto-rotate` disattivabile, zoom con rotella mouse e pan con tasto destro.
- **Rendering PBR**: Environment lighting neutro con tonemapping ACES ed esposizione configurata; supporto a metallic-roughness workflow e texture albedo PBR.
- **Interazioni Custom**: Bottone `#wireframe-btn` per il debug poligonale e bottone `#reset-cam-btn` per riallineare la camera sul centroide dell'asset.

---

## 5. Feedback Utente, Toast e Progress Bar

- **Toast System**: Implementato tramite `#toast` (`index.html:1310`), elemento fisso a scomparsa (`bottom: 2rem; right: 2rem; display: none;`) con timeout di 3000 ms.
- **Progress Bar**: `#gen-progress-fill` e testo `#gen-stage-label` aggiornati a intervalli regolari (polling 600 ms) via chiamate HTTP a `GET /progress`.
- **Status Pills**: `#server-status-pill` nella barra superiore segnala lo stato di backend GPU (`AI Ready`) e Blender (`Blender Ready`).

---

## 6. Documentazione delle Schermate Acquisite

Le schermate sono archiviate nella directory `docs/state/screenshots/` e sono state acquisite tramite Chrome headless a risoluzione standard 1920x1080.

### 01. Panoramica Completa (`01_full_dashboard.png`)
![01_full_dashboard](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/01_full_dashboard.png)
- **Controlli Visibili**:
  - *Header Superiore*: Logo vettoriale Falco3DGen, titolo applicazione, badge di release e `#server-status-pill`.
  - *Sidebar Sinistra*: Dropdown risoluzione (`512` / `1024`), input seed numerico (`42`), checkbox `#fov-auto` e pulsante collassato impostazioni avanzate.
  - *Main Content Destro*: Navigatore a tre step (Input Studio, Multi-View, 3D Studio), area di drop dell'immagine con slot di preview, tab switch tra Upload e Text Prompt, carosello inferiore dei campioni.

### 02. Input Studio (`02_input_studio.png`)
![02_input_studio](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/02_input_studio.png)
- **Controlli Visibili**:
  - Selettore tab `#tab-upload` e `#tab-text`.
  - Box di trascinamento file con indicazione dei formati supportati (PNG, JPG, WEBP).
  - Slot per l'anteprima dell'immagine matted e pulsante di cancellazione rapida.
  - Carosello inferiore con anteprime 2D ed etichette cliccabili per caricamento rapido.

### 03. Pannello Impostazioni Avanzate (`03_settings_panel.png`)
![03_settings_panel](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/03_settings_panel.png)
- **Controlli Visibili**:
  - Slider `SS Guidance` (`#ss_gs`, valore 7.5, min 1, max 10).
  - Slider `SS Sampling` (`#ss_steps`, valore 12, min 1, max 50).
  - Slider `Shape Guidance` (`#shape_gs`, valore 7.5, min 1, max 10).
  - Slider `Decimation` (`#decimation`, valore 1M facce).
  - Dropdown `Texture Resolution` (1024 o 2048).

### 04. Viewport 3D ed Export Controls (`04_viewport_export.png`)
![04_viewport_export](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/04_viewport_export.png)
- **Controlli Visibili**:
  - Viewport centrale `<model-viewer>` su sfondo scuro con griglia circolare e watermark di navigazione 3D.
  - Overlay controlli viewport: bottone `#wireframe-btn` e pulsante di reset orientamento.
  - Sidebar inferiore sbloccata con controlli `#rig-controls`: dropdown tipo scheletro (`Humanoid`, `Prop`), preset animazione (`Walk`, `Run`, `Idle`), bottone primario `#rig-btn` e bottoni di download differenziati (`#download-glb-btn`, `#download-blend-btn`, `#download-fbx-btn`).

### 05. Suite Accettazione E2E Automatizzata (`05_e2e_acceptance_verified.png`)
![05_e2e_acceptance_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/05_e2e_acceptance_verified.png)
- **Controlli e Flussi Verificati**:
  - Header con pulsante `#btn-clear-cache` e badge dimensione cache.
  - Step 3 attivo con rendering 3D WebGL PBR.
  - Controlli di rigging con selettore automatico `Auto-Detect (AI Morphology)` e download abilitati (`.fbx` Mecanim, `.blend`, `.glb`).

### 06. Collaudo Live Interattivo Subagent Browser (`06_browser_subagent_e2e_verified.png`)
![06_browser_subagent_e2e_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/06_browser_subagent_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Generazione completa Text-to-Image con prompt personalizzato ("cybernetic falcon warrior").
  - Estrazione mesh GLB ad alta fedeltà e caricamento automatico nella galleria modelli.
  - Riconoscimento morfologico automatico via Blender Headless e player GLB animato con walk cycle.
  - Disponibilità di tutti i download (Unity FBX con assi standard `Y-up/-Z-fwd`, Blender Scene `.blend`, GLB animato per web).

### 07. Collaudo Multi-View Image-to-3D della Villa a 4 Proiezioni (`07_villa_multiview_e2e_verified.png`)
![07_villa_multiview_e2e_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/07_villa_multiview_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Caricamento delle 4 proiezioni ortogonali nel Multi-View Perspective Studio: `fronte.png` (Front 0°), `destro.png` (Right 90°), `retro.png` (Back 180°), `sinistro.png` (Left 270°).
  - Matting BiRefNet su ciascuna proiezione con indicatore Angle Radar a `4 / 4 ANGLES (360°)`.
  - Sintesi multivista e generazione mesh 3D fotorealistica della Villa nel WebGL `<model-viewer>`.
  - Morphology Router ha classificato automaticamente la Villa come oggetto rigido statico (`Prop / Rigid Object`) senza scheletro bipedico, abilitando i download Unity FBX e Blender Scene.

### 08. Collaudo Flag Umanoide con Scheletro a 19 Ossa e Animazione (`08_humanoid_flag_skeleton_e2e_verified.png`)
![08_humanoid_flag_skeleton_e2e_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/08_humanoid_flag_skeleton_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Nuovo controllo interattivo `#force-humanoid-check` ("Considera come Umanoide") con hint `#humanoid-flag-hint`.
  - Flag abilitato dall'utente per imporre la natura umanoide dell'asset ed escludere i falsi positivi dei classificatori AI.
  - Esecuzione di Blender headless con generazione e montaggio dell'armatura Mecanim a 19 ossa posizionate sui giunti 3D anatomici reali.
  - Player 3D interattivo con ciclo di camminata attivo (`walk cycle`) e abilitazione dei download conformi a Unity (FBX animato) e Blender (`.blend` riggato).

### 09. Collaudo Animation Studio con Motore Biomeccanico e Fast Re-Bake (`09_animation_studio_biomechanic_motion_verified.png`)
![09_animation_studio_biomechanic_motion_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/09_animation_studio_biomechanic_motion_verified.png)
- **Controlli e Flussi Verificati**:
  - Nuova card integrata **Animation Studio** (`#animation-studio-section`) con badge `FAST RE-BAKE ~1.5s`.
  - Dropdown preset `#studio-anim-preset` con preset specializzati: Walk, Run, Idle, Combat, Jump, Wave, Spin.
  - 5 slider biomeccanici interattivi con readout dinamico del moltiplicatore: Dinamica Busto / Torsione (calibrata a 1.5x), Rimbalzo Bacino (2ω) & Sway, Stabilizzazione & Gaze Testa, Ampiezza Braccia & Gomiti, Cadenza / Velocità.
  - Pulsante interattivo `#rebake-anim-btn` ("⚡ Ricalcola Animazione"): ricalcola l'azione in 1.1s - 1.5s direttamente su Blender headless e aggiorna istantaneamente `<model-viewer>` senza ricaricare la pagina né perdere la mesh poligonale.
  - Animazione naturale fluida con eliminazione della rigidità di busto/testa, contro-torsione del torace rispetto al bacino, stabilizzazione vestibolare dello sguardo e curve Auto-Bezier.

### 10. Collaudo Cinematica Perry Gait con Flessione Ginocchio 65° e Braccia Incrociate (`10_perry_gait_natural_motion_verified.png`)
![10_perry_gait_natural_motion_verified](file:///c:/Users/Utente/Downloads/Pixal3D/docs/state/screenshots/10_perry_gait_natural_motion_verified.png)
- **Controlli e Flussi Verificati**:
  - Risoluzione definitiva dei difetti di iperestensione a bastone (ginocchia ora piegate a ~65° in swing e 20° in impatto), piede a spatola (pianta piana a 0°, contatto tallone morbido a -5.7°) e braccia immobili (oscillazione coordinata ±20° con gomiti flessi).
  - Visualizzazione in `<model-viewer>` del ciclo di camminata naturale e pronto per esportazione FBX Unity Mecanim e Blender.

---

## 7. Elementi Grafici Grezzi, Non Rifiniti o Difetti di Layout

1. **Assenza di Responsive Stacking su Schermi Ristretti**:
   - La sidebar ha larghezza fissa (`width: 380px` in `index.html:59`) senza regole `@media` per collassare su schermi stretti (es. tablet o laptop 1366x768). Il layout non si adatta verticalmente, costringendo il viewport 3D a uno spazio utile ridotto a meno di 900px.
2. **Icone e CDN Esterne Non Versionate / Senza Fallback Offline**:
   - `lucide@latest` e `@gradio/client` sono caricati da CDN esterne (`unpkg.com` e `jsdelivr.net`). In ambienti isolati o senza connessione internet, l'interfaccia si avvia priva di icone e le chiamate API Gradio falliscono silenziosamente.
3. **Contrasto Insufficiente sui Controlli Disabilitati**:
   - Quando `#fov-auto` è attivo, l'input numerico `#manual-fov` e il dropdown `#fov-unit` hanno opacità statica al `0.4` con sfondo scuro, rendendo il testo praticamente illeggibile e privo di cursore `not-allowed`.
4. **Troncamento Nomi Modelli nel Carosello**:
   - Gli elementi iniettati dinamicamente da `/api/models` forzano un `max-width: 70px` con ellissi; nomi lunghi di file generati (es. `generation_1731845920.glb`) risultano completamente illeggibili prima del click.
5. **Mancanza di Feedback sullo Stato di Inizializzazione Modelli**:
   - Quando i modelli AI sono in fase di caricamento background (`models_initializing: true`), la UI non mostra uno spinner sulla sidebar; l'utente può cliccare "Start Generation" prima che la pipeline sia allocata, provocando errori di connessione generici.
