"""Smoke test for the AltTester WebGL build, driven through real screen taps.

    .venv\\Scripts\\python Scripts\\webgl_smoke.py --app-id 39D3B360
    .venv\\Scripts\\python Scripts\\webgl_smoke.py            # newest WebGL app AltTester Desktop logged

Serve the build with  Scripts\\serve_webgl.py --test-browser  first: from a local
server the backend refuses CORS, so login only works in that test profile.
--app-id pins the driver to ONE app - with a second WebGL tab connected, both are
'__default__' and the driver would otherwise pick either.

Steps (each one must pass before the next; a screenshot per step):
  1. start screen  - NewStartScene with the WebGL landing (Start FREE trial / Login)
  2. login form    - tap the landing "Login" (ChoosePanel/Login) -> UserInputField
  3. log in        - the .env QA account via the framework login -> hub
  4. map           - open_feature("map"): the map really shows (its own markers)
  5. treasure isl. - open_feature("treasure island"): an Addressables scene loads
  6. back to hub   - return_to_start
(Audiobooks: open_audiobooks exists but is not in the run for now.)
Already logged in? Step 1 first taps Logout -> Yes, so the login flow always runs.
Evidence: reports/webgl_smoke/<stamp>/NN_<step>.png
"""

import argparse
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from alttester import AltDriver, By  # noqa: E402

DESKTOP_LOGS = Path.home() / ".alttester" / "DesktopLogs"


def load_env():
    env = REPO / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def newest_webgl_app():
    """AppId of the WebGL app that most recently connected and is still connected."""
    logs = sorted(DESKTOP_LOGS.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        return None
    state = {}
    pat = re.compile(r"App '__default__', 'WebGLPlayer', .* and '([0-9A-F]+)' (connected|disconnected)\.$")
    for line in logs[0].read_text(encoding="utf-8", errors="replace").splitlines():
        m = pat.search(line)
        if m:
            state.pop(m.group(1), None)
            state[m.group(1)] = m.group(2)
    live = [app for app, s in state.items() if s == "connected"]
    return live[-1] if live else None


class Skip(Exception):
    """A step that cannot run for a stated reason - reported, never counted as a pass."""


class Smoke:
    def __init__(self, driver, out_dir):
        self.d = driver
        self.out = out_dir
        self.results = []
        self.t0 = time.time()

    def shot(self, name):
        path = self.out / f"{len(self.results) + 1:02d}_{name}.png"
        try:
            self.d.get_png_screenshot(str(path))
        except Exception as exc:  # noqa: BLE001 - a missing frame never fails the smoke
            print(f"    (screenshot failed: {exc})")
        return path

    def step(self, name, fn):
        started = time.time()
        try:
            detail = fn() or ""
            status = "PASS"
        except Skip as exc:
            status, detail = "SKIP", str(exc)
        except Exception as exc:  # noqa: BLE001 - reported per step
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        frame = self.shot(name)
        self.results.append((name, status, detail, time.time() - started, frame.name))
        print(f"[{int(time.time() - self.t0):4d}s] {status}  {name:<15} {detail}", flush=True)
        return status != "FAIL"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--app-id", help="AltTester AppId of the WebGL tab to drive (default: newest connected)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=13000)
    args = ap.parse_args()

    load_env()
    user, password = os.environ.get("VT_USERNAME"), os.environ.get("VT_PASSWORD")
    if not user or not password:
        sys.exit("VT_USERNAME / VT_PASSWORD missing from .env")

    app_id = args.app_id or newest_webgl_app()
    if not app_id:
        sys.exit("No connected WebGL app found in the AltTester Desktop log - open the build first.")

    from Utilities import utilsdemo
    from Pages.start_screen import StartScreen
    from vocatooki import ui_actions, login_session
    utilsdemo.RUN_PLATFORM = "WebGL"

    out = REPO / "reports" / "webgl_smoke" / datetime.now().strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    print(f"WebGL smoke on app {app_id} -> evidence in {out}")

    d = AltDriver(host=args.host, port=args.port, timeout=60, app_id=app_id)
    s = Smoke(d, out)
    try:
        def logged_in():
            return d.get_static_property("AppInfo", "Instance.ActiveUser", "Assembly-CSharp") is not None

        def start_screen():
            note = ""
            if logged_in():
                # Start from the landing so the whole login flow is exercised: log out
                # the way a user does - tap Logout, then Yes - and prove it worked.
                login_session.return_to_start(d)
                if not ui_actions.press_object(d, "LogoutButton", expect=("YesButton",)):
                    raise AssertionError("tapped Logout but no confirmation (YesButton) appeared")
                if not ui_actions.press_object(d, "YesButton", gone=("YesButton",)):
                    raise AssertionError("tapped Yes on the logout confirmation but it stayed")
                deadline = time.time() + 30
                while time.time() < deadline and (logged_in() or not landing_showing()):
                    time.sleep(1)
                if logged_in() or not landing_showing():
                    raise AssertionError("still logged in 30s after tapping Logout -> Yes")
                note = "was logged in -> tapped Logout, Yes -> landing; "
            scene = d.get_current_scene()
            if scene != "NewStartScene":
                raise AssertionError(f"scene is {scene}")
            if not ui_actions.wait_for_any(d, ("Login", "UserInputField", "GO-Map"), timeout=30):
                raise AssertionError("neither the landing Login, the login form nor the hub is showing")
            w, h = d.get_application_screensize()
            return f"{note}NewStartScene, {len(d.get_all_elements(enabled=True))} objects, screen {w}x{h}"

        # GO-Map exists (active) BEHIND the WebGL landing, so it never proves a login.
        # The landing's own ChoosePanel/Login button is what says "not logged in".
        def landing_showing():
            return any(o.enabled for o in d.find_objects(By.PATH, "//ChoosePanel/Login"))

        def login_form():
            if ui_actions.wait_for_any(d, ("UserInputField",), timeout=1):
                return "login form already showing"
            if not landing_showing():
                raise AssertionError("no landing 'Login' and no login form - is a session already open?")
            if not ui_actions.press_object(d, "Login", expect=("UserInputField",)):
                raise AssertionError("tapped the landing 'Login' but the login form did not open")
            return "tapped landing 'Login' -> login form open"

        def log_in():
            StartScreen(d, utilsdemo=utilsdemo).login(user, password)
            utilsdemo.wait_for_start_scene_ready(d)
            utilsdemo.handle_gender_select(d, timeout=8)
            deadline = time.time() + 30
            while time.time() < deadline and (landing_showing()
                                              or ui_actions.wait_for_any(d, ("UserInputField",), timeout=0.5)):
                time.sleep(1)
            if landing_showing() or ui_actions.wait_for_any(d, ("UserInputField",), timeout=0.5):
                raise AssertionError("still on the landing / login form 30s after logging in")
            # AppInfo.ActiveUser is None until a real login (login_session.app_backend falls
            # back to Config.serverUrl, which is set even when logged OUT - no proof).
            if d.get_static_property("AppInfo", "Instance.ActiveUser", "Assembly-CSharp") is None:
                raise AssertionError("AppInfo.ActiveUser is empty - the app has no logged-in user")
            backend = d.get_static_property("AppInfo", "Instance.ActiveUser.backend", "Assembly-CSharp")
            return f"logged in as {user} (ActiveUser on {backend}); landing gone"

        def open_map():
            if not utilsdemo.open_feature(d, "map"):
                raise AssertionError("open_feature('map') failed - see the [Feature] log line")
            time.sleep(4)
            return f"scene {d.get_current_scene()} (open_feature verified the map's own markers)"

        def hub_has(feature):
            from vocatooki.map_navigation import APP_FEATURES
            button = APP_FEATURES[feature]["button"]
            login_session.return_to_start(d)
            return bool(ui_actions.wait_for_any(d, (button,), timeout=20)), button

        def open_audiobooks():
            present, button = hub_has("audiobook")
            if not present:
                raise Skip(f"'{button}' is not on this account's hub - the Audiobook feature is off "
                           f"for {user}; use an account that has it to cover audiobooks")
            if not utilsdemo.open_feature(d, "audiobook"):
                raise AssertionError("open_feature('audiobook') failed - see the [Feature] log line")
            time.sleep(8)
            return f"scene {d.get_current_scene()}, {len(d.get_all_elements(enabled=True))} objects"

        def open_treasure_island():
            present, button = hub_has("treasure island")
            if not present:
                raise Skip(f"'{button}' is not on this account's hub")
            if not utilsdemo.open_feature(d, "treasure island"):
                raise AssertionError("open_feature('treasure island') failed - see the [Feature] log line")
            time.sleep(3)
            # First visit shows an intro pager over the back button: tap its Skip.
            from vocatooki import treasure_island
            skipped = treasure_island.ti_skip_intro(d)
            if skipped and any(o.enabled for o in d.find_objects(By.NAME, "Skip")):
                raise AssertionError("tapped the intro's Skip but the intro is still showing")
            return (f"scene {d.get_current_scene()} (Addressables scene loaded and verified)"
                    + ("; tapped intro Skip" if skipped else ""))

        def back_to_hub():
            if not login_session.return_to_start(d):
                raise AssertionError("could not return to the hub")
            return f"scene {d.get_current_scene()}"

        # Audiobooks are left out for now (user, 2026-11-30); open_audiobooks is kept for later.
        steps = (("start_screen", start_screen), ("login_form", login_form), ("log_in", log_in),
                 ("map", open_map), ("treasure_island", open_treasure_island),
                 ("back_to_hub", back_to_hub))
        for name, fn in steps:
            if not s.step(name, fn):
                break
    finally:
        try:
            d.stop()
        except Exception:
            pass

    total = len(steps)
    passed = [r[0] for r in s.results if r[1] == "PASS"]
    skipped = [r for r in s.results if r[1] == "SKIP"]
    failed = [r for r in s.results if r[1] == "FAIL"]
    not_run = [n for n, _ in steps if n not in [r[0] for r in s.results]]
    verdict = "FAILED" if failed or not_run else ("PASSED WITH SKIPS" if skipped else "PASSED")
    print(f"\nWEBGL SMOKE {verdict}: {len(passed)}/{total} passed, {len(skipped)} skipped, "
          f"{len(failed)} failed  (evidence: {out})")
    for r in skipped:
        print(f"NOT COVERED: {r[0]} - {r[2]}")
    for n in not_run:
        print(f"NOT RUN: {n}")
    return 1 if failed or not_run else 0


if __name__ == "__main__":
    sys.exit(main())
