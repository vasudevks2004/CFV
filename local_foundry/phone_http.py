from __future__ import annotations

import json
import re
import socket
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from typing import TYPE_CHECKING, cast
from urllib.parse import urlsplit

from local_foundry.branding import APP_NAME
from local_foundry.diagnostics import log_unexpected

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.phone_models import MAX_BODY_BYTES, SOCKET_TIMEOUT, _APIError


class _Server(ThreadingHTTPServer):
    daemon_threads = False
    block_on_close = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], bridge: MobileBridge, context: ssl.SSLContext) -> None:
        self.bridge, self.context = bridge, context
        self.capacity = BoundedSemaphore(8)
        super().__init__(address, _Handler)

    def process_request(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: tuple[str, int]
    ) -> None:
        # ThreadingHTTPServer accepts TCP sockets; the stdlib base also types UDP requests.
        request = cast(socket.socket, request)
        if not self.capacity.acquire(blocking=False):
            request.close()
            return
        started = False
        try:
            super().process_request(request, client_address)
            started = True
        finally:
            if not started:
                self.capacity.release()

    def process_request_thread(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: tuple[str, int]
    ) -> None:
        request = cast(socket.socket, request)
        secured = None
        try:
            request.settimeout(SOCKET_TIMEOUT)
            secured = self.context.wrap_socket(request, server_side=True)
            super().process_request_thread(secured, client_address)
        except (OSError, ssl.SSLError):
            request.close()
        finally:
            if secured is not None:
                secured.close()
            self.capacity.release()

    def handle_error(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: tuple[str, int]
    ) -> None:
        # HTTP/TLS failures never print headers, addresses, tokens, or chat data.
        error = sys.exception()
        if error is not None:
            log_unexpected("phone.transport", error)


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = APP_NAME
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def _dispatch(self, method: str) -> None:
        try:
            bridge = self.server.bridge
            bridge._authenticate(self.headers.get("Authorization", ""))
            if self.headers.get("Origin") is not None:
                raise _APIError(403, "Browser origins are not supported by the phone API.")
            if self.headers.get("Host", "") not in bridge._allowed_hosts:
                raise _APIError(400, "The request host does not match this laptop connection.")
            parts = urlsplit(self.path)
            if parts.scheme or parts.netloc or parts.query or parts.fragment:
                raise _APIError(400, "Use the fixed phone API paths without a query.")
            if method not in {"GET", "POST", "DELETE"}:
                raise _APIError(405, "This method is not supported.")
            body = self._body() if method == "POST" else None
            status, data = bridge._route(method, parts.path, body)
            if "naadan.ai android" in self.headers.get("User-Agent", "").lower():
                bridge.note_phone_seen()
            self._json(status, data)
        except _APIError as exc:
            self._json(exc.status, {"error": exc.message})
        except (TimeoutError, OSError):
            self.close_connection = True
        except Exception as exc:
            log_unexpected("phone.request", exc)
            self._json(500, {"error": "The laptop could not complete this phone request."})

    def _body(self) -> dict:
        if self.headers.get("Transfer-Encoding"):
            raise _APIError(400, "Chunked requests are not supported.")
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            raise _APIError(411, "A valid content length is required.")
        length = int(lengths[0])
        if length > MAX_BODY_BYTES:
            # Drain a small, bounded excess before closing TLS. Otherwise an
            # unread request can reset the socket and discard the 413 response.
            self.rfile.read(min(length, MAX_BODY_BYTES + 4096))
            raise _APIError(413, "The request exceeds the phone API size limit.")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise _APIError(400, "The request body was incomplete.")
        if content_type != "application/json":
            raise _APIError(415, "Send a JSON request body.")
        try:
            data = json.loads(raw) if raw else {}
        except (ValueError, UnicodeError, RecursionError):
            raise _APIError(400, "The request body is not valid JSON.") from None
        if not isinstance(data, dict):
            raise _APIError(400, "The request body must be a JSON object.")
        return data

    def _json(self, status: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)
        except (OSError, ssl.SSLError) as exc:
            log_unexpected("phone.response_disconnected", exc)
            self.close_connection = True
        self.close_connection = True
