"""The import (MARK-15): a file or a Linkwarden server becomes lists and entries of the account, worked off in the
background (``transfer_worker``).

1. ``reading``: the worker reads the source (``import_sources``, ``linkwarden``) into ``items.json`` and a summary.
   A source that is no bookmark file, Linkwarden export or nexmark ZIP fails with its code (EC-1, EC-5 of MARK-16),
   one without a link that can be taken fails with ``empty`` (EC-6); nothing is made.
2. ``read``: the page shows the summary; ``start`` takes the plan (target of each collection, what comes along, the
   watchers), makes the new lists and turns ``running`` (once: a second click changes nothing, EC-10).
3. ``running``: pieces of ``PIECE`` items, each in one transaction together with ``done``, so a restart goes on where
   it stood and makes nothing twice (EC-9). An address already in the target list is never made again (MARK-3); one
   in another own list is skipped when "Schon gespeicherte Links überspringen" is on (EC-2). Entries keep the date of
   the source (EC-15) and wait for the polite archive fetch of MARK-4 (AC-4): the quick fetch without the gap per
   website waits a day.
4. ``done``: the result with the reasons (AC-3); the files go, the row stays until the page dismisses it.

Pocket, Wallabag and Omnivore (MARK-23) run the same way. Their rows are the states "Ungelesen" (to the inbox by
default) and "Archiviert"; a saved text becomes the entry's first version without a screenshot ("Gespeicherten Text
übernehmen", ``text``), and the archive still fetches its own version with a screenshot (AC-6); Wallabag's starred
articles are pinned for the account ("Favoriten anheften", ``pins``, MARK-21).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import utcnow
from ..models_entries import Entry
from ..models_home import EntryPin
from ..models_lists import DEPTH_MOST, BookmarkList
from ..models_transfer import (
    BOOKMARKS,
    DONE,
    FAILED,
    LINKWARDEN,
    LINKWARDEN_SERVER,
    NEXMARK,
    OMNIVORE,
    POCKET,
    READ,
    READING,
    RUNNING,
    WALLABAG,
    ImportJob,
)
from ..models_watch import WatchEvent
from ..security import decrypt_secret, encrypt_secret
from . import (
    account_cleanup,
    archive,
    browser,
    cleanup,
    entries,
    fetcher,
    highlights,
    import_sources,
    linkwarden,
    lists,
    scheduler,
    transfer,
    transfer_worker,
    uploads,
    urls,
    watch_spec,
    watchers,
)
from .folding import fold

logger = logging.getLogger("nexmark.transfer")

KIND = "imports"
SOURCE_FILE = "source"
ITEMS_FILE = "items.json"
ACTIVE = (READING, READ, RUNNING)
#: Sources that come as a ZIP: their limit is the ZIP's (MARK-23 EC-7).
ZIPS = (NEXMARK, OMNIVORE)
#: Sources with a saved text per article (MARK-23 AC-5).
WITH_TEXT = (WALLABAG, OMNIVORE)
#: Items per transaction; with copies or versions fewer, so a piece stays short for the other writers.
PIECE = 100
PIECE_WITH_FILES = 10
#: The quick fetch of MARK-3 has no gap per website: imported entries leave it to the archive's fetch (AC-4).
QUICK_FETCH_WAIT = timedelta(days=1)
#: How many examples the result names per reason (AC-3).
EXAMPLES = 5
REASONS = ("known", "in_list", "not_web", "invalid", "not_chosen")
WATCHER_CHOICES = ("list", "none", "any_daily", "file")
SECRET_CONTEXT = "import-linkwarden"


# --- Rows and views -------------------------------------------------------------------------------------------------


def latest(db: Session, account_id: int) -> ImportJob | None:
    return db.scalar(select(ImportJob).where(ImportJob.account_id == account_id)
                     .order_by(ImportJob.id.desc()).limit(1))


def own_lists(db: Session, account_id: int) -> list[BookmarkList]:
    return list(db.scalars(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                      BookmarkList.deleted_at.is_(None))
                           .order_by(BookmarkList.inbox.desc(), BookmarkList.name, BookmarkList.id)))


def _suggest(collection: dict[str, Any], own: list[BookmarkList]) -> dict[str, Any]:
    """AC-6: an own list of the same name, else a new one with the collection's name; links without a collection and
    a file's inbox go to the inbox."""
    if collection.get("label") == import_sources.UNREAD:
        inbox = next((row for row in own if row.inbox), None)
        return {"list": inbox.id} if inbox is not None else {"new": ""}
    if collection.get("label"):
        return {"new": ""}  # the page names it in its language ("Archiviert")
    if collection.get("inbox") or collection["key"] == "":
        inbox = next((row for row in own if row.inbox), None)
        return {"list": inbox.id} if inbox is not None else {"new": ""}
    name = fold(collection["name"])
    same = next((row for row in own if not row.inbox and fold(row.name) == name), None)
    return {"list": same.id} if same is not None else {"new": collection["name"]}


def view(db: Session, job: ImportJob) -> dict[str, Any]:
    own = own_lists(db, job.account_id)
    summary = dict(job.summary or {})
    if job.state == READ:
        summary["suggest"] = {each["key"]: _suggest(each, own) for each in summary.get("collections", [])}
    return {
        "id": job.id, "source": job.source, "file_name": job.file_name, "state": job.state, "error": job.error,
        "summary": summary, "plan": job.plan, "total": job.total, "done": job.done, "result": job.result,
        "created_at": job.created_at.isoformat(), "finished_at": job.finished_at.isoformat() if job.finished_at
        else None,
        "lists": [{"id": row.id, "name": row.name, "inbox": row.inbox,
                   "path": [above.name for above in lists.chain(db, row)]}
                  for row in lists.tree_order(db, job.account_id, own)],
    }


def limits() -> dict[str, int]:
    return {"file_mb": import_sources.FILE_MOST // (1024 * 1024),
            "zip_mb": import_sources.MANIFEST_MOST // (1024 * 1024) * 40}


def zip_most() -> int:
    return limits()["zip_mb"] * 1024 * 1024


def _refuse_running(db: Session, account_id: int) -> None:
    """One import at a time; one that was read but not started gives way to the new file ("Andere Datei")."""
    for job in db.scalars(select(ImportJob).where(ImportJob.account_id == account_id)):
        if job.state == RUNNING:
            raise error("import_running", "An import is running.", 409)
        _drop(db, job)
    db.flush()


def _drop(db: Session, job: ImportJob) -> None:
    transfer.remove(KIND, job.id)
    _forget_items(job.id)
    db.delete(job)


# --- Making a job ---------------------------------------------------------------------------------------------------


def begin_upload(db: Session, account_id: int, source: str, name: str) -> tuple[ImportJob, Path]:
    if source not in (BOOKMARKS, LINKWARDEN, NEXMARK, POCKET, WALLABAG, OMNIVORE):
        raise error("invalid_input", "The input is not valid.", 422, fields=["source"])
    _refuse_running(db, account_id)
    job = ImportJob(account_id=account_id, source=source, file_name=transfer.one_line(name, 255), state=READING)
    db.add(job)
    db.commit()
    folder = transfer.folder(KIND, job.id)
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    return job, folder / SOURCE_FILE


def abandon(job_id: int) -> None:
    """An upload that did not arrive whole: nothing of it stays."""
    with SessionLocal() as db:
        job = db.get(ImportJob, job_id)
        if job is not None:
            _drop(db, job)
            db.commit()


def begin_server(db: Session, account_id: int, address: Any, key: Any) -> ImportJob:
    """AC-10: the server's address and key; the key stays sealed in the row only while the import lasts."""
    try:
        base = linkwarden.clean_address(address)
    except import_sources.SourceError:
        raise error("invalid_input", "The input is not valid.", 422, fields=["url"]) from None
    secret = str(key or "").strip()
    if not secret or len(secret) > 4096:
        raise error("invalid_input", "The input is not valid.", 422, fields=["key"])
    _refuse_running(db, account_id)
    job = ImportJob(account_id=account_id, source=LINKWARDEN_SERVER, file_name=base, state=READING,
                    server_url=base)
    db.add(job)
    db.flush()
    job.server_key = encrypt_secret(secret, f"{SECRET_CONTEXT}:{job.id}")
    db.commit()
    return job


def dismiss(db: Session, job: ImportJob) -> None:
    """"Abbrechen" before the start takes nothing over (AC-9); after the end the result goes. A running import is not
    stopped halfway."""
    if job.state == RUNNING:
        raise error("import_running", "An import is running.", 409)
    _drop(db, job)
    db.commit()


# --- Reading --------------------------------------------------------------------------------------------------------


_items_lock = threading.Lock()
_items_cache: dict[int, list[dict[str, Any]]] = {}


def _forget_items(job_id: int) -> None:
    with _items_lock:
        _items_cache.pop(job_id, None)


def _items(job_id: int) -> list[dict[str, Any]]:
    with _items_lock:
        found = _items_cache.get(job_id)
    if found is None:
        found = json.loads((transfer.folder(KIND, job_id) / ITEMS_FILE).read_text("utf-8"))
        with _items_lock:
            _items_cache.clear()
            _items_cache[job_id] = found
    return found


def _known_keys(db: Session, account_id: int) -> set[str]:
    return set(db.scalars(select(Entry.url_key).join(BookmarkList, BookmarkList.id == Entry.list_id)
                          .where(BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None),
                                 Entry.deleted_at.is_(None), Entry.url_key != "")))


def _fail(db: Session, job: ImportJob, code: str) -> None:
    job.state = FAILED
    job.error = code
    job.server_key = ""
    job.finished_at = utcnow()
    transfer.remove(KIND, job.id)
    _forget_items(job.id)
    db.commit()
    logger.info("Import failed id=%s reason=%s", job.id, code)


def read(job_id: int) -> None:
    with SessionLocal() as db:
        job = db.get(ImportJob, job_id)
        if job is None or job.state != READING:
            return
        source, account_id = job.source, job.account_id
        base, sealed = job.server_url, job.server_key
    folder = transfer.folder(KIND, job_id)
    try:
        if source == LINKWARDEN_SERVER:
            try:
                key = decrypt_secret(sealed, f"{SECRET_CONTEXT}:{job_id}")
            except Exception:  # noqa: BLE001 (the server's key changed since: read anew)
                raise import_sources.SourceError("lw_key") from None
            with SessionLocal() as db:
                found = linkwarden.read(db, base, key)
        else:
            path = folder / SOURCE_FILE
            if source not in ZIPS and path.stat().st_size > import_sources.FILE_MOST:
                raise import_sources.SourceError("too_large")
            found = import_sources.read_file(source, path)
    except import_sources.SourceError as problem:
        with SessionLocal() as db:
            job = db.get(ImportJob, job_id)
            if job is not None:
                _fail(db, job, problem.code)
        return
    except Exception:  # a file the readers did not foresee: refused, never left "reading"
        logger.exception("Reading an import failed id=%s", job_id)
        with SessionLocal() as db:
            job = db.get(ImportJob, job_id)
            if job is not None:
                _fail(db, job, "unreadable")
        return
    with SessionLocal() as db:
        lists.ensure_inbox(db, account_id)
        known = _known_keys(db, account_id)
        counts: dict[str, list[int]] = {each["key"]: [0, 0] for each in found.collections}
        tags: set[str] = set()
        notes = 0
        totals = {"links": 0, "known": 0, "not_web": 0, "invalid": 0}
        for each in found.items:
            if each["r"] is not None:
                totals[each["r"]] += 1
                continue
            # MARK-27 AC-9: an entry without an address (a file) has no key and is never "known".
            each["k"] = urls.key(urls.clean(each["u"])) if each["u"] else ""
            each["known"] = bool(each["k"]) and each["k"] in known
            totals["links"] += 1
            totals["known"] += each["known"]
            row = counts.setdefault(each["c"], [0, 0])
            row[0] += 1
            row[1] += each["known"]
            tags.update(fold(tag) for tag in each["g"])
            notes += bool(each["n"])
        summary = {**totals, "tags": len(tags), "notes": notes, **found.extra,
                   "collections": [{**each, "count": counts[each["key"]][0], "known": counts[each["key"]][1]}
                                   for each in found.collections]}
        job = db.get(ImportJob, job_id)
        if job is None:
            return
        job.summary = summary
        if totals["links"] == 0:
            _fail(db, job, "empty")
            return
        folder.mkdir(parents=True, exist_ok=True)
        partial = folder / (ITEMS_FILE + ".part")
        partial.write_text(json.dumps(found.items, ensure_ascii=False), "utf-8")
        os.replace(partial, folder / ITEMS_FILE)
        job.total = len(found.items)
        job.done = 0
        job.state = READ
        db.commit()
        logger.info("Import read id=%s links=%s collections=%s", job_id, totals["links"], len(found.collections))


# --- Starting -------------------------------------------------------------------------------------------------------


def start(db: Session, job: ImportJob, raw: dict[str, Any]) -> None:
    """The plan of the page (AC-6 to AC-9): ``targets`` (each collection's key → ``{"list": id}``, ``{"new": name}``
    or ``{"skip": true}``), ``tags``, ``notes``, ``skip_known``, ``archive``, ``watchers``; MARK-23 ``text`` and
    ``pins``."""
    if job.state != READ:
        return  # a second click (EC-10)
    summary = job.summary or {}
    collections = {each["key"]: each for each in summary.get("collections", [])}
    targets_in = raw.get("targets") if isinstance(raw.get("targets"), dict) else {}
    own = {row.id: row for row in own_lists(db, job.account_id)}
    watchers_choice = raw.get("watchers", "file" if job.source == NEXMARK else "list")
    if watchers_choice not in WATCHER_CHOICES or (watchers_choice == "file" and job.source != NEXMARK):
        raise error("invalid_input", "The input is not valid.", 422, fields=["watchers"])
    targets: dict[str, int | None] = {}
    made: list[tuple[str, BookmarkList]] = []
    used: set[int] = set()
    for key, collection in collections.items():
        target = targets_in.get(key)
        if not isinstance(target, dict):
            raise error("invalid_input", "The input is not valid.", 422, fields=["targets"])
        if target.get("skip"):
            targets[key] = None
        elif "list" in target:
            row = own.get(target["list"]) if isinstance(target["list"], int) else None
            if row is None:
                raise error("not_found", "Not found.", 404)
            targets[key] = row.id
            used.add(row.id)
        elif "new" in target:
            name = lists.clean_name(target["new"])
            row = BookmarkList(owner_id=job.account_id, name=name,
                               # A ZIP from before T9 carries the old keys; they still read (MARK-2 EC-15).
                               color=lists.taken_color(collection.get("color")),
                               symbol=lists.taken_symbol(collection.get("symbol")),
                               # MARK-33 AC-13, EC-6: a view nexmark does not know opens as rows.
                               default_view=lists.taken_view(collection.get("default_view")),
                               watch_defaults=_defaults_of(db, collection.get("watch_defaults")))
            made.append((key, row))
        else:
            raise error("invalid_input", "The input is not valid.", 422, fields=["targets"])
    lists.ensure_inbox(db, job.account_id)
    _hang_new(db, collections, targets, own, made)
    for key, row in made:
        db.add(row)
        db.flush()
        targets[key] = row.id
    job.plan = {"tags": bool(raw.get("tags", True)), "notes": bool(raw.get("notes", True)),
                "skip_known": bool(raw.get("skip_known", True)),
                "archive": bool(raw.get("archive")) and job.source == LINKWARDEN_SERVER,
                "text": bool(raw.get("text", True)) and job.source in WITH_TEXT,
                "pins": bool(raw.get("pins", True)) and job.source == WALLABAG,
                "watchers": watchers_choice}
    job.targets = targets
    restored = 0
    if job.source == NEXMARK and isinstance(summary.get("feeds"), list):
        from . import feeds  # here: feeds reaches entries

        # MARK-30 AC-10: the subscriptions of the ZIP come back paused, into the lists their lists went to.
        restored = feeds.restore(db, job.account_id, summary["feeds"], targets)
    job.result = {"lists_new": len(made), "lists_used": len(used), "entries": 0, "feeds": restored,
                  "skipped": dict.fromkeys(REASONS, 0), "examples": {reason: [] for reason in REASONS}}
    job.state = RUNNING
    job.started_at = utcnow()
    db.commit()
    logger.info("Import started id=%s new_lists=%s", job.id, len(made))


def _hang_new(db: Session, collections: dict[str, dict[str, Any]], targets: dict[str, int | None],
              own: dict[int, BookmarkList], made: list[tuple[str, BookmarkList]]) -> None:
    """The new lists of an import as a tree (MARK-22 AC-9): each below the list its collection's nearest assigned
    collection above goes to (new or an own list; not the inbox), else on top. A list that would lie deeper than five
    levels lies on the fifth with the rest of the path in its name, "C / D" (EC-9). ``made`` comes parents first (the
    collections are a tree)."""
    new_of = dict(made)
    depth: dict[int, int] = {}  # id() of a new row, or an own list's id → its level
    parent_of: dict[int, BookmarkList | None] = {}  # id() of a new row → the row it hangs below

    def level(row: BookmarkList) -> int:
        if id(row) in depth:
            return depth[id(row)]
        found = len(lists.chain(db, row)) + 1
        depth[id(row)] = found
        return found

    def above(row: BookmarkList) -> BookmarkList | None:
        if id(row) in parent_of:
            return parent_of[id(row)]
        if row.parent_id is None:
            return None
        found = own.get(row.parent_id)
        return found if found is not None and not found.inbox else None

    for key, row in made:
        target: BookmarkList | None = None
        current = collections[key].get("parent")
        seen: set[str] = set()
        while isinstance(current, str) and current in collections and current not in seen:
            seen.add(current)
            if current in new_of:
                target = new_of[current]
                break
            assigned = targets.get(current)
            if assigned is not None:
                target = own.get(assigned)
                break
            current = collections[current].get("parent")
        if target is not None and target.inbox:
            target = None
        if target is not None and level(target) >= DEPTH_MOST:
            row.name = lists.clean_name(f"{target.name} / {row.name}")
            target = above(target)
        parent_of[id(row)] = target
        depth[id(row)] = level(target) + 1 if target is not None else 1
    # The parents' ids exist only once they are written; ``made`` comes parents first.
    for _key, row in made:
        target = parent_of[id(row)]
        if target is not None and target.id is None:
            db.add(target)
            db.flush()
        row.parent_id = target.id if target is not None else None


def _defaults_of(db: Session, raw: Any) -> list[dict[str, Any]]:
    """A list's watcher defaults from a ZIP; one this server does not allow is left out."""
    found = []
    for spec in raw if isinstance(raw, list) else []:
        try:
            found.append(watch_spec.clean(db, _allowed_beat(db, spec)))
        except watch_spec.SpecError:
            continue
    return found


def _allowed_beat(db: Session, spec: Any) -> Any:
    if isinstance(spec, dict) and spec.get("every") in watch_spec.EVERY:
        return {**spec, "every": watch_spec.effective_every(db, spec["every"])}
    return spec


# --- Running --------------------------------------------------------------------------------------------------------


@dataclass
class _Copy:
    shot: bytes | None
    size: tuple[int, int]
    text: str


def piece(job_id: int) -> None:
    with SessionLocal() as db:
        job = db.get(ImportJob, job_id)
        if job is None or job.state != RUNNING:
            return
        plan, done, total, source = dict(job.plan or {}), job.done, job.total, job.source
        base, sealed = job.server_url, job.server_key
    try:
        items = _items(job_id)
    except (OSError, ValueError):
        logger.exception("The items of an import are gone id=%s", job_id)
        with SessionLocal() as db:
            job = db.get(ImportJob, job_id)
            if job is not None:
                _fail(db, job, "unreadable")
        return
    heavy = plan.get("archive") or source == NEXMARK or plan.get("text")
    batch = items[done:done + (PIECE_WITH_FILES if heavy else PIECE)]
    copies: dict[int, _Copy] = {}
    if plan.get("archive") and sealed:
        try:
            key = decrypt_secret(sealed, f"{SECRET_CONTEXT}:{job_id}")
        except Exception:  # noqa: BLE001 (the key cannot be opened any more: on without copies)
            key = ""
        if key:
            for index, each in enumerate(batch):
                if each["r"] is None and (each.get("img") or each.get("txt")):
                    with SessionLocal() as db:
                        shot, size, text = linkwarden.copy_of(db, base, key, each)
                    copies[index] = _Copy(shot, size, text)
    zip_file = None
    if source == NEXMARK or (source == OMNIVORE and plan.get("text")):
        import zipfile

        try:
            zip_file = zipfile.ZipFile(transfer.folder(KIND, job_id) / SOURCE_FILE)
        except (OSError, zipfile.BadZipFile):
            with SessionLocal() as db:
                job = db.get(ImportJob, job_id)
                if job is not None:
                    _fail(db, job, "zip_broken")
            return
    try:
        with SessionLocal() as db:
            job = db.get(ImportJob, job_id)
            if job is None or job.state != RUNNING or job.done != done:
                return
            result = json.loads(json.dumps(job.result or {}))
            targets = job.targets or {}
            list_rows: dict[int, BookmarkList] = {}
            for index, each in enumerate(batch):
                _take(db, job, plan, targets, list_rows, each, result, copies.get(index), zip_file)
            job.done = done + len(batch)
            job.result = result
            if job.done >= total:
                job.state = DONE
                job.finished_at = utcnow()
                job.server_key = ""
            db.commit()
            finished = job.state == DONE
    finally:
        if zip_file is not None:
            zip_file.close()
    if finished:
        transfer.remove(KIND, job_id)
        _forget_items(job_id)
        logger.info("Import done id=%s entries=%s", job_id, result.get("entries"))
    scheduler.wake()


def _skip(result: dict[str, Any], reason: str, each: dict[str, Any]) -> None:
    result["skipped"][reason] = result["skipped"].get(reason, 0) + 1
    examples = result["examples"].setdefault(reason, [])
    if len(examples) < EXAMPLES:
        examples.append({"title": each.get("t") or "", "url": (each.get("u") or "")[:300]})


#: MARK-28 AC-9: per import and target list, where the places of a ZIP start: above every entry there, so the
#: imported ones stand on top in the order they had.
_ORDER_BASES: dict[tuple[int, int], float] = {}
ORDER_ROOM = 1_000_000.0


def _order_base(db: Session, job: ImportJob, list_id: int) -> float:
    if (job.id, list_id) not in _ORDER_BASES:
        if len(_ORDER_BASES) > 200:
            _ORDER_BASES.clear()
        top = db.scalar(select(func.min(Entry.position)).where(Entry.list_id == list_id, Entry.deleted_at.is_(None)))
        _ORDER_BASES[(job.id, list_id)] = (float(top) if top is not None else 0.0) - ORDER_ROOM
    return _ORDER_BASES[(job.id, list_id)]


def _take(db: Session, job: ImportJob, plan: dict[str, Any], targets: dict[str, Any],
          list_rows: dict[int, BookmarkList], each: dict[str, Any], result: dict[str, Any], copy: _Copy | None,
          zip_file: Any) -> None:
    if each["r"] is not None:
        _skip(result, each["r"], each)
        return
    target = targets.get(each["c"])
    if target is None:
        _skip(result, "not_chosen", each)
        return
    if plan.get("skip_known") and each.get("known"):
        _skip(result, "known", each)
        return
    list_row = list_rows.get(target) or db.get(BookmarkList, target)
    if list_row is None or list_row.deleted_at is not None:
        _skip(result, "not_chosen", each)
        return
    list_rows[target] = list_row
    if entries.duplicate_in(db, list_row.id, each["k"]) is not None:
        _skip(result, "in_list", each)
        return
    url = urls.clean(each["u"]) if each["u"] else ""
    note = each["n"] if plan.get("notes") else ""
    tags = each["g"] if plan.get("tags") else []
    from_file = each.get("z") or {}
    specs, follows = _watchers(db, plan.get("watchers"), list_row, from_file)
    now = utcnow()
    entry = Entry(list_id=list_row.id, url=url, url_key=each["k"], host=urls.host_of(url) if url else each.get("h", ""),
                  own_title=each["t"] or None,
                  note=note, note_by=job.account_id if note else None, added_by=job.account_id,
                  follows_default=follows, fetch_state=entries.PENDING, next_fetch_at=now + QUICK_FETCH_WAIT,
                  import_quiet=True, created_at=_moment(each["d"]) or now, updated_at=now)
    if from_file:
        entry.page_title = from_file.get("page_title") or ""
        entry.description = from_file.get("description") or ""
        # MARK-35 AC-9, EC-3: the mark of the entry in a nexmark ZIP; an unknown colour or symbol is none.
        entry.color = entries.taken_color(from_file.get("color"))
        entry.symbol = entries.taken_symbol(from_file.get("symbol"))
        if isinstance(from_file.get("position"), int):
            entry.position = _order_base(db, job, list_row.id) + from_file["position"]
    db.add(entry)
    db.flush()
    entries._set_tags(db, entry, entries.clean_tags(tags))
    entries._set_watchers(db, entry, specs)
    entries._index(entry, entries.clean_tags(tags))
    versions = 0
    own_too = False
    try:
        if copy is not None and (copy.shot or copy.text):
            versions += _write_copy(db, entry, copy, each)
        if from_file and zip_file is not None:
            versions += _write_versions(db, entry, from_file, zip_file)
        if plan.get("text"):
            saved = _saved_text(each, zip_file)
            if saved:
                versions += _write_copy(db, entry, _Copy(None, (0, 0), saved), each)
                # The own version with a screenshot comes at the first check all the same (MARK-23 AC-6).
                own_too = True
    except archive.Full:
        logger.warning("The data folder is full, import without copies entry=%s", entry.id)
    if plan.get("pins") and each.get("star"):
        db.add(EntryPin(account_id=job.account_id, entry_id=entry.id, pinned_at=now))
    if not url:
        # MARK-27 AC-9: a file comes back with its versions; nothing is fetched for it.
        entry.follows_default, entry.fetch_state, entry.next_fetch_at = False, entries.OK, None
        entry.archive_state, entry.archive_due_at = "ok", None
    elif versions:
        entry.archive_state = "ok"
        entry.archive_due_at = now if own_too else None
    else:
        entry.archive_due_at = now
    result["entries"] = result.get("entries", 0) + 1


def _saved_text(each: dict[str, Any], zip_file: Any) -> str:
    """The saved text of an article: Wallabag's in the item, Omnivore's from the ZIP (MARK-23 AC-6)."""
    if each.get("x"):
        return str(each["x"])
    member = each.get("zc")
    if not member or zip_file is None:
        return ""
    try:
        data = zip_file.read(member)
    except (KeyError, OSError, ValueError, Exception):  # noqa: BLE001 (a broken member: the entry comes without)
        return ""
    return import_sources.plain_text(data.decode("utf-8", errors="replace"))


def _moment(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _watchers(db: Session, choice: Any, list_row: BookmarkList, from_file: dict[str, Any]) \
        -> tuple[list[dict[str, Any]], bool]:
    """AC-8, AC-12: the watchers of a new entry and whether it follows its list's defaults."""
    if choice == "none":
        return [], False
    if choice == "any_daily":
        return [watch_spec.clean(db, {"kind": "any", "every": watch_spec.effective_every(db, "1d")})], False
    if choice == "file" and from_file.get("watchers") is not None:
        return _defaults_of(db, from_file["watchers"]), False
    return list(list_row.watch_defaults or []), True


def _write_copy(db: Session, entry: Entry, copy: _Copy, each: dict[str, Any]) -> int:
    """AC-11: Linkwarden's copy as the entry's first version."""
    page = fetcher.Page(state="ok", status=200, final_url=entry.url, kind=fetcher.PAGE, text=copy.text or "",
                        title=each.get("t") or "", shot=copy.shot, shot_size=copy.size,
                        shot_missing="" if copy.shot else "imported")
    archive.write(db, entry, page, archive.FIRST)
    if copy.shot:
        archive.write_preview(entry, copy.shot)
    return 1


def _write_versions(db: Session, entry: Entry, from_file: dict[str, Any], zip_file: Any) -> int:
    """AC-12, MARK-16 AC-9: the versions of the ZIP with their dates, screenshots and copies when they are in it."""
    count = 0
    for version in from_file.get("versions") or []:
        text = import_sources.read_member(zip_file, version.get("text"))
        shot = import_sources.read_member(zip_file, version.get("shot"))
        boxes_raw = import_sources.read_member(zip_file, version.get("boxes"))
        data = import_sources.read_member(zip_file, version.get("file"))
        # MARK-24 AC-8: the PDF and the HTML copy come back.
        pdf = import_sources.read_member(zip_file, version.get("pdf"))
        html = import_sources.read_member(zip_file, version.get("html"))
        # The same limit as a copy made here (EC-2): a larger one comes without.
        pdf = pdf if pdf and len(pdf) <= browser.COPY_MOST else None
        html = html if html and len(html) <= browser.COPY_MOST else None
        if html:
            # An HTML file from a ZIP goes through the same cleaning as an upload (MARK-27 AC-4, MARK-24 AC-4).
            # A page from the account's browser keeps no typed value (MARK-32 AC-13, EC-2).
            html = uploads.clean_html(html, blank_fields=version.get("reason") == "browser")[0]
        boxes = None
        size = (int(version.get("shot_width") or 0), int(version.get("shot_height") or 0))
        if boxes_raw:
            try:
                parsed = json.loads(boxes_raw.decode("utf-8"))
                boxes = parsed.get("boxes") if isinstance(parsed, dict) else None
                if isinstance(parsed, dict) and isinstance(parsed.get("size"), list) and len(parsed["size"]) == 2:
                    size = (int(parsed["size"][0]), int(parsed["size"][1]))
            except (ValueError, UnicodeDecodeError, TypeError):
                boxes = None
        name = str(version.get("file") or "")
        ending = name.rsplit(".", 1)[-1].lower() if "." in name.rsplit("/", 1)[-1] else "bin"
        if not ending.isalnum() or len(ending) > 8:
            ending = "bin"
        kind = version.get("kind") or fetcher.PAGE
        if kind != fetcher.PAGE and not data:
            kind = fetcher.PAGE
        page = fetcher.Page(state="ok", status=200, final_url=version.get("final_url") or entry.url, kind=kind,
                            text=(text or b"").decode("utf-8", errors="replace"), title=version.get("title") or "",
                            via_browser=bool(version.get("via_browser")), shot=shot or None,
                            shot_cut=bool(version.get("shot_cut")), shot_size=size, boxes=boxes,
                            file=data or b"", file_ending=ending, content_type=version.get("file_type") or "",
                            areas=version.get("areas") or {}, shot_missing="" if shot else "not_exported",
                            pdf=pdf or None, html=html or None)
        made = archive.write(db, entry, page, version.get("reason") or archive.FIRST)
        made.upload_name = str(version.get("upload_name") or "")[:255]
        moment = _moment(version.get("created_at"))
        if moment is not None:
            made.created_at = moment
        marks = version.get("highlights")
        if isinstance(marks, list) and marks:
            # MARK-26 AC-9: the highlights come back on their version; the importing account made them here.
            db.flush()
            for item in marks[:2000]:
                if isinstance(item, dict):
                    highlights.restore(db, entry.id, made, item, entry.added_by)
        count += 1
    preview = import_sources.read_member(zip_file, from_file.get("preview"))
    if preview and archive.write_preview(entry, preview):
        entry.preview_own = bool(from_file.get("preview_own"))
    db.flush()
    return count


# --- The worker's part ----------------------------------------------------------------------------------------------


def work() -> bool:
    """One step of the oldest import that waits: reading before running. Answers whether there was one."""
    with SessionLocal() as db:
        reading = db.scalar(select(ImportJob.id).where(ImportJob.state == READING).order_by(ImportJob.id).limit(1))
        running = None if reading else db.scalar(select(ImportJob.id).where(ImportJob.state == RUNNING)
                                                 .order_by(ImportJob.id).limit(1))
    if reading is not None:
        read(reading)
        return True
    if running is not None:
        piece(running)
        return True
    return False


# --- No flood of notices (EC-5) -------------------------------------------------------------------------------------


def _quiet_dead(db: Session, event: WatchEvent) -> None:
    """A page found dead at the first look of an imported entry tells nobody at once; daily and weekly letters and
    "Letzte Änderungen" still have it (MARK-8 bundles imports anyway, its EC-3)."""
    if event.kind != "dead" or not event.notify:
        return
    entry = db.get(Entry, event.entry_id)
    if entry is not None and entry.import_quiet:
        event.notify = False


def _answered(db: Session, entry: Entry, job: scheduler.Job) -> None:
    """The first answer of an imported entry's page ends its quiet."""
    if entry.import_quiet and job.page is not None and job.page.ok and (job.page.status or 200) < 400:
        entry.import_quiet = False


watchers.ON_EVENT.insert(0, _quiet_dead)
scheduler.ON_FETCH.append(_answered)



transfer_worker.STEPS.append(work)


# --- Tidying --------------------------------------------------------------------------------------------------------

#: A result nobody put away, and a file read but never started, go after these.
KEEP_RESULT = timedelta(days=30)
KEEP_UNSTARTED = timedelta(days=7)


def _tidy() -> None:
    now = utcnow()
    with SessionLocal() as db:
        for job in db.scalars(select(ImportJob).where(ImportJob.state.in_((DONE, FAILED, READ)))):
            keep = KEEP_UNSTARTED if job.state == READ else KEEP_RESULT
            if (job.finished_at or job.created_at) < now - keep:
                _drop(db, job)
        db.commit()


def _purged(db: Session, account_id: int) -> None:
    for job in db.scalars(select(ImportJob).where(ImportJob.account_id == account_id)):
        _drop(db, job)


cleanup.register("imports-tidy", _tidy, every=6 * 3600)
account_cleanup.on_purged(_purged)
