import json
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, data: dict):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/health":
            self._send_json(200, {"status": "ok"})
            return

        if path == "/add":
            a_str = query.get("a", [None])[0]
            b_str = query.get("b", [None])[0]

            if a_str is None or b_str is None:
                self._send_json(400, {"error": "invalid parameters"})
                return

            try:
                a = float(a_str)
                b = float(b_str)
            except ValueError:
                self._send_json(400, {"error": "invalid parameters"})
                return

            result = a + b
            if result == int(result):
                result = int(result)
            self._send_json(200, {"result": result})
            return

        self._send_json(404, {"error": "not found"})


def run():
    port = int(os.environ.get("PORT", "8000"))
    server = HTTPServer(("", port), Handler)
    print(f"Serving on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
