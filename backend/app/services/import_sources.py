"""The readers of the import (MARK-15): each turns a source into one form, ``Read`` with its items and collections.

- Browser bookmarks: the Netscape bookmark file Chrome, Edge, Firefox and Safari write (``<DT><H3>`` folders,
  ``<DT><A HREF ADD_DATE TAGS>`` links, ``<DD>`` descriptions). A nested folder becomes a collection below the
  collection of its folder (MARK-22 AC-9; its key is its whole path, "Reisen / Italien", its name its own); the
  browsers' own top folders (bookmarks bar, "other bookmarks": the attributes
  ``PERSONAL_TOOLBAR_FOLDER`` and ``UNFILED_BOOKMARKS_FOLDER``) are no part of the path below them, their own links
  form a collection with their name. Links outside every folder are the row without a folder (key ``""``).
- A Linkwarden export (``backup.json`` from "Export data", ``GET /api/v1/migration``): collections with ``parentId``
  become collections below their parent the same way; the default collection "Unorganized" is the row without a
  collection. The export holds no archive copies.
- A Linkwarden server read directly: the same, built by ``services/linkwarden.py`` from its API.
- nexmark's ZIP (MARK-16, ``services/transfer.py``): every list of the file is a collection, below the collection
  its ``parent`` names.
- Pocket (CSV), Wallabag (JSON) and Omnivore (ZIP) (MARK-23): none has folders; the rows are the states ``unread``
  and ``archive`` (B408: ``label`` names them, the page says "Ungelesen", "Archiviert"). Wallabag's and Omnivore's
  saved text comes along as ``x`` (Wallabag, already plain text) or ``zc`` (Omnivore: the ZIP's
  ``content/<slug>.html``); Wallabag's starred articles carry ``star``.

An item is a dict: ``c`` the collection's key, ``u`` the address, ``t`` the title, ``n`` the note, ``g`` the tags,
``d`` the date (ISO) or None, ``r`` why it cannot be taken (``not_web``, ``invalid``) or None; Linkwarden servers add
``lw`` (the link's id), ``img`` (``png``/``jpeg``) and ``txt`` (a readable text exists); the ZIP adds ``z`` (the
entry of the file).
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .. import clock
from ..errors import error
from ..models_archive import REASONS
from ..models_entries import NOTE_MAX, TAG_MAX, TAGS_MOST, TITLE_MAX
from ..models_lists import NAME_MAX
from . import page_text, transfer, urls

#: Largest bookmark file or Linkwarden export the server reads (EC-14); a ZIP may be far larger.
FILE_MOST = 200 * 1024 * 1024
#: Largest ``nexmark.json`` inside a ZIP, and largest single file in it.
MANIFEST_MOST = 512 * 1024 * 1024
MEMBER_MOST = 256 * 1024 * 1024
#: Omnivore's ZIP (MARK-23 EC-7): all members together unpacked, the article lists, and one saved text, at most.
UNPACKED_MOST = 1024 * 1024 * 1024
METADATA_FILES_MOST = 1000
CONTENT_MOST = 16 * 1024 * 1024

WEB_SCHEMES = ("http", "https")


class SourceError(Exception):
    """The source cannot be read: ``code`` names why (``not_bookmarks``, ``not_linkwarden``, ``not_nexmark``,
    ``not_pocket``, ``not_wallabag``, ``not_omnivore``,
    ``zip_newer``, ``zip_broken``, ``empty``, ``lw_*``)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _whole(value: Any) -> int:
    """A size from the ZIP's manifest: a whole number, nothing for none; anything else makes the ZIP broken
    (MARK-16 EC-5)."""
    if value is None or value == "":
        return 0
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise SourceError("zip_broken")
    try:
        number = int(value)
    except ValueError:
        raise SourceError("zip_broken") from None
    if number < 0 or number > 1_000_000:
        raise SourceError("zip_broken")
    return number


@dataclass
class Read:
    items: list[dict[str, Any]] = field(default_factory=list)
    #: As a tree (each followed by those below it): ``key``, ``name``, ``parent`` (the key of the collection above or
    #: None, MARK-22) and, from a ZIP, ``inbox``, ``color``, ``symbol``, ``watch_defaults``.
    collections: list[dict[str, Any]] = field(default_factory=list)
    #: What else the page shows: ``archive`` (Linkwarden server: copies there), ``archive_bytes`` (about),
    #: ``versions``/``shots``/``copies`` (a ZIP holds them).
    extra: dict[str, Any] = field(default_factory=dict)


# --- Shared ----------------------------------------------------------------------------------------------------------


def reason_of(url: str) -> str | None:
    """Why an address cannot become an entry (EC-7): ``not_web`` (``javascript:``, ``place:``, ``file:``, empty),
    ``invalid`` (http(s) but broken or too long), or None."""
    text = (url or "").strip()
    scheme = text.split(":", 1)[0].lower() if ":" in text else ""
    if not text or scheme not in WEB_SCHEMES:
        return "not_web"
    try:
        urls.clean(text)
    except Exception:  # noqa: BLE001 (urls.clean answers with an HTTP error)
        return "invalid"
    return None


def date_of(value: Any) -> str | None:
    """A date as ISO in UTC: seconds since 1970 (bookmark files; milli- and microseconds too) or an ISO text. One in
    the future counts as now; none or a broken one is None (the import's day, EC-15)."""
    moment: datetime | None = None
    try:
        if isinstance(value, int | float) or (isinstance(value, str) and value.strip().isdigit()):
            number = float(value)
            if number > 1e14:
                number /= 1_000_000
            elif number > 1e11:
                number /= 1000
            if number > 0:
                moment = datetime.fromtimestamp(number, UTC)
        elif isinstance(value, str) and value.strip():
            moment = datetime.fromisoformat(value.strip())
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        return None
    if moment is None:
        return None
    now = clock.now()
    return (min(moment, now)).astimezone(UTC).isoformat()


def clean_tags(raw: Any) -> list[str]:
    found: dict[str, str] = {}
    for item in raw if isinstance(raw, list) else []:
        name = transfer.one_line(item, TAG_MAX)
        if name:
            found.setdefault(name.casefold(), name)
    return list(found.values())[:TAGS_MOST]


def item(collection: str, url: Any, title: Any, note: Any, tags: Any, date: Any) -> dict[str, Any]:
    address = str(url or "").strip()
    return {"c": collection, "u": address, "t": transfer.one_line(title, TITLE_MAX),
            "n": str(note or "").strip()[:NOTE_MAX], "g": clean_tags(tags), "d": date_of(date),
            "r": reason_of(address)}


def path_name(parts: list[str]) -> str:
    return " / ".join(part for part in parts if part)[:NAME_MAX].strip()


def finish(found: Read) -> Read:
    """Only collections with at least one link that can be taken stay a row, and the collections above them (their
    list holds the lists below, MARK-22 AC-9); the rows come as a tree, each followed by the collections below it."""
    usable = {each["c"] for each in found.items if each["r"] is None}
    by_key = {each["key"]: each for each in found.collections}
    for each in found.collections:
        each.setdefault("parent", None)
        if each["parent"] not in by_key or each["parent"] == "" or each.get("inbox"):
            each["parent"] = None
    keep: set[str] = set()
    for key in usable:
        current = by_key.get(key)
        while current is not None and current["key"] not in keep:
            keep.add(current["key"])
            current = by_key.get(current["parent"]) if current["parent"] is not None else None
    children: dict[str | None, list[dict[str, Any]]] = {}
    for each in found.collections:
        if each["key"] in keep:
            children.setdefault(each["parent"], []).append(each)
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(parent: str | None) -> None:
        for each in children.get(parent, []):
            if each["key"] not in seen:
                seen.add(each["key"])
                ordered.append(each)
                walk(each["key"])

    walk(None)
    found.collections = ordered
    if "" in usable and not any(each["key"] == "" for each in found.collections):
        found.collections.append({"key": "", "name": "", "parent": None})
    return found


# --- Browser bookmarks ----------------------------------------------------------------------------------------------


class _Bookmarks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.read = Read()
        self.keys: set[str] = set()
        self.stack: list[tuple[str, bool] | None] = []
        self.pending: tuple[str, bool] | None = None
        self.text: list[str] | None = None
        self.text_of = ""
        self.attrs: dict[str, str] = {}
        self.last: dict[str, Any] | None = None
        self.links = 0
        self.lists = 0

    def _parts(self) -> tuple[list[str], str]:
        """The folders below the browser's own top folder, and that top folder's name."""
        parts: list[str] = []
        top = ""
        for folder in self.stack:
            if folder is None:
                continue
            name, special = folder
            if special and not parts:
                top = name
                continue
            parts.append(name)
        return parts, top

    def _add(self, parts: list[str], top: str) -> str:
        """The collection of a folder, with those above it (MARK-22: key the whole path, name its own); its key."""
        key = path_name(parts) or top
        if key and key not in self.keys:
            self.keys.add(key)
            parent = self._add(parts[:-1], top) if len(parts) > 1 else None
            name = transfer.one_line(parts[-1], NAME_MAX) if parts else top
            self.read.collections.append({"key": key, "name": name, "parent": parent or None})
        return key

    def _end_text(self) -> None:
        if self.text is None:
            return
        text = "".join(self.text)
        kind, self.text = self.text_of, None
        if kind == "h3":
            special = self.attrs.get("personal_toolbar_folder") == "true" or \
                self.attrs.get("unfiled_bookmarks_folder") == "true"
            self.pending = (transfer.one_line(text, NAME_MAX), special)
        elif kind == "a":
            key = self._add(*self._parts())
            self.last = item(key, self.attrs.get("href", ""), text, "",
                             (self.attrs.get("tags") or "").split(","), self.attrs.get("add_date"))
            self.read.items.append(self.last)
            self.links += 1
        elif kind == "dd" and self.last is not None:
            self.last["n"] = text.strip()[:NOTE_MAX]
            self.last = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in ("dt", "dl", "dd", "h3", "a", "hr"):
            return
        self._end_text()
        if tag == "dl":
            self.stack.append(self.pending)
            self.pending = None
            self.lists += 1
            self.last = None
        elif tag in ("h3", "a"):
            self.attrs = {name.lower(): (value or "") for name, value in attrs}
            self.text, self.text_of = [], tag
            if tag == "h3":
                self.last = None
        elif tag == "dd" and self.last is not None:
            self.text, self.text_of = [], tag

    def handle_endtag(self, tag: str) -> None:
        if tag in ("h3", "a") and self.text is not None and self.text_of == tag:
            self._end_text()
        elif tag == "dl":
            self._end_text()
            if self.stack:
                self.stack.pop()
            self.last = None

    def handle_data(self, data: str) -> None:
        if self.text is not None:
            self.text.append(data)


def read_bookmarks(path: Path) -> Read:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    head = text[:4096].lower()
    if "netscape-bookmark-file" not in head and not ("<dl" in text.lower() and "<dt>" in text.lower()):
        raise SourceError("not_bookmarks")
    parser = _Bookmarks()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 (whatever the parser trips over: no bookmark file)
        raise SourceError("not_bookmarks") from None
    parser._end_text()
    if parser.lists == 0:
        raise SourceError("not_bookmarks")
    return finish(parser.read)


# --- Linkwarden ------------------------------------------------------------------------------------------------------

UNORGANIZED = "unorganized"


def _own_name(each: dict[str, Any]) -> str:
    return transfer.one_line(each.get("name"), NAME_MAX)


def collection_paths(collections: list[dict[str, Any]]) -> dict[Any, str]:
    """Each collection's id → its key, the path through its parents ("Reisen / Italien"); Linkwarden's default
    collection "Unorganized" (no parent) is the row without a collection."""
    by_id = {each.get("id"): each for each in collections if isinstance(each, dict)}
    paths: dict[Any, str] = {}
    for key, each in by_id.items():
        parts: list[str] = []
        seen: set[Any] = set()
        current: dict[str, Any] | None = each
        while current is not None and current.get("id") not in seen:
            seen.add(current.get("id"))
            parts.insert(0, transfer.one_line(current.get("name"), NAME_MAX))
            current = by_id.get(current.get("parentId"))
        name = path_name(parts)
        if each.get("parentId") is None and name.casefold() == UNORGANIZED:
            name = ""
        paths[key] = name
    return paths


def linkwarden_item(link: dict[str, Any], collection: str) -> dict[str, Any]:
    tags = [tag.get("name") for tag in link.get("tags") or [] if isinstance(tag, dict)]
    return item(collection, link.get("url"), link.get("name"), link.get("description"), tags, link.get("createdAt"))


def from_linkwarden(collections: list[dict[str, Any]], links: list[tuple[dict[str, Any], Any]]) -> Read:
    """``links``: each link with the id of its collection."""
    paths = collection_paths(collections)
    found = Read()
    seen: set[str] = set()
    for each in collections:
        key = paths.get(each.get("id"), "")
        if key and key not in seen:
            seen.add(key)
            # Below its parent collection with its own name (MARK-22 AC-9); the key stays the whole path.
            found.collections.append({"key": key, "name": _own_name(each) or key,
                                      "parent": paths.get(each.get("parentId")) or None})
    for link, collection_id in links:
        found.items.append(linkwarden_item(link, paths.get(collection_id, "")))
    return found


def read_linkwarden(path: Path) -> Read:
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise SourceError("not_linkwarden") from None
    collections = data.get("collections") if isinstance(data, dict) else None
    if not isinstance(collections, list) or not all(isinstance(each, dict) for each in collections):
        raise SourceError("not_linkwarden")
    links: list[tuple[dict[str, Any], Any]] = []
    for each in collections:
        for link in each.get("links") or []:
            if isinstance(link, dict):
                links.append((link, link.get("collectionId", each.get("id"))))
    return finish(from_linkwarden(collections, links))


# --- nexmark's ZIP ---------------------------------------------------------------------------------------------------


def _member(archive: zipfile.ZipFile, name: Any, names: set[str]) -> str | None:
    if name is None:
        return None
    if not isinstance(name, str) or name not in names or archive.getinfo(name).file_size > MEMBER_MOST:
        raise SourceError("zip_broken")
    return name


def read_member(archive: zipfile.ZipFile, name: str | None) -> bytes | None:
    if not name:
        return None
    return archive.read(name)


def _feeds_of(raw: Any) -> list[dict[str, Any]]:
    from . import feeds  # here: feeds reaches entries, which reaches the readers

    return feeds.read_exported(raw)


def read_nexmark(path: Path) -> Read:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError, ValueError):
        raise SourceError("not_nexmark") from None
    with archive:
        names = set(archive.namelist())
        if transfer.MANIFEST not in names:
            raise SourceError("not_nexmark")
        if archive.getinfo(transfer.MANIFEST).file_size > MANIFEST_MOST:
            raise SourceError("zip_broken")
        try:
            data = json.loads(archive.read(transfer.MANIFEST).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile, OSError):
            raise SourceError("zip_broken") from None
        if not isinstance(data, dict) or data.get("format") != transfer.FORMAT:
            raise SourceError("not_nexmark")
        version = data.get("format_version")
        if not isinstance(version, int) or version < 1:
            raise SourceError("zip_broken")
        if version > transfer.FORMAT_VERSION:
            raise SourceError("zip_newer")
        try:
            if archive.testzip() is not None:
                raise SourceError("zip_broken")
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError):
            raise SourceError("zip_broken") from None
        lists = data.get("lists")
        entries = data.get("entries")
        if not isinstance(lists, list) or not isinstance(entries, list):
            raise SourceError("zip_broken")
        found = Read()
        keys: set[str] = set()
        for each in lists:
            if not isinstance(each, dict) or not isinstance(each.get("key"), str) or each["key"] in keys \
                    or not each["key"]:
                raise SourceError("zip_broken")
            keys.add(each["key"])
            inbox = bool(each.get("inbox"))
            found.collections.append({
                "key": each["key"], "name": "" if inbox else transfer.one_line(each.get("name"), NAME_MAX),
                "inbox": inbox, "parent": each.get("parent") if isinstance(each.get("parent"), str) else None,
                "color": each.get("color"), "symbol": each.get("symbol"),
                "default_view": each.get("default_view"),
                "watch_defaults": each.get("watch_defaults") if isinstance(each.get("watch_defaults"), list) else [],
                "owner": transfer.one_line(each.get("owner"), NAME_MAX) or None})
        versions = shots = copies = 0
        for each in entries:
            if not isinstance(each, dict) or each.get("list") not in keys:
                raise SourceError("zip_broken")
            made = item(each["list"], each.get("url"), each.get("title"), each.get("note"), each.get("tags"),
                        each.get("created_at"))
            entry: dict[str, Any] = {
                "page_title": transfer.one_line(each.get("page_title"), TITLE_MAX),
                "description": str(each.get("description") or "")[:2000],
                # MARK-35 AC-9: as written; the import keeps what nexmark knows (EC-3).
                "color": each.get("color"), "symbol": each.get("symbol"),
                "watchers": each.get("watchers") if isinstance(each.get("watchers"), list) else None,
                "preview": _member(archive, each.get("preview"), names), "versions": []}
            for version in each.get("versions") or []:
                if not isinstance(version, dict):
                    raise SourceError("zip_broken")
                kept = {
                    "created_at": date_of(version.get("created_at")),
                    "reason": version.get("reason")
                    if version.get("reason") in REASONS
                    else "first",
                    "kind": version.get("kind") if version.get("kind") in ("page", "pdf", "image") else "page",
                    "title": transfer.one_line(version.get("title"), TITLE_MAX),
                    "final_url": str(version.get("final_url") or "")[:2048],
                    "via_browser": bool(version.get("via_browser")),
                    "text": _member(archive, version.get("text"), names),
                    "shot": _member(archive, version.get("shot"), names),
                    "boxes": _member(archive, version.get("boxes"), names),
                    "file": _member(archive, version.get("file"), names),
                    "pdf": _member(archive, version.get("pdf"), names),
                    "html": _member(archive, version.get("html"), names),
                    "file_type": str(version.get("file_type") or "")[:100],
                    "shot_width": _whole(version.get("shot_width")),
                    "shot_height": _whole(version.get("shot_height")),
                    "shot_cut": bool(version.get("shot_cut")),
                    "areas": version.get("areas") if isinstance(version.get("areas"), dict) else None,
                    "upload_name": transfer.one_line(version.get("upload_name"), 200),
                    # MARK-26 AC-9: the highlights of the version, checked again when they are written.
                    "highlights": [mark for mark in version.get("highlights")[:2000] if isinstance(mark, dict)]
                    if isinstance(version.get("highlights"), list) else []}
                versions += 1
                shots += kept["shot"] is not None
                copies += any(kept[key] is not None for key in ("file", "boxes", "pdf", "html"))
                entry["versions"].append(kept)
            entry["preview_own"] = bool(each.get("preview_own")) and entry["preview"] is not None
            # MARK-28 AC-9: the place in the list's own order.
            entry["position"] = _whole(each.get("position")) if "position" in each else None
            if not made["u"] and any(kept["file"] or kept["html"] for kept in entry["versions"]):
                # MARK-27 AC-9: an entry without an address comes back when its file is in the ZIP.
                made["r"] = None
                made["h"] = next((kept["upload_name"] for kept in reversed(entry["versions"]) if kept["upload_name"]),
                                 "")[:255]
            made["z"] = entry
            found.items.append(made)
        found.extra = {"versions": versions, "shots": shots, "copies": copies,
                       # MARK-30 AC-10: the feed subscriptions, made again paused when the import starts.
                       "feeds": _feeds_of(data.get("feeds"))}
    return finish(found)


# --- Pocket, Wallabag, Omnivore (MARK-23) --------------------------------------------------------------------------

UNREAD, ARCHIVED = "unread", "archive"
#: The saved text of an article is cut here (about 1 MB of letters): the first version, not a book.
TEXT_MOST = 1_000_000


def _states() -> list[dict[str, Any]]:
    return [{"key": UNREAD, "name": "", "label": UNREAD, "parent": None},
            {"key": ARCHIVED, "name": "", "label": ARCHIVED, "parent": None}]


def plain_text(html: Any) -> str:
    """A saved article as text without HTML (AC-6, EC-6): never shown as HTML."""
    if not isinstance(html, str) or not html.strip():
        return ""
    text, _scripts = page_text.extract(html)
    return text[:TEXT_MOST]


def _names(raw: Any, key: str) -> list[str]:
    """Tags as a list of names, or of objects with ``key`` (Wallabag ``label``, Omnivore ``name``)."""
    if not isinstance(raw, list):
        return []
    return [str(each.get(key) or "") if isinstance(each, dict) else str(each) for each in raw]


def read_pocket(path: Path) -> Read:
    """Pocket's ``part_000000.csv``: ``title``, ``url``, ``time_added``, ``tags`` (``|`` between), ``status``
    (``unread``/``archive``); a BOM, quotes, line breaks inside a title and ``;`` as the separator read too (EC-4)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    head = text.split("\n", 1)[0]
    separator = ";" if head.count(";") > head.count(",") else ","
    csv.field_size_limit(FILE_MOST)
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=separator))
    except csv.Error:
        raise SourceError("not_pocket") from None
    if not rows:
        raise SourceError("not_pocket")
    columns = [name.strip().lower() for name in rows[0]]
    if "url" not in columns or not {"time_added", "status"} & set(columns):
        raise SourceError("not_pocket")
    at = {name: columns.index(name) for name in ("title", "url", "time_added", "tags", "status") if name in columns}

    def cell(row: list[str], name: str) -> str:
        index = at.get(name)
        return row[index] if index is not None and index < len(row) else ""

    found = Read(collections=_states())
    for row in rows[1:]:
        if not any(part.strip() for part in row):
            continue
        state = ARCHIVED if cell(row, "status").strip().lower() == ARCHIVED else UNREAD
        tags = [part for part in cell(row, "tags").split("|") if part.strip()]
        found.items.append(item(state, cell(row, "url"), cell(row, "title"), "", tags, cell(row, "time_added")))
    return finish(found)


def read_wallabag(path: Path) -> Read:
    """Wallabag's JSON export (a list of articles): ``url``, ``title``, ``created_at``, ``tags``, ``is_archived``,
    ``is_starred``, ``content`` (HTML)."""
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise SourceError("not_wallabag") from None
    if not isinstance(data, list) or not all(isinstance(each, dict) for each in data) or (
            data and not any("is_archived" in each or "is_starred" in each for each in data)):
        raise SourceError("not_wallabag")
    found = Read(collections=_states())
    texts = starred = 0
    for each in data:
        state = ARCHIVED if each.get("is_archived") in (1, True, "1", "true") else UNREAD
        made = item(state, each.get("url"), each.get("title"), "", _names(each.get("tags"), "label"),
                    each.get("created_at"))
        text = plain_text(each.get("content"))
        if text:
            made["x"] = text
            texts += made["r"] is None
        if each.get("is_starred") in (1, True, "1", "true"):
            made["star"] = True
            starred += made["r"] is None
        found.items.append(made)
    found.extra = {"texts": texts, "starred": starred}
    return finish(found)


_METADATA = re.compile(r"^(?:[^/]+/)?metadata_[^/]*\.json$")


def read_omnivore(path: Path) -> Read:
    """Omnivore's ZIP: ``metadata_*.json`` (lists of articles: ``url``, ``title``, ``description``, ``savedAt``,
    ``labels``, ``state``, ``slug``) and ``content/<slug>.html``. A path out of the ZIP, a member too large, more than
    ``UNPACKED_MOST`` unpacked or more than ``METADATA_FILES_MOST`` article lists refuse the whole file (EC-7). A saved
    text larger than ``CONTENT_MOST`` is left out, and each text belongs to the first article that names it."""
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError, ValueError):
        raise SourceError("not_omnivore") from None
    with archive:
        infos = archive.infolist()
        for info in infos:
            parts = info.filename.replace("\\", "/").split("/")
            if info.filename.startswith(("/", "\\")) or ".." in parts or ":" in parts[0] \
                    or info.file_size > MEMBER_MOST:
                raise SourceError("zip_broken")
        if sum(info.file_size for info in infos) > UNPACKED_MOST:
            raise SourceError("zip_broken")
        names = {info.filename for info in infos}
        metadata = sorted(name for name in names if _METADATA.match(name))
        if not metadata:
            raise SourceError("not_omnivore")
        if len(metadata) > METADATA_FILES_MOST \
                or sum(archive.getinfo(name).file_size for name in metadata) > MANIFEST_MOST:
            raise SourceError("zip_broken")
        found = Read(collections=_states())
        texts = 0
        used: set[str] = set()
        for name in metadata:
            if archive.getinfo(name).file_size > MANIFEST_MOST:
                raise SourceError("zip_broken")
            try:
                data = json.loads(archive.read(name).decode("utf-8-sig"))
            except (ValueError, UnicodeDecodeError, zipfile.BadZipFile, OSError):
                raise SourceError("not_omnivore") from None
            if not isinstance(data, list) or not all(isinstance(each, dict) for each in data):
                raise SourceError("not_omnivore")
            folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
            for each in data:
                state = ARCHIVED if str(each.get("state") or "").lower() == "archived" else UNREAD
                made = item(state, each.get("url"), each.get("title"), each.get("description"),
                            _names(each.get("labels"), "name"), each.get("savedAt"))
                slug = each.get("slug")
                member = f"{folder}content/{slug}.html" if isinstance(slug, str) and slug else None
                if member in names and member not in used and archive.getinfo(member).file_size <= CONTENT_MOST:
                    used.add(member)
                    made["zc"] = member
                    texts += made["r"] is None
                found.items.append(made)
        found.extra = {"texts": texts}
    return finish(found)


def read_file(source: str, path: Path) -> Read:
    if source == "pocket":
        return read_pocket(path)
    if source == "wallabag":
        return read_wallabag(path)
    if source == "omnivore":
        return read_omnivore(path)
    if source == "bookmarks":
        return read_bookmarks(path)
    if source == "linkwarden":
        return read_linkwarden(path)
    if source == "nexmark":
        return read_nexmark(path)
    raise error("invalid_input", "The input is not valid.", 422, fields=["source"])
