"""A Linkwarden server read directly with an access key (MARK-15 AC-10, AC-11, EC-11, EC-12).

The API as Linkwarden 2.x serves it, with ``Authorization: Bearer <key>``:

- ``GET /api/v1/collections`` → ``{"response": [{"id", "name", "parentId", …}]}``
- ``GET /api/v1/search?cursor=<n>`` → ``{"data": {"links": [{"id", "name", "url", "description", "createdAt",
  "collectionId", "tags": [{"name"}], "image", "readable", …}], "nextCursor": <n> | null}}`` (50 a page);
  older servers answer ``GET /api/v1/links?cursor=<id>`` with ``{"response": [...]}``.
- ``GET /api/v1/archives/<id>?format=0|1`` the screenshot (PNG, JPEG), ``format=3`` the readable text as JSON with
  ``textContent``. PDF copies (``format=2``) are never asked for (Out of Scope).

Every request goes through ``netguard`` (D8): a server in the home network only when the operator allowed it (EC-12),
the connection pinned to the address checked. A redirect is followed only on the same host, so the key never reaches
another one. What answers in another form than this is ``lw_version`` (EC-11).
"""

from __future__ import annotations

import io
import json
import logging
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy.orm import Session

from . import netguard
from .import_sources import Read, SourceError, finish, from_linkwarden

logger = logging.getLogger("nexmark.transfer")

TIMEOUT = httpx.Timeout(20.0, connect=10.0)
USER_AGENT = "nexmark"
_PORTS = {"http": 80, "https": 443}
JSON_MOST = 64 * 1024 * 1024
FILE_MOST = 32 * 1024 * 1024
PAGES_MOST = 2000
#: About how much one copy weighs: a screenshot and the readable text (the size shown before the import, AC-7).
SHOT_BYTES = 700 * 1024
TEXT_BYTES = 40 * 1024

#: Tests replace the transport.
TRANSPORT: list[httpx.BaseTransport | None] = [None]


def clean_address(raw: Any) -> str:
    text = str(raw or "").strip().rstrip("/")
    parts = urlsplit(text)
    if parts.scheme.lower() not in _PORTS or not parts.hostname or parts.query or parts.fragment:
        raise SourceError("lw_address")
    return text


def _get(db: Session, url: str, key: str, most: int) -> tuple[int, bytes, str]:
    """One GET, pinned to the address netguard allowed; answers status, body and content type."""
    for _ in range(4):
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        host = parts.hostname or ""
        port = parts.port or _PORTS[scheme]
        try:
            address = netguard.check(host, port, allow_home=netguard.home_allowed(db))
        except netguard.Blocked:
            raise SourceError("lw_home") from None
        except netguard.Unreachable:
            raise SourceError("lw_unreachable") from None
        pinned = f"[{address}]" if ":" in address else address
        target = urlunsplit((scheme, f"{pinned}:{port}", parts.path or "/", parts.query, ""))
        shown = f"[{host}]" if ":" in host else host
        headers = {"Host": shown if parts.port in (None, _PORTS[scheme]) else f"{shown}:{port}",
                   "User-Agent": USER_AGENT, "Authorization": f"Bearer {key}", "Accept": "application/json, */*"}
        extensions = {"sni_hostname": host} if scheme == "https" else {}
        try:
            with httpx.Client(transport=TRANSPORT[0], timeout=TIMEOUT, follow_redirects=False) as client:
                request = client.build_request("GET", target, headers=headers, extensions=extensions)
                response = client.send(request, stream=True)
                try:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location", "")
                        following = urlsplit(str(httpx.URL(url).join(location)))
                        if (following.hostname or "") != host or following.scheme.lower() not in _PORTS:
                            raise SourceError("lw_unreachable")
                        url = urlunsplit(following)
                        continue
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body.extend(chunk)
                        if len(body) > most:
                            raise SourceError("lw_version")
                    return response.status_code, bytes(body), response.headers.get("content-type", "")
                finally:
                    response.close()
        except httpx.HTTPError as problem:
            logger.info("Linkwarden not reached host=%s reason=%s", host, type(problem).__name__)
            raise SourceError("lw_unreachable") from None
    raise SourceError("lw_unreachable")


def _json(db: Session, base: str, path: str, key: str, query: dict[str, Any] | None = None) -> Any:
    url = f"{base}{path}" + (f"?{urlencode(query)}" if query else "")
    status, body, _ = _get(db, url, key, JSON_MOST)
    if status in (401, 403):
        raise SourceError("lw_key")
    if status == 404:
        return None
    if status >= 400:
        raise SourceError("lw_unreachable" if status >= 500 else "lw_version")
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise SourceError("lw_version") from None


def _links_by_search(db: Session, base: str, key: str) -> list[dict[str, Any]] | None:
    found: list[dict[str, Any]] = []
    cursor: Any = None
    for _ in range(PAGES_MOST):
        answer = _json(db, base, "/api/v1/search", key, {"cursor": cursor} if cursor is not None else None)
        if answer is None:
            return None
        data = answer.get("data") if isinstance(answer, dict) else None
        if isinstance(data, list) and not data:
            return found
        if not isinstance(data, dict) or not isinstance(data.get("links"), list):
            raise SourceError("lw_version")
        found.extend(link for link in data["links"] if isinstance(link, dict))
        cursor = data.get("nextCursor")
        if cursor is None or not data["links"]:
            return found
    return found


def _links_by_list(db: Session, base: str, key: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor: Any = None
    for _ in range(PAGES_MOST):
        answer = _json(db, base, "/api/v1/links", key, {"cursor": cursor} if cursor is not None else None)
        page = answer.get("response") if isinstance(answer, dict) else None
        if not isinstance(page, list):
            raise SourceError("lw_version")
        links = [link for link in page if isinstance(link, dict)]
        if not links:
            return found
        found.extend(links)
        cursor = links[-1].get("id")
    return found


def _available(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and value != "unavailable"


def read(db: Session, base: str, key: str) -> Read:
    """The collections and links of the account behind ``key``."""
    answer = _json(db, base, "/api/v1/collections", key)
    collections = answer.get("response") if isinstance(answer, dict) else None
    if not isinstance(collections, list):
        raise SourceError("lw_version")
    links = _links_by_search(db, base, key)
    if links is None:
        links = _links_by_list(db, base, key)
    pairs = []
    for link in links:
        collection = link.get("collectionId")
        if collection is None and isinstance(link.get("collection"), dict):
            collection = link["collection"].get("id")
        pairs.append((link, collection))
    found = from_linkwarden([each for each in collections if isinstance(each, dict)], pairs)
    copies = 0
    size = 0
    for each, (link, _) in zip(found.items, pairs, strict=True):
        each["lw"] = link.get("id")
        image = link.get("image")
        each["img"] = ("png" if str(image).lower().endswith(".png") else "jpeg") if _available(image) else None
        each["txt"] = _available(link.get("readable"))
        if each["r"] is None and (each["img"] or each["txt"]):
            copies += 1
            size += (SHOT_BYTES if each["img"] else 0) + (TEXT_BYTES if each["txt"] else 0)
    found.extra = {"archive": copies, "archive_bytes": size}
    return finish(found)


def copy_of(db: Session, base: str, key: str, item: dict[str, Any]) -> tuple[bytes | None, tuple[int, int], str]:
    """The copy of one link (AC-11): the screenshot as JPEG with its size, and the readable text. A copy that does not
    come is no error: nexmark makes its own at the first check (MARK-4)."""
    shot: bytes | None = None
    size = (0, 0)
    text = ""
    link_id = item.get("lw")
    if link_id is None:
        return None, size, ""
    try:
        if item.get("img"):
            status, body, _ = _get(db, f"{base}/api/v1/archives/{int(link_id)}?format="
                                       f"{0 if item['img'] == 'png' else 1}", key, FILE_MOST)
            if status == 200 and body:
                shot, size = _as_jpeg(body)
        if item.get("txt"):
            status, body, _ = _get(db, f"{base}/api/v1/archives/{int(link_id)}?format=3", key, FILE_MOST)
            if status == 200:
                try:
                    data = json.loads(body.decode("utf-8"))
                    text = str(data.get("textContent") or "") if isinstance(data, dict) else ""
                except (ValueError, UnicodeDecodeError):
                    text = ""
    except SourceError:
        return shot, size, text
    return shot, size, text


def _as_jpeg(data: bytes) -> tuple[bytes | None, tuple[int, int]]:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            image.load()
            picture = image.convert("RGB")
    except Exception:  # noqa: BLE001 (no picture Pillow knows)
        return None, (0, 0)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80)
    return out.getvalue(), (picture.width, picture.height)
