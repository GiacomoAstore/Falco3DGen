using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEngine;

namespace Falco3DGen.Editor
{
    public static class FalcoPhaseGUnityVerifier
    {
        private static string F(float v) => v.ToString("F4", CultureInfo.InvariantCulture);
        private static string F2(float v) => v.ToString("F2", CultureInfo.InvariantCulture);

        private static int FindMuscleIndex(Dictionary<string, int> idxMap, string exactName)
        {
            if (!idxMap.TryGetValue(exactName, out int idx))
            {
                throw new InvalidOperationException(
                    $"[FalcoPhaseGUnityVerifier] HumanTrait.MuscleName missing expected muscle '{exactName}'."
                );
            }
            return idx;
        }

        private static float MuscleToDeg(int idx, float muscleVal)
        {
            float mx = HumanTrait.GetMuscleDefaultMax(idx);
            float mn = HumanTrait.GetMuscleDefaultMin(idx);
            return muscleVal >= 0f ? muscleVal * mx : muscleVal * (-mn);
        }

        public static void RunSingle()
        {
            Directory.CreateDirectory("Logs");

            string[] fbxGuids = AssetDatabase.FindAssets("t:Model", new[] { "Assets" });
            var fbxPaths = fbxGuids
                .Select(AssetDatabase.GUIDToAssetPath)
                .Where(p => p.EndsWith(".fbx", StringComparison.OrdinalIgnoreCase))
                .Distinct()
                .OrderBy(p => p)
                .ToList();

            if (fbxPaths.Count == 0)
            {
                Debug.LogError("[FalcoPhaseGUnityVerifier] No FBX found in Assets/CurrentModel");
                EditorApplication.Exit(2);
                return;
            }

            string fbxPath = fbxPaths[0];
            var importer = AssetImporter.GetAtPath(fbxPath) as ModelImporter;
            var allAssets = AssetDatabase.LoadAllAssetsAtPath(fbxPath);
            var avatar = allAssets.OfType<Avatar>().FirstOrDefault();
            var clips = allAssets
                .OfType<AnimationClip>()
                .Where(c => !c.name.StartsWith("Key|", StringComparison.OrdinalIgnoreCase)
                         && !c.name.StartsWith("__preview__", StringComparison.OrdinalIgnoreCase))
                .OrderBy(c => c.name, StringComparer.OrdinalIgnoreCase)
                .ToList();
            var rootPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath);
            int mappedBones = importer?.humanDescription.human?.Length ?? 0;

            if (avatar == null || !avatar.isValid || !avatar.isHuman || mappedBones < 19 || clips.Count == 0 || rootPrefab == null)
            {
                Debug.LogWarning($"[FalcoPhaseGUnityVerifier] Re-importing '{fbxPath}' synchronously (post-OnPostprocessAllAssets recovery)...");
                AssetDatabase.ImportAsset(fbxPath, ImportAssetOptions.ForceSynchronousImport);
                importer = AssetImporter.GetAtPath(fbxPath) as ModelImporter;
                allAssets = AssetDatabase.LoadAllAssetsAtPath(fbxPath);
                avatar = allAssets.OfType<Avatar>().FirstOrDefault();
                clips = allAssets
                    .OfType<AnimationClip>()
                    .Where(c => !c.name.StartsWith("Key|", StringComparison.OrdinalIgnoreCase)
                             && !c.name.StartsWith("__preview__", StringComparison.OrdinalIgnoreCase))
                    .OrderBy(c => c.name, StringComparer.OrdinalIgnoreCase)
                    .ToList();
                rootPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath);
                mappedBones = importer?.humanDescription.human?.Length ?? 0;
            }

            bool avatarValid = avatar != null && avatar.isValid;
            bool avatarHuman = avatar != null && avatar.isHuman;

            if (!avatarValid || !avatarHuman || mappedBones < 19 || clips.Count == 0 || rootPrefab == null)
            {
                Debug.LogError(
                    $"[FalcoPhaseGUnityVerifier] HARD FAIL on '{fbxPath}': " +
                    $"avatarValid={avatarValid}, avatarHuman={avatarHuman}, mappedBones={mappedBones}, clipCount={clips.Count}"
                );
                EditorApplication.Exit(3);
                return;
            }

            var idxMap = new Dictionary<string, int>(StringComparer.Ordinal);
            for (int i = 0; i < HumanTrait.MuscleCount; i++)
            {
                idxMap[HumanTrait.MuscleName[i]] = i;
            }

            string[] trackedMuscles = new[]
            {
                "Left Forearm Twist In-Out",
                "Right Forearm Twist In-Out",
                "Left Hand Down-Up",
                "Right Hand Down-Up",
                "Left Arm Twist In-Out",
                "Right Arm Twist In-Out",
                "Left Forearm Stretch",
                "Right Forearm Stretch",
                "Left Arm Down-Up",
                "Right Arm Down-Up",
                "Spine Front-Back",
                "Chest Front-Back",
                "Left Upper Leg Front-Back",
                "Right Upper Leg Front-Back",
                "Left Lower Leg Stretch",
                "Right Lower Leg Stretch"
            };

            int lTwistIdx = FindMuscleIndex(idxMap, "Left Forearm Twist In-Out");
            int rTwistIdx = FindMuscleIndex(idxMap, "Right Forearm Twist In-Out");
            int lHandIdx = FindMuscleIndex(idxMap, "Left Hand Down-Up");
            int rHandIdx = FindMuscleIndex(idxMap, "Right Hand Down-Up");

            var walkClip = clips.FirstOrDefault(c =>
                c.name.Equals("walk", StringComparison.OrdinalIgnoreCase)
                || c.name.EndsWith("|walk", StringComparison.OrdinalIgnoreCase)
                || c.name.Equals("Scene", StringComparison.OrdinalIgnoreCase)
                || c.name.EndsWith("|Scene", StringComparison.OrdinalIgnoreCase)
            ) ?? clips[0];

            var inst = UnityEngine.Object.Instantiate(rootPrefab);
            try
            {
                var handler = new HumanPoseHandler(avatar, inst.transform);
                var pose = new HumanPose();
                handler.GetHumanPose(ref pose);
                float[] bindMuscles = (float[])pose.muscles.Clone();

                int nMuscles = HumanTrait.MuscleCount;
                float[] bindDeg = new float[nMuscles];
                float[] minDeg = new float[nMuscles];
                float[] maxDeg = new float[nMuscles];
                float[] maxAbsDeg = new float[nMuscles];
                float[] maxDeltaDeg = new float[nMuscles];
                for (int i = 0; i < nMuscles; i++)
                {
                    bindDeg[i] = i < bindMuscles.Length ? MuscleToDeg(i, bindMuscles[i]) : 0f;
                    minDeg[i] = float.MaxValue;
                    maxDeg[i] = float.MinValue;
                }

                float leg90LBind = bindMuscles[lHandIdx] * 90f;
                float leg90RBind = bindMuscles[rHandIdx] * 90f;
                float leg90MaxAbs = 0f;
                float leg90MaxDelta = 0f;

                var hipsTf = FindDeep(inst.transform, "Hips");
                var lShTf = FindDeep(inst.transform, "LeftUpperArm") ?? FindDeep(inst.transform, "LeftShoulder");
                Quaternion? baseHipsQ = null;
                Quaternion? baseShQ = null;
                float minHipsY = float.MaxValue;
                float maxHipsY = float.MinValue;
                float maxShDelta = 0f;
                float maxHipsDelta = 0f;

                const int samples = 24;
                float len = Mathf.Max(walkClip.length, 0.1f);
                for (int s = 0; s <= samples; s++)
                {
                    float t = (s / (float)samples) * len;
                    AnimationMode.StartAnimationMode();
                    AnimationMode.SampleAnimationClip(inst, walkClip, t);
                    handler.GetHumanPose(ref pose);

                    for (int i = 0; i < nMuscles && i < pose.muscles.Length; i++)
                    {
                        float deg = MuscleToDeg(i, pose.muscles[i]);
                        if (deg < minDeg[i]) minDeg[i] = deg;
                        if (deg > maxDeg[i]) maxDeg[i] = deg;
                        float a = Mathf.Abs(deg);
                        if (a > maxAbsDeg[i]) maxAbsDeg[i] = a;
                        float dd = Mathf.Abs(deg - bindDeg[i]);
                        if (dd > maxDeltaDeg[i]) maxDeltaDeg[i] = dd;
                    }

                    float l90 = pose.muscles[lHandIdx] * 90f;
                    float r90 = pose.muscles[rHandIdx] * 90f;
                    leg90MaxAbs = Mathf.Max(leg90MaxAbs, Mathf.Abs(l90), Mathf.Abs(r90));
                    leg90MaxDelta = Mathf.Max(
                        leg90MaxDelta,
                        Mathf.Abs(l90 - leg90LBind),
                        Mathf.Abs(r90 - leg90RBind)
                    );

                    if (hipsTf != null)
                    {
                        if (!baseHipsQ.HasValue) baseHipsQ = hipsTf.localRotation;
                        float hd = Quaternion.Angle(baseHipsQ.Value, hipsTf.localRotation);
                        if (hd > maxHipsDelta) maxHipsDelta = hd;
                        if (hipsTf.position.y < minHipsY) minHipsY = hipsTf.position.y;
                        if (hipsTf.position.y > maxHipsY) maxHipsY = hipsTf.position.y;
                    }
                    if (lShTf != null)
                    {
                        if (!baseShQ.HasValue) baseShQ = lShTf.localRotation;
                        float sd = Quaternion.Angle(baseShQ.Value, lShTf.localRotation);
                        if (sd > maxShDelta) maxShDelta = sd;
                    }
                }
                AnimationMode.StopAnimationMode();

                string modelName = Path.GetFileNameWithoutExtension(fbxPath);
                var sb = new StringBuilder();
                sb.AppendLine("{");
                sb.AppendLine($"  \"model\": \"{modelName}\",");
                sb.AppendLine($"  \"fbxPath\": \"{fbxPath}\",");
                sb.AppendLine($"  \"avatarValid\": true,");
                sb.AppendLine($"  \"avatarHuman\": true,");
                sb.AppendLine($"  \"mappedBones\": {mappedBones},");
                sb.AppendLine($"  \"clipCount\": {clips.Count},");
                sb.AppendLine($"  \"clipNames\": [{string.Join(", ", clips.Select(c => "\"" + c.name + "\""))}],");
                sb.AppendLine($"  \"sampledClip\": \"{walkClip.name}\",");
                sb.AppendLine($"  \"maxShoulderDeltaDeg\": {F2(maxShDelta)},");
                sb.AppendLine($"  \"maxHipsDeltaDeg\": {F2(maxHipsDelta)},");
                sb.AppendLine($"  \"maxHipsBounceM\": {F(maxHipsY - minHipsY)},");

                sb.AppendLine("  \"forearmTwistInOut\": {");
                sb.AppendLine($"    \"leftIdx\": {lTwistIdx}, \"rightIdx\": {rTwistIdx},");
                sb.AppendLine($"    \"leftBindDeg\": {F2(bindDeg[lTwistIdx])}, \"rightBindDeg\": {F2(bindDeg[rTwistIdx])},");
                sb.AppendLine($"    \"leftMaxAbsDeg\": {F2(maxAbsDeg[lTwistIdx])}, \"rightMaxAbsDeg\": {F2(maxAbsDeg[rTwistIdx])},");
                sb.AppendLine($"    \"maxAbsDeg\": {F2(Mathf.Max(maxAbsDeg[lTwistIdx], maxAbsDeg[rTwistIdx]))},");
                sb.AppendLine($"    \"leftMaxDeltaFromBindDeg\": {F2(maxDeltaDeg[lTwistIdx])}, \"rightMaxDeltaFromBindDeg\": {F2(maxDeltaDeg[rTwistIdx])},");
                sb.AppendLine($"    \"maxDeltaFromBindDeg\": {F2(Mathf.Max(maxDeltaDeg[lTwistIdx], maxDeltaDeg[rTwistIdx]))}");
                sb.AppendLine("  },");

                sb.AppendLine("  \"handDownUp\": {");
                sb.AppendLine($"    \"leftIdx\": {lHandIdx}, \"rightIdx\": {rHandIdx},");
                sb.AppendLine($"    \"leftBindDeg\": {F2(bindDeg[lHandIdx])}, \"rightBindDeg\": {F2(bindDeg[rHandIdx])},");
                sb.AppendLine($"    \"leftMaxAbsDeg\": {F2(maxAbsDeg[lHandIdx])}, \"rightMaxAbsDeg\": {F2(maxAbsDeg[rHandIdx])},");
                sb.AppendLine($"    \"maxAbsDeg\": {F2(Mathf.Max(maxAbsDeg[lHandIdx], maxAbsDeg[rHandIdx]))},");
                sb.AppendLine($"    \"leftMaxDeltaFromBindDeg\": {F2(maxDeltaDeg[lHandIdx])}, \"rightMaxDeltaFromBindDeg\": {F2(maxDeltaDeg[rHandIdx])},");
                sb.AppendLine($"    \"maxDeltaFromBindDeg\": {F2(Mathf.Max(maxDeltaDeg[lHandIdx], maxDeltaDeg[rHandIdx]))}");
                sb.AppendLine("  },");

                sb.AppendLine("  \"legacyBuggedHandDownUp90x\": {");
                sb.AppendLine($"    \"maxAbsDeg\": {F2(leg90MaxAbs)},");
                sb.AppendLine($"    \"maxDeltaFromBindDeg\": {F2(leg90MaxDelta)}");
                sb.AppendLine("  },");

                sb.AppendLine("  \"namedMuscles\": {");
                for (int i = 0; i < trackedMuscles.Length; i++)
                {
                    string nm = trackedMuscles[i];
                    int idx = FindMuscleIndex(idxMap, nm);
                    string comma = i < trackedMuscles.Length - 1 ? "," : "";
                    sb.AppendLine(
                        $"    \"{nm}\": {{\"idx\": {idx}, \"bindDeg\": {F2(bindDeg[idx])}, \"minDeg\": {F2(minDeg[idx])}, \"maxDeg\": {F2(maxDeg[idx])}, \"maxAbsDeg\": {F2(maxAbsDeg[idx])}, \"maxDeltaFromBindDeg\": {F2(maxDeltaDeg[idx])}}}{comma}"
                    );
                }
                sb.AppendLine("  }");
                sb.AppendLine("}");

                string outPath = Path.Combine("Logs", $"g0_{modelName}.json");
                File.WriteAllText(outPath, sb.ToString(), Encoding.UTF8);
                Debug.Log($"[FalcoPhaseGUnityVerifier] OK '{modelName}' -> {outPath}");
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(inst);
            }
        }

        private static Transform FindDeep(Transform root, string targetName)
        {
            if (root.name.Equals(targetName, StringComparison.OrdinalIgnoreCase)) return root;
            for (int i = 0; i < root.childCount; i++)
            {
                var found = FindDeep(root.GetChild(i), targetName);
                if (found != null) return found;
            }
            return null;
        }
    }
}
