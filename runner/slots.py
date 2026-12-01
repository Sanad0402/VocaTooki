"""Two run slots, so two runs (e.g. WebGL + Android) can play side by side.

Why processes: one panel process can hold ONE run. The engine (RunManager + the
solvers) keeps run state in process globals - utilsdemo.activity_report, the pinned
backend, RUN_PLATFORM, the live-log capture of sys.stdout and the root logger, the
screenshot stamp in os.environ, the interruptible time.sleep. Two runs in one process
would write over each other. So:

  slot A  = this panel process (the existing engine and routes, unchanged)
  slot B  = a worker: the same run_panel.py started with ``--worker 5001``. It runs the
            same RunManager on its own port; the panel proxies /api/slot/B/... to it.

Two slots = AltTester's licence: 2 connected apps / drivers. A third would be refused
by Desktop anyway. Each run is pinned to its own app (app_id) by runner/targets.

Workers are started on demand and replaced when their code is older than the
panel's (a stale worker would serve old code, the trap the single-instance guard
exists for).
"""

import atexit
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SLOT_IDS = ("A", "B")
WORKER_PORTS = {"B": 5001}
HEALTH_TIMEOUT = 2.0


def _get(url, timeout=HEALTH_TIMEOUT):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _port_owner(port):
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() == "LISTENING" and parts[1].endswith(f":{port}"):
            try:
                return int(parts[4])
            except ValueError:
                return None
    return None


class SlotManager:
    def __init__(self, panel_started):
        self.panel_started = panel_started           # workers older than this are replaced
        self._procs = {}
        atexit.register(self.shutdown)

    # ---- workers ---------------------------------------------------------
    def worker_url(self, slot):
        port = WORKER_PORTS.get(slot)
        return f"http://127.0.0.1:{port}" if port else None

    def _health(self, slot):
        try:
            return _get(f"{self.worker_url(slot)}/api/worker")
        except (OSError, ValueError, urllib.error.URLError):
            return None

    def ensure_worker(self, slot, log=print):
        """A live worker for ``slot`` running code at least as new as this panel."""
        url = self.worker_url(slot)
        if url is None:
            return
        info = self._health(slot)
        if info and info.get("started", 0) >= self.panel_started:
            return
        port = WORKER_PORTS[slot]
        owner = _port_owner(port)
        if owner:
            log(f"[Slot {slot}] replacing the stale worker on :{port} (pid {owner})")
            subprocess.run(["taskkill", "/PID", str(owner), "/F"], capture_output=True, creationflags=0x08000000)
            time.sleep(1)
        log_path = REPO / f"panel.slot{slot}.log"
        proc = subprocess.Popen([sys.executable, "-u", str(REPO / "run_panel.py"), "--worker", str(port)],
                                cwd=str(REPO), stdout=open(log_path, "a", encoding="utf-8"),
                                stderr=subprocess.STDOUT, creationflags=0x00000008 | 0x00000200, close_fds=True)
        self._procs[slot] = proc
        for _ in range(40):
            time.sleep(0.5)
            if self._health(slot):
                log(f"[Slot {slot}] worker up on :{port} (pid {proc.pid})")
                return
        raise RuntimeError(f"slot {slot} worker did not come up on :{port} (see {log_path.name})")

    def shutdown(self):
        for slot, proc in list(self._procs.items()):
            try:
                proc.terminate()
            except Exception:
                pass

    # ---- proxy -----------------------------------------------------------
    def request(self, slot, method, path, body=None, timeout=600):
        """JSON request to a worker. Returns (status, json)."""
        url = f"{self.worker_url(slot)}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                payload = {"error": str(exc)}
            return exc.code, payload
        except (OSError, urllib.error.URLError) as exc:
            return 503, {"error": f"slot {slot} worker unreachable: {exc}"}

    def stream(self, slot, path):
        """Yield the worker's SSE bytes as they arrive."""
        url = f"{self.worker_url(slot)}{path}"
        try:
            with urllib.request.urlopen(url, timeout=3600) as r:
                for line in r:
                    yield line
        except (OSError, urllib.error.URLError) as exc:
            yield f"data: {json.dumps({'type': 'end', 'state': 'error', 'error': str(exc)})}\n\n".encode("utf-8")

    def raw(self, slot, path, timeout=60):
        """(status, content-type, bytes) for file-ish endpoints (reports)."""
        url = f"{self.worker_url(slot)}{path}"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.status, r.headers.get("Content-Type", "application/octet-stream"), r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, "text/plain", exc.read()
        except (OSError, urllib.error.URLError) as exc:
            return 503, "text/plain", str(exc).encode("utf-8")

    # ---- listing ---------------------------------------------------------
    def list(self, local_snapshot):
        slots = [{"id": "A", "kind": "local", "state": local_snapshot.get("state"),
                  "progress": local_snapshot.get("progress"), "target": local_snapshot.get("target")}]
        for slot in SLOT_IDS[1:]:
            info = self._health(slot)
            if info is None:
                slots.append({"id": slot, "kind": "worker", "state": "offline", "progress": {}, "target": None})
                continue
            code, snap = self.request(slot, "GET", "/api/status", timeout=5)
            slots.append({"id": slot, "kind": "worker", "state": snap.get("state") if code == 200 else "offline",
                          "progress": snap.get("progress") if code == 200 else {},
                          "target": snap.get("target") if code == 200 else None,
                          "stale": info.get("started", 0) < self.panel_started})
        return slots
