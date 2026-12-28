"""Short-lived OTLP sink on the isolated checkout pilot network."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4


class Collector(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("content-length", 0))
        if not 0 < size <= 1048576:
            return self.send_error(413)
        raw = self.rfile.read(size)
        if self.path == "/v1/traces":
            Path("/tmp/" + uuid4().hex + ".pb").write_bytes(raw)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-protobuf")
        self.end_headers()


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 4318), Collector).serve_forever()
