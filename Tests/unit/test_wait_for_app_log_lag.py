"""targets.wait_for_app: the Desktop log lags, the app's own socket does not (01/12/2026)."""

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from runner import targets  # noqa: E402


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(targets.time, "sleep", lambda s: None)
    monkeypatch.setattr(targets, "LOG_LAG_GRACE", 0)


def test_logged_app_is_returned_pinned(monkeypatch, quick):
    monkeypatch.setattr(targets, "desktop_apps", lambda since=None: {"39D3BA70": "WebGLPlayer"})
    out = []
    assert targets.wait_for_app("WebGL", datetime.now(), timeout=5, log=out.append, alive=lambda: False) == "39D3BA70"
    assert "39D3BA70" in out[-1]


def test_connected_but_unlogged_app_falls_back_to_platform_only(monkeypatch, quick):
    monkeypatch.setattr(targets, "desktop_apps", lambda since=None: {})
    out = []
    assert targets.wait_for_app("WebGL", datetime.now(), timeout=5, log=out.append, alive=lambda: 2) == ""
    assert any("WARNING" in l and "by platform only" in l for l in out)


def test_nothing_connected_still_times_out(monkeypatch, quick):
    monkeypatch.setattr(targets, "desktop_apps", lambda since=None: {})
    clock = iter(range(0, 10_000, 4))
    monkeypatch.setattr(targets.time, "time", lambda: next(clock))
    with pytest.raises(targets.TargetError):
        targets.wait_for_app("WebGL", datetime.now(), timeout=10, log=lambda m: None, alive=lambda: 0)
