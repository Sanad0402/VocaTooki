"""The panel's Builds tab (runner/builds.py): command composition and the manager's
state machine, without PowerShell, git or Unity."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runner import builds  # noqa: E402


def test_build_command_passes_platforms_commit_and_cache_flag():
    cmd = builds.build_command(["WebGL", "android"], "abc123", clean=False, script=Path("x.ps1"))
    assert cmd[:5] == ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    assert cmd[6:10] == ["-Platforms", "webgl,android", "-Commit", "abc123"]
    assert cmd[-1] == "-KeepAddressablesCache"


def test_build_command_clean_drops_the_cache_flag():
    cmd = builds.build_command(["webgl"], "origin/master", clean=True, script=Path("x.ps1"))
    assert "-KeepAddressablesCache" not in cmd


@pytest.mark.parametrize("plats", [[], ["ios"], ["webgl", "mac"]])
def test_build_command_rejects_bad_platforms(plats):
    with pytest.raises(builds.BuildError):
        builds.build_command(plats, "abc", script=Path("x.ps1"))


def test_manager_runs_one_build_at_a_time_and_tails_its_log(tmp_path, monkeypatch):
    """A fake 'script' (python printing lines) stands in for PowerShell."""
    monkeypatch.setattr(builds, "BUILDS_ROOT", tmp_path)
    monkeypatch.setattr(builds, "SCRIPT", Path(__file__))          # exists; never run
    monkeypatch.setattr(builds, "_git", lambda *a, **k: "deadbeefcafe" if a[0] == "rev-parse" and a[1] == "HEAD" else "master")
    fake = [sys.executable, "-c", "import time; print('step one'); time.sleep(0.4); print('BUILD OK')"]
    monkeypatch.setattr(builds, "build_command", lambda platforms, commit, clean=False, script=None: fake)

    m = builds.BuildManager()
    cur = m.start(["webgl"], source="head")
    assert cur["commit"] == "deadbeefcafe" and cur["platforms"] == ["webgl"]
    assert m.running()
    with pytest.raises(builds.BuildError):
        m.start(["android"])                                        # one at a time
    for _ in range(50):
        if not m.running():
            break
        time.sleep(0.1)
    st = m.status()
    assert st["running"] is False and st["current"]["exit_code"] == 0 and st["current"]["ok"] is True
    text = m.log(0)["text"]
    assert "step one" in text and "BUILD OK" in text
    assert m.log(m.log(0)["next"])["text"] == ""                      # nothing new after the end


def test_manager_stop_marks_the_build_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(builds, "BUILDS_ROOT", tmp_path)
    monkeypatch.setattr(builds, "SCRIPT", Path(__file__))
    monkeypatch.setattr(builds, "_git", lambda *a, **k: "feedface0000")
    monkeypatch.setattr(builds, "kill_worktree_unity", lambda: [])
    fake = [sys.executable, "-c", "import time; print('hang'); time.sleep(30)"]
    monkeypatch.setattr(builds, "build_command", lambda platforms, commit, clean=False, script=None: fake)

    m = builds.BuildManager()
    m.start(["android"], source="master")
    assert m.current["commit"] == "origin/master"
    out = m.stop()
    assert out["stopped"] is True
    st = m.status()
    assert st["running"] is False and st["current"]["stopped"] is True and st["current"]["ok"] is False
    assert "[STOP]" in m.log(0)["text"]
    assert m.stop()["stopped"] is False                               # nothing left to stop
