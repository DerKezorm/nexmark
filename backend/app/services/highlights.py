"""Highlights in the reading view (MARK-26).

- **Rights** like the note (AC-4, EC-1): everybody who sees the list reads them; the owner and "Bearbeiten" make,
  change and remove them (``entries.reach(..., EDIT)``), whoever made them.
- **Places** are global places in the blocks of the version (``reader.flat``); the server takes the quote from its
  own blocks, never from the page. Two highlights of a version never overlap (EC-3); the check and the writing run
  under one lock, so two people marking at once end in both or in one refusal (EC-5).
- **Versions with highlights** keep their text and stay against the age limits (EC-4, ``archive`` asks ``marked``).
- **The search** finds the quote and the note (AC-8) through ``search.COMMENTS`` with ``place="highlight"``.
"""

from __future__ import annotations

import threading
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account, utcnow
from ..models_archive import Version
from ..models_lists import EDIT, OWNER
from ..models_reading import COLORS, NOTE_MAX, QUOTE_MAX, Highlight
from . import entries, lists, reader, search
from .folding import searchable

_LOCK = threading.Lock()


def _version(db: Session, entry_id: int, version_id: int) -> Version:
    version = db.get(Version, version_id)
    if version is None or version.entry_id != entry_id:
        raise error("not_found", "Not found.", 404)
    return version


def text_of(blocks: list[dict[str, Any]]) -> str:
    return "\n".join(block["x"] for block in blocks)


def shown(row: Highlight, people: dict[int, Any] | None = None, version: Version | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": row.id,
        "version_id": row.version_id,
        "start": row.start,
        "end": row.end,
        "quote": row.quote,
        "color": row.color,
        "note": row.note,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }
    if people is not None:
        out["by"] = people.get(row.by_id) if row.by_id is not None else None
    if version is not None:
        out["version_at"] = version.created_at.isoformat()
    return out


def _people(db: Session, rows: list[Highlight]) -> dict[int, Any]:
    wanted = {row.by_id for row in rows if row.by_id is not None}
    if not wanted:
        return {}
    return {account.id: lists.person(account) for account in db.scalars(select(Account).where(Account.id.in_(wanted)))}


def of_version(db: Session, version_id: int) -> list[Highlight]:
    return list(db.scalars(select(Highlight).where(Highlight.version_id == version_id)
                           .order_by(Highlight.start, Highlight.id)))


def of_entry(db: Session, entry_id: int) -> list[dict[str, Any]]:
    """Every highlight of an entry, newest version first, in their order inside a version (AC-6)."""
    rows = list(db.scalars(select(Highlight).where(Highlight.entry_id == entry_id)))
    versions = {version.id: version for version in db.scalars(select(Version).where(
        Version.id.in_({row.version_id for row in rows})))} if rows else {}
    rows.sort(key=lambda row: (-(versions[row.version_id].created_at.timestamp() if row.version_id in versions
                                 else 0), -row.version_id, row.start, row.id))
    people = _people(db, rows)
    return [shown(row, people, versions.get(row.version_id)) for row in rows]


def count_of(db: Session, entry_ids: list[int]) -> dict[int, int]:
    if not entry_ids:
        return {}
    from sqlalchemy import func

    return dict(db.execute(select(Highlight.entry_id, func.count(Highlight.id))
                           .where(Highlight.entry_id.in_(entry_ids)).group_by(Highlight.entry_id)).tuples().all())


def marked(db: Session) -> Select:
    """The versions that have highlights (``archive`` keeps them, EC-4)."""
    return select(Highlight.version_id).distinct()


def view(db: Session, account_id: int, entry_id: int, version_id: int) -> dict[str, Any]:
    """The reading view of a version with its highlights (AC-1, AC-2, EC-1, EC-2)."""
    entry, _list_row, level = entries.reach(db, entry_id, account_id)
    version = _version(db, entry_id, version_id)
    rows = of_version(db, version.id)
    if version.text_dropped and not rows:
        blocks, source = [], "text"
    else:
        blocks, source = reader.blocks_of(version)
    people = _people(db, rows)
    return {
        "entry_id": entry.id,
        "version": {"id": version.id, "created_at": version.created_at.isoformat(), "kind": version.kind},
        "title": version.title or entries.shown_title(entry),
        "url": version.final_url or entry.url,
        "host": entry.host,
        "source": source,
        "blocks": blocks,
        "highlights": [shown(row, people) for row in rows],
        "may_mark": level in (OWNER, EDIT) and bool(blocks),
    }


def _clean_color(value: Any) -> str:
    if value not in COLORS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["color"])
    return str(value)


def _clean_note(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) > NOTE_MAX:
        raise error("invalid_input", "The input is not valid.", 422, fields=["note"])
    return text


def _quote(blocks: list[dict[str, Any]], start: int, end: int) -> str:
    whole = text_of(blocks)
    if not (0 <= start < end <= len(whole)):
        raise error("invalid_input", "The input is not valid.", 422, fields=["start", "end"])
    quote = whole[start:end]
    if not quote.strip():
        raise error("invalid_input", "The input is not valid.", 422, fields=["start", "end"])
    if len(quote) > QUOTE_MAX:
        raise error("highlight_too_long", "A highlight can be at most 20,000 characters long.", 422)
    return quote


def _touch(db: Session, entry_id: int) -> None:
    """Changing a highlight is a change of the entry (search, lists' order by change stay as they are)."""
    from ..models_entries import Entry

    entry = db.get(Entry, entry_id)
    if entry is not None:
        entry.updated_at = utcnow()


def create(db: Session, account_id: int, entry_id: int, version_id: int, body: dict[str, Any]) -> dict[str, Any]:
    entries.reach(db, entry_id, account_id, EDIT)
    version = _version(db, entry_id, version_id)
    color = _clean_color(body.get("color", "yellow"))
    note = _clean_note(body.get("note", ""))
    try:
        start, end = int(body.get("start")), int(body.get("end"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise error("invalid_input", "The input is not valid.", 422, fields=["start", "end"]) from None
    with _LOCK:
        db.expire_all()
        blocks, _source = reader.blocks_of(version)
        quote = _quote(blocks, start, end)
        for other in of_version(db, version.id):
            if other.start < end and start < other.end:
                raise error("highlight_overlap", "Highlights may not overlap.", 409)
        now = utcnow()
        row = Highlight(entry_id=entry_id, version_id=version.id, start=start, end=end, quote=quote, color=color,
                        note=note, search_text=searchable(f"{quote}\n{note}"), by_id=account_id, created_at=now,
                        updated_at=now)
        db.add(row)
        _touch(db, entry_id)
        db.commit()
    return shown(row, _people(db, [row]))


def _row(db: Session, account_id: int, highlight_id: int, need: str) -> Highlight:
    row = db.get(Highlight, highlight_id)
    if row is None:
        raise error("not_found", "Not found.", 404)
    entries.reach(db, row.entry_id, account_id, need)
    return row


def change(db: Session, account_id: int, highlight_id: int, body: dict[str, Any]) -> dict[str, Any]:
    row = _row(db, account_id, highlight_id, EDIT)
    if "color" in body and body["color"] is not None:
        row.color = _clean_color(body["color"])
    if "note" in body and body["note"] is not None:
        row.note = _clean_note(body["note"])
    row.search_text = searchable(f"{row.quote}\n{row.note}")
    row.updated_at = utcnow()
    _touch(db, row.entry_id)
    db.commit()
    return shown(row, _people(db, [row]))


def remove(db: Session, account_id: int, highlight_id: int) -> None:
    row = _row(db, account_id, highlight_id, EDIT)
    _touch(db, row.entry_id)
    db.delete(row)
    db.commit()


# --- Search (AC-8) ----------------------------------------------------------------------------------------------------


def _found(db: Session, query: search.Query, among: Select) -> list[search.Found]:
    rows = db.scalars(select(Highlight).where(Highlight.entry_id.in_(among), query.where(Highlight.search_text))
                      .order_by(Highlight.id.desc()).limit(500))
    out: list[search.Found] = []
    for row in rows:
        text = row.quote if query.matches(row.quote) else row.note
        out.append(search.Found(row.entry_id, text, row.by_id, row.updated_at,
                                {"highlight": row.id, "version_id": row.version_id}, place="highlight"))
    return out


search.COMMENTS.append(_found)


# --- Copies, import and export ----------------------------------------------------------------------------------------


def exported(db: Session, entry_id: int) -> list[dict[str, Any]]:
    """For the export (AC-9): text, colour, note, who and when, by the version's place in the archive."""
    rows = list(db.scalars(select(Highlight).where(Highlight.entry_id == entry_id)
                           .order_by(Highlight.version_id, Highlight.start)))
    people = _people(db, rows)
    out = []
    for row in rows:
        person = people.get(row.by_id) if row.by_id is not None else None
        out.append({"version_id": row.version_id, "start": row.start, "end": row.end, "quote": row.quote,
                    "color": row.color, "note": row.note, "by": (person or {}).get("name", "") if person else "",
                    "created_at": row.created_at.isoformat()})
    return out


def restore(db: Session, entry_id: int, version: Version, item: dict[str, Any], by_id: int | None) -> bool:
    """One highlight of a ZIP import (AC-9) on its version: at its places if the quote is still there, else at the
    first place of the quote; nothing when the quote is gone or it would overlap."""
    quote = str(item.get("quote") or "")[:QUOTE_MAX]
    if not quote.strip():
        return False
    blocks, _source = reader.blocks_of(version)
    whole = text_of(blocks)
    try:
        start = int(item.get("start", -1))
    except (TypeError, ValueError):
        start = -1
    if not (0 <= start and whole[start:start + len(quote)] == quote):
        start = whole.find(quote)
        if start < 0:
            return False
    end = start + len(quote)
    for other in of_version(db, version.id):
        if other.start < end and start < other.end:
            return False
    color = item.get("color") if item.get("color") in COLORS else "yellow"
    note = str(item.get("note") or "").strip()[:NOTE_MAX]
    db.add(Highlight(entry_id=entry_id, version_id=version.id, start=start, end=end, quote=quote, color=color,
                     note=note, search_text=searchable(f"{quote}\n{note}"), by_id=by_id))
    db.flush()
    return True
