// Automation helper - NOT part of the game. Lives ONLY in the throwaway build worktree
// (copied there by Automation/build_webgl_alttester.ps1, which resets the worktree after
// every build), so the AltTester instrumentation below can never reach a commit or a
// store build.
//
// Unity.exe -batchmode -projectPath <worktree> -buildTarget WebGL
//   -executeMethod AutomationTools.AltTesterWebGLBuild.Build
//   -platform WebGL -appVersion <x.y.z> -outputDir <dir> [-commit <sha>]
//
// 1. Instruments the player for AltTester: ALTTESTER in the WebGL defines and the
//    project's own AltTesterPrefab (carries AltTesterUtils, which the automation reads)
//    in the first build scene, with RunOnlyInDebugMode off (VocaBuild makes a release
//    player); regenerates AltTester's legacy Input axis map.
// 2. Wipes the previous Addressables output and the build cache, so every bundle is
//    rebuilt from this commit's content (no stale bundles from an older build).
// 3. Hands over to the team's own VocaBuild.BuildFromCommandLine - WebGL Addressables
//    profile + compression, Addressables build, player build, build-info.json - which
//    exits Unity with 0 / 1.
#if UNITY_EDITOR
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.AddressableAssets;
using UnityEditor.AddressableAssets.Settings;
using UnityEditor.Build;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace AutomationTools
{
    public static class AltTesterWebGLBuild
    {
        const string Tag = "[AltTesterWebGLBuild]";
        const string PrefabPath = "Assets/Prefabs/AltTester/AltTesterPrefab.prefab";
        const string Define = "ALTTESTER";

        public static void Build()
        {
            try
            {
                Instrument();
                FreshAddressables();
            }
            catch (Exception e)
            {
                Debug.LogError($"{Tag} FAILED: {e}");
                EditorApplication.Exit(1);
                return;
            }
            com.kideo.learn.english.Build.VocaBuild.BuildFromCommandLine(); // builds and exits
        }

        static void Instrument()
        {
            if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.WebGL &&
                !EditorUserBuildSettings.SwitchActiveBuildTarget(BuildTargetGroup.WebGL, BuildTarget.WebGL))
                throw new Exception("could not switch the active build target to WebGL");

            string defines = PlayerSettings.GetScriptingDefineSymbols(NamedBuildTarget.WebGL) ?? "";
            if (!defines.Split(';').Any(d => d.Trim() == Define))
            {
                PlayerSettings.SetScriptingDefineSymbols(NamedBuildTarget.WebGL, defines + ";" + Define);
                Debug.Log($"{Tag} added {Define} to the WebGL defines");
            }
            else Debug.Log($"{Tag} {Define} already in the WebGL defines");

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

            // VocaBuild makes a RELEASE player (BuildOptions.None); AltRunner's RunOnlyInDebugMode
            // (on in the prefab) would keep AltTester off with "runs only on Development builds".
            // Override it on this scene instance only - the prefab asset stays untouched.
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
                // Say what IS on the instance: a "Missing script" here means the prefab's
                // m_Script GUIDs do not match the imported SDK DLL metas (SDK overlay / stale import).
                var found = string.Join(", ", instance.GetComponentsInChildren<Component>(true)
                    .Select(c => c == null ? "<Missing script>" : c.GetType().Name).Distinct());
                throw new Exception($"no RunOnlyInDebugMode field on AltTesterPrefab - AltTester would stay off in a release build. Components found: {found}");
            }
            Debug.Log($"{Tag} RunOnlyInDebugMode turned off on {switched} component(s) (release player)");

            EditorSceneManager.MarkSceneDirty(scene);
            if (!EditorSceneManager.SaveScene(scene)) throw new Exception($"could not save {first.path}");

            // AltTester simulates legacy Input axes from Resources/AltTester/AltTesterInputAxisData.json.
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
            else Debug.LogWarning($"{Tag} AltBuilder.CreateJsonFileForInputMappingOfAxis not found; input axis map left as is");

            AssetDatabase.SaveAssets();
        }

        static void FreshAddressables()
        {
            var settings = AddressableAssetSettingsDefaultObject.Settings
                           ?? throw new Exception("Addressable Asset Settings not found");
            if (Environment.GetCommandLineArgs().Contains("-altKeepAddressablesCache"))
            {
                // The cache is content-hashed: changed assets are rebuilt, unchanged bundles reused.
                Debug.Log($"{Tag} -altKeepAddressablesCache: reusing the Addressables build cache");
                LogGroups(settings);
                return;
            }
            AddressableAssetSettings.CleanPlayerContent(settings.ActivePlayerDataBuilder);

            // Scriptable Build Pipeline cache, via reflection so a package move can't break compilation.
            var cache = AppDomain.CurrentDomain.GetAssemblies()
                .Select(a => a.GetType("UnityEditor.Build.Pipeline.Utilities.BuildCache", false))
                .FirstOrDefault(t => t != null);
            var purge = cache?.GetMethod("PurgeCache", new[] { typeof(bool) });
            if (purge != null)
            {
                purge.Invoke(null, new object[] { false });
                Debug.Log($"{Tag} Addressables output cleaned + build cache purged: every bundle is rebuilt");
            }
            else Debug.LogWarning($"{Tag} BuildCache.PurgeCache not found; Addressables output cleaned only");
            LogGroups(settings);
        }

        static void LogGroups(AddressableAssetSettings settings)
        {
            int groups = settings.groups.Count(g => g != null);
            int entries = settings.groups.Where(g => g != null).Sum(g => g.entries.Count);
            Debug.Log($"{Tag} {groups} Addressables groups, {entries} entries");
            foreach (var g in settings.groups.Where(g => g != null).OrderBy(g => g.Name))
                Debug.Log($"{Tag}   group {g.Name}: {g.entries.Count} entries");
        }
    }
}
#endif
