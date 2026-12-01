"""Where a run plays - "Run on" in the Run dialog.

  editor   Unity Editor. UNCHANGED: nothing is prepared, the run connects to whatever
           app AltTester Desktop has (the "Unity + AltTester" button opens it).
  webgl    A WebGL AltTester build: the local web server is pointed at the chosen
           build, the CORS test browser is opened on it, and the run is pinned to the
           app that then connects (app_id), so a second tab/slot is never driven by mistake.
  android  An Android AltTester build: APK installed on the device (BlueStacks is
           started when nothing is connected), adb reverse tcp:13000, app launched,
           run pinned to the app that connects.

prepare() is called in the process that owns the run, right before RunManager.start,
and returns its log lines through ``log`` so the run's live log carries them.
"""

import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILDS_ROOT = Path(os.environ.get("ALTTESTER_BUILDS") or r"C:\Work\AltTester Builds")
DESKTOP_LOGS = Path.home() / ".alttester" / "DesktopLogs"
WEB_PORT = 8090
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
# Two profiles on purpose: Chrome hands a launch whose profile is already open to THAT
# running window (and drops --headless). A visible window must never swallow the
# headless launch, so each mode has its own profile folder.
TEST_PROFILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "VocaTookiWebGLTest"
TEST_PROFILE_HEADLESS = Path(os.environ.get("LOCALAPPDATA", ".")) / "VocaTookiWebGLTest-headless"
APP_CONNECT_TIMEOUT = 240

TARGETS = {
    "editor":  {"label": "Unity Editor", "platform": "WindowsEditor", "desktop_platform": "WindowsEditor",
                "hint": "As today: the Editor app AltTester Desktop already has (use ▶ Unity + AltTester to open it)."},
    "webgl":   {"label": "WebGL build", "platform": "WebGL", "desktop_platform": "WebGLPlayer",
                "hint": "Serves the chosen build locally and opens it in the CORS test browser; the run is pinned to that tab."},
    "android": {"label": "Android build", "platform": "Android", "desktop_platform": "Android",
                "hint": "Installs the chosen APK on the device (BlueStacks if nothing is plugged in), adb reverse 13000, launches it."},
}


class TargetError(RuntimeError):
    pass


# ---------------------------------------------------------------- builds

def list_builds():
    r"""Newest first: [{id, path, version, commit, builtAt, platforms: {<Platform>: {...}}}].

    Layout (since 01/12/2026): <root>\<Platform>\<version>_<sha>\ holds ONLY the player
    (WebGL: index.html + Build\ + StreamingAssets\; Android: the .apk) and its
    build-info.json; logs live in <root>\logs\. One entry per platform build, its id is
    "<platform>/<folder>", so the Run dialog's picker and build_for() stay as they were.
    """
    builds = []
    for name in ("WebGL", "Android"):
        base = BUILDS_ROOT / name
        if not base.is_dir():
            continue
        for folder in base.iterdir():
            info = folder / "build-info.json"
            if not (folder.is_dir() and info.exists()):
                continue
            try:
                data = json.loads(info.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            if name == "Android":
                apk = next(iter(sorted(folder.glob("*.apk"))), None)
                if apk is None:
                    continue
                artifact, summary = str(apk), f"APK {apk.stat().st_size // (1024 * 1024)} MB"
            else:
                if not (folder / "index.html").exists():
                    continue
                artifact, summary = str(folder), "player"
            builds.append({"id": f"{name.lower()}/{folder.name}", "path": str(folder),
                           "version": data.get("appVersion", ""), "commit": (data.get("commit") or "")[:9],
                           "builtAt": data.get("builtAt", ""),
                           "platforms": {name: {"ok": True, "artifact": artifact, "output": str(folder), "summary": summary}}})
    builds.sort(key=lambda b: b.get("builtAt") or "", reverse=True)
    return builds


def build_for(target, build_id=None):
    """The build folder (platform output) to use: the chosen one, else the newest OK one."""
    want = {"webgl": "WebGL", "android": "Android"}.get(target)
    if not want:
        return None
    for b in list_builds():
        if build_id and b["id"] != build_id:
            continue
        p = b["platforms"].get(want)
        if p and p["ok"]:
            return {"build": b, "output": p["output"], "artifact": p["artifact"]}
    if build_id:
        raise TargetError(f"build '{build_id}' has no OK {want} output")
    raise TargetError(f"no {want} AltTester build yet - run build_alttester.ps1")


# ---------------------------------------------------------------- AltTester Desktop apps

_APP_LINE = re.compile(r"^(\S+ \S+): .*App '__default__', '([^']+)', .* and '([0-9A-F]+)' (connected|disconnected)\.$")


def desktop_apps(since=None):
    """{app_id: platform} of apps connected to AltTester Desktop (optionally only those
    whose last 'connected' line is at/after ``since``, a datetime)."""
    logs = sorted(DESKTOP_LOGS.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        return {}
    state, when, plat = {}, {}, {}
    for line in logs[0].read_text(encoding="utf-8", errors="replace").splitlines():
        m = _APP_LINE.search(line)
        if not m:
            continue
        stamp, platform, app_id, what = m.groups()
        state[app_id] = what
        plat[app_id] = platform
        if what == "connected":
            try:
                when[app_id] = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                when[app_id] = None
    live = {a: plat[a] for a, s in state.items() if s == "connected"}
    if since is not None:
        live = {a: p for a, p in live.items() if when.get(a) and when[a] >= since}
    return live


LOG_LAG_GRACE = 45          # seconds the app's socket may be up before we stop trusting the log


def test_browser_sockets():
    """Established connections from a test-profile Chrome to the AltTester server port:
    the WebGL game's own SDK link (one for commands, one for live update). This is the
    game's connection itself, not a log line about it, so it is never late."""
    script = ("$ids = Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
              "Where-Object { $_.CommandLine -like '*VocaTookiWebGLTest*' } | ForEach-Object { $_.ProcessId }; "
              f"Get-NetTCPConnection -RemotePort {13000} -State Established -ErrorAction SilentlyContinue | "
              "Where-Object { $ids -contains $_.OwningProcess } | ForEach-Object { $_.OwningProcess }")
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=30, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return len([l for l in out.splitlines() if l.strip().isdigit()])


def wait_for_app(desktop_platform, since, timeout=APP_CONNECT_TIMEOUT, log=print, alive=None):
    """The app id of the ``desktop_platform`` app that connected to AltTester Desktop
    after ``since`` (read from the Desktop's log), or "" when the app is demonstrably
    connected (``alive()`` true, e.g. the game's own socket to the server) but the
    Desktop has not written its log line within LOG_LAG_GRACE seconds.

    The Desktop's log lags: on 01/12/2026 16:06 the WebGL app connected at 16:06:24
    (the game's green panel said so and its socket was up), the line reached the log
    only after 16:11, and a run waiting on the log timed out at 240s. Unpinned, the
    driver still reaches the app by platform; pinning only matters when two apps of
    the SAME platform are connected, which the fallback reports.
    """
    end = time.time() + timeout
    last = -1
    alive_since = None
    while time.time() < end:
        apps = {a: p for a, p in desktop_apps(since).items() if p.startswith(desktop_platform)}
        if apps:
            app_id = sorted(apps)[-1]
            log(f"[Target] {desktop_platform} app {app_id} connected to AltTester Desktop")
            return app_id
        if alive is not None:
            try:
                up = bool(alive())
            except Exception:                        # noqa: BLE001 - diagnostic only
                up = False
            if up and alive_since is None:
                alive_since = time.time()
                log(f"[Target] the {desktop_platform} app holds its connection to the AltTester server; "
                    f"waiting up to {LOG_LAG_GRACE}s for AltTester Desktop to log it")
            elif not up:
                alive_since = None
            if alive_since is not None and time.time() - alive_since >= LOG_LAG_GRACE:
                others = {a: p for a, p in desktop_apps().items() if p.startswith(desktop_platform)}
                log(f"[Target] WARNING: AltTester Desktop has not logged the {desktop_platform} app after "
                    f"{LOG_LAG_GRACE}s although it is connected (its log lags, seen 01/12/2026); connecting "
                    f"by platform only" + (f" - other {desktop_platform} apps known: {others}" if others else ""))
                return ""
        waited = int(end - time.time())
        if waited // 30 != last:
            last = waited // 30
            try:
                seen = desktop_apps()
            except Exception as exc:                 # noqa: BLE001 - diagnostic only
                seen = {"error": str(exc)}
            log(f"[Target] waiting for a {desktop_platform} app to connect ({timeout - waited}s)... "
                f"apps connected now: {seen or 'none'}; looking since {since:%H:%M:%S}")
        time.sleep(3)
    raise TargetError(f"no {desktop_platform} app connected to AltTester Desktop within {timeout}s "
                      f"(is Desktop running? is the game still loading?)")


# ---------------------------------------------------------------- WebGL

_web = {"proc": None, "folder": None}


def _port_listening(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _served_folder():
    """What the server on WEB_PORT serves (its /__build), or None for an older/foreign server."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{WEB_PORT}/__build", timeout=3) as r:
            return json.loads(r.read().decode("utf-8")).get("folder")
    except Exception:                                # noqa: BLE001 - not our server
        return None


def serve_webgl(folder, log=print):
    """Serve ``folder`` on WEB_PORT (restarting our own server when the folder changes)."""
    folder = str(folder)
    if _web["proc"] is not None and _web["proc"].poll() is None and _web["folder"] == folder:
        log(f"[Target] web server already serving {folder} on :{WEB_PORT}")
        return
    if _web["proc"] is not None and _web["proc"].poll() is None:
        _web["proc"].terminate()
        _web["proc"] = None
        time.sleep(1)
    if _port_listening(WEB_PORT):
        # A server from an earlier panel process (or a hand-started serve_webgl.py) owns
        # the port. Keep it when it serves this very build; otherwise replace it.
        served = _served_folder()
        wanted = {Path(folder).resolve(), (Path(folder) / "WebGL").resolve()}
        if served and Path(served).resolve() in wanted:
            log(f"[Target] web server on :{WEB_PORT} already serves {folder}")
            _web["folder"] = folder
            return
        from runner.slots import _port_owner
        owner = _port_owner(WEB_PORT)
        log(f"[Target] :{WEB_PORT} serves {served or 'an unknown folder'} (pid {owner}) - replacing it with {folder}")
        if owner:
            subprocess.run(["taskkill", "/PID", str(owner), "/F"], capture_output=True, creationflags=0x08000000)
            time.sleep(1)
    cmd = [sys.executable, str(REPO / "Scripts" / "serve_webgl.py"), folder, "--no-browser", "--port", str(WEB_PORT)]
    _web["proc"] = subprocess.Popen(cmd, cwd=str(REPO), creationflags=0x00000008 | 0x00000200, close_fds=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _web["folder"] = folder
    for _ in range(20):
        if _port_listening(WEB_PORT):
            log(f"[Target] web server up: http://127.0.0.1:{WEB_PORT}/ -> {folder}")
            return
        time.sleep(0.5)
    raise TargetError(f"the web server did not come up on :{WEB_PORT}")


def open_test_browser(url, log=print, headless=True):
    """Chrome in its own test profile, web security off (CORS).

    Headless by default: a WebGL tab that is hidden or covered is drawn about once a
    second by Chrome, and AltTester handles commands per frame - every call then
    takes seconds and timed activities (Bubbles hard) are lost on the clock (seen
    2026-11-30: 30s-3min per bubble). Headless is never occluded. The run's
    screenshots still come from AltTester, so nothing is lost for the report.
    """
    if not CHROME.exists():
        raise TargetError(f"Chrome not found at {CHROME}")
    profile = TEST_PROFILE_HEADLESS if headless else TEST_PROFILE
    profile.mkdir(parents=True, exist_ok=True)
    args = [str(CHROME), f"--user-data-dir={profile}", "--disable-web-security", "--no-first-run",
            "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows", "--window-size=1400,850"]
    if headless:
        # Software GL (SwiftShader) on purpose: with the real GPU the headless game
        # dropped its AltTester connection after one activity (2026-11-30 23:14), while
        # SwiftShader carried a whole lesson. Its slower map load is handled by
        # map_navigation's wait for the level icons.
        args += ["--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                 "--ignore-gpu-blocklist",
                 # Nobody can see a headless game, but everybody could HEAR it: the
                 # game's voice came out of an invisible window (2026-12-01).
                 "--mute-audio"]
    else:
        args += ["--new-window"]
    subprocess.Popen(args + [url], close_fds=True, creationflags=0x00000008 | 0x00000200)
    log(f"[Target] opened the test browser ({'headless' if headless else 'window'}, profile "
        f"{profile.name}, web security off for CORS) -> {url}")


def close_test_browsers(log=print):
    """Close every Chrome of BOTH test profiles (a left-over tab holds an AltTester app slot
    and would be the app the run gets pinned to). wmic is gone on current Windows, so
    the process list comes from PowerShell's Get-CimInstance."""
    script = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
              "Where-Object { $_.CommandLine -like '*VocaTookiWebGLTest*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }")
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=40, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"[Target] WARNING: could not list test-browser processes: {exc}")
        return 0
    killed = len([l for l in out.splitlines() if l.strip().isdigit()])
    if killed:
        log(f"[Target] closed {killed} test-browser process(es) from an earlier run")
        time.sleep(3)
    return killed


# ---------------------------------------------------------------- entry point

def finish(target_info, log=print):
    """After a run ended (any way): a WebGL run closes its test browser. Left open, the
    invisible headless game kept talking after the run (2026-12-01), and any left-over
    tab holds one of AltTester's two app slots. The Editor and the Android app are
    left as they are. Registered on runner.core.AFTER_RUN_HOOKS by the panel."""
    if (target_info or {}).get("target") != "webgl":
        return 0
    n = close_test_browsers(log=log)
    if n:
        log("[Target] WebGL test browser closed (the run is over)")
    return n


def prepare(target, cfg, log=print):
    """Make the target ready and pin cfg (platform, app_id) to the app that connected."""
    target = (target or "editor").strip().lower()
    if target not in TARGETS:
        raise TargetError(f"unknown target '{target}'")
    spec = TARGETS[target]
    if target == "editor":
        return cfg                                   # untouched, by design
    since = datetime.now().replace(microsecond=0)
    chosen = build_for(target, cfg.get("build_id"))
    b = chosen["build"]
    log(f"[Target] {spec['label']}: build {b['version']} {b['commit']} ({b['builtAt'] or b['id']})")
    if target == "webgl":
        serve_webgl(chosen["output"], log=log)
        close_test_browsers(log=log)
        open_test_browser(f"http://127.0.0.1:{WEB_PORT}/", log=log,
                          headless=not bool(cfg.get("webgl_show_browser")))
    else:
        from runner import android_device
        try:
            serial = android_device.prepare(serial=(cfg.get("device") or None), apk=chosen["artifact"], log=log)
        except android_device.AndroidError as exc:
            raise TargetError(str(exc))
        cfg["device"] = serial
    app_id = wait_for_app(spec["desktop_platform"], since, log=log,
                          alive=(test_browser_sockets if target == "webgl" else None))
    cfg["platform"] = spec["platform"]
    cfg["app_id"] = app_id
    cfg["host"], cfg["port"] = "127.0.0.1", 13000
    return cfg


def status():
    try:
        apps = desktop_apps()
    except OSError:
        apps = {}
    return {"targets": [{"key": k, **v} for k, v in TARGETS.items()],
            "web_server": _port_listening(WEB_PORT), "web_port": WEB_PORT,
            "apps": [{"app_id": a, "platform": p} for a, p in sorted(apps.items())],
            "builds": list_builds()[:20]}
