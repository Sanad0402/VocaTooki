"""runner/targets.py, runner/slots.py, runner/android_device.py - the offline parts."""

import json
import time
from datetime import datetime

import pytest

from runner import android_device, slots, targets


DESKTOP_LOG = """\
2026-11-30 20:01:36: [AltTester® Server] 2026-11-30 20:01:36.2737| [Error] Connection refused: Client is probably trying to connect with the wrong protocol type.
2026-11-30 20:01:42: [AltTester® Server] 2026-11-30 20:01:42.3600| App '__default__', 'WebGLPlayer', 'Windows 10', 'n/a' and '39D3B358' connected.
2026-11-30 20:01:42: [AltTester® Server] 2026-11-30 20:01:42.5319| App '__default__', 'WebGLPlayer', 'Windows 10', 'n/a' and '39D3B358' connected for live update.
2026-11-30 20:02:27: [AltTester® Server] 2026-11-30 20:02:27.2252| App '__default__', 'WebGLPlayer', 'Windows 10', 'n/a' and '39D3B34B' disconnected.
2026-11-30 20:07:37: [AltTester® Server] 2026-11-30 20:07:37.4352| App '__default__', 'WindowsEditor', 'Windows 11  (10.0.26300) 64bit', '73e6' and '39D3B360' connected.
2026-11-30 20:10:00: [AltTester® Server] 2026-11-30 20:10:00.0000| App '__default__', 'Android', 'Android OS 16', 'abc' and '39D3B4A0' connected.
2026-11-30 20:11:00: [AltTester® Server] 2026-11-30 20:11:00.0000| App '__default__', 'WebGLPlayer', 'Windows 10', 'n/a' and '39D3B358' disconnected.
"""


@pytest.fixture
def desktop_logs(tmp_path, monkeypatch):
    (tmp_path / "20261130200000.log").write_text(DESKTOP_LOG, encoding="utf-8")
    monkeypatch.setattr(targets, "DESKTOP_LOGS", tmp_path)
    return tmp_path


def test_desktop_apps_tracks_connect_and_disconnect(desktop_logs):
    live = targets.desktop_apps()
    assert live == {"39D3B360": "WindowsEditor", "39D3B4A0": "Android"}   # 358 disconnected, 34B never live


def test_desktop_apps_since_filters_by_connect_time(desktop_logs):
    since = datetime(2026, 11, 30, 20, 9, 0)
    assert targets.desktop_apps(since) == {"39D3B4A0": "Android"}


def test_wait_for_app_picks_the_platform(desktop_logs):
    since = datetime(2026, 11, 30, 20, 0, 0)
    assert targets.wait_for_app("Android", since, timeout=1, log=lambda *_: None) == "39D3B4A0"
    with pytest.raises(targets.TargetError):
        targets.wait_for_app("WebGLPlayer", since, timeout=1, log=lambda *_: None)   # 358 is gone


def test_list_builds_reads_one_folder_per_platform_build(tmp_path, monkeypatch):
    """Layout since 01/12/2026: <root>\\<Platform>\\<version>_<sha>\\ with the player and
    build-info.json only. A folder without a player (half-built, or logs only) is skipped."""
    root = tmp_path / "AltTester Builds"
    web = root / "WebGL" / "5.0.0_a331be3f6"
    web.mkdir(parents=True)
    (web / "index.html").write_text("<html>", encoding="utf-8")
    (web / "build-info.json").write_text(json.dumps({"appVersion": "5.0.0", "commit": "a331be3f6cc36f",
                                                     "builtAt": "2026-12-01T12:00:58"}), encoding="utf-8")
    old_web = root / "WebGL" / "5.0.0_37057c2fc"            # build-info but no player: not listed
    old_web.mkdir(parents=True)
    (old_web / "build-info.json").write_text(json.dumps({"appVersion": "5.0.0", "builtAt": "2026-11-30T19:00:00"}), encoding="utf-8")
    apk_dir = root / "Android" / "5.0.0_37057c2fc"
    apk_dir.mkdir(parents=True)
    (apk_dir / "VocaTooki-AltTester_5.0.0_192.apk").write_bytes(b"x" * 2048)
    (apk_dir / "build-info.json").write_text(json.dumps({"appVersion": "5.0.0", "commit": "37057c2fc34974da",
                                                         "builtAt": "2026-12-01T02:06:56"}), encoding="utf-8")
    (root / "logs").mkdir()
    (root / "logs" / "WebGL_5.0.0_a331be3f6.log").write_text("log", encoding="utf-8")
    monkeypatch.setattr(targets, "BUILDS_ROOT", root)

    builds = targets.list_builds()
    assert [b["id"] for b in builds] == ["webgl/5.0.0_a331be3f6", "android/5.0.0_37057c2fc"]   # newest first
    assert builds[0]["commit"] == "a331be3f6" and builds[0]["platforms"]["WebGL"]["artifact"] == str(web)
    assert targets.build_for("webgl")["output"] == str(web)
    assert targets.build_for("android")["artifact"].endswith("VocaTooki-AltTester_5.0.0_192.apk")
    assert targets.build_for("android", "android/5.0.0_37057c2fc")["output"] == str(apk_dir)
    with pytest.raises(targets.TargetError):
        targets.build_for("webgl", "android/5.0.0_37057c2fc")        # an Android folder has no WebGL player


def test_prepare_leaves_the_editor_target_alone():
    cfg = {"target": "editor", "platform": "WindowsEditor", "app_id": ""}
    assert targets.prepare("editor", dict(cfg), log=lambda *_: None) == cfg
    with pytest.raises(targets.TargetError):
        targets.prepare("ios", {}, log=lambda *_: None)


def test_android_devices_parses_adb_output(monkeypatch):
    out = ("List of devices attached\n"
           "127.0.0.1:6610         device product:polar model:SM_S942B device:x86_64 transport_id:3\n"
           "R58M1234ABC            unauthorized transport_id:4\n")
    monkeypatch.setattr(android_device, "_adb", lambda *a, **k: out)
    devs = android_device.devices()
    assert devs == [{"serial": "127.0.0.1:6610", "state": "device", "model": "SM_S942B", "kind": "emulator"},
                    {"serial": "R58M1234ABC", "state": "unauthorized", "model": "", "kind": "device"}]


def test_slot_listing_marks_an_offline_worker(monkeypatch):
    sm = slots.SlotManager(panel_started=time.time())
    monkeypatch.setattr(sm, "_health", lambda slot: None)
    listed = sm.list({"state": "running", "progress": {"x": 1}, "target": {"target": "webgl"}})
    assert listed[0] == {"id": "A", "kind": "local", "state": "running", "progress": {"x": 1}, "target": {"target": "webgl"}}
    assert listed[1]["id"] == "B" and listed[1]["state"] == "offline"


def test_slot_proxy_reports_an_unreachable_worker():
    sm = slots.SlotManager(panel_started=time.time())
    sm_ports = dict(slots.WORKER_PORTS)
    slots.WORKER_PORTS["B"] = 1          # nothing listens on port 1
    try:
        code, payload = sm.request("B", "GET", "/api/status", timeout=1)
        assert code == 503 and "unreachable" in payload["error"]
    finally:
        slots.WORKER_PORTS.update(sm_ports)


def test_finish_closes_the_browser_only_for_webgl_runs(monkeypatch):
    calls = []
    monkeypatch.setattr(targets, "close_test_browsers", lambda log=print: calls.append("closed") or 1)
    assert targets.finish({"target": "editor"}) == 0
    assert targets.finish({"target": "android"}) == 0
    assert targets.finish(None) == 0
    assert calls == []
    assert targets.finish({"target": "webgl"}) == 1
    assert calls == ["closed"]


def test_after_run_hooks_get_the_target_and_never_break_the_run():
    from runner import core
    seen = []
    def good(target, log): seen.append(target.get("target"))
    def bad(target, log): raise RuntimeError("boom")
    saved = list(core.AFTER_RUN_HOOKS)
    core.AFTER_RUN_HOOKS[:] = [bad, good]
    try:
        m = core.RunManager()
        m._target = {"target": "webgl", "app_id": "X"}
        logged = []
        m._log = lambda line: logged.append(line)
        m._after_run()                                   # the bad hook must not stop the good one
    finally:
        core.AFTER_RUN_HOOKS[:] = saved
    assert seen == ["webgl"]
    assert any("boom" in l for l in logged)
