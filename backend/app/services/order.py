"""MARK-28: the own order of a list ("Eigene Reihenfolge").

Every entry has a ``position``; smallest first, ties newest first. A new entry and one that comes into a list from
elsewhere gets a place above the top (AC-8), set here for every way in (saving, moving, copying, import, uploads,
feeds) by the mapper's events, so no feature has to think of it. Moving one or several entries gives only them new
places between their new neighbours (EC-6); when two neighbours lie too close, the list is numbered anew once.
An entry going into the trash remembers its neighbours and its place; back, it takes its old place while they are
there (EC-7). Entries trashed in one go (one request: a selection, the extension) remember the neighbours that stay,
not each other, so back together, in any order, they stand as before.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy import event, func, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, object_session

from ..db import MIGRATIONS
from ..errors import error
from ..models_entries import Entry
from . import lists

logger = logging.getLogger("nexmark.order")

#: Closer than this, two places count as one and the list is numbered anew.
TIGHT = 1e-6
#: The space between places when the list is numbered anew.
STEP = 1.0
CUSTOM = "custom"

_moving = threading.Lock()


def _live(list_id: int) -> Any:
    return (Entry.__table__.c.list_id == list_id) & Entry.__table__.c.deleted_at.is_(None)


def _top(connection: Connection, target: Entry) -> float:
    """A place above every entry of the target's list; several in one flush each one above the last."""
    session = object_session(target)
    tops: dict[int, float] = session.info.setdefault("order_tops", {}) if session is not None else {}
    if target.list_id in tops:
        found = tops[target.list_id]
    else:
        table = Entry.__table__
        found = connection.execute(select(func.min(table.c.position)).where(_live(target.list_id),
                                                                            table.c.id != (target.id or 0))).scalar()
        found = float(found) if found is not None else STEP
    place = found - STEP
    tops[target.list_id] = place
    return place


@event.listens_for(Entry, "before_insert")
def _place_new(_mapper: Any, connection: Connection, target: Entry) -> None:
    if target.position is None:
        target.position = _top(connection, target)


@event.listens_for(Entry, "before_update")
def _place_changed(_mapper: Any, connection: Connection, target: Entry) -> None:
    from sqlalchemy import inspect

    state = inspect(target)
    moved = state.attrs.list_id.history
    if moved.deleted and moved.added and moved.deleted[0] != moved.added[0] and target.deleted_at is None:
        target.position = _top(connection, target)
        return
    gone = state.attrs.deleted_at.history
    if not gone.has_changes():
        return
    before = gone.deleted[0] if gone.deleted else None
    if before is None and target.deleted_at is not None:
        target.trash_place = _neighbours(connection, target, _trashing(target))
    elif before is not None and target.deleted_at is None:
        target.position = _back_place(connection, target)
        target.trash_place = ""


def _ordered(connection: Connection, list_id: int, without: int | None = None) -> list[tuple[int, float]]:
    table = Entry.__table__
    query = select(table.c.id, table.c.position).where(_live(list_id))
    if without is not None:
        query = query.where(table.c.id != without)
    return [(row[0], float(row[1])) for row in connection.execute(
        query.order_by(table.c.position, table.c.id.desc()))]


def _trashing(target: Entry) -> set[int]:
    """The entries going into the trash with this one: in this flush, and earlier in the same transaction."""
    session = object_session(target)
    if session is None:
        return set()
    from sqlalchemy import inspect

    together: set[int] = session.info.setdefault("order_trashed", set())
    for each in session.dirty:
        if isinstance(each, Entry) and each.id is not None and each.deleted_at is not None:
            history = inspect(each).attrs.deleted_at.history
            if history.added and not (history.deleted and history.deleted[0] is not None):
                together.add(each.id)
    together.add(target.id)
    return together


@event.listens_for(Session, "before_commit")
def _neighbours_of_the_group(session: Session) -> None:
    """Several trashed in one go: each remembers the nearest entries that stay, which only the end of the go knows
    (the first of a selection is trashed before the others)."""
    together = session.info.get("order_trashed") or set()
    if len(together) < 2:
        return
    session.flush()
    table = Entry.__table__
    for entry_id in sorted(together):
        entry = session.get(Entry, entry_id)
        if entry is None or entry.deleted_at is None or entry.list_id is None:
            continue
        staying = session.execute(select(table.c.id, table.c.position).where(_live(entry.list_id))
                                  .order_by(table.c.position, table.c.id.desc())).all()
        mine = (float(entry.position or 0.0), -entry.id)
        above = below = ""
        for other_id, place in staying:
            if (float(place), -other_id) < mine:
                above = str(other_id)
            else:
                below = str(other_id)
                break
        entry.trash_place = f"{above},{below},{mine[0]!r}"
    session.info.pop("order_trashed", None)


@event.listens_for(Session, "after_transaction_end")
def _forget_trashed(session: Session, transaction: Any) -> None:
    # Only the outer transaction: the savepoints of a selection (``begin_nested`` per entry) end in between.
    if transaction.parent is None:
        session.info.pop("order_trashed", None)


def _neighbours(connection: Connection, target: Entry, together: set[int]) -> str:
    """``above,below,place``: the nearest entries that stay in the list (not those trashed in the same go) and the
    place it had."""
    found = [(entry_id, place) for entry_id, place in _ordered(connection, target.list_id)
             if entry_id == target.id or entry_id not in together]
    ids = [entry_id for entry_id, _place in found]
    if target.id not in ids:
        return ""
    at = ids.index(target.id)
    above = str(ids[at - 1]) if at > 0 else ""
    below = str(ids[at + 1]) if at + 1 < len(ids) else ""
    return f"{above},{below},{float(target.position or 0.0)!r}"


def _back_place(connection: Connection, target: Entry) -> float:
    """EC-7: back at its old place when both old neighbours are still in the list (an edge counts as there), that is
    right below the one above; else on top."""
    found = _ordered(connection, target.list_id, without=target.id)
    if not target.trash_place or not found:
        return _top(connection, target)
    above_raw, below_raw, *rest = (target.trash_place.split(",") + [""])[:3]
    above = int(above_raw) if above_raw else None
    below = int(below_raw) if below_raw else None
    old = float(rest[0]) if rest and rest[0] else None
    places = dict(found)
    if (above is not None and above not in places) or (below is not None and below not in places):
        return _top(connection, target)
    # Its old place, while it still lies between the two (entries trashed with it may be back already).
    if old is not None and old not in places.values() and (above is None or places[above] < old) \
            and (below is None or old < places[below]):
        return old
    if above is None:
        return _top(connection, target)
    ids = [entry_id for entry_id, _place in found]
    at = ids.index(above)
    low = places[above]
    high = places[ids[at + 1]] if at + 1 < len(ids) else low + 2 * STEP
    middle = (low + high) / 2
    return middle if low < middle < high else low


@event.listens_for(Session, "after_flush")
def _forget_tops(session: Session, _context: Any) -> None:
    session.info.pop("order_tops", None)


def place(db: Session, list_id: int, account_id: int, raw_ids: Any, raw_after: Any) -> dict[str, Any]:
    """AC-5, AC-6: put the entries ``ids`` (in their order in the list) right below ``after`` (null: on top). Only the
    moved entries get new places; ``after`` "end" puts them last (Alt+End, AC-6); ``read_only`` 403 for "Lesen"
    (EC-1)."""
    lists.reach(db, list_id, account_id, lists.EDIT)
    if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > 1000 \
            or not all(isinstance(each, int) and not isinstance(each, bool) for each in raw_ids):
        raise error("invalid_input", "The input is not valid.", 422, fields=["ids"])
    if raw_after is not None and raw_after != "end" and (not isinstance(raw_after, int) or isinstance(raw_after, bool)):
        raise error("invalid_input", "The input is not valid.", 422, fields=["after"])
    with _moving:
        connection = db.connection()
        found = _ordered(connection, list_id)
        places = dict(found)
        wanted = set(raw_ids)
        moving = [entry_id for entry_id, _place in found if entry_id in wanted]
        if not moving:
            raise error("not_found", "Not found.", 404)
        rest = [entry_id for entry_id, _place in found if entry_id not in wanted]
        if raw_after == "end":
            raw_after = rest[-1] if rest else None
        if raw_after is not None and (raw_after not in places or raw_after in wanted):
            raise error("invalid_input", "The input is not valid.", 422, fields=["after"])
        at = rest.index(raw_after) + 1 if raw_after is not None else 0
        low = places[rest[at - 1]] if at > 0 else None
        high = places[rest[at]] if at < len(rest) else None
        count = len(moving)
        if low is None and high is None:
            low, high = 0.0, (count + 1) * STEP
        elif low is None:
            low = high - (count + 1) * STEP  # type: ignore[operator]
        elif high is None:
            high = low + (count + 1) * STEP
        step = (high - low) / (count + 1)  # type: ignore[operator]
        tried = [low + step * (index + 1) for index in range(count)]  # type: ignore[operator]
        if step < TIGHT or any(not low < value < high for value in tried) or len(set(tried)) < count:  # type: ignore[operator]
            whole = rest[:at] + moving + rest[at:]
            new = {entry_id: index * STEP for index, entry_id in enumerate(whole)}
            logger.info("Order numbered anew list=%s entries=%s", list_id, len(whole))
        else:
            new = dict(zip(moving, tried, strict=True))
        table = Entry.__table__
        for entry_id, value in new.items():
            if places.get(entry_id) != value:
                connection.execute(update(table).where(table.c.id == entry_id).values(position=value))
        db.commit()
    logger.info("Entries placed list=%s moved=%s", list_id, count)
    return {"moved": moving}


def _positions_for_older_entries(connection: Any) -> None:
    """Entries saved before the own order existed stand as "Neueste" shows them."""
    from sqlalchemy import text

    connection.execute(text("UPDATE entries SET position = ranked.place FROM (SELECT id, -1.0 * ROW_NUMBER() OVER "
                            "(PARTITION BY list_id ORDER BY created_at, id) AS place FROM entries) AS ranked "
                            "WHERE ranked.id = entries.id"))


MIGRATIONS["entries.position"] = _positions_for_older_entries
