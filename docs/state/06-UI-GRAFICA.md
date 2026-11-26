# 06. Interfaccia Grafica Web (UI)
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Architettura dell'Interfaccia Web (`index.html`)

L'interfaccia utente è una Single Page Application (SPA) 100% in italiano servita da FastAPI (`GET /`) in [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py), integrata con `@gradio/client` e Google `<model-viewer>` v4.0.0.

### Header Superiore & Navigazione Principale a 2 Modalità
Nell'header superiore convivono gli indicatori di step (`#step-1`, `#step-2`, `#step-3`), `#server-status-pill` (`AI Ready | Blender Ready`), il pulsante `#btn-clear-cache` (**con tooltip live di quota `/app/tmp`**, es. `tmp: <X>/<1024> MB (GC auto 30m) | exports: <Y> MB`, aggiornato da `GET /api/cache_status`) e il selettore a 2 modalità:
1. **`1. Crea Modello 3D`** (`#mode-tab-generate`):
   - **Sidebar Sinistra**:
     - Selettore target Engine (`#target-card-unity`, `#target-card-blender`) e selettore modalità rig (`#rig-mode-selector`: `auto`, `humanoid`, `manual`, `prop`).
     - **Impostazioni Base**: `#resolution` impostato di default a **`1536 (Alta Qualità)`** su GPU ≥ 12 GB (`1024` solo con `low_vram` e `< 12 GB`), seed numerico (`42`), `#fov-auto`.
     - **Motore Avanzato**: selettore `#solver-mode` con default **`Euler AAA Alta Fedeltà (18 step)`** (`euler_aaa`), più `euler` (12 step) ed `euler_ultra` (24 step); decimazione predefinita `250k (AAA High)` e texture `4096`.
     - **Controlli Opt-In Rig & Fase E** (default OFF per export statico pulito): `#enable-skeleton-check`, `#enable-animation-check`, `#rig-type`, **`#include-fingers-check`** (Mani 30 ossa Mecanim non-distruttive) e **`#include-face-check`** (Volto `Jaw`/`LeftEye`/`RightEye` + 5 blendshapes).
     - **1-Click Pipeline**: `#oneclick-unity-btn`, `#oneclick-blender-btn`.
   - **Pannello 1 (`#panel-1`)**: Multi-View Perspective Studio a 4 viste (`#slot-front/right/back/left` + Angle Radar HUD + pulsante **`✨ Viste 360° AI (Beta)`** `#btn-auto-mv-synth` + Text-to-Image + Galleria modelli `/api/models`).
   - **Pannello 2 (`#panel-2`)**: Turntable preview multi-angolo e `#extract-btn`.
2. **`2. Studio Scheletro e Animazioni`** (`#mode-tab-skeleton-studio`, usa `#panel-3`):
   - Utilizzabile sia al termine di una generazione 3D sia **standalone** caricando un `.glb` dal PC (`#studio-upload-glb-btn` -> `POST /api/upload_glb`) o dalla galleria.
   - **Camera ferma di default (`auto-rotate` OFF)** in ingresso allo studio per facilitare l'editing dei giunti, con pulsanti di inquadratura rapida (`Fronte`, `Retro`, `Sinistra`, `Destra`, `Alto`, `Reset`).
   - **Top HUD (`#skeleton-editor-hud`)**: scelta template (`#skeleton-template-select`: `auto`, `humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`, `mechanical_prop`), `#propose-skeleton-btn`, toggle `#skel-overlay-toggle-check`, simmetria `#skel-symmetry-check`, placement su mesh `#skel-surface-place-check` (`POST /api/skeleton/clamp_point`), badge integrità live (`#skel-validation-badge`) e banner di fallback (`#skel-fallback-banner`).
   - **Overlay Interattivo SVG (`#skeleton-canvas-overlay`)**: sincronizzato a `camera-change` di `<model-viewer id="main-3d-viewer">`, disegna le ossa colorate per lato (`left`/`right`/`center`/selezionato) e consente il trascinamento diretto dei giunti nello spazio camera.
   - **Toolbar Strutturale (`#skeleton-structural-toolbar`)**: selezione osso (`#skel-selected-bone`), `+ Figlio`, `÷ Dividi`, `+ Catena`, `Elimina Osso` (riassegnazione figli), `Elimina Ramo`, `Rinomina`, `Cambia padre`, `Undo`, `Redo`, `Reset Template`.
   - **Switcher Clip Esportate (`#viewer-anim-switcher`)**: barra interattiva sovrapposta al viewport `<model-viewer>` che mostra il pulsante **`Posa Base (T-Pose)`** insieme a tutte le **8 clip** esportate (o 4 clip per creature) per ispezionarle istantaneamente nel browser.
   - **Controlli Animazione Dinamici (`#rig-controls`, `#anim-preset`, `#studio-anim-preset`)**:
     - Per **Umanoidi**: **`all_standard`** (**8 clip NLA**: `idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`), singole clip (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`), `none` (solo Posa Base) + `#procedural-fallback-check`.
     - Per **Non-Umanoidi (`generic`)**: disabilita le clip esclusivamente umane lasciando coerenti `all_standard` (4 clip), `none`, `idle`, `walk`, `run`, `jump`.
   - **Animation Studio & Fast Re-Bake**: 5 slider biomeccanici (`torso_dynamics`, `hip_bounce`, `head_stabilization`, `arm_amplitude`, `anim_speed`) con pulsante `#rebake-anim-btn` (`~1.5s`).

---

## 2. Modale Nome Modello Obbligatoria & Flusso 1-Click

- **Modale Obbligatoria (`#export-name-modal`, [index.html:2207](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html#L2207))**: intercetta ogni avvio di export/rig/1-Click/rebake (`#rig-btn`, `#oneclick-unity-btn`, `#oneclick-blender-btn`, `#rebake-anim-btn`), impedisce la conferma con campo vuoto, sanitizza lo slug e crea automaticamente `exports/<nome>/{unity,blender}/` (con suffissi progressivi `_v2`, `_v3`, ... in caso di omonimia).
- **Flusso 1-Click vs Editor Automatico**:
  1. Su modello **Umanoide valido** o **Prop**: genera mesh, estrae GLB 4K, rigga/anima (se richiesto) e abilita subito i download `.fbx`/`.blend`/`.glb`.
  2. Su modello **Non-Umanoide**, **Ambiguo** o con **Quality Gate fallito**: `stop_on_editor_required` arresta l'export automatico, apre lo **Studio Scheletro e Animazioni** precaricando il template suggerito (`quadruped`, `bird`, ecc.) e mostra `#skel-fallback-banner`.

---

## 3. Tema Grafico e Stile Visivo (Glassmorphic)

- **Palette Cromatica Principale**:
  - Sfondo primario (`--bg`): `#0b0f1a` (Dark Obsidian Navy).
  - Superfici card (`--surface`): `#161c2d` con trasparenze `rgba(255,255,255,0.03)` (`--glass`).
  - Colore accento primario (`--primary`): `#818cf8` / `#6366f1` (Pastel Indigo).
  - Colore accento secondario (`--accent`): `#10b981` (Emerald Green).
  - Testi (`--text` / `--text-dim`): `#f1f5f9` (Light Slate) e `#94a3b8` (Muted Slate).
- **Tipografia**: Famiglia principale `Plus Jakarta Sans` per il corpo; `Outfit` (pesi 600–800) per header e titoli dei pannelli.
- **Iconografia**: Pacchetto icone SVG vettoriali `lucide@latest` caricato da CDN.

---

## 4. Integrazione 3D Viewer (`<model-viewer>`)

Il viewport 3D sfrutta Google `<model-viewer>` v4.0.0 ([index.html:2095](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html#L2095)):
- **Controlli**: `camera-controls`, `auto-rotate` disattivabile (OFF di default nello Studio Scheletro), zoom con rotella e pan con tasto destro.
- **Rendering PBR**: `environment-image="neutral"`, `shadow-intensity="1.5"`, `exposure="1.2"`, supporto completo a mappe PBR 4K lossless (Albedo, Normal, Metallic/Roughness, AO) e morph target (`export_morph=True`).
- **Interazioni Custom**: `#wireframe-btn` per il debug poligonale, `#reset-cam-btn` per riallineare la camera e `#viewer-anim-switcher` per alternare `Posa Base (T-Pose)` e tutte le clip esportate.

---

## 5. Feedback Utente, Toast e Progress Bar

- **Toast System**: `#toast` ([index.html:2229](file:///c:/Users/Utente/Downloads/Falco3DGen/index.html#L2229)), elemento fisso a scomparsa (`bottom: 2rem; right: 2rem`) con timeout di 3000 ms.
- **Progress Bar**: `#gen-progress-fill` e `#gen-stage-label` aggiornati via polling su `GET /progress`.
- **Status Pills & Quota Tooltip**: `#server-status-pill` segnala lo stato del backend GPU (`AI Ready`) e di Blender (`Blender Ready`); `#btn-clear-cache` mostra la dimensione disco occupata e, al passaggio del mouse, il dettaglio `tmp: X/1024 MB (GC auto 30m) | exports: Y MB`.

---

## 6. Schermate Live Verificate in Google Chrome & Blender (`docs/state/screenshots/`)

Le schermate acquisite durante i collaudi E2E su `http://localhost:7860` (`0` eccezioni JS) e le verifiche Blender 5.2.3 LTS sono archiviate in `docs/state/screenshots/`:

- **UI 100% Italiana & Dashboard**: [11_ui_italiano_completa.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/11_ui_italiano_completa.png)
- **Studio Scheletro Camera Ferma & Rig Umanoide (Homer / Stormtrooper)**:
  - [12_homer_skeleton_studio_fermo.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/12_homer_skeleton_studio_fermo.png) · [13_homer_humanoid_rigged.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/13_homer_humanoid_rigged.png)
  - [14_stormtrooper_skeleton.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/14_stormtrooper_skeleton.png) · [15_stormtrooper_rigged.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/15_stormtrooper_rigged.png)
- **Creatura Non-Umanoide (T-Rex 17 ossa)**:
  - [16_trex_skeleton_studio.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/16_trex_skeleton_studio.png) · [17_trex_rigged.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/17_trex_rigged.png)
- **Generazione `1536`, Export Statico Opt-In OFF & 8 Clip NLA (Spider-Man)**:
  - [21_spiderman_1536_preview.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/21_spiderman_1536_preview.png) · [22_spiderman_static_no_rig.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/22_spiderman_static_no_rig.png) · [23_spiderman_humanoid_8clips.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/23_spiderman_humanoid_8clips.png)
- **Pipeline AAA 4K, Euler AAA 18 step, Multi-View 360° & Zero123++ Beta**:
  - [23_falco3dgen_aaa_stormtrooper_4k.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/23_falco3dgen_aaa_stormtrooper_4k.png) · [24_falco3dgen_sv_euler_aaa_stormtrooper.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/24_falco3dgen_sv_euler_aaa_stormtrooper.png)
  - [25_falco3dgen_mv_euler_aaa_villa_360.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/25_falco3dgen_mv_euler_aaa_villa_360.png) · [26_falco3dgen_auto_mv_zero123_ui.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/26_falco3dgen_auto_mv_zero123_ui.png) · [27_falco3dgen_aaa_1536_naf1024_ao_stormtrooper.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/27_falco3dgen_aaa_1536_naf1024_ao_stormtrooper.png)
- **Verifica Render PBR Blender 5.2.3 LTS & Reimport FBX**:
  - [18_blender_verify_homer.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/18_blender_verify_homer.png) · [19_blender_verify_stormtrooper.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/19_blender_verify_stormtrooper.png) · [20_blender_verify_trex.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/20_blender_verify_trex.png)
  - [24_blender_spiderman_pbr.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/24_blender_spiderman_pbr.png) · [25_blender_spiderman_fbx_reimport.png](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/screenshots/25_blender_spiderman_fbx_reimport.png)

---

## 7. Limiti di Layout e Miglioramenti UI Residui

1. **Assenza di Responsive Stacking su Schermi Ristretti**:
   - La sidebar ha larghezza fissa (`380px`) senza regole `@media` dedicate al collasso verticale su schermi stretti (tablet o laptop 1366×768).
2. **Icone e Librerie Frontend da CDN Esterne**:
   - `lucide@latest`, `@gradio/client` e `<model-viewer>` vengono caricati da CDN esterne (`unpkg.com`, `jsdelivr.net`, `ajax.googleapis.com`). In ambienti 100% air-gapped senza accesso internet occorrerebbe vendoring locale (vedi `13-DOMANDE-APERTE.md` Q10).
3. **Contrasto Ridotto sui Controlli Disabilitati**:
   - Quando `#fov-auto` è attivo, `#manual-fov` e `#fov-unit` mostrano opacità statica `0.4` su sfondo scuro.
4. **Troncamento Nomi Modelli nella Galleria**:
   - Nomi molto lunghi possono essere ellissati nei thumbnail fino all'hover/click.
5. **Indicatore Visivo di Warmup Modelli**:
   - Durante `models_initializing: true`, lo stato è riflesso su `#server-status-pill` ma manca uno spinner dedicato sul pulsante di generazione.
