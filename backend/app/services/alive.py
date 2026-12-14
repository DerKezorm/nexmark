"""Dead pages (MARK-6): every saved link is checked for being there, with or without a watcher.

Every fetch counts, whatever duty asked for it (``scheduler.ON_FETCH``); the duty ``alive`` fetches an entry nobody
fetched for a day (AC-5), never a bookmark of the home network (EC-5). An answer is sorted by rules:

- 404 and 410: gone, dead at once (AC-1);
- 403 and 429: the website refuses; neither a failure nor alive, the entry shows "Gesperrt" (EC-4);
- no answer, a loop of redirects, a server error, another 4xx (but 401/407): a failure;
- anything else answered (also a page without text or too big): alive. One that ends, after redirects, on another
  page (another host without ``www.`` or another path) gets a hint (EC-3).

Failures in a row make a page dead once there are "Als tot melden nach" (MARK-18, read at each failure, EC-6) and at
least ``DEAD_SPAN`` lies between the first and the last (AC-1, EC-1). A failure more than ``RUN_BREAK`` after the one
before starts a new row: nexmark was off or did not check (EC-7). "No answer" counts only ``LINE_WINDOW`` later, and
not at all if then at least ``LINE_HOSTS`` websites did not answer and none did around it: the own line was down
(EC-2). Those waiting failures live in memory; a restart forgets them (they do not count).

A dead page that answers again is "Wieder erreichbar" (AC-3) with the length of the outage and whether its content
changed against the newest version (by the noise rules of MARK-5), until somebody opens the entry. Both turns are
events in ``watch_events`` (``dead``, ``back``; ``watchers.ON_EVENT`` for MARK-7 and MARK-8).
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models_archive import PAGE, Version
from ..models_entries import Entry
from ..models_lists import BookmarkList
from ..models_watch import WatchEvent
from . import check_keep, entries, fetcher, noise, scheduler, watchers

logger = logging.getLogger("nexmark.alive")

#: A link nobody fetched is checked this often (AC-5).
EVERY = timedelta(days=1)
#: Failures must span at least this (AC-1, EC-1).
DEAD_SPAN = timedelta(days=2)
#: A failure this long after the one before starts a new row (EC-7: nexmark was off).
RUN_BREAK = timedelta(hours=36)
#: "No answer" waits this long, and the line is judged in this window before and after it (EC-2).
LINE_WINDOW = timedelta(minutes=10)
LINE_HOSTS = 3
GONE_CODES = (404, 410)
#: Answers that say "you must sign in": the page is there.
THERE_CODES = (401, 407)

DEAD = "dead"
BACK = "back"

ALIVE, GONE, FAILED, REFUSED, NONE = "alive", "gone", "failed", "refused", "none"


@dataclass
class _Waiting:
    at: datetime
    host: str
    reason: str


_lock = threading.Lock()
#: Fetches of the last minutes: (when, website, answered).
_seen: deque[tuple[datetime, str, bool]] = deque()
#: "No answer" not counted yet, per entry.
_waiting: dict[int, _Waiting] = {}


def forget() -> None:
    """The tests: no memory of fetches."""
    with _lock:
        _seen.clear()
        _waiting.clear()


def sort(page: fetcher.Page) -> tuple[str, str]:
    """What an answer says about the page, and the reason to keep (``http_404``, ``no_answer``, …)."""
    status = page.status
    if page.state == "local":
        return NONE, ""
    if status in GONE_CODES:
        return GONE, f"http_{status}"
    if status in fetcher.BLOCKED_CODES:
        return REFUSED, f"http_{status}"
    if page.ok:
        return ALIVE, ""
    if page.error in ("no_answer", "redirects"):
        return FAILED, page.error
    if status is not None and (status >= 500 or (status >= 400 and status not in THERE_CODES)):
        return FAILED, f"http_{status}"
    return ALIVE, ""


def _place(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    return host, (parts.path or "/").rstrip("/") or "/"


def elsewhere(url: str, final_url: str) -> bool:
    """Whether the answer came from another page than the one saved (EC-3); http → https, ``www.`` and a slash at the
    end are the same page."""
    return bool(final_url) and _place(url) != _place(final_url)


# --- One fetch -------------------------------------------------------------------------------------------------------


def _note(now: datetime, host: str, answered: bool) -> None:
    with _lock:
        _seen.append((now, host, answered))
        while _seen and _seen[0][0] < now - 3 * LINE_WINDOW:
            _seen.popleft()


def _line_down(at: datetime) -> bool:
    """Was the own line down around ``at`` (EC-2): several websites silent, none answering."""
    with _lock:
        around = [(host, answered) for when, host, answered in _seen if abs(when - at) <= LINE_WINDOW]
    if any(answered for _, answered in around):
        return False
    return len({host for host, _ in around}) >= LINE_HOSTS


def observe(db: Session, entry: Entry, job: scheduler.Job) -> None:
    """Every fetch (``scheduler.ON_FETCH``): alive, refused, failed or gone."""
    page = job.page
    if page is None:
        return
    now = job.now
    kind, reason = sort(page)
    if kind == NONE:
        return
    _note(now, job.host, kind != FAILED or reason != "no_answer")
    entry.alive_checked_at = now
    entry.alive_due_at = now + EVERY
    from . import from_browser

    if from_browser.settle(db, entry, page):
        # MARK-32 AC-9: a page the server does not reach but the browser sent: no failure, no event, no "Gesperrt".
        with _lock:
            _waiting.pop(entry.id, None)
        return
    if kind == REFUSED:
        entry.alive_blocked = page.status
        return
    entry.alive_blocked = None
    if kind == ALIVE:
        with _lock:
            _waiting.pop(entry.id, None)
        entry.redirect_to = page.final_url if elsewhere(entry.url, page.final_url) else ""
        _alive(db, entry, page, now)
        return
    if kind == FAILED and reason == "no_answer":
        with _lock:
            _waiting.setdefault(entry.id, _Waiting(now, job.host, reason))
        return
    _fail(db, entry, now, reason, at_once=kind == GONE)


def _fail(db: Session, entry: Entry, at: datetime, reason: str, at_once: bool = False) -> None:
    if entry.fail_last_at is None or at - entry.fail_last_at > RUN_BREAK or entry.fail_first_at is None:
        entry.fail_count = 0
        entry.fail_first_at = at
    entry.fail_count += 1
    entry.fail_last_at = max(at, entry.fail_last_at or at)
    entry.fail_reason = reason
    if entry.dead:
        entry.dead_reason = reason
        return
    most = check_keep.current(db).dead_after
    if at_once or (entry.fail_count >= most and entry.fail_last_at - entry.fail_first_at >= DEAD_SPAN):
        entry.dead = True
        entry.dead_since = entry.fail_first_at
        entry.dead_reason = reason
        entry.back_at = None
        entry.back_after = None
        entry.back_changed = None
        _event(db, entry, DEAD, {"key": "dead", "values": {"reason": reason, "since": _iso(entry.fail_first_at)}}, at)
        logger.info("Page is dead entry=%s reason=%s", entry.id, reason)


def _changed(db: Session, entry: Entry, page: fetcher.Page) -> bool | None:
    newest = db.scalars(select(Version).where(Version.entry_id == entry.id)
                        .order_by(Version.created_at.desc(), Version.id.desc()).limit(1)).first()
    if newest is None:
        return None
    if page.kind != PAGE or newest.kind != PAGE:
        return page.digest() != newest.digest if newest.digest else None
    if newest.text_dropped or not newest.text:
        return None
    return noise.normalize(page.text) != noise.normalize(newest.text)


def _alive(db: Session, entry: Entry, page: fetcher.Page, now: datetime) -> None:
    was_dead = entry.dead
    since = entry.fail_first_at or entry.dead_since
    entry.fail_count = 0
    entry.fail_first_at = None
    entry.fail_last_at = None
    entry.fail_reason = ""
    if not was_dead:
        return
    entry.dead = False
    entry.dead_reason = ""
    entry.dead_since = None
    entry.back_at = now
    entry.back_after = int((now - since).total_seconds()) if since else None
    entry.back_changed = _changed(db, entry, page)
    _event(db, entry, BACK, {"key": "back", "values": {"seconds": entry.back_after, "changed": entry.back_changed}},
           now)
    logger.info("Page answers again entry=%s", entry.id)


def _event(db: Session, entry: Entry, kind: str, sentence: dict[str, Any], now: datetime) -> None:
    event = WatchEvent(entry_id=entry.id, watcher_id=None, kind=kind, sentence=sentence, notify=True, created_at=now)
    db.add(event)
    db.flush()
    for hook in watchers.ON_EVENT:
        hook(db, event)


def settle(db: Session, now: datetime) -> None:
    """The "no answer" that waited long enough: counted, unless the own line was down (EC-2)."""
    with _lock:
        ready = [(entry_id, wait) for entry_id, wait in _waiting.items() if now - wait.at >= LINE_WINDOW]
        for entry_id, _ in ready:
            _waiting.pop(entry_id, None)
    touched = False
    for entry_id, wait in ready:
        if _line_down(wait.at):
            logger.info("Line was down, failure not counted entry=%s", entry_id)
            continue
        entry = db.get(Entry, entry_id)
        if entry is None or entry.deleted_at is not None:
            continue
        _fail(db, entry, wait.at, wait.reason)
        touched = True
    if touched:
        db.commit()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# --- The daily check (AC-5, EC-5) ------------------------------------------------------------------------------------


class AliveDuty:
    """Every link at least once a day; any other fetch of the entry moves the day on."""

    name = "alive"

    def due(self, db: Session, now: datetime) -> list[tuple[int, datetime]]:
        settle(db, now)
        found = db.execute(
            select(Entry.id, Entry.alive_due_at, Entry.created_at)
            .join(BookmarkList, BookmarkList.id == Entry.list_id)
            .where(or_(Entry.alive_due_at.is_(None), Entry.alive_due_at <= now), Entry.deleted_at.is_(None),
                   BookmarkList.deleted_at.is_(None), Entry.archive_state != "local", Entry.url != "")
        ).all()
        return [(entry_id, at or created) for entry_id, at, created in found]

    def wants(self, db: Session, entry: Entry, now: datetime) -> scheduler.Want | None:
        if entry.archive_state == "local" or not entry.url \
                or (entry.alive_due_at is not None and entry.alive_due_at > now):
            return None
        return scheduler.Want()

    def done(self, db: Session, entry: Entry, job: scheduler.Job) -> None:
        if job.page is not None and job.page.state == "local":
            entry.alive_due_at = job.now + EVERY

    def next_at(self, db: Session) -> datetime | None:
        return db.scalar(select(func.min(Entry.alive_due_at)).where(Entry.deleted_at.is_(None),
                                                                     Entry.archive_state != "local",
                                                                     Entry.url != ""))


scheduler.DUTIES.append(AliveDuty())
scheduler.ON_FETCH.append(observe)


# --- What the rows show ----------------------------------------------------------------------------------------------


def row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """Dead, back, redirected or refused, and the date of the newest version (AC-2)."""
    del account_id
    ids = [entry.id for entry in found]
    newest = dict(db.execute(select(Version.entry_id, func.max(Version.created_at)).where(Version.entry_id.in_(ids))
                             .group_by(Version.entry_id)).all())
    out: dict[int, dict[str, Any]] = {}
    for entry in found:
        out[entry.id] = {"alive": {
            # MARK-32 AC-9: "Nur aus dem Browser erreichbar".
            "browser_only": entry.browser_only,
            "dead_since": _iso(entry.dead_since),
            "dead_reason": entry.dead_reason,
            "back_at": _iso(entry.back_at),
            "back_after": entry.back_after,
            "back_changed": entry.back_changed,
            "redirect_to": entry.redirect_to,
            "blocked": entry.alive_blocked,
            "checked_at": _iso(entry.alive_checked_at),
            "archived_at": _iso(newest.get(entry.id)),
        }}
    return out


def seen(db: Session, entry: Entry, account_id: int | None = None) -> None:
    """Somebody opened the entry: "Wieder erreichbar" is seen."""
    if entry.back_at is not None:
        entry.back_at = None
        db.commit()


entries.ROW_EXTRA.append(row_extra)
entries.ON_OPEN.append(seen)
