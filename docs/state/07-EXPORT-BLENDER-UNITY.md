# 07. Esportazione per Blender e Unity
**Data Snapshot**: 26 Novembre 2026 | **Branch**: `main`

---

## 1. Formati di File Esportati & Versioni Blender

Il sistema Falco3DGen esporta tre formati coordinati (oltre al JSON manifest per Unity Editor e alle texture PNG 4K sibling) per ciascun asset processato da [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py):
1. **glTF 2.0 Binary (`.glb`)**: Anteprima Web PBR, visualizzatore `<model-viewer>` e motori glTF nativi; l'estrazione base via `to_glb_aaa()` ([aaa_pbr_baker.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/aaa_pbr_baker.py)) e [app.py](file:///c:/Users/Utente/Downloads/Falco3DGen/app.py) utilizza di default **`250k` triangoli (`AAA High`)**, `remesh_project=0.9`, `micro_normal_strength=0.20` e `extension_webp=False` per garantire 4 texture PNG 4096×4096 lossless.
2. **Autodesk FBX (`.fbx`)**: Formato di interscambio primario per **Unity 6 (`6000.5.4f1` URP / Standard)** e motori game.
3. **Blender Project (`.blend`)**: File nativo con mesh, materiali PBR PNG 4096×4096, eventuale armatura/NLA e **scena studio HDRI completa**.

**Versioni Blender**:
- **Container Docker (`falco3d-pipeline`)**: **Blender `4.0.2` headless**, responsabile di tutto il rigging, baking NLA, esportazione `.glb`/`.fbx` e salvataggio `.blend`.
- **Host Windows (Verifica Qualitativa)**: **Blender `5.2.3 LTS`**, utilizzato per la verifica visiva di apertura `.blend`, reimportazione `.fbx` e rendering PBR Cycles/EEVEE.

Tutte le esportazioni supportano sia l'export **statico senza scheletro/animazioni** (`rig_type="none"`, opzione predefinita nella Web UI), sia l'export riggato **Umanoide** (`humanoid`, 19 ossa Mecanim base fino a **52 ossa + 5 blendshapes** con Fase E, + 8 clip), **Creatura / Non-Umanoide** (`generic` / `manual`, scheletri parametrici multi-clip) e **Prop Meccanico** (`prop_mechanical`, skinning rigido 100%).

---

## 2. Dettaglio Tecnico per Formato

### A. Pipeline Materiali PBR Lossless (`prepare_pbr_materials_for_export`)
- Prima di salvare FBX e `.blend`, [`prepare_pbr_materials_for_export`](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L201) converte gli shader importati dal `.glb`:
  - Sostituisce il nodo glTF `Separate Color` e le immagini WEBP embedded con file PNG reali **4096×4096 bit-exact**: `_export_bpy_image_as_png()` salva direttamente `bpy.types.Image` via `img.save()` evitando il drift sRGB lineare (`max_diff = 0.0`).
  - Esporta ed impacchetta separatamente (4096×4096 lossless PNG):
    - `Material_0_albedo.png` (`sRGB`, collegato a `Principled BSDF -> Base Color` senza scurimento)
    - `Material_0_normal.png` (`Non-Color`, Tangent-Space Normal Map High-Poly→Low-Poly + RNM `micro_normal_strength=0.20` da `to_glb_aaa`, collegato via `Normal Map` a `Principled BSDF -> Normal`)
    - `Material_0_metallic.png` (`Non-Color`, dal canale Blu ORM, collegato a `Metallic`)
    - `Material_0_roughness.png` (`Non-Color`, dal canale Verde ORM, collegato a `Roughness`)
    - `Material_0_ao.png` (`Non-Color`, estratta da `glTF Material Output -> Occlusion` di `to_glb_aaa`, ricollegata al node group `glTF Material Output` per preservare `occlusionTexture` in `_animated.glb`, copiata in `*_textures/` per Unity `_OcclusionMap`, e collegata con `ShaderNodeMix` (`MULTIPLY`, Factor=`0.50`, nodo `Falco3DGen_AO_Multiply`) SOLO in `setup_studio_scene_for_blend()` dopo gli export GLB/FBX).

### B. Formato Autodesk FBX (`.fbx`) & GLB Animato (`.glb`)
- **Generatore**: `bpy.ops.export_scene.fbx()` e `bpy.ops.export_scene.gltf()` in [blender_rig_pipeline.py](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py).
- **Parametri Reali di Export**:
  - `global_scale=1.0`, `apply_scale_options="FBX_SCALE_UNITS"`, **`mesh_smooth_type="FACE"`**, **`use_tspace=True`** (tangenti MikkTSpace preservate insieme alle normali custom su rotazioni `+Y→-Y` via `mesh.transform(Matrix...)`; su `.glb` attivi `export_normals=True`, `export_tangents=True` e **`export_morph=True`** a [blender_rig_pipeline.py:2678](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L2678)).
  - **Preservazione Shape Key / Blendshapes (Fase E)**: in export FBX viene impostato dinamicamente **`use_mesh_modifiers=not has_shape_keys`** (`use_mesh_modifiers=False` quando sono presenti shape key, [blender_rig_pipeline.py:2699](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L2699)) perché Blender scarterebbe altrimenti le shape key applicando i modificatori; in export GLB **`export_morph=True`** preserva i 5 morph target (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`).
  - `axis_forward="-Z"`, `axis_up="Y"` (convenzione Y-up Unity, con normalizzazione modello a `normalized_facing_axis="-Y"` in Blender).
  - Mesh statiche (`rig_type="none"`): `object_types={"MESH"}`, `bake_anim=False`, `has_skeleton=false`, `has_animation=false`.
  - Mesh riggate: `object_types={"ARMATURE", "MESH"}`, `use_armature_deform_only=True`, `add_leaf_bones=False`.
  - **Export multi-clip NLA**: per preservare tutte le NLA track anziché la sola action attiva, `arm_obj.animation_data.action` viene temporaneamente azzerata (`None`) con `bake_anim_use_nla_strips=True`, `bake_anim_use_all_actions=False`, `bake_anim_step=1.0`, `path_mode="COPY"`, `embed_textures=True`.
    - Umanoidi `all_standard`: tutte le **8 clip** (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`), sia via mocap BVH sia in fallback procedurale (`_bake_procedural_humanoid_pack`).
    - Non-umanoidi `generic` `all_standard`: **4 clip** morfologiche (`idle`, `walk`, `run`, `jump`).
- **Compatibilità Verificata**:
  - **Blender `4.0.2` (export container) & `5.2.3 LTS` (verifica host)**: **VERIFICATO (`FUNZIONA`)** — test `test_aaa_export_quality.py` (`albedo_max_diff=0.0`, `glb_has_ao=true`, `has_ao_mix=true`, `min_face_loop_dot > 0`) e reimportazione FBX su `650e17ae`, `2536cc6f` e `a38751de`.
  - **Unity 6 (`6000.5.4f1` URP)**: **VERIFICATO (`FUNZIONA`)** tramite [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md) e `Falco3DGenAssetPostprocessor.cs`:
    - Estrazione PNG + copia `*_ao.png` dalla cartella sibling `*_textures/` + sintesi `Material_0_metallic_smoothness.png` + `maxTextureSize=4096` / `anisoLevel=8` + `importTangents=Import` + filtro tracce `Key|*`.
    - Export AAA 4K (`falco3dgen_none_none_10919e28_unity.fbx`, `FalcoAAAExportVerifier`): `allPassed=true`, `Universal Render Pipeline/Lit`, `179,295` vertici/normali/tangenti, `_BaseMap`, `_BumpMap`, `_MetallicGlossMap`, `_OcclusionMap` tutti `4096×4096`.
    - **Fase E Full Rig + Blendshapes**: verificato in Unity 6 `6000.5.4f1` con **52 ossa Mecanim mappate** (`mappedHumanBones=52`: 19 base + 30 dita + `Jaw`/`LeftEye`/`RightEye`) + **5 blendshapes** (`blendShapeCount=5`: `Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`), `allPassed=true`.
    - **Fase F-lite Post-F1 (`PhaseF_F1_Unity_Humanoid_unity.fbx`)**: verificato in Unity 6 `6000.5.4f1` URP (`allPassed=true`, shader `Universal Render Pipeline/Lit`, 4×4096 `anisoLevel=8`, `208,542` vertici/normali/tangenti con `badNormals=0`, `badTangents=0`, `52` ossa + `5` blendshapes, `97,680` seam pairs con `maxSeamWeightDiff=0.0` e `maxSeamDeformedGapM=0.0`) — dettaglio completo e note tecniche in [UNITY-CHECKLIST.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/UNITY-CHECKLIST.md).
    - `650e17ae`, `2536cc6f`, `a38751de`, `131b7e24`, `16c04da3` e turnaround MV 8 clip: tutti **PASS**.

### C. Formato Progetto Blender (`.blend`) & Studio Lighting (`setup_studio_scene_for_blend`)
- Dopo l'export di `.glb` e `.fbx` (così l'FBX per Unity resta privo di luci/camere), [`setup_studio_scene_for_blend`](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/blender_rig_pipeline.py#L366) configura la scena studio prima di `pack_all_images()` + `save_as_mainfile()`:
  - **HDRI World**: impacchettamento di `assets/hdri/forest.exr` nel World shader.
  - **Illuminazione a 3 punti**: `Falco3DGen_KeyLight`, `Falco3DGen_FillLight`, `Falco3DGen_RimLight` calibrate sui bounds della mesh.
  - **Camera & Color Management**: camera `Falco3DGen_Camera` centrata sull'oggetto e trasformazione colore `AgX`.
  - **Preview Pulita NLA**: nel `.blend` con `all_standard` resta attiva una sola traccia (`walk`) evitando somme di deformazioni tra strip sovrapposte.
- **Compatibilità Verificata (Blender `5.2.3 LTS`)**:
  - Render Cycles/EEVEE diretto dei file `.blend` (`24_blender_spiderman_pbr.png`) coerente con l'anteprima Web `<model-viewer>`, tutte le immagini 4096×4096 PNG impacchettate, NLA tracks complete (`0.2403m` su Spider-Man humanoid, `0.7099m` su T-Rex).

---

## 3. Stato Storico dei Problemi di Export

0. **Doppia Normalizzazione Canonica GLB (28-11-2026)**: **RISOLTO**. Una normalizzazione yaw/pitch/roll aggiunta in `_extract_glb_impl()` veniva applicata al GLB prima del passaggio rigging, mentre Blender applicava di nuovo le stesse correzioni. La trasformazione canonica è stata rimossa dal percorso statico GLB e resta centralizzata nella pipeline Blender (`import_and_prepare_mesh()` / `mesh_matrix`), preservando l'orientamento del preview estratto e la singola trasformazione coerente mesh-ossa. Verificato in Web UI tramite generazione, estrazione statica GLB e preview interattivo; suite yaw/pitch/roll `17 PASS, 1 fixture-skip`.
**Doppio controllo orientamento statico (28-11-2026)**: **RISOLTO**. Il GLB estratto usa una matrice d'asse unica che mantiene testa sopra i piedi; gli export `rig_type="none"` disabilitano totalmente yaw/pitch/roll automatici in Blender. Manifest finale verificato con `yaw=0`, `pitch=0`, `roll=0`; frame `.blend` renderizzato verticalmente corretto (`height_z=1.5 m`, piedi Z≈0).

1. **Inversione Asse Frontale (`+Y` vs `-Y`)**: **RISOLTO** (`ADR-002` + `detect_facing_direction_vertices` + `normalized_facing_axis="-Y"`).
2. **Perdita Materiali/Colori in FBX e `.blend` (`Separate Color` + WEBP)**: **RISOLTO** con `prepare_pbr_materials_for_export` (PNG PBR 4096×4096 + rimozione nodi `Separate Color`) e `setup_studio_scene_for_blend` (HDRI + `AgX`).
3. **Export di Una Sola Animazione su FBX**: **RISOLTO** con azzeramento temporaneo di `action` prima dell'export `bake_anim_use_nla_strips=True` (`8` clip su Umanoidi `all_standard`, `4` clip su Generici `all_standard`).
3b. **Bind Pose FBX/Unity Non Coincidente con Posa REST della Mesh (Difetto 2B)**: **RISOLTO (27 Novembre 2026)** — `export_outputs()` antepone temporaneamente una traccia NLA 2-frame `__Falco_BindPose__` (tutti i `pose_bones` a identità = REST pose esatta della mesh) + `rest=True` sui `LimbNode` durante `export_scene.fbx` (così `AnimStack[0]` a `t=0` e le `Lcl` corrispondono alla bind pose della mesh sia in T-pose sia in A-pose), e [Falco3DGenAssetPostprocessor.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/Falco3DGenAssetPostprocessor.cs) la filtra in `OnPreprocessAnimation()`. Su GLB `export_rest_position_armature=True` garantisce `"Posa Base (T-Pose)"` pulita; `.blend` non contiene `__Falco_BindPose__`.
4. **Mapping Mecanim Humanoid in Unity 6 (`Required human bone not found`)**: **RISOLTO** in `Falco3DGenAssetPostprocessor.cs` usando `UnityEngine.HumanTrait.BoneName` (senza spazi) e normalizzazione `SerializedObject` dei suffissi `"(Clone)"`.
5. **Vincolo Pose Flesse / Basamenti**: resta opportuno usare `Pose -> Enforce T-Pose` in casi con arti adiacenti al torso o generazioni su piedistallo; è inoltre disponibile `--normalize_bind_pose` (opt-in) supportato dall'analisi `pose_analysis`.
6. **Fase D — Ossa Extra Umanoidi & Prop Meccanici Rigidi**:
   - Gli export Humanoid preservano tutte le ossa extra del `joints_graph` (verificato via Web UI + Unity 6 su rig 23 ossa -> `mappedHumanBones=22`, `totalTransforms=26`, twist max `15.29°`).
   - I prop meccanici (`prop_mechanical` / `mechanical_prop`) esportano verso Unity come `Generic` con pesi rigidi 100% (`nonRigidVertices=0 / 1200`).
7. **Fase E + G1 — Mani 30 Ossa Non-Distruttive, Blendshapes Facciali & Preservazione Re-Bake**:
   - Con `include_fingers=True` e `include_face_rig=True`, l'FBX imposta `use_mesh_modifiers=False` per preservare le shape key e il GLB abilita `export_morph=True`; tutti i percorsi (export manuale, 1-Click, `/api/rig_animate_export`, `/api/rebake_animation` e `--animation` default) utilizzano `all_standard` (**8 clip NLA**) e il ramo `--rebake_only` preserva integralmente `bones` (52), `finger_bones` (30), `face_bones` (3), `blendshapes` (5), `bounds` e `rig_integrity` (`clipCount=8`, `mappedBones=52`, `allPassed=true` in Unity 6 `6000.5.4f1`).

---

## 4. Destinazione Unica & Struttura per Modello: `exports/<nome_modello>/{unity,blender}/`

Tutti i file esportati dalla pipeline risiedono rigorosamente ed **esclusivamente nella cartella `exports/` del progetto** (`C:\Users\Utente\Downloads\Falco3DGen\exports`), organizzati in una sottocartella dedicata al nome del modello inserito nella modale obbligatoria prima dell'export (con auto-suffisso `_v2`, `_v3`, ... in caso di omonimia):
- **`exports/<nome_modello>/unity/`**: pacchetto autosufficiente copia-incolla per Unity (`<nome>_unity.fbx`, `<nome>_manifest.json`, `<nome>_textures/`).
- **`exports/<nome_modello>/blender/`**: pacchetto autosufficiente per Blender (`<nome>_blender.blend`, `<nome>_animated.glb`, `<nome>_manifest.json`, `<nome>_textures/`).

È tassativamente vietato da regola di progetto copiare, trasferire o disperdere automaticamente file in cartelle esterne (quali cartelle di progetti Unity esterni, Desktop o cartella Downloads di sistema). Il prelievo dei file è a gestione esclusiva dell'utente.

---

## 5. Telemetria Baker & Quality Gate nei Manifest (`*_manifest.json`) — Fase F3

Entrambi i manifest generati in `exports/<nome>/unity/<nome>_manifest.json` ed `exports/<nome>/blender/<nome>_manifest.json` propagano i metadati dal sidecar `<glb>.meta.json` prodotto durante l'estrazione ([rig_and_animate.py:85](file:///c:/Users/Utente/Downloads/Falco3DGen/falco3dgen/utils/rig_and_animate.py#L85)), senza mai omettere silenziosamente la perdita di qualità:

| Campo Manifest | Valori Tipici (Sidecar Presente) | Valore con Sidecar Scaduto/Assente | Significato |
| :--- | :--- | :--- | :--- |
| `extraction_report` | Oggetto telemetry (`schema_version`, `glb_filename`, `created_at`, `baker_tier`, `degraded`, `oom_retried`, `texture_size_requested`, `texture_size_used`, `remesh_used`, `topology_sanitized`, `normal_source`, `ao_source`, `fallback_reason`, `fault_injected`, `quality_gate`) | `"unavailable"` | Report completo di estrazione (incl. `oom_retried`, `remesh_used`, `topology_sanitized`, `fault_injected` annidati) o marcatura esplicita di indisponibilità. |
| `extraction_report_reason` | *(omesso)* | `"sidecar .meta.json scaduto o non trovato"` | Motivo esplicito dell'indisponibilità del report (es. scadenza TTL 30m in `tmp/`). |
| `baker_tier` | `"tier1_aaa_full"`, `"tier2_aaa_oom_2048"`, `"tier2_aaa_no_remesh"`, `"tier3_ovoxel_fallback"` | `"unavailable"` | Tier effettivo del baker utilizzato per la mesh/texture. |
| `degraded` | `false` (Tier 1) \| `true` (Tier 2/3) | `null` | Stato di degrado rispetto al profilo AAA 4K (`null` = indeterminato per assenza sidecar). |
| `texture_size_requested` / `texture_size_used` | Es. `4096` / `4096` oppure `4096` / `2048` | `null` / `null` | Confronto tra risoluzione PBR richiesta e risoluzione effettiva. |
| `normal_source` / `ao_source` | `"aaa_high_to_low_rnm"` / `"aaa_geometric_cavity_dog"` (o `"fallback_albedo_approx"` / `"none"` in Tier 3) | `"unavailable"` / `"unavailable"` | Origine della Normal Map tangente e della Cavity AO. |
| `baker_fallback_reason` | `null` (Tier 1) \| stringa motivo degrado baker | `"sidecar .meta.json scaduto o non trovato"` | Motivazione tecnica di fallback/retry baker o assenza sidecar. |
| `fallback_reason` | `null` \| motivo fallback rig / integrità (eredita `baker_fallback_reason` se valorizzato; su override forzato + fallimento `rig_integrity` riporta esplicitamente i codici errore e il suggerimento auto) | `null` (o eventuale motivo fallback rig) | Motivo fallback di rigging/estrazione. |
| `quality_gate` | `{passed, status, warnings, errors, vertex_count, triangle_count, zero_area_faces, nan_or_inf_count, uv_present, textures}` | *(omesso)* | Esito del quality gate statico eseguito sul GLB prima della scrittura su disco. |
| `rig_integrity` | `{passed, status, errors, warnings, metrics: {evaluated_action, worst_frame, p95_stretch, p99_stretch, max_stretch, edges_over_2x_pct, edges_over_5x_pct, edges_over_10x_count, head_arm_bleed_pct, ankle_separation_pct, leg_components_below_25pct, max_leg_component_lr_split_pct, max_peripheral_surface_dist_pct}}` | `{passed: true, status: "not_applicable", ...}` (solo statico/`prop`) | Controllo post-skinning/animazione **Fase G0b** (`compute_rig_deformation_integrity`): se `passed=false`, forza `quality_gate_passed=false`. |
| `morphology_detection` | `{branch, policy, forced_override?, auto_recommended_rig_type?, pinned_limbs?, auto_warnings?, pose_analysis, quality_gate_passed, requires_skeleton_editor}` | *(sempre presente su rig)* | Esito del router morfologico: in modalità `force_humanoid` (`forced_override=true`) preserva onestamente `pose_analysis`, `auto_warnings` e `requires_skeleton_editor` dell'auto-analisi. |
