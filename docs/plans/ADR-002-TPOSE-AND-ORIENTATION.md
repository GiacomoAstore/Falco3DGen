# ADR-002: Normalizzazione della Posa (T-Pose / A-Pose) e Convenzione Asse Frontale (`+Y` / `-Y`)

- **Stato**: Approvato (Fase 2)
- **Data**: 2026-11-18
- **Autore**: Falco3DGen Architecture

---

## Parte 1 – Strategia di Normalizzazione della Posa Non-T-Pose

### Problema
Le mesh generate da AI o da multi-vista raramente sono in T-pose perfetta a 0°. Più spesso arrivano in A-pose ($-25^\circ \dots -60^\circ$) o pose dinamiche/asimmetriche (`fixture_arm_forward.glb`, `fixture_hand_on_hip.glb`, `real_fixture_paperino.glb`). Quando si monta uno scheletro nella posa grezza della mesh senza compensazione, le clip mocap (definite rispetto a una rest pose canonica in T-pose) introducono un offset angolare permanente sulle spalle e sui gomiti, facendo compenetrare le braccia nei fianchi o torcendo i polsi.

### Alternative Analizzate

| Alternativa | Descrizione | Pro | Contro |
| :--- | :--- | :--- | :--- |
| **A. Deformare la mesh in T-pose prima del bind** | Eseguire un pre-skinning sulla posa grezza, ruotare le braccia in T-pose (0°), congelare la mesh ("Apply Armature") e ri-eseguire il bind finale in T-pose pura. | Bind pose sempre a T-pose canonica a 0°; compatibilità diretta senza offset nel player. | **Circolarità**: richiede uno skinning preliminare prima dello skinning buono; su arti vicini o fusi al busto (`fixture_hand_on_hip`) stira/lacera i triangoli del torace e schiaccia le ascelle in rest pose. |
| **B. Rest-Pose Offset Compensation nel Retargeting** | Montare le ossa centrandole nei volumi reali della mesh (`EditBone` in A-pose o posa naturale) e compensare lo scostamento di rest pose rispetto alla sorgente T-pose mediante $\Delta R_b = M_{\text{src},0}^{-1} M_{\text{tgt},0}$ (in Blender pose/bake) e $\text{HumanDescription}$ Mecanim. | **Zero deformazione geometrica** sulla rest mesh; nessuna lacerazione ascellare; ossa sempre esattamente dentro il volume della mesh (`SDF <= -delta`); funziona su qualsiasi A-pose fino a $65^\circ$. | Richiede un modulo di retargeting consapevole delle matrici di rest pose di sorgente e destinazione; su pose estreme con mani fuse nel bacino l'arto resta fisicamente attaccato. |
| **C. Fallback su Editor Manuale / Generic + Pinned Mask** | Bloccare l'esportazione Humanoid automatica quando i controlli di qualità falliscono (arti fusi, asimmetrie estreme) e proporre l'Editor Scheletro. | Impedisce di esportare un rig Humanoid rotto o invertito. | Non risolve da sola la compensazione dell'inclinazione sulle normali mesh in A-pose. |

### Decisione Scelta: **Ibrida B + C**
1. **A-pose e pose canoniche (`branch == "a"`, inclinazione braccia in $[-20^\circ, +65^\circ]$)**: la bind pose delle ossa resta allineata al volume reale della mesh (massima centratura geodetica e assenza di artefatti di pre-deformazione), mentre il retargeter mocap (`Falco3DGen/utils/mocap_retargeter.py`) e l'export Unity compensano matematicamente le matrici di rest pose rispetto alla T-pose canonica.
2. **Pose dinamiche/estreme con arti fusi (`branch == "b"` con `pinned_limbs` critici o fallimento quality gate)**: viene applicata la maschera di pinning e, in modalità `auto` / 1-Click, il router apre l'Editor Scheletro (`manual`) invece di esportare un Humanoid rotto.

---

## Parte 2 – Convenzione Asse Frontale (`+Y` / `-Y`) e Conversioni `glTF ↔ Blender ↔ Unity`

### Il Bug Individuato in Fase 0
1. `trimesh.load(file.glb)` importa i file glTF nel loro sistema nativo (`+Y` = Up), mentre `bpy.ops.import_scene.gltf()` converte **sempre** a Blender (`+Z` = Up, `-Y` = Front).
2. `CurveSkeletonExtractor.extract()` applicava la rotazione $R_x(+90^\circ)$ solo in base a una soglia dimensionale (`extents[1] > extents[2]*1.3 and extents[0] > extents[2]*0.95`), saltando la conversione su quadrupedi (`fixture_quadruped_dog.glb`) e su modelli reali proporzionati (`real_fixture_animal.glb`).
3. Nessun modulo rilevava se un personaggio importato guardava `+Y` invece di `-Y`: su mesh orientate verso `+Y`, i lati `Left (+X)` e `Right (-X)` erano scambiati anatomicamente, le ossa `Foot` puntavano all'indietro e le ginocchia piegavano in iperestensione anteriore.

### Convenzione Canonica Falco3DGen (Spazio Interno Unificato)
Tutte le fasi di estrazione giunti, costruzione armatura, editor scheletro e skinning operano nello stesso spazio **Z-Up**:
- **Asse Verticale (Up)**: **`+Z`** (`z_min = 0.0` al suolo)
- **Asse Frontale (Forward del personaggio)**: **`-Y`**
- **Asse Laterale**: **`+X` = Sinistra anatomica del personaggio** (`Left*`, corrispondente al lato destro dello schermo in vista frontale), **`-X` = Destra anatomica** (`Right*`).

### Catena di Conversione e Export
1. **Import in `Falco3DGen/rigging` (Trimesh)**: per file `.glb`/`.gltf` caricati da disco, conversione esplicita e incondizionata glTF (`Y-up`) $\to$ Blender (`Z-up`) tramite $R_x(+90^\circ)$ (salvo override esplicito per mesh in-memory già in Z-up).
2. **Rilevamento Automatico `+Y` vs `-Y` (`detect_facing_direction`)**:
   - Confronta la sporgenza antero-posteriore dei piedi rispetto alla mediana delle caviglie/fianchi (`low_tips` / vertici ai piedi) e l'asimmetria cranio/naso/becco (`head` rispetto al torso superiore) in spazio `Z-up`.
   - Se il modello guarda **`+Y`** (`facing_axis == "+Y"`), `blender_rig_pipeline.py` e l'estimatore applicano una **rotazione di $180^\circ$ attorno all'asse `Z`** (`facing_normalized = True`) portando il fronte a **`-Y`** prima di montare l'armatura e i `Left`/`Right`.
3. **Roll & Assi Locali Simmetrici L/R**:
   - Spina dorsale (`Hips..Head`) e gambe (`UpperLeg`, `LowerLeg`, `Foot`): $Z_{\text{local}}$ verso `-Y` (fronte anatomico), $X_{\text{local}}$ lungo `+X` (così ginocchia e caviglie condividono esattamente lo stesso verso flessorio, eliminando l'inversione piede-tibia).
   - Braccia (`Shoulder..Hand`): `roll` calibrato lungo l'asse dorsale/frontale evitando la singolarità di `align_roll((0,0,1))` in A-pose; helper di simmetria speculare garantisce che rotazioni uguali su sinistra e destra producano deformazioni speculari lungo il piano sagittale $X = 0$.
4. **Export Unity `.fbx`**: `axis_forward="-Z"`, `axis_up="Y"` mappa `-Y` (Blender Forward) esattamente su `+Z` (Unity Forward) e `+Z` (Blender Up) su `+Y` (Unity Up), con `Left*`/`Right*` coerenti con Unity Mecanim Avatar.

