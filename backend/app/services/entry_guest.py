"""The link for guests of one entry (MARK-31), beside the module's part (``sharing.ENTRY_KIND``).

- What the guest page of an entry shows (``open_view``): title, site, preview, the current price where a price watcher
  keeps one, whether the page still answers, "Öffnen" only for an entry with an address; with "Notiz zeigen" the note
  and the highlights with their notes (no names, AC-3); with "Archivkopie zeigen" the newest version: its date, the
  screenshot, the HTML copy in its sandbox, the file (PDF or picture) and "Lesen" (AC-4). Nothing else: no list, no
  owner, no other entry (AC-2).
- The globe at an entry whose link holds (``entries.ROW_EXTRA``, AC-7) and the counts of the card "Links für Gäste".
- A link whose entry went to another owner has ended (EC-3): the store treats it as none at once, a job takes it away.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, event, func, inspect, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Account, utcnow
from ..models_archive import Version
from ..models_entries import Entry, EntryWatcher
from ..models_lists import BookmarkList, EntryGuestLink, ListGuestLink
from ..models_reading import Highlight
from . import account_cleanup, archive, cleanup, entries, highlights, reader, settings_service, uploads

logger = logging.getLogger("nexmark.entry_guest")


def _holding(db: Session) -> Any:
    """The entry links that hold: not run out, the entry and its list not in the trash, the same owner, neither blocked
    nor deleted (EC-2, EC-3)."""
    now = utcnow()
    return (select(EntryGuestLink.entry_id)
            .join(Entry, Entry.id == EntryGuestLink.entry_id)
            .join(BookmarkList, BookmarkList.id == Entry.list_id)
            .join(Account, Account.id == BookmarkList.owner_id)
            .where(Entry.deleted_at.is_(None), BookmarkList.deleted_at.is_(None),
                   Account.blocked_at.is_(None), Account.deleted_at.is_(None),
                   BookmarkList.owner_id == EntryGuestLink.owner_id,
                   (EntryGuestLink.expires_at.is_(None)) | (EntryGuestLink.expires_at > now)))


def held_entry_ids(db: Session, entry_ids: list[int]) -> set[int]:
    """The entries among these whose link for guests holds (the globe, AC-7); none while the operator has them off."""
    if not entry_ids or not settings_service.get(db, "guest_links"):
        return set()
    return set(db.scalars(_holding(db).where(EntryGuestLink.entry_id.in_(entry_ids))))


def _row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    del account_id
    held = held_entry_ids(db, [entry.id for entry in found])
    return {entry.id: {"guest": entry.id in held} for entry in found}


def held_counts(db: Session) -> dict[str, int]:
    """How many links for guests hold on the server, of lists and of entries (Server › General, AC-7)."""
    now = utcnow()
    lists_held = int(db.scalar(select(func.count()).select_from(ListGuestLink)
                               .join(BookmarkList, BookmarkList.id == ListGuestLink.list_id)
                               .join(Account, Account.id == BookmarkList.owner_id)
                               .where(BookmarkList.deleted_at.is_(None), Account.blocked_at.is_(None),
                                      Account.deleted_at.is_(None),
                                      (ListGuestLink.expires_at.is_(None)) | (ListGuestLink.expires_at > now))) or 0)
    entries_held = int(db.scalar(select(func.count()).select_from(_holding(db).subquery())) or 0)
    return {"lists": lists_held, "entries": entries_held}


def _count(db: Session, account_id: int) -> account_cleanup.Counts:
    """The deletion of an account names its links for guests, of lists and of entries: they stop working."""
    lists_held = int(db.scalar(select(func.count()).select_from(ListGuestLink)
                               .join(BookmarkList, BookmarkList.id == ListGuestLink.list_id)
                               .where(BookmarkList.owner_id == account_id)) or 0)
    entries_held = int(db.scalar(select(func.count()).select_from(EntryGuestLink)
                                 .where(EntryGuestLink.owner_id == account_id)) or 0)
    return account_cleanup.Counts(public_links=lists_held + entries_held)


def _ended_job() -> None:
    """EC-3: the links of entries another account owns now go for good (the store already treats them as none)."""
    with SessionLocal() as db:
        owners = select(BookmarkList.owner_id).join(Entry, Entry.list_id == BookmarkList.id).where(
            Entry.id == EntryGuestLink.entry_id).scalar_subquery()
        gone = db.execute(delete(EntryGuestLink).where(EntryGuestLink.owner_id != owners))
        if gone.rowcount:
            logger.info("Entry guest links of another owner ended count=%s", gone.rowcount)
        db.commit()


def _moved(db: Session, _context: Any, _instances: Any) -> None:
    """EC-3 at once: an entry moved into a list of another owner takes its link for guests with it."""
    for entry in [row for row in db.dirty if isinstance(row, Entry)]:
        history = inspect(entry).attrs.list_id.history
        if not history.deleted or not history.added:
            continue
        before = db.scalar(select(BookmarkList.owner_id).where(BookmarkList.id == history.deleted[0]))
        after = db.scalar(select(BookmarkList.owner_id).where(BookmarkList.id == history.added[0]))
        if before != after:
            with db.no_autoflush:
                for row in db.scalars(select(EntryGuestLink).where(EntryGuestLink.entry_id == entry.id)):
                    db.delete(row)


# --- What a guest sees --------------------------------------------------------------------------------------------


def newest(db: Session, entry_id: int) -> Version | None:
    """The newest version a guest may see: the newest whose files are still kept."""
    return db.scalar(select(Version).where(Version.entry_id == entry_id, Version.shot_dropped.is_(False))
                     .order_by(Version.created_at.desc(), Version.id.desc()).limit(1))


def shot_path(version: Version) -> Any:
    path = archive.version_dir(version) / archive.SHOT
    return path if version.shot_bytes and not version.shot_dropped and path.is_file() else None


def copy_path(version: Version) -> Any:
    path = archive.version_dir(version) / archive.HTML_FILE
    return path if version.html_bytes and not version.shot_dropped and path.is_file() else None


def file_path(version: Version) -> Any:
    if not version.file_name or version.shot_dropped:
        return None
    path = archive.version_dir(version) / version.file_name
    return path if path.is_file() else None


def reading(db: Session, version: Version, show_notes: bool) -> dict[str, Any]:
    """"Lesen" for a guest (AC-4): the blocks of the newest version, its highlights only with "Notiz zeigen", no names,
    nothing to mark."""
    rows = highlights.of_version(db, version.id) if show_notes else []
    if version.text_dropped and not rows:
        blocks, source = [], "text"
    else:
        blocks, source = reader.blocks_of(version)
    shown = []
    for row in rows:
        mark = highlights.shown(row)
        shown.append({key: mark[key] for key in ("id", "version_id", "start", "end", "quote", "color", "note",
                                                 "created_at", "updated_at")})
    return {"version": {"id": 0, "created_at": version.created_at.isoformat(), "kind": version.kind},
            "title": version.title or "", "source": source, "blocks": blocks, "highlights": shown, "may_mark": False}


def open_view(db: Session, token: str, entry: Entry, options: dict[str, bool]) -> dict[str, Any]:
    show_notes, show_archive = bool(options.get("show_notes")), bool(options.get("show_archive"))
    priced = db.scalar(select(func.count()).select_from(EntryWatcher).where(
        EntryWatcher.entry_id == entry.id, func.json_extract(EntryWatcher.spec, "$.kind") == "price"))
    has_price = bool(priced) and entry.price is not None
    base = f"/api/g/{token}"
    shown: dict[str, Any] = {
        "title": entries.shown_title(entry),
        # MARK-35 AC-7: the entry's mark before its title.
        "color": entry.color,
        "symbol": entry.symbol,
        "host": entry.host,
        "url": entry.url,
        "preview": f"{base}/entries/{entry.id}/preview" if entry.preview_at is not None else None,
        "price": entry.price if has_price else None,
        "price_text": entry.price_text if has_price else "",
        "dead": bool(entry.dead),
    }
    version = newest(db, entry.id) if show_archive else None
    if show_notes:
        shown["note"] = entry.note
        # MARK-26 AC-11 as on a list's page: text, colour and note, no names.
        rows = db.scalars(select(Highlight).where(Highlight.entry_id == entry.id)
                          .order_by(Highlight.version_id.desc(), Highlight.start))
        shown["highlights"] = [{"text": row.quote, "color": row.color, "note": row.note} for row in rows]
    archive_part: dict[str, Any] | None = None
    if show_archive and version is not None:
        kind = uploads.file_kind(version)
        has_file = version.kind in (uploads.PDF, uploads.IMAGE) and file_path(version) is not None
        archive_part = {
            "at": version.created_at.isoformat(),
            "kind": kind,
            "shot": f"{base}/shot" if shot_path(version) is not None else None,
            "copy": f"{base}/copy" if copy_path(version) is not None else None,
            "file": f"{base}/file" if has_file else None,
            "read": not version.text_dropped,
            # MARK-32 AC-5: "aus dem Browser", the screenshot only the visible part.
            "from_browser": version.reason == "browser",
        }
    return {
        "state": "open",
        "kind": "entry",
        "entry": shown,
        "show_notes": show_notes,
        "show_archive": show_archive,
        # EC-6: "Archivkopie zeigen" on and no version yet says so; off, not even the key.
        **({"archive": archive_part} if show_archive else {}),
    }


_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    entries.ROW_EXTRA.append(_row_extra)
    event.listen(Session, "before_flush", _moved)
    account_cleanup.register_counter(_count)
    cleanup.register("entry-guest-links", _ended_job, every=300)
