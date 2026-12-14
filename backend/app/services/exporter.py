"""The export (MARK-16): the account's lists as a bookmark file for any browser, as a ZIP with JSON that nexmark reads
again (``services/transfer.py`` describes its form), or as a table (CSV).

An export is asked for on the page and made by the worker (``transfer_worker``), never in the request (EC-11). It is
written as ``<name>.part`` in its own folder and named when it is whole; a restart in the middle or a full disk marks it
failed and takes the half file away (EC-6). A done export is ready for ``READY_DAYS`` days, then a job deletes the file
and the row says "abgelaufen" (AC-7, EC-7). A large one (from ``LARGE_BYTES`` or ``SLOW_SECONDS``) sends the mail
"Export fertig" with a link to the page, never the file (AC-8).

Which lists: all own lists or one of them, and on request the lists shared with the account (AC-4, MARK-10): those are
the lists ``lists.visible_ids`` gives beyond the own ones, so the rights of sharing decide (a share taken back before
the export runs takes the list out). Entries, notes and tags of other people in them come along; votes and comments
(MARK-11) never do, nor shares and links for guests (Out of Scope).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, clock
from ..db import SessionLocal
from ..errors import error
from ..models import Account, utcnow
from ..models_archive import Version
from ..models_entries import Entry, EntryTag, EntryWatcher, Tag
from ..models_lists import BookmarkList
from ..models_reading import Highlight
from ..models_transfer import (
    CSV,
    DONE,
    EXPIRED,
    FAILED,
    FORMATS,
    HTML,
    RUNNING,
    WAITING,
    ZIP,
    ExportJob,
)
from ..vendor import nexpost
from . import (
    account_cleanup,
    archive,
    changes,
    cleanup,
    lists,
    mailer,
    once,
    settings_service,
    texts,
    transfer,
    transfer_worker,
)
from .post_store import PostStore

logger = logging.getLogger("nexmark.export")

KIND = "exports"
READY_DAYS = 7
#: From here an export is "large" and sends the mail (AC-8).
LARGE_BYTES = 100 * 1024 * 1024
SLOW_SECONDS = 60.0
#: Rows of exports that expired or failed go after this many days.
ROWS_KEPT_DAYS = 30
#: Entries read from the database at a time.
BATCH = 500
#: What a spreadsheet would take as the start of a formula (EC-3).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# --- What the page shows --------------------------------------------------------------------------------------------


def _own(db: Session, account_id: int) -> list[BookmarkList]:
    """The own lists as the sidebar's tree reads them (MARK-22): each list followed by the lists below it."""
    return lists.tree_order(db, account_id, list(db.scalars(select(BookmarkList).where(
        BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None))
        .order_by(BookmarkList.inbox.desc(), BookmarkList.name, BookmarkList.id))))


def shared_lists(db: Session, account_id: int) -> list[BookmarkList]:
    """The lists shared with the account that it sees now (MARK-10: a share to it, the owner's account there, not in
    the trash), by name."""
    ids = set(lists.visible_ids(db, account_id)) - {row.id for row in _own(db, account_id)}
    if not ids:
        return []
    return list(db.scalars(select(BookmarkList).where(BookmarkList.id.in_(ids))
                           .order_by(BookmarkList.name, BookmarkList.id)))


def _sizes(db: Session, list_ids: list[int]) -> dict[int, dict[str, int]]:
    """Per list: its entries and the bytes of their screenshots and of their archived copies (AC-6, roughly)."""
    found = {list_id: {"count": 0, "shots": 0, "copies": 0} for list_id in list_ids}
    if not list_ids:
        return found
    for list_id, count in db.execute(select(Entry.list_id, func.count()).where(
            Entry.list_id.in_(list_ids), Entry.deleted_at.is_(None)).group_by(Entry.list_id)):
        found[list_id]["count"] = int(count)
    for list_id, shots, copies in db.execute(
            select(Entry.list_id, func.coalesce(func.sum(Version.shot_bytes), 0),
                   func.coalesce(func.sum(Version.file_bytes + Version.pdf_bytes + Version.html_bytes), 0))
            .join(Entry, Entry.id == Version.entry_id)
            .where(Entry.list_id.in_(list_ids), Entry.deleted_at.is_(None), Version.shot_dropped.is_(False))
            .group_by(Entry.list_id)):
        found[list_id]["shots"] = int(shots)
        found[list_id]["copies"] = int(copies)
    return found


def _owner_name(db: Session, row: BookmarkList) -> str:
    owner = db.get(Account, row.owner_id)
    return (owner.display_name or owner.name) if owner is not None else ""


def choices(db: Session, account_id: int) -> dict[str, Any]:
    """The lists to choose from (AC-1, AC-4) with their numbers and sizes."""
    own = _own(db, account_id)
    shared = shared_lists(db, account_id)
    sizes = _sizes(db, [row.id for row in own + shared])
    return {
        "own": [{"id": row.id, "name": row.name, "inbox": row.inbox,
                 "path": [above.name for above in lists.chain(db, row)], **sizes[row.id]} for row in own],
        "shared": [{"id": row.id, "name": row.name, "owner": _owner_name(db, row), **sizes[row.id]}
                   for row in shared],
    }


def view(job: ExportJob) -> dict[str, Any]:
    return {
        "id": job.id, "format": job.format, "lists": job.lists, "shared": job.shared, "shots": job.shots,
        "copies": job.copies, "state": job.state, "error": job.error, "size": job.size, "entries": job.entries,
        "left_out": job.left_out,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
    }


def listing(db: Session, account_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(select(ExportJob).where(ExportJob.account_id == account_id)
                      .order_by(ExportJob.created_at.desc(), ExportJob.id.desc()).limit(50))
    return [view(row) for row in rows]


# --- Asking for one -------------------------------------------------------------------------------------------------


def _bad(field_name: str) -> Exception:
    return error("invalid_input", "This export cannot be made.", 422, field=field_name)


def ask(db: Session, account_id: int, body: dict[str, Any]) -> ExportJob:
    """A new export, waiting for the worker. A second click (the same ``key``, or while one of the account waits or
    runs) answers the export there is (EC-12)."""
    kind = body.get("format")
    if kind not in FORMATS:
        raise _bad("format")
    chosen = body.get("lists", "own")
    if chosen != "own":
        try:
            list_id = int(chosen)
        except (TypeError, ValueError):
            raise _bad("lists") from None
        row, _level = lists.reach(db, list_id, account_id)
        if row.owner_id != account_id:
            raise _bad("lists")
        chosen = str(list_id)
    key = str(body.get("key") or "")[:100]
    with once.held("export", account_id, key) as found:
        made = found()
        if made is not None and (job := db.get(ExportJob, made)) is not None:
            return job
        busy = db.scalar(select(ExportJob).where(ExportJob.account_id == account_id,
                                                 ExportJob.state.in_((WAITING, RUNNING))).limit(1))
        if busy is not None:
            return busy
        job = ExportJob(account_id=account_id, format=kind, lists=chosen, shared=bool(body.get("shared")),
                        shots=kind == ZIP and bool(body.get("shots")), copies=kind == ZIP and bool(body.get("copies")))
        db.add(job)
        db.commit()
        once.remember("export", account_id, key, job.id)
    transfer_worker.wake()
    return job


def file_of(db: Session, account_id: int, job_id: int) -> tuple[Path, str]:
    """The file of a done export of the account (EC-8: nobody else's); expired or not done: 404."""
    job = db.get(ExportJob, job_id)
    if job is None or job.account_id != account_id or job.state != DONE or not job.file_name:
        raise error("not_found", "Not found.", 404)
    path = transfer.folder(KIND, job.id) / job.file_name
    if not path.is_file():
        raise error("not_found", "Not found.", 404)
    return path, job.file_name


# --- Making one -----------------------------------------------------------------------------------------------------


@dataclass
class _Plan:
    account: Account
    language: str
    own: list[BookmarkList]
    shared: list[BookmarkList] = field(default_factory=list)
    #: MARK-27 AC-9: entries without an address the bookmark file leaves out.
    left_out: int = 0

    @property
    def rows(self) -> list[BookmarkList]:
        return self.own + self.shared

    def parent(self, row: BookmarkList) -> int | None:
        """The exported list ``row`` hangs below (MARK-22 AC-10): only own lists form a tree, and a list whose list
        above is not exported stands on top."""
        if row.inbox or row.parent_id is None or row not in self.own:
            return None
        return row.parent_id if any(each.id == row.parent_id for each in self.own) else None


def _plan(db: Session, job: ExportJob, account: Account) -> _Plan:
    own = _own(db, account.id)
    if job.lists != "own":
        own = [row for row in own if str(row.id) == job.lists]
    return _Plan(account=account, language=texts.language_of(mailer.language_for(db, account)), own=own,
                 shared=shared_lists(db, account.id) if job.shared else [])


def _name(plan: _Plan, row: BookmarkList) -> str:
    return texts.words(plan.language)["export"]["inbox"] if row.inbox else row.name


def _path_name(db: Session, plan: _Plan, row: BookmarkList) -> str:
    """The list column of the CSV: an own list with the names above it, "Reisen / Italien" (MARK-22 AC-10); a list
    shared with the account stands with its name only (AC-8)."""
    if row.inbox or row not in plan.own:
        return _name(plan, row)
    return " / ".join([above.name for above in lists.chain(db, row)] + [row.name])


def _entries(db: Session, list_ids: list[int]) -> Any:
    """The entries of the lists outside the trash in the list's own order (MARK-28 AC-9), in batches."""
    offset = 0
    while list_ids:
        batch = list(db.scalars(select(Entry).where(Entry.list_id.in_(list_ids), Entry.deleted_at.is_(None))
                                .order_by(Entry.list_id, Entry.position, Entry.id.desc())
                                .offset(offset).limit(BATCH)))
        if not batch:
            return
        yield batch
        offset += len(batch)


def _tags(db: Session, ids: list[int]) -> dict[int, list[str]]:
    found: dict[int, list[str]] = {entry_id: [] for entry_id in ids}
    if ids:
        for entry_id, name in db.execute(select(EntryTag.entry_id, Tag.name).join(Tag, Tag.id == EntryTag.tag_id)
                                         .where(EntryTag.entry_id.in_(ids)).order_by(EntryTag.position, Tag.id)):
            found[entry_id].append(name)
    return found


def _title(entry: Entry) -> str:
    return entry.own_title or entry.page_title or entry.url


def _seconds(moment: datetime | None) -> int:
    return int(moment.timestamp()) if moment is not None else 0


def _write_html(db: Session, plan: _Plan, out: io.TextIOBase) -> int:
    """AC-2: the Netscape bookmark file every browser and Linkwarden read; each list a folder, no watchers; a list
    below another a folder inside its folder (MARK-22 AC-10)."""
    out.write('<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<!-- This is an automatically generated file. -->\n'
              '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">\n<TITLE>Bookmarks</TITLE>\n'
              '<H1>Bookmarks</H1>\n<DL><p>\n')
    children: dict[int | None, list[BookmarkList]] = {}
    for row in plan.rows:
        children.setdefault(plan.parent(row), []).append(row)
    count = 0

    def folder(row: BookmarkList, depth: int) -> None:
        nonlocal count
        pad = "    " * depth
        out.write(f'{pad}<DT><H3 ADD_DATE="{_seconds(row.created_at)}">{escape(_name(plan, row))}</H3>\n'
                  f'{pad}<DL><p>\n')
        for below in children.get(row.id, []):
            folder(below, depth + 1)
        for batch in _entries(db, [row.id]):
            tags = _tags(db, [entry.id for entry in batch])
            marks = _marks(db, [entry.id for entry in batch])
            for entry in batch:
                if not entry.url:
                    plan.left_out += 1  # MARK-27 AC-9: a bookmark needs an address
                    continue
                tagged = f' TAGS="{escape(",".join(tags[entry.id]))}"' if tags[entry.id] else ""
                out.write(f'{pad}    <DT><A HREF="{escape(entry.url)}" ADD_DATE="{_seconds(entry.created_at)}"'
                          f'{tagged}>{escape(_title(entry))}</A>\n')
                described = _described(entry.note, marks.get(entry.id, []))
                if described:
                    out.write(f"{pad}    <DD>{escape(described)}\n")
                count += 1
        out.write(f"{pad}</DL><p>\n")

    for row in children.get(None, []):
        folder(row, 1)
    out.write("</DL><p>\n")
    return count


def _marks(db: Session, ids: list[int]) -> dict[int, list[Highlight]]:
    """The highlights of these entries (MARK-26 AC-9), by version and place."""
    out: dict[int, list[Highlight]] = {}
    if ids:
        for row in db.scalars(select(Highlight).where(Highlight.entry_id.in_(ids))
                              .order_by(Highlight.entry_id, Highlight.version_id, Highlight.start)):
            out.setdefault(row.entry_id, []).append(row)
    return out


def _quoted(rows: list[Highlight]) -> str:
    """Each highlight as a quote, its note after a dash."""
    return "\n".join(f"\u201e{' '.join(row.quote.split())}\u201c" + (f" \u2013 {row.note}" if row.note else "")
                     for row in rows)


def _described(note: str, rows: list[Highlight]) -> str:
    quotes = _quoted(rows)
    return "\n\n".join(part for part in (note, quotes) if part)


def safe_cell(value: str) -> str:
    """EC-3: a cell a spreadsheet would run as a formula starts with an apostrophe."""
    return "'" + value if value.startswith(FORMULA_START) else value


def _price(entry: Entry, language: str) -> str:
    if entry.price_text:
        return entry.price_text
    if entry.price is None:
        return ""
    text = f"{entry.price:.2f}"
    return text.replace(".", ",") if language == "de" else text


def _write_csv(db: Session, plan: _Plan, out: io.TextIOBase) -> int:
    """AC-5: one row per entry with list, title, link, tags, last price and note; ``;`` and a comma for decimals in
    German, ``,`` in English, so a spreadsheet opens it in columns."""
    out.write("﻿")
    writer = csv.writer(out, delimiter=";" if plan.language == "de" else ",", lineterminator="\r\n")
    writer.writerow(texts.words(plan.language)["export"]["columns"])
    count = 0
    for row in plan.rows:
        name = _path_name(db, plan, row)
        for batch in _entries(db, [row.id]):
            tags = _tags(db, [entry.id for entry in batch])
            marks = _marks(db, [entry.id for entry in batch])
            for entry in batch:
                writer.writerow([safe_cell(cell) for cell in (
                    name, _title(entry), entry.url, ", ".join(tags[entry.id]), _price(entry, plan.language),
                    entry.note, _quoted(marks.get(entry.id, [])))])
                count += 1
    return count


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _member(handle: zipfile.ZipFile, name: str, path: Path, packed: bool) -> str | None:
    """A file of the archive into the ZIP under ``name``; None when it is not there any more."""
    if not path.is_file():
        return None
    handle.write(path, name, compress_type=zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED)
    return name


def _write_zip(db: Session, job: ExportJob, plan: _Plan, handle: zipfile.ZipFile) -> int:
    """AC-3, AC-6: lists, entries, notes, tags, watchers with area and beat, the versions as text; screenshots
    (with the boxes of the page and the preview picture) and archived copies only when chosen."""
    keys = {row.id: f"l{number}" for number, row in enumerate(plan.rows, 1)}
    manifest: dict[str, Any] = {
        "format": transfer.FORMAT, "format_version": transfer.FORMAT_VERSION,
        "app_version": __version__,
        "created_at": utcnow().isoformat(),
        "lists": [{"key": keys[row.id], "name": "" if row.inbox else row.name, "inbox": row.inbox,
                   "parent": keys.get(plan.parent(row) or 0),
                   "color": row.color, "symbol": row.symbol, "watch_defaults": list(row.watch_defaults or []),
                   # MARK-33 AC-13: the view the list opens in for everybody who chose none.
                   "default_view": row.default_view,
                   "owner": None if row.owner_id == plan.account.id else _owner_name(db, row)}
                  for row in plan.rows],
        "entries": [],
    }
    count = 0
    places: dict[int, int] = {}
    for row in plan.rows:
        for batch in _entries(db, [row.id]):
            ids = [entry.id for entry in batch]
            tags = _tags(db, ids)
            watchers: dict[int, list[Any]] = {entry_id: [] for entry_id in ids}
            for watcher in db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id.in_(ids))
                                      .order_by(EntryWatcher.entry_id, EntryWatcher.position, EntryWatcher.id)):
                watchers[watcher.entry_id].append(watcher.spec)
            versions: dict[int, list[Version]] = {entry_id: [] for entry_id in ids}
            for version in db.scalars(select(Version).where(Version.entry_id.in_(ids))
                                      .order_by(Version.entry_id, Version.created_at, Version.id)):
                versions[version.entry_id].append(version)
            marks = _marks(db, ids)
            for entry in batch:
                count += 1
                base = f"entries/{count}"
                preview = None
                # MARK-27 AC-9: an own preview comes along always, the page's with the screenshots.
                if (job.shots or entry.preview_own) and entry.preview_at is not None:
                    preview = _member(handle, f"{base}/preview.jpg", archive.entry_dir(entry.id) / archive.PREVIEW,
                                      False)
                shown_versions = []
                people: dict[int, str] = {}
                for mark in marks.get(entry.id, []):
                    if mark.by_id is not None and mark.by_id not in people:
                        person = lists.person(db.get(Account, mark.by_id))
                        people[mark.by_id] = (person or {}).get("name", "") if person else ""
                for number, version in enumerate(versions[entry.id], 1):
                    folder = archive.version_dir(version)
                    at = f"{base}/{number}"
                    text_name = None
                    if version.text and not version.text_dropped:
                        handle.writestr(f"{at}/text.txt", version.text.encode("utf-8"),
                                        compress_type=zipfile.ZIP_DEFLATED)
                        text_name = f"{at}/text.txt"
                    shot = boxes = copy = None
                    if job.shots and version.shot_bytes and not version.shot_dropped:
                        shot = _member(handle, f"{at}/shot.jpg", folder / archive.SHOT, False)
                        boxes = _member(handle, f"{at}/boxes.json", folder / archive.BOXES, True) if shot else None
                    if job.copies and version.file_name and not version.shot_dropped:
                        ending = version.file_name.rsplit(".", 1)[-1] if "." in version.file_name else "bin"
                        copy = _member(handle, f"{at}/file.{ending}", folder / version.file_name, False)
                    # MARK-24 AC-8: the page as a PDF and as one HTML file come with the copies.
                    pdf = html = None
                    if job.copies and not version.shot_dropped:
                        if version.pdf_bytes:
                            pdf = _member(handle, f"{at}/page.pdf", folder / archive.PDF_FILE, False)
                        if version.html_bytes:
                            html = _member(handle, f"{at}/page.html", folder / archive.HTML_FILE, True)
                    shown_versions.append({
                        "created_at": _iso(version.created_at), "reason": version.reason, "kind": version.kind,
                        "title": version.title, "final_url": version.final_url, "via_browser": version.via_browser,
                        "text": text_name, "shot": shot, "shot_width": version.shot_width,
                        "shot_height": version.shot_height, "shot_cut": version.shot_cut, "boxes": boxes,
                        "file": copy, "file_type": version.file_type if copy else "", "pdf": pdf, "html": html,
                        "areas": version.areas, "upload_name": version.upload_name,
                        # MARK-26 AC-9: the highlights of the version, at their places in its reading view.
                        "highlights": [{"start": mark.start, "end": mark.end, "quote": mark.quote,
                                        "color": mark.color, "note": mark.note,
                                        "by": people.get(mark.by_id, "") if mark.by_id is not None else "",
                                        "created_at": _iso(mark.created_at)}
                                       for mark in marks.get(entry.id, []) if mark.version_id == version.id]})
                manifest["entries"].append({
                    "list": keys[row.id], "url": entry.url, "title": entry.own_title, "page_title": entry.page_title,
                    "description": entry.description, "note": entry.note, "tags": tags[entry.id],
                    # MARK-35 AC-9: the entry's mark, "" for none.
                    "color": entry.color, "symbol": entry.symbol,
                    "created_at": _iso(entry.created_at),
                    "watchers": None if entry.follows_default else watchers[entry.id],
                    "price": entry.price, "price_text": entry.price_text, "dead": entry.dead, "preview": preview,
                    "preview_own": bool(preview) and entry.preview_own,
                    # MARK-28 AC-9: the place in the list's own order, counted from 0.
                    "position": places.setdefault(row.id, 0),
                    "versions": shown_versions})
                places[row.id] += 1
    # MARK-30 AC-10: the account's feed subscriptions, each with the key of its list where that list came along.
    from . import feeds  # here: feeds reaches entries and the scheduler

    manifest["feeds"] = feeds.exported(db, plan.account.id, keys)
    handle.writestr(transfer.MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED)
    return count


ENDINGS = {HTML: "html", ZIP: "zip", CSV: "csv"}


def _file_name(job: ExportJob, account: Account) -> str:
    day = clock.now().astimezone(changes.zone_of(account)).date().isoformat()
    return f"nexmark-export-{day}-{job.id}.{ENDINGS[job.format]}"


def make(job_id: int) -> None:
    """Writes one waiting export (the worker's step)."""
    with SessionLocal() as db:
        job = db.get(ExportJob, job_id)
        if job is None or job.state != WAITING:
            return
        account = db.get(Account, job.account_id)
        if account is None or account.deleted_at is not None:
            job.state, job.error = FAILED, "failed"
            db.commit()
            return
        job.state, job.started_at = RUNNING, utcnow()
        db.commit()
        began = time.monotonic()
        folder = transfer.folder(KIND, job.id)
        name = _file_name(job, account)
        part = folder / f"{name}.part"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            plan = _plan(db, job, account)
            if job.format == ZIP:
                with zipfile.ZipFile(part, "w", allowZip64=True) as handle:
                    count = _write_zip(db, job, plan, handle)
            else:
                with part.open("w", encoding="utf-8", newline="") as out:
                    count = _write_html(db, plan, out) if job.format == HTML else _write_csv(db, plan, out)
                    out.flush()
                    os.fsync(out.fileno())
            os.replace(part, folder / name)
        except OSError as problem:
            part.unlink(missing_ok=True)
            db.rollback()
            job = db.get(ExportJob, job_id)
            job.state = FAILED
            job.error = "no_space" if getattr(problem, "errno", None) == 28 else "failed"
            job.finished_at = utcnow()
            db.commit()
            logger.warning("An export failed id=%s reason=%s", job_id, job.error)
            return
        job.state, job.file_name, job.entries, job.left_out = DONE, name, count, plan.left_out
        job.size = (folder / name).stat().st_size
        job.finished_at = utcnow()
        job.expires_at = job.finished_at + timedelta(days=READY_DAYS)
        db.commit()
        if job.size >= LARGE_BYTES or time.monotonic() - began >= SLOW_SECONDS:
            job.mailed = _mail(db, job, account)
            db.commit()


def _until(job: ExportJob, account: Account, language: str) -> str:
    day = job.expires_at.astimezone(changes.zone_of(account)) if job.expires_at else clock.now()
    return f"{day.day:02d}.{day.month:02d}.{day.year}" if language == "de" else day.strftime("%b %-d, %Y")


def _mail(db: Session, job: ExportJob, account: Account) -> bool:
    """AC-8: "Export fertig" with the link to "Fertige Exporte" and the day it can be fetched until; no file."""
    store = PostStore(db)
    if not store.mail_settings().host:
        return False
    to = nexpost.app_letters.recipient(store, account.id)
    if to is None:
        return False
    language = texts.language_of(to.language)
    said = texts.words(language)["export"]
    public = settings_service.public_url(db)
    try:
        letter = nexpost.app_letters.write(
            to, kind="export_done", subject=said["subject"], language=language,
            paragraphs=[texts.fill(said["text"], size=texts.size(job.size, language)),
                        texts.fill(said["until"], until=_until(job, account, language))],
            link=f"{public}/settings/import-export?tab=export" if public else "",
            action=said["action"] if public else "", footer=said["footer"], key=f"export:{job.id}")
    except (nexpost.MailError, ValueError) as problem:
        logger.warning("Export mail not queued reason=%s", type(problem).__name__)
        return False
    nexpost.outbox.queue(store, letter)
    return True


# --- The worker, the start, the end ---------------------------------------------------------------------------------


def work() -> bool:
    with SessionLocal() as db:
        waiting = db.scalar(select(ExportJob.id).where(ExportJob.state == WAITING).order_by(ExportJob.id).limit(1))
    if waiting is None:
        return False
    make(waiting)
    return True


def at_start() -> None:
    """EC-6: an export that was being written when the server stopped failed; its half file goes."""
    with SessionLocal() as db:
        for job in db.scalars(select(ExportJob).where(ExportJob.state == RUNNING)):
            job.state, job.error, job.finished_at = FAILED, "interrupted", utcnow()
            transfer.remove(KIND, job.id)
        db.commit()


def expire(db: Session, now: datetime | None = None) -> int:
    """AC-7: done exports older than seven days lose their file and say "abgelaufen"; old rows go."""
    now = now or clock.now()
    count = 0
    for job in db.scalars(select(ExportJob).where(ExportJob.state == DONE, ExportJob.expires_at <= now)):
        transfer.remove(KIND, job.id)
        job.state, job.file_name = EXPIRED, ""
        count += 1
    old = now - timedelta(days=ROWS_KEPT_DAYS)
    for job in db.scalars(select(ExportJob).where(ExportJob.state.in_((EXPIRED, FAILED)),
                                                  ExportJob.created_at <= old)):
        transfer.remove(KIND, job.id)
        db.delete(job)
    db.commit()
    return count


def _expire_job() -> None:
    with SessionLocal() as db:
        expire(db)


def _purged(db: Session, account_id: int) -> None:
    for job in db.scalars(select(ExportJob).where(ExportJob.account_id == account_id)):
        transfer.remove(KIND, job.id)


transfer_worker.STEPS.append(work)
transfer_worker.AT_START.append(at_start)
cleanup.register("exports-expire", _expire_job, every=3600)
account_cleanup.on_purged(_purged)
