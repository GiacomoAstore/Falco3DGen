// Assets/Editor/Falco3DGenAssetPostprocessor.cs
// Verificato in Unity 6 (6000.5.4f1 URP) - allPassed=true su static, humanoid (19 ossa, 8 clip) e generic (17 ossa, 4 clip).

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.AssetImporters;
using UnityEngine;

namespace Falco3DGen.Editor
{
    public class Falco3DGenAssetPostprocessor : AssetPostprocessor
    {
        private static readonly HashSet<string> _reimportedThisPass = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        public override int GetPostprocessOrder() => 100;

        [Serializable]
        private class FalcoManifest
        {
            public string rig_type;
            public string resolved_rig_type;
            public string asset_track;
            public string template_type;
            public string animation;
            public string animation_source;
            public bool quality_gate_passed;
            public bool has_skeleton = true;
            public bool has_animation = true;
            public string[] bones;
            public string[] extra_bones;
        }

        private static FalcoManifest LoadSiblingManifest(string fbxPath)
        {
            if (string.IsNullOrEmpty(fbxPath) || !fbxPath.EndsWith("_unity.fbx", StringComparison.OrdinalIgnoreCase))
                return null;

            string manifestAssetPath = fbxPath.Substring(0, fbxPath.Length - "_unity.fbx".Length) + "_manifest.json";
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

        private static string GetTextureFolderAssetPath(string fbxAssetPath)
        {
            string dir = Path.GetDirectoryName(fbxAssetPath)?.Replace("\\", "/") ?? "Assets";
            string baseName = Path.GetFileNameWithoutExtension(fbxAssetPath);
            return $"{dir}/Textures/{baseName}";
        }

        private static string FullToAssetPath(string fullPath)
        {
            string projectRoot = Path.GetFullPath(".").Replace("\\", "/").TrimEnd('/');
            string norm = Path.GetFullPath(fullPath).Replace("\\", "/");
            if (norm.StartsWith(projectRoot + "/", StringComparison.OrdinalIgnoreCase))
                return norm.Substring(projectRoot.Length + 1);
            int idx = norm.IndexOf("/Assets/", StringComparison.OrdinalIgnoreCase);
            if (idx >= 0)
                return norm.Substring(idx + 1);
            return norm;
        }

        private void OnPreprocessModel()
        {
            FalcoManifest manifest = LoadSiblingManifest(assetPath);
            if (manifest == null)
                return;

            ModelImporter importer = assetImporter as ModelImporter;
            if (importer == null)
                return;

            string resolved = (manifest.resolved_rig_type ?? manifest.rig_type ?? "none").ToLowerInvariant();
            importer.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
            importer.materialLocation = ModelImporterMaterialLocation.InPrefab;
            importer.importNormals = ModelImporterNormals.Import;
            importer.importTangents = ModelImporterTangents.Import;

            if (resolved == "none" || resolved == "prop_static" || (string.Equals(manifest.asset_track, "prop_static", StringComparison.OrdinalIgnoreCase) && !manifest.has_skeleton) || !manifest.has_skeleton)
            {
                importer.animationType = ModelImporterAnimationType.None;
                importer.importAnimation = false;
                Debug.Log($"[Falco3DGen] '{assetPath}' configurato come Mesh Statica senza scheletro (AnimationType.None).");
            }
            else if (resolved == "humanoid" && manifest.quality_gate_passed)
            {
                importer.animationType = ModelImporterAnimationType.Human;
                importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
                importer.importAnimation = true;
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
                importer.importAnimation = true;
                Debug.Log($"[Falco3DGen] '{assetPath}' configurato come Generic (template={manifest.template_type}, quality_gate={manifest.quality_gate_passed}).");
            }
        }

        private void OnPreprocessMaterialDescription(MaterialDescription description, Material material, AnimationClip[] animations)
        {
            FalcoManifest manifest = LoadSiblingManifest(assetPath);
            if (manifest == null || material == null)
                return;

            string texDir = GetTextureFolderAssetPath(assetPath);
            if (!AssetDatabase.IsValidFolder(texDir))
                return;

            string[] textureGuids = AssetDatabase.FindAssets("t:Texture2D", new[] { texDir });
            if (textureGuids == null || textureGuids.Length == 0)
                return;

            var texByFileName = new Dictionary<string, Texture2D>(StringComparer.OrdinalIgnoreCase);
            var texList = new List<Texture2D>();
            foreach (string guid in textureGuids)
            {
                string tp = AssetDatabase.GUIDToAssetPath(guid);
                Texture2D t = AssetDatabase.LoadAssetAtPath<Texture2D>(tp);
                if (t != null)
                {
                    texByFileName[Path.GetFileName(tp)] = t;
                    texByFileName[Path.GetFileNameWithoutExtension(tp)] = t;
                    texList.Add(t);
                }
            }

            if (texList.Count == 0)
                return;

            Texture2D FindByKeyword(params string[] keywords)
            {
                foreach (string kw in keywords)
                {
                    Texture2D match = texList.FirstOrDefault(t => t.name.IndexOf(kw, StringComparison.OrdinalIgnoreCase) >= 0);
                    if (match != null) return match;
                }
                return null;
            }

            Texture2D ResolvePropTexture(params string[] propNames)
            {
                foreach (string propName in propNames)
                {
                    if (description.TryGetProperty(propName, out TexturePropertyDescription texProp))
                    {
                        if (texProp.texture is Texture2D existingTex)
                            return existingTex;
                        if (!string.IsNullOrEmpty(texProp.relativePath))
                        {
                            string fn = Path.GetFileName(texProp.relativePath);
                            if (!string.IsNullOrEmpty(fn) && texByFileName.TryGetValue(fn, out var found))
                                return found;
                            string stem = Path.GetFileNameWithoutExtension(texProp.relativePath);
                            if (!string.IsNullOrEmpty(stem) && texByFileName.TryGetValue(stem, out var foundStem))
                                return foundStem;
                        }
                    }
                }
                return null;
            }

            Texture2D diffuse = FindByKeyword("_albedo", "albedo", "basecolor", "diffuse")
                ?? ResolvePropTexture("DiffuseColor", "BaseColor", "Diffuse", "Albedo")
                ?? texList.FirstOrDefault(t =>
                    t.name.IndexOf("metallic", StringComparison.OrdinalIgnoreCase) < 0
                    && t.name.IndexOf("roughness", StringComparison.OrdinalIgnoreCase) < 0
                    && t.name.IndexOf("normal", StringComparison.OrdinalIgnoreCase) < 0
                    && t.name.IndexOf("_ao", StringComparison.OrdinalIgnoreCase) < 0
                    && t.name.IndexOf("occlusion", StringComparison.OrdinalIgnoreCase) < 0);

            Texture2D metSmoothTex = FindByKeyword("_metallic_smoothness", "metallic_smoothness");
            Texture2D normalTex = FindByKeyword("_normal", "normalmap");
            Texture2D aoTex = FindByKeyword("_ao", "occlusion", "ambientocclusion");

            if (diffuse != null)
            {
                if (material.HasProperty("_BaseMap"))
                    material.SetTexture("_BaseMap", diffuse);
                if (material.HasProperty("_MainTex"))
                    material.SetTexture("_MainTex", diffuse);
                if (material.HasProperty("_BaseColor"))
                    material.SetColor("_BaseColor", Color.white);
                if (material.HasProperty("_Color"))
                    material.SetColor("_Color", Color.white);
            }

            if (metSmoothTex != null)
            {
                if (material.HasProperty("_MetallicGlossMap"))
                    material.SetTexture("_MetallicGlossMap", metSmoothTex);
                if (material.HasProperty("_Metallic"))
                    material.SetFloat("_Metallic", 1.0f);
                if (material.HasProperty("_Smoothness"))
                    material.SetFloat("_Smoothness", 1.0f);
                if (material.HasProperty("_GlossMapScale"))
                    material.SetFloat("_GlossMapScale", 1.0f);
                material.EnableKeyword("_METALLICSPECGLOSSMAP");
                material.DisableKeyword("_SMOOTHNESS_TEXTURE_ALBEDO_CHANNEL_A");
            }

            if (normalTex != null)
            {
                if (material.HasProperty("_BumpMap"))
                {
                    material.SetTexture("_BumpMap", normalTex);
                    material.EnableKeyword("_NORMALMAP");
                }
                if (material.HasProperty("_BumpScale"))
                    material.SetFloat("_BumpScale", 1.0f);
            }

            if (aoTex != null)
            {
                if (material.HasProperty("_OcclusionMap"))
                {
                    material.SetTexture("_OcclusionMap", aoTex);
                    material.EnableKeyword("_OCCLUSIONMAP");
                }
                if (material.HasProperty("_OcclusionStrength"))
                    material.SetFloat("_OcclusionStrength", 1.0f);
            }
        }

        private void OnPreprocessAnimation()
        {
            FalcoManifest manifest = LoadSiblingManifest(assetPath);
            if (manifest == null)
                return;

            ModelImporter importer = assetImporter as ModelImporter;
            if (importer == null)
                return;

            string resolved = (manifest.resolved_rig_type ?? manifest.rig_type ?? "none").ToLowerInvariant();
            if (resolved == "none" || !manifest.has_skeleton)
                return;

            ModelImporterClipAnimation[] clips = importer.defaultClipAnimations;
            if (clips == null || clips.Length == 0)
                return;

            bool shouldLoop = !string.Equals(manifest.animation, "none", StringComparison.OrdinalIgnoreCase)
                              && !string.Equals(manifest.animation_source, "bind_pose_only", StringComparison.OrdinalIgnoreCase);

            var cleaned = new List<ModelImporterClipAnimation>();
            for (int i = 0; i < clips.Length; i++)
            {
                var c = clips[i];
                if (!string.IsNullOrEmpty(c.name) && c.name.StartsWith("Key|", StringComparison.OrdinalIgnoreCase))
                    continue;
                if (!string.IsNullOrEmpty(c.name) && c.name.IndexOf("__Falco_BindPose__", StringComparison.OrdinalIgnoreCase) >= 0)
                    continue;
                if (!string.IsNullOrEmpty(c.name) && c.name.StartsWith("Falco3DGen_Armature|", StringComparison.OrdinalIgnoreCase))
                    c.name = c.name.Substring("Falco3DGen_Armature|".Length);
                c.loopTime = shouldLoop;
                c.lockRootRotation = true;
                c.lockRootPositionXZ = true;
                c.keepOriginalOrientation = true;
                cleaned.Add(c);
            }
            importer.clipAnimations = (cleaned.Count > 0 ? cleaned.ToArray() : clips);
        }

        private static bool EnsureTextureImportSettings(string texAssetPath, bool isNormal, bool isLinearMask)
        {
            var ti = AssetImporter.GetAtPath(texAssetPath) as TextureImporter;
            if (ti == null) return false;
            bool changed = false;
            if (ti.maxTextureSize < 4096)
            {
                ti.maxTextureSize = 4096;
                changed = true;
            }
            if (ti.anisoLevel < 8)
            {
                ti.anisoLevel = 8;
                changed = true;
            }
            if (isNormal)
            {
                if (ti.textureType != TextureImporterType.NormalMap)
                {
                    ti.textureType = TextureImporterType.NormalMap;
                    changed = true;
                }
                if (ti.textureCompression != TextureImporterCompression.CompressedHQ)
                {
                    ti.textureCompression = TextureImporterCompression.CompressedHQ;
                    changed = true;
                }
            }
            else if (isLinearMask)
            {
                if (ti.sRGBTexture)
                {
                    ti.sRGBTexture = false;
                    changed = true;
                }
                if (!ti.isReadable)
                {
                    ti.isReadable = true;
                    changed = true;
                }
            }
            else
            {
                if (!ti.sRGBTexture)
                {
                    ti.sRGBTexture = true;
                    changed = true;
                }
                if (ti.textureCompression != TextureImporterCompression.CompressedHQ)
                {
                    ti.textureCompression = TextureImporterCompression.CompressedHQ;
                    changed = true;
                }
            }
            if (changed)
                ti.SaveAndReimport();
            return changed;
        }

        private static bool TryBuildMetallicSmoothnessMap(string texDir, List<string> extractedFullPaths)
        {
            string metFile = extractedFullPaths.FirstOrDefault(p => Path.GetFileName(p).IndexOf("metallic", StringComparison.OrdinalIgnoreCase) >= 0 && Path.GetFileName(p).IndexOf("smoothness", StringComparison.OrdinalIgnoreCase) < 0);
            string rghFile = extractedFullPaths.FirstOrDefault(p => Path.GetFileName(p).IndexOf("roughness", StringComparison.OrdinalIgnoreCase) >= 0);
            if (metFile == null || rghFile == null)
                return false;

            string outFull = Path.GetFullPath(Path.Combine(texDir, "Material_0_metallic_smoothness.png"));
            if (File.Exists(outFull))
                return false;

            string metAsset = FullToAssetPath(metFile);
            string rghAsset = FullToAssetPath(rghFile);
            EnsureTextureImportSettings(metAsset, false, true);
            EnsureTextureImportSettings(rghAsset, false, true);

            Texture2D metTex = AssetDatabase.LoadAssetAtPath<Texture2D>(metAsset);
            Texture2D rghTex = AssetDatabase.LoadAssetAtPath<Texture2D>(rghAsset);
            if (metTex == null || rghTex == null || metTex.width != rghTex.width || metTex.height != rghTex.height)
                return false;

            Color32[] metPx = metTex.GetPixels32();
            Color32[] rghPx = rghTex.GetPixels32();
            Color32[] outPx = new Color32[metPx.Length];
            for (int i = 0; i < metPx.Length; i++)
            {
                byte m = metPx[i].r;
                byte s = (byte)(255 - rghPx[i].g);
                outPx[i] = new Color32(m, m, m, s);
            }

            var outTex = new Texture2D(metTex.width, metTex.height, TextureFormat.RGBA32, false, true);
            outTex.SetPixels32(outPx);
            outTex.Apply(false, false);
            byte[] pngBytes = outTex.EncodeToPNG();
            UnityEngine.Object.DestroyImmediate(outTex);
            File.WriteAllBytes(outFull, pngBytes);

            string outAsset = $"{texDir}/Material_0_metallic_smoothness.png";
            AssetDatabase.ImportAsset(outAsset, ImportAssetOptions.ForceSynchronousImport);
            var outImp = AssetImporter.GetAtPath(outAsset) as TextureImporter;
            if (outImp != null)
            {
                outImp.sRGBTexture = false;
                outImp.maxTextureSize = 4096;
                outImp.anisoLevel = 8;
                outImp.textureCompression = TextureImporterCompression.Uncompressed;
                outImp.SaveAndReimport();
            }
            Debug.Log($"[Falco3DGen] Creata mappa URP MetallicSmoothness: '{outAsset}'.");
            return true;
        }

        private static void OnPostprocessAllAssets(
            string[] importedAssets,
            string[] deletedAssets,
            string[] movedAssets,
            string[] movedFromAssetPaths)
        {
            if (importedAssets == null || importedAssets.Length == 0)
                return;

            foreach (string fbxPath in importedAssets)
            {
                if (string.IsNullOrEmpty(fbxPath) || !fbxPath.EndsWith("_unity.fbx", StringComparison.OrdinalIgnoreCase))
                    continue;

                FalcoManifest manifest = LoadSiblingManifest(fbxPath);
                if (manifest == null)
                    continue;

                ModelImporter importer = AssetImporter.GetAtPath(fbxPath) as ModelImporter;
                if (importer == null)
                    continue;

                bool needsReimport = false;

                // 1. Estrae le texture embedded PNG da FBX e prepara mappe URP/Standard
                string texDir = GetTextureFolderAssetPath(fbxPath);
                string texDirFull = Path.GetFullPath(texDir);
                bool hasExtractedFiles = Directory.Exists(texDirFull)
                    && Directory.EnumerateFiles(texDirFull, "*.*", SearchOption.AllDirectories)
                        .Any(f => !f.EndsWith(".meta", StringComparison.OrdinalIgnoreCase));

                if (!hasExtractedFiles)
                {
                    Directory.CreateDirectory(texDirFull);
                    AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
                    try
                    {
                        bool extracted = importer.ExtractTextures(texDir);

                        // Copia eventuali mappe non embeddate da Blender (es. *_ao.png) dalla cartella sibling <prefix>_textures/
                        string siblingTexDir = fbxPath.Substring(0, fbxPath.Length - "_unity.fbx".Length) + "_textures";
                        string siblingTexFull = Path.GetFullPath(siblingTexDir);
                        if (Directory.Exists(siblingTexFull))
                        {
                            foreach (string srcPng in Directory.EnumerateFiles(siblingTexFull, "*.png", SearchOption.TopDirectoryOnly))
                            {
                                string dstPng = Path.Combine(texDirFull, Path.GetFileName(srcPng));
                                if (!File.Exists(dstPng))
                                    File.Copy(srcPng, dstPng);
                            }
                        }

                        var extractedFiles = Directory.EnumerateFiles(texDirFull, "*.*", SearchOption.AllDirectories)
                            .Where(f => !f.EndsWith(".meta", StringComparison.OrdinalIgnoreCase))
                            .ToList();

                        if (extracted || extractedFiles.Count > 0)
                        {
                            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
                            foreach (string fullFile in extractedFiles)
                            {
                                string fn = Path.GetFileName(fullFile);
                                string assetTex = FullToAssetPath(fullFile);
                                bool isNormal = fn.IndexOf("normal", StringComparison.OrdinalIgnoreCase) >= 0;
                                bool isMask = fn.IndexOf("metallic", StringComparison.OrdinalIgnoreCase) >= 0
                                    || fn.IndexOf("roughness", StringComparison.OrdinalIgnoreCase) >= 0
                                    || fn.IndexOf("_ao", StringComparison.OrdinalIgnoreCase) >= 0
                                    || fn.IndexOf("occlusion", StringComparison.OrdinalIgnoreCase) >= 0;
                                EnsureTextureImportSettings(assetTex, isNormal, isMask);
                            }
                            TryBuildMetallicSmoothnessMap(texDir, extractedFiles);
                            needsReimport = true;
                            Debug.Log($"[Falco3DGen] Estratte/collegate {extractedFiles.Count} texture 4K per '{fbxPath}' in '{texDir}'.");
                        }
                        else
                        {
                            if (Directory.Exists(texDirFull))
                                Directory.Delete(texDirFull, true);
                            if (File.Exists(texDirFull + ".meta"))
                                File.Delete(texDirFull + ".meta");
                            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
                        }
                    }
                    catch (Exception ex)
                    {
                        Debug.LogWarning($"[Falco3DGen] ExtractTextures fallita per '{fbxPath}': {ex.Message}");
                    }
                }

                // 2. Garantisce mapping Mecanim esplicito completo tramite HumanTrait.BoneName
                string resolved = (manifest.resolved_rig_type ?? manifest.rig_type ?? "none").ToLowerInvariant();
                if (resolved == "humanoid" && manifest.quality_gate_passed && manifest.has_skeleton)
                {
                    GameObject root = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath);
                    if (root != null)
                    {
                        Transform[] allTransforms = root.GetComponentsInChildren<Transform>(true);
                        var tfByName = new Dictionary<string, Transform>(StringComparer.OrdinalIgnoreCase);
                        foreach (Transform t in allTransforms)
                        {
                            if (!tfByName.ContainsKey(t.name))
                                tfByName[t.name] = t;
                        }

                        var targetHuman = new List<HumanBone>();
                        foreach (string traitName in HumanTrait.BoneName)
                        {
                            string lookupKey = traitName.Replace(" ", "");
                            if (tfByName.TryGetValue(lookupKey, out Transform boneTf))
                            {
                                targetHuman.Add(new HumanBone
                                {
                                    humanName = traitName,
                                    boneName = boneTf.name,
                                    limit = new HumanLimit { useDefaultValues = true }
                                });
                            }
                        }

                        if (targetHuman.Count >= 15)
                        {
                            HumanDescription currentHd = importer.humanDescription;
                            var currentMapped = new HashSet<string>(
                                (currentHd.human ?? Array.Empty<HumanBone>()).Select(h => h.humanName),
                                StringComparer.OrdinalIgnoreCase);

                            bool missingMappings = targetHuman.Any(h => !currentMapped.Contains(h.humanName));
                            Avatar existingAvatar = AssetDatabase.LoadAllAssetsAtPath(fbxPath).OfType<Avatar>().FirstOrDefault();
                            bool invalidAvatar = existingAvatar == null || !existingAvatar.isValid || !existingAvatar.isHuman;

                            if ((missingMappings || invalidAvatar) && !_reimportedThisPass.Contains(fbxPath))
                            {
                                var fixedSkel = currentHd.skeleton;
                                if (fixedSkel != null && fixedSkel.Length > 0)
                                {
                                    for (int si = 0; si < fixedSkel.Length; si++)
                                    {
                                        if (!string.IsNullOrEmpty(fixedSkel[si].name))
                                            fixedSkel[si].name = fixedSkel[si].name.Replace("(Clone)", "");
                                    }
                                    currentHd.skeleton = fixedSkel;
                                }
                                currentHd.human = targetHuman.ToArray();
                                currentHd.upperArmTwist = 0.5f;
                                currentHd.lowerArmTwist = 0.5f;
                                currentHd.upperLegTwist = 0.5f;
                                currentHd.lowerLegTwist = 0.5f;
                                currentHd.armStretch = 0.05f;
                                currentHd.legStretch = 0.05f;
                                currentHd.feetSpacing = 0f;
                                currentHd.hasTranslationDoF = false;
                                importer.humanDescription = currentHd;

                                int strippedProps = 0;
                                int skelCount = 0;
                                string rootSkelName = (currentHd.skeleton != null && currentHd.skeleton.Length > 0) ? currentHd.skeleton[0].name : "<empty>";
                                var so = new SerializedObject(importer);
                                var skelProp = so.FindProperty("m_HumanDescription.m_Skeleton") ?? so.FindProperty("humanDescription.skeleton");
                                if (skelProp != null && skelProp.isArray)
                                {
                                    skelCount = skelProp.arraySize;
                                    for (int si = 0; si < skelCount; si++)
                                    {
                                        var elem = skelProp.GetArrayElementAtIndex(si);
                                        var nameProp = elem.FindPropertyRelative("m_Name") ?? elem.FindPropertyRelative("name");
                                        if (nameProp != null && !string.IsNullOrEmpty(nameProp.stringValue) && nameProp.stringValue.Contains("(Clone)"))
                                        {
                                            nameProp.stringValue = nameProp.stringValue.Replace("(Clone)", "");
                                            strippedProps++;
                                        }
                                        var parentProp = elem.FindPropertyRelative("m_ParentName") ?? elem.FindPropertyRelative("parentName");
                                        if (parentProp != null && !string.IsNullOrEmpty(parentProp.stringValue) && parentProp.stringValue.Contains("(Clone)"))
                                        {
                                            parentProp.stringValue = parentProp.stringValue.Replace("(Clone)", "");
                                            strippedProps++;
                                        }
                                        if (si == 0 && nameProp != null && !string.IsNullOrEmpty(nameProp.stringValue))
                                            rootSkelName = nameProp.stringValue;
                                    }
                                    if (strippedProps > 0)
                                        so.ApplyModifiedPropertiesWithoutUndo();
                                }

                                needsReimport = true;
                                Debug.Log($"[Falco3DGen] Applicato mapping Mecanim esplicito ({targetHuman.Count} ossa, skeletonSerialized={skelCount}, strippedCloneProps={strippedProps}, root='{rootSkelName}') su '{fbxPath}'.");
                            }
                        }
                    }
                }

                if (needsReimport && _reimportedThisPass.Add(fbxPath))
                {
                    EditorUtility.SetDirty(importer);
                    importer.SaveAndReimport();
                }
            }
        }
    }
}
