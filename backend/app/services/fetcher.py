"""Fetching a page for the archive and the watchers (MARK-4), politely and never into the home network.

``get`` asks one address the simple way (httpx): every hop, the first address and each redirect (at most
``MAX_REDIRECTS``, a loop stops at once), goes through ``netguard.check`` and connects to exactly the address checked
there (the host stays in the ``Host`` header and the TLS name), like ``page_meta``. An HTML page may have ``HTML_MOST``
bytes, a PDF or a picture ``FILE_MOST``; a step waits ``STEP_SECONDS`` for an answer and the whole answer must come
within ``READ_SECONDS``. More is nonsense (EC-11): the fetch stops and says why.

``fetch`` makes a ``Page`` of it: what kind it is (an HTML page, a PDF, a picture, EC-5), its text by rules
(``page_text``), title, description and picture. A page that stays empty loaded simply (AC-2), or an entry that
wants the browser (AC-3, an area of a watcher), is loaded again in the browser (``services/browser``), which also
makes the screenshot. robots.txt is never read (D9); politeness is the scheduler's (``services/scheduler``).

Errors are codes the page translates: ``no_answer`` (no connection, no name, timeout), ``http_<code>``, ``too_big``,
``redirects``, ``no_text``, ``unsupported``, ``browser_missing``, ``browser_off``, ``browser_failed``; ``local`` is the
home network (D8), also when only the browser was led there (then the state stays ``failed``, the simple answer was
public). Tests replace ``TRANSPORT``.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from ..models_archive import IMAGE, PAGE, PDF
from . import netguard, page_meta, page_text, prices

logger = logging.getLogger("nexmark.fetch")

MAX_REDIRECTS = 10
HTML_MOST = 5 * 1024 * 1024
FILE_MOST = 25 * 1024 * 1024
STEP_SECONDS = 15.0
READ_SECONDS = 30.0
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36 " \
             "nexmark"
_PORTS = {"http": 80, "https": 443}
_REDIRECTS = (301, 302, 303, 307, 308)
#: What counts as a picture (EC-5); an SVG is kept as a file but never shown inline.
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
               "image/avif": "avif", "image/svg+xml": "svg"}
#: Answers that mean "you may not" rather than "not there" (MARK-5 EC-4, MARK-6 EC-4).
BLOCKED_CODES = (403, 429)

#: The way out (tests put their own transport here).
TRANSPORT: list[httpx.BaseTransport | None] = [None]


@dataclass
class Raw:
    """One answer of ``get``: ``state`` ``ok``, ``failed`` or ``local``."""

    state: str
    error: str = ""
    status: int | None = None
    final_url: str = ""
    content_type: str = ""
    body: bytes = b""
    charset: str | None = None
    #: The hops after the first address (each redirect's target).
    hops: list[str] = field(default_factory=list)
    #: Whether every redirect on the way was permanent (301, 308): the address moved for good (MARK-30 EC-11).
    moved: bool = False


@dataclass
class Page:
    state: str
    error: str = ""
    status: int | None = None
    final_url: str = ""
    kind: str = PAGE
    content_type: str = ""
    #: The file of a PDF or a picture (EC-5) and its ending.
    file: bytes = b""
    file_ending: str = ""
    text: str = ""
    title: str = ""
    description: str = ""
    image_url: str = ""
    redirected: bool = False
    via_browser: bool = False
    #: The page stayed empty loaded simply (AC-2): it needs the browser.
    needs_browser: bool = False
    #: From the browser: the screenshot (JPEG), whether it was cut (EC-3), its pixel size, the blocks of the page,
    #: the text of each area asked for (None: not on the page, MARK-5 EC-1) and where each lies.
    shot: bytes | None = None
    shot_cut: bool = False
    shot_size: tuple[int, int] = (0, 0)
    boxes: list[Any] | None = None
    areas: dict[str, str | None] = field(default_factory=dict)
    marks: dict[str, list[float]] = field(default_factory=dict)
    shot_missing: str = ""
    #: MARK-24: the page as a PDF and as one HTML file from the browser, or why one is missing.
    pdf: bytes | None = None
    html: bytes | None = None
    pdf_missing: str = ""
    html_missing: str = ""
    #: What the page says of its price beside its text (the shop's own offer, its currency, the struck amounts;
    #: MARK-5 AC-19, EC-12, EC-13), from the HTML and, when it was opened there, from the browser.
    facts: prices.Facts = field(default_factory=prices.Facts)

    @property
    def ok(self) -> bool:
        return self.state == "ok"

    def digest(self) -> str:
        """What the version holds as a sha256: the file, or the text."""
        return hashlib.sha256(self.file if self.kind != PAGE else self.text.encode()).hexdigest()


def _kind(content_type: str, body: bytes) -> str:
    kind = content_type.split(";", 1)[0].strip().lower()
    if kind == "application/pdf" or body[:5] == b"%PDF-":
        return "pdf"
    if kind in IMAGE_TYPES:
        return "image"
    if kind in ("text/html", "application/xhtml+xml", "text/plain", ""):
        return "html"
    if kind == "application/octet-stream":
        if body[:8] == b"\x89PNG\r\n\x1a\n" or body[:3] == b"\xff\xd8\xff" or body[:4] in (b"GIF8",):
            return "image"
        return "other"
    return "other"


def get(url: str, *, allow_home: bool, most: int = FILE_MOST, method: str = "GET") -> Raw:
    """One address the simple way, behind the home-network wall at every hop."""
    current = url
    seen: set[str] = set()
    hops: list[str] = []
    permanent = True
    started = time.monotonic()
    with httpx.Client(transport=TRANSPORT[0], timeout=STEP_SECONDS, follow_redirects=False) as client:
        for _hop in range(MAX_REDIRECTS + 1):
            if current in seen:
                return Raw("failed", "redirects", final_url=current, hops=hops)
            seen.add(current)
            parts = urlsplit(current)
            scheme = parts.scheme.lower()
            host = parts.hostname or ""
            if scheme not in _PORTS or not host:
                return Raw("failed", "no_answer", final_url=current, hops=hops)
            try:
                port = parts.port or _PORTS[scheme]
            except ValueError:
                return Raw("failed", "no_answer", final_url=current, hops=hops)
            try:
                address = netguard.check(host, port, allow_home=allow_home)
            except netguard.Blocked:
                return Raw("local", "local", final_url=current, hops=hops)
            except netguard.Unreachable:
                return Raw("failed", "no_answer", final_url=current, hops=hops)
            pinned = f"[{address}]" if ":" in address else address
            target = urlunsplit((scheme, f"{pinned}:{port}", parts.path or "/", parts.query, ""))
            shown_host = f"[{host}]" if ":" in host else host
            headers = {
                "Host": shown_host if parts.port in (None, _PORTS[scheme]) else f"{shown_host}:{port}",
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/pdf,image/*;q=0.9,*/*;q=0.5",
                "Accept-Language": "de,en;q=0.8",
            }
            extensions = {"sni_hostname": host} if scheme == "https" else {}
            try:
                request = client.build_request(method, target, headers=headers, extensions=extensions)
                response = client.send(request, stream=True)
                try:
                    if response.status_code in _REDIRECTS and response.headers.get("location"):
                        current = urljoin(current, response.headers["location"].strip())
                        hops.append(current)
                        permanent = permanent and response.status_code in (301, 308)
                        continue
                    content_type = response.headers.get("content-type", "")
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > most:
                        return Raw("failed", "too_big", status=response.status_code, final_url=current,
                                   content_type=content_type, hops=hops)
                    body = bytearray()
                    if method != "HEAD":
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            if len(body) > most:
                                return Raw("failed", "too_big", status=response.status_code, final_url=current,
                                           content_type=content_type, hops=hops)
                            if time.monotonic() - started > READ_SECONDS:
                                return Raw("failed", "no_answer", status=response.status_code, final_url=current,
                                           content_type=content_type, hops=hops)
                    return Raw("ok", status=response.status_code, final_url=current, content_type=content_type,
                               body=bytes(body), charset=response.charset_encoding, hops=hops,
                               moved=bool(hops) and permanent)
                finally:
                    response.close()
            except httpx.HTTPError as problem:
                logger.info("Fetch failed host=%s reason=%s", host, type(problem).__name__)
                return Raw("failed", "no_answer", final_url=current, hops=hops)
    return Raw("failed", "redirects", final_url=current, hops=hops)


def _decode(raw: Raw) -> str:
    try:
        return raw.body.decode(raw.charset or "utf-8", errors="replace")
    except LookupError:
        return raw.body.decode("utf-8", errors="replace")


def fetch(url: str, *, allow_home: bool, browser: bool = False, shot: bool = False, areas: tuple[str, ...] = (),
          browser_on: bool = True, copies: tuple[str, ...] = ()) -> Page:
    """The page behind ``url``: simply first; in the browser when it stays empty, when ``browser`` asks for it (AC-3,
    areas of watchers) or for the screenshot (``shot``). Without a browser a page that needs one fails with the
    browser's error (EC-10); one that does not keeps its text and says why it has no screenshot."""
    raw = get(url, allow_home=allow_home)
    if raw.state != "ok":
        return Page(raw.state, raw.error, status=raw.status, final_url=raw.final_url or url,
                    redirected=bool(raw.hops))
    status = raw.status or 0
    if status >= 400:
        return Page("failed", f"http_{status}", status=status, final_url=raw.final_url, redirected=bool(raw.hops))
    kind = _kind(raw.content_type, raw.body)
    page = Page("ok", status=status, final_url=raw.final_url, content_type=raw.content_type.split(";", 1)[0].strip(),
                redirected=bool(raw.hops))
    if kind == "pdf":
        page.kind, page.file, page.file_ending = PDF, raw.body, "pdf"
        return page
    if kind == "image":
        page.kind, page.file = IMAGE, raw.body
        page.file_ending = IMAGE_TYPES.get(page.content_type.lower(), "png" if raw.body[:4] == b"\x89PNG" else "jpg")
        return page
    if kind == "other":
        return Page("failed", "unsupported", status=status, final_url=raw.final_url, redirected=bool(raw.hops))
    if len(raw.body) > page_meta.MAX_BYTES * 5:
        return Page("failed", "too_big", status=status, final_url=raw.final_url)
    html = _decode(raw)
    if "html" in page.content_type or not page.content_type:
        page.title, page.description, page.image_url = page_meta.parse(html[: page_meta.MAX_BYTES], raw.final_url)
        page.text, scripts = page_text.extract(html)
        page.facts = prices.facts_of_html(html, page.text)
    else:
        page.text, scripts = page_text.tidy(html), 0
    page.needs_browser = page_text.looks_empty(page.text, scripts)
    if not (browser or page.needs_browser or shot or areas):
        if not page.text:
            return Page("failed", "no_text", status=status, final_url=raw.final_url)
        return page
    from . import browser as browser_service

    rendered = browser_service.render(raw.final_url, allow_home=allow_home, areas=areas, enabled=browser_on,
                                      copies=copies if shot else ())
    if rendered.error:
        # Without the browser: a page that needs it fails (EC-10); a simple one keeps its text, without a screenshot.
        # "Always in the browser" alone does not make a page need it: with the browser switched off by the operator
        # it is loaded simply and says so (MARK-18 EC-11).
        wanted = page.needs_browser or areas or (browser and rendered.error != "browser_off")
        if wanted:
            return Page("failed", rendered.error, status=status, final_url=raw.final_url, redirected=page.redirected,
                        needs_browser=page.needs_browser)
        page.shot_missing = rendered.error
        if not page.text:
            return Page("failed", "no_text", status=status, final_url=raw.final_url)
        return page
    page.via_browser = bool(browser or page.needs_browser or areas)
    if page.via_browser:
        page.text = rendered.text
        if rendered.title:
            page.title = rendered.title
    page.shot, page.shot_cut, page.shot_size = rendered.shot, rendered.shot_cut, rendered.shot_size
    page.boxes, page.areas, page.marks = rendered.boxes, rendered.areas, rendered.marks
    page.pdf, page.html = rendered.pdf, rendered.html
    page.pdf_missing, page.html_missing = rendered.pdf_missing, rendered.html_missing
    if rendered.facts:
        page.facts = page.facts.merged(prices.facts_of_parts(rendered.facts, page.text))
    if not page.text:
        # A page without any text is nonsense to keep (EC-11), screenshot or not.
        return Page("failed", "no_text", status=status, final_url=raw.final_url)
    return page
