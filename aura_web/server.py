"""Zero-dependency server: static browser agent + HTTP A2A endpoint.

Run:  python3 -m aura_web.server          (http://127.0.0.1:8765)
Env:  AURA_HOST, AURA_PORT — bind address (default localhost only).

Endpoints:
  GET  /                 the cobalt browser-agent page
  GET  /agent-card.json  Aura's discovery card
  GET  /health           {"status": "ok", ...}
  GET  /discover         all locally registered agent cards
  POST /a2a              {"message": {...}, "approved": false}
                         -> task.response envelope. Sensitive capabilities
                         return approval_required until a human approves
                         in the UI and the request is resent approved.
"""
from __future__ import annotations

import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .agent import AURA_CARD, build_router
from .protocol import PROTOCOL_VERSION

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ROUTER = build_router()
MAX_BODY = 64 * 1024


class Handler(SimpleHTTPRequestHandler):
    server_version = "AuraAgenticWeb/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    # -- helpers ---------------------------------------------------------
    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        # Agent cards and A2A are meant to be read cross-origin by peers.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the console quiet
        pass

    # -- routes ----------------------------------------------------------
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.path = "/index.html"
            return super().do_GET()
        if self.path == "/agent-card.json":
            return self._json(AURA_CARD.to_dict())
        if self.path == "/health":
            return self._json({"status": "ok", "protocol": PROTOCOL_VERSION,
                               "agent": AURA_CARD.id})
        if self.path == "/discover":
            return self._json({"agents": ROUTER.discover()})
        return super().do_GET()

    def do_POST(self):
        if self.path != "/a2a":
            return self._json({"error": "not found"}, 404)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return self._json({"error": "body must be 1..65536 bytes of JSON"}, 400)
        try:
            body = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            return self._json({"error": "invalid JSON"}, 400)
        if not isinstance(body, dict) or "message" not in body:
            return self._json({"error": 'expected {"message": {...}, "approved": bool}'}, 400)
        return self._json(ROUTER.dispatch(body["message"],
                                          approved=bool(body.get("approved"))))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


def main() -> None:
    host = os.environ.get("AURA_HOST", "127.0.0.1")
    port = int(os.environ.get("AURA_PORT", "8765"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Aura Open Agentic Web on http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
