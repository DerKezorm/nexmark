"""The scheduler (MARK-4): fetches what is due, one fetch per entry at a time, politely per website.

What is due lies in the database, never only in memory, so a restart catches up and nothing is fetched twice: each
**duty** says which entries need it (``due``), what it needs of a fetch (``wants``: the browser, areas, a screenshot)
and takes the answer (``done``). MARK-4 brings "archive" (the first version, "Jetzt archivieren", the retries),
MARK-5 "check" (the watchers), MARK-6 "alive" (dead pages). One fetch serves every duty of an entry.

Politeness (AC-10, EC-7, D9): never two fetches of one website at once and at least "Abstand je Website" (MARK-18)
between them; a website that answers 403 or 429 is asked ever more slowly (10 minutes per refusal in a row, at most
a day) until it answers again. At most "Abrufe gleichzeitig" (MARK-18) fetches run at once.

``tick`` runs one round (the background loop every few seconds, ``wake`` for at once); tests call ``run_pending``,
which does the same in their own thread, and move the clock (``app/clock.py``) instead of waiting.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..db import SessionLocal
from ..models import utcnow
from ..models_archive import FIRST, PAGE, CheckDay
from ..models_entries import LOCAL, OK, Entry
from . import archive, browser, check_keep, entries, fetcher, netguard

logger = logging.getLogger("nexmark.scheduler")

TICK_SECONDS = 5
#: How long a website that refuses waits per refusal in a row, and at most.
BLOCK_STEP = timedelta(minutes=10)
BLOCK_MOST = timedelta(days=1)
#: The first version is tried again after these, then daily (EC-1).
RETRY_DELAYS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6))
RETRY_LATER = timedelta(days=1)
#: A full data folder: the first version is tried again after this (EC-8).
FULL_RETRY = timedelta(hours=1)


@dataclass
class Want:
    """What a duty needs of the fetch."""

    browser: bool = False
    areas: tuple[str, ...] = ()
    shot: bool = False


@dataclass
class Job:
    entry_id: int
    url: str
    host: str
    allow_home: bool
    now: datetime
    wants: dict[str, Want] = field(default_factory=dict)
    page: fetcher.Page | None = None
    #: Versions the duties ask for: (reason, watcher id, sentence); one version is made, the first reason counts.
    versions: list[tuple[str, int | None, Any]] = field(default_factory=list)
    #: Was a version made, and which (for the duties' after-steps, e.g. MARK-5's events).
    made: Any = None
    full: bool = False
    after: list[Callable[[Session, Entry, Job], None]] = field(default_factory=list)

    def want_version(self, reason: str, watcher_id: int | None = None, sentence: Any = None) -> None:
        self.versions.append((reason, watcher_id, sentence))


class Duty(Protocol):
    """A duty; one with ``low = True`` (MARK-36's jobs) comes after all others and takes at most ``low_share``. A duty
    may also name what falls due soon (``soon(db, until)``, like ``due``): a job's fetch keeps clear of it (EC-7)."""

    name: str

    def due(self, db: Session, now: datetime) -> list[tuple[int, datetime]]: ...

    def wants(self, db: Session, entry: Entry, now: datetime) -> Want | None: ...

    def done(self, db: Session, entry: Entry, job: Job) -> None: ...

    def next_at(self, db: Session) -> datetime | None: ...


DUTIES: list[Duty] = []

#: Steps at every start, after the archive's sweep and before the first round (MARK-36: a job's saving cut short).
ON_START: list[Callable[[], None]] = []

#: Every fetch, whatever duty asked for it (MARK-6: is the page still there): called with the session, the entry and
#: the job (its ``page``) after the duties, before the commit. Not for the home network's bookmarks.
ON_FETCH: list[Callable[[Session, Entry, Job], None]] = []


# --- Websites (AC-10, EC-7) ------------------------------------------------------------------------------------------


_lock = threading.Lock()
_running: set[int] = set()
#: The fetches running only for a duty with ``low`` (MARK-36 AC-5).
_running_low: set[int] = set()
_busy_hosts: set[str] = set()
_last_at: dict[str, datetime] = {}
_blocks: dict[str, int] = {}


def forget() -> None:
    """The tests: no memory of websites and runs."""
    with _lock:
        _running.clear()
        _running_low.clear()
        _busy_hosts.clear()
        _last_at.clear()
        _blocks.clear()


def blocks(host: str) -> int:
    """How often in a row the website refused (403, 429)."""
    return _blocks.get(host, 0)


def gap_of(host: str, site_gap: int) -> timedelta:
    refused = _blocks.get(host, 0)
    gap = timedelta(seconds=site_gap)
    if refused:
        gap = max(gap, min(BLOCK_MOST, BLOCK_STEP * refused))
    return gap


def _free(host: str, site_gap: int, now: datetime) -> bool:
    if host in _busy_hosts:
        return False
    last = _last_at.get(host)
    return last is None or now - last >= gap_of(host, site_gap)


def _note_answer(host: str, page: fetcher.Page) -> None:
    with _lock:
        _last_at[host] = clock.now()
        if page.status in fetcher.BLOCKED_CODES:
            _blocks[host] = _blocks.get(host, 0) + 1
        elif page.state == OK or (page.status is not None and page.status < 400):
            _blocks.pop(host, None)


# --- Counting (MARK-18 AC-5) -----------------------------------------------------------------------------------------


def _count_check(db: Session, failed: bool) -> None:
    day = clock.now().astimezone().strftime("%Y-%m-%d")
    row = db.get(CheckDay, day)
    if row is None:
        row = CheckDay(day=day, checks=0, errors=0)
        db.add(row)
    row.checks += 1
    row.errors += 1 if failed else 0


def _checks(db: Session, now: datetime) -> check_keep.Checks:
    row = db.get(CheckDay, now.astimezone().strftime("%Y-%m-%d"))
    upcoming = [at for at in (duty.next_at(db) for duty in DUTIES) if at is not None]
    return check_keep.Checks(today=row.checks if row else 0, errors=row.errors if row else 0,
                             next_at=min(upcoming) if upcoming else None)


check_keep.CHECKS.append(_checks)
check_keep.BROWSER.append(browser.state)


# --- One fetch -------------------------------------------------------------------------------------------------------


def _start(entry_id: int, now: datetime) -> Job | None:
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        if entry is None or entry.deleted_at is not None:
            return None
        job = Job(entry_id=entry.id, url=entry.url, host=entry.host, allow_home=netguard.home_allowed(db), now=now)
        for duty in DUTIES:
            want = duty.wants(db, entry, now)
            if want is not None:
                job.wants[duty.name] = want
        if not job.wants:
            return None
        entry.running_since = utcnow()
        entry.running_browser = bool(entry.always_browser or entry.load_mode == "browser"
                                     or any(want.browser or want.areas for want in job.wants.values()))
        db.commit()
        return job


def _fetch(job: Job, settings: check_keep.CheckKeep, always: bool, mode: str) -> fetcher.Page:
    wants = list(job.wants.values())
    areas = tuple(dict.fromkeys(area for want in wants for area in want.areas))
    return fetcher.fetch(job.url, allow_home=job.allow_home, browser=always or mode == "browser"
                         or any(want.browser for want in wants), shot=any(want.shot for want in wants),
                         areas=areas, browser_on=settings.page_browser, copies=settings.copies)


def _apply_meta(entry: Entry, page: fetcher.Page) -> None:
    """Title, description and picture from the archive's fetch, when the quick look (MARK-3) had none."""
    if entry.fetch_state == OK or not page.ok:
        return
    entry.page_title = page.title or entry.page_title
    entry.description = page.description or entry.description
    entry.image_url = page.image_url or entry.image_url
    entry.fetch_state = OK
    entry.fetched_at = utcnow()
    entry.next_fetch_at = None
    entries.reindex(entry)


def _preview(job: Job) -> None:
    """The entry's own preview picture: the page's picture, else the top of the screenshot."""
    page = job.page
    if page is None or not page.ok:
        return
    data: bytes | None = None
    if page.kind == "image":
        data = page.file
    elif page.image_url:
        raw = fetcher.get(page.image_url, allow_home=job.allow_home, most=5 * 1024 * 1024)
        if raw.state == OK and raw.status and raw.status < 400:
            data = raw.body
    if not data and page.shot:
        data = page.shot
    if not data:
        return
    with SessionLocal() as db:
        entry = db.get(Entry, job.entry_id)
        if entry is not None and entry.preview_at is None and archive.write_preview(entry, data):
            db.commit()


def run(entry_id: int, now: datetime | None = None) -> Job | None:
    """One fetch for one entry, serving all its due duties; answers the job (None: nothing was due)."""
    now = now or clock.now()
    job = _start(entry_id, now)
    if job is None:
        return None
    try:
        with SessionLocal() as db:
            settings = check_keep.current(db)
            entry = db.get(Entry, entry_id)
            always, mode = (entry.always_browser, entry.load_mode) if entry else (False, "")
        page = _fetch(job, settings, always, mode)
        job.page = page
        _note_answer(job.host, page)
        with SessionLocal() as db:
            entry = db.get(Entry, entry_id)
            if entry is None or entry.url != job.url:
                return job
            if page.state != LOCAL:
                _count_check(db, not page.ok)
            if page.ok and page.kind == PAGE:
                entry.load_mode = "browser" if (page.needs_browser or entry.load_mode == "browser") else "simple"
            _apply_meta(entry, page)
            for duty in DUTIES:
                if duty.name in job.wants:
                    duty.done(db, entry, job)
            if page.state != LOCAL:
                for hook in ON_FETCH:
                    hook(db, entry, job)
            db.commit()
        if job.versions and page.ok:
            _version(job, settings.page_browser, settings.copies)
        if job.after:
            with SessionLocal() as db:
                entry = db.get(Entry, entry_id)
                if entry is not None:
                    for step in job.after:
                        step(db, entry, job)
                    db.commit()
        _preview(job)
        return job
    finally:
        with SessionLocal() as db:
            entry = db.get(Entry, entry_id)
            if entry is not None and entry.running_since is not None:
                entry.running_since = None
                entry.running_browser = False
                db.commit()


def _version(job: Job, browser_on: bool, copies: tuple[str, ...] = ()) -> None:
    """The version the duties asked for (AC-1, AC-4, AC-8): with a screenshot and the copies the operator wants
    (MARK-24 AC-1); a page fetched without them is opened in the browser for them. A full data folder makes none
    (EC-8)."""
    page = job.page
    assert page is not None
    need_shot = page.shot is None and not page.shot_missing
    wanted = tuple(name for name in copies if getattr(page, name) is None and not getattr(page, f"{name}_missing"))
    if page.kind == PAGE and (need_shot or (wanted and not page.shot_missing)):
        rendered = browser.render(page.final_url or job.url, allow_home=job.allow_home, enabled=browser_on,
                                  copies=wanted)
        if rendered.error:
            if need_shot:
                page.shot_missing = rendered.error
        else:
            if need_shot:
                page.shot, page.shot_cut, page.shot_size = rendered.shot, rendered.shot_cut, rendered.shot_size
                page.boxes = rendered.boxes
            for name in wanted:
                setattr(page, name, getattr(rendered, name))
                setattr(page, f"{name}_missing", getattr(rendered, f"{name}_missing"))
    reason, watcher_id, sentence = job.versions[0]
    for each in job.versions:
        if each[0] in (FIRST, archive.MANUAL):
            reason, watcher_id, sentence = each
            break
    with SessionLocal() as db:
        entry = db.get(Entry, job.entry_id)
        if entry is None:
            return
        try:
            job.made = archive.write(db, entry, page, reason, watcher_id=watcher_id, sentence=sentence)
            entry.archive_state = "ok"
            entry.archive_error = ""
        except archive.Full:
            job.full = True
            entry.archive_state = "full"
            if archive.count(db, entry.id) == 0:
                entry.archive_due_at = utcnow() + FULL_RETRY
        db.commit()


# --- The archive's duty (AC-1, AC-8, EC-1) ---------------------------------------------------------------------------


class ArchiveDuty:
    """The first version after saving, "Jetzt archivieren", and the retries of a first version that failed."""

    name = "archive"

    def due(self, db: Session, now: datetime) -> list[tuple[int, datetime]]:
        return [(row.id, row.archive_due_at) for row in db.execute(
            select(Entry.id, Entry.archive_due_at).where(Entry.archive_due_at.is_not(None),
                                                         Entry.archive_due_at <= now,
                                                         Entry.deleted_at.is_(None), Entry.url != ""))]

    def wants(self, db: Session, entry: Entry, now: datetime) -> Want | None:
        if entry.archive_due_at is None or entry.archive_due_at > now or entry.archive_state == "local" \
                or not entry.url:
            return None
        return Want(browser=entry.always_browser, shot=True)

    def done(self, db: Session, entry: Entry, job: Job) -> None:
        page = job.page
        assert page is not None
        if entry.archive_due_at is None:
            # A version from the browser came while the page was fetched (MARK-32 AC-11): nothing asked any more.
            return
        first = archive.count(db, entry.id) == 0
        if page.state == LOCAL and not first:
            # A public page that leads into the home network now: refused this time, not a bookmark for ever.
            entry.archive_state = "failed"
            entry.archive_error = "local"
            entry.archive_due_at = None
            return
        if page.state == LOCAL:
            entry.archive_state = "local"
            entry.archive_error = ""
            entry.archive_due_at = None
            if first:
                entries.drop_watchers(entry)  # saved as a home-network bookmark: no watcher (AC-12)
            return
        if page.ok:
            job.want_version(FIRST if first else archive.MANUAL)
            entry.archive_due_at = None
            entry.archive_tries = 0
            return
        entry.archive_state = "failed"
        entry.archive_error = page.error or "no_answer"
        if first:
            delay = RETRY_DELAYS[entry.archive_tries] if entry.archive_tries < len(RETRY_DELAYS) else RETRY_LATER
            entry.archive_tries += 1
            entry.archive_due_at = utcnow() + delay
        else:
            entry.archive_due_at = None

    def next_at(self, db: Session) -> datetime | None:
        return db.scalar(select(Entry.archive_due_at).where(Entry.archive_due_at.is_not(None),
                                                            Entry.deleted_at.is_(None))
                         .order_by(Entry.archive_due_at).limit(1))


DUTIES.append(ArchiveDuty())


# --- Rounds ----------------------------------------------------------------------------------------------------------


def low_share(parallel: int) -> int:
    """How many fetches the duties with ``low`` may have at once: half of "Abrufe gleichzeitig", at least one
    (MARK-36 AC-5)."""
    return max(1, parallel // 2)


def pick(now: datetime | None = None, most: int | None = None) -> list[int]:
    """The entries to fetch now: due, not running, one per website, the website's gap kept, at most ``most``; without
    ``most`` as many as "Abrufe gleichzeitig" leaves beside the fetches still running from earlier rounds (MARK-18
    AC-6). What only a duty with ``low`` wants comes after everything else, in the order that duty gives, and never
    more than ``low_share`` of those at once (MARK-36 AC-5, EC-10). Such a fetch keeps clear of the others (EC-7): not
    on a website where something falls due within "Abstand je Website", and never in the last free place while
    something else is due or falls due that soon."""
    now = now or clock.now()
    with SessionLocal() as db:
        settings = check_keep.current(db)
        due: dict[int, datetime] = {}
        low: dict[int, datetime] = {}
        soon: set[int] = set()
        until = now + timedelta(seconds=settings.site_gap)
        for duty in DUTIES:
            if getattr(duty, "low", False):
                for entry_id, at in duty.due(db, now):
                    low.setdefault(entry_id, at)
                continue
            for entry_id, at in duty.due(db, now):
                if entry_id not in due or at < due[entry_id]:
                    due[entry_id] = at
            upcoming = getattr(duty, "soon", None)
            if upcoming is not None:
                soon.update(entry_id for entry_id, _ in upcoming(db, until))
        later = [entry_id for entry_id in low if entry_id not in due]
        if not due and not later:
            return []
        if not later:
            soon.clear()
        hosts = dict(db.execute(select(Entry.id, Entry.host).where(Entry.id.in_([*due, *later, *soon]))).all())
    limit = most if most is not None else settings.fetch_parallel
    chosen: list[int] = []
    taken: set[str] = set()

    def take(entry_id: int) -> bool:
        host = hosts.get(entry_id, "")
        if entry_id in _running or host in taken or not _free(host, settings.site_gap, now):
            return False
        chosen.append(entry_id)
        taken.add(host)
        _running.add(entry_id)
        _busy_hosts.add(host)
        return True

    with _lock:
        if most is None:
            limit -= len(_running)
        for entry_id in sorted(due, key=lambda key: due[key]):
            if len(chosen) >= limit:
                break
            take(entry_id)
        room = low_share(settings.fetch_parallel) - len(_running_low)
        others = [entry_id for entry_id in [*due, *soon] if entry_id not in chosen and entry_id not in _running]
        if others:
            limit -= 1  # the last free place stays for them
        kept_clear = {hosts.get(entry_id, "") for entry_id in [*due, *soon] if entry_id not in chosen}
        for entry_id in later:
            if len(chosen) >= limit or room <= 0:
                break
            if hosts.get(entry_id, "") in kept_clear:
                continue
            if take(entry_id):
                _running_low.add(entry_id)
                room -= 1
    return [entry_id for entry_id in chosen]


def _release(entry_id: int, host: str) -> None:
    with _lock:
        _running.discard(entry_id)
        _running_low.discard(entry_id)
        _busy_hosts.discard(host)


def _run_one(entry_id: int, now: datetime | None) -> Job | None:
    with SessionLocal() as db:
        host = db.scalar(select(Entry.host).where(Entry.id == entry_id)) or ""
    try:
        return run(entry_id, now)
    except Exception:
        logger.exception("A fetch failed entry=%s", entry_id)
        return None
    finally:
        _release(entry_id, host)


def run_pending(now: datetime | None = None) -> list[Job]:
    """One round in the caller's thread, one fetch after the other (the tests)."""
    jobs = []
    for entry_id in pick(now):
        job = _run_one(entry_id, now)
        if job is not None:
            jobs.append(job)
    return jobs


_wake = threading.Event()
_pool: ThreadPoolExecutor | None = None


def wake() -> None:
    """Something is due now ("Jetzt archivieren", a new entry): the loop looks at once."""
    _wake.set()


def tick() -> None:
    """One round with up to "Abrufe gleichzeitig" fetches at once."""
    global _pool
    chosen = pick()
    if not chosen:
        return
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="nexmark-fetch")
    for entry_id in chosen:
        _pool.submit(_run_one, entry_id, None)


async def run_forever(stop: asyncio.Event) -> None:
    await asyncio.to_thread(archive.sweep)
    for step in ON_START:
        await asyncio.to_thread(step)
    while not stop.is_set():
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logger.exception("The scheduler's round failed")
        await asyncio.to_thread(_wake.wait, TICK_SECONDS)
        _wake.clear()
