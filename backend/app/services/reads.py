"""Read or not (MARK-29 ``ist:ungelesen``, EC-9): an entry counts as read for an account once it opened it in
nexmark: the entry's page (``entries.ON_OPEN``), the reading view, or its link from nexmark
(``POST /api/entries/{id}/read``). Entries from before this feature count as read (``Entry.tracks_reads`` false)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, exists, select, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from ..db import MIGRATIONS
from ..models_entries import Entry
from ..models_reading import EntryRead
from . import entries


def mark(db: Session, entry: Entry, account_id: int) -> None:
    db.execute(insert(EntryRead).values(account_id=account_id, entry_id=entry.id).on_conflict_do_nothing())
    db.commit()


def unread(account_id: int) -> ColumnElement[bool]:
    """The condition "not read by this account yet" on ``Entry``."""
    read = exists(select(EntryRead.entry_id).where(EntryRead.entry_id == Entry.id,
                                                    EntryRead.account_id == account_id))
    return and_(Entry.tracks_reads.is_(True), ~read)


entries.ON_OPEN.append(mark)


def _older_entries_count_as_read(connection: Any) -> None:
    """EC-9: the column comes with true as the default of new entries; the entries already there count as read."""
    connection.execute(text("UPDATE entries SET tracks_reads = 0"))


MIGRATIONS["entries.tracks_reads"] = _older_entries_count_as_read
