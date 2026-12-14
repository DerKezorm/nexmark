"""Pinning entries and the home page (MARK-21).

**Pinning** is personal (AC-2): ``entry_pins`` holds one row per account and entry, whoever else sees it. Any entry the
account sees may be pinned, "Lesen" too (AC-1). Pinning twice keeps one row (EC-5). Rows show only while the entry is
out of the trash in a list the account still sees (EC-1); moving keeps it (EC-4). Every row and entry says ``pinned``
(``entries.ROW_EXTRA``), the lists filter by it (``entries.EXTRA_FILTERS["pinned"]``, AC-3).

**The home page** (``GET /api/home``): the account's sections in their order (``home_layouts``, default
``pinned``, ``changed``, ``recent``, AC-4), each with up to ``SHOWN`` entries as the lists show them and the number
there are: pinned by the newest pin (AC-5), newest saved (AC-6), newest change by ``last_change_at`` with its sentence
(AC-7, B407), a list's newest (AC-8). A list the account no longer sees is left out without an error and comes back
with the list (EC-2). ``PUT /api/home/layout`` keeps the sections for the account on the server (AC-9, AC-10).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import error
from ..models import utcnow
from ..models_entries import Entry
from ..models_home import EntryPin, HomeLayout
from ..models_lists import BookmarkList
from . import account_cleanup, entries, lists

logger = logging.getLogger(__name__)

DEFAULT = ["pinned", "changed", "recent"]
FIXED = ("pinned", "changed", "recent")
SHOWN = 6
#: At most so many sections (the three fixed ones and lists).
SECTIONS_MOST = 30


# --- Pinning (AC-1, AC-2, EC-5) --------------------------------------------------------------------------------------


def pin(db: Session, entry_id: int, account_id: int) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account_id)
    if db.scalar(select(EntryPin.id).where(EntryPin.account_id == account_id, EntryPin.entry_id == entry.id)) is None:
        db.add(EntryPin(account_id=account_id, entry_id=entry.id, pinned_at=utcnow()))
        try:
            db.commit()
        except IntegrityError:
            # Two clicks at once: the other one pinned it already (EC-5).
            db.rollback()
        logger.info("Entry pinned entry=%s", entry.id)
    return {"pinned": True}


def unpin(db: Session, entry_id: int, account_id: int) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account_id)
    db.execute(delete(EntryPin).where(EntryPin.account_id == account_id, EntryPin.entry_id == entry.id))
    db.commit()
    return {"pinned": False}


def _row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    pinned = set(db.scalars(select(EntryPin.entry_id).where(EntryPin.account_id == account_id,
                                                            EntryPin.entry_id.in_([entry.id for entry in found]))))
    return {entry.id: {"pinned": entry.id in pinned} for entry in found}


def _pinned_filter(_db: Session, account_id: int) -> Any:
    return exists().where(EntryPin.entry_id == Entry.id, EntryPin.account_id == account_id)


entries.ROW_EXTRA.append(_row_extra)
entries.EXTRA_FILTERS["pinned"] = _pinned_filter


# --- The home page (AC-4 to AC-10, EC-2, EC-3) ---------------------------------------------------------------------


def layout(db: Session, account_id: int) -> list[str]:
    row = db.get(HomeLayout, account_id)
    return list(row.sections) if row is not None else list(DEFAULT)


def _list_id(key: str) -> int | None:
    if not key.startswith("list:"):
        return None
    tail = key[5:]
    return int(tail) if tail.isdigit() else None


def save_layout(db: Session, account_id: int, sections: list[Any]) -> list[str]:
    """Keeps the sections in their order; each once, the fixed ones and lists the account sees (AC-9). A list kept
    before that is in the trash or no longer shared stays kept, so that it comes back with the list (EC-2). An empty
    list is allowed (EC-3)."""
    clean: list[str] = []
    visible = set(lists.visible_ids(db, account_id))
    row = db.get(HomeLayout, account_id)
    kept = {str(key) for key in (row.sections or [])} if row is not None else set()
    for raw in sections:
        key = str(raw)
        list_id = _list_id(key)
        if key not in FIXED and (list_id is None or (list_id not in visible and key not in kept)):
            raise error("invalid_input", "The input is not valid.", 422, fields=["sections"])
        if key not in clean:
            clean.append(key)
    if len(clean) > SECTIONS_MOST:
        raise error("invalid_input", "The input is not valid.", 422, fields=["sections"])
    if row is None:
        db.add(HomeLayout(account_id=account_id, sections=clean))
    else:
        row.sections = clean
    db.commit()
    return clean


def _shown(db: Session, account_id: int, statement: Any) -> tuple[list[dict[str, Any]], int]:
    total = int(db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0)
    found = list(db.scalars(statement.limit(SHOWN)))
    return entries.rows(db, account_id, found), total


def page(db: Session, account_id: int) -> dict[str, Any]:
    visible = lists.visible_ids(db, account_id)
    alive = select(Entry).where(Entry.list_id.in_(visible or [-1]), Entry.deleted_at.is_(None))
    sections = layout(db, account_id)
    list_rows = {row.id: row for row in db.scalars(select(BookmarkList).where(BookmarkList.id.in_(visible or [-1])))}
    out = []
    for key in sections:
        if key == "pinned":
            statement = alive.join(EntryPin, (EntryPin.entry_id == Entry.id) & (EntryPin.account_id == account_id)) \
                .order_by(EntryPin.pinned_at.desc(), EntryPin.id.desc())
        elif key == "recent":
            statement = alive.order_by(Entry.created_at.desc(), Entry.id.desc())
        elif key == "changed":
            statement = alive.where(Entry.last_change_at.is_not(None), Entry.last_change != "") \
                .order_by(Entry.last_change_at.desc(), Entry.id.desc())
        else:
            list_id = _list_id(key)
            list_row = list_rows.get(list_id) if list_id is not None else None
            if list_row is None:
                continue  # gone or taken away: left out, back with the list (EC-2)
            statement = alive.where(Entry.list_id == list_row.id).order_by(Entry.created_at.desc(), Entry.id.desc())
        items, total = _shown(db, account_id, statement)
        section: dict[str, Any] = {"key": key, "items": items, "total": total}
        if key.startswith("list:"):
            section["list"] = entries._list_brief(list_rows[_list_id(key)])  # type: ignore[index]
        out.append(section)
    return {"layout": sections, "default": list(DEFAULT), "sections": out}


# --- Accounts (EC-7) -----------------------------------------------------------------------------------------------


def _purged(db: Session, account_id: int) -> None:
    db.execute(delete(EntryPin).where(EntryPin.account_id == account_id))
    db.execute(delete(HomeLayout).where(HomeLayout.account_id == account_id))
    db.flush()


account_cleanup.on_purged(_purged)
