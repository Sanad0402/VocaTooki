// Automation helper - NOT part of the game. Lives ONLY in the throwaway Android build
// worktree (copied there by Automation/build_alttester.ps1, which resets the worktree
// after every build), so nothing below can reach a commit or a store build.
//
// Unity.exe -batchmode -projectPath <worktree> -buildTarget Android
//   -executeMethod AutomationTools.AltTesterAndroidBuild.Build
//   -outputDir <dir> [-commit <sha>] [-altKeepAddressablesCache]
//
// Builds an INSTALLABLE, SELF-CONTAINED AltTester APK (not the store .aab):
//  1. ALTTESTER in the Android defines; the project's AltTesterPrefab in the first
//     build scene with RunOnlyInDebugMode off (same as the WebGL build).
//     The APK instance points at 127.0.0.1:13000 - on a device/emulator that is
//     reached through `adb reverse tcp:13000 tcp:13000`, which the panel sets up.
//  2. Addressables profile PackAddressabels: EVERY bundle inside the APK, nothing
//     from S3 (the store build's Default profile loads books/activities remotely and
//     only works when this exact version's content was uploaded).
//  3. APK (buildAppBundle=false), debug keystore (the game's learn_english.keystore
//     and its passwords are never touched), ARM64 only, release player.
//  4. build-info.json next to the APK.
#if UNITY_EDITOR
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.AddressableAssets;
using UnityEditor.AddressableAssets.Build;
using UnityEditor.AddressableAssets.Settings;
using UnityEditor.AddressableAssets.Settings.GroupSchemas;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace AutomationTools
{
    public static class AltTesterAndroidBuild
    {
        const string Tag = "[AltTesterAndroidBuild]";
        const string PrefabPath = "Assets/Prefabs/AltTester/AltTesterPrefab.prefab";
        const string Define = "ALTTESTER";
        const string Profile = "PackAddressabels";

        public static void Build()
        {
            try
            {
                string outputDir = Arg("-outputDir") ?? throw new Exception("-outputDir is required");
                string commit = Arg("-commit") ?? "";
                Directory.CreateDirectory(outputDir);

                if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android &&
                    !EditorUserBuildSettings.SwitchActiveBuildTarget(BuildTargetGroup.Android, BuildTarget.Android))
                    throw new Exception("could not switch the active build target to Android");

                Instrument();
                var settings = ConfigureAddressables();
                BuildAddressables(settings);

                // APK, debug-signed, arm64, release player. Version/code stay as committed.
                EditorUserBuildSettings.buildAppBundle = false;
                EditorUserBuildSettings.exportAsGoogleAndroidProject = false;
                EditorUserBuildSettings.androidCreateSymbols = AndroidCreateSymbols.Disabled;
                PlayerSettings.Android.useCustomKeystore = false;
                PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
                PlayerSettings.Android.buildApkPerCpuArchitecture = false;

                string apk = Path.Combine(outputDir,
                    $"VocaTooki-AltTester_{PlayerSettings.bundleVersion}_{PlayerSettings.Android.bundleVersionCode}.apk");
                Debug.Log($"{Tag} building APK -> {apk}");
                var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
                {
                    scenes = EditorBuildSettings.scenes.Where(s => s.enabled).Select(s => s.path).ToArray(),
                    target = BuildTarget.Android,
                    targetGroup = BuildTargetGroup.Android,
                    locationPathName = apk,
                    options = BuildOptions.None,
                });
                if (report.summary.result != BuildResult.Succeeded)
                    throw new Exception($"player build {report.summary.result} with {report.summary.totalErrors} errors");
                Debug.Log($"{Tag} APK built in {report.summary.totalTime} ({report.summary.totalSize / (1024 * 1024)} MB)");

                File.WriteAllText(Path.Combine(outputDir, "build-info.json"),
                    "{\n" +
                    "  \"platform\": \"Android\",\n" +
                    $"  \"appVersion\": \"{PlayerSettings.bundleVersion}\",\n" +
                    $"  \"buildCode\": {PlayerSettings.Android.bundleVersionCode},\n" +
                    $"  \"package\": \"{PlayerSettings.GetApplicationIdentifier(NamedBuildTarget.Android)}\",\n" +
                    $"  \"commit\": \"{commit}\",\n" +
                    $"  \"builtAt\": \"{DateTime.Now:yyyy-MM-ddTHH:mm:ss}\",\n" +
                    $"  \"unityVersion\": \"{Application.unityVersion}\",\n" +
                    $"  \"addressablesProfile\": \"{Profile}\",\n" +
                    $"  \"apk\": \"{Path.GetFileName(apk)}\",\n" +
                    "  \"alttester\": {\"host\": \"127.0.0.1\", \"port\": 13000, \"note\": \"adb reverse tcp:13000 tcp:13000\"},\n" +
                    "  \"signing\": \"debug keystore (not installable over the store build)\"\n" +
                    "}\n");
                EditorApplication.Exit(0);
            }
            catch (Exception e)
            {
                Debug.LogError($"{Tag} FAILED: {e}");
                EditorApplication.Exit(1);
            }
        }

        static string Arg(string name)
        {
            var args = Environment.GetCommandLineArgs();
            int i = Array.IndexOf(args, name);
            return i >= 0 && i + 1 < args.Length ? args[i + 1] : null;
        }

        static void Instrument()
        {
            string defines = PlayerSettings.GetScriptingDefineSymbols(NamedBuildTarget.Android) ?? "";
            if (!defines.Split(';').Any(d => d.Trim() == Define))
            {
                PlayerSettings.SetScriptingDefineSymbols(NamedBuildTarget.Android, defines + ";" + Define);
                Debug.Log($"{Tag} added {Define} to the Android defines");
            }
            else Debug.Log($"{Tag} {Define} already in the Android defines");

            var first = EditorBuildSettings.scenes.FirstOrDefault(s => s.enabled)
                        ?? throw new Exception("no enabled scene in Build Settings");
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(PrefabPath)
                         ?? throw new Exception($"{PrefabPath} not found");
            var scene = EditorSceneManager.OpenScene(first.path, OpenSceneMode.Single);
            var instance = scene.GetRootGameObjects().FirstOrDefault(g => PrefabUtility.GetCorrespondingObjectFromSource(g) == prefab);
            if (instance == null)
            {
                instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, scene);
                instance.name = "AltTesterPrefab";
                Debug.Log($"{Tag} AltTesterPrefab added to {first.path}");
            }
            else Debug.Log($"{Tag} AltTesterPrefab already in {first.path}");

            int switched = 0;
            foreach (var component in instance.GetComponentsInChildren<MonoBehaviour>(true))
            {
                if (component == null) continue;
                var so = new SerializedObject(component);
                var prop = so.FindProperty("RunOnlyInDebugMode");
                if (prop == null || prop.propertyType != SerializedPropertyType.Boolean) continue;
                prop.boolValue = false;
                so.ApplyModifiedPropertiesWithoutUndo();
                switched++;
            }
            if (switched == 0)
            {
                var found = string.Join(", ", instance.GetComponentsInChildren<Component>(true)
                    .Select(c => c == null ? "<Missing script>" : c.GetType().Name).Distinct());
                throw new Exception($"no RunOnlyInDebugMode field on AltTesterPrefab - AltTester would stay off in a release build. Components found: {found}");
            }
            Debug.Log($"{Tag} RunOnlyInDebugMode turned off on {switched} component(s) (release player)");

            var builder = AppDomain.CurrentDomain.GetAssemblies()
                .Select(a => a.GetType("AltTester.AltTesterUnitySDK.Editor.AltBuilder", false))
                .FirstOrDefault(t => t != null);
            var create = builder?.GetMethod("CreateJsonFileForInputMappingOfAxis",
                System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Static);
            if (create != null && create.GetParameters().Length == 0)
            {
                create.Invoke(null, null);
                Debug.Log($"{Tag} AltTester input axis map regenerated");
            }

            EditorSceneManager.MarkSceneDirty(scene);
            if (!EditorSceneManager.SaveScene(scene)) throw new Exception($"could not save {first.path}");
            AssetDatabase.SaveAssets();
        }

        // Everything inside the APK (PackAddressabels, as the WebGL build), all LZ4.
        static AddressableAssetSettings ConfigureAddressables()
        {
            var settings = AddressableAssetSettingsDefaultObject.Settings
                           ?? throw new Exception("Addressable Asset Settings not found");
            string profileId = settings.profileSettings.GetProfileId(Profile);
            if (string.IsNullOrEmpty(profileId)) throw new Exception($"Addressables profile '{Profile}' not found");
            settings.activeProfileId = profileId;
            settings.BuildAddressablesWithPlayerBuild = AddressableAssetSettings.PlayerBuildOption.DoNotBuildWithPlayer;
            int groups = 0;
            foreach (var group in settings.groups)
            {
                var schema = group != null ? group.GetSchema<BundledAssetGroupSchema>() : null;
                if (schema == null) continue;
                if (schema.Compression != BundledAssetGroupSchema.BundleCompressionMode.LZ4)
                {
                    schema.Compression = BundledAssetGroupSchema.BundleCompressionMode.LZ4;
                    EditorUtility.SetDirty(schema);
                }
                groups++;
            }
            AssetDatabase.SaveAssets();
            Debug.Log($"{Tag} profile {Profile}; {groups} groups LZ4, all packed into the APK");
            return settings;
        }

        static void BuildAddressables(AddressableAssetSettings settings)
        {
            if (!Environment.GetCommandLineArgs().Contains("-altKeepAddressablesCache"))
            {
                AddressableAssetSettings.CleanPlayerContent(settings.ActivePlayerDataBuilder);
                var cache = AppDomain.CurrentDomain.GetAssemblies()
                    .Select(a => a.GetType("UnityEditor.Build.Pipeline.Utilities.BuildCache", false))
                    .FirstOrDefault(t => t != null);
                cache?.GetMethod("PurgeCache", new[] { typeof(bool) })?.Invoke(null, new object[] { false });
                Debug.Log($"{Tag} Addressables output cleaned + build cache purged: every bundle is rebuilt");
            }
            else Debug.Log($"{Tag} -altKeepAddressablesCache: reusing the Addressables build cache");

            int entries = settings.groups.Where(g => g != null).Sum(g => g.entries.Count);
            Debug.Log($"{Tag} {settings.groups.Count(g => g != null)} Addressables groups, {entries} entries");
            Debug.Log($"{Tag} building Addressables");
            AddressableAssetSettings.BuildPlayerContent(out AddressablesPlayerBuildResult result);
            if (!string.IsNullOrEmpty(result.Error)) throw new Exception($"Addressables build failed: {result.Error}");
            Debug.Log($"{Tag} Addressables done in {result.Duration:0}s ({result.AssetBundleBuildResults?.Count ?? 0} bundles)");
        }
    }
}
#endif
