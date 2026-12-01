"""Serve an AltTester WebGL build locally and open it in the browser.

    .venv\\Scripts\\python Scripts\\serve_webgl.py                 # newest build (latest.txt)
    .venv\\Scripts\\python Scripts\\serve_webgl.py <build folder>  # a specific one
    .venv\\Scripts\\python Scripts\\serve_webgl.py --no-browser --port 8090

The build uses Brotli with "decompression fallback", so the loader unpacks the
.unityweb files itself: no Content-Encoding headers are needed, any static server
works. This one only adds the right MIME types and disables caching, so a rebuilt
player is never mixed with a cached one. Once the page loads, the game connects to
AltTester Desktop on ws://127.0.0.1:13000 and the panel / pytest can drive it.

CORS: the game calls https://<server>.vocatooki.com directly, and the server only
allows the real WebGL origins - from http://127.0.0.1 every API call (country, login,
broadcasts) is blocked, so login fails. --test-browser opens the page in a SEPARATE
Chrome profile (%LOCALAPPDATA%\\VocaTookiWebGLTest) started with web security off.
Use that profile only for this local build; your normal Chrome is not touched.
--headless runs that test browser without a window (it keeps running while the
screen is locked; a normal tab stops rendering then and the game freezes).
"""

import argparse
import functools
import http.server
import json
import os
import socketserver
import subprocess
import sys
import webbrowser
from pathlib import Path

LATEST = Path(r"C:\Work\builds\alttester\webgl\latest.txt")
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
TEST_PROFILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "VocaTookiWebGLTest"


def open_test_browser(url, headless=False):
    """Chrome in its own throwaway profile with web security off (CORS) - test use only."""
    if not CHROME.exists():
        sys.exit(f"Chrome not found at {CHROME}")
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)
    args = [str(CHROME), f"--user-data-dir={TEST_PROFILE}", "--disable-web-security",
            "--no-first-run", "--no-default-browser-check",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows"]
    if headless:
        args += ["--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                 "--window-size=1280,800"]
    subprocess.Popen(args + [url], close_fds=True)
    print(f"Test browser ({'headless' if headless else 'window'}, profile {TEST_PROFILE}) -> {url}", flush=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "application/javascript",
        ".data": "application/octet-stream",
        ".unityweb": "application/octet-stream",
        ".bundle": "application/octet-stream",
        ".json": "application/json",
    }

    served_folder = ""      # set by main(); reported on /__build so the panel can tell what is served

    def do_GET(self):
        if self.path.split("?")[0] == "/__build":
            body = json.dumps({"folder": self.served_folder}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        # The .unityweb files are Brotli (webGLCompressionFormat 0). Saying so lets the
        # browser decode them natively; without the header the Unity loader falls back
        # to decompressing ~57 MB in JavaScript (a ~3 min cold start, 2026-11-30).
        if self.path.split("?")[0].endswith(".unityweb") and "br" in self.headers.get("Accept-Encoding", ""):
            self.send_header("Content-Encoding", "br")
        super().end_headers()

    def log_message(self, fmt, *args):  # keep the console readable: errors only
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)


def resolve(folder):
    if folder:
        root = Path(folder)
    elif LATEST.exists():
        root = Path(LATEST.read_text(encoding="utf-8").strip())
    else:
        sys.exit(f"No build given and {LATEST} does not exist - run build_webgl_alttester.ps1 first.")
    player = root / "WebGL" if (root / "WebGL" / "index.html").exists() else root
    if not (player / "index.html").exists():
        sys.exit(f"No index.html in {player}")
    return player


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--test-browser", action="store_true",
                        help="open in a separate Chrome test profile with web security off (CORS)")
    parser.add_argument("--headless", action="store_true", help="with --test-browser: no window")
    args = parser.parse_args()

    player = resolve(args.folder)
    Handler.served_folder = str(player)
    handler = functools.partial(Handler, directory=str(player))
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", args.port), handler) as httpd:
        url = f"http://127.0.0.1:{args.port}/"
        print(f"Serving {player}\n  -> {url}   (Ctrl+C to stop)", flush=True)
        if args.test_browser:
            open_test_browser(url, headless=args.headless)
        elif not args.no_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
