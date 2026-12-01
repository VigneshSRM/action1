#!/usr/bin/env python3
"""A tiny mock of the Action1 API for offline testing.

It implements just enough of the surface to exercise the client: OAuth token,
/me, /enterprise, /organizations, a paginated endpoint list, and a write path.

    python tests/mock_action1.py --port 8765          # run standalone
    python -m unittest tests.test_client -v           # used by the test suite
"""

from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ENDPOINT_COUNT = 250
VALID_CLIENT_ID = "test-client"
VALID_CLIENT_SECRET = "test-secret"


def _endpoint(index: int) -> dict:
    return {
        "id": f"ep-{index:04d}",
        "name": f"HOST-{index:04d}",
        "status": "online" if index % 4 else "offline",
        "os": "Windows 11" if index % 3 else "Windows Server 2022",
        "lastSeen": "2026-12-01T09:00:00Z",
        "agentVersion": "4.8.0",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "MockAction1/1.0"
    tokens_issued = 0

    def log_message(self, *args):  # silence the default stderr chatter
        pass

    # -- helpers ------------------------------------------------------------
    def _send(self, status: int, payload, content_type="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        return header.startswith("Bearer ") and header.split(" ", 1)[1].startswith("mock-token-")

    def _path_query(self):
        parsed = urlparse(self.path)
        return parsed.path, parse_qs(parsed.query)

    # -- routing ------------------------------------------------------------
    def do_POST(self):
        path, _ = self._path_query()
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode() if length else ""

        if path.endswith("/oauth2/token"):
            form = parse_qs(raw)
            client_id = (form.get("client_id") or [""])[0]
            client_secret = (form.get("client_secret") or [""])[0]
            if form.get("grant_type", [""])[0] != "client_credentials":
                return self._send(400, {"message": "unsupported grant_type"})
            if (client_id, client_secret) != (VALID_CLIENT_ID, VALID_CLIENT_SECRET):
                return self._send(401, {"message": "invalid_client"})
            type(self).tokens_issued += 1
            return self._send(
                200,
                {
                    "access_token": f"mock-token-{type(self).tokens_issued}",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                },
            )

        if not self._authorized():
            return self._send(401, {"message": "unauthorized"})

        if "/automations/schedules/" in path:
            payload = json.loads(raw or "{}")
            return self._send(200, {"id": "sched-new", **payload})

        if "/automations/instances/" in path:
            payload = json.loads(raw or "{}")
            return self._send(
                200,
                {
                    "id": "inst-0001",
                    "status": "in-progress",
                    "actions": payload.get("actions", []),
                    "scope": payload.get("scope", {}),
                },
            )

        if "/requery" in path:
            return self._send(200, {"success": True})

        return self._send(404, {"message": f"no route for POST {path}"})

    def do_GET(self):
        path, query = self._path_query()
        if not self._authorized():
            return self._send(401, {"message": "unauthorized"})

        if path.endswith("/me"):
            return self._send(200, {"email": "agent@example.com", "name": "API Agent"})

        if path.endswith("/enterprise") and "/subscription/" not in path:
            return self._send(200, {"id": "ent-1", "name": "Example Enterprise"})

        if path.endswith("/organizations"):
            return self._send(
                200,
                {
                    "items": [
                        {"id": "1111", "name": "Acme"},
                        {"id": "2222", "name": "Globex"},
                    ],
                    "total": 2,
                },
            )

        if "/endpoints/managed/" in path:
            tail = path.rsplit("/", 1)[-1]
            if tail.startswith("ep-"):
                index = int(tail.split("-")[1])
                return self._send(200, _endpoint(index))
            page = int((query.get("page") or ["0"])[0])
            size = int((query.get("pageSize") or ["100"])[0])
            size = max(1, min(size, 100))
            start = page * size
            rows = [_endpoint(i) for i in range(start, min(start + size, ENDPOINT_COUNT))]
            return self._send(
                200,
                {"items": rows, "total": ENDPOINT_COUNT, "page": page, "pageSize": size},
            )

        if path.endswith("/endpoints/status/1111") or path.endswith("/status/1111"):
            return self._send(200, {"online": 188, "offline": 62, "total": ENDPOINT_COUNT})

        if "/vulnerabilities/" in path:
            return self._send(
                200,
                {
                    "items": [
                        {"cveId": "CVE-2026-1001", "severity": "critical", "attackVector": "NETWORK"},
                        {"cveId": "CVE-2026-1002", "severity": "high", "attackVector": "LOCAL"},
                    ],
                    "total": 2,
                },
            )

        if "/subscription/usage/" in path:
            return self._send(200, {"licensed": 250, "used": 188, "peak": 201, "peakDate": "2026-11-14"})

        if "/subscription/enterprise" in path:
            return self._send(200, {"plan": "Enterprise", "licensed": 250, "trial": False})

        if "/automations/schedules/" in path:
            return self._send(
                200,
                {"items": [{"id": "sched-1", "name": "Weekly patch - ring 1", "enabled": True}], "total": 1},
            )

        if "/automations/instances/" in path:
            return self._send(
                200,
                {"items": [{"id": "inst-1", "status": "succeeded", "endpoints": 12}], "total": 1},
            )

        if "/installed-software/" in path:
            return self._send(
                200,
                {"items": [{"name": "Example Reader", "version": "4.2.3", "endpointId": "ep-0001"}], "total": 1},
            )

        if "/audit/events" in path:
            return self._send(
                200,
                {"items": [{"id": "ev-1", "actor": "admin@example.com", "action": "automation.create"}], "total": 1},
            )

        if "/reports/all" in path:
            return self._send(200, {"items": [{"id": "weekly_patch_statistics", "builtin": True}], "total": 1})

        if "/reportdata/" in path:
            return self._send(200, {"items": [{"reportRowId": "r-1", "statistic": "patched"}], "total": 1})

        if "/me/report-subscriptions" in path:
            return self._send(200, {"items": [], "total": 0})

        if "/endpoints/groups/" in path:
            return self._send(
                200,
                {"items": [{"id": "g-1", "name": "Ring 1 - servers", "members": 8}], "total": 1},
            )

        if "/software-repository/" in path:
            return self._send(200, {"items": [{"id": "pkg-1", "name": "Example Reader", "builtin": True}], "total": 1})

        if "/updates/" in path:
            return self._send(
                200,
                {
                    "content": [
                        {"packageId": "pkg-1", "packageName": "Example Reader", "severity": "critical"},
                        {"packageId": "pkg-2", "packageName": "Example Suite", "severity": "low"},
                    ],
                    "totalCount": 2,
                },
            )

        return self._send(200, {"items": [], "total": 0, "mock": "fallback"})


class MockAction1Server:
    """Context manager wrapping a ThreadingHTTPServer on an ephemeral port."""

    def __init__(self, port: int = 0):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.httpd.server_address[1]
        self.thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/3.0"

    def __enter__(self) -> "MockAction1Server":
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a mock Action1 API server")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = MockAction1Server(args.port)
    print(f"mock Action1 API on {server.base_url}")
    print(f"  client_id={VALID_CLIENT_ID}  client_secret={VALID_CLIENT_SECRET}")
    print(f"  {ENDPOINT_COUNT} fake endpoints across 3 pages")
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        server.httpd.server_close()


if __name__ == "__main__":
    main()
