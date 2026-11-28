# Piano Tecnico: Rigging Guidato a Marker (Stile Mixamo), Animazioni Mixamo, Generalizzazione N-Zampe e Redesign UI

**Data Snapshot**: 28 Novembre 2026 | **Stato**: Approvato in esecuzione | **Branch**: `main`  
**Perimetro**: Uso personale locale, non commerciale.

---

## 1. Visione e Obiettivi

1. **Separazione netta delle fasi**:
   `1. Immagine/Testo` → `2. Mesh 3D Pura` → `3. Punti Scheletro (Marker Guidati)` → `4. Animazioni & Export`.
2. **Flusso a marker guidati (stile Mixamo / AccuRIG)**:
   L'utente ha sempre l'ultima parola: i marker confermati dall'utente non vengono mai sovrascritti da euristiche automatiche.
3. **Animazioni reali**:
   Uso locale e categorizzato delle clip FBX Mixamo autentiche scaricate dall'utente, preservando le 8 clip procedurali storiche come fallback.
4. **Generalizzazione modulare a N-zampe**:
   Architettura `SkeletonGraph` a catene modulari: Umanoidi (2+2), Quadrupedi (4 zampe), Artropodi / Mostri (6-8 zampe con andature *tripod* e *wave*).
5. **Interfaccia pulita & Full Viewport**:
   Massimizzazione dello spazio verticale 3D, rimozione della galleria inferiore e tooltip contestuali per ogni impostazione.

### Principi Trasversali Fondamentali

- **Le percentuali anatomiche sono solo suggerimenti**: Servono esclusivamente al pre-posizionamento iniziale dei marker e per emettere badge di avviso non bloccanti; non spostano mai un marker confermato dall'utente.
- **Un solo percorso dati (`joints_graph`)**: I 5 marker generano esattamente la stessa struttura serializzata dello Skeleton Studio esistente.
- **Criteri di accettazione misurabili**: Collaudati da interfaccia Web Chrome/Brave (Regola 1), zero falsi verdi di deformazione (Regola 7) e aggiornamento documentale obbligatorio (Regola 3).

---

## 2. Stato Avanzamento per Fasi

| Fase | Descrizione | Stato Attuale | Note Tecniche |
| :--- | :--- | :--- | :--- |
| **Fase 0** | Licenza Mixamo, Verifica Mount Docker & Scansione Clip | **IN CORSO (50%)** | `assets/animazioni_mixamo/` esclusa da Git (`2326ba3`). Mount live verificato. Da eseguire scansione headless e normalizzazione slug. |
| **Fase 1** | Fix Matematici e Sincronizzazione 1:1 Backend | **COMPLETATO (100%)** | Matrice $M_\text{total}$ (4×4), rimozione `_flip_joint_name_lr`, clamp gomiti (Dempster 48%) e ginocchia (27.5% H) atterrati (`25dabe5`). |
| **Fase 2** | Marker Guidati Drag & Drop (5 Marker Umanoidi) | **PROSSIMO STEP** | Overlay interattivo su anteprima ortografica + `clamp_point` raycast + L/R mirroring toggle. |
| **Fase 3** | Animazioni Mixamo Locali (Import, Catalogo, Editing) | **DA INIZIARE** | Importatore robusto `mocap_retargeter.py` per non-distruttivo FBX con skin, `index.json` esteso, toggle in-place. |
| **Fase 4** | Generalizzazione Modulare N-Zampe | **DA INIZIARE** | Catene zampe modulari, template quadrupedi e 6-8 zampe, andature procedurali e skinning barrier. |
| **Fase 5** | Redesign Schermata Iniziale & UI Polish | **COMPLETATO (80%)** | Galleria nascosta con `display: none !important;`, badge Low-VRAM e tooltip informativi completi atterrati (`25dabe5`). Da rifinire upload GLB rapido. |

---

## 3. Dettaglio Esecutivo delle Fasi Rimanenti

### Fase 0 — Scansione e Normalizzazione Clip Mixamo (Fase 0.3 - 0.4)
- **Script Headless Blender (`scripts/scan_mixamo_clips.py`)**:
  - Scansiona ogni file in `assets/animazioni_mixamo/`.
  - Estrae: lista ossa animate, presenza di mesh deformabile (*With Skin*), fps (standard 30 o 60), durata in frame, root motion del bacino ($\Delta X, \Delta Y, \Delta Z$).
  - Normalizza i nomi dei file in snake_case privi di spazi o caratteri speciali (`Fast Run.fbx` → `fast_run.fbx`, `Falling To Landing.fbx` → `falling_to_landing.fbx`).
  - Risolve varianti o duplicati (`Falling.fbx` vs `Falling (1).fbx`).
  - Genera il file catalogo locale `assets/animazioni_mixamo/index.json`.

### Fase 2 — Marker Guidati Drag & Drop (Umanoidi, 5 Marker)
- **Componente UI Overlay (Tab 2 Anteprima / Tab 3 Rig)**:
  - 5 sfere/cerchietti manipolabili con colori distintivi:
    1. 🟢 **Mento** (`Head` / `Neck`)
    2. 🔵 **Polsi** (`LeftHand`, `RightHand`)
    3. 🟡 **Gomiti** (`LeftLowerArm`, `RightLowerArm`)
    4. 🟠 **Ginocchia** (`LeftLowerLeg`, `RightLowerLeg`)
    5. 🔴 **Inguine / Pelvi** (`Hips`)
- **Proiezione Volumetrica & Profondità**:
  - Il drag avviene sul piano frontale $(X, Z)$.
  - Al rilascio, la coordinata viene inviata a `POST /api/skeleton/clamp_point`: il backend trova la sezione trasversale della mesh all'altezza $Z$ e fissa $Y$ al centroide volumetrico interno (o usa la vista laterale per correzioni sagittali su pose dinamiche).
- **Simmetria Speculare L/R**:
  - Toggle attivo di default: muovere il polso o gomito sinistro trasla specularmente la controparte destra lungo $X$. Disattivabile con checkbox *"Simmetria L/R"* per modelli asimmetrici.
- **Pre-collocazione e Convalida**:
  - I 5 marker compaiono già posizionati dallo stimatore automatico v2. Se il modello è standard, l'utente può cliccare direttamente *"Conferma Marker e Crea Rig"*.
  - Generazione immediata di `joints_graph` e avvio del rig tramite endpoint standard.

### Fase 3 — Animazioni Mixamo Locali nel Web UI
- **Importatore Esteso (`falco3dgen/utils/mocap_retargeter.py`)**:
  - Filtro protettivo: ignora qualsiasi geometria mesh presente nell'FBX importato, leggendo unicamente l'Armature e le curve d'azione (Action/FCurves).
  - Mappatura completa delle dita (`mixamorig:LeftHandThumb1`..`3`, ecc.) e dei giunti primari Mecanim (inclusi `LeftToes` e `RightToes`).
  - Conversione automatica scale/unità ($100\text{ cm} = 1.0\text{ m}$).
- **Catalogo Locale `index.json`**:
  - Classificazione:
    - *Cicli (Loop)*: `idle`, `walk`, `run`, `fast_run`, `sneak_walk`, `dancing`, `hip_hop_dancing`.
    - *One-Shot*: `jump`, `salute`, `picking_up`, `getting_up`, `falling`, `falling_to_landing`.
- **Controlli Frontend nel Web Viewer**:
  - Selettore clip con ricerca rapida, toggle *"In-Place"* (azzeramento spostamento bacino su $X$ e $Z$), slider velocità riproduzione ($0.5\times$ – $2.0\times$).

### Fase 4 — Generalizzazione Modulare N-Zampe
- **Architettura ad Albero `SkeletonGraph`**:
  - Modulo base: catena rachide (Spine, Chest, Neck, Head).
  - Modulo arto parametrico: catena a 2 o 3 segmenti instanziabile $N$ volte con ancoraggio a un nodo genitore (`Shoulder` o `Hip`).
- **Template Multi-Zampa**:
  - *Quadrupede*: 2 zampe anteriori (spalla, gomito, carpo, zampa) + 2 zampe posteriori (anca, ginocchio, garretto, zampa).
  - *Artropode / Ragno (6 o 8 zampe)*: $N$ coppie bilaterali con andatura procedurale *tripod gait* (zampe alternate 1-3-5 e 2-4-6).
- **Skinning Protettivo**:
  - Pesi calcolati con barriere topologiche mediali per impedire cross-bleeding tra zampe vicine.

---

## 4. Criteri di Accettazione e Verifica

| Fase | Requisito di Accettazione | Metodo di Collaudo |
| :--- | :--- | :--- |
| **Fase 0** | Tutte le 14 clip catalogate in `index.json`, slug normalizzati, zero violazioni Git. | Script headless + `git status` |
| **Fase 1** | Disallineamento mesh/ossa $< 1\text{ cm}$; braccia con orientamento concorde L/R; 0 strappi su pose dinamiche. | Test suite 29/29 PASS in Docker (raggiunto). |
| **Fase 2** | 5 marker interattivi con drag & drop reattivo; click-to-clamp volumetrico; marker confermati rispettati al 100%. | Test E2E Chrome su `localhost:7860` con 0 errori in console. |
| **Fase 3** | Riproduzione fluida delle clip Mixamo nel `<model-viewer>`; toggle *in-place* funzionante; export Unity FBX a 52/54 ossa valido. | Verificatore Mecanim Unity 6 + Chrome E2E. |
| **Fase 4** | Rig a 4, 6 e 8 zampe esportabile con andatura procedurale; pesi incrociati tra zampe adiacenti $< 2\%$. | Test algoritmico + Blender headless. |
| **Fase 5** | Viewport a pieno schermo senza barre di scorrimento; tutti i tooltip informativi operativi; riapertura GLB tramite upload. | Test E2E Chrome su `localhost:7860`. |

---

## 5. Ordine di Esecuzione Operativo

1. **Step Immediato**: Script scansione e catalogazione Mixamo FBX (Fase 0.3 - 0.4).
2. **Step Successivo**: Implementazione overlay 5 Marker 3D Drag & Drop (Fase 2).
3. **Step 3**: Catalogo Animazioni Mixamo nella Web UI (Fase 3).
4. **Step 4**: Modulo N-Zampe (Fase 4).
