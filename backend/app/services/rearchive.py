"""Archiving again as a job (MARK-36): a selection (MARK-19), a list with or without its sublists (MARK-22) or, for
the operator, every entry of the server gets a new version, one entry after the other.

How it runs: a job is rows (``models_rearchive``), and the scheduler's duty "rearchive" (``RearchiveDuty``, ``low``)
fetches its waiting entries after everything else and never more than half of "Abrufe gleichzeitig" at once
(``scheduler.low_share``, AC-5), keeping clear of a website where a watcher falls due soon (EC-7); several jobs take
turns, the older first (EC-10). Its fetch is one like "Jetzt archivieren" (AC-1): a new version even when nothing
changed (EC-11), with the copies and the browser the operator wants now (AC-8); the watchers of the entry judge the
same fetch (AC-8), the dead-page check counts it (EC-6). A fetch that fails is not repeated in
the job (EC-6); the entry shows as failed in the queue, with its reason. A website that refuses (403, 429) ends the
job's other entries of that website as failed ("blocked") instead of holding the job for days (EC-6).

Before each round (``_tidy``) what may no longer be fetched is skipped: an entry in the trash, a list gone, an entry the
starter may no longer edit or (in the operator's job) of a blocked or deleted account, one without address or in the
home network (EC-3, EC-8). A full data folder holds every job (EC-4) until there is room.

What a job may reach: the operator's job (``wide``) every list of an account neither blocked nor deleted; any other
job the lists its starter may edit. Starting and stopping are for the browser only (EC-1); the queue and "all entries"
for the operator only, and the queue shows other accounts' entries with their website only (EC-2).

Hooks:
- ``ONLY_BROWSER``: of these entries, which the server cannot reach and only the browser can (MARK-32); they are
  skipped (AC-4).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Select, and_, delete, func, insert, or_, select, update
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import OPERATOR, Account, utcnow
from ..models_archive import MANUAL, UPLOAD, Version
from ..models_entries import LOCAL, Entry, EntryWatcher
from ..models_lists import EDIT, OWNER, READ, BookmarkList, ListShare
from ..models_rearchive import (
    CANCELLED,
    DONE,
    ENDED,
    FAILED,
    MADE,
    RUNNING,
    SKIPPED,
    WAITING,
    RearchiveItem,
    RearchiveJob,
)
from . import account_cleanup, backup_hooks, check_keep, entries, fetcher, lists, once, scheduler, watchers

logger = logging.getLogger("nexmark.rearchive")

#: A job's entry whose version is being written (between the fetch and the version).
SAVING = "saving"
#: At most this many entries in a selection (MARK-19).
MOST_SELECTED = 1000
#: How many entries of the running jobs a round looks at (one per job and website).
LOOK_AHEAD = 200
#: The newest versions the estimate of room averages over.
SAMPLE = 200
#: A section of the queue shows this many rows unless more are asked for (AC-9).
QUEUE_ROWS = 100
QUEUE_MOST = 10_000

#: Reasons for leaving an entry out, in the order they are checked.
NO_ADDRESS = "no_address"
HOME_NETWORK = "home_network"
BROWSER_ONLY = "browser_only"
ALREADY_WAITING = "waiting"
GONE = "gone"
READ_ONLY = "read_only"
NO_RIGHT = "no_right"
#: A job's entry left out because its website refused another entry of the job (EC-6).
BLOCKED = "blocked"

ONLY_BROWSER: list[Callable[[Session, list[int]], set[int]]] = []


# --- What a job may reach --------------------------------------------------------------------------------------------


def _reachable(db: Session, account_id: int, wide: bool) -> Select[Any]:
    """The lists a job may fetch from: the operator's job every list of an account neither blocked nor deleted, any
    other the lists the starter may edit (own and shared with "Bearbeiten")."""
    if wide:
        return (select(BookmarkList.id).join(Account, Account.id == BookmarkList.owner_id)
                .where(BookmarkList.deleted_at.is_(None), Account.deleted_at.is_(None), Account.blocked_at.is_(None)))
    own = select(BookmarkList.id).where(BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None))
    shared = (select(BookmarkList.id).join(ListShare, ListShare.list_id == BookmarkList.id)
              .join(Account, Account.id == BookmarkList.owner_id)
              .where(ListShare.account_id == account_id, ListShare.level == EDIT, BookmarkList.deleted_at.is_(None),
                     Account.deleted_at.is_(None)))
    return own.union(shared)


def _waiting_ids(db: Session) -> set[int]:
    """The entries that wait for a version already (EC-5): the first one, "Jetzt archivieren", or a running job."""
    found = set(db.scalars(select(Entry.id).where(Entry.archive_due_at.is_not(None), Entry.deleted_at.is_(None))))
    found.update(db.scalars(select(RearchiveItem.entry_id).join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                            .where(RearchiveJob.state == RUNNING, RearchiveItem.state.in_((WAITING, SAVING)))))
    return found


def mean_size(db: Session) -> int:
    """The mean size of a version of this server (its newest ones), for the estimate of room (AC-4)."""
    recent = (select((Version.shot_bytes + Version.file_bytes + Version.pdf_bytes + Version.html_bytes
                      + func.length(Version.text)).label("size"))
              .where(Version.reason != UPLOAD, Version.shot_dropped.is_(False))
              .order_by(Version.id.desc()).limit(SAMPLE).subquery())
    value = db.scalar(select(func.avg(recent.c.size)))
    return int(value or 0)


@dataclass
class Plan:
    """What a job would take: the entries in their order and the ones left out, by reason."""

    ids: list[int] = field(default_factory=list)
    skipped: dict[str, list[int]] = field(default_factory=dict)
    has_sublists: bool = False

    def skip(self, reason: str, entry_id: int) -> None:
        self.skipped.setdefault(reason, []).append(entry_id)

    def shown(self, db: Session, with_ids: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"count": len(self.ids),
                               "skipped": {key: len(found) for key, found in self.skipped.items()},
                               "has_sublists": self.has_sublists, "bytes": len(self.ids) * mean_size(db)}
        if with_ids:
            out["skipped_ids"] = {key: list(found) for key, found in self.skipped.items()}
        return out


def _sift(db: Session, plan: Plan, rows: list[tuple[int, str, str]]) -> Plan:
    """The common reasons (AC-4, EC-5): without address (MARK-27), in the home network (MARK-4 AC-12), only from the
    browser (MARK-32), waiting already."""
    waiting = _waiting_ids(db)
    candidates: list[int] = []
    for entry_id, url, state in rows:
        if not url:
            plan.skip(NO_ADDRESS, entry_id)
        elif state == LOCAL:
            plan.skip(HOME_NETWORK, entry_id)
        else:
            candidates.append(entry_id)
    only = set()
    for hook in ONLY_BROWSER:
        only |= hook(db, candidates)
    for entry_id in candidates:
        if entry_id in only:
            plan.skip(BROWSER_ONLY, entry_id)
        elif entry_id in waiting:
            plan.skip(ALREADY_WAITING, entry_id)
        else:
            plan.ids.append(entry_id)
    return plan


def _rows(db: Session, where: Any) -> list[tuple[int, str, str]]:
    return [tuple(row) for row in db.execute(select(Entry.id, Entry.url, Entry.archive_state)
                                             .join(BookmarkList, BookmarkList.id == Entry.list_id)
                                             .where(where, Entry.deleted_at.is_(None),
                                                    BookmarkList.deleted_at.is_(None))
                                             .order_by(Entry.list_id, Entry.position, Entry.id))]


def plan_selection(db: Session, account_id: int, ids: list[int]) -> Plan:
    """A selection (AC-2): at most 1,000; what the account may not edit is skipped like in MARK-19."""
    ids = list(dict.fromkeys(ids))
    if len(ids) > MOST_SELECTED:
        raise error("too_many", f"At most {MOST_SELECTED} entries at once.", 422, fields=["ids"], most=MOST_SELECTED)
    plan = Plan()
    levels: dict[int, str | None] = {}
    found = {row.id: row for row in db.scalars(select(Entry).where(Entry.id.in_(ids)))} if ids else {}
    rows: list[tuple[int, str, str]] = []
    for entry_id in ids:
        entry = found.get(entry_id)
        if entry is None or entry.deleted_at is not None:
            plan.skip(GONE, entry_id)
            continue
        if entry.list_id not in levels:
            row = db.get(BookmarkList, entry.list_id)
            levels[entry.list_id] = (lists.level_of(db, row, account_id)
                                     if row is not None and row.deleted_at is None else None)
        level = levels[entry.list_id]
        if level is None:
            plan.skip(GONE, entry_id)
        elif level == READ:
            plan.skip(READ_ONLY, entry_id)
        else:
            rows.append((entry.id, entry.url, entry.archive_state))
    return _sift(db, plan, rows)


def _editable_below(db: Session, row: BookmarkList, account_id: int) -> list[int]:
    return [child.id for child in lists.below(db, row)
            if lists.level_of(db, child, account_id) in (OWNER, EDIT)]


def plan_list(db: Session, account_id: int, list_id: int, sublists: bool) -> Plan:
    """A list (AC-1): the account must edit it; with ``sublists`` the sublists it may edit too (MARK-22)."""
    row, _level = lists.reach(db, list_id, account_id, EDIT)
    below = _editable_below(db, row, account_id)
    chosen = [row.id, *below] if sublists else [row.id]
    plan = _sift(db, Plan(), _rows(db, Entry.list_id.in_(chosen)))
    plan.has_sublists = bool(below)
    return plan


def plan_all(db: Session, operator_id: int) -> Plan:
    """Every entry of the server outside the trash (AC-3), of the accounts neither blocked nor deleted (EC-8)."""
    return _sift(db, Plan(), _rows(db, Entry.list_id.in_(_reachable(db, operator_id, True))))


def plan_failed(db: Session, operator_id: int) -> Plan:
    """Every entry under "Fehlgeschlagen" (AC-10)."""
    return _sift(db, Plan(), _rows(db, and_(Entry.id.in_(_failed_ids()),
                                            Entry.list_id.in_(_reachable(db, operator_id, True)))))


def from_selection(db: Session, account_id: int, ids: list[int]) -> dict[str, Any]:
    """"Neu archivieren" of the selection (MARK-19 AC-7) as a job, in the answer of ``bulk.run`` (AC-2)."""
    plan = plan_selection(db, account_id, ids)
    job = start(db, account_id, plan, scope="selection")
    done = plan.ids if job is not None else []
    return {"action": "archive", "done": len(done), "ids": done, "skipped": dict(plan.skipped),
            "job": job.id if job is not None else None}


# --- Starting, stopping ----------------------------------------------------------------------------------------------


def start(db: Session, account_id: int, plan: Plan, *, scope: str, wide: bool = False, list_id: int | None = None,
          sublists: bool = False, source_id: int | None = None, key: str = "") -> RearchiveJob | None:
    """A new job over the plan's entries (None: nothing to fetch). The same ``key`` within a day gives the first job
    and makes none (a double click)."""
    with once.held("rearchive", account_id, key) as found:
        before = found()
        if before is not None:
            return db.get(RearchiveJob, before)
        if not plan.ids:
            return None
        job = RearchiveJob(account_id=account_id, wide=wide, scope=scope, list_id=list_id, sublists=sublists,
                           source_id=source_id, total=len(plan.ids), state=RUNNING, created_at=utcnow())
        db.add(job)
        db.flush()
        db.execute(insert(RearchiveItem), [{"job_id": job.id, "entry_id": entry_id, "state": WAITING}
                                           for entry_id in plan.ids])
        db.commit()
        once.remember("rearchive", account_id, key, job.id)
    logger.info("Archive job started job=%s scope=%s entries=%s", job.id, scope, job.total)
    scheduler.wake()
    return job


def _end(db: Session, job: RearchiveJob, reason: str) -> None:
    """Ends a running job (AC-6, EC-8, EC-9): its waiting entries get no version; one being fetched ends normally."""
    if job.state != RUNNING:
        return
    running = select(Entry.id).where(Entry.running_since.is_not(None))
    db.execute(update(RearchiveItem).where(RearchiveItem.job_id == job.id, RearchiveItem.state == WAITING,
                                           RearchiveItem.entry_id.not_in(running))
               .values(state=CANCELLED, done_at=utcnow()))
    job.state = ENDED
    job.end_reason = reason
    job.ended_at = utcnow()


def job_of(db: Session, job_id: int, account: Account, *, operator_may: bool = False) -> RearchiveJob:
    """A job of this account (or, for the operator where allowed, of anyone). Someone who has the job's list answers
    403 (EC-1), anyone else 404: a stranger learns nothing of the job."""
    job = db.get(RearchiveJob, job_id)
    if job is None:
        raise error("not_found", "Not found.", 404)
    if job.account_id != account.id and not (operator_may and account.role == OPERATOR):
        row = db.get(BookmarkList, job.list_id) if job.list_id is not None else None
        if row is not None and row.deleted_at is None and lists.level_of(db, row, account.id) is not None:
            raise error("not_starter", "Only the account that started the job may do that.", 403)
        raise error("not_found", "Not found.", 404)
    return job


def cancel(db: Session, job: RearchiveJob) -> None:
    _end(db, job, "cancelled")
    db.commit()
    logger.info("Archive job cancelled job=%s", job.id)


def close(db: Session, job: RearchiveJob) -> None:
    if job.state == RUNNING:
        raise error("still_running", "The job is still running.", 409)
    job.closed = True
    db.commit()


def retry_job(db: Session, job: RearchiveJob, account_id: int, key: str = "") -> RearchiveJob | None:
    """AC-12: a new job of the old one's failed entries the person may still edit (the operator's: still reaches)."""
    if job.state == RUNNING:
        raise error("still_running", "The job is still running.", 409)
    failed = list(db.scalars(select(RearchiveItem.entry_id).where(RearchiveItem.job_id == job.id,
                                                                    RearchiveItem.state == FAILED)
                             .order_by(RearchiveItem.id)))
    plan = Plan()
    if failed:
        reach = _reachable(db, account_id, job.wide)
        allowed = set(db.scalars(select(Entry.id).join(BookmarkList, BookmarkList.id == Entry.list_id)
                                 .where(Entry.id.in_(failed), Entry.deleted_at.is_(None),
                                        Entry.list_id.in_(reach))))
        for entry_id in failed:
            if entry_id not in allowed:
                plan.skip(NO_RIGHT, entry_id)
        _sift(db, plan, _rows(db, Entry.id.in_(allowed)) if allowed else [])
    made = start(db, account_id, plan, scope="retry", wide=job.wide, source_id=job.id, key=key)
    job.closed = True
    db.commit()
    return made


def retry_entry(db: Session, entry_id: int) -> None:
    """AC-10: a failed entry waits again at once, like "Jetzt archivieren"."""
    entry = db.get(Entry, entry_id)
    if entry is None or db.scalar(_failed_ids().where(Entry.id == entry_id)) is None:
        raise error("not_found", "Not found.", 404)
    entry.archive_due_at = utcnow()
    db.commit()
    scheduler.wake()


# --- Describing ------------------------------------------------------------------------------------------------------


def _counts(db: Session, ids: list[int]) -> dict[int, dict[str, int]]:
    out: dict[int, dict[str, int]] = {job_id: {} for job_id in ids}
    if ids:
        for job_id, state, number in db.execute(select(RearchiveItem.job_id, RearchiveItem.state,
                                                       func.count(RearchiveItem.id))
                                                .where(RearchiveItem.job_id.in_(ids))
                                                .group_by(RearchiveItem.job_id, RearchiveItem.state)):
            out[job_id][state] = number
    return out


def describe(db: Session, jobs: list[RearchiveJob], viewer: Account, *, with_starter: bool = False) \
        -> list[dict[str, Any]]:
    counts = _counts(db, [job.id for job in jobs])
    paused = check_keep.archiving_paused() if any(job.state == RUNNING for job in jobs) else False
    seen = set(lists.visible_ids(db, viewer.id)) if any(job.list_id for job in jobs) else set()
    out = []
    for job in jobs:
        found = counts.get(job.id, {})
        made, failed, skipped = found.get(MADE, 0), found.get(FAILED, 0), found.get(SKIPPED, 0)
        row: dict[str, Any] = {
            "id": job.id, "scope": job.scope, "wide": job.wide, "sublists": job.sublists, "total": job.total,
            "state": job.state, "end_reason": job.end_reason, "made": made, "failed": failed, "skipped": skipped,
            "done": made + failed + skipped, "paused": job.state == RUNNING and paused, "closed": job.closed,
            "created_at": job.created_at.isoformat(), "ended_at": job.ended_at.isoformat() if job.ended_at else None,
            "mine": job.account_id == viewer.id, "list": None,
        }
        if job.list_id is not None and job.list_id in seen:
            list_row = db.get(BookmarkList, job.list_id)
            if list_row is not None:
                row["list"] = {"id": list_row.id, "name": list_row.name}
        if with_starter:
            starter = db.get(Account, job.account_id)
            row["starter"] = lists.person(starter)
        out.append(row)
    return out


def mine(db: Session, account: Account) -> list[dict[str, Any]]:
    """The bar's jobs (AC-7): the person's running ones and the finished ones not closed yet."""
    jobs = list(db.scalars(select(RearchiveJob).where(RearchiveJob.account_id == account.id,
                                                      or_(RearchiveJob.state == RUNNING,
                                                          RearchiveJob.closed.is_(False)))
                           .order_by(RearchiveJob.id)))
    return describe(db, jobs, account)


def running_jobs(db: Session, operator: Account) -> list[dict[str, Any]]:
    """The card "Archiv verwalten" (operator): every running job, with its starter."""
    jobs = list(db.scalars(select(RearchiveJob).where(RearchiveJob.state == RUNNING).order_by(RearchiveJob.id)))
    return describe(db, jobs, operator, with_starter=True)


# --- The queue (AC-9, AC-10, EC-2) ------------------------------------------------------------------------------------


def _job_waiting() -> Select[Any]:
    return (select(RearchiveItem.entry_id).join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
            .where(RearchiveJob.state == RUNNING, RearchiveItem.state.in_((WAITING, SAVING))))


def _failed_ids() -> Select[Any]:
    """The entries whose last archive copy failed and that wait for nothing, of accounts neither blocked nor deleted
    (AC-10: nothing under "Fehlgeschlagen" that "Erneut versuchen" may not fetch)."""
    out = select(Account.id).where(or_(Account.deleted_at.is_not(None), Account.blocked_at.is_not(None)))
    return (select(Entry.id).join(BookmarkList, BookmarkList.id == Entry.list_id)
            .where(Entry.archive_state == "failed", Entry.archive_due_at.is_(None), Entry.deleted_at.is_(None),
                   BookmarkList.deleted_at.is_(None), BookmarkList.owner_id.not_in(out),
                   Entry.id.not_in(_job_waiting())))


def _version_counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return dict(db.execute(select(Version.entry_id, func.count(Version.id)).where(Version.entry_id.in_(ids))
                           .group_by(Version.entry_id)).all())


def queue(db: Session, operator: Account, limits: dict[str, int]) -> dict[str, Any]:
    """The three sections with their numbers and their first rows, and how many other checks run beside them."""
    seen = set(lists.visible_ids(db, operator.id))
    alive = and_(Entry.deleted_at.is_(None), BookmarkList.deleted_at.is_(None))
    job_waiting = _job_waiting()
    archive_due = and_(Entry.archive_due_at.is_not(None), Entry.url != "")
    base = select(Entry).join(BookmarkList, BookmarkList.id == Entry.list_id).where(alive)

    # A retry of a first copy due only later is no archive copy running now (a watcher's fetch, say).
    running_where = and_(Entry.running_since.is_not(None),
                         or_(and_(archive_due, Entry.archive_due_at <= utcnow()), Entry.id.in_(job_waiting)))
    running_count = db.scalar(select(func.count()).select_from(base.where(running_where).subquery())) or 0
    running = list(db.scalars(base.where(running_where).order_by(Entry.running_since)
                              .limit(limits["running"])))

    waiting_a = and_(archive_due, Entry.running_since.is_(None))
    waiting_b = and_(Entry.archive_due_at.is_(None), Entry.running_since.is_(None), Entry.id.in_(job_waiting))
    count_a = db.scalar(select(func.count()).select_from(base.where(waiting_a).subquery())) or 0
    count_b = db.scalar(select(func.count()).select_from(base.where(waiting_b).subquery())) or 0
    waiting = list(db.scalars(base.where(waiting_a).order_by(Entry.archive_due_at, Entry.id)
                              .limit(limits["waiting"])))
    room = limits["waiting"] - len(waiting)
    job_rows: list[tuple[Entry, datetime]] = []
    if room > 0:
        first_item = (select(RearchiveItem.entry_id, func.min(RearchiveItem.id).label("item"),
                             func.min(RearchiveJob.created_at).label("since"))
                      .join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                      .where(RearchiveJob.state == RUNNING, RearchiveItem.state == WAITING)
                      .group_by(RearchiveItem.entry_id).subquery())
        job_rows = [(entry, since) for entry, since in db.execute(
            select(Entry, first_item.c.since).join(first_item, first_item.c.entry_id == Entry.id)
            .join(BookmarkList, BookmarkList.id == Entry.list_id)
            .where(alive, Entry.archive_due_at.is_(None), Entry.running_since.is_(None))
            .order_by(first_item.c.item).limit(room))]

    failed_count = db.scalar(select(func.count()).select_from(_failed_ids().subquery())) or 0
    failed = list(db.scalars(select(Entry).where(Entry.id.in_(_failed_ids())).order_by(Entry.id.desc())
                             .limit(limits["failed"])))

    shown_ids = [entry.id for entry in [*running, *waiting, *failed]] + [entry.id for entry, _ in job_rows]
    counts = _version_counts(db, shown_ids)
    last_items = dict(db.execute(select(RearchiveItem.entry_id, func.max(RearchiveItem.id))
                                 .where(RearchiveItem.entry_id.in_(shown_ids)).group_by(RearchiveItem.entry_id))
                      .all()) if shown_ids else {}
    last_states = dict(db.execute(select(RearchiveItem.id, RearchiveItem.state)
                                  .where(RearchiveItem.id.in_(list(last_items.values())))).all()) if last_items else {}

    def kind_of(entry: Entry, job: bool) -> str:
        if job:
            return "job"
        return "first" if not counts.get(entry.id) else "manual"

    def row(entry: Entry, kind: str, at: datetime | None, reason: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {"entry_id": entry.id, "host": entry.host, "kind": kind,
                               "at": at.isoformat() if at else None, "reason": reason}
        # EC-2: title, address and list only where the operator has the entry himself.
        if entry.list_id in seen:
            out.update(title=entries.shown_title(entry), url=entry.url, list_id=entry.list_id)
        return out

    running_rows = [row(entry, kind_of(entry, entry.archive_due_at is None), entry.running_since)
                    for entry in running]
    waiting_rows = [row(entry, kind_of(entry, False), entry.archive_due_at,
                        entry.archive_error if entry.archive_state == "failed" else "") for entry in waiting]
    waiting_rows += [row(entry, "job", since) for entry, since in job_rows]
    failed_rows = [row(entry, "job" if last_states.get(last_items.get(entry.id, -1)) == FAILED
                       else kind_of(entry, False), None, entry.archive_error or "no_answer") for entry in failed]
    busy = db.scalar(select(func.count(Entry.id)).where(Entry.running_since.is_not(None))) or 0
    return {
        "running": {"count": running_count, "rows": running_rows},
        "waiting": {"count": count_a + count_b, "rows": waiting_rows},
        "failed": {"count": failed_count, "rows": failed_rows},
        "checks": max(0, busy - running_count),
    }


# --- The scheduler's duty (AC-5, AC-8, EC-3 to EC-6, EC-10) -----------------------------------------------------------


def _finish(db: Session) -> None:
    """Running jobs without anything left to do are done."""
    open_jobs = select(RearchiveItem.job_id).where(RearchiveItem.state.in_((WAITING, SAVING)))
    for job in db.scalars(select(RearchiveJob).where(RearchiveJob.state == RUNNING,
                                                     RearchiveJob.id.not_in(open_jobs))):
        job.state = DONE
        job.ended_at = utcnow()
        logger.info("Archive job done job=%s", job.id)


def _tidy() -> None:
    """Before a round: what may no longer be fetched is skipped (EC-3, EC-8); a saving cut short by an error is
    failed; what an ended job left behind is cancelled; jobs with nothing left are done."""
    with SessionLocal() as db:
        changed = False
        now = utcnow()
        for job in db.scalars(select(RearchiveJob).where(RearchiveJob.state == RUNNING)):
            reach = _reachable(db, job.account_id, job.wide)
            found = db.execute(
                select(RearchiveItem.id, Entry.deleted_at, BookmarkList.deleted_at, Entry.url, Entry.archive_state,
                       Entry.list_id.in_(reach))
                .join(Entry, Entry.id == RearchiveItem.entry_id)
                .join(BookmarkList, BookmarkList.id == Entry.list_id)
                .where(RearchiveItem.job_id == job.id, RearchiveItem.state == WAITING,
                       Entry.running_since.is_(None),
                       or_(Entry.deleted_at.is_not(None), BookmarkList.deleted_at.is_not(None), Entry.url == "",
                           Entry.archive_state == LOCAL, Entry.list_id.not_in(reach)))).all()
            for item_id, entry_gone, list_gone, url, state, reached in found:
                reason = (GONE if entry_gone or list_gone else NO_ADDRESS if not url
                          else HOME_NETWORK if state == LOCAL else NO_RIGHT if not reached else GONE)
                db.execute(update(RearchiveItem).where(RearchiveItem.id == item_id)
                           .values(state=SKIPPED, reason=reason, done_at=now))
                changed = True
        stuck = db.execute(select(RearchiveItem, Entry.id).join(Entry, Entry.id == RearchiveItem.entry_id)
                           .where(RearchiveItem.state == SAVING, Entry.running_since.is_(None))).all()
        for item, entry_id in stuck:
            later = db.scalar(select(Version.id).where(Version.entry_id == entry_id,
                                                       Version.created_at >= item.done_at).limit(1)) \
                if item.done_at else None
            item.state, item.reason = (MADE, "") if later else (FAILED, "not_saved")
            changed = True
        left = db.scalars(select(RearchiveItem).join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                          .join(Entry, Entry.id == RearchiveItem.entry_id)
                          .where(RearchiveJob.state != RUNNING, RearchiveItem.state == WAITING,
                                 Entry.running_since.is_(None))).all()
        for item in left:
            item.state = CANCELLED
            item.done_at = now
            changed = True
        _finish(db)
        if changed or db.dirty:
            db.commit()


def resume() -> None:
    """At the start (AC-11): a version whose writing a restart cut short is fetched again; one that was written before
    the restart counts as made, so nothing is archived twice."""
    with SessionLocal() as db:
        for item in db.scalars(select(RearchiveItem).where(RearchiveItem.state == SAVING)):
            written = db.scalar(select(Version.id).where(Version.entry_id == item.entry_id,
                                                         Version.created_at >= item.done_at).limit(1)) \
                if item.done_at else None
            if written:
                item.state, item.reason = MADE, ""
            else:
                item.state, item.done_at = WAITING, None
        db.commit()


class RearchiveDuty:
    """The jobs' fetches: after every other duty, at most half of "Abrufe gleichzeitig" (``low``)."""

    name = "rearchive"
    low = True

    def due(self, db: Session, now: datetime) -> list[tuple[int, datetime]]:
        _tidy()
        if check_keep.archiving_paused():
            return []  # EC-4: held until there is room
        # A session of its own: the round's began before ``_tidy`` skipped what may no longer be fetched.
        with SessionLocal() as fresh:
            return self._first(fresh)

    def _first(self, db: Session) -> list[tuple[int, datetime]]:
        """The next entry of each job and website, the jobs taking turns (the older first, EC-10)."""
        groups = (select(RearchiveItem.job_id.label("job_id"), func.min(RearchiveItem.id).label("item"))
                  .join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                  .join(Entry, Entry.id == RearchiveItem.entry_id)
                  .where(RearchiveJob.state == RUNNING, RearchiveItem.state == WAITING)
                  .group_by(RearchiveItem.job_id, Entry.host)).subquery()
        turns = select(groups.c.job_id, groups.c.item,
                       func.row_number().over(partition_by=groups.c.job_id, order_by=groups.c.item).label("turn")) \
            .subquery()
        first = (select(turns.c.job_id, turns.c.item, turns.c.turn)
                 .order_by(turns.c.turn, turns.c.job_id).limit(LOOK_AHEAD)).subquery()
        found = db.execute(select(RearchiveItem.entry_id, RearchiveJob.created_at)
                           .join(first, first.c.item == RearchiveItem.id)
                           .join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                           .order_by(first.c.turn, first.c.job_id)).all()
        out: dict[int, datetime] = {}
        for entry_id, at in found:
            out.setdefault(entry_id, at)
        if ONLY_BROWSER and out:
            only: set[int] = set()
            for hook in ONLY_BROWSER:
                only |= hook(db, list(out))
            if only:
                db.execute(update(RearchiveItem).where(RearchiveItem.entry_id.in_(only),
                                                       RearchiveItem.state == WAITING)
                           .values(state=SKIPPED, reason=BROWSER_ONLY, done_at=utcnow()))
                db.commit()
                out = {key: value for key, value in out.items() if key not in only}
        return list(out.items())

    def wants(self, db: Session, entry: Entry, now: datetime) -> scheduler.Want | None:
        if not entry.url or entry.archive_state == LOCAL or check_keep.archiving_paused():
            return None
        waiting = db.scalar(select(RearchiveItem.id).join(RearchiveJob, RearchiveJob.id == RearchiveItem.job_id)
                            .where(RearchiveItem.entry_id == entry.id, RearchiveItem.state == WAITING,
                                   RearchiveJob.state == RUNNING).limit(1))
        if waiting is None:
            return None
        # AC-8: the watchers judge this fetch like any other (this duty comes before theirs).
        for row in db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry.id,
                                                         EntryWatcher.paused_at.is_(None),
                                                         EntryWatcher.next_check_at.is_not(None))):
            if row.next_check_at > now:
                row.next_check_at = now
                row.asked = True
        return scheduler.Want(browser=entry.always_browser, shot=True)

    def done(self, db: Session, entry: Entry, job: scheduler.Job) -> None:
        page = job.page
        assert page is not None
        items = list(db.scalars(select(RearchiveItem).where(RearchiveItem.entry_id == entry.id,
                                                            RearchiveItem.state == WAITING)))
        if not items:
            return
        now = utcnow()
        if page.ok and page.state != LOCAL:
            job.want_version(MANUAL)
            for item in items:
                item.state = SAVING
                item.done_at = now
            job.after.append(_after)
            return
        # EC-6: a failed fetch is not tried again in this job; the entry shows it like "Jetzt archivieren" would.
        reason = "local" if page.state == LOCAL else (page.error or "no_answer")
        for item in items:
            item.state = FAILED
            item.reason = reason[:40]
            item.done_at = now
        if "archive" not in job.wants:
            entry.archive_state = "failed"
            entry.archive_error = reason
        if page.status in fetcher.BLOCKED_CODES:
            self._refused(db, entry, [item.job_id for item in items], now)
        db.flush()
        _finish(db)

    @staticmethod
    def _refused(db: Session, entry: Entry, job_ids: list[int], now: datetime) -> None:
        """EC-6: the website refused; the jobs' other entries of it fail at once ("blocked"), each showing it under
        "Fehlgeschlagen", instead of waiting out the website's ever longer pause one by one."""
        same = select(Entry.id).where(Entry.host == entry.host, Entry.id != entry.id, Entry.running_since.is_(None),
                                      Entry.deleted_at.is_(None))
        left = list(db.scalars(select(RearchiveItem.entry_id).where(RearchiveItem.job_id.in_(job_ids),
                                                                   RearchiveItem.state == WAITING,
                                                                   RearchiveItem.entry_id.in_(same))))
        if not left:
            return
        db.execute(update(RearchiveItem).where(RearchiveItem.job_id.in_(job_ids), RearchiveItem.state == WAITING,
                                               RearchiveItem.entry_id.in_(left))
                   .values(state=FAILED, reason=BLOCKED, done_at=now))
        db.execute(update(Entry).where(Entry.id.in_(left), Entry.archive_due_at.is_(None))
                   .values(archive_state="failed", archive_error=BLOCKED))

    def next_at(self, db: Session) -> datetime | None:
        return None


def _after(db: Session, entry: Entry, job: scheduler.Job) -> None:
    items = list(db.scalars(select(RearchiveItem).where(RearchiveItem.entry_id == entry.id,
                                                        RearchiveItem.state == SAVING)))
    for item in items:
        if job.made is not None:
            item.state, item.reason = MADE, ""
        elif job.full:
            item.state, item.done_at = WAITING, None  # EC-4: waits until there is room
        else:
            item.state, item.reason = FAILED, "not_saved"
    db.flush()
    _finish(db)


def _place_duty() -> None:
    """Before the watchers' duty, so a job's fetch makes the entry's watchers due first (AC-8)."""
    duty = RearchiveDuty()
    names = [each.name for each in scheduler.DUTIES]
    at = names.index(watchers.WatchDuty.name) if watchers.WatchDuty.name in names else len(names)
    scheduler.DUTIES.insert(at, duty)


_place_duty()
scheduler.ON_START.append(resume)


# --- Accounts and backups (EC-8, EC-9) -------------------------------------------------------------------------------


def _out(db: Session, account_id: int) -> None:
    """EC-8: the jobs of an account that is shut out end like "Abbrechen"."""
    for job in db.scalars(select(RearchiveJob).where(RearchiveJob.account_id == account_id,
                                                     RearchiveJob.state == RUNNING)):
        _end(db, job, "account")
    db.commit()  # called after the block's commit


def _purged(db: Session, account_id: int) -> None:
    db.execute(delete(RearchiveJob).where(RearchiveJob.account_id == account_id))


account_cleanup.on_out(_out)
account_cleanup.on_purged(_purged)


@backup_hooks.after_restore_step
def _after_restore(connection: Any, _archive: Any) -> None:
    """EC-9: running jobs of a restored backup count as ended ("unterbrochen durch Wiederherstellen"), so nothing is
    fetched by the thousand unexpectedly."""
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "rearchive_jobs" not in tables:
        return
    when = utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")
    connection.execute("UPDATE rearchive_jobs SET state = ?, end_reason = 'restored', ended_at = ? WHERE state = ?",
                       (ENDED, when, RUNNING))
    connection.execute("UPDATE rearchive_items SET state = ? WHERE state IN (?, ?) AND job_id IN "
                       "(SELECT id FROM rearchive_jobs WHERE end_reason = 'restored')", (CANCELLED, WAITING, SAVING))
