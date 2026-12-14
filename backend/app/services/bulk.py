"""Several entries at once (MARK-19): move, tags, trash, back from the trash ("Rückgängig"), archive again and the
colour and symbol (``look``, MARK-35 AC-6).

Each entry is checked and changed on its own (EC-1, EC-2): what the account may not change, what is gone or would
break a rule stays as it is and counts as skipped with its reason; the rest is changed. Each entry is changed in its
own savepoint, so an entry is changed wholly or not at all (EC-6). The same ``key`` again within a day gives the first
answer and changes nothing (EC-5).

Reasons for skipping: ``read_only`` (only "Lesen"), ``not_own`` (moving out of a list of somebody else, MARK-3 B33),
``in_target`` (already in the target list, or the same link is there, EC-3), ``too_many_tags`` (EC-4), ``gone`` (no
longer there, EC-2), ``duplicate`` (back from the trash while the same link lies in the list again, EC-9). "Neu
archivieren" becomes a job of MARK-36 (``rearchive.from_selection``) with that feature's reasons.
"""

from __future__ import annotations

import itertools
import logging
import threading
from typing import Any

from sqlalchemy.orm import Session

from ..errors import error
from ..models import utcnow
from ..models_entries import Entry
from ..models_lists import EDIT, OWNER, READ, BookmarkList
from . import entries, lists, once

logger = logging.getLogger(__name__)

ACTIONS = ("move", "tags", "trash", "restore", "archive", "look")
MODES = ("add", "replace")
MOST = 1000

_answers: dict[int, dict[str, Any]] = {}
_counter = itertools.count(1)
_lock = threading.Lock()


def _level(db: Session, entry: Entry, account_id: int, cache: dict[int, tuple[BookmarkList | None, str | None]]) \
        -> tuple[BookmarkList | None, str | None]:
    if entry.list_id not in cache:
        row = db.get(BookmarkList, entry.list_id)
        level = lists.level_of(db, row, account_id) if row is not None and row.deleted_at is None else None
        cache[entry.list_id] = (row, level)
    return cache[entry.list_id]


def run(db: Session, account_id: int, *, action: str, ids: list[int], target: int | None = None,
        tags: list[str] | None = None, mode: str = "add", color: str | None = None, symbol: str | None = None,
        key: str = "") -> dict[str, Any]:
    if action not in ACTIONS or mode not in MODES:
        raise error("invalid_input", "The input is not valid.", 422, fields=["action", "mode"])
    if len(ids) > MOST:
        raise error("too_many", f"At most {MOST} entries at once.", 422, fields=["ids"], most=MOST)
    with once.held("bulk", account_id, key) as found:
        before = found()
        if before is not None:
            with _lock:
                kept = _answers.get(before)
            if kept is not None:
                return kept
        answer = _run(db, account_id, action=action, ids=list(dict.fromkeys(ids)), target=target, tags=tags,
                      mode=mode, color=color, symbol=symbol)
        if key:
            number = next(_counter)
            with _lock:
                _answers[number] = answer
                # Keep the memory small: the oldest answers go first.
                for old in sorted(_answers)[:-500]:
                    _answers.pop(old, None)
            once.remember("bulk", account_id, key, number)
    return answer


def _run(db: Session, account_id: int, *, action: str, ids: list[int], target: int | None,
         tags: list[str] | None, mode: str, color: str | None = None, symbol: str | None = None) -> dict[str, Any]:
    if action == "archive":
        # MARK-36 AC-2: archiving again is a job, throttled, with progress and a way to stop it.
        from . import rearchive

        return rearchive.from_selection(db, account_id, ids)
    target_row: BookmarkList | None = None
    names: list[str] = []
    if action == "move":
        if target is None:
            raise error("invalid_input", "The input is not valid.", 422, fields=["target"])
        target_row, _level_found = lists.reach(db, target, account_id, EDIT)
    if action == "tags":
        # A tag too long or too many at once is refused before anything changes (EC-4).
        names = entries.clean_tags(tags or [])
    look: dict[str, str] = {}
    if action == "look":
        # A wrong colour or symbol is refused before anything changes (MARK-35 EC-2); at least one of them.
        if color is None and symbol is None:
            raise error("invalid_input", "The input is not valid.", 422, fields=["color", "symbol"])
        if color is not None:
            look["color"] = entries.clean_color(color)
        if symbol is not None:
            look["symbol"] = entries.clean_symbol(symbol)
    restorable = set(lists.visible_ids(db, account_id, editable=True)) if action == "restore" else set()
    cache: dict[int, tuple[BookmarkList | None, str | None]] = {}
    done: list[int] = []
    skipped: dict[str, list[int]] = {}

    def skip(reason: str, entry_id: int) -> None:
        skipped.setdefault(reason, []).append(entry_id)

    for entry_id in ids:
        entry = db.get(Entry, entry_id)
        if entry is None:
            skip("gone", entry_id)
            continue
        if action == "restore":
            if entry.deleted_at is None or entry.list_id not in restorable:
                skip("gone", entry_id)
                continue
            if entries.duplicate_in(db, entry.list_id, entry.url_key) is not None:
                skip("duplicate", entry_id)
                continue
            with db.begin_nested():
                entry.deleted_at = None
                entry.deleted_by = None
                entry.deleted_via = None
                entry.updated_at = utcnow()
            done.append(entry_id)
            continue
        row, level = _level(db, entry, account_id, cache)
        if entry.deleted_at is not None or row is None or level is None:
            skip("gone", entry_id)
            continue
        if level == READ:
            skip("read_only", entry_id)
            continue
        if action == "move":
            assert target_row is not None
            if level != OWNER or row.owner_id != account_id:
                skip("not_own", entry_id)
                continue
            if entry.list_id == target_row.id or entries.duplicate_in(db, target_row.id, entry.url_key) is not None:
                skip("in_target", entry_id)
                continue
            with db.begin_nested():
                entry.list_id = target_row.id
                entry.updated_at = utcnow()
                if entry.follows_default:
                    entries.follow_defaults(db, entry, target_row)
                db.flush()
        elif action == "tags":
            now = entries.tag_names(entry)
            wanted = list(names) if mode == "replace" else _merged(now, names)
            if len(wanted) > entries.TAGS_MOST:
                skip("too_many_tags", entry_id)
                continue
            with db.begin_nested():
                entries.set_tags_of(db, entry, wanted)
                entry.updated_at = utcnow()
        elif action == "look":
            with db.begin_nested():
                # No ``updated_at``: a mark is no change of the entry (MARK-35 EC-4, review B1).
                for field, value in look.items():
                    setattr(entry, field, value)
        elif action == "trash":
            with db.begin_nested():
                entry.deleted_at = utcnow()
                entry.deleted_by = account_id
                entry.deleted_via = None
        done.append(entry_id)
    db.commit()
    logger.info("Entries changed at once action=%s done=%d skipped=%d", action, len(done),
                sum(len(found) for found in skipped.values()))
    return {"action": action, "done": len(done), "ids": done,
            "skipped": {reason: found for reason, found in skipped.items()}}


def _merged(now: list[str], added: list[str]) -> list[str]:
    from .folding import fold

    seen = {fold(name) for name in now}
    out = list(now)
    for name in added:
        if fold(name) not in seen:
            seen.add(fold(name))
            out.append(name)
    return out


def forget() -> None:
    """The tests."""
    with _lock:
        _answers.clear()
