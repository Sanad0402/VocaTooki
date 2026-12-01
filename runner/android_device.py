"""Android side of "Run on: Android": devices, the AltTester APK, port forwarding.

Used by the panel (/api/android/*) and by the run slots. Everything goes through the
SDK adb (BlueStacks' own HD-Adb.exe is v36 and kills the SDK server).

How an Android AltTester build reaches AltTester Desktop on this PC:
  the APK instance points at 127.0.0.1:13000 (see AltTesterAndroidBuild.cs), and
  `adb reverse tcp:13000 tcp:13000` makes the DEVICE's 127.0.0.1:13000 land on the PC.
  So the app connects to Desktop exactly like a WebGL tab or the Editor, and the
  panel drives it with the usual host/port, pinned by app_id.
"""

import json
import os
import re
import subprocess
import time
from pathlib import Path

ADB = Path(os.environ.get("ANDROID_ADB") or
           Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
if not ADB.exists():
    ADB = Path(r"C:\Work\Unity\Editor\2022.3.62f3\Editor\Data\PlaybackEngines\AndroidPlayer\SDK\platform-tools\adb.exe")

BLUESTACKS_EXE = Path(os.environ.get("BLUESTACKS_EXE") or r"C:\Program Files\BlueStacks_polar\HD-Player.exe")
BLUESTACKS_ADB = os.environ.get("BLUESTACKS_ADB") or "127.0.0.1:6610"
PACKAGE = "com.kideo.tech.voca.tooki.all_grades.en"
ALT_PORT = 13000
_NO_WINDOW = 0x08000000


class AndroidError(RuntimeError):
    pass


def _adb(*args, serial=None, timeout=60, check=True):
    if not ADB.exists():
        raise AndroidError(f"adb not found at {ADB} (set ANDROID_ADB)")
    cmd = [str(ADB)] + (["-s", serial] if serial else []) + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise AndroidError(f"adb {' '.join(args)} timed out after {timeout}s")
    if check and r.returncode != 0:
        raise AndroidError(f"adb {' '.join(args)} failed: {(r.stderr or r.stdout).strip()[:300]}")
    return (r.stdout or "") + (r.stderr or "")


def devices():
    """[{serial, state, model, kind}] - kind is 'emulator' for BlueStacks/AVD ports."""
    out = _adb("devices", "-l", check=False)
    found = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("*"):
            continue
        serial, state = parts[0], parts[1]
        model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), "")
        kind = "emulator" if (":" in serial or serial.startswith("emulator-")) else "device"
        found.append({"serial": serial, "state": state, "model": model, "kind": kind})
    return found


def connect_bluestacks(timeout=90):
    """Start BlueStacks if needed and attach adb to it. Returns the serial."""
    if any(d["serial"] == BLUESTACKS_ADB and d["state"] == "device" for d in devices()):
        return BLUESTACKS_ADB
    out = _adb("connect", BLUESTACKS_ADB, check=False, timeout=15)
    if "connected" in out and "cannot" not in out:
        return BLUESTACKS_ADB
    if not BLUESTACKS_EXE.exists():
        raise AndroidError(f"BlueStacks not found at {BLUESTACKS_EXE} and nothing answers on {BLUESTACKS_ADB}")
    subprocess.Popen([str(BLUESTACKS_EXE), "--guest", "--present=embed", "--chrome=windows"],
                     creationflags=0x00000008 | 0x00000200, close_fds=True)
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(5)
        out = _adb("connect", BLUESTACKS_ADB, check=False, timeout=15)
        if "connected" in out and "cannot" not in out:
            # 'connected' can precede boot completion; wait for the system to be up.
            boot_end = time.time() + 120
            while time.time() < boot_end:
                if _adb("shell", "getprop", "sys.boot_completed", serial=BLUESTACKS_ADB, check=False).strip() == "1":
                    return BLUESTACKS_ADB
                time.sleep(3)
            return BLUESTACKS_ADB
    raise AndroidError(f"BlueStacks did not come up on {BLUESTACKS_ADB} within {timeout}s")


def latest_apk(root=None):
    """(apk path, build-info dict) of the newest OK Android build, or (None, {}).

    Layout since 01/12/2026: <root>\\Android\\<version>_<sha>\\*.apk; latest_android.txt
    names that folder. Same root as runner.targets (ALTTESTER_BUILDS overrides it)."""
    root = Path(root or os.environ.get("ALTTESTER_BUILDS") or r"C:\Work\AltTester Builds")
    pointer = root / "latest_android.txt"
    out_dir = Path(pointer.read_text(encoding="utf-8").strip()) if pointer.exists() else None
    if out_dir is None or not out_dir.exists():
        return None, {}
    apk = next(iter(sorted(out_dir.glob("*.apk"))), None)
    info = {}
    try:
        info = json.loads((out_dir / "build-info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return apk, info


def installed_version(serial):
    out = _adb("shell", "dumpsys", "package", PACKAGE, serial=serial, check=False, timeout=30)
    m = re.search(r"versionName=(\S+)", out)
    code = re.search(r"versionCode=(\d+)", out)
    return (m.group(1) if m else None), (int(code.group(1)) if code else None)


def install(serial, apk, log=print):
    """Install the AltTester APK (replacing any store copy: different signature)."""
    apk = Path(apk)
    if not apk.exists():
        raise AndroidError(f"APK not found: {apk}")
    log(f"[Android] installing {apk.name} ({apk.stat().st_size // (1024 * 1024)} MB) on {serial} ...")
    out = _adb("install", "-r", "-g", str(apk), serial=serial, check=False, timeout=900)
    if "Success" in out:
        return True
    if any(k in out for k in ("INSTALL_FAILED_UPDATE_INCOMPATIBLE", "signatures do not match",
                                "INSTALL_FAILED_VERSION_DOWNGRADE")):
        # The store build is installed: different signature, and often a NEWER version
        # than the commit being tested (5.0.1/196 vs 5.0.0/192 on 2026-12-01). Either way
        # it has to go first; its data on the test device goes with it.
        log("[Android] a store copy is installed (other signature / newer version) - removing it first")
        _adb("uninstall", PACKAGE, serial=serial, check=False, timeout=120)
        out = _adb("install", "-r", "-g", str(apk), serial=serial, check=False, timeout=900)
        if "Success" in out:
            return True
    raise AndroidError(f"install failed: {out.strip()[-300:]}")


def forward_alttester(serial, port=ALT_PORT):
    """Device's 127.0.0.1:<port> -> this PC's <port> (AltTester Desktop)."""
    _adb("reverse", f"tcp:{port}", f"tcp:{port}", serial=serial)
    return f"tcp:{port}" in _adb("reverse", "--list", serial=serial, check=False)


def launch(serial):
    _adb("shell", "am", "force-stop", PACKAGE, serial=serial, check=False)
    out = _adb("shell", "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1",
               serial=serial, check=False, timeout=60)
    if "Events injected: 1" not in out and "monkey aborted" in out:
        raise AndroidError(f"could not launch {PACKAGE}: {out.strip()[-200:]}")


def prepare(serial=None, apk=None, log=print):
    """Device ready + APK installed + port forwarded + app launched. Returns the serial.

    serial None -> the first connected device, else BlueStacks (started if needed).
    apk None -> the newest OK Android AltTester build.
    """
    if serial is None:
        live = [d for d in devices() if d["state"] == "device"]
        serial = live[0]["serial"] if live else connect_bluestacks()
    log(f"[Android] device {serial}")
    if apk is None:
        apk, info = latest_apk()
        if apk is None:
            raise AndroidError("no Android AltTester build yet - run build_alttester.ps1 -Platforms android")
        want = (info.get("appVersion"), info.get("buildCode"))
        have = installed_version(serial)
        if have == want and all(want):
            log(f"[Android] {PACKAGE} {have[0]} ({have[1]}) already installed - skipping the install")
        else:
            install(serial, apk, log=log)
    else:
        install(serial, apk, log=log)
    if not forward_alttester(serial):
        raise AndroidError("adb reverse tcp:13000 did not take")
    log(f"[Android] adb reverse tcp:{ALT_PORT} -> PC:{ALT_PORT} (AltTester Desktop)")
    launch(serial)
    log(f"[Android] launched {PACKAGE}")
    return serial


def status():
    apk, info = latest_apk()
    try:
        devs = devices()
    except AndroidError as exc:
        devs, err = [], str(exc)
    else:
        err = ""
    return {"adb": str(ADB), "adb_ok": ADB.exists(), "devices": devs, "error": err,
            "bluestacks": BLUESTACKS_EXE.exists(), "bluestacks_adb": BLUESTACKS_ADB,
            "apk": str(apk) if apk else "", "build": info}
