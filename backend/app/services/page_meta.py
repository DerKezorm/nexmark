"""A slim fetch of a page for the dialog "Link speichern" and for a new entry (MARK-3 AC-1, EC-4): its title, its
description and the address of its picture, nothing else. MARK-4 brings the full fetch with archive and screenshot
and may use or replace this one.

Every hop (the first address and each redirect, at most ``MAX_REDIRECTS``) goes through ``netguard.check`` and connects
to exactly the address checked there (the host stays in the ``Host`` header and in the TLS name). At most
``MAX_BYTES`` of the answer are read, only HTML is looked at, and the whole fetch gives up after ``TIMEOUT`` seconds per
hop. Tests replace ``TRANSPORT`` with an ``httpx.MockTransport``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from ..models_entries import FAILED, LOCAL, OK, TITLE_MAX
from . import netguard, page_text, prices

logger = logging.getLogger("nexmark.fetch")

MAX_REDIRECTS = 5
MAX_BYTES = 1024 * 1024
TIMEOUT = 8.0
USER_AGENT = "Mozilla/5.0 (compatible; nexmark; self-hosted bookmarks)"
_PORTS = {"http": 80, "https": 443}
_REDIRECTS = (301, 302, 303, 307, 308)

#: The way out (tests put an ``httpx.MockTransport`` here).
TRANSPORT: list[httpx.BaseTransport | None] = [None]


@dataclass
class Meta:
    #: ``ok``, ``failed`` (no answer, an error) or ``local`` (the home network, not allowed).
    state: str
    title: str = ""
    description: str = ""
    image_url: str = ""
    #: Where the last redirect led.
    final_url: str = ""
    #: The page's one price, when there is exactly one (MARK-5 AC-16, "Preis erkannt").
    price: dict[str, object] | None = None


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.in_title = False
        self.found_title = False
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title" and not self.found_title:
            self.in_title = True
        elif tag == "meta":
            values = {name.lower(): (value or "") for name, value in attrs}
            name = (values.get("property") or values.get("name") or "").lower()
            if name and "content" in values and name not in self.meta:
                self.meta[name] = values["content"]

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self.in_title:
            self.in_title = False
            self.found_title = True

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data


def _plain(text: str, most: int = TITLE_MAX) -> str:
    return " ".join(text.split())[:most]


def parse(html: str, base: str) -> tuple[str, str, str]:
    """Title, description and picture of a page's HTML (Open Graph first)."""
    head = _Head()
    try:
        head.feed(html)
        head.close()
    except Exception:  # noqa: BLE001, S110 (a broken page gives what was read so far)
        pass
    title = _plain(head.meta.get("og:title") or head.title or head.meta.get("twitter:title", ""))
    description = _plain(head.meta.get("og:description") or head.meta.get("description", ""), 1000)
    image = (head.meta.get("og:image") or head.meta.get("og:image:url") or head.meta.get("twitter:image") or "").strip()
    image_url = urljoin(base, image) if image else ""
    if urlsplit(image_url).scheme not in _PORTS:
        image_url = ""
    return title, description, image_url[:2048]


def _read(response: httpx.Response) -> bytes:
    body = bytearray()
    for chunk in response.iter_bytes():
        body.extend(chunk)
        if len(body) >= MAX_BYTES:
            break
    return bytes(body[:MAX_BYTES])


def fetch(url: str, *, allow_home: bool) -> Meta:
    current = url
    with httpx.Client(transport=TRANSPORT[0], timeout=TIMEOUT, follow_redirects=False) as client:
        for _hop in range(MAX_REDIRECTS + 1):
            parts = urlsplit(current)
            scheme = parts.scheme.lower()
            host = parts.hostname or ""
            if scheme not in _PORTS or not host:
                return Meta(FAILED, final_url=current)
            port = parts.port or _PORTS[scheme]
            try:
                address = netguard.check(host, port, allow_home=allow_home)
            except netguard.Blocked:
                return Meta(LOCAL, final_url=current)
            except netguard.Unreachable:
                return Meta(FAILED, final_url=current)
            pinned = f"[{address}]" if ":" in address else address
            target = urlunsplit((scheme, f"{pinned}:{port}", parts.path or "/", parts.query, ""))
            shown_host = f"[{host}]" if ":" in host else host
            headers = {
                "Host": shown_host if parts.port in (None, _PORTS[scheme]) else f"{shown_host}:{port}",
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                "Accept-Language": "de,en;q=0.8",
            }
            extensions = {"sni_hostname": host} if scheme == "https" else {}
            try:
                request = client.build_request("GET", target, headers=headers, extensions=extensions)
                response = client.send(request, stream=True)
                try:
                    if response.status_code in _REDIRECTS and response.headers.get("location"):
                        current = urljoin(current, response.headers["location"])
                        continue
                    if response.status_code >= 400:
                        return Meta(FAILED, final_url=current)
                    kind = response.headers.get("content-type", "").lower()
                    if "html" not in kind:
                        return Meta(OK, final_url=current)
                    body = _read(response)
                finally:
                    response.close()
            except httpx.HTTPError as problem:
                logger.info("Fetch failed host=%s reason=%s", host, type(problem).__name__)
                return Meta(FAILED, final_url=current)
            encoding = response.charset_encoding or "utf-8"
            try:
                html = body.decode(encoding, errors="replace")
            except LookupError:
                html = body.decode("utf-8", errors="replace")
            title, description, image_url = parse(html, current)
            text = page_text.extract(html)[0]
            found = prices.main(text, facts=prices.facts_of_html(html, text))
            return Meta(OK, title=title, description=description, image_url=image_url, final_url=current,
                        price=prices.shown(found) if found else None)
    return Meta(FAILED, final_url=current)
