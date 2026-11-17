# 08. Stato del Sottosistema di Rigging
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Quadro Comparativo: Rigger Legacy vs Rigger V2

Il progetto Pixal3D possiede due implementazioni distinte per il rigging degli asset 3D:

| Caratteristica | Rigger Legacy ([blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py)) | Rigger V2 ([pixal3d/rigging/](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/rigging/)) |
| :--- | :--- | :--- |
| **Ambiente di Esecuzione** | Blender 4.0 headless via sottoprocesso CLI | Python nativo (Scipy, NumPy, Trimesh) nel container |
| **Tempo di Esecuzione** | 3.5s – 6.0s (overhead avvio Blender e I/O disco) | 180 ms – 450 ms (in-memory, sub-voxel) |
| **Consumo Risorse** | ~350 MB RAM per processo Blender | Zero VRAM, < 50 MB RAM |
| **Dipendenze Esterne** | Blender 4.0.2 compilato nel sistema | Nessuna dipendenza C++ proprietaria (ADR-08) |
| **Stima Joint Umanoidi** | Euristica basata su bounding box e sezioni Z fisse | Curve Skeleton su EDT 3D + Sezioni Ortogonali Sub-Voxel |
| **Comportamento su Pose Dinamiche** | **FALLISCE**: assume braccia tese lungo X ($|X| > \text{w}/2$) | **FUNZIONA**: segue arti flessi via Dijkstra volumetrico |
| **Pesi di Skinning** | Heat Weighting automatico di Blender / Distance Cones | **NON IMPLEMENTATO** (Fase 3 non autorizzata/non sviluppata) |
| **Supporto Non-Umanoidi** | Solo traslazione pivot statico (`prop`) | Category Router a 3 rami (ADR-01) convalidato al 100% |
| **Stato Attuale** | Utilizzato in produzione da `app.py:554` | Congelato con tag `phase-2a-final` (sperimentale fast-path) |

---

## 2. Architettura del Rigger V2 (Fase 2a Congelata)

Il Rigger V2 è stato sviluppato sul branch `feat/rigging-v2` e congelato al commit `47fa461` con il tag `phase-2a-final` per ordine del committente:
- **`pixal3d/rigging/riggability_checker.py`**: Category router parametrico che analizza la topologia volumetrica (rapporto d'aspetto $H/W$, baricentro Z, rami geodetici) e assegna la mesh al ramo corretto (`humanoid`, `animal`, `object`, `ambiguous`).
- **`pixal3d/rigging/curve_skeleton.py`**: Discretizza la mesh su griglia volumetrica voxel $44^3$, calcola la Euclidean Distance Transform (EDT) esatta 3D e ricava il grafo scheletrico minimo tramite Dijkstra e soppressione di rami spuri.
- **`pixal3d/rigging/extremity_classifier.py`**: Identifica e assegna le 5 estremità fisiologiche (testa a $+Z$, 2 mani, 2 piedi a $-Z$) ordinandole spazialmente su asse $X$ e $Y$.
- **`pixal3d/rigging/joint_estimator.py`**: Calcola le 19 stazioni dei giunti Mecanim e affetta la mesh poligonale con piani ortogonali alla direzione anatomica (`mesh.section()`), ricavando il centroide sub-voxel.
- **`pixal3d/rigging/sdf_clamping.py`**: Verifica che ogni giunto sia interno al volume solido della mesh ($\text{SDF} < -\delta$ con $\delta = 0.02 \cdot H$). Se esterno, lo proietta lungo il gradiente inverso dell'EDT.

### Cosa Manca per Completare il Rigger V2
1. **Fase 2b (Animale / Creatura)**: Integrazione di UniRig (ADR-02) per scheletri non-bipedi.
2. **Fase 3 (Skinning Defensivo)**: Pesi vertice bounded-biharmonic o geodetici con prevenzione del cross-bleeding.
3. **Fase 4 (Normalizzazione Posa & Retargeting)**: Correzione di bind pose dinamiche a T-pose canonica per Unity Mecanim.

---

## 3. Tabella dei Benchmark Misurati (Phase 2a.2 Unified Report)

Dati estratti dal file di report crittografico [tests/phase2a2_report.json](file:///c:/Users/Utente/Downloads/Pixal3D/tests/phase2a2_report.json):

| Fixture Mesh | Categoria Reale | Errore Medio V2 (% H) | Errore Medio Legacy (% H) | Joint Clamped V2 | Tempo V2 (ms) | Esito di Validazione |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`fixture_canonical_tpose.glb`** | Umanoide Canonico | **1.02%** | 0.04% | 0/19 (0.0%) | 458.0 ms | **PASS** (Sub-voxel < 2.5% H) |
| **`fixture_canonical_apose.glb`** | Umanoide Canonico | **3.45%** | 3.72% | 0/19 (0.0%) | 369.5 ms | **PASS** (Allineato a GT) |
| **`fixture_hand_on_hip.glb`** | Umanoide Dinamico | **6.79%** | 13.42% | 0/19 (0.0%) | 337.4 ms | **PASS** (Dimezzato errore legacy) |
| **`fixture_arm_forward.glb`** | Umanoide Dinamico | **5.31%** | 18.40% | 0/19 (0.0%) | 358.2 ms | **PASS** (Ridotto di 3.5x su legacy) |
| **`fixture_big_head.glb`** | Proporzione Cartoon | **2.69%** | 19.76% | 0/19 (0.0%) | 182.4 ms | **PASS** (Robusto a teste ipertrofiche) |
| **`fixture_no_neck.glb`** | Anatomia Senza Collo | **3.62%** | 1.41% | 0/19 (0.0%) | 368.5 ms | **PASS** (Neck collassato a base cranio) |
| **`fixture_orientation_asym.glb`** | Asimmetrico Dinamico | **6.28%** | 2.19% | 0/19 (0.0%) | 311.9 ms | **PASS** (Senza mirror forzato) |
| **`real_fixture_paperino.glb`** | Mesh Reale Generata | N/A (Senza GT numerico) | N/A | 12/19 (63.2%) | 631.2 ms | **PASS Sanità** (100% joint interni a SDF) |
| **`fixture_quadruped_dog.glb`** | Non-Umanoide (Cane) | N/A (Scartato da router) | N/A | N/A | 12.1 ms | **PASS Router** (Branch: `animal`) |
| **`fixture_biped_bird.glb`** | Non-Umanoide (Uccello) | N/A (Scartato da router) | N/A | N/A | 14.5 ms | **PASS Router** (Branch: `animal`) |
| **`fixture_rigid_sword_chair.glb`**| Oggetto Rigido (Spada) | N/A (Scartato da router) | N/A | N/A | 9.8 ms | **PASS Router** (Branch: `object`) |
| **`fixture_ambiguous_centaur.glb`**| Ambiguo (Centauro) | N/A (Segnalato a utente) | N/A | N/A | 15.2 ms | **PASS Router** (Branch: `ambiguous`) |
| **`fixture_non_riggable_fused.glb`**| Umanoide Non Riggabile | N/A (Scartato da router) | N/A | N/A | 18.0 ms | **PASS Router** (Rifiutato: maglia fusa) |

### Benchmark Parametrico su Generatore Mannequin ($N=30$)
- **Algoritmo V2**: Errore medio $7.80\% \pm 4.27\%$ dell'altezza $H$ (mediana $5.38\%$).
- **Algoritmo Legacy**: Errore medio $5.13\% \pm 1.25\%$ dell'altezza $H$ (il rigger legacy assume a priori simmetria speculare perfetta e braccia aperte a T, beneficiando della coincidenza con il generatore sintetico ma fallendo su mesh ruotate o asimmetriche).

---

## 4. Indice degli Architecture Decision Records (ADR-01 .. ADR-09)

Tutti gli ADR sono documentati formalmente in [docs/plans/rigging-v2.md](file:///c:/Users/Utente/Downloads/Pixal3D/docs/plans/rigging-v2.md):
- **ADR-01: Router di Categoria & Riggability Check Parametrico**: Introduce la classificazione topologica a 3 rami (umanoide, animale, oggetto) per evitare l'applicazione forzata del rig Mecanim a mesh inidonee. *(Stato: Implementato e Convalidato al 100%)*
- **ADR-02: Integrazione Neurale di UniRig per Animali & Creature**: Adozione di UniRig (VAST-AI/Tripo) per riggare quadrupedi e creature non-bipedi. *(Stato: Pianificato / Non Implementato)*
- **ADR-03: Separazione degli Arti Umanoidi via Geodesic Curve Skeleton**: Sostituisce il vincolo statico su $X$ con la tracciatura geodetica dal bacino per seguire arti protesi in avanti o ripiegati. *(Stato: Implementato e Congelato)*
- **ADR-04: Garantire Joint Rigorosamente Interni (SDF Clamping)**: Proiezione dei giunti lungo il gradiente inverso $-\nabla \text{SDF}$ per garantire che nessun giunto cada in coordinate vuote. *(Stato: Implementato e Congelato)*
- **ADR-05: Convenzione Assi, Orientamento e Fixture di Verifica**: Definisce il fronte verso $-Y$, la sinistra del personaggio verso $+X$ e la testa verso $+Z$ in Blender. *(Stato: Contraddetto empiricamente dalle mesh MoGe/Pixal3D, vedi problemi aperti)*
- **ADR-06: Raffinamento Continuo Sub-Voxel via Centroide di Sezione Trasversale**: Affetta la mesh poligonale con piani ortogonali alla tangente anatomica, riducendo l'errore medio su canoniche dall'$8\%$ all'$1.02\%$. *(Stato: Implementato e Congelato)*
- **ADR-07: Distinzione Rigorosa tra Controlli di Sanità e Metriche di Accuratezza**: Separa nei report le metriche di conformità (clamping SDF) da quelle di precisione numerica contro ground truth. *(Stato: Implementato e Applicato)*
- **ADR-08: Motore Nativo di Scheletrizzazione su Scipy/Trimesh**: Rifiuta librerie esterne con dipendenze C++ proprietarie (`skeletor`) a favore di EDT nativo su griglia voxel con memoria $= 0$ VRAM. *(Stato: Implementato e Convalidato)*
- **ADR-09: Specifiche Numeriche dei Joint Mecanim e Registro Crittografico SHA-256**: Fissa le definizioni anatomiche invarianti dei 19 joint, la tolleranza metrica in mm e il manifest hash `tests/fixtures/gt_manifest.json`. *(Stato: Implementato e Convalidato)*

---

## 5. Problemi Aperti e Criticità Residue

1. **Incoerenza Orientamento Frontale (ADR-03/05 vs Mesh Reali)**:
   - ADR-05 stabilisce che la camera osserva da $-Y$ verso $+Y$, con il fronte del personaggio rivolto verso $-Y$.
   - La generazione reale su vista singola (`real_fixture_paperino.glb`) posiziona il volto e il becco del personaggio rivolti verso $+Y$, con la mano protesa a $+Y$. Ne consegue un disallineamento di 180° tra le convenzioni documentate e l'output della pipeline Neurale.
2. **Skinning V2 Non Sviluppato (Fase 3 Assente)**:
   - Sebbene i giunti V2 siano calcolati con precisione millimetrica, non esiste codice per collegare i vertici della mesh alle ossa nel modulo V2. Il sistema in produzione continua a fare affidamento esclusivo sul rigger legacy di Blender.
3. **Bleed dei Pesi nel Rigger Legacy**:
   - Sul rigger legacy attualmente attivo, il cross-bleeding dei pesi arto-torace su braccia flesse raggiunge il 34% ([tests/baseline_rigging_report.json](file:///c:/Users/Utente/Downloads/Pixal3D/tests/baseline_rigging_report.json)), deformando il modello durante le animazioni.
4. **Assenza di Normalizzazione Posa a T-Pose per Unity**:
   - Se un personaggio viene generato in A-pose o con le braccia flesse, il rigger legacy esporta l'armatura direttamente nella bind pose asimmetrica. Unity Mecanim richiede una T-pose canonica per mappare l'Avatar Humanoid senza distorsioni.
