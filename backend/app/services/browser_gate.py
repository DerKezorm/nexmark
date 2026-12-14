"""The gate of the page browser (MARK-4 EC-4, MARK-18 EC-3): a small HTTP proxy on 127.0.0.1, one per visit, that
every connection of Chromium has to pass.

Chromium never looks up a name and never connects anywhere itself: it hands the host to the gate (``CONNECT host:port``
for HTTPS, an absolute address for HTTP), the gate asks ``netguard.check`` and connects to **exactly the address
checked there**. So a redirect into the home network, a picture or script of the page that points there, and a name
that answers differently a second later (DNS rebinding) all meet the same wall as the simple fetch; each new
connection is checked anew. TLS stays between Chromium and the website (the gate only passes the bytes on).

What the gate refused is in ``blocked``, and a refused plain HTTP request is answered 403 with ``REFUSED_HEADER``, so a
page whose own address was refused says "home network" instead of "no answer". Plain HTTP goes with
``Connection: close`` so a connection never carries a request for a second host. Closing the gate ends every
connection still open (a visit that hung, MARK-4 EC-11).

Tests replace ``DIAL`` (the address checked → where to really connect) to play a public website on 127.0.0.1.
"""

from __future__ import annotations

import logging
import selectors
import socket
import socketserver
import threading
from collections.abc import Callable
from urllib.parse import urlsplit

from . import netguard

logger = logging.getLogger("nexmark.browser")

#: How long the head of a request may take, and how long a connection may stay silent.
HEAD_SECONDS = 30.0
IDLE_SECONDS = 60.0
CONNECT_SECONDS = 15.0
HEAD_MOST = 64 * 1024
_PORTS = {"http": 80, "https": 443}
_DROP = {"proxy-connection", "proxy-authorization", "connection", "keep-alive"}
#: Marks the gate's own refusal (so it is never taken for the website's answer).
REFUSED_HEADER = "X-Nexmark-Gate"


def _dial(address: str, port: int) -> tuple[str, int]:
    return address, port


#: The address netguard checked and its port → where the gate connects (tests play a public website here).
DIAL: list[Callable[[str, int], tuple[str, int]]] = [_dial]


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    gate: Gate


class Gate:
    """One visit's proxy: ``address`` for Chromium, ``blocked`` hosts, ``close`` at the end of the visit."""

    def __init__(self, allow_home: bool) -> None:
        self.allow_home = allow_home
        self.blocked: list[str] = []
        self.reached: list[str] = []
        self._sockets: set[socket.socket] = set()
        self._lock = threading.Lock()
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.gate = self
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2},
                                        name="nexmark-browser-gate", daemon=True)
        self._thread.start()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def keep(self, sock: socket.socket) -> None:
        with self._lock:
            self._sockets.add(sock)

    def drop(self, sock: socket.socket) -> None:
        with self._lock:
            self._sockets.discard(sock)
        try:
            sock.close()
        except OSError:
            pass

    def open_to(self, host: str, port: int) -> socket.socket | None:
        """A connection to the one address netguard allows for ``host``; None when refused or unreachable."""
        name = host.strip("[]").lower()
        try:
            address = netguard.check(name, port, allow_home=self.allow_home)
        except netguard.Blocked:
            self.blocked.append(name)
            logger.info("Browser request into the home network refused host=%s", name)
            return None
        except netguard.Unreachable:
            return None
        try:
            sock = socket.create_connection(DIAL[0](address, port), timeout=CONNECT_SECONDS)
        except OSError:
            return None
        self.reached.append(name)
        self.keep(sock)
        return sock

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        with self._lock:
            open_now = list(self._sockets)
            self._sockets.clear()
        for sock in open_now:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


def _answer(sock: socket.socket, status: str, refused: bool = False) -> None:
    mark = f"{REFUSED_HEADER}: refused\r\n" if refused else ""
    try:
        sock.sendall(f"HTTP/1.1 {status}\r\n{mark}Content-Length: 0\r\nConnection: close\r\n\r\n".encode())
    except OSError:
        pass


def _pipe(gate: Gate, one: socket.socket, other: socket.socket) -> None:
    """Passes bytes both ways until a side closes or both stay silent for ``IDLE_SECONDS``."""
    with selectors.DefaultSelector() as watch:
        watch.register(one, selectors.EVENT_READ, other)
        watch.register(other, selectors.EVENT_READ, one)
        open_sides = 2
        while open_sides:
            ready = watch.select(IDLE_SECONDS)
            if not ready:
                return
            for key, _mask in ready:
                source: socket.socket = key.fileobj  # type: ignore[assignment]
                target: socket.socket = key.data
                try:
                    data = source.recv(65536)
                except OSError:
                    return
                if not data:
                    watch.unregister(source)
                    open_sides -= 1
                    try:
                        target.shutdown(socket.SHUT_WR)
                    except OSError:
                        return
                    continue
                try:
                    target.sendall(data)
                except OSError:
                    return


def _split_host(value: str, default: int) -> tuple[str, int] | None:
    if value.startswith("["):
        host, _, rest = value[1:].partition("]")
        port_text = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port_text = value.rpartition(":") if value.count(":") == 1 else (value, "", "")
    try:
        port = int(port_text) if port_text else default
    except ValueError:
        return None
    if not host or not 0 < port < 65536:
        return None
    return host, port


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        gate: Gate = self.server.gate  # type: ignore[attr-defined]
        client: socket.socket = self.request
        gate.keep(client)
        upstream = None
        try:
            client.settimeout(HEAD_SECONDS)
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = client.recv(8192)
                if not chunk:
                    return
                head += chunk
                if len(head) > HEAD_MOST:
                    _answer(client, "431 Request Header Fields Too Large")
                    return
            raw_head, _, rest = head.partition(b"\r\n\r\n")
            lines = raw_head.decode("latin-1").split("\r\n")
            parts = lines[0].split(" ")
            if len(parts) != 3:
                _answer(client, "400 Bad Request")
                return
            method, target, version = parts
            client.settimeout(None)
            if method.upper() == "CONNECT":
                found = _split_host(target, 443)
                if found is None:
                    _answer(client, "400 Bad Request")
                    return
                upstream = gate.open_to(*found)
                if upstream is None:
                    _answer(client, "403 Forbidden", refused=True)
                    return
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if rest:
                    upstream.sendall(rest)
                _pipe(gate, client, upstream)
                return
            address = urlsplit(target)
            if address.scheme.lower() != "http" or not address.hostname:
                _answer(client, "400 Bad Request")
                return
            try:
                port = address.port or _PORTS["http"]
            except ValueError:
                _answer(client, "400 Bad Request")
                return
            upstream = gate.open_to(address.hostname, port)
            if upstream is None:
                _answer(client, "403 Forbidden", refused=True)
                return
            path = address.path or "/"
            if address.query:
                path += "?" + address.query
            headers = [line for line in lines[1:] if line.split(":", 1)[0].strip().lower() not in _DROP]
            out = "\r\n".join([f"{method} {path} {version}", *headers, "Connection: close"]) + "\r\n\r\n"
            upstream.sendall(out.encode("latin-1") + rest)
            _pipe(gate, client, upstream)
        except OSError:
            return
        finally:
            if upstream is not None:
                gate.drop(upstream)
            gate.drop(client)
