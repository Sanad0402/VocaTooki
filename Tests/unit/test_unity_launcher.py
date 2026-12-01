"""runner/unity_launcher.py - the parts that need no Unity or AltTester."""

import subprocess
from pathlib import Path

import pytest

from runner import unity_launcher as u


def _project(tmp_path, version="2022.3.62f3"):
    (tmp_path / "ProjectSettings").mkdir()
    (tmp_path / "ProjectSettings" / "ProjectVersion.txt").write_text(
        f"m_EditorVersion: {version}\nm_EditorVersionWithRevision: {version} (abc)\n", encoding="utf-8")
    return tmp_path


def test_editor_version_read_from_project(tmp_path):
    assert u.editor_version(_project(tmp_path)) == "2022.3.62f3"


def test_unknown_game_is_refused():
    with pytest.raises(u.LaunchError, match="Unknown game"):
        u.project_path("nope")


def test_project_open_follows_the_unity_lockfile(tmp_path):
    project = _project(tmp_path)
    assert u.project_open(project) is False          # no Temp/UnityLockfile
    (project / "Temp").mkdir()
    lock = project / "Temp" / "UnityLockfile"
    lock.write_text("")
    assert u.project_open(project) is False          # leftover file, nobody holds it


def test_install_helper_copies_once_and_excludes_from_git(tmp_path):
    project = _project(tmp_path)
    subprocess.run(["git", "init", "-q", str(project)], check=True)

    assert u.install_helper(project) is True
    dest = project / u.HELPER_DIR / u.HELPER_SRC.name
    assert dest.read_bytes() == u.HELPER_SRC.read_bytes()
    assert u.install_helper(project) is False        # unchanged -> no rewrite

    exclude = (project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    for line in u.EXCLUDE_LINES:
        assert exclude.count(line) == 1              # added once, not on every launch
    status = subprocess.run(["git", "-C", str(project), "status", "--porcelain"],
                            capture_output=True, text=True, check=True).stdout
    assert "AutomationTools" not in status           # never shows up as a change in the game repo


def test_port_listening_reads_the_listen_table(monkeypatch):
    table = (
        "  TCP    0.0.0.0:13000          0.0.0.0:0              LISTENING       45556\n"
        "  TCP    127.0.0.1:58697        127.0.0.1:13000        ESTABLISHED     45264\n"
    )

    class Done:
        stdout = table

    monkeypatch.setattr(u.subprocess, "run", lambda *a, **k: Done())
    assert u.port_listening(13000) is True
    assert u.port_listening(13001) is False          # 13000 only appears as a remote end


def test_helper_never_writes_project_settings_or_scenes():
    """Production safety: the Editor helper must not persist AltTester into the game."""
    src = u.HELPER_SRC.read_text(encoding="utf-8")
    for forbidden in ("SetScriptingDefineSymbols", "SaveScene", "SaveAsPrefabAsset", "SaveAssets"):
        assert forbidden not in src, forbidden
