# 06. Interfaccia Grafica Web (UI)
**Data Snapshot**: 18 Novembre 2026 | **Branch**: `feat/skeleton-animation-studio-v2`

---

## 1. Architettura dell'Interfaccia Web (`index.html`)

L'interfaccia utente è una Single Page Application (SPA) servita da FastAPI (`GET /`) in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py), integrata con `@gradio/client` e Google `<model-viewer>` v4.0.0.

### Navigazione Principale a 2 Modalità
Nell'header superiore convivono gli indicatori di step (`#step-1`, `#step-2`, `#step-3`) e il selettore a 2 modalità:
1. **`1. Crea Modello 3D`** (`#mode-tab-generate`):
   - **Sidebar Sinistra**: selettore target Engine (`#target-card-unity`, `#target-card-blender`), selettore modalità rig (`#rig-mode-selector`: `auto`, `humanoid`, `manual`, `prop`), Base Settings, Render Mode, Advanced Engine, **1-Click Pipeline** (`#oneclick-unity-btn`, `#oneclick-blender-btn`).
   - **Pannello 1 (`#panel-1`)**: Multi-View Perspective Studio a 4 viste (`#slot-front/right/back/left` + Angle Radar HUD + Text-to-3D + Galleria modelli `/api/models`).
   - **Pannello 2 (`#panel-2`)**: Turntable preview multi-angolo e `#extract-btn`.
2. **`2. Skeleton & Animation Studio`** (`#mode-tab-skeleton-studio`, usa `#panel-3`):
   - Utilizzabile sia al termine di una generazione 3D sia **standalone** caricando un `.glb` dal PC (`#studio-upload-glb-btn` -> `POST /api/upload_glb`) o dalla galleria.
   - **Top HUD (`#skeleton-editor-hud`)**: scelta template (`#skeleton-template-select`: `auto`, `humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`), `#propose-skeleton-btn`, toggle `#skel-overlay-toggle-check`, simmetria `#skel-symmetry-check`, placement su mesh `#skel-surface-place-check` (usa `viewer.positionAndNormalFromPoint` + `POST /api/skeleton/clamp_point`), badge integrità live (`#skel-validation-badge`) e banner di fallback (`#skel-fallback-banner`).
   - **Overlay Interattivo SVG (`#skeleton-canvas-overlay`)**: sincronizzato a `camera-change` di `<model-viewer>`, disegna le ossa colorate per lato (`left`/`right`/`center`/selezionato) e consente il trascinamento diretto dei giunti nello spazio camera.
   - **Toolbar Strutturale (`#skeleton-structural-toolbar`)**: selezione osso (`#skel-selected-bone`), `+ Figlio`, `÷ Dividi`, `+ Catena`, `Elimina Osso` (riassegnazione figli), `Elimina Ramo`, `Rinomina`, `Cambia padre`, `Undo`, `Redo`, `Reset Template`.
   - **Controlli Animazione Dinamici (`#rig-controls`, `#anim-preset`, `#studio-anim-preset`)**:
     - Per **Umanoidi**: `idle`, `walk`, `run`, `jump`, **`crouch`**, **`all_standard`** (5 clip NLA), `combat`, `wave`, `spin`, `none` + opzione `#procedural-fallback-check`.
     - Per **Non-Umanoidi (`generic`)**: disabilita le clip umane lasciando coerenti `none`, `idle`, `walk`, `run`, `jump`.

---

## 2. Flusso 1-Click vs Editor Automatico

1. Avvio 1-Click su modello **Umanoide valido** o **Prop**: genera mesh, estrae GLB, rigga/anima e abilita subito `.fbx`/`.blend`/`.glb`.
2. Avvio 1-Click su modello **Non-Umanoide**, **Ambiguo** o con **Quality Gate fallito**: `stop_on_editor_required` arresta l'export automatico, apre lo **Skeleton & Animation Studio** precaricando il template suggerito (`quadruped`, `bird`, ecc.) e mostra `#skel-fallback-banner`.

---

## 3. Schermate Live Verificate in Google Chrome (18 Novembre 2026)

Acquisite tramite `tests/test_chrome_studio_e2e.js` su `http://localhost:7860` (`0` eccezioni JS):
- `docs/state/screenshots/01_4view_studio_ready.png`: Dashboard rinnovata con 2-Mode Switcher, Dock Unity/Blender, `#rig-mode-selector` e 4-View Studio pronto (`4 / 4 ANGLES (360°)`).
- `docs/state/screenshots/02_extracted_3d_model.png`: Modello 3D estratto in `<model-viewer>`.
- `docs/state/screenshots/03_studio_humanoid_skeleton_overlay.png`: Skeleton & Animation Studio con overlay SVG 19 ossa su umanoide A-pose (`19 ossa | HUMANOID | OK`).
- `docs/state/screenshots/04_humanoid_crouch_animated.png`: Export animato `crouch` via retargeting mocap senza artefatti di skinning.
- `docs/state/screenshots/05_quadruped_template_overlay.png`: Upload `.glb` quadrupede con template `quadruped` auto-proposto (`21 ossa | GENERIC | OK`).
- `docs/state/screenshots/06_quadruped_walk_animated.png`: Export `walk` morfologico su quadrupede modificato a `24 ossa`.

---

## 4. Tema Grafico e Stile Visivo (Glassmorphic)

- **Palette Cromatica Principale**:
  - Sfondo primario (`--bg`): `#0b0f1a` (Dark Obsidian Navy).
  - Superfici card (`--surface`): `#161c2d` con trasparenze `rgba(255,255,255,0.03)` (`--glass`).
  - Colore accento primario (`--primary`): `#818cf8` / `#6366f1` (Pastel Indigo).
  - Colore accento secondario (`--accent`): `#10b981` (Emerald Green).
  - Testi (`--text` / `--text-dim`): `#f1f5f9` (Light Slate) e `#94a3b8` (Muted Slate).
- **Tipografia**: Famiglia principale `Plus Jakarta Sans` con fallback di sistema per il corpo del testo; `Outfit` con pesi 600-800 per header e titoli dei pannelli.
- **Iconografia**: Pacchetto icone SVG vettoriali `lucide@latest` caricato da CDN.

---

## 5. Integrazione 3D Viewer (`<model-viewer>`)

Il viewport 3D sfrutta la libreria standard Google `<model-viewer>` v4.0.0 (`index.html:1234`):
- **Controlli**: `camera-controls`, `auto-rotate` disattivabile, zoom con rotella mouse e pan con tasto destro.
- **Rendering PBR**: Environment lighting neutro con tonemapping ACES ed esposizione configurata; supporto a metallic-roughness workflow e texture albedo PBR.
- **Interazioni Custom**: Bottone `#wireframe-btn` per il debug poligonale e bottone `#reset-cam-btn` per riallineare la camera sul centroide dell'asset.

---

## 6. Feedback Utente, Toast e Progress Bar

- **Toast System**: Implementato tramite `#toast` (`index.html:1310`), elemento fisso a scomparsa (`bottom: 2rem; right: 2rem; display: none;`) con timeout di 3000 ms.
- **Progress Bar**: `#gen-progress-fill` e testo `#gen-stage-label` aggiornati a intervalli regolari (polling 600 ms) via chiamate HTTP a `GET /progress`.
- **Status Pills**: `#server-status-pill` nella barra superiore segnala lo stato di backend GPU (`AI Ready`) e Blender (`Blender Ready`).

---

## 6b. Archivio Storico Schermate Precedenti (17 Novembre 2026)

Le schermate sono archiviate nella directory `docs/state/screenshots/` e sono state acquisite tramite Chrome headless a risoluzione standard 1920x1080.

### 01. Panoramica Completa (`01_full_dashboard.png`)
![01_full_dashboard](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/01_full_dashboard.png)
- **Controlli Visibili**:
  - *Header Superiore*: Logo vettoriale Falco3DGen, titolo applicazione, badge di release e `#server-status-pill`.
  - *Sidebar Sinistra*: Dropdown risoluzione (`512` / `1024`), input seed numerico (`42`), checkbox `#fov-auto` e pulsante collassato impostazioni avanzate.
  - *Main Content Destro*: Navigatore a tre step (Input Studio, Multi-View, 3D Studio), area di drop dell'immagine con slot di preview, tab switch tra Upload e Text Prompt, carosello inferiore dei campioni.

### 02. Input Studio (`02_input_studio.png`)
![02_input_studio](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/02_input_studio.png)
- **Controlli Visibili**:
  - Selettore tab `#tab-upload` e `#tab-text`.
  - Box di trascinamento file con indicazione dei formati supportati (PNG, JPG, WEBP).
  - Slot per l'anteprima dell'immagine matted e pulsante di cancellazione rapida.
  - Carosello inferiore con anteprime 2D ed etichette cliccabili per caricamento rapido.

### 03. Pannello Impostazioni Avanzate (`03_settings_panel.png`)
![03_settings_panel](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/03_settings_panel.png)
- **Controlli Visibili**:
  - Slider `SS Guidance` (`#ss_gs`, valore 7.5, min 1, max 10).
  - Slider `SS Sampling` (`#ss_steps`, valore 12, min 1, max 50).
  - Slider `Shape Guidance` (`#shape_gs`, valore 7.5, min 1, max 10).
  - Slider `Decimation` (`#decimation`, valore 1M facce).
  - Dropdown `Texture Resolution` (1024 o 2048).

### 04. Viewport 3D ed Export Controls (`04_viewport_export.png`)
![04_viewport_export](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/04_viewport_export.png)
- **Controlli Visibili**:
  - Viewport centrale `<model-viewer>` su sfondo scuro con griglia circolare e watermark di navigazione 3D.
  - Overlay controlli viewport: bottone `#wireframe-btn` e pulsante di reset orientamento.
  - Sidebar inferiore sbloccata con controlli `#rig-controls`: dropdown tipo scheletro (`Humanoid`, `Prop`), preset animazione (`Walk`, `Run`, `Idle`), bottone primario `#rig-btn` e bottoni di download differenziati (`#download-glb-btn`, `#download-blend-btn`, `#download-fbx-btn`).

### 05. Suite Accettazione E2E Automatizzata (`05_e2e_acceptance_verified.png`)
![05_e2e_acceptance_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/05_e2e_acceptance_verified.png)
- **Controlli e Flussi Verificati**:
  - Header con pulsante `#btn-clear-cache` e badge dimensione cache.
  - Step 3 attivo con rendering 3D WebGL PBR.
  - Controlli di rigging con selettore automatico `Auto-Detect (AI Morphology)` e download abilitati (`.fbx` Mecanim, `.blend`, `.glb`).

### 06. Collaudo Live Interattivo Subagent Browser (`06_browser_subagent_e2e_verified.png`)
![06_browser_subagent_e2e_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/06_browser_subagent_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Generazione completa Text-to-Image con prompt personalizzato ("cybernetic falcon warrior").
  - Estrazione mesh GLB ad alta fedeltà e caricamento automatico nella galleria modelli.
  - Riconoscimento morfologico automatico via Blender Headless e player GLB animato con walk cycle.
  - Disponibilità di tutti i download (Unity FBX con assi standard `Y-up/-Z-fwd`, Blender Scene `.blend`, GLB animato per web).

### 07. Collaudo Multi-View Image-to-3D della Villa a 4 Proiezioni (`07_villa_multiview_e2e_verified.png`)
![07_villa_multiview_e2e_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/07_villa_multiview_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Caricamento delle 4 proiezioni ortogonali nel Multi-View Perspective Studio: `fronte.png` (Front 0°), `destro.png` (Right 90°), `retro.png` (Back 180°), `sinistro.png` (Left 270°).
  - Matting BiRefNet su ciascuna proiezione con indicatore Angle Radar a `4 / 4 ANGLES (360°)`.
  - Sintesi multivista e generazione mesh 3D fotorealistica della Villa nel WebGL `<model-viewer>`.
  - Morphology Router ha classificato automaticamente la Villa come oggetto rigido statico (`Prop / Rigid Object`) senza scheletro bipedico, abilitando i download Unity FBX e Blender Scene.

### 08. Collaudo Flag Umanoide con Scheletro a 19 Ossa e Animazione (`08_humanoid_flag_skeleton_e2e_verified.png`)
![08_humanoid_flag_skeleton_e2e_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/08_humanoid_flag_skeleton_e2e_verified.png)
- **Controlli e Flussi Verificati**:
  - Nuovo controllo interattivo `#force-humanoid-check` ("Considera come Umanoide") con hint `#humanoid-flag-hint`.
  - Flag abilitato dall'utente per imporre la natura umanoide dell'asset ed escludere i falsi positivi dei classificatori AI.
  - Esecuzione di Blender headless con generazione e montaggio dell'armatura Mecanim a 19 ossa posizionate sui giunti 3D anatomici reali.
  - Player 3D interattivo con ciclo di camminata attivo (`walk cycle`) e abilitazione dei download conformi a Unity (FBX animato) e Blender (`.blend` riggato).

### 09. Collaudo Animation Studio con Motore Biomeccanico e Fast Re-Bake (`09_animation_studio_biomechanic_motion_verified.png`)
![09_animation_studio_biomechanic_motion_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/09_animation_studio_biomechanic_motion_verified.png)
- **Controlli e Flussi Verificati**:
  - Nuova card integrata **Animation Studio** (`#animation-studio-section`) con badge `FAST RE-BAKE ~1.5s`.
  - Dropdown preset `#studio-anim-preset` con preset specializzati: Walk, Run, Idle, Combat, Jump, Wave, Spin.
  - 5 slider biomeccanici interattivi con readout dinamico del moltiplicatore: Dinamica Busto / Torsione (calibrata a 1.5x), Rimbalzo Bacino (2ω) & Sway, Stabilizzazione & Gaze Testa, Ampiezza Braccia & Gomiti, Cadenza / Velocità.
  - Pulsante interattivo `#rebake-anim-btn` ("⚡ Ricalcola Animazione"): ricalcola l'azione in 1.1s - 1.5s direttamente su Blender headless e aggiorna istantaneamente `<model-viewer>` senza ricaricare la pagina né perdere la mesh poligonale.
  - Animazione naturale fluida con eliminazione della rigidità di busto/testa, contro-torsione del torace rispetto al bacino, stabilizzazione vestibolare dello sguardo e curve Auto-Bezier.

### 10. Collaudo Cinematica Perry Gait con Flessione Ginocchio 65° e Braccia Incrociate (`10_perry_gait_natural_motion_verified.png`)
![10_perry_gait_natural_motion_verified](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/10_perry_gait_natural_motion_verified.png)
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

