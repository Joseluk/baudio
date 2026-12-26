"""Serve only the three files for the local offline Web Audio check."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    "/": ("text/html; charset=utf-8", ROOT / "web" / "offline.html"),
    "/controls": ("text/html; charset=utf-8", ROOT / "web" / "controls.html"),
    "/commands.mjs": ("text/javascript", ROOT / "web" / "commands.mjs"),
    "/baudio-worklet.mjs": ("text/javascript", ROOT / "web" / "baudio-worklet.mjs"),
    "/baudio.wasm": ("application/wasm", ROOT / "target" / "baudio.wasm"),
}


class Assets(BaseHTTPRequestHandler):
    def do_GET(self):
        page = PAGES.get(urlsplit(self.path).path)
        if not page:
            self.send_error(404)
            return
        mime, path = page
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    for _, path in PAGES.values():
        if not path.is_file():
            parser.error(f"missing {path}, see docs/web.md for build instructions")
    with HTTPServer(("127.0.0.1", args.port), Assets) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
