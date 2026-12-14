"""What a click on an entry opens (MARK-34), chosen per account, and where each target of an entry leads.

**The choice** stands in ``accounts.preferences["click"]``: ``original`` (the default and what every account had
before, AC-1), ``detail``, ``reader`` or ``copy``. It lives in the database, so it holds on every device of the account
and goes with a backup; the export and the AI tools leave it alone (a setting of the account, not of a list).

**The targets of an entry** come with every row and entry (``entries.ROW_EXTRA``, field ``click``), so the page never
asks per click (EC-8) and the row shows its new target at the next refresh:

- ``reader``: the newest version with text to read (MARK-26): its text is kept and holds at least ``READ_LEAST``
  characters, or its HTML copy holds an outline the reading view shows (``versions.outline``, decided when the version
  is written) (EC-4: a picture or a page of a few words is not readable). Older versions count when the newest has no
  text (AC-5). Null: none.
- ``copy``: of the newest version with any copy left (EC-2: the age limits may have taken them), its HTML copy in the
  sandbox, else its PDF, else its file (MARK-27), else its screenshot (AC-6, EC-3); never an older version when the
  newest has one. ``{kind, version, open}``, null: none.

The page decides with the account's choice and falls back where a target is missing (AC-7): reading view and copy to
the original page (or the entry's file), an entry without an address and without a file to its details.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account
from ..models_archive import Version
from ..models_entries import Entry
from . import archive, entries, reader

ORIGINAL = "original"
DETAIL = "detail"
READER = "reader"
COPY = "copy"
TARGETS = (ORIGINAL, DETAIL, READER, COPY)
DEFAULT = ORIGINAL

#: Below this much text a version has nothing to read (EC-4); the reading view trusts an outline from the same size.
READ_LEAST = reader.OUTLINE_LEAST


def target_of(account: Account | None) -> str:
    """The account's choice, the default for anything else (AC-1)."""
    prefs = account.preferences if account is not None and isinstance(account.preferences, dict) else {}
    chosen = prefs.get("click")
    return chosen if chosen in TARGETS else DEFAULT


def choose(db: Session, account: Account, value: str) -> str:
    """Keeps the account's choice (AC-1); anything but the four targets: 422."""
    if value not in TARGETS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["target"])
    row = db.get(Account, account.id) or account
    prefs = dict(row.preferences or {}) if isinstance(row.preferences, dict) else {}
    prefs["click"] = value
    row.preferences = prefs
    account.preferences = prefs
    db.commit()
    return value


def _newest(db: Session, ids: list[int], condition: Any, *columns: Any) -> dict[int, Any]:
    """Per entry the newest version (by its date, then its number) that meets ``condition``."""
    rank = func.row_number().over(partition_by=Version.entry_id,
                                  order_by=(Version.created_at.desc(), Version.id.desc())).label("rank")
    ranked = select(Version.id, Version.entry_id, *columns, rank).where(Version.entry_id.in_(ids), condition) \
        .subquery()
    return {row.entry_id: row for row in db.execute(select(ranked).where(ranked.c.rank == 1))}


#: A version still holds a copy of some kind: the age limits drop them all together (``shot_dropped``).
_ANY_COPY = and_(Version.shot_dropped.is_(False),
                 or_(Version.html_bytes > 0, Version.pdf_bytes > 0,
                     and_(Version.file_name != "", Version.file_bytes > 0), Version.shot_bytes > 0))
_READABLE = or_(and_(Version.text_dropped.is_(False), func.length(Version.text) >= READ_LEAST),
                and_(Version.outline.is_(True), Version.shot_dropped.is_(False)))


def _outline(db: Session, entry: Entry, version: Version) -> None:
    """A version with an HTML copy but short text (review B1): whether the reading view shows an outline from the copy
    with as much to read as a text must hold, decided once when it is written; its blocks are kept beside it for the
    reading view. A version with enough text needs no look: its text is readable anyway."""
    del db, entry
    if not version.html_bytes or len(version.text or "") >= READ_LEAST:
        return
    try:
        blocks, source = reader.blocks_of(version)
    except Exception:  # noqa: BLE001 (a copy the reading view cannot read has no outline)
        return
    # As much to read as text must hold (EC-4): a picture with a caption has an outline, but nothing to read.
    version.outline = source == "html" and reader.blocks_size(blocks) >= READ_LEAST


def copy_of(entry_id: int, row: Any) -> dict[str, Any]:
    """The best copy of one version: HTML before PDF before file before screenshot (AC-6, EC-3)."""
    base = f"/api/entries/{entry_id}/versions/{row.id}"
    if row.html_bytes:
        kind, path = "html", "html"
    elif row.pdf_bytes:
        kind, path = "pdf", "pdf"
    elif row.file_name and row.file_bytes:
        kind, path = "file", "file"
    else:
        kind, path = "shot", "shot"
    return {"kind": kind, "version": row.id, "open": f"{base}/{path}"}


def row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """The targets of every entry shown (EC-8): two queries for the whole page, none per click."""
    del account_id
    ids = [entry.id for entry in found]
    if not ids:
        return {}
    copies = _newest(db, ids, _ANY_COPY, Version.html_bytes, Version.pdf_bytes, Version.file_name,
                     Version.file_bytes)
    readable = _newest(db, ids, _READABLE)
    out: dict[int, dict[str, Any]] = {}
    for entry in found:
        copy = copies.get(entry.id)
        read = readable.get(entry.id)
        out[entry.id] = {"click": {"reader": read.id if read is not None else None,
                                   "copy": copy_of(entry.id, copy) if copy is not None else None}}
    return out


entries.ROW_EXTRA.append(row_extra)
archive.ON_VERSION.append(_outline)
