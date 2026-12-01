// Automation helper - NOT part of the game.
// Copied into <project>/Assets/Editor/AutomationTools/ by runner/unity_launcher.py
// (Automation repo) and kept out of the game's git through .git/info/exclude.
// Edit the master copy in Automation/Scripts/unity/, the launcher re-copies it.
//
// Starts Play mode with AltTester when the Automation panel / desktop shortcut asks:
//   * Unity launched with -altAutoPlay, or
//   * Temp/AltTesterAutoPlay.request appears while the Editor is already open.
// Before playing it makes sure:
//   * play starts from the FIRST enabled build scene (splash), not whatever scene
//     happens to be open;
//   * an AltRunner exists once playing - if the splash scene has no AltTesterPrefab,
//     the project's AltTesterPrefab is spawned in memory (DontDestroyOnLoad).
//
// PRODUCTION SAFETY: this script never writes ProjectSettings (no ALTTESTER define)
// and never saves a scene or prefab, so nothing it does can be committed and leak
// AltTester into a store build. The SDK DLLs load in the Editor regardless of the
// define ("UNITY_EDITOR || ALTTESTER"), so the Editor needs neither.
// Progress goes to Temp/AltTesterAutoPlay.status (JSON) for the launcher to read.
#if UNITY_EDITOR
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace AutomationTools
{
    [InitializeOnLoad]
    static class AltTesterAutoPlay
    {
        const string RequestFile = "Temp/AltTesterAutoPlay.request";
        const string StatusFile = "Temp/AltTesterAutoPlay.status";
        const string PendingKey = "AltTesterAutoPlay.pending";
        const string ArgHandledKey = "AltTesterAutoPlay.argHandled";
        const string OursKey = "AltTesterAutoPlay.ours";
        const string Tag = "[AltTesterAutoPlay]";

        static double nextPoll;

        static AltTesterAutoPlay()
        {
            // The command-line flag survives every domain reload; act on it once per Editor session.
            if (!SessionState.GetBool(ArgHandledKey, false))
            {
                SessionState.SetBool(ArgHandledKey, true);
                if (Environment.GetCommandLineArgs().Any(a => string.Equals(a, "-altAutoPlay", StringComparison.OrdinalIgnoreCase)))
                {
                    SessionState.SetBool(PendingKey, true);
                    Status("waiting", "Unity is loading the project");
                }
            }
            EditorApplication.update += Tick;
            EditorApplication.playModeStateChanged += OnPlayModeChanged;
        }

        static void Tick()
        {
            if (EditorApplication.timeSinceStartup < nextPoll) return;
            nextPoll = EditorApplication.timeSinceStartup + 0.5;

            if (File.Exists(RequestFile))
            {
                try { File.Delete(RequestFile); } catch (Exception) { /* retried next tick */ }
                SessionState.SetBool(PendingKey, true);
                Status("waiting", "request received");
            }
            if (!SessionState.GetBool(PendingKey, false)) return;

            if (EditorApplication.isPlaying)
            {
                SessionState.SetBool(PendingKey, false);
                Status("playing", "Unity was already in Play mode");
                return;
            }
            if (EditorApplication.isCompiling || EditorApplication.isUpdating || EditorApplication.isPlayingOrWillChangePlaymode)
            {
                Status("waiting", "Unity is compiling / importing");
                return;
            }

            SessionState.SetBool(PendingKey, false);
            SessionState.SetBool(OursKey, true);
            UseFirstBuildSceneAsStart();
            Status("starting", "entering Play mode");
            Debug.Log($"{Tag} entering Play mode with AltTester");
            EditorApplication.isPlaying = true;
        }

        static void UseFirstBuildSceneAsStart()
        {
            var first = EditorBuildSettings.scenes.FirstOrDefault(s => s.enabled);
            var scene = first != null ? AssetDatabase.LoadAssetAtPath<SceneAsset>(first.path) : null;
            if (scene != null) EditorSceneManager.playModeStartScene = scene;
        }

        static void OnPlayModeChanged(PlayModeStateChange change)
        {
            if (!SessionState.GetBool(OursKey, false)) return;

            if (change == PlayModeStateChange.EnteredPlayMode)
            {
                string how = EnsureAltRunner();
                Status("playing", how);
            }
            else if (change == PlayModeStateChange.EnteredEditMode)
            {
                SessionState.SetBool(OursKey, false);
                EditorSceneManager.playModeStartScene = null;
                Status("stopped", "Play mode ended");
            }
        }

        static string EnsureAltRunner()
        {
            bool present = Resources.FindObjectsOfTypeAll<MonoBehaviour>()
                .Any(m => m != null && m.GetType().Name == "AltRunner" && m.gameObject.scene.IsValid());
            if (present) return "AltTesterPrefab is in the start scene";

            string path = AssetDatabase.FindAssets("AltTesterPrefab t:Prefab")
                .Select(AssetDatabase.GUIDToAssetPath)
                .OrderBy(p => p.StartsWith("Assets/Prefabs/") ? 0 : 1)
                .FirstOrDefault();
            if (path == null)
            {
                Debug.LogError($"{Tag} no AltTesterPrefab in the project - AltTester will not start");
                return "ERROR: no AltTesterPrefab found in the project";
            }
            var go = UnityEngine.Object.Instantiate(AssetDatabase.LoadAssetAtPath<GameObject>(path));
            go.name = "AltTesterPrefab";
            UnityEngine.Object.DontDestroyOnLoad(go);
            Debug.Log($"{Tag} start scene had no AltRunner; spawned {path}");
            return $"spawned {path} (the start scene has none)";
        }

        static void Status(string state, string detail)
        {
            try
            {
                Directory.CreateDirectory("Temp");
                string json = "{\"state\":\"" + state + "\",\"detail\":\"" + detail.Replace("\\", "/").Replace("\"", "'") +
                              "\",\"time\":\"" + DateTime.Now.ToString("o") + "\"}";
                File.WriteAllText(StatusFile, json);
            }
            catch (Exception) { /* status is best-effort */ }
        }
    }
}
#endif
