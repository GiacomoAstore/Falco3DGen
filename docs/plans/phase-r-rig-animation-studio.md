# Piano Architetturale Ufficiale — Fase R: Rig & Animation Studio

**Stato**: Approvato con modifiche (28 Novembre 2026) | **Branch**: `main` (nessun branch secondario, nessun push)

---

## 1. Decisioni Consolidate e Sequenza Esecutiva

1. **Rinomina fisica del package in `falco3dgen/`**:
   - Nome confermato: `falco3dgen/`.
   - **Tag di sicurezza obbligatorio**: creare il tag Git `pre-rename` sul commit immediatamente precedente alla rinomina.
   - **CHANGELOG storico intatto**: le voci storiche già chiuse in [CHANGELOG.md](file:///c:/Users/Utente/Downloads/Falco3DGen/CHANGELOG.md) non vengono riscritte retroattivamente; la rinomina viene registrata come nuova voce in `[Unreleased]`.
   - **Verifiche runtime obbligatorie post-rename** (non solo analisi statica):
     1. Misurazione effettiva a cronometro del **tempo di load del primo modello** dopo il riavvio del container per confermare empiricamente `FastCache HIT` (`~0.4s–4.1s` da `/var/cache/falco3dgen_fast`);
     2. Test reale di caricamento di `pipeline.json` / `pipeline_mv.json` da `TencentARC/Pixal3D` verificando il funzionamento dell'alias di dispatch `Pixal3DImageTo3DPipeline` / `Pixal3DMVImageTo3DPipeline` → `Falco3DGen*Pipeline`.
2. **Ordine tassativo dei commit e delle fette su `main`**:
   `R0 Fix-1 (commit) → R0 Fix-2 (commit) → R0 Fix-3 (commit) → tag pre-rename + Rinomina falco3dgen/ (commit atomico) → G2a-2 (yaw) → R1a → R1b → R1c (con fetta verticale sottile) → R2 (Cancello Visivo #1) → R3a (Cancello Visivo #2) → R3b → R3c → Migrazione Step 3 a Three.js → R4 → [R5 opzionale]`.
   - Lo **yaw normalizzato** calcolato in `G2a-2` entra direttamente nella matrice `4×4` `mesh_raw_to_canonical` del `RigSpec`.
3. **Perimetro `<model-viewer>` vs `Three.js` e Vendoring**:
   - In `R1–R3`, **solo lo Studio (Scheletro e Animazione)** usa il nuovo viewport `Three.js`, mentre lo **Step 3 generale** conserva `<model-viewer>`.
   - Lo Step 3 migra a `Three.js` **dopo `R3` come fetta separata**, subordinata al giudizio visivo del committente su luci e resa cromatica PBR.
   - Il **vendoring locale di `three.js`** (`static/vendor/three/`) viene eseguito **da subito** (all'apertura di `R1c`).
4. **Add-on Blender Host (`R5`)**: confermato come fetta opzionale successiva a `R4`.
5. **Nota metodologica sul Difetto 2A (`UpperArm` e gambe)**:
   - L'inclinazione visiva della colonna di ~30° **non** è una grandezza misurata (il bind tilt misurato `Hips -> Neck` è `6.08°`) e **non va usata come causa**.
   - La **causa provata** del Difetto 2A è [joint_estimator.py:132,160](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L132) (`p_chest[1] = 0.0` forzato da `is_symmetric`, che blocca torace e `UpperArm.head` a `Y ≈ 0` anziché seguire il centroide della sezione reale della spalla/arto) unita alla discesa puramente verticale di ginocchia e caviglie ([joint_estimator.py:284-289](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/rigging/joint_estimator.py#L284-L289)). In `G2b` tutte le posizioni articolari deriveranno dalle sezioni reali della mesh.

---

## 2. Specifiche `R0-Fix` (3 Commit Atomici Preliminari)

1. **`Fix-1` — Router, Pitch Voxel, Fusione Suola & Struttura Fusti**:
   - `pitch` voxel indipendente dall'apertura laterale `X` delle braccia in T-pose;
   - Fusione topologica dei `ground_tips` appartenenti alla medesima suola/scarpa;
   - Regola #2 basata su criterio strutturale sopramalleolare (`>= 3` fusti distinti nella fascia stinco/zampa), superando la vecchia soglia `y_span > 0.22 H` che era **a rasoio (`0.2204 H` vs `0.2200 H` sul Cavaliere)**;
   - Regola #1b corretta usando `extents[1]` (profondità antero-posteriore `Y`) invece di `max(extents[0], extents[1])`;
   - Conteggio esatto e dichiarazione di ogni soglia nuova (valore, scopo, campione di taratura), **zero ritaratura sugli held-out (`4/4`)**, test di robustezza alla fase della griglia (`0, 0.25, 0.5, 0.75 * pitch` in traslazione e scala su `cavaliere_bronzo_fronte`, `BronzeKnight_Baseline`, `CanonTPose` e fixture) + 5 controlli `.glb` + Chrome E2E + Unity 6.
2. **`Fix-2` — Provenance del Grafo Scheletro & Protezione Conflitti Stale (Regola 8)**:
   - Il grafo scheletro trasporta esplicitamente `provenance`: `{ "origin": "auto" | "edited", "template": "<tpl>", "rig_mode_at_propose": "<mode>", "source_glb": "<id>" }`;
   - La Web UI invalida `activeSkeletonGraph` ad ogni cambio di modalità rig (`#rig-type` / `#rig-mode-selector` / `#force-humanoid-check`) o cambio modello;
   - Il backend (`/api/rig_animate_export` / `run_rig_and_animate`) restituisce **HTTP `400`** esplicito se `rig_type` richiesto e `template` del grafo `origin="auto"` sono in conflitto; se invece `origin == "edited"` dall'utente, prevale il grafo editato registrando `graph_override` trasparente nel manifest (mai override silenzioso).
   - Verifica Chrome E2E della sequenza `auto → humanoid` nella medesima sessione su `cavaliere_bronzo_fronte` (`template="humanoid"`, `52` ossa, riproduzione e risoluzione del caso `BronzeKnight_2B_Humanoid`) + Unity 6.
3. **`Fix-3` — Allineamento Spazio Editor Scheletro & Blocco Autoplay**:
   - Applicazione al grafo scheletro della medesima trasformazione (`traslazione + scala + rotazione 180°`) usata da `import_and_prepare_mesh()` per il `*_animated.glb` caricato nel viewer (con sincronizzazione coerente quando il viewer mostra invece il GLB estratto grezzo), e **disattivazione garantita di `autoplay` + reset posa REST** all'ingresso nello Studio Scheletro.
   - Test misurato su **3 modelli** (`BronzeKnight`, `CanonTPose`, `Paperino`/`RobotMV`): bounds scheletro vs mesh nel viewer entro **`<= 1 px` / `<= 2 mm`**, anticipando il contratto canonico di `R1`.

---

## 3. Architettura Fase R (`R1a .. R5`)

### `R1a` — `RigSpec v3.0` JSON & Migrazione degli 8 Template come Dati
- Tutti gli 8 template (`humanoid`, `quadruped`, `bird`, `biped_nonhuman`, `serpent_fish`, `generic_tree`, `prop`, `mechanical_prop`) migrano da tuple Python cablate a file JSON dichiarativi validati in `falco3dgen/rigging/templates/*.json`.
- `RigSpec v3.0` definisce in un unico contratto: gerarchia ossa, `head`/`tail` in `canonical_z_up_meters`, matrice `4×4` `mesh_raw_to_canonical` (inclusiva di rotazione `up_axis`, centratura al suolo, scala metrica, `facing_flip` e **normalizzazione yaw di `G2a-2`**), `roll_rad`, `role`, `mecanim_slot`, `joint_type`, `hinge_axis_local`, `limits_deg`, `symmetry`, `rigid_regions` e `provenance`.

### `R1b` — `BlenderWorkerDaemon` Persistente su Loopback / Unix Socket
- Processo Blender `4.0.2` persistente nel container (`blender --background --factory-startup --python falco3dgen/utils/blender_worker_daemon.py`) in ascolto **esclusivamente su Unix Domain Socket locale `/tmp/falco_blender_worker.sock` (`chmod 0600`, solo loopback interno al container)**.
- Protocollo JSON length-prefixed con **tabella chiusa di comandi tipizzati** (zero `eval`/`exec`/`pickle`), timeout per chiamata, watchdog RSS (`< 2.2 GB`), auto-respawn su crash (`SIGKILL`) e fallback trasparente a `subprocess.run`.
- Disaccoppiato da `GpuExecutionGate` (opera su CPU con `0 MB` VRAM), con guardia sulla RAM host quando è in corso `extract_glb` 4K.

### `R1c` — Viewport `Three.js` Vendorizzato, Contratto `mesh_raw_to_canonical` & Fetta Verticale Sottile
- **Vendoring immediato**: `Three.js` (`three.module.min.js`, `GLTFLoader`, `OrbitControls`, `TransformControls`, `RoomEnvironment`) salvato localmente in `static/vendor/three/` e servito da `/static/vendor/...` (zero CDN). Lo Step 3 generale resta su `<model-viewer>` fino a dopo `R3`.
- **Vincolo rigoroso di allineamento spaziale**: il viewport carica la mesh **ESCLUSIVAMENTE applicando la matrice `mesh_raw_to_canonical` letta dal `RigSpec` attivo**, ed esegue un **assert a runtime sui bounding box** (`max(|bbox_mesh_viewer - bbox_rigspec|) <= 1e-4 m`), sollevando errore visibile bloccante in caso di discrepanza (coperto da test automatico dedicato).
- **Parità LBS + Parità FK/IK con Tolleranze Dichiarate**:
  1. *Test Dorato LBS*: posizioni vertici deformati in `Three.js` vs `evaluated_depsgraph_get()` di Blender entro **`<= 0.1 mm`** su 3 modelli × 5 pose.
  2. *Parità Cinematica FK/IK Browser vs Bake Blender*:
     - **FK diretta**: tolleranza **`<= 0.1°` / `<= 0.2 mm`** sui giunti;
     - **2-Bone IK analitico (arti)**: tolleranza **`<= 0.5°` / `<= 1.5 mm`** sull'effettore e sul ginocchio/gomito;
     - **CCD / FABRIK multi-osso (code/colonne)**: tolleranza **`<= 2.0°` / `<= 5.0 mm`**;
     - **Segnalazione obbligatoria in UI**: se dopo il bake su `BlenderWorkerDaemon` lo scostamento massimo tra posa anteprima browser e posa baked in Blender supera la tolleranza dichiarata, la UI espone un **badge/toast esplicito di avviso** con il valore in `mm` / `gradi` e l'osso coinvolto.
- **Fetta Verticale Sottile Obbligatoria (Gate interno di chiusura `R1c` prima di `R2`)**:
  Caricamento mesh + scheletro nello spazio canonico → spostamento di 1 osso nel viewport `Three.js` → ricalcolo armatura e pesi sul `BlenderWorkerDaemon` → export `_unity.fbx` in `exports/` → verifica completa in **Unity 6** (`avatarValid=true`, coordinata osso aggiornata verificata). Solo dopo aver validato questa fetta verticale sottile end-to-end si allarga la superficie funzionale in `R2`.

### `R2` — Schermata Scheletro 3D (`Cancello Visivo #1`)
- Viste ortografiche (`Front`, `Side`, `Top`) + prospettica, X-ray calibrato, piano di sezione trasversale live con contorno intersezione e **Snap al centroide della sezione**, gizmo 3D `Translate` / `Roll` con terne locali visibili, simmetria `X=0`, estrudi/dividi/elimina/cambia padre, ruoli e semaforo Mecanim (`19` + `30` + `3`), heatmap pesi per osso da buffer binario `Float32`, assegnazione parti rigide (`100%` 1 osso/vertice), Undo/Redo (`64` livelli) e overlay ghost di confronto con la proposta iniziale (`Δmm`).
- 🛑 **Cancello Visivo Utente #1** al termine di `R2`.

### `R3a`, `R3b`, `R3c` — Schermata Animazione & Generatori Morfologici
- **`R3a` (Core Umanoide/Bipede + Timeline + Retarget + Cancello Visivo #2)**:
  - Pose FK/IK con limiti articolari da `RigSpec`, timeline keyframe, **chiusura loop** (`< 0.5°`), **foot-lock** nello spazio mondo (`compute_world_space_foot_sliding`), rispetto `pinned_limbs` (`G4`), import sicuro clip esterne (`.bvh`, `.fbx`, `.glb` via `custom_clip_path`) con **retarget per ruolo**, e **generatore procedurale parametrico `biped`**.
  - 🛑 **Cancello Visivo Utente #2** al termine di `R3a`.
- **`R3b` (Locomozione Quadrupede)**:
  - Generatore procedurale parametrico `quadruped` (`walk` 4 tempi, `trot` diagonale, `gallop` asimmetrico con flessione spinale, `idle`/coda) con foot-lock e limiti articolari.
- **`R3c` (Locomozione Esapode & Serpente — assorbe la Fase H)**:
  - Generatore `hexapod` (tripod gait `L1+R2+L3` / `R1+L2+R3` e wave gait parametrico) + generatore `serpent` (onda viaggiante assiale a inviluppo progressivo), completando e chiudendo i casi creatura del backlog Fase H.
- **Metriche misurabili obbligatorie per OGNI generatore (`biped`, `quadruped`, `hexapod`, `serpent`)**:
  1. Violazione limiti articolari `RigSpec.limits_deg`: **`0` frame oltre `0.5°`**;
  2. Errore di continuità alla chiusura del loop (`frame 0` vs `frame N`): **`<= 0.5°`** (rotazioni) e **`<= 1.0 mm`** (root/piedi);
  3. Foot sliding nello spazio mondo durante fase di appoggio plantare (per `biped`, `quadruped`, `hexapod`): **`<= 15 mm`** sul ciclo e **`0` frame** con penetrazione suolo `Z < -2.0 mm`;
  4. Rispetto `pinned_limbs` (`G4`): escursione angolare arto bloccato **`<= 2.0°`**;
  5. Gate deformazione mesh: **`rig_integrity.passed == true`**.

#### Cosa può fare (e cosa NON può fare) `R3a` se l'utente fornisce solo le 8 clip sintetiche attuali
- **Cosa `R3a` PUÒ fare con le sole 8 clip sintetiche attuali (`assets/mocap/*.bvh`, `CC0-1.0`)**:
  1. Eliminare i difetti fisico-geometrici oggettivi oggi visibili sulle 8 clip sintetiche: **scivolamento dei piedi sul pavimento** e compenetrazione `Z < 0` (tramite `foot-lock` IK), **salti di fine ciclo** (tramite chiusura loop `< 0.5°`), **torsioni anomale d'avambraccio** (tramite clamp sui `limits_deg` e assi cerniera del `RigSpec`) e **strappi sugli arti adesi al corpo** (tramite maschera `pinned_limbs`);
  2. Riapplicare le 8 clip per ruolo anche a bipedi non-Mecanim (`biped_nonhuman` o umanoidi con ossa extra/mancanti);
  3. Consentire all'utente di **modificare o sovrapporre pose chiave FK/IK sulla timeline** (es. correggere postura spalle/testa/mani sopra una clip base o creare da zero nuove clip brevi) e generare camminate/corse pulite col nuovo **generatore procedurale bipede parametrico**.
- **Cosa `R3a` NON PUÒ fare con le sole 8 clip sintetiche attuali**:
  - Le 8 clip sintetiche sono sinusoidi/curve analitiche a bassa frequenza: **non possiedono il micro-dettaglio inerziale, le asimmetrie naturali, lo scarico dinamico del peso né il vocabolario motorio ricco** (attacchi complessi, capriole, gestualità fine) del vero motion capture ottico umano. Né il foot-lock né il retargeter possono sintetizzare dettagli cinematici non presenti nella sorgente.
  - *Decisione riservata al committente prima di `R3a`*: l'architettura di `R3a` funziona out-of-the-box sulle 8 clip sintetiche + generatore procedurale ed è pronta ad accogliere qualsiasi sorgente deciderai prima di aprire `R3a` (clip CMU reali con citazione `NSF EIA-0196217`, clip Mixamo/FBX/BVH fornite localmente dall'utente tramite `custom_clip_path`, o soli generatori procedurali).

### Sicurezza degli Endpoint `/api/rig/*` e `/api/anim/*`
1. **Validazione rigorosa dei path**: ogni percorso file in ingresso passa obbligatoriamente da resolver centralizzati basati su `os.path.realpath()` ristretti a `allowed_roots = (TMP_DIR, EXPORTS_DIR, ASSETS_DIR, FIXTURES_DIR)`, rifiutando `..`, symlink esterni ed estensioni non ammesse con HTTP `400`.
2. **Limiti di dimensione upload**: `.bvh <= 25 MB`, `.fbx / .glb / .gltf <= 150 MB`, payload JSON `RigSpec / Keyframes <= 5 MB` (rifiuto immediato HTTP `413` / `400` oltre soglia).
3. **Isolamento loopback**: il `BlenderWorkerDaemon` ascolta esclusivamente su Unix Domain Socket locale `/tmp/falco_blender_worker.sock` (`0600`) interno al container; nessuna porta RPC aggiuntiva viene esposta su Docker o sull'host.

### `R4` — Dataset delle Correzioni & Dichiarazione Esplicita su Regola 5
- Ogni export con modifiche manuali (`provenance.origin == "edited"`) salva automaticamente **solo in `exports/<modello>/rig_correction_record.json`** la coppia `(proposed_rig_spec, final_rig_spec)` e i delta per osso.
- **Eccezione controllata e dichiarata a `GEMINI.md` Regola 5**: la promozione di una correzione in fixture permanente dentro `tests/fixtures/corrections/` avviene **esclusivamente su comando CLI/esplicito dell'utente** (`scripts/promote_correction_fixture.py --export <modello>`); **è l'unica operazione autorizzata a scrivere fuori da `exports/`** (e scrive unicamente in `tests/fixtures/corrections/` dentro il repository).

---

## 4. Tabella delle Fette, Dipendenze e Rischi

| Fetta | Scopo e Deliverable | Taglia Relativa | Dipendenze | Rischi Principali & Mitigazioni | Cancello |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **`R0 Fix-1`** | Router: `pitch` sagittale, fusione suola, Regola #2 `>= 3` fusti, Regola #1b `extents[1]`, test fase griglia. | **S** | `HEAD (9bef5eb)` | Regressione involontaria su tuning/held-out → verifica su tutte le `19` fixture `.glb` senza toccare gli held-out. | Commit #1 + Chrome + Unity |
| **`R0 Fix-2`** | Provenance grafo, invalidazione UI cambio modo/modello, HTTP `400` su conflitto `auto` vs `graph_override` su `edited`. | **S** | `R0 Fix-1` | Rottura di flussi 1-Click o Studio esistenti → test esplicito transizione `auto → humanoid` in Chrome. | Commit #2 + Chrome + Unity |
| **`R0 Fix-3`** | Trasformazione grafo allineata al GLB del viewer + stop `autoplay` e posa REST in Studio (`<= 1 px / 2 mm`). | **S** | `R0 Fix-2` | Doppio orientamento `facing_flipped_180` tra raw e animato → test numerico bounds su 3 modelli. | Commit #3 + Chrome |
| **`Rinomina`** | Tag `pre-rename` + `pixal3d/ → falco3dgen/` + misura load time `FastCache HIT` + test `pipeline.json` alias. | **S–M** | `R0 Fix-3` | `.pyc` orfani o alias HF mancante → pulizia `__pycache__`, restart container, cronometro load modello e test `from_pretrained`. | Commit #4 + Suite + Chrome + Unity |
| **`G2a-2`** | ✅ Normalizzazione yaw + riesecuzione rilevamento fronte post-yaw (matrice pronta per `RigSpec`). | **M** | `Rinomina` | Simmetria radiale su oggetti o creature tonde → confidenza yaw esplicita e soglia no-op. | Commit `G2a-2` + Unit test 12/12 PASS |
| **`R1a`** | Schema `RigSpec v3.0` + migrazione degli 8 template JSON + validatore. | **M** | `G2a-2` | Divergenza numerica rispetto ai vecchi template Python → test di parità `< 1e-5 m` su tutti gli 8 template. | Unit + Smoke UI |
| **`R1b`** | `BlenderWorkerDaemon` su Unix socket `0600` + watchdog RSS + fallback subprocess. | **M** | `R1a` | Memory leak `bpy` su chiamate ripetute o contesa RAM con baker 4K → purge datablock orfane, tetto `2.2 GB` e guardia `gpu_busy`. | Unit RPC + Fault-Inject `SIGKILL` |
| **`R1c`** | Vendoring `three.js` + viewport Studio via `mesh_raw_to_canonical` (assert bounds) + Test Dorato LBS + **Fetta Verticale Sottile** fino a Unity 6. | **L** | `R1a`, `R1b` | Differenze di convenzione matrici bind glTF vs Blender → Test Dorato `< 0.1 mm` e fetta sottile end-to-end prima di `R2`. | Gate Fetta Verticale Sottile + Unity 6 |
| **`R2`** | Studio Scheletro 3D completo (ortografiche, sezioni, snap, gizmo, roll, Mecanim, pesi, rigide, undo/redo, ghost). | **L** | `R1c` | Conflitto input drag gizmo vs camera orbit → lock deterministico `OrbitControls` e test CDP multi-step `mouseMoved`. | 🛑 **Cancello Visivo #1** |
| **`R3a`** | Studio Animazione core: FK/IK (con check parità Blender + warning UI), timeline, loop, foot-lock, import/retarget ruolo, gait `biped`. | **L** | `R2` + Decisione utente sorgente clip | Divergenza solver IK JS vs Blender su pose limite → clamp condiviso su `RigSpec.limits_deg` e badge avviso post-bake. | 🛑 **Cancello Visivo #2** |
| **`R3b`** | Generatore procedurale parametrico `quadruped` (`walk`, `trot`, `gallop`, `idle`) con metriche `G4`. | **M** | `R3a` | Foot sliding sulle zampe anteriori/posteriori in trot/gallop → foot-lock per fase di contatto per zampa. | Test metrici + Chrome + Unity |
| **`R3c`** | Generatori `hexapod` e `serpent` (assorbono Fase H) con metriche `G4`. | **M** | `R3b` | Auto-intersezione zampe contigue esapode → sfasamento antipodale `π` (tripod gait) e limiti angolari coxa. | Test metrici + Chrome + Unity |
| **`Step 3 Three.js`** | Migrazione del viewer generale Step 3 da `<model-viewer>` a `Three.js` e rimozione CDN `model-viewer`. | **S–M** | `R3c` + Ok visivo luci/colori | Differenza percepita di tone-mapping / HDRI rispetto a `neutral` → confronto side-by-side approvato dall'utente. | Ok visivo utente |
| **`R4`** | Sidecar `rig_correction_record.json` in `exports/<modello>/` + promozione esplicita CLI in `tests/fixtures/corrections/`. | **S** | `R2` / `R3c` | Crescita dimensione JSON su maschere rigide dense → codifica RLE compatta (`< 50 KB`). | Chiusura Fase R Core |
| **`R5` *(Opz.)*** | Add-on singolo file per Blender Host (`5.2.3 LTS`) su HTTP loopback. | **S** | `R4` | Differenze API Blender 4.0 vs 5.x → uso esclusivo di API stabili `bpy.types.Operator` + `urllib.request`. | Opzionale su richiesta |
