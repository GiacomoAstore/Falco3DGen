# 07. Esportazione per Blender e Unity
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Formati di File Esportati

Il sistema Pixal3D esporta tre formati di deliverable per ciascun asset generato e processato dal rigger ([pixal3d/utils/blender_rig_pipeline.py:555](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L555)):
1. **glTF 2.0 Binary (`.glb`)**: Per anteprima web interattiva, e-commerce e motori real-time con supporto glTF nativo (Godot, Three.js).
2. **Autodesk FBX (`.fbx`)**: Formato primario di interscambio per motori di gioco (Unity, Unreal Engine).
3. **Blender Project (`.blend`)**: File di progetto nativo contenente mesh poligonale, armature con constraint, texture impacchettate e animazioni su timeline NLA.

---

## 2. Dettaglio Tecnico per Formato

### A. Formato glTF 2.0 Binary (`.glb`)
- **Generatore**: `bpy.ops.export_scene.gltf()` in [pixal3d/utils/blender_rig_pipeline.py:560](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L560) (o Trimesh per la mesh statica raw in `app.py:978`).
- **Parametri di Export**:
  - `export_format="GLB"`
  - `export_animations=True`
  - `export_skins=True`
  - `export_yup=True`
- **Struttura Interna**:
  - `scenes[0]` contenente il nodo Armature e il nodo Mesh subordinato.
  - Buffer binario contenente posizioni vertici (`POSITION`), normali (`NORMAL`), coordinate UV (`TEXCOORD_0`), indici dei joint (`JOINTS_0`, max 4 per vertice) e pesi di skinning (`WEIGHTS_0`).
  - Texture atlas albedo/colore embedded (`image/png` o `image/webp`).
  - Clip di animazione scheletrica su timeline (30 FPS).
- **Compatibilità Verificata**:
  - **In Blender (4.0.2)**: **FUNZIONA**. Importato con successo nei test di benchmark (`test_rigging_metrics.py`).
  - **Nel Browser Web (`<model-viewer>`)**: **FUNZIONA**. Visualizzato con corretta illuminazione PBR ed esecuzione dell'animazione in loop (screenshot `04_viewport_export.png`).

---

### B. Formato Autodesk FBX (`.fbx`)
- **Generatore**: `bpy.ops.export_scene.fbx()` in [pixal3d/utils/blender_rig_pipeline.py:569](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L569).
- **Parametri Reali di Export**:
  - `global_scale=1.0`
  - `apply_scale_options="FBX_SCALE_UNITS"` (converte la scala metrica senza introdurre fattori spurie di 100x nei nodi di trasformazione).
  - `axis_forward="-Z"`
  - `axis_up="Y"` (conforme alla convenzione Y-up di Unity).
  - `object_types={"ARMATURE", "MESH"}`
  - `use_armature_deform_only=True`
  - `add_leaf_bones=False` (impedisce la creazione automatica di ossa fittizie terminali 'leaf' che corrompono il mapping dell'Avatar Humanoid in Unity Mecanim).
  - `bake_anim=True`, `bake_anim_use_all_bones=True`, `bake_anim_step=1.0`
  - `path_mode="COPY"`, `embed_textures=True`
- **Nomi e Gerarchia Ossa (Mecanim Compliant)**:
  - Radice e spina: `Hips` -> `Spine` -> `Chest` -> `Neck` -> `Head`
  - Arto superiore sinistro: `LeftShoulder` -> `LeftUpperArm` -> `LeftLowerArm` -> `LeftHand`
  - Arto superiore destro: `RightShoulder` -> `RightUpperArm` -> `RightLowerArm` -> `RightHand`
  - Arto inferiore sinistro: `LeftUpperLeg` -> `LeftLowerLeg` -> `LeftFoot` -> `LeftToes`
  - Arto inferiore destro: `RightUpperLeg` -> `RightLowerLeg` -> `RightFoot` -> `RightToes`
- **Compatibilità Verificata vs Ipotizzata**:
  - **In Blender**: **FUNZIONA**. Si riapre verificando l'armatura e la gerarchia delle ossa.
  - **In Unity Editor**: **NON VERIFICATO** (stato reale: **SPERIMENTALE**). Le flag (`FBX_SCALE_UNITS`, `add_leaf_bones=False`, `axis_forward="-Z"`, `axis_up="Y"`) sono state impostate conformemente alla documentazione ufficiale Unity Mecanim, ma non è stato ancora eseguito un test automatizzato con Unity Editor per convalidare il setup dell'Avatar e il retargeting.

---

### C. Formato Progetto Blender (`.blend`)
- **Generatore**: `pack_all_images()` seguito da `bpy.ops.wm.save_as_mainfile()` in [pixal3d/utils/blender_rig_pipeline.py:590](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L590).
- **Struttura Interna**:
  - File `.blend` nativo contenente la scena con la mesh poligonale, l'oggetto armatura in modalità Pose/Edit con coordinate in metri, il modificatore `Armature Modifier` applicato alla mesh e i vertex groups corrispondenti ai nomi delle ossa Mecanim.
  - Texture e immagini UV impacchettate direttamente nel file binario (`pack_all_images()`), rendendo il file trasportabile senza asset esterni orfani.
- **Compatibilità Verificata**:
  - **In Blender (4.0+)**: **FUNZIONA**. Apribile direttamente con layout standard, shader node Principled BSDF collegato e timeline animata pronta per modifiche manuali.

---

## 3. Problemi Noti e Discrepanze Geometriche

1. **Inversione Asse Frontale su Mesh Generate (+Y vs -Y)**:
   - Lo script di export FBX applica `axis_forward="-Z"` e `axis_up="Y"` assumendo che in Blender il personaggio guardi verso $-Y$ (come da ADR-05).
   - Tuttavia, la ricostruzione 3D generata da MoGe-2 / Pixal3D (verificata empiricamente su `real_fixture_paperino.glb`) produce un modello che **guarda verso $+Y$**.
   - Di conseguenza, importando la mesh esportata in Unity o Blender, il modello risulterà rivolto all'indietro rispetto alla camera di default, con inversione dei lati Left/Right.
2. **Cross-Bleeding dei Pesi Vertice su Pose Flesse**:
   - Quando il rigger legacy impiega il calcolo delle distanze coniche segmentali o l'heat weighting nativo di Blender su braccia flesse (es. mani sui fianchi), fino al 34% dei vertici del torace riceve pesi non nulli sull'avambraccio (`LeftLowerArm`), provocando la deformazione dello sterno quando il braccio si muove.
3. **Mancanza di Mappe Normal / Metallic / Roughness su FBX**:
   - Il materiale generato dalla pipeline include unicamente la mappa colore albedo diffusa (`Principled BSDF Base Color`). Le texture esportate in FBX non contengono mappe normali o parametri di roughness/metallic complessi, che devono essere ricreati manualmente nello shader graph di Unity.
4. **Vincolo T-Pose per Avatar Humanoid Unity**:
   - Unity richiede rigorosamente una T-pose canonica per configurare un Avatar Humanoid senza distorsioni di retargeting. Le mesh generate in pose A-pose, braccia flesse o pose asimmetriche possono fallire la configurazione automatica dell'Avatar in Unity o richiedere l'uso del rig Generic.
