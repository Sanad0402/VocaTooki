"""The panel's Builds tab: start, watch and stop an AltTester player build.

One build at a time (a Unity batch build takes the CPU anyway). The work itself is
build_alttester.ps1, unchanged: it syncs the dedicated worktree(s) to a commit, puts
AltTester in, builds the player(s) into C:\\Work\\AltTester Builds and resets the
worktree. Nothing here touches the dev checkout.

Source of the build (the user's choice in the tab):
  head    the dev checkout's CURRENT COMMIT (C:\\Work\\voca_tooki HEAD) - "build what I
          have after my pull and rebase". Uncommitted changes are NOT built: the
          worktree checks out the commit, and the tab says how many files are dirty.
  master  origin/master, fetched fresh by the script.

The script is started with its console redirected to a FILE (never a pipe: Unity's
compile helpers inherit the handles and a pipe nobody drains froze two builds on
2026-12-01, see the memory note). The tab tails that file.
"""

import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "build_alttester.ps1"
DEV_PROJECT = Path(os.environ.get("VT_DEV_PROJECT") or r"C:\Work\voca_tooki")
BUILDS_ROOT = Path(os.environ.get("ALTTESTER_BUILDS") or r"C:\Work\AltTester Builds")
WORKTREE_MARK = r"C:\Work\voca_tooki_build"        # both build worktrees start with this
PLATFORMS = ("webgl", "android")
SOURCES = ("head", "master")
_NO_WINDOW = 0x08000000
_NEW_GROUP = 0x00000200


class BuildError(RuntimeError):
    pass


def _git(*args, timeout=15):
    try:
        r = subprocess.run(["git", "-C", str(DEV_PROJECT)] + list(args), capture_output=True, text=True,
                           timeout=timeout, creationflags=_NO_WINDOW, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BuildError(f"git {' '.join(args)}: {exc}")
    if r.returncode != 0:
        raise BuildError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout.strip()


def source_info():
    """What the two source choices mean right now (branch, commit, subject, dirty count)."""
    info = {"dev_project": str(DEV_PROJECT), "ok": DEV_PROJECT.exists()}
    if not info["ok"]:
        info["error"] = f"dev checkout not found at {DEV_PROJECT}"
        return info
    try:
        info["branch"] = _git("rev-parse", "--abbrev-ref", "HEAD")
        info["head"] = _git("rev-parse", "HEAD")
        info["head_subject"] = _git("log", "-1", "--format=%s (%cr)", "HEAD")
        porcelain = _git("status", "--porcelain", "--untracked-files=no")
        info["dirty"] = len([l for l in porcelain.splitlines() if l.strip()])
        try:
            info["origin_master"] = _git("rev-parse", "origin/master")
            info["origin_subject"] = _git("log", "-1", "--format=%s (%cr)", "origin/master")
        except BuildError:
            info["origin_master"], info["origin_subject"] = "", "(not fetched yet)"
        try:
            counts = _git("rev-list", "--left-right", "--count", "HEAD...origin/master").split()
            info["ahead"], info["behind"] = int(counts[0]), int(counts[1])
        except (BuildError, ValueError, IndexError):
            info["ahead"] = info["behind"] = None
    except BuildError as exc:
        info["ok"] = False
        info["error"] = str(exc)
    return info


def build_command(platforms, commit, clean=False, script=SCRIPT):
    """The exact PowerShell command line the tab runs (kept pure for the unit test)."""
    plats = [p.strip().lower() for p in platforms if p and p.strip()]
    bad = [p for p in plats if p not in PLATFORMS]
    if bad:
        raise BuildError(f"unknown platform(s): {', '.join(bad)}")
    if not plats:
        raise BuildError("pick at least one platform")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
           "-Platforms", ",".join(plats), "-Commit", commit]
    if not clean:
        cmd.append("-KeepAddressablesCache")
    return cmd


class BuildManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self.current = None          # dict while a build runs / after it ended (the last one)

    # ---- state ----------------------------------------------------------
    def running(self):
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def start(self, platforms, source="head", clean=False):
        if source not in SOURCES:
            raise BuildError(f"unknown source '{source}' (head or master)")
        if self.running():
            raise BuildError("a build is already running - stop it first")
        if not SCRIPT.exists():
            raise BuildError(f"{SCRIPT} not found")
        if source == "head":
            commit = _git("rev-parse", "HEAD")
            label = f"repo HEAD {commit[:9]} ({_git('rev-parse', '--abbrev-ref', 'HEAD')})"
        else:
            commit, label = "origin/master", "origin/master (fetched fresh)"
        cmd = build_command(platforms, commit, clean)
        (BUILDS_ROOT / "logs").mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        log = BUILDS_ROOT / "logs" / f"console_{stamp}_panel.log"
        handle = open(log, "wb")
        try:
            proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=handle, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW | _NEW_GROUP, close_fds=True)
        except OSError as exc:
            handle.close()
            raise BuildError(f"could not start PowerShell: {exc}")
        handle.close()                       # the child holds its own handle
        with self._lock:
            self._proc = proc
            self.current = {
                "pid": proc.pid, "platforms": [p.lower() for p in platforms], "source": source,
                "source_label": label, "commit": commit, "clean": bool(clean), "log": str(log),
                "started": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "started_ts": time.time(),
                "ended": "", "exit_code": None, "stopped": False,
            }
        return dict(self.current)

    def stop(self):
        with self._lock:
            proc, cur = self._proc, self.current
        if proc is None or proc.poll() is not None:
            return {"stopped": False, "reason": "no build is running"}
        # The script's children (Unity.exe among them) go with it: /T.
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=_NO_WINDOW)
        # A Unity that re-parented survives /T. Only a Unity on a BUILD worktree is ours;
        # never touch an Editor on the dev checkout.
        killed = kill_worktree_unity()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            pass
        with self._lock:
            if cur is not None:
                cur["stopped"] = True
        self._note_log("[STOP] build stopped from the panel" + (f"; Unity pid(s) {killed} ended" if killed else ""))
        return {"stopped": True, "unity_killed": killed}

    def _note_log(self, line):
        cur = self.current
        if not cur:
            return
        try:
            with open(cur["log"], "ab") as fh:
                fh.write(("\n" + line + "\n").encode("utf-8"))
        except OSError:
            pass

    def status(self):
        with self._lock:
            proc, cur = self._proc, dict(self.current) if self.current else None
        if cur is None:
            return {"running": False, "current": None}
        code = proc.poll() if proc is not None else None
        running = proc is not None and code is None
        if not running and cur.get("exit_code") is None and proc is not None:
            with self._lock:
                self.current["exit_code"] = code
                self.current["ended"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            cur = dict(self.current)
        cur["elapsed"] = int(time.time() - cur.get("started_ts", time.time()))
        cur["ok"] = (not running) and cur.get("exit_code") == 0 and not cur.get("stopped")
        try:
            cur["log_size"] = os.path.getsize(cur["log"])
        except OSError:
            cur["log_size"] = 0
        return {"running": running, "current": cur}

    def log(self, offset=0, limit=200_000):
        """Bytes of the console log from ``offset`` (decoded), and the next offset."""
        cur = self.current
        if not cur:
            return {"text": "", "next": 0}
        try:
            with open(cur["log"], "rb") as fh:
                fh.seek(max(0, int(offset)))
                data = fh.read(limit)
                nxt = fh.tell()
        except OSError:
            return {"text": "", "next": offset}
        text = data.decode("utf-8", errors="replace")
        text = re.sub(r"\x1b\[[0-9;]*m", "", text)      # PowerShell colour codes
        return {"text": text, "next": nxt}


def kill_worktree_unity():
    """End Unity processes whose -projectPath is a build worktree. Returns the pids."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='Unity.exe'\" | "
          "Where-Object { $_.CommandLine -like '*-projectPath*" + WORKTREE_MARK + "*' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=30, creationflags=_NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [int(x) for x in out.split() if x.strip().isdigit()]


manager = BuildManager()
