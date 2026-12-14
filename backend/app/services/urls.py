"""Web addresses of entries (MARK-3 EC-1, EC-2, EC-3, EC-9): only http and https with a host; blanks at the ends go.
``key`` is the form two addresses are compared in for doubles: scheme and host in small letters, the default port
gone, an empty path as ``/``, the anchor gone and every ``utm_…`` parameter gone; the rest stays as written."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..errors import error
from ..models_entries import URL_MAX

_DEFAULT_PORTS = {"http": 80, "https": 443}


def _bad() -> Exception:
    return error("not_web_address", "This is no web address. It starts with https:// or http://.", 422,
                 fields=["url"])


def clean(raw: object) -> str:
    """The address as saved, or ``not_web_address``."""
    text = str(raw or "").strip()
    if not text or len(text) > URL_MAX or any(char.isspace() for char in text):
        raise _bad()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise _bad() from None
    if parts.scheme.lower() not in _DEFAULT_PORTS or not parts.hostname:
        raise _bad()
    if port is not None and not 0 < port < 65536:
        raise _bad()
    return text


def host_of(url: str) -> str:
    """The host as people read it: small letters, without ``www.``."""
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def key(url: str) -> str:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    netloc = host if port is None or port == _DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    query = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
             if not name.lower().startswith("utm_")]
    return urlunsplit((scheme, netloc, parts.path or "/", urlencode(query, doseq=True), ""))
