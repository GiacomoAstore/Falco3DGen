# Unity 3D Import & Rigging Checklist (`VERIFICATO`)

> [!NOTE]
> **STATO: VERIFICATO (19–26 Novembre 2026 — Branch `main`)** — Importazione FBX, materiali PBR 4K bit-exact + Cavity AO URP (`_albedo`, `_normal`, `_metallic_smoothness`, `_ao` -> `_OcclusionMap`), tangenti MikkTSpace, mappatura `Humanoid` Mecanim (`19` ossa base + Fase E **`52` ossa** con 30 dita non-distruttive e `Jaw`/`LeftEye`/`RightEye` + **5 blendshapes**), `Generic` non-umanoidi/meccanici, mesh statiche (`AnimationType.None`) e pacchetti Multi-View da **8 clip NLA** validati automaticamente in **Unity 6 (`6000.5.4f1` URP)** (`allPassed=true`) e in **Blender 5.2.3 LTS**.

---

## 1. Convenzioni di Export FBX da Falco3DGen

Ogni export verso Unity produce nella cartella `exports/` una coppia coordinata:
- `<prefix>_unity.fbx` (`-Z` Forward, `+Y` Up, `FBX_SCALE_UNITS`, `mesh_smooth_type="FACE"`, `use_tspace=True` MikkTSpace tangents, `add_leaf_bones=False`, `bake_anim_use_nla_strips=True`, `bake_anim_use_all_actions=False`, texture PNG PBR 4096×4096 bit-exact embeddate + cartella sibling `<prefix>_textures/` inclusa `*_ao.png`)
- `<prefix>_manifest.json` contenente:
  - `rig_type`: `"none"` | `"auto"` | `"humanoid"` | `"generic"` | `"manual"` | `"prop"`
  - `resolved_rig_type`: `"none"` | `"humanoid"` | `"generic"` | `"prop"`
  - `template_type`: `"none"` | `"humanoid"` | `"quadruped"` | `"bird"` | `"biped_nonhuman"` | `"serpent_fish"` | `"generic_tree"` | `"prop"`
  - `has_skeleton`: `true` / `false` (`false` per export statici di default)
  - `has_animation`: `true` / `false` (`false` quando l'animazione è disattivata)
  - `quality_gate_passed`: `true` / `false`
  - `animation`: `"none"` | `"all_standard"` | singolo preset (`"idle"`, `"walk"`, `"run"`, `"jump"`, `"crouch"`, `"combat"`, `"wave"`, `"spin"`)
  - `clips_baked`: elenco clip effettivamente esportate (es. 8 clip per `humanoid` + `all_standard`, 4 clip per `generic` + `all_standard`)
  - `animation_source`: `"mocap_bvh"` | `"generic_*"` | `"bind_pose_only"` | `"static_mesh"`
  - `bones`: elenco ordinato dei nomi ossa (`[]` per mesh statiche).

---

## 2. Risultati Verificati in Unity 6 (`6000.5.4f1` URP) & Blender 5.2.3 LTS

Suite automatizzata eseguita con `unity run` (`FalcoImportVerifier.RunVerification` su progetto isolato URP `6000.5.4f1`) e verifica Blender `5.2.3 LTS` (`tmp/verify_new_pbr_exports.py`):

| Export Verifica | Categoria / Template | Unity AnimationType | Ossa & Avatar | Materiali & Texture URP | Clip Animate Importate | Esito |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`falco3dgen_none_none_650e17ae_unity.fbx`** | Spider-Man `1536` Statico (`none`) | `None` (`NoAvatar`) | `staticMeshCount=1`, `0` ossa (`706,165` vtx) | `Material_0`, `2` (`Material_0_albedo`, `Material_0_metallic_smoothness`) | `0` (`None`) | **PASS** |
| **`falco3dgen_humanoid_all_standard_2536cc6f_unity.fbx`** | Spider-Man `1536` Umanoide forzato | `Human` (`CreateFromThisModel`) | `avatarValid=true`, `avatarIsHuman=true`, **19/19 ossa Mecanim**, `0` mancanti (`706,164` vtx) | `Material_0`, `2` (`Material_0_albedo`, `Material_0_metallic_smoothness`) | **8 clip loop** (`combat`, `crouch`, `idle`, `jump`, `run`, `spin`, `walk`, `wave` — `2.0s`, `30 FPS`, `130` curve) | **PASS** |
| **`falco3dgen_manual_all_standard_a38751de_unity.fbx`** | T-Rex `biped_nonhuman` (Studio manuale) | `Generic` (`CreateFromThisModel`) | `avatarValid=true`, `17` ossa deformanti (`735,797` vtx) | `Material_0`, `2` (`Material_0_albedo`, `Material_0_metallic_smoothness`) | **4 clip loop** (`idle`, `walk`, `jump`, `run` — `2.0s`, `30 FPS`, `180` curve) | **PASS** |
| **`falco3dgen_humanoid_walk_131b7e24_unity.fbx`** | Fase D: Umanoide Web UI 23 ossa (19 + `Jaw`, `LeftEye`, `RightEye`, `ExtraTail`) | `Human` (`CreateFromThisModel`) | `avatarValid=true`, `avatarIsHuman=true`, **`22` Mecanim mappate** (`19 + Jaw + LeftEye + RightEye`), `26` Transform totali (`ExtraTail` preservato) | PBR fixture sintetica | **`walk`** (sub-asset `Scene`): campionata 17 step via `HumanPoseHandler` (twist/spalle/anche OK) | **PASS** |
| **`falco3dgen_manual_walk_16c04da3_unity.fbx`** | Fase D: `mechanical_prop` Web UI (`asset_track=prop_mechanical`) | `Generic` (`CreateFromThisModel`) | `avatarValid=true`, `4` ossa (`RootBase`, `MainBody`, `MovablePart1`, `MovablePart2`), `nonRigidVertices=0 / 1200` | PBR fixture sintetica | **`walk`** (`generic_walk`, parti rigide oscillanti, radice statica) | **PASS** |
| **`falco3dgen_none_none_10919e28_unity.fbx`** | Stormtrooper `1536` + `NAF 1024 bf16` (`250k` AAA Baker 4K) | `None` (`NoAvatar`), `importNormals=Import`, `importTangents=Import` | `179,295` vtx / `179,295` norm / `179,295` tangenti | `Universal Render Pipeline/Lit`: **`_BaseMap`, `_BumpMap` (`NormalMap`, Scale=1), `_MetallicGlossMap`, `_OcclusionMap` (`_ao`, Strength=1)** tutti **`4096×4096`** (`anisoLevel=8`) | `0` (`None`) | **PASS** |
| **`PhaseE_Humanoid_Rig_unity.fbx`** | Fase E: Umanoide 52 ossa (19 + 30 dita non-distruttive + `Jaw`, `LeftEye`, `RightEye`) + 5 Blendshape | `Human` (`CreateFromThisModel`) | `avatarValid=true`, `avatarIsHuman=true`, **`52` Mecanim mappate** (`19 + 30 dita + 3 volto`), **`blendShapeCount=5`** (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`) | PBR 4K URP | **`walk`** (`Scene`, `1.967s`): campionata 24 step (`legacyHandDownUp90x=21.23°` su `muscles[44]/[53]*90°`, etichettato erroneamente `maxForearmTwistDeg` pre-G0; `maxShoulderDeltaDeg=45.54°`, `maxHipsDeltaDeg=6.18°`, `maxHipsBounceM=0.0002 m`) | **PASS** |
| **`RobotTurnaround_MV_unity.fbx`** | Multi-View 3 viste reali (`Front`+`Back`+`Left` `90°`, `pipeline_mv.json` `*_mv`) + 52 ossa + 5 Blendshape | `Human` (`CreateFromThisModel`) | `avatarValid=true`, `avatarIsHuman=true`, **`52` Mecanim mappate** (`30` dita + `3` volto), **`blendShapeCount=5`** (`259k` vtx) | `Material_0` PBR 4K (`_albedo`, `_ao`, `_metallic`, `_normal`, `_roughness`) | **8 clip NLA** (`combat`, `crouch`, `idle`, `jump`, `run`, `spin`, `walk`, `wave`, `0` `Key\|*`) · `walk` `legacyHandDownUp90x=20.04°` (`muscles[44]/[53]*90°`, etichettato erroneamente `maxForearmTwistDeg` pre-G0), `maxShoulderDeltaDeg=43.58°`, `maxHipsDeltaDeg=6.19°` | **PASS** |
| **`PhaseF_F1_Unity_Humanoid_unity.fbx`** | Fase F-lite post-F1 (`to_glb_aaa` sanitizzato senza `fill_holes()`, 0 facce zero-area) + Umanoide 52 ossa + 5 Blendshape *(Homer; import Unity `PASS` ma skinning difettoso poi rilevato `FAIL` in G0b da `rig_integrity`)* | `Human` (`CreateFromThisModel`), `importNormals=Import`, `importTangents=Import` | `avatarValid=true`, `avatarIsHuman=true`, **`52` Mecanim mappate** (`30` dita + `3` volto), **`blendShapeCount=5`**, **`207,146` trimesh -> `208,542` FBX/Unity** vtx (`badNormals=0`, `badTangents=0`), **`97,680` seam pairs** (`maxSeamWeightDiff=0.0`, `maxSeamDeformedGapM=0.0`) | `Universal Render Pipeline/Lit`: `_BaseMap`, `_BumpMap` (`NormalMap`), `_MetallicGlossMap`, `_OcclusionMap` tutti **`4096×4096`** (`anisoLevel=8`) | **`walk`** (24 campioni): `legacyHandDownUp90x=48.69°` (`muscles[44]/[53]*90°` = bug di indice provato, origine del picco `48.69°` non riprodotta nei run A/B), `maxShoulderDeltaDeg=26.22°`, `maxHipsDeltaDeg=0.54°`, `maxHipsBounceM=0.0245m` | **PASS** *(solo import; skinning FAIL G0b)* |

### Note Tecniche Post-F1 & Rietichettatura G0 (Split Vertici Unity & Confronto A/B Muscoli)
- **Conteggio vertici mesh Homer (`207,146` -> `208,542`) e altri run A/B (`208,316` -> `208,542`, `+226`)**:
  - Nel passaggio Quality Gate (`trimesh` post-`to_glb_aaa`: `207,146` vertici reali su `PhaseF_F1_Unity_Humanoid` / `208,316` sul run F1 A/B) → Blender/FBX (`208,313`), e all'importazione FBX in Unity (`208,542`), `ModelImporter` suddivide i vertici condivisi tra polygon loop aventi **normali custom** o **tangenti MikkTSpace / segno bitangente** divergenti (`UNIQ_UV` invariato 1:1). È il normale comportamento di Unity in import FBX per GPU skinning/shading senza artefatti sulle cuciture (`maxSeamWeightDiff=0.0`, `maxSeamDeformedGapM=0.0`).
- **Confronto A/B `F1_ON` vs `F1_OFF` (Unity 6 `6000.5.4f1`, Homer `250k`, 52 ossa, `walk` 24 campioni — *metrica storica `muscles[44]/[53]*90°` = bug di indice provato `Left/Right Hand Down-Up`*)**:
  - Con `F1_ON` (`208,060` vtx, `231,123` tri): `legacyHandDownUp90x delta = 0.0839°` (`L=0.0404°`, `R=0.0839°`, etichettato erroneamente `maxForearmTwistDeg` pre-G0; `maxShoulderDeltaDeg=27.43°`, `maxHipsBounceM=0.0228m`).
  - Con `F1_OFF` (`222,570` vtx, `237,090` tri): `legacyHandDownUp90x delta = 0.0853°` (`L=0.0419°`, `R=0.0853°`, `maxShoulderDeltaDeg=27.42°`, `maxHipsBounceM=0.0229m`).
  - Scarto **`Δ = 0.0014°`**: conferma che F1 non altera i muscoli Humanoid; sul picco isolato `48.69°` di `PhaseF_F1_Unity_Humanoid` vale **"bug di indice provato (`muscles[44]/[53]*90°`), origine non riprodotta"**. Inoltre `PhaseF_F1_Unity_Humanoid` pur ottenendo `PASS` sull'importazione Unity presenta **skinning difettoso** (rilevato successivamente dal gate `rig_integrity` FAIL di Fase G0b).

### Verifica Fase G0 — Verificatore Corretto (`HumanTrait.MuscleName`) su 7 Modelli (`6000.5.4f1`)

Eseguita con [test_phase_g0_unity_metrics.ps1](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/test_phase_g0_unity_metrics.ps1) + [FalcoPhaseGUnityVerifier.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/FalcoPhaseGUnityVerifier.cs) + [Falco3DGenAssetPostprocessor.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/Falco3DGenAssetPostprocessor.cs) (protocollo 2-Pass con ricerca per nome esatto `HumanTrait.MuscleName`, zero indici fissi, hard-fail se `!avatar.isHuman`):

| Modello (52 ossa, `walk`) | `avatarValid` / `avatarHuman` | `mappedBones` / `clips` | `Forearm Twist In-Out` `[43]/[52]` (max \|deg\| / Δ da bind) | `Hand Down-Up` `[44]/[53]` (max \|deg\| / Δ da bind) | `legacyHandDownUp90x` (`[44]/[53]*90°`) | `ShoulderΔ` / `HipsΔ` / `Bounce` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`PhaseF_F1_Unity_Humanoid`** *(Homer Web UI)* | `true` / `true` | `52` / `1` | `20.48°` / `3.15°` (`L=18.53→20.48°`) | `0.08°` / `0.07°` | `0.09°` | `44.10°` / `6.20°` / `0.0290m` |
| **`BronzeKnight_BrowserTest`** *(Cavaliere Web UI)* | `true` / `true` | `52` / `1` | `5.62°` / `0.74°` | `0.05°` / `0.03°` | `0.05°` | `44.37°` / `6.19°` / `0.0301m` |
| **`RobotTurnaround_MV_290096`** *(Robot MV 8 clip)* | `true` / `true` | `52` / **`8`** | `16.33°` / `11.29°` | `0.25°` / `0.39°` | `0.29°` | `43.58°` / `6.19°` / `0.0307m` |
| **`Paperino_52`** *(Umanoide A-pose/avanti)* | `true` / `true` | `52` / `1` | **`96.16°` / `69.26°`** (`L bind=118.68°`, `R max=3.94°`) | **`11.22°` / `12.06°`** | `12.62°` | `73.54°` / `6.18°` / `0.0361m` |
| **`CanonTPose_52`** *(Fixture T-pose)* | `true` / `true` | `52` / `1` | `11.52°` / `5.91°` | `0.14°` / `0.12°` | `0.16°` | `43.51°` / `6.18°` / `0.0330m` |
| **`CanonAPose_52`** *(Fixture A-pose)* | `true` / `true` | `52` / `1` | `9.60°` / `4.46°` | `0.08°` / `0.11°` | `0.10°` | `43.50°` / `6.18°` / `0.0330m` |
| **`OrientAsym_52`** *(Fixture asimmetrica)* | `true` / `true` | `52` / `1` | `9.83°` / `5.17°` | `0.15°` / `0.12°` | `0.16°` | `44.99°` / `6.18°` / `0.0326m` |

> [!NOTE]
> La verifica `G0` evidenzia immediatamente un'anomalia asimmetrica reale su **`Paperino_52`** (`Left Forearm Twist In-Out = 96.16°`, `Δ = 69.26°`, `Left Arm Down-Up bind = +34.62°` vs `Right = -28.77°`), mascherata dal vecchio indice errato (`12.62°`): in **G2a-1** la causa primaria è risultata essere il mancato rispetto di `up_axis="Y"` glTF (`rig_engine="legacy_bbox"` silenzioso). Con il solo fix `G2a-1` (`rig_engine="v2"`), `Paperino` scende in Unity 6 (`6000.5.4f1`) a **`Left Forearm Twist bind = -8.40°` (`max 14.91°`, `HandDownUp = 0.55°`)**; inoltre [test_phase_g0_unity_metrics.ps1](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/test_phase_g0_unity_metrics.ps1) esegue i progetti temporanei in `$env:TEMP` (fuori dal GC `/app/tmp`).

> [!IMPORTANT]
> **Nota Metodologica Post-Difetto 2B**: i valori assoluti di `Forearm Twist bind` nella tabella `G0` / `G2a-1` qui sopra erano misurati su una **bind pose non corretta** (Unity valutava `AnimStack[0]` = `idle` a `t=0`, mettendo le braccia in A-pose anche sui modelli T-pose). I **confronti relativi prima/dopo** (`Paperino 118.68° -> -8.40°`) restano validi; la tabella seguente riporta le **nuove baseline assolute post-2B** misurate sul vero REST pose (`__Falco_BindPose__` come `AnimStack[0]`, filtrata da `Falco3DGenAssetPostprocessor.cs`).

#### Rimisurazione Baseline Post-Difetto 2B (`6000.5.4f1`, `__Falco_BindPose__`)
- **Bind Pose `Animator.enabled = false` (Unity 6)**: `BronzeKnight` `-0.53°` (`52` ossa, `8` clip), `CanonTPose` `-1.98°` (`19` ossa, `8` clip), `CanonAPose` `-43.06°` (`19` ossa, `8` clip, A-pose preservata senza forzatura a T).

| Modello | `mappedBones` / `clips` | `Forearm Twist Bind L / R` (vero REST) | `TwistMax` (`Δ` da bind) | `HandDownUp` (`max \|deg\|`) | Nota |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`BronzeKnight`** | `52` / `8` | `2.46°` / `2.46°` | `5.62°` (`3.17°`) | `0.05°` | T-pose preservata (`-0.53°`) |
| **`CanonTPose`** | `19` / `8` | `0.22°` / `0.22°` | `3.73°` (`3.51°`) | `0.06°` | T-pose preservata (`-1.98°`) |
| **`CanonAPose`** | `19` / `8` | `75.49°` / `75.49°` | `3.92°` (`71.91°`) | `0.09°` | Roll A-pose di rest esposto (`→ G3`) |
| **`OrientAsym`** | `20` / `8` | `75.36°` / `75.36°` | `3.61°` (`78.97°`) | `0.04°` | Roll A-pose di rest esposto (`→ G3`) |
| **`RobotMV`** | `52` / `8` | `-40.59°` / `-40.59°` | `16.33°` (`56.92°`) | `0.25°` | Roll A-pose di rest esposto (`→ G3`) |
| **`Homer`** | `52` / `1` | `-70.27°` / `-110.11°` | `55.58°` (`125.85°`) | `10.43°` | Yaw `-35°` + roll asimmetrico esposto (`→ G2a-2/G3`) |
| **`Paperino`** | `19` / `8` | `-20.42°` / `139.24°` | `22.45°` (`146.69°`) | `0.10°` | Roll REST destro `139.24°` esposto (`→ G2b/G3`) |

### Prova Clip Humanoid Applicata in Unity 6 (`6000.5.4f1`) — Muscoli Polso/Spalle/Anche (Fase E)

Eseguita in Unity 6 `6000.5.4f1` URP (`FalcoPhaseEHumanoidVerifier.RunVerification` in `tmp/Falco3DGenVerify`, `allPassed=true`, `errors=[]`) su `exports/PhaseE_Humanoid_Rig/unity/PhaseE_Humanoid_Rig_unity.fbx` generato dalla Web UI Chrome (`tests/test_phase_e_chrome_e2e.js`, `0` errori console/JS, `178,964` vertici non modificati con `refine_hands=false`):

| Distretto / Metrica Unity 6 (`6000.5.4f1`) | Valore Misurato Unity 6 | Esito |
| :--- | :--- | :--- |
| **Avatar & Ossa Mecanim (`HumanTrait.BoneName`)** | `mappedHumanBones=52` (`mappedFingerBones=30` 3 falangi/dito, `mappedFaceBones=3`: `Jaw`, `LeftEye`, `RightEye`) | **PASS** |
| **Blendshapes (`SkinnedMeshRenderer.sharedMesh`)** | `blendShapeCount=5` (`Blink_L`, `Blink_R`, `JawOpen`, `Smile`, `Frown`) | **PASS** |
| **`Hand Down-Up` storico (`muscles[44]/[53]*90°`, etichettato twist pre-G0)** | `21.23°` (`walk` 24 campioni) | **PASS** |
| **Spalle (`LeftShoulder`/`RightShoulder`/`LeftUpperArm`)** | `maxShoulderDeltaDeg = 45.54°` | **PASS** |
| **Anche / Bacino (`Hips`)** | `maxHipsDeltaDeg = 6.18°`, `maxHipsBounceM = 0.0002 m` | **PASS** |

### Prova Clip Humanoid Applicata in Unity 6 (`6000.5.4f1`) — Twist, Spalle, Anche (Fase D)

Eseguita con `unity run` (`FalcoPhaseDVerifier.RunVerification` su `6000.5.4f1` isolato in `tmp/Falco3DGenVerify`, report completo `allPassed=true`, `count=2`, `errors=[]`) campionando la clip `walk` esportata dalla Web UI Chrome (`falco3dgen_humanoid_walk_131b7e24_unity.fbx`, sub-asset clip `Scene`) tramite `AnimationMode.SampleAnimationClip` + `HumanPoseHandler`:

| Distretto / Metrica Humanoid (`HumanTrait.MuscleName`) | Valore Misurato Unity 6 | Esito / Soglia |
| :--- | :--- | :--- |
| **Ossa Avatar & Gerarchia** | `mappedHumanBones=22` (19 corpo + `Jaw`, `LeftEye`, `RightEye`), `totalTransforms=26` (`ExtraTail` preservato) | **PASS** (`>= 19`) |
| **Anche (`Hips`)** | Rimbalzo verticale `0.0324 m`, Yaw `1.3294°`, UpperLeg `Front-Back` L/R `47.9751°` / `47.9758°` | **PASS** (`>= 5°`, nessuna inversione) |
| **Spalle & Braccia (`Shoulder`/`UpperArm`)** | `Shoulder Down-Up` L/R `0.0001°` / `0.0001°`, `Arm Front-Back` L/R `43.8158°` / `43.6877°`, `Arm Down-Up` `9.2138°` / `9.1931°` | **PASS** (`>= 3°`, clavicole stabili) |
| **Twist Massimi (`|Twist In-Out|`)** | UpperArm `15.2858°`, Forearm `10.1595°`, UpperLeg `0.2517°`, LowerLeg `0.1437°` (`0` NaN/Inf) | **PASS** (`< 75°`, zero collassi) |

---

## 3. Checklist di Verifica in Unity Editor

### A. Mesh Statiche (`resolved_rig_type == "none"` o `has_skeleton == false`)
- [x] **Rig Tab -> Animation Type**: `None` (`Avatar Definition = No Avatar`), 0 `SkinnedMeshRenderer`, 1 `MeshFilter`/`MeshRenderer` (`650e17ae`).
- [x] **Materiali & Texture**: estrazione automatica texture PNG e composizione `Material_0_metallic_smoothness` collegato allo shader URP/Lit.

### B. Modelli Umanoidi (`resolved_rig_type == "humanoid"`)
- [x] **Rig Tab -> Animation Type**: impostato su **`Humanoid`** con `Avatar Definition = Create From This Model`.
- [x] **Avatar Configuration (19 Ossa Mecanim + Ossa Extra Face/Tail)**: tutte e **19 le ossa** mappate automaticamente via `HumanTrait.BoneName` (`2536cc6f`, `missingRequiredMecanimBones: []`), più supporto alle ossa faciali (`Jaw`, `LeftEye`, `RightEye` -> `22` trait) ed extra gerarchici (`ExtraTail`) senza scarto (`131b7e24`):
  - Centro: `Hips`, `Spine`, `Chest`, `Neck`, `Head` (+ opzionali `Jaw`, `LeftEye`, `RightEye`)
  - Braccio Sx/Dx: `LeftShoulder`/`RightShoulder`, `LeftUpperArm`/`RightUpperArm`, `LeftLowerArm`/`RightLowerArm`, `LeftHand`/`RightHand`
  - Gamba Sx/Dx: `LeftUpperLeg`/`RightUpperLeg`, `LeftLowerLeg`/`RightLowerLeg`, `LeftFoot`/`RightFoot`
- [x] **Pacchetto Clip Completo (`all_standard`) & Prova Muscolare**: importate tutte e **8 le clip Mecanim** in loop (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`) e verificati muscoli `walk` su `HumanPoseHandler` (`131b7e24`).
- [ ] *Nota visiva su pose con braccia chiuse al busto*: su `2536cc6f` in Web UI/animazione `walk`, l'avambraccio destro adiacente al busto mostra una leggera pinzatura di skinning locale (nota qualitativa; nessuna rottura in importazione Blender/Unity).

### C. Modelli Non-Umanoidi / Creature (`resolved_rig_type == "generic"`)
- [x] **Rig Tab -> Animation Type**: **`Generic`** (`a38751de`, `biped_nonhuman`, 17 ossa).
- [x] **Animazioni Morfologiche**: tutte e **4 le clip** (`idle`, `walk`, `run`, `jump`) importate con `isLooping=true` e `180` curve ciascuna.

### D. Oggetti Rigidi & Prop Meccanici (`prop_static`, `prop_mechanical`, `prop`)
- [x] **Prop Statici (`prop_static` / `none`)**: `AnimationType.None`, esportazione mesh pura senza ossa.
- [x] **Prop Meccanici (`prop_mechanical` / `mechanical_prop`)**: **`Generic`** con skinning rigido 100% (1 influenza per vertice, `nonRigidVertices=0 / 1200` su `16c04da3`, `4` ossa `RootBase`, `MainBody`, `MovablePart1`, `MovablePart2`).

---

## 4. Script Editor Unity Automatico Verificato (`Falco3DGenAssetPostprocessor.cs`)

Copiare questo script in `Assets/Editor/Falco3DGenAssetPostprocessor.cs` nel proprio progetto Unity (URP / Standard). Lo script:
1. Legge `*_manifest.json` adiacente a `*_unity.fbx` e imposta `None`, `Human` o `Generic`.
2. Estrae le texture PNG embeddate, costruisce `Material_0_metallic_smoothness.png` (`Metallic` in R/G/B, `1 - Roughness` in Alpha) e collega Albedo/Metallic/Normal al materiale.
3. Applica esplicitamente tutte le ossa Mecanim usando **`UnityEngine.HumanTrait.BoneName`** (senza spazi: `"LeftUpperLeg"`, `"LeftShoulder"`, ecc.) e rimuove eventuali suffissi spuri `"(Clone)"` da `m_HumanDescription.m_Skeleton` tramite `SerializedObject`.
4. Imposta `loopTime = true` sulle clip di animazione non statiche.

Copia canonica unica nel repository: [tests/unity/Falco3DGenAssetPostprocessor.cs](file:///c:/Users/Utente/Downloads/Falco3DGen/tests/unity/Falco3DGenAssetPostprocessor.cs) (copiare questo file in Assets/Editor/Falco3DGenAssetPostprocessor.cs nel progetto Unity; gestisce None/Human/Generic, texture PBR 4K + _OcclusionMap e filtra le clip Key|* e __Falco_BindPose__).

