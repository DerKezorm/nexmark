"""Files as entries (MARK-27): a PDF, a picture or an HTML file uploaded as an entry without an address or as one more
version of an entry, and an own preview picture.

**What a file is** decides its content, never its name (EC-1): ``sniff`` looks at the first bytes. A PDF starts with
``%PDF-``, PNG, JPEG, GIF and WebP with their signatures; an HTML file is text (no NUL byte) whose first tag after
spaces, a byte-order mark and comments is a doctype ``html``, ``<html>``, ``<head>``, ``<body>`` or one of the tags a
saved page starts with. An SVG (``<svg``, also after ``<?xml``) is never taken: it can carry scripts.

**The version**: ``page_of`` makes the ``fetcher.Page`` that ``archive.write`` stores, so an uploaded file is a version
like a fetched one (MARK-4): a PDF and a picture are a file version; the text of a PDF comes from ``pypdf`` (a broken
one has none, EC-7). An HTML file goes through the rewriter of MARK-24 (``page_copy``) with its own ``<style>``
blocks and nothing from outside, and is stored as the version's HTML copy, served only in the sandbox (AC-4, EC-5);
its text is the page's text. The reason is ``upload`` ("Hochgeladen"); no watcher looks at it (AC-5).

**An entry without an address** has ``url`` and ``url_key`` empty and the file's name in ``host`` (AC-8): no doubles,
no fetch, no watcher, no check whether the page is there (AC-7). ``ROW_EXTRA`` tells the page which file it shows and
where "Öffnen" leads (the newest file).

**The preview** (AC-6): ``set_preview`` keeps the page's picture beside it as ``preview-page.jpg`` and marks the entry,
so a fetch never replaces the own one; ``page_preview`` takes the page's picture back (or the top of the newest
screenshot or picture, or none).

The routers read the request themselves and stop at the limit (``FILE_MOST``, ``PREVIEW_MOST``) before the body is
whole (EC-2); a body that stops halfway makes nothing (EC-8).
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import error
from ..models import utcnow
from ..models_archive import IMAGE, PAGE, PDF, UPLOAD, Version
from ..models_entries import Entry
from . import archive, browser, entries, fetcher, page_copy, page_meta, page_text

logger = logging.getLogger("nexmark.uploads")

#: The biggest file (EC-2) and the biggest preview picture.
FILE_MOST = 25 * 1024 * 1024
PREVIEW_MOST = 5 * 1024 * 1024
#: What a request may carry beside the file (the form's fields and its boundaries).
FORM_EXTRA = 256 * 1024
#: The page's own picture beside an uploaded one (AC-6, "Bild der Seite nehmen").
PAGE_PREVIEW = "preview-page.jpg"
#: The name of a file as it is kept, at most.
NAME_MOST = 200
#: The text of a PDF, at most (the same as a page's text).
TEXT_MOST = 1_000_000

HTML_KIND = "html"
#: Kind → (version kind, file ending, type).
KINDS: dict[str, tuple[str, str, str]] = {
    "pdf": (PDF, "pdf", "application/pdf"),
    "png": (IMAGE, "png", "image/png"),
    "jpeg": (IMAGE, "jpg", "image/jpeg"),
    "gif": (IMAGE, "gif", "image/gif"),
    "webp": (IMAGE, "webp", "image/webp"),
    HTML_KIND: (PAGE, "html", "text/html"),
}
PICTURES = ("png", "jpeg", "gif", "webp")

_LEAD = re.compile(rb"^(?:\xef\xbb\xbf)?(?:\s|<!--.*?-->)*", re.DOTALL)
_HTML_START = re.compile(
    rb"<(?:!doctype\s+html|html|head|body|meta|title|style|link|base|div|p|h[1-6]|table|article|main|section|header)"
    rb"[\s>/]", re.IGNORECASE)
_XML = re.compile(rb"^<\?xml[^>]*\?>", re.IGNORECASE)


def kind_error() -> Exception:
    return error("file_kind", "This kind of file is not taken. PDF, PNG, JPEG, WebP, GIF and HTML are.", 415)


def too_big(most: int) -> Exception:
    return error("file_too_big", "The file is too big.", 413, most=most // (1024 * 1024))


def no_room() -> Exception:
    return error("no_room", "No room left on the server.", 507)


def sniff(data: bytes) -> str | None:
    """The kind of a file by its first bytes (EC-1): ``pdf``, ``png``, ``jpeg``, ``gif``, ``webp``, ``html``."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:8192]
    if not head or b"\x00" in head:
        return None
    rest = head[_LEAD.match(head).end():]  # type: ignore[union-attr]
    xml = _XML.match(rest)
    if xml:
        rest = rest[xml.end():]
        rest = rest[_LEAD.match(rest).end():]  # type: ignore[union-attr]
    # An SVG (``<svg``, also after ``<?xml``) starts with none of these tags and is never taken.
    return HTML_KIND if _HTML_START.match(rest) else None


def clean_name(raw: Any) -> str:
    """The file's name without folders and odd signs, at most ``NAME_MOST`` letters."""
    name = str(raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(sign for sign in name if sign.isprintable() and sign not in '<>:"|?*')
    return " ".join(name.split())[:NAME_MOST].strip(" .") or "file"


def _stem(name: str) -> str:
    """The name without its ending (AC-2)."""
    stem = name.rsplit(".", 1)[0] if "." in name.strip(".") else name
    return stem.strip() or name


class _Styles(HTMLParser):
    """The text of every ``<style>`` block of a file (the rewriter drops the blocks themselves)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.inside = False
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "style":
            self.inside = True
            self.found.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self.inside = False

    def handle_data(self, data: str) -> None:
        if self.inside and self.found:
            self.found[-1] += data


def _decode(data: bytes) -> str:
    head = data[:2048].decode("ascii", errors="ignore").lower()
    found = re.search(r"charset\s*=\s*[\"']?([a-z0-9_.:-]+)", head)
    for charset in ([found.group(1)] if found else []) + ["utf-8"]:
        try:
            return data.decode(charset)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")


def clean_html(data: bytes, *, blank_fields: bool = False) -> tuple[bytes, str, str]:
    """An uploaded HTML file as MARK-24 keeps a page (AC-4, EC-5): the cleaned file, its title and its text. With
    ``blank_fields`` (a page from the account's browser, MARK-32 EC-2) no form field keeps what was typed into it."""
    raw = _decode(data)
    title, _description, _picture = page_meta.parse(raw[: page_meta.MAX_BYTES], "")
    styles = _Styles()
    try:
        styles.feed(raw)
        styles.close()
    except Exception:  # noqa: BLE001, S110 (a broken file keeps what was read)
        pass
    snapshot = {"html": raw, "base": "", "sheets": [{"text": text} for text in styles.found if text.strip()]}
    cleaned = page_copy.build(snapshot, page_copy.Resources(), title,
                              rewriter=page_copy.BlankFields if blank_fields else page_copy._Rewriter)
    # The text comes from the cleaned file, so nothing the rewriter dropped (a typed value) reaches the search.
    text, _scripts = page_text.extract(cleaned.decode("utf-8") if blank_fields else raw)
    return cleaned, title, text


def _pdf_facts(data: bytes) -> tuple[str, str]:
    """Title and text of a PDF; a broken one has neither (EC-7)."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        title = ""
        try:
            title = str((reader.metadata or {}).get("/Title") or "").strip()
        except Exception:  # noqa: BLE001 (broken metadata)
            title = ""
        parts: list[str] = []
        size = 0
        for page in reader.pages:
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001, S112 (a broken page is left out)
                continue
            parts.append(text)
            size += len(text)
            if size > TEXT_MOST:
                break
        return " ".join(title.split())[:500], page_text.tidy("\n".join(parts))[:TEXT_MOST]
    except Exception:  # noqa: BLE001 (not a PDF pypdf can read)
        return "", ""


@dataclass
class Made:
    """An uploaded file, ready to be a version."""

    page: fetcher.Page
    name: str
    kind: str


def page_of(name: str, data: bytes) -> Made:
    """The version of an uploaded file; a file of another kind answers ``file_kind`` (EC-1)."""
    kind = sniff(data)
    if kind is None:
        raise kind_error()
    version_kind, ending, content_type = KINDS[kind]
    page = fetcher.Page("ok", status=200, kind=version_kind, content_type=content_type, shot_missing="uploaded")
    if kind == "pdf":
        page.file, page.file_ending = data, ending
        page.title, page.text = _pdf_facts(data)
    elif kind in PICTURES:
        page.file, page.file_ending = data, ending
    else:
        cleaned, title, text = clean_html(data)
        page.html, page.title, page.text = cleaned, title, text
        page.content_type = ""
    return Made(page=page, name=name, kind=kind)


def _write(db: Session, entry: Entry, made: Made) -> Version:
    try:
        version = archive.write(db, entry, made.page, UPLOAD)
    except archive.Full:
        raise no_room() from None
    version.upload_name = made.name
    if made.kind in PICTURES and entry.preview_at is None:
        archive.write_preview(entry, made.page.file)
    return version


def create(db: Session, account_id: int, *, name: Any, data: bytes, list_id: int | None, title: Any = None,
           note: Any = "", tags: Any = None) -> Entry:
    """AC-1, AC-2: a new entry without an address with the file as its first version."""
    list_row = entries._editable_list(db, list_id, account_id)
    made = page_of(clean_name(name), data)
    own_title = entries._clean_title(title)
    clean_note = entries._clean_note(note)
    names = entries.clean_tags(tags)
    entry = Entry(list_id=list_row.id, url="", url_key="", host=made.name[:255], own_title=own_title,
                  page_title=(made.page.title or _stem(made.name))[:2000], note=clean_note, added_by=account_id,
                  note_by=account_id if clean_note else None, follows_default=False, fetch_state=entries.OK,
                  fetched_at=utcnow(), archive_state="ok")
    db.add(entry)
    db.flush()
    try:
        entries._set_tags(db, entry, names)
        _write(db, entry, made)
        entries._index(entry, names)
        db.commit()
    except BaseException:
        db.rollback()
        shutil.rmtree(archive.entry_dir(entry.id), ignore_errors=True)
        raise
    logger.info("File saved as an entry id=%s list=%s kind=%s", entry.id, list_row.id, made.kind)
    return entry


def add_version(db: Session, entry: Entry, *, name: Any, data: bytes) -> Version:
    """AC-5: the file as the newest version of the entry, reason "Hochgeladen"."""
    made = page_of(clean_name(name), data)
    folder_before = set(os.listdir(archive.entry_dir(entry.id))) if archive.entry_dir(entry.id).is_dir() else set()
    try:
        version = _write(db, entry, made)
        if not entry.url:
            entry.host = made.name[:255]
            entries.reindex(entry)
        # A home-network bookmark stays one: an uploaded file is no fetch (MARK-4 AC-12).
        if entry.archive_state != "local":
            entry.archive_state = "ok"
        entry.updated_at = utcnow()
        db.commit()
    except BaseException:
        db.rollback()
        folder = archive.entry_dir(entry.id)
        for name_now in set(os.listdir(folder)) - folder_before if folder.is_dir() else ():
            shutil.rmtree(folder / name_now, ignore_errors=True)
        raise
    logger.info("File saved as a version entry=%s version=%s kind=%s", entry.id, version.id, made.kind)
    return version


# --- The preview (AC-6) ----------------------------------------------------------------------------------------------


def set_preview(db: Session, entry: Entry, data: bytes) -> None:
    """The account's own picture as the entry's preview; the page's picture waits beside it."""
    if sniff(data) not in PICTURES:
        raise error("preview_kind", "A preview is a PNG, JPEG, WebP or GIF picture.", 415)
    small = browser.thumbnail(data)
    if small is None:
        raise error("preview_broken", "This picture cannot be read.", 422)
    folder = archive.entry_dir(entry.id)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        current = folder / archive.PREVIEW
        if not entry.preview_own and entry.preview_at is not None and current.is_file():
            os.replace(current, folder / PAGE_PREVIEW)
        partial = folder / (archive.PREVIEW + ".part")
        with open(partial, "wb") as handle:
            handle.write(small)
        os.chmod(partial, 0o600)
        os.replace(partial, current)
    except OSError as problem:
        if problem.errno in (28, 122):
            raise no_room() from None
        raise
    entry.preview_at = utcnow()
    entry.preview_own = True
    entry.updated_at = utcnow()
    db.commit()


def page_preview(db: Session, entry: Entry) -> None:
    """"Bild der Seite nehmen": the page's picture again, else the top of the newest screenshot or picture."""
    if not entry.preview_own:
        return
    folder = archive.entry_dir(entry.id)
    kept = folder / PAGE_PREVIEW
    entry.preview_own = False
    entry.preview_at = None
    if kept.is_file():
        os.replace(kept, folder / archive.PREVIEW)
        entry.preview_at = utcnow()
    else:
        (folder / archive.PREVIEW).unlink(missing_ok=True)
        for version in db.scalars(select(Version).where(Version.entry_id == entry.id, Version.shot_dropped.is_(False))
                                  .order_by(Version.created_at.desc(), Version.id.desc()).limit(5)):
            name = archive.SHOT if version.shot_bytes else (version.file_name if version.kind == IMAGE else "")
            path = archive.version_dir(version) / name if name else None
            if path is not None and path.is_file() and archive.write_preview(entry, path.read_bytes()):
                break
    entry.updated_at = utcnow()
    db.commit()


# --- What the page shows (AC-8) -------------------------------------------------------------------------------------


def file_kind(version: Version) -> str:
    if version.kind == PDF:
        return "pdf"
    if version.kind == IMAGE:
        return "image"
    return HTML_KIND


def open_path(entry_id: int, version: Version) -> str:
    """Where "Öffnen" leads: the file, or the HTML copy in its sandbox."""
    if version.kind == PAGE:
        return f"/api/entries/{entry_id}/versions/{version.id}/html"
    return f"/api/entries/{entry_id}/versions/{version.id}/file"


def newest_files(db: Session, ids: list[int]) -> dict[int, Version]:
    """The newest version of each entry (of those without an address)."""
    out: dict[int, Version] = {}
    if not ids:
        return out
    for version in db.scalars(select(Version).where(Version.entry_id.in_(ids))
                              .order_by(Version.entry_id, Version.created_at, Version.id)):
        out[version.entry_id] = version
    return out


def row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    del account_id
    newest = newest_files(db, [entry.id for entry in found if not entry.url])
    out: dict[int, dict[str, Any]] = {}
    for entry in found:
        version = newest.get(entry.id)
        file = None
        if not entry.url and version is not None:
            file = {"kind": file_kind(version), "name": version.upload_name or entry.host,
                    "version": version.id, "open": open_path(entry.id, version)}
        out[entry.id] = {"file": file, "preview_own": entry.preview_own}
    return out


entries.ROW_EXTRA.append(row_extra)

