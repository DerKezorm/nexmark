"""The archive of an entry (MARK-4): versions with text and screenshot (or the file of a PDF or a picture), the
entry's own preview picture, how many versions stay, and the files under ``<data_dir>/archive``.

Files lie in ``archive/<entry id>/<folder>/`` (``shot.jpg``, ``boxes.json``, ``file.<ending>``, and the copies of
MARK-24 ``page.pdf`` and ``page.html``, which count and go like the screenshot) and
``archive/<entry id>/preview.jpg``; the names keep to the rules of the backup (``backup_hooks.ARCHIVE_NAME``). A version
is written into a folder of its own first and gets its row after (``write``): stopped halfway (a restart, EC-9; a full
disk, EC-8) there is no version, and ``sweep`` removes the folder at the next start.

How many versions stay (AC-5, AC-6, EC-6): the entry's ``keep`` or else its list's ``keep_default`` (``all``, ``50``,
``10``), and the server's limit (MARK-18) when it is smaller. The first version always stays and counts.

Hooks:
- ``ON_VERSION``: a version was made (MARK-7 history, MARK-9 search).
"""

from __future__ import annotations

import errno
import json
import logging
import os
import secrets
import shutil
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .. import clock
from ..config import get_settings
from ..db import MIGRATIONS, SessionLocal
from ..models import utcnow
from ..models_archive import CHANGE, COPY, FIRST, MANUAL, PAGE, UPLOAD, Version
from ..models_entries import Entry
from ..models_lists import BookmarkList
from ..models_reading import Highlight
from . import check_keep, cleanup, entries
from .fetcher import Page

logger = logging.getLogger("nexmark.archive")

KEEPS = ("all", "50", "10")
SHOT = "shot.jpg"
BOXES = "boxes.json"
PREVIEW = "preview.jpg"
#: MARK-24: the page as a PDF and as one HTML file.
PDF_FILE = "page.pdf"
HTML_FILE = "page.html"

ON_VERSION: list[Callable[[Session, Entry, Version], None]] = []


class Full(Exception):
    """The data folder is full: no version now (EC-8)."""


def root() -> Path:
    return get_settings().archive_dir


def entry_dir(entry_id: int) -> Path:
    return root() / str(int(entry_id))


def version_dir(version: Version) -> Path:
    return entry_dir(version.entry_id) / version.folder


# --- How many stay (AC-5, AC-6, EC-6) --------------------------------------------------------------------------------


def _count(keep: str | None) -> int | None:
    return int(keep) if keep and keep.isdigit() else None


def _smaller(*limits: int | None) -> int | None:
    found = [limit for limit in limits if limit is not None]
    return min(found) if found else None


def keep_of(entry: Entry, list_row: BookmarkList | None) -> str:
    """The entry's choice, or its list's."""
    return entry.keep or (list_row.keep_default if list_row is not None else "all") or "all"


def limit_of(db: Session, entry: Entry, list_row: BookmarkList | None, keep: str | None = None) -> int | None:
    """How many versions the entry keeps: its choice (or its list's) and the server's limit, the smaller one."""
    return _smaller(_count(keep if keep is not None else keep_of(entry, list_row)),
                    check_keep.current(db).keep_versions_count)


def _marked() -> Any:
    """The versions with highlights (MARK-26 EC-4): they keep their text and are never taken whole."""
    return select(Highlight.version_id).distinct()


def _surplus(db: Session, entry_id: int, limit: int | None) -> list[Version]:
    """The versions beyond ``limit``, oldest first, never the first one and never one with highlights."""
    if limit is None:
        return []
    found = list(db.scalars(select(Version).where(Version.entry_id == entry_id).order_by(Version.created_at,
                                                                                            Version.id)))
    if len(found) <= max(limit, 1):
        return []
    # The first stays and counts: the newest ``limit - 1`` stay with it.
    surplus = found[1: len(found) - (max(limit, 1) - 1)]
    if not surplus:
        return []
    kept = set(db.scalars(select(Highlight.version_id).where(
        Highlight.version_id.in_([version.id for version in surplus]))))
    return [version for version in surplus if version.id not in kept]


def surplus_count(db: Session, entry: Entry, list_row: BookmarkList | None, keep: str | None) -> int:
    return len(_surplus(db, entry.id, limit_of(db, entry, list_row, keep)))


def list_surplus(db: Session, list_row: BookmarkList, keep: str) -> int:
    """What a list's new choice would delete in the entries following it."""
    total = 0
    for entry in db.scalars(select(Entry).where(Entry.list_id == list_row.id, Entry.keep.is_(None),
                                                Entry.deleted_at.is_(None))):
        total += len(_surplus(db, entry.id, limit_of(db, entry, list_row, keep)))
    return total


def _picture_size(version: Version) -> int:
    """What goes with the screenshot: the screenshot, the file, the PDF and the HTML copy (MARK-24 AC-6)."""
    return version.shot_bytes + version.file_bytes + version.pdf_bytes + version.html_bytes


def _drop(db: Session, version: Version) -> int:
    size = _picture_size(version)
    shutil.rmtree(version_dir(version), ignore_errors=True)
    db.delete(version)
    return size


def trim(db: Session, entry: Entry, list_row: BookmarkList | None = None) -> int:
    """Deletes the versions beyond the entry's limit (the oldest; the first stays). Answers how many."""
    if list_row is None:
        list_row = db.get(BookmarkList, entry.list_id)
    gone = _surplus(db, entry.id, limit_of(db, entry, list_row))
    for version in gone:
        _drop(db, version)
    if gone:
        db.flush()
        logger.info("Old versions deleted entry=%s count=%s", entry.id, len(gone))
    return len(gone)


def trim_list(db: Session, list_row: BookmarkList) -> None:
    for entry in db.scalars(select(Entry).where(Entry.list_id == list_row.id, Entry.keep.is_(None))):
        trim(db, entry, list_row)


# --- Ages and the server's limits (MARK-18) --------------------------------------------------------------------------


def _aged(db: Session, settings: check_keep.CheckKeep, now: datetime) -> tuple[list[Version], list[Version]]:
    """What the server's ages take (MARK-18 AC-11, AC-12, AC-14): versions whose screenshot (or file) is older than
    the server keeps screenshots, and versions older than it keeps texts. The first version of an entry is in neither;
    the newest is never taken whole (AC-14), and its screenshot stays while the page is dead and "keep dead pages" is
    on (AC-12)."""
    firsts = select(func.min(Version.id)).group_by(Version.entry_id)
    newest = select(func.max(Version.id)).group_by(Version.entry_id)
    base = select(Version).join(Entry, Entry.id == Version.entry_id).where(Version.id.not_in(firsts))
    shots: list[Version] = []
    texts: list[Version] = []
    if settings.keep_shot_days is not None:
        border = now - timedelta(days=settings.keep_shot_days)
        query = base.where(Version.created_at < border, Version.shot_dropped.is_(False))
        if settings.keep_dead:
            query = query.where(~(Entry.dead.is_(True) & Version.id.in_(newest)))
        shots = list(db.scalars(query))
    if settings.keep_text_days is not None:
        border = now - timedelta(days=settings.keep_text_days)
        texts = list(db.scalars(base.where(Version.created_at < border, Version.id.not_in(newest),
                                           Version.id.not_in(_marked()))))
    return shots, texts


def _over_server_limit(db: Session, limit: int | None) -> list[Version]:
    if limit is None:
        return []
    out: list[Version] = []
    for (entry_id,) in db.execute(select(Version.entry_id).group_by(Version.entry_id)
                                  .having(func.count(Version.id) > limit)):
        out.extend(_surplus(db, entry_id, limit))
    return out


def _whole_size(version: Version) -> int:
    return _picture_size(version) + len(version.text.encode())


def retention_impact(db: Session, old: check_keep.CheckKeep, new: check_keep.CheckKeep) -> tuple[int, int]:
    """What the server's new limits would delete (MARK-18 EC-1): versions and bytes. A version past the text age goes
    whole, with its screenshot (AC-14)."""
    gone = {version.id: version for version in _over_server_limit(db, new.keep_versions_count)}
    shots, texts = _aged(db, new, clock.now())
    for version in texts:
        gone.setdefault(version.id, version)
    size = sum(_whole_size(version) for version in gone.values())
    count = len(gone)
    for version in shots:
        if version.id not in gone:
            size += _picture_size(version)
            count += 1
    return count, size


def apply_ages(db: Session, settings: check_keep.CheckKeep | None = None) -> None:
    """Deletes what the server no longer keeps: versions over its limit and versions past the text age, each with its
    folder (screenshot, blocks, file), so the room comes free; then screenshots past their age."""
    settings = settings or check_keep.current(db)
    for version in _over_server_limit(db, settings.keep_versions_count):
        _drop(db, version)
    db.flush()
    shots, texts = _aged(db, settings, clock.now())
    gone = {version.id for version in texts}
    for version in texts:
        _drop(db, version)
    for version in shots:
        if version.id in gone:
            continue
        for name in (SHOT, version.file_name, PDF_FILE, HTML_FILE):
            if name:
                (version_dir(version) / name).unlink(missing_ok=True)
        version.shot_dropped = True
        version.shot_bytes = 0
        version.file_bytes = 0
        version.pdf_bytes = 0
        version.html_bytes = 0
    if gone:
        logger.info("Versions past the text age deleted count=%s", len(gone))
    db.commit()


def _ages_job() -> None:
    with SessionLocal() as db:
        apply_ages(db)


check_keep.RETENTION_IMPACT.append(retention_impact)
check_keep.RETENTION_APPLY.append(apply_ages)
cleanup.register("archive-ages", _ages_job, every=24 * 3600)


# --- Writing a version (AC-1, AC-4, AC-8, EC-8, EC-9) ----------------------------------------------------------------


def _new_folder() -> str:
    return clock.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4)


def _write(path: Path, data: bytes) -> None:
    with open(path, "wb") as handle:
        handle.write(data)
    os.chmod(path, 0o600)


def write(db: Session, entry: Entry, page: Page, reason: str, *, watcher_id: int | None = None,
          sentence: Any = None) -> Version:
    """A new version from a fetched page: files first, then the row (the caller commits). Raises ``Full`` when the
    data folder is full (EC-8); nothing half stays."""
    if check_keep.archiving_paused():
        raise Full
    folder = _new_folder()
    target = entry_dir(entry.id) / folder
    try:
        target.mkdir(parents=True, exist_ok=False)
        os.chmod(target, 0o700)
        shot_bytes = 0
        file_bytes = 0
        if page.shot:
            _write(target / SHOT, page.shot)
            shot_bytes = len(page.shot)
        if page.boxes is not None:
            _write(target / BOXES, json.dumps({"size": list(page.shot_size), "boxes": page.boxes},
                                              ensure_ascii=False).encode())
        file_name = ""
        if page.kind != PAGE and page.file:
            file_name = f"file.{page.file_ending or 'bin'}"
            _write(target / file_name, page.file)
            file_bytes = len(page.file)
        # MARK-24 AC-1, EC-4: the copies come only from the page browser, never for a file.
        copies = {"pdf": 0, "html": 0}
        if page.kind == PAGE:
            for name, data, file in (("pdf", page.pdf, PDF_FILE), ("html", page.html, HTML_FILE)):
                if data:
                    _write(target / file, data)
                    copies[name] = len(data)
    except OSError as problem:
        shutil.rmtree(target, ignore_errors=True)
        if problem.errno in (errno.ENOSPC, errno.EDQUOT):
            logger.error("The data folder is full, no new version entry=%s", entry.id)
            raise Full from None
        raise
    version = Version(entry_id=entry.id, created_at=utcnow(), reason=reason, kind=page.kind, folder=folder,
                      text=page.text, digest=page.digest(), title=page.title, final_url=page.final_url,
                      via_browser=page.via_browser, shot_bytes=shot_bytes, shot_cut=page.shot_cut,
                      shot_width=page.shot_size[0], shot_height=page.shot_size[1],
                      shot_missing="" if page.shot else (page.shot_missing or ("" if page.kind != PAGE else
                                                                                "browser_missing")),
                      file_name=file_name, file_type=page.content_type if file_name else "", file_bytes=file_bytes,
                      pdf_bytes=copies["pdf"], html_bytes=copies["html"],
                      pdf_missing=page.pdf_missing if page.kind == PAGE and not copies["pdf"] else "",
                      html_missing=page.html_missing if page.kind == PAGE and not copies["html"] else "",
                      watcher_id=watcher_id, sentence=sentence,
                      areas={key: value for key, value in (page.areas or {}).items() if value is not None} or None,
                      offers=page.facts.stored())
    db.add(version)
    db.flush()
    for hook in ON_VERSION:
        hook(db, entry, version)
    trim(db, entry)
    logger.info("Version saved entry=%s version=%s reason=%s", entry.id, version.id, reason)
    return version


def write_preview(entry: Entry, data: bytes | None) -> bool:
    """The entry's own preview picture (a small JPEG), from the page's picture or the top of the screenshot."""
    if not data:
        return False
    from . import browser

    small = browser.thumbnail(data)
    if small is None:
        return False
    folder = entry_dir(entry.id)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        partial = folder / (PREVIEW + ".part")
        _write(partial, small)
        os.replace(partial, folder / PREVIEW)
    except OSError:
        return False
    entry.preview_at = utcnow()
    return True


def latest(db: Session, entry_id: int) -> Version | None:
    return db.scalar(select(Version).where(Version.entry_id == entry_id)
                     .order_by(Version.created_at.desc(), Version.id.desc()).limit(1))


def latest_fetched(db: Session, entry_id: int) -> Version | None:
    """The newest version fetched from the address: a file uploaded as a version is never what the watchers judge
    (MARK-27 AC-5)."""
    return db.scalar(select(Version).where(Version.entry_id == entry_id, Version.reason != UPLOAD)
                     .order_by(Version.created_at.desc(), Version.id.desc()).limit(1))


def area_text(version: Version, selector: str) -> str | None:
    """The text of an area in a version: as watched then, else the block of that selector in ``boxes.json`` (an area
    chosen only now, MARK-5 AC-20); None when the version does not know it."""
    known = (version.areas or {}).get(selector)
    if isinstance(known, str):
        return known
    try:
        found = json.loads((version_dir(version) / BOXES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for box in found.get("boxes") or []:
        if isinstance(box, list) and len(box) >= 6 and box[4] == selector:
            return str(box[5])
    return None


def count(db: Session, entry_id: int) -> int:
    return int(db.scalar(select(func.count()).where(Version.entry_id == entry_id)) or 0)


# --- Showing ---------------------------------------------------------------------------------------------------------


def shown(version: Version) -> dict[str, Any]:
    return {
        "id": version.id,
        "created_at": version.created_at.isoformat(),
        "reason": version.reason,
        "kind": version.kind,
        "title": version.title,
        "final_url": version.final_url,
        "via_browser": version.via_browser,
        "shot": bool(version.shot_bytes) and not version.shot_dropped,
        "shot_cut": version.shot_cut,
        "shot_width": version.shot_width,
        "shot_height": version.shot_height,
        "shot_missing": version.shot_missing,
        "file": bool(version.file_bytes) and not version.shot_dropped,
        "file_type": version.file_type,
        "file_bytes": version.file_bytes,
        "pdf_bytes": 0 if version.shot_dropped else version.pdf_bytes,
        "html_bytes": 0 if version.shot_dropped else version.html_bytes,
        "pdf_missing": version.pdf_missing,
        "html_missing": version.html_missing,
        "text_length": len(version.text),
        "text_dropped": version.text_dropped,
        "shot_dropped": version.shot_dropped,
        "watcher_id": version.watcher_id,
        "sentence": version.sentence,
        "upload_name": version.upload_name,
    }


def listing(db: Session, entry: Entry, list_row: BookmarkList, limit: int | None) -> dict[str, Any]:
    query = select(Version).where(Version.entry_id == entry.id).order_by(Version.created_at.desc(),
                                                                         Version.id.desc())
    if limit is not None:
        query = query.limit(limit)
    found = list(db.scalars(query))
    return {
        "versions": [shown(version) for version in found],
        "total": count(db, entry.id),
        "keep": entry.keep,
        "keep_list": list_row.keep_default,
        "keep_server": check_keep.current(db).keep_versions,
    }


def row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """The archive's fields of every entry (for ``entries.rows``)."""
    del account_id
    ids = [entry.id for entry in found]
    counts = dict(db.execute(select(Version.entry_id, func.count(Version.id)).where(Version.entry_id.in_(ids))
                             .group_by(Version.entry_id)).all())
    browser_off = not check_keep.current(db).page_browser if found else False
    out: dict[int, dict[str, Any]] = {}
    for entry in found:
        out[entry.id] = {
            "archive_state": entry.archive_state,
            "archive_error": entry.archive_error,
            "running": entry.running_since is not None,
            "running_browser": entry.running_since is not None and entry.running_browser,
            "running_since": entry.running_since.isoformat() if entry.running_since else None,
            "preview": f"/api/entries/{entry.id}/preview?v={int(entry.preview_at.timestamp())}"
            if entry.preview_at else None,
            "load_mode": entry.load_mode,
            "always_browser": entry.always_browser,
            # The operator switched the page browser off: "always in the browser" loads simply (MARK-18 EC-11).
            "browser_off": browser_off,
            "keep": entry.keep,
            "versions": int(counts.get(entry.id, 0)),
        }
    return out


entries.ROW_EXTRA.append(row_extra)


# --- Copies and the end of an entry ----------------------------------------------------------------------------------


def _copied_version(db: Session, made: Entry, version: Version, reason: str) -> bool:
    folder = _new_folder()
    try:
        shutil.copytree(version_dir(version), entry_dir(made.id) / folder)
    except OSError:
        logger.warning("A version could not be copied entry=%s version=%s", version.entry_id, version.id)
        return False
    db.add(Version(entry_id=made.id, created_at=utcnow() if reason == COPY else version.created_at, reason=reason,
                   kind=version.kind, folder=folder, text=version.text, digest=version.digest, title=version.title,
                   final_url=version.final_url, via_browser=version.via_browser, shot_bytes=version.shot_bytes,
                   shot_cut=version.shot_cut, shot_width=version.shot_width, shot_height=version.shot_height,
                   shot_missing=version.shot_missing, file_name=version.file_name, file_type=version.file_type,
                   file_bytes=version.file_bytes, pdf_bytes=version.pdf_bytes, html_bytes=version.html_bytes,
                   pdf_missing=version.pdf_missing, html_missing=version.html_missing,
                   shot_dropped=version.shot_dropped, text_dropped=version.text_dropped,
                   upload_name=version.upload_name))
    return True


def _on_copy(db: Session, source: Entry, made: Entry) -> None:
    """A copy starts its archive with the newest version of the original (MARK-3 AC-14) and its preview; an entry
    without an address takes every version, its files and its own preview along (MARK-27 EC-6)."""
    newest = latest(db, source.id)
    made.load_mode = source.load_mode
    made.always_browser = source.always_browser
    if source.preview_at is not None:
        try:
            entry_dir(made.id).mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry_dir(source.id) / PREVIEW, entry_dir(made.id) / PREVIEW)
            made.preview_at = source.preview_at
            made.preview_own = source.preview_own
            if (entry_dir(source.id) / "preview-page.jpg").is_file():
                shutil.copy2(entry_dir(source.id) / "preview-page.jpg", entry_dir(made.id) / "preview-page.jpg")
        except OSError:
            pass
    if not source.url:
        made.host = source.host
        made.archive_state = "ok"
        made.archive_due_at = None
        for version in db.scalars(select(Version).where(Version.entry_id == source.id)
                                  .order_by(Version.created_at, Version.id)):
            _copied_version(db, made, version, version.reason)
        db.flush()
        return
    if newest is None:
        if made.fetch_state == "local":
            made.archive_state = "local"
        else:
            made.archive_due_at = utcnow()
        return
    if not _copied_version(db, made, newest, COPY):
        return
    made.archive_state = "ok"
    made.archive_due_at = None
    db.flush()


def _before_purge(db: Session, ids: list[int]) -> None:
    if not ids:
        return
    db.execute(delete(Version).where(Version.entry_id.in_(ids)))
    for entry_id in ids:
        shutil.rmtree(entry_dir(entry_id), ignore_errors=True)


entries.ON_COPY.append(_on_copy)
entries.BEFORE_PURGE.append(_before_purge)


def _first_versions_for_older_entries(connection: Any) -> None:
    """Entries saved before the archive existed get their first version at the next round (home-network ones stay
    bookmarks, AC-12)."""
    connection.execute(text("UPDATE entries SET archive_state = 'local' WHERE fetch_state = 'local'"))
    connection.execute(text("UPDATE entries SET archive_due_at = :now WHERE fetch_state != 'local' "
                            "AND deleted_at IS NULL"),
                       {"now": utcnow().astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")})


MIGRATIONS["entries.archive_due_at"] = _first_versions_for_older_entries


def sweep() -> int:
    """At the start: folders without their version (a fetch stopped halfway, EC-9) and leftovers go; no entry is
    marked running any more. Answers how many folders went."""
    gone = 0
    with SessionLocal() as db:
        db.execute(Entry.__table__.update().where(Entry.running_since.is_not(None))
                   .values(running_since=None, running_browser=False))
        db.commit()
        base = root()
        if not base.exists():
            return 0
        known: dict[int, set[str]] = {}
        for entry_id, folder in db.execute(select(Version.entry_id, Version.folder)):
            known.setdefault(entry_id, set()).add(folder)
        alive = set(db.scalars(select(Entry.id)))
    for child in base.iterdir():
        if not child.is_dir() or not child.name.isdigit():
            continue
        entry_id = int(child.name)
        if entry_id not in alive:
            shutil.rmtree(child, ignore_errors=True)
            gone += 1
            continue
        for inner in child.iterdir():
            if inner.is_dir() and inner.name not in known.get(entry_id, set()):
                shutil.rmtree(inner, ignore_errors=True)
                gone += 1
            elif inner.is_file() and inner.name.endswith(".part"):
                inner.unlink(missing_ok=True)
    if gone:
        logger.info("Unfinished archive folders removed count=%s", gone)
    return gone


__all__ = ["CHANGE", "FIRST", "KEEPS", "MANUAL", "Full", "keep_of", "latest", "limit_of", "listing", "sweep", "trim",
           "write"]
