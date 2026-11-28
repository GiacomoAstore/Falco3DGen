# Piano Tecnico: Rigging Guidato a Marker (Stile Mixamo), Generalizzazione N-Zampe e Redesign UI

**Data**: 28 Novembre 2026 | **Stato**: Approvato in progettazione | **Branch**: `main`

---

## 1. Visione e Obiettivi

1. **Separazione Netta delle Fasi**:
   - Generazione 3D della mesh pura $\to$ Ispezione visiva $\to$ Posizionamento guidato marker scheletro $\to$ Binding/Skinning e Animazioni Mocap.
2. **Flusso Marker Guidati (Stile Mixamo / AccuRIG)**:
   - Mai più rigging alla cieca basato su percentuali rigide: l'utente ha il controllo immediato con marker interattivi 3D e mirroring speculare L/R.
3. **Generalizzazione a N-Zampe**:
   - Supporto nativo per Umanoidi (2 braccia, 2 gambe), Quadrupedi (4 zampe) e Artropodi/Mostri (6-8 zampe).
4. **Redesign e Pulizia Interfaccia**:
   - Eliminazione dell'ingombrante sezione *"Galleria Modelli 3D Generati"*.
   - Tooltip esplicativi e chiari per tutti i parametri e impostazioni custom.

---

## 2. Fase 1 — Fix Matematici e Sincronizzazione Backend (Immediato)

- **Sincronizzazione 1:1 Matrice Mesh $\leftrightarrow$ Scheletro**:
  - Applicare la stessa matrice affine $4 \times 4$ ($M = \text{Scale} \cdot R_y \cdot R_x \cdot R_z \cdot T$) sia alla mesh che a tutti i giunti dello scheletro (`_to_vec` in `blender_rig_pipeline.py`).
  - Eliminare definitivamente il disallineamento spaziale di 30 cm riscontrato su `cav_v7`.
- **Risoluzione Inversione Destra/Sinistra**:
  - Rimuovere la rinomina errata `_flip_joint_name_lr` quando la rotazione di 180° attorno a Z è già stata applicata alle coordinate geometriche.
- **Guardie Anatomiche Biomeccaniche**:
  - Imporre rapporto omero/avambraccio al $48\% \pm 4\%$ in assenza di flessione evidente, impedendo agli spallacci di fagocitare il gomito.
  - Calcolare l'altezza rotula dal piede verso l'alto ($27\% \times H$) anziché dal cavallo centrale (immune a drappi, gonnellini e armature).

---

## 3. Fase 2 — Marker Guidati Drag & Drop (Umanoidi 5 Cerchietti)

- **Interfaccia Marker 3D**:
  - All'ingresso nel rigging da Tab 2 (Anteprima), compare l'overlay con 5 marker colorati interattivi su vista frontale ortografica:
    1. 🟢 **Mento** (`Head` / `Neck`)
    2. 🔵 **Polsi** (`LeftHand`, `RightHand`)
    3. 🟡 **Gomiti** (`LeftLowerArm`, `RightLowerArm`)
    4. 🟠 **Ginocchia** (`LeftLowerLeg`, `RightLowerLeg`)
    5. 🔴 **Inguine / Pelvi** (`Hips`)
- **Simmetria Speculare Bilaterale (Mirroring L/R)**:
  - Toggle attivo di default: muovendo il cerchietto del gomito sinistro, il destro si adatta specularmente lungo l'asse X.
- **Pre-collocazione Intelligente**:
  - I cerchietti partono già pre-posizionati con le proporzioni corrette: su modelli semplici basta cliccare *"Conferma e Rigga"*, su armature complesse bastano 5 secondi per correggere gomito e ginocchio.

---

## 4. Fase 3 — Generalizzazione Modulare N-Zampe (Quadrupedi & Ragni)

- **Architettura ad Albero Modulare (`SkeletonGraph`)**:
  - Modulo Core: Colonna vertebrale + Testa.
  - Modulo Arto: Catena a 2 o 3 segmenti instanziabile $N$ volte.
- **Template Morfologici Estesi**:
  - **Quadrupedi (4 zampe)**: Spalle anteriori, gomiti anteriori, anche posteriori, ginocchia posteriori.
  - **Artropodi / Ragni (6 o 8 zampe)**: Selezione del numero di zampe con andatura procedurale *tripod gait* o *wave gait*.
- **Drag & Drop Multi-Zampa**:
  - Gestione simmetrica per coppie di zampe (Zampa 1, Zampa 2, Zampa 3, Zampa 4).

---

## 5. Fase 4 — Rivoluzione Schermata Iniziale & UI Polish

- **Rimozione Galleria Inferiore**:
  - Rimuovere il box orizzontale *"Galleria Modelli 3D Generati"* per massimizzare lo spazio verticale della viewport 3D.
- **Sistema di Tooltip Esaustivi**:
  - Aggiungere icone info `(?)` e tooltip contestuali per ogni impostazione:
    - *Decimazione Poligoni*: spiegazione target facce (50k mobile, 250k standard, 610k/1M AAA High).
    - *Risoluzione*: impatto di 512, 1024, 1536 su VRAM e dettagli.
    - *Low-VRAM*: perché è attiva di default, offload MoGe su CPU, prevenzione OOM.
    - *FOV Fotocamera*: modalità automatica MoGe-2 vs override manuale per viste di tre quarti.
    - *Rig Dita & Volto*: spiegazione della non-distruttività Fase E (30 ossa dita, 5 blendshape facciali).
    - *Inverti Fronte 180°*: quando utilizzarlo in caso di orientamento posteriore anomalo.
- **Workflow a Step Chiari**:
  - Passaggio visivo guidato: `1. Immagine` $\to$ `2. Mesh 3D` $\to$ `3. Punti Scheletro (Mixamo)` $\to$ `4. Animazioni`.
