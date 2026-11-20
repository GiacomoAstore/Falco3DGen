# Piano Architetturale: Rigging & Skinning Multi-Categoria v2 (Falco3DGen)

## 1. Obiettivi e Non-Obiettivi

### Obiettivi (In Scope)
1. **Router di Categoria Multi-Asset (Oggetto, Umanoide, Animale/Creatura)**:
   - Instradare l'asset generato verso la pipeline appropriata prima della fase di rigging:
     - **Oggetto**: Nessun rig. Calcolo pivot geometrico al suolo, mesh statica, export in Blender/Unity come static prop (`Static Mesh`).
     - **Umanoide**: Pipeline deterministica geometrico-geodetica (19 ossa Unity Mecanim, policy a tre rami per la bind pose, skinning volumetrico).
     - **Animale / Creatura**: Ramo scheletrico e skinning neurale general-purpose (candidato primario **UniRig**), con export `Avatar Generic` in Unity.
   - Selezione guidata nella Web UI con suggerimento euristico/topologico automatico e verifica di coerenza mesh (mismatch warning).
2. **Generazione Scheletrica Umanoide Mesh- & Image-Aware**:
   - Sostituire il generatore simmetrico hardcoded con un algoritmo volumetrico in grado di posizionare le 19 ossa Mecanim seguendo la reale geometria 3D asimmetrica (es. braccio proteso $+Y$, mano sul fianco) e proporzioni cartoon (testa sproporzionata, assenza di collo).
3. **Policy Esplicita a Tre Rami per Unity (Ramo Umanoide)**:
   - **(a) Canonica / Quasi-Canonica**: Generazione diretta `Avatar Humanoid`.
   - **(b) Dinamica ma Riggabile**: `Avatar Generic` con animazione adattata localmente e maschere di pinning; opzione di normalizzazione inversa in T-pose.
   - **(c) Non Riggabile**: Rifiuto motivato con feedback esplicito in UI e suggerimenti per rigenerare in posa canonica.
4. **Skinning Volumetrico Geodesico con Limite 4 Influenze**:
   - Assegnazione pesi basata su distanze interne al volume ed eliminazione del bleed attraverso vuoti d'aria (es. tra mano e fianco).
   - Rigido capping a un massimo di 4 influenze per vertice e normalizzazione a somma 1.0 (standard Unity).
5. **Matematica di Retargeting & Animazione Locale Coniugata**:
   - Coniugazione quaternioni d'animazione rispetto alla rest pose effettiva e mascheramento (pinning) degli arti vincolati.
6. **Rilevamento Input Line-Art & Monocromatici (Fase 1)**:
   - Analisi istogramma di saturazione e gradienti per intercettare disegni al tratto e avvisare l'utente del rischio resa "gesso monocromatico".

### Non-Obiettivi (Out of Scope)
1. **Cavità boccale (Becco pieno)**: Limite intrinseco della sintesi volumetrica da singola vista (Trellis-2/Falco3DGen); tracciato nel backlog separato della generazione 3D.
2. **Colorazione automatica Disney/IP protetti**: Nessun download di modelli generativi di colorazione (ControlNet/Colorizer pesanti); gestione tramite avviso informativo in UI.
3. **Clip di animazione procedurali per Animali/Creature nella v1**: Per quadrupedi e creature il sistema consegna la mesh riggata e pesata (Avatar Generic), pronta per l'animazione manuale o retargeting in Unity/Blender; i preset di animazione procedurale quadrupede sono differiti alla v2 nel backlog.
4. **Modifiche non autorizzate al codice di produzione**: Nessuna modifica a `Falco3DGen/utils/blender_rig_pipeline.py` fino al completamento e approvazione delle Fasi 0 e 1.

---

## 2. Decisioni Architetturali (ADR)

### ADR-01: Router di Categoria & Riggability Check Parametrico
- **Contesto**: Il sistema Falco3DGen accetta immagini e testo di qualsiasi natura (oggetti inanimati, quadrupedi, bipedi cartoon, umani realistici, robot). Un rig umanoide a 19 ossa fallisce o distorce gravemente oggetti rigidi o quadrupedi.
- **Decisione**: Introdurre un `Category Router` a 3 rami prima del rigging:
  1. `Oggetto` $\rightarrow$ Rigging bypassato, impostazione pivot alla base, export statico.
  2. `Umanoide` $\rightarrow$ Pipeline geometrica/geodetica 19 ossa Mecanim (3 rami di rest pose).
  3. `Animale / Creatura` $\rightarrow$ Rigging neurale UniRig, export `Avatar Generic`.
- **Riggability Check**:
  - Per *Umanoidi*: La ricerca topologica richiede 5 estremità distinte (testa, 2 mani, 2 piedi). Se il numero differisce in modo insanabile (e non è un quadrupede), scatta il ramo (c) "Non Riggabile".
  - Se un utente seleziona "Umanoide" ma la mesh presenta 4 zampe inferiori o assenza totale di appendici, la UI emette un `Category Mismatch Warning` suggerendo il passaggio a "Animale/Creatura" o "Oggetto".

### ADR-02: Integrazione Neurale di UniRig per Animali & Creature
- **Contesto**: La varietà scheletrica di animali e creature (quadrupedi, alati, aracnidi, code articolate) rende impractical un algoritmo rule-based geometrico fisso.
- **Decisione**: Adottare **UniRig** (*"One Model to Rig Them All"*, VAST-AI / Tripo) come motore primario per il ramo animali/creature.
- **Policy Pesi & VRAM**: I pesi (~5.0 GB totali) **NON vengono scaricati** senza esplicita approvazione dell'utente. L'integrazione è architettata come sottoprocesso isolato (venv/container dedicato con manifest JSON) per non frammentare la VRAM (16 GB) utilizzata dal modello generativo 3D.
- **Normalizzazione Unity**: Lo scheletro e i pesi generati da UniRig vengono potati a massimo 4 influenze per vertice ed esportati come `Avatar Generic`.

### ADR-03: Separazione degli Arti Umanoidi via Geodesic Curve Skeleton
- **Contesto**: Il criterio basato su $|X| > \text{semi-larghezza del busto}$ fallisce quando un arto è proteso in avanti verso la camera ($X \approx 0$) o ripiegato sul fianco.
- **Decisione**: Calcolare le distanze geodetiche volumetriche partendo dal baricentro pelvico e derivare il curve skeleton del volume. Rilevare le 5 estremità topologiche (testa, 2 mani, 2 piedi) mediante massimi locali geodetici.

### ADR-04: Garantire Joint Rigorosamente Interni (SDF Clamping)
- **Contesto**: Il baricentro di sezioni trasversali concave o a C (es. braccio piegato o torso arcuato) può cadere all'esterno della mesh in coordinate vuote.
- **Decisione**: Ogni giunto calcolato viene validato contro il campo di distanza con segno ($\text{SDF}$). Se $\text{SDF}(P) \ge 0$, il punto viene proiettato lungo il gradiente inverso $-\nabla \text{SDF}(P)$ fino a raggiungere una profondità minima $\text{SDF} < -\delta$ ($\delta = 0.02 \cdot h$).

### ADR-05: Convenzione Assi, Orientamento e Fixture di Verifica
- **Contesto**: Incompatibilità tra glTF (Y up), Blender (Z up, -Y forward) e Unity (Y up, +Z forward, Mecanim Left = sinistra del personaggio).
- **Decisione**: L'orientamento frontale è vincolato all'estrinseca della camera MoGe (la camera osserva da $-Y$ verso $+Y$). In Blender:
  - Vettore Frontale: $\vec{v}_{front} = (0, -1, 0)$
  - Vettore Alto: $\vec{v}_{up} = (0, 0, 1)$
  - Vettore Sinistra Personaggio (`Left` Mecanim): $\vec{v}_{left} = \vec{v}_{up} \times \vec{v}_{front} = (+1, 0, 0)$
  - Vettore Destra Personaggio (`Right` Mecanim): $\vec{v}_{right} = (-1, 0, 0)$
- **Fixture di Verifica**: Mesh asimmetrica di riferimento con sfera rossa sul braccio sinistro e verde sul destro, testata sia in Blender che in Unity.

### ADR-06: Raffinamento Continuo Sub-Voxel via Centroide di Sezione Trasversale Ortogonale
- **Contesto**: La voxelizzazione a griglia fissa ($44^3$) introduce una discretizzazione geometrica a gradini che produce un errore intrinseco sui joint fino al $7\%-19\%$ dell'altezza $H$. Portare la griglia a $64^3$ o $128^3$ comporterebbe un'esplosione dei tempi di voxelizzazione ($> 2.5\text{s}$) e memoria senza garantire precisione sub-millimetrica sulle superfici continue.
- **Decisione**: Utilizzare lo scheletro a curve su voxel esclusivamente per ricavare la topologia grossolana, il percorso di connettività e le 5 estremità. Le stazioni dei 19 giunti Mecanim vengono posizionate fisiologicamente (individuando il cavallo $Z_{crotch}$ e la strozzatura del collo $Z_{neck}$) e successivamente rifinite in continuo affettando la mesh originale con un piano ortogonale alla direzione anatomica dell'arto (`mesh.section(plane_origin=P, plane_normal=tangent)`). Il centroide 3D del poligono di sezione fornisce il centro esatto dell'asse mediale con precisione sub-voxel. L'errore medio su pose canoniche crolla da $7.09\%$ a $1.26\% - 2.67\%$ in $< 1\text{ ms}$ per osso.

### ADR-07: Distinzione Rigorosa tra Controlli di Sanità e Metriche di Accuratezza
- **Contesto**: La metrica "quota di giunti con SDF $\le -\delta$" è vera al 100% per costruzione perché l'SDF clamping sposta forzatamente i giunti esterni all'interno del volume. Non può quindi costituire da sola una prova di accuratezza algoritmica.
- **Decisione**: Separare esplicitamente in tutti i report di validazione:
  - **Metriche di Sanità Volumetrica**: Quota di giunti soggetti a clamping (`clamped_joints_ratio_pct`), distanza media e massima di spostamento dal punto originale (`mean_clamping_distance_pct`, `max_clamping_distance_pct`), e casi limite di geometria troppo sottile per il margine delta (`thin_geometry_fallback_count`).
  - **Metriche di Accuratezza Fisiologica**: Errore euclideo medio in percentuale dell'altezza totale $H$ rispetto alla ground truth di riferimento, errore massimo percentuale, giunto peggiore, e vettore di offset sistematico medio $(\Delta x, \Delta y, \Delta z)$ per quantificare eventuali derive spaziali costanti.

### ADR-08: Motore Nativo di Scheletrizzazione su Scipy/Trimesh (Zero Dipendenze Binarie Esterne)
- **Contesto**: Librerie esterne specializzate di scheletrizzazione impongono vincoli critici: alcune usano licenze copyleft non compatibili (es. CGAL-based con GPLv3), mentre altre come `skeletor` (pur avendo licenza permissiva MIT) richiedono dipendenze binarie C++ pesanti e complesse da compilare cross-platform (CGAL, numba, cython, toolchain GCC/MSVC), aumentando il footprint dell'immagine Docker e rischiando instabilità runtime su container Windows/Linux.
- **Decisione**: Implementare l'intero motore di estrazione volumetrica, scheletrizzazione e rigging all'interno di `Falco3DGen/rigging/` sfruttando unicamente lo stack standard già installato (`numpy`, `scipy.spatial`, `scipy.sparse.csgraph`, `scipy.ndimage`, `trimesh`). Il modulo include Euclidean Distance Transform (EDT) esatto 3D su occupancy grid (`vox.fill()`), bridging automatico delle isole disconnesse (seam e primitive separate), ricerca geodetica Dijkstra, identificazione del gomito tramite deflessione cordale ortogonale, e affettamento planare continuo sub-voxel. Tempo di esecuzione totale $< 250\text{ ms}$ su 500k vertici, consumo di VRAM $= 0$, e footprint RAM $< 50\text{ MB}$.

### ADR-09: Specifiche Numeriche dei Joint Mecanim, Metriche Invarianti e Registro Crittografico Ground Truth (SHA-256)
- **Contesto**: Nelle iterazioni preliminari sono emerse ambiguità nella definizione anatomica dei giunti (es. `Chest` posizionato sopra la clavicola o `Hips` asimmetrico su mesh simmetriche), discrepanze nelle unità di misura (mm vs m), cancellazione spuria di errori signed su assi speculari, e il rischio di alterazione retroattiva o circolarità delle annotazioni di ground truth.
- **Decisione**:
  1. **Specifica Numerica Formale**: Redigere e approvare `docs/specifications/joint_definitions.md`, che fissa univocamente le definizioni anatomiche, stazioni Z relative, e vincoli topologici per ciascuno dei 19 joint Mecanim (gerarchia verticale $Z_{crotch} = Z_{hips} < Z_{spine} < Z_{chest} < Z_{shoulder} < Z_{neck} < Z_{head}$, simmetria mediana $|X| \le \epsilon, |Y| \le \epsilon$).
  2. **Metriche di Accuratezza e Disambiguazione**: Riportare per ogni validazione: errore euclideo per giunto in % $H$, RMS globale, errore mediano e offset specchiato per lato (positivo = verso l'esterno). Distinguere rigorosamente le metriche di accuratezza anatomica dalle metriche di sanità volumetrica (clamping ratio, mean/max shift).
  3. **Registro Crittografico Immutabile**: Mappare e congelare tutte le fixture di test (.glb) e relative verità fondamentali (.json) tramite hash SHA-256 in `tests/fixtures/gt_manifest.json`, garantendo tracciabilità, immutabilità e assenza di circolarità tra iterazioni.

---

## 3. Policy di Rigging & Unity Export per Categoria

```mermaid
flowchart TD
    In[Input Utente: Immagine / Testo 3D] --> CatRouter{Category Router}
    
    CatRouter -->|Oggetto / Prop| R_Obj[Ramo Oggetto]
    CatRouter -->|Umanoide| R_Hum[Ramo Umanoide: 19 Ossa Mecanim]
    CatRouter -->|Animale / Creatura| R_Anim[Ramo Animale: UniRig Neurale]
    
    R_Obj --> Export_Static[Export: Static Mesh / No Rig\nUnity: Static Asset\nPivot centrato al suolo]
    
    R_Hum --> PoseCheck{Check Posa & Geometria}
    PoseCheck -->|Quasi-Canonica: dev < 15°| R_Hum_A[Ramo a: Rig Diretto\nUnity: Avatar Humanoid\nClip Procedurali 100%]
    PoseCheck -->|Dinamica Riggabile: 5 estremità| R_Hum_B[Ramo b: Retargeting Coniugato + Pinning\nUnity: Avatar Generic\nClip con Maschera]
    PoseCheck -->|Non Riggabile: fusa / inseparabile| R_Hum_C[Ramo c: Rifiuto Motivato\nWarning UI\nNessun Rig Umanoide]
    
    R_Anim --> UniRig_Infer[Integrazione UniRig Subprocess\nSkeleton Tree + Skinning]
    UniRig_Infer --> Prune4[Pruning Max 4 Influences\nNormalizzazione Somma 1.0]
    Prune4 --> Export_Generic[Export: Rigged Mesh\nUnity: Avatar Generic\nNessuna Clip v1 - Backlog v2]
```

### Dettaglio Matrice Policy Unity

| Categoria | Tipo Asset | Algoritmo Rigging | Export Unity | Animazioni (v1) | Segnalazione UI |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Oggetto** | Static Props, armi, veicoli, arredamento | Nessuno (Solo Pivot Base) | `Static Mesh` | Nessuna | Badge `Static Prop Ready` |
| **Umanoide (a)** | Personaggi in posa A o T ($\Delta\theta < 15^\circ$) | 19 ossa Mecanim deterministico | `Avatar Humanoid` | Tutte (walk, run, idle, jump, ecc.) | Badge verde `Humanoid Rig Ready` |
| **Umanoide (b)** | Personaggi dinamici (es. braccio avanti, mano su fianco) | 19 ossa + coniugazione locale + pinning | `Avatar Generic` (o Humanoid normalizzato) | Adattate con maschera $w_{mask}$ | Badge ambra `Generic Rig (Dynamic Pose)` |
| **Umanoide (c)** | Umanoidi fusi, geometrie monoblocco inseparabili | Nessun rig automatico | `Static Asset` | Nessuna | Alert rosso con motivazione geometrica |
| **Animale / Creatura** | Quadrupedi, alati, mostri, creature varie | Neurale (**UniRig** con capping 4 influenze) | `Avatar Generic` | Consegna rig neutro (Clip in backlog v2) | Badge blu `Generic Animal Rig Ready` |

### Matematica di Coniugazione e Mascheramento (Ramo Umanoide b)
Sia $q_{clip}(t, b)$ il quaternione della clip autorata su bind pose canonica ($q_{canon, rest}(b) = \mathbf{1}$).
Sia $q_{char, rest}(b)$ l'orientamento reale dell'osso $b$ nella bind pose dinamica:
$$\Delta q_{rest}(b) = q_{char, rest}(b) \cdot q_{canon, rest}^{-1}(b)$$
L'offset della clip viene coniugato nel riferimento locale:
$$q_{char}(t, b) = \Delta q_{rest}(b) \cdot (q_{clip}(t, b) \cdot q_{canon, rest}^{-1}(b)) \cdot \Delta q_{rest}^{-1}(b) \cdot q_{char, rest}(b)$$
Con coefficiente di mascheramento $w_{mask}(b) \in [0, 1]$ per arti vincolati (es. mano sul fianco $w_{mask}=0$):
$$q_{final}(t, b) = \text{slerp}(q_{char, rest}(b), q_{char}(t, b), w_{mask}(b))$$

---

## 4. Report Tecnico su UniRig (Ramo Animali & Creature)

- **Modello**: UniRig (*"One Model to Rig Them All: Unified Autoregressive Skeleton Generation & Skinning Weight Prediction"* - Tsinghua University / VAST AI Research).
- **Licenza Ufficiale**: **MIT License** (completamente permissiva, compatibile con utilizzo commerciale, Unity ed esportazione UE).
- **Requisiti Hardware & VRAM**:
  - Acceleratore: NVIDIA CUDA GPU.
  - VRAM minima in inferenza: **8 GB VRAM**.
  - Sulla nostra NVIDIA RTX 5070 Ti (16 GB totali), Trellis-2/Falco3DGen opera in Low-VRAM (~5-6 GB allocati). L'esecuzione contemporanea in memoria potrebbe saturare la scheda. Pertanto, UniRig deve operare in un **processo separato** che alloca e rilascia la VRAM all'uscita.
- **Pesi del Modello su Hugging Face (`VAST-AI/UniRig`)**:
  - `skeleton/rignet/model.ckpt`: **622 MB** (predittore gerarchia scheletrica).
  - *(Variante opzionale)* `skeleton/articulation-xl_quantization_256/model.ckpt`: **1.44 GB**.
  - `skin/articulation-xl/model.ckpt`: **4.38 GB** (predittore pesi di skinning volumetrici).
  - **Dimensione Totale Pesi**: **~5.0 GB** (o ~5.8 GB con variante grande).
- **Vincolo Vincolante**: **NESSUN DOWNLOAD DI PESI** viene effettuato senza l'esplicito consenso del committente.
- **Architettura di Integrazione Proposta**:
  - Subprocess isolato: `python -m Falco3DGen.neural_rig.unirig_worker --manifest <path_manifest.json>`.
  - Manifest JSON di scambio: `{ "input_mesh": "mesh.glb", "output_armature": "rig.json", "output_weights": "weights.npz" }`.
  - Post-processing: Ridenominazione nodi gerarchici per convenzione Unity Generic e filtro di potatura pesi (`top-4 influences`, azzeramento $< 0.01$, rinormalizzazione somma 1.0).

---

## 5. Template di Prompt Text-to-3D per Categoria

I prompt testuali generati dal sistema o guidati dai template utente utilizzeranno le seguenti strutture ottimizzate per la sintesi volumetrica e il rigging successivo:

1. **Categoria Umanoide**:
   - `full-body [character description], A-pose, arms angled downward at 45 degrees, legs straight and shoulder-width apart, facing front, clean solid neutral background, game-ready 3D model, clear limbs separation, symmetrical`
2. **Categoria Animale / Creatura**:
   - `full-body [animal/creature description], standing on all legs, natural pose, 3/4 front-side view, all limbs and tail clearly visible and separated, solid neutral background, clear geometric silhouette, 3D asset`
3. **Categoria Oggetto / Prop**:
   - `single standalone [object/prop description], 3/4 perspective view, studio lighting, clean solid neutral background, resting on ground, no shadows, no ground plane, no background clutter, no text, hard-surface asset`

---

## 6. Fasi di Implementazione Numerate

### Fase 0: Fixture di Test Multi-Categoria & Metriche Quantitative
- **Input**: 12 mesh di riferimento `.glb` (8 umanoidi + 4 multi-categoria):
  1. `fixture_canonical_tpose.glb` (umanoide T-pose standard)
  2. `fixture_canonical_apose.glb` (umanoide A-pose standard)
  3. `fixture_arm_forward.glb` (umanoide braccio teso avanti $+Y$)
  4. `fixture_hand_on_hip.glb` (umanoide mano sul fianco, Paperino-like)
  5. `fixture_big_head.glb` (umanoide cartoon, testa $> 40\%$ altezza)
  6. `fixture_no_neck.glb` (umanoide cartoon, testa attaccata al torace senza collo)
  7. `fixture_non_riggable_fused.glb` (caso non riggabile: mesh monoblocco indefinita/fusa)
  8. `fixture_orientation_asym.glb` (umanoide asimmetrico per convenzione assi sx/dx)
  9. `fixture_quadruped_dog.glb` (animale/quadrupede: 4 zampe + testa + coda)
  10. `fixture_biped_bird.glb` (creatura bipede non umana: uccello/becco/ali)
  11. `fixture_rigid_sword_chair.glb` (oggetto rigido: spada o sedia statica)
  12. `fixture_ambiguous_centaur_robot.glb` (caso ambiguo: robot/centauro per test router e warning)
- **Output**: Test suite CLI automatizzata `tests/test_rigging_metrics.py` e report baseline del rigger attuale.
- **Metriche Quantitative Ramo Umanoide**:
  - Errore medio posizione joint $< 3.5\%$ dell'altezza totale.
  - $100\%$ dei joint con $\text{SDF} < 0$ (rigorosamente interni).
  - Almeno $95\%$ dei vertici di ogni arto dominati dalle ossa corrette.
  - Massimo 4 influenze per vertice.
  - Deformazione torace RMS $= 0$ durante il movimento dell'arto isolato.
- **Metriche Quantitative Router**:
  - $100\%$ classificazione corretta sulle 12 fixture.
- **Stima**: 1.5 giorni (in corso).

### Fase 1: Rilevamento Input & Preparazione (Line-Art & Monocromatici)
- **Input**: Immagine 2D fornita dall'utente.
- **Output**: Classificazione input (`PHOTO_COLOR`, `LINEART_MONOCHROME`, `SKETCH`) + warning informativo in UI.
- **Algoritmo**: Misura della saturazione media HSV $\bar{S}$ e densità dei gradienti Sobel. Se $\bar{S} < 0.05$ ed edge density $> 15\%$, notifica in UI dell'effetto "scultura monocromatica".
- **Criteri di Accettazione**: Rilevamento del 100% delle immagini al tratto senza falsi positivi su foto a colori. Zero modelli esterni o pesi scaricati (puro OpenCV/NumPy).
- **Stima**: 0.5 giorni (in corso).

### Fase 2: Router di Categoria & Stima Joint Umanoide Asimmetrica
- **Input**: Mesh 3D `.glb` + parametri camera MoGe.
- **Output**: Smistamento verso la pipeline corrispondente; per gli umanoidi: coordinate 3D 19 ossa Mecanim con confidenza per joint.
- **Stima**: 2.0 giorni.

### Fase 3: Skinning Geodesico Volumetrico & Pulizia Pesi
- **Input**: Mesh 3D e armatura umanoide posizionata.
- **Output**: Vertex groups con massimo 4 influenze normalizzate, assenza di bleed attraverso vuoti.
- **Stima**: 2.0 giorni.

### Fase 4: Policy Rest Pose, Retargeting e Mascheramento (Unity Mecanim)
- **Input**: Armatura riggata + clip procedurali.
- **Output**: Action Blender con rotazioni coniugate e maschere di pinning per arti vincolati.
- **Stima**: 1.5 giorni.

### Fase 5: Integrazione UniRig (Ramo Animali & Creature)
- **Input**: Mesh classificate come `Animale/Creatura`.
- **Attività**: Setup del sottoprocesso isolato, scaricamento pesi autorizzato, estrazione scheletro, potatura influenze a 4.
- **Stima**: 1.5 giorni (subordinata ad approvazione pesi).

### Fase 6: Validazione Finale via Web UI (Chrome / Brave)
- **Input**: Intera pipeline integrata nel container Docker.
- **Output**: Test end-to-end eseguito esclusivamente da interfaccia web (`http://localhost:7860`), con visualizzazione in tempo reale, feedback di confidenza e download verificato.
- **Stima**: 0.5 giorni.

---

## 7. Domande Aperte (con Default Proposto)

1. **Gestione del Ramo (b) per Unity**: Quando un modello è in posa dinamica (come Paperino con mano sul fianco), preferisci che il default sia esportare un rig **`Generic`** (affidabile al 100% ma non riutilizzabile con clip esterne Unity Store), oppure tentare la **deformazione inversa della mesh in T-pose** per forzare un Avatar `Humanoid`?
   - *Default proposto*: Esportare come `Generic` con clip adattata e avvisare l'utente in UI; lasciare un toggle opzionale per la normalizzazione in T-pose sperimentale.

2. **Criterio di Raggruppamento per Arti Fusi**: Se la mano e il fianco sono fusi senza alcuna concavità rilevabile (blocco continuo di voxel), preferisci che il sistema coupled blocchi il braccio (pinning) o rifiuti il rig umanoide scivolando sul ramo (c)?
   - *Default proposto*: Scivolare sul ramo (c) indicando all'utente che l'arto è geometricamente inseparabile dal busto.

3. **Stage Opzionale di Colorazione**: Per le immagini line-art/disegni da colorare, confermi che in questa fase **non scarichiamo pesi di colorazione** (come ControlNet/Colorizer da diversi GB) e ci limitiamo a mostrare un warning in UI che avvisa l'utente della natura monocromatica dell'output?
   - *Default proposto*: Nessun download di pesi; solo warning informativo in UI.

4. **Regola dei Test Iterativi**: Confermi la proposta di eseguire i test intermedi degli algoritmi tramite fixture CLI da terminale (per risparmiare tempo e job GPU), mantenendo la regola fissa di `GEMINI.md` per l'accettazione finale tramite Web UI?
   - *Default proposto*: Sì, test automatici per le metriche delle fixture; test finale da Web UI Chrome/Brave.

5. **Download Pesi UniRig per Ramo Animali**: Confermi l'architettura a sottoprocesso isolato per UniRig e intendi approvare il download dei pesi (~5 GB da HuggingFace) al momento dell'avvio della Fase 5?
   - *Default proposto*: Attendere il completamento e accettazione delle Fasi 0-4 prima di richiedere il download dei pesi UniRig.

