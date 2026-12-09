from __future__ import annotations

import json
import socket
import ssl
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from typing import TYPE_CHECKING, cast

from local_foundry.branding import APP_NAME
from local_foundry.diagnostics import log_unexpected
from local_foundry.phone_limits import MAX_CONNECTIONS, MAX_UNAUTHENTICATED
from local_foundry.phone_parser import json_object, length, target, values

if TYPE_CHECKING:
    from local_foundry.mobile_bridge import MobileBridge

from local_foundry.phone_models import MAX_BODY_BYTES, SOCKET_TIMEOUT, _APIError


class _Server(ThreadingHTTPServer):
    daemon_threads = False
    block_on_close = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], bridge: MobileBridge, context: ssl.SSLContext) -> None:
        self.bridge, self.context = bridge, context
        self.capacity = bridge.connection_budget.total
        self.unauthenticated = bridge.connection_budget.unauthenticated
        self._pending: set[tuple[str, int]] = set()
        self._pending_lock = Lock()
        self._authentication_lock = bridge.connection_budget.authentication
        bridge.audit.open()
        super().__init__(address, _Handler)

    def process_request(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: tuple[str, int]
    ) -> None:
        # ThreadingHTTPServer accepts TCP sockets; the stdlib base also types UDP requests.
        request = cast(socket.socket, request)
        retry_after, event = self.bridge.source_limits.check(client_address[0], transport=True)
        if retry_after:
            self.bridge.audit.record(event, 429)
            request.close()
            return
        if not self.capacity.acquire(blocking=False):
            self.bridge.audit.record("connection_limit", 503, MAX_CONNECTIONS)
            request.close()
            return
        if not self.unauthenticated.acquire(blocking=False):
            self.capacity.release()
            self.bridge.audit.record("unauthenticated_limit", 503, MAX_UNAUTHENTICATED)
            request.close()
            return
        with self._pending_lock:
            self._pending.add(client_address)
        started = False
        try:
            super().process_request(request, client_address)
            started = True
        finally:
            if not started:
                self.authenticated(client_address)
                self.capacity.release()

    def authenticated(self, client_address: tuple[str, int]) -> None:
        with self._pending_lock:
            if client_address in self._pending:
                self._pending.remove(client_address)
                self.unauthenticated.release()

    def authorize(self, client_address: tuple[str, int], credential: str) -> int:
        source = client_address[0]
        with self._authentication_lock:
            retry_after, event = self.bridge.source_limits.check(source)
            if retry_after:
                self.bridge.audit.record(event, 429)
                raise _APIError(429, "Too many phone connection attempts. Try again shortly.", retry_after)
            try:
                generation = self.bridge._authenticate(credential)
            except _APIError:
                count = self.bridge.source_limits.failed(source)
                self.bridge.audit.record("auth_failed", 401, count)
                raise
            self.bridge.source_limits.succeeded(source)
        self.authenticated(client_address)
        return generation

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
            self.bridge.audit.record("tls_error", 400)
            request.close()
        finally:
            try:
                if secured is not None:
                    secured.close()
            finally:
                self.authenticated(client_address)
                self.capacity.release()

    def handle_error(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: tuple[str, int]
    ) -> None:
        self.bridge.audit.record("transport_error", 500)


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = APP_NAME
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, format: str, *args: object) -> None:
        # Stdlib access/error messages may contain hostile headers or paths.
        self.close_connection = True

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        # Stdlib parser errors can embed the hostile request line in HTML.
        self._json(int(code), {"error": "The laptop rejected this phone request."})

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
            generation = self._authorize()
            self._validate(method)
            body = self._body() if method == "POST" else None
            if generation is None:
                status, data = bridge._route(method, target(self.path), body)
            else:
                status, data = bridge._route(method, target(self.path), body, expected_generation=generation)
            if "naadan.ai android" in self.headers.get("User-Agent", "").lower():
                bridge.note_phone_seen()
            self._json(status, data)
        except _APIError as exc:
            self._retry_after = exc.retry_after
            self._json(exc.status, {"error": exc.message})
        except (TimeoutError, OSError):
            self._event("request_rejected", 408)
            self.close_connection = True
        except Exception as exc:
            log_unexpected("phone.request", exc)
            self._json(500, {"error": "The laptop could not complete this phone request."})

    def _authorize(self) -> int | None:
        credentials = values(self.headers, "Authorization")
        value = credentials[0] if len(credentials) == 1 else ""
        authorize = getattr(self.server, "authorize", None)
        if authorize is None:
            # Retain the existing injectable handler seam for local embedders.
            self.server.bridge._authenticate(value)
            return None
        return cast(int, authorize(self.client_address, value))

    def _validate(self, method: str) -> None:
        bridge = self.server.bridge
        if values(self.headers, "Origin"):
            raise _APIError(403, "Browser origins are not supported by the phone API.")
        hosts = bridge._allowed_hosts.copy()
        if values(self.headers, "Host") not in [[host] for host in hosts]:
            raise _APIError(400, "The request host does not match this laptop connection.")
        target(self.path)
        if method not in {"GET", "POST", "DELETE"}:
            raise _APIError(405, "This method is not supported.")

    def _body(self) -> dict:
        size = length(self.headers)
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if size > MAX_BODY_BYTES:
            # Drain a small, bounded excess before closing TLS. Otherwise an
            # unread request can reset the socket and discard the 413 response.
            self.rfile.read(min(size, MAX_BODY_BYTES + 4096))
            raise _APIError(413, "The request exceeds the phone API size limit.")
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise _APIError(400, "The request body was incomplete.")
        if content_type != "application/json":
            raise _APIError(415, "Send a JSON request body.")
        return json_object(raw)

    def _json(self, status: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            if status == HTTPStatus.TOO_MANY_REQUESTS:
                self.send_header("Retry-After", str(getattr(self, "_retry_after", 1)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)
        except (OSError, ssl.SSLError) as exc:
            log_unexpected("phone.response_disconnected", exc)
            self._event("response_disconnected", status)
            self.close_connection = True
            return
        self._event("request_rejected" if status >= HTTPStatus.BAD_REQUEST else "request_completed", status)
        self.close_connection = True

    def _event(self, event: str, status: int) -> None:
        audit = getattr(self.server.bridge, "audit", None)
        if audit is not None:
            audit.record(event, status)
