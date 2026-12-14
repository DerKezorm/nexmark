"""The page "Tags" (MARK-20): every tag on entries the account sees, with how many, and renaming, merging and
deleting on the entries it may change.

A tag is one row per spelling regardless of case and accents (MARK-3 AC-15), shared by every account: so renaming to
another name moves the account's entries to the tag of that name (made if new), merging moves them onto an existing
one (an entry with both keeps it once, EC-7), deleting takes the tag off them. Entries the account may only read keep
the tag (AC-8). Changing only the case changes the one row, so it is allowed only while the tag hangs on no entry the
account may not change (EC-2). The search finds the new names at once (AC-9): the entries changed are indexed anew.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session

from ..errors import error
from ..models import utcnow
from ..models_entries import Entry, EntryTag, Tag
from . import entries, lists
from .folding import fold

logger = logging.getLogger(__name__)


def overview(db: Session, account_id: int) -> list[dict[str, Any]]:
    """Name, entries, of which in lists the account may only read; by name (AC-1)."""
    visible = lists.visible_ids(db, account_id)
    if not visible:
        return []
    editable = set(lists.visible_ids(db, account_id, editable=True))
    found = db.execute(select(Tag.name, Entry.list_id, func.count())
                       .join(EntryTag, EntryTag.tag_id == Tag.id).join(Entry, Entry.id == EntryTag.entry_id)
                       .where(Entry.list_id.in_(visible), Entry.deleted_at.is_(None))
                       .group_by(Tag.id, Entry.list_id)).all()
    totals: dict[str, list[int]] = {}
    for name, list_id, count in found:
        row = totals.setdefault(name, [0, 0])
        row[0] += count
        if list_id not in editable:
            row[1] += count
    from ..db import sort_key

    return [{"name": name, "count": count, "read_only": read_only}
            for name, (count, read_only) in sorted(totals.items(), key=lambda item: sort_key(item[0]))]


def _visible_tag(db: Session, account_id: int, name: str) -> Tag:
    tag = db.scalar(select(Tag).where(Tag.fold == fold(" ".join(str(name).split()))))
    visible = lists.visible_ids(db, account_id)
    if tag is None or not visible or not db.scalar(
            select(exists().where(EntryTag.tag_id == tag.id, EntryTag.entry_id == Entry.id,
                                  Entry.list_id.in_(visible), Entry.deleted_at.is_(None)))):
        raise error("not_found", "Not found.", 404)
    return tag


def _clean_name(raw: Any) -> str:
    names = entries.clean_tags([raw])
    if not names:
        raise error("tag_empty", "A tag needs a name.", 422, fields=["to"])
    return names[0]


def _mine(db: Session, account_id: int, tag: Tag) -> list[int]:
    """The entries with this tag the account may change, the trashed ones too (so they come back renamed)."""
    editable = lists.visible_ids(db, account_id, editable=True)
    if not editable:
        return []
    return list(db.scalars(select(EntryTag.entry_id).join(Entry, Entry.id == EntryTag.entry_id)
                           .where(EntryTag.tag_id == tag.id, Entry.list_id.in_(editable))))


def _kept(db: Session, account_id: int, tag: Tag) -> int:
    """Entries the account sees with the tag that it may only read (AC-8)."""
    visible = set(lists.visible_ids(db, account_id))
    read_only = visible - set(lists.visible_ids(db, account_id, editable=True))
    if not read_only:
        return 0
    return int(db.scalar(select(func.count()).select_from(EntryTag).join(Entry, Entry.id == EntryTag.entry_id)
                         .where(EntryTag.tag_id == tag.id, Entry.list_id.in_(read_only),
                                Entry.deleted_at.is_(None))) or 0)


def _reindex(db: Session, ids: list[int]) -> None:
    if not ids:
        return
    now = utcnow()
    names = entries._tags_of(db, ids)
    for start in range(0, len(ids), 500):
        for entry in db.scalars(select(Entry).where(Entry.id.in_(ids[start:start + 500]))):
            entries._index(entry, names.get(entry.id, []))
            entry.updated_at = now


def _tidy(db: Session) -> None:
    db.execute(delete(Tag).where(~exists().where(EntryTag.tag_id == Tag.id)))


def rename(db: Session, account_id: int, source: Any, target: Any, merge: bool = False) -> dict[str, Any]:
    """Renames (AC-4) or, with ``merge`` or onto a tag the account sees, merges (AC-5, AC-6). 409 ``tag_exists`` asks
    first; 409 ``tag_elsewhere`` refuses a change of case the others would see (EC-2)."""
    tag = _visible_tag(db, account_id, source)
    name = _clean_name(target)
    kept = _kept(db, account_id, tag)
    if fold(name) == tag.fold:
        if name == tag.name:
            return {"changed": 0, "kept": kept, "name": tag.name}
        mine = set(_mine(db, account_id, tag))
        every = set(db.scalars(select(EntryTag.entry_id).where(EntryTag.tag_id == tag.id)))
        if every - mine:
            raise error("tag_elsewhere", "The spelling counts in other people's lists as well and stays.", 409)
        tag.name = name
        _reindex(db, sorted(mine))
        db.commit()
        logger.info("Tag spelling changed id=%s", tag.id)
        return {"changed": len(mine), "kept": kept, "name": name}
    other = db.scalar(select(Tag).where(Tag.fold == fold(name)))
    seen_other = False
    if other is not None:
        try:
            _visible_tag(db, account_id, other.name)
            seen_other = True
        except Exception:  # noqa: BLE001 - a tag only others use is no question to this account
            seen_other = False
    if seen_other and not merge:
        raise error("tag_exists", "This tag exists already.", 409, name=other.name if other else name)
    return _move(db, account_id, tag, other if other is not None else None, name, kept)


def merge_into(db: Session, account_id: int, source: Any, target: Any) -> dict[str, Any]:
    """"Zusammenführen mit …": onto another tag the account sees (AC-6)."""
    tag = _visible_tag(db, account_id, source)
    other = _visible_tag(db, account_id, target)
    if other.id == tag.id:
        raise error("invalid_input", "The input is not valid.", 422, fields=["to"])
    return _move(db, account_id, tag, other, other.name, _kept(db, account_id, tag))


def _move(db: Session, account_id: int, tag: Tag, other: Tag | None, name: str, kept: int) -> dict[str, Any]:
    mine = _mine(db, account_id, tag)
    if other is None:
        other = Tag(fold=fold(name), name=name)
        db.add(other)
        db.flush()
    if mine:
        both = set(db.scalars(select(EntryTag.entry_id).where(EntryTag.tag_id == other.id,
                                                              EntryTag.entry_id.in_(mine))))
        if both:
            # Already carries the target: the old one goes, the target stays once (EC-7).
            db.execute(delete(EntryTag).where(EntryTag.tag_id == tag.id, EntryTag.entry_id.in_(both)))
        rest = [entry_id for entry_id in mine if entry_id not in both]
        for start in range(0, len(rest), 500):
            db.execute(update(EntryTag).where(EntryTag.tag_id == tag.id,
                                              EntryTag.entry_id.in_(rest[start:start + 500]))
                       .values(tag_id=other.id))
    _reindex(db, mine)
    _tidy(db)
    db.commit()
    logger.info("Tag moved from=%s to=%s entries=%d", tag.id, other.id, len(mine))
    return {"changed": len(mine), "kept": kept, "name": other.name}


def remove(db: Session, account_id: int, source: Any) -> dict[str, Any]:
    """Takes the tag off every entry the account may change; the entries stay (AC-7)."""
    tag = _visible_tag(db, account_id, source)
    kept = _kept(db, account_id, tag)
    mine = _mine(db, account_id, tag)
    for start in range(0, len(mine), 500):
        db.execute(delete(EntryTag).where(EntryTag.tag_id == tag.id, EntryTag.entry_id.in_(mine[start:start + 500])))
    _reindex(db, mine)
    _tidy(db)
    db.commit()
    logger.info("Tag taken off id=%s entries=%d", tag.id, len(mine))
    return {"changed": len(mine), "kept": kept}
