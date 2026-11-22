"""Offline pins for "auto" following the app's own server (2026-11-22).

The same class id and the same user id exist on several servers as different
classes / users (class 4211: 3rd grade on green, normal on vtbe2027), so "auto"
reads the server the app routed the user to at login and points every call at
it -- including a server that is not in the known list.

Run:  python -m pytest Tests/unit/test_backend_follow.py --noconftest -q
"""

import logging

import pytest

logging.disable(logging.WARNING)

from vocatooki import backend_api as B, login_session  # noqa: E402


@pytest.fixture(autouse=True)
def clean_backend():
    known = dict(B.VT_BACKENDS)
    B.set_backend(B.VT_BACKEND_AUTO)
    yield
    B.VT_BACKENDS.clear()
    B.VT_BACKENDS.update(known)
    B.set_backend(B.VT_BACKEND_AUTO)


def test_auto_follows_a_known_server():
    assert B.follow_app_backend("https://vtbe2027.vocatooki.com", who="vt421101") == "vtbe2027"
    assert B.VT_DATA_API == B.VT_TASKS_API == "https://vtbe2027.vocatooki.com/data"
    assert B.followed_backend() == "vtbe2027"
    assert B._vt_data_bases() == ["https://vtbe2027.vocatooki.com/data"]   # pinned, no fallback
    assert not B.backend_pinned()                     # still "auto": the next login may move


@pytest.mark.parametrize("url", ["https://vtbe2031.vocatooki.com/", "https://vtbe2031.vocatooki.com/data"])
def test_auto_adds_a_server_that_is_not_in_the_list(url):
    assert B.follow_app_backend(url) == "vtbe2031"
    assert B.VT_BACKENDS["vtbe2031"] == "https://vtbe2031.vocatooki.com/data"
    assert B.VT_DATA_API == "https://vtbe2031.vocatooki.com/data"


def test_a_pinned_run_is_not_switched_behind_the_users_back():
    B.set_backend("green")
    assert B.follow_app_backend("https://vtbe2027.vocatooki.com") == "green"
    assert B.VT_DATA_API == "https://green.vocatooki.com/data"


@pytest.mark.parametrize("junk", [None, "", "not a url"])
def test_nothing_readable_changes_nothing(junk):
    before = B.VT_DATA_API
    assert B.follow_app_backend(junk) is None
    assert B.VT_DATA_API == before and B.followed_backend() is None


def test_choosing_auto_again_forgets_the_followed_server():
    B.follow_app_backend("https://vtbe2027.vocatooki.com")
    B.set_backend(B.VT_BACKEND_AUTO)
    assert B.followed_backend() is None


class _Driver:
    def __init__(self, values):
        self.values = values

    def get_static_property(self, component, prop, assembly):
        if prop not in self.values:
            raise RuntimeError("PropertyNotFound")
        return self.values[prop]


def test_app_backend_reads_the_logged_in_users_server():
    d = _Driver({"Instance.ActiveUser.backend": "https://vtbe2027.vocatooki.com",
                 "Instance.Config.serverUrl": "https://green.vocatooki.com/"})
    assert login_session.app_backend(d) == "https://vtbe2027.vocatooki.com"
    assert login_session.app_backend(_Driver({"Instance.Config.serverUrl": "https://x.vocatooki.com/"})) \
        == "https://x.vocatooki.com/"
    assert login_session.app_backend(_Driver({})) == ""


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def test_user_backend_asks_the_central_login_and_retries_with_the_domain(monkeypatch):
    calls = []

    def post(url, json=None, timeout=None):
        calls.append(json["username"])
        if json["username"] == "vt374501":
            return _Resp(400, {"message": "Email or password is incorrect"})
        return _Resp(200, {"backend": "https://vtbe2027.vocatooki.com", "id": 1})

    B._USER_BACKEND.clear()
    monkeypatch.setattr(B.requests, "post", post)
    assert B.user_backend("vt374501", "pw") == "https://vtbe2027.vocatooki.com"
    assert calls[:2] == ["vt374501", "vt374501@vocatooki.com"]
    assert B.user_backend("vt374501", "pw") == "https://vtbe2027.vocatooki.com"   # cached
    assert len(calls) == 2


def test_user_backend_unknown_changes_nothing(monkeypatch):
    B._USER_BACKEND.clear()
    monkeypatch.setattr(B.requests, "post", lambda *a, **k: _Resp(400, {}))
    assert B.user_backend("nobody", "pw") == ""
    assert B.follow_app_backend(B.user_backend("nobody", "pw")) is None
    assert B.user_backend("", "") == ""
