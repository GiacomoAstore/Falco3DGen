# Unity 3D Import & Rigging Checklist (`NON VERIFICATO`)

> [!IMPORTANT]
> **STATO: NON VERIFICATO** — Unity Editor e il compilatore Mono/IL2CPP C# non sono installati nell'ambiente di sviluppo/CI locale. Tutte le verifiche riportate in questa checklist e nello script `Pixal3DAssetPostprocessor.cs` devono essere validate direttamente all'interno di Unity Editor (consigliato Unity 2022.3 LTS o Unity 6).

---

## 1. Convenzioni di Export FBX da Falco3DGen

Ogni export verso Unity produce nella cartella `exports/` una coppia coordinata:
- `<prefix>_unity.fbx` (`-Z` Forward, `+Y` Up, `FBX_SCALE_UNITS`, `add_leaf_bones=False`, texture PBR embeddate)
- `<prefix>_manifest.json` contenente:
  - `resolved_rig_type`: `"humanoid"` | `"generic"` | `"prop"`
  - `template_type`: `"humanoid"` | `"quadruped"` | `"bird"` | `"biped_nonhuman"` | `"serpent_fish"` | `"generic_tree"` | `"prop"`
  - `quality_gate_passed`: `true` / `false`
  - `animation_source`: `"mocap_bvh"` | `"generic_*"` | `"bind_pose_only"` | `"procedural_fallback"`
  - `bones`: elenco ordinato dei nomi ossa (il primo elemento è il root bone).

---

## 2. Checklist di Accettazione Manuale in Unity Editor (`NON VERIFICATO`)

### A. Modelli Umanoidi (`resolved_rig_type == "humanoid"`)
- [ ] **Rig Tab -> Animation Type**: verificare che l'importer sia impostato su **`Humanoid`** con `Avatar Definition = Create From This Model`.
- [ ] **Avatar Configuration (19 Ossa Mecanim)**: cliccare *Configure...* e verificare che tutte e **19 le ossa richieste** siano mappate in verde senza warning di orientamento:
  - Centro: `Hips`, `Spine`, `Chest`, `Neck`, `Head`
  - Braccio Sx/Dx: `LeftShoulder`/`RightShoulder`, `LeftUpperArm`/`RightUpperArm`, `LeftLowerArm`/`RightLowerArm`, `LeftHand`/`RightHand`
  - Gamba Sx/Dx: `LeftUpperLeg`/`RightUpperLeg`, `LeftLowerLeg`/`RightLowerLeg`, `LeftFoot`/`RightFoot`
  - Verifica **Pose -> Enforce T-Pose** nell'Avatar Configurator: verificare che non ci siano rotazioni anomale dei polsi o torsioni dei gomiti/piedi.
- [ ] **Clip & Retargeting Mecanim**:
  - Applicare una clip generata (`walk`, `run`, `jump`, **`crouch`**) oppure le 5 clip incluse nel pacchetto **`all_standard`** (`idle_action`, `walk_action`, `run_action`, `jump_action`, `crouch_action`) a un `AnimatorController` di test.
  - Applicare inoltre una clip Humanoid esterna di Unity Starter Assets / Mixamo sull'Avatar appena generato per verificare il retargeting bidirezionale Mecanim.
- [ ] **Ispezione Deformazioni & Twist**:
  - Controllare in Game/Scene view assenza di strappi o collassi ("candy-wrapper twist") su **spalle**, **gomiti**, **anche**, **ginocchia** e zona inguinale (`Paperino` / A-pose / T-pose).
  - Verificare `0` mesh clippata tra braccia e torace su clip `crouch` e `idle`.

### B. Modelli Non-Umanoidi / Creature (`resolved_rig_type == "generic"`)
- [ ] **Rig Tab -> Animation Type**: verificare che sia impostato su **`Generic`** (MAI forzato a `Humanoid`).
- [ ] **Root Node**: verificare che `Root node` punti alla radice corretta dello scheletro generato (`Pelvis` per quadrupedi/uccelli/bipedi non umani, `HeadRoot` per serpenti/pesci, `RootCore` per generic tree).
- [ ] **Animazioni Morfologiche**: riprodurre le clip esportate (`idle`, `walk`, `run`, `jump`) o verificare posa neutra coerente per `none`, controllando che eventuali ossa extra aggiunte nell'editor (es. coda, orecchie, ali) deformino senza influenzare vertici distanti.

### C. Oggetti Rigidi (`resolved_rig_type == "prop"`)
- [ ] **Rig Tab -> Animation Type**: impostato su **`Generic`** (con `Root`/`Pivot` alla base `Z=0`) o **`None`** se statico.
- [ ] Controllare che il pivot del prefab poggi esattamente sul pavimento (`y = 0`).

---

## 3. Script Editor Unity Automatico (`Pixal3DAssetPostprocessor.cs` — `NON VERIFICATO`)

Copiare il seguente script in `Assets/Editor/Pixal3DAssetPostprocessor.cs` dentro il progetto Unity. Lo script intercetta i file `*_unity.fbx` importati, legge il file `*_manifest.json` adiacente e imposta automaticamente `Humanoid`, `Generic` o `None` e i flag di loop sulle clip di animazione.

```csharp
// Assets/Editor/Pixal3DAssetPostprocessor.cs
// STATO: NON VERIFICATO in Unity Editor (nessun runtime Unity presente in ambiente CI/Docker).

using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace Falco3DGen.Editor
{
    public class Pixal3DAssetPostprocessor : AssetPostprocessor
    {
        [Serializable]
        private class FalcoManifest
        {
            public string rig_type;
            public string resolved_rig_type;
            public string template_type;
            public string animation;
            public string animation_source;
            public bool quality_gate_passed;
            public string[] bones;
        }

        private FalcoManifest LoadSiblingManifest()
        {
            if (string.IsNullOrEmpty(assetPath) || !assetPath.EndsWith("_unity.fbx", StringComparison.OrdinalIgnoreCase))
                return null;

            string manifestAssetPath = assetPath.Substring(0, assetPath.Length - "_unity.fbx".Length) + "_manifest.json";
            string fullPath = Path.GetFullPath(manifestAssetPath);
            if (!File.Exists(fullPath))
                return null;

            try
            {
                string json = File.ReadAllText(fullPath);
                return JsonUtility.FromJson<FalcoManifest>(json);
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"[Falco3DGen] Impossibile leggere manifest '{manifestAssetPath}': {ex.Message}");
                return null;
            }
        }

        private void OnPreprocessModel()
        {
            FalcoManifest manifest = LoadSiblingManifest();
            if (manifest == null)
                return;

            ModelImporter importer = assetImporter as ModelImporter;
            if (importer == null)
                return;

            string resolved = (manifest.resolved_rig_type ?? manifest.rig_type ?? "generic").ToLowerInvariant();
            importer.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;

            if (resolved == "humanoid" && manifest.quality_gate_passed)
            {
                importer.animationType = ModelImporterAnimationType.Human;
                importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
                Debug.Log($"[Falco3DGen] '{assetPath}' configurato come Humanoid Mecanim (quality_gate_passed=true).");
            }
            else if (resolved == "prop")
            {
                importer.animationType = ModelImporterAnimationType.Generic;
                importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
                if (manifest.bones != null && manifest.bones.Length > 0)
                    importer.sourceAvatar = null;
                Debug.Log($"[Falco3DGen] '{assetPath}' configurato come Prop (Root/Pivot).");
            }
            else
            {
                importer.animationType = ModelImporterAnimationType.Generic;
                importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
                Debug.Log($"[Falco3DGen] '{assetPath}' configurato come Generic (template={manifest.template_type}, quality_gate={manifest.quality_gate_passed}).");
            }
        }

        private void OnPreprocessAnimation()
        {
            FalcoManifest manifest = LoadSiblingManifest();
            if (manifest == null)
                return;

            ModelImporter importer = assetImporter as ModelImporter;
            if (importer == null)
                return;

            ModelImporterClipAnimation[] clips = importer.defaultClipAnimations;
            if (clips == null || clips.Length == 0)
                return;

            bool shouldLoop = !string.Equals(manifest.animation, "none", StringComparison.OrdinalIgnoreCase)
                              && !string.Equals(manifest.animation_source, "bind_pose_only", StringComparison.OrdinalIgnoreCase);

            for (int i = 0; i < clips.Length; i++)
            {
                clips[i].loopTime = shouldLoop;
                clips[i].lockRootRotation = true;
                clips[i].lockRootPositionXZ = true;
                clips[i].keepOriginalOrientation = true;
            }
            importer.clipAnimations = clips;
        }
    }
}
```
