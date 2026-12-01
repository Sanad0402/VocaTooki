"""One click: open a game in the Unity Editor and start it with AltTester.

Used by the panel (POST /api/unity/launch) and by the desktop shortcuts
(launch_unity_alttester.bat -> ``python -m runner.unity_launcher vt``).

What a launch does, in order:
  1. Copies the Editor helper (Scripts/unity/AltTesterAutoPlay.cs) into the game's
     Assets/Editor/AutomationTools/ and hides it from the game's git through
     .git/info/exclude (local only - the game repo and production never see it).
  2. Starts AltTester Desktop if it is not running (its server owns port 13000).
  3. Unity already has the project open -> drops Temp/AltTesterAutoPlay.request,
     which the helper picks up within a second. Otherwise starts the project's own
     Unity version with -altAutoPlay.
  4. The helper waits for compile/import, enters Play mode from the first build
     scene and makes sure an AltRunner exists; it reports to
     Temp/AltTesterAutoPlay.status.
  5. Once Play mode is reached, one short AltDriver connection proves the app is
     really talking to the AltTester server (driver closed straight after, so it
     never holds one of the licence's 2 driver slots).

Production safety: nothing here edits the game's scenes, prefabs or
ProjectSettings. AltTester stays out of store builds.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HELPER_SRC = REPO / "Scripts" / "unity" / "AltTesterAutoPlay.cs"
HELPER_DIR = Path("Assets") / "Editor" / "AutomationTools"
EXCLUDE_LINES = ["/Assets/Editor/AutomationTools/", "/Assets/Editor/AutomationTools.meta"]

PROJECTS = {
    "vt": {"label": "Voca Tooki", "path": os.environ.get("VT_UNITY_PROJECT", r"C:\Work\voca_tooki")},
    "kl": {"label": "Kideo Land", "path": os.environ.get("KL_UNITY_PROJECT", r"C:\Work\kideo_land")},
}
DESKTOP_EXE = Path(os.environ.get("ALTTESTER_DESKTOP_EXE",
                                  r"C:\Program Files\AltTesterDesktop\AltTesterDesktop.exe"))
ALT_HOST = "127.0.0.1"
ALT_PORT = 13000

REQUEST_FILE = Path("Temp") / "AltTesterAutoPlay.request"
STATUS_FILE = Path("Temp") / "AltTesterAutoPlay.status"

# Process creation flags: the Editor / Desktop must outlive the panel and the shortcut console.
_DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

_lock = threading.Lock()
_state = {}  # game -> {"phase", "message", "steps", "started", "done", "ok"}


class LaunchError(RuntimeError):
    pass


# ---------------------------------------------------------------- discovery

def project_path(game):
    game = (game or "vt").strip().lower()
    if game not in PROJECTS:
        raise LaunchError(f"Unknown game '{game}'. Use one of: {', '.join(PROJECTS)}")
    path = Path(PROJECTS[game]["path"])
    if not (path / "ProjectSettings" / "ProjectVersion.txt").exists():
        raise LaunchError(f"{path} is not a Unity project (set {game.upper()}_UNITY_PROJECT to fix the path)")
    return game, path


def editor_version(project):
    for line in (project / "ProjectSettings" / "ProjectVersion.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("m_EditorVersion:"):
            return line.split(":", 1)[1].strip()
    raise LaunchError(f"No m_EditorVersion in {project}\\ProjectSettings\\ProjectVersion.txt")


def unity_exe(project):
    """The project's own Unity version, wherever Unity Hub installed it."""
    version = editor_version(project)
    roots = [Path(r"C:\Program Files\Unity\Hub\Editor")]
    hub_cfg = Path(os.environ.get("APPDATA", "")) / "UnityHub" / "secondaryInstallPath.json"
    try:
        secondary = json.loads(hub_cfg.read_text(encoding="utf-8"))
        if secondary:
            roots.insert(0, Path(secondary))
    except (OSError, ValueError):
        pass
    roots.append(Path(r"C:\Work\Unity\Editor"))
    for root in roots:
        exe = root / version / "Editor" / "Unity.exe"
        if exe.exists():
            return exe
    raise LaunchError(f"Unity {version} is not installed (looked in: {', '.join(str(r) for r in roots)}). "
                      f"Install it from Unity Hub.")


def project_open(project):
    """True if a Unity Editor holds this project (Temp/UnityLockfile is locked while open)."""
    lock = project / "Temp" / "UnityLockfile"
    if not lock.exists():
        return False
    try:
        with open(lock, "a"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


def _tasklist_has(image):
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=0x08000000).stdout  # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError):
        return False
    return image.lower() in out.lower()


def desktop_running():
    return _tasklist_has("AltTesterDesktop.exe")


def port_listening(port=ALT_PORT):
    """Read the listen table instead of connecting: a raw TCP probe shows up in the
    AltTester server log as a refused wrong-protocol client."""
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[3].upper() == "LISTENING" and parts[1].endswith(f":{port}"):
            return True
    return False


def helper_status(project):
    try:
        return json.loads((project / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- actions

def install_helper(project):
    """Copy the Editor helper in (only when changed) and keep it out of the game's git."""
    dest_dir = project / HELPER_DIR
    dest = dest_dir / HELPER_SRC.name
    changed = not dest.exists() or dest.read_bytes() != HELPER_SRC.read_bytes()
    if changed:
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HELPER_SRC, dest)

    try:
        exclude = subprocess.run(["git", "-C", str(project), "rev-parse", "--git-path", "info/exclude"],
                                 capture_output=True, text=True, timeout=15,
                                 creationflags=0x08000000).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        exclude = ""
    if exclude:
        exclude_path = Path(exclude) if Path(exclude).is_absolute() else project / exclude
        existing = exclude_path.read_text(encoding="utf-8").splitlines() if exclude_path.exists() else []
        missing = [line for line in EXCLUDE_LINES if line not in existing]
        if missing:
            exclude_path.parent.mkdir(parents=True, exist_ok=True)
            with open(exclude_path, "a", encoding="utf-8") as fh:
                if existing and existing[-1].strip():
                    fh.write("\n")
                fh.write("# Automation repo: local AltTester auto-play helper (never commit)\n")
                fh.write("\n".join(missing) + "\n")
    return changed


def start_desktop():
    if desktop_running():
        return False
    if not DESKTOP_EXE.exists():
        raise LaunchError(f"AltTester Desktop not found at {DESKTOP_EXE} (set ALTTESTER_DESKTOP_EXE)")
    subprocess.Popen([str(DESKTOP_EXE)], cwd=str(DESKTOP_EXE.parent), creationflags=_DETACHED, close_fds=True)
    return True


def start_unity(project):
    exe = unity_exe(project)
    subprocess.Popen([str(exe), "-projectPath", str(project), "-altAutoPlay"],
                     cwd=str(project), creationflags=_DETACHED, close_fds=True)
    return exe


def request_play(project):
    (project / "Temp").mkdir(exist_ok=True)
    (project / REQUEST_FILE).write_text(datetime.now().isoformat(), encoding="utf-8")


def verify_connection(timeout=20):
    """One short driver session: proves the game answers through the AltTester server."""
    from alttester import AltDriver  # imported late: the panel starts without a game
    driver = AltDriver(host=ALT_HOST, port=ALT_PORT, timeout=timeout)
    try:
        return driver.get_current_scene()
    finally:
        try:
            driver.stop()
        except Exception:
            pass


# ---------------------------------------------------------------- orchestration

def _set(game, **kw):
    with _lock:
        st = _state.setdefault(game, {"steps": []})
        msg = kw.pop("step", None)
        if msg:
            st["steps"].append(f"{datetime.now():%H:%M:%S}  {msg}")
        st.update(kw)


def status(game):
    game, project = project_path(game)
    with _lock:
        st = dict(_state.get(game, {}))
        st["steps"] = list(st.get("steps", []))
    st.update({
        "game": game,
        "label": PROJECTS[game]["label"],
        "project": str(project),
        "unity_open": project_open(project),
        "desktop_running": desktop_running(),
        "server_listening": port_listening(),
        "helper": helper_status(project),
    })
    return st


def _wait_and_verify(game, project, timeout_s):
    deadline = time.time() + timeout_s
    started = time.time()
    last = None
    while time.time() < deadline:
        hs = helper_status(project) or {}
        # Ignore a status file left by an earlier session.
        fresh = hs.get("time", "") >= datetime.fromtimestamp(started - 5).isoformat()
        state = hs.get("state") if fresh else None
        detail = hs.get("detail", "")
        if state and (state, detail) != last:
            _set(game, step=f"Unity: {state} - {detail}")
            last = (state, detail)
        if state == "playing":
            if detail.startswith("ERROR"):
                _set(game, phase="failed", ok=False, done=True, message=detail)
                return False
            break
        _set(game, phase="waiting", message=f"Waiting for Unity ({int(time.time() - started)}s) - "
                                            f"{detail or 'opening the Editor'}")
        time.sleep(2)
    else:
        _set(game, phase="failed", ok=False, done=True,
             message=f"Unity did not reach Play mode within {timeout_s // 60} min. Check the Editor "
                     f"(a Safe Mode / compile error / licence dialog may be waiting).")
        return False

    _set(game, phase="verifying", message="Play mode reached - checking the AltTester connection")
    error = None
    for _ in range(4):  # the app needs a few seconds after Play to register with the server
        try:
            scene = verify_connection()
            _set(game, phase="ready", ok=True, done=True, step=f"AltTester connected - scene {scene}",
                 message=f"Ready: {PROJECTS[game]['label']} is playing in Unity with AltTester (scene {scene}).")
            return True
        except Exception as exc:  # noqa: BLE001 - reported to the user verbatim
            error = exc
            time.sleep(5)
    _set(game, phase="failed", ok=False, done=True,
         message=f"Unity is playing but AltTester did not answer: {error}. Is AltTester Desktop's "
                 f"server on port {ALT_PORT}? Is another driver holding the 2 licence slots?")
    return False


def launch(game, wait=False, timeout_s=900):
    """Kick off a launch. wait=False returns at once (panel); True blocks until ready/failed."""
    game, project = project_path(game)
    with _lock:
        running = _state.get(game, {})
        if running.get("phase") in ("starting", "waiting", "verifying"):
            raise LaunchError(f"{PROJECTS[game]['label']} is already being launched.")
        _state[game] = {"phase": "starting", "message": "Starting", "steps": [],
                        "started": datetime.now().isoformat(), "done": False, "ok": None}

    try:
        if install_helper(project):
            _set(game, step=f"Installed the auto-play helper into {project / HELPER_DIR}")
        if start_desktop():
            _set(game, step="Started AltTester Desktop")
        else:
            _set(game, step="AltTester Desktop already running")
        if project_open(project):
            request_play(project)
            _set(game, step="Unity already has the project open - asked it to enter Play mode")
        else:
            exe = start_unity(project)
            _set(game, step=f"Opening {project} in Unity {exe.parent.parent.name}")
    except Exception as exc:
        _set(game, phase="failed", ok=False, done=True, message=str(exc), step=f"FAILED: {exc}")
        raise

    if wait:
        return _wait_and_verify(game, project, timeout_s)
    threading.Thread(target=_wait_and_verify, args=(game, project, timeout_s),
                     name=f"unity-launch-{game}", daemon=True).start()
    return True


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Open a game in Unity and start it with AltTester.")
    parser.add_argument("game", nargs="?", default="vt", choices=sorted(PROJECTS))
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for Play mode")
    args = parser.parse_args(argv)

    label = PROJECTS[args.game]["label"]
    print(f"== {label}: Unity + AltTester ==")
    printed = 0

    def pump():
        nonlocal printed
        st = _state.get(args.game, {})
        for line in st.get("steps", [])[printed:]:
            print("  " + line)
        printed = len(st.get("steps", []))

    try:
        result = {}
        worker = threading.Thread(target=lambda: result.setdefault(
            "ok", launch(args.game, wait=True, timeout_s=args.timeout)), daemon=True)
        worker.start()
        last_msg = None
        while worker.is_alive():
            pump()
            msg = _state.get(args.game, {}).get("message")
            if msg != last_msg and msg and msg.startswith("Waiting"):
                print("  " + msg, end="\r")
            last_msg = msg
            worker.join(1)
        pump()
    except LaunchError as exc:
        print(f"\nFAILED: {exc}")
        return 1
    st = _state.get(args.game, {})
    print("\n" + (st.get("message") or ""))
    return 0 if st.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
