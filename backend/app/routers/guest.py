"""The page of a list's link for guests (MARK-12), without an account; the link itself is the module teilen's.

- ``GET /api/g/{token}``: what the guest page shows. Unknown, revoked, run out, the list in the trash or gone, links
  switched off by the operator, the owner blocked: all alike 404 ``guest_link_gone`` (AC-4, EC-3, EC-6, EC-15). A
  link with a password asks first (``state: "password"``, the list's name and the owner's, AC-5), or says how long it
  is locked (``state: "locked"`` with ``until``, EC-1); the browser's mark of a right password opens it for 30 days
  (EC-14). Open (``state: "open"``): the list's name, its owner, the number of entries and when it changed last, and
  per entry the title, the site, the own preview, the current price where a price watcher keeps one, whether the page
  no longer answers, the note only with "Notizen zeigen" (AC-2, AC-6). Nothing else: no history, no changes, no
  watchers, versions, votes, comments, no names of other accounts (AC-3, D13).
- ``POST /api/g/{token}/password {password}``: right, the mark as a cookie for this link's API only (``httponly``,
  30 days); wrong 401 ``guest_password_wrong``; the fifth wrong one in a row and the minutes after 429
  ``guest_locked`` with ``until`` (EC-1).
- ``GET /api/g/{token}/entries/{id}/preview``: an entry's own preview picture, while the guest may see the list.

The link of one entry (MARK-31) answers the same ways with ``kind: "entry"`` and the entry in place of the list
(``services/entry_guest``); with "Archivkopie zeigen" also ``/shot``, ``/copy`` (the HTML copy in the sandbox of
MARK-24), ``/file`` and ``/read`` of the entry's newest version, nothing of any other entry or version (EC-4, EC-5).
Its entry or list in the trash, or its owner blocked, answers 404 like a link that is gone; back, it holds again (EC-2).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db import SessionLocal
from ..deps import DbSession, client_ip
from ..errors import error
from ..models import Account
from ..models_entries import Entry, EntryWatcher
from ..models_lists import BookmarkList
from ..models_reading import Highlight
from ..services import archive, entries, entry_guest, sharing, uploads
from ..vendor import nexteilen
from .archive import _HTML_POLICY as HTML_POLICY

logger = logging.getLogger("nexmark.guest")

router = APIRouter(prefix="/api/g", tags=["guest"])

#: The cookie of a right password, for the API of one link (its path), never in an address.
MARK_COOKIE = "nexmark_guest"
#: The most entries the page gets at once (it searches in what it has, AC-9).
ENTRIES_MOST = 2000

sharing.install()
entry_guest.install()


class PasswordIn(BaseModel):
    password: str = Field(default="", max_length=500)


def _gone() -> Exception:
    return error("guest_link_gone", "This link no longer holds.", 404)


def _lookup(db: DbSession, token: str) -> tuple[str, BookmarkList | Entry, Any]:
    """The kind, the list or entry and the link behind a token, or 404 ``guest_link_gone``."""
    store = sharing.TeilenStore(db, mail=False)
    found = nexteilen.guest.find(store, token)
    if found is None:
        raise _gone()
    thing, link = found
    if thing.kind == sharing.ENTRY_KIND:
        held = store.entry(thing.id)
        if held is None:
            raise _gone()
        entry, row = held
        _living_owner(db, row)
        return sharing.ENTRY_KIND, entry, link
    row = db.get(BookmarkList, int(thing.id))
    if row is None or row.deleted_at is not None:
        raise _gone()
    _living_owner(db, row)
    return sharing.KIND, row, link


def _found(db: DbSession, token: str) -> tuple[BookmarkList, Any]:
    """A list behind a token: the link of an entry is none here."""
    _kind_found, row, link = _lookup(db, token)
    if not isinstance(row, BookmarkList):
        raise _gone()
    return row, link


def _living_owner(db: DbSession, row: BookmarkList) -> None:
    owner = db.get(Account, row.owner_id)
    # The module rests the link of a blocked owner (D17); a deleted one counts as blocked until it goes for good.
    if owner is None or owner.blocked_at is not None or owner.deleted_at is not None:
        raise _gone()


def _owner_name(db: DbSession, row: BookmarkList) -> str:
    owner = db.get(Account, row.owner_id)
    return (owner.display_name or owner.name) if owner is not None else ""


def _kind(name: str = sharing.KIND) -> Any:
    kind = nexteilen.current().kind(name)
    assert kind is not None
    return kind


def _locked(link: Any, request: Request) -> Any:
    return nexteilen.guest.locked_until(link, client_ip(request))


def _open(db: DbSession, token: str, row: BookmarkList, link: Any) -> dict[str, Any]:
    show_notes = bool(nexteilen.guest.options_of(_kind(), link).get("show_notes"))
    found = list(db.scalars(select(Entry).where(Entry.list_id == row.id, Entry.deleted_at.is_(None))
                            .order_by(Entry.created_at.desc(), Entry.id.desc()).limit(ENTRIES_MOST)))
    priced = set(db.scalars(select(EntryWatcher.entry_id).where(
        EntryWatcher.entry_id.in_([entry.id for entry in found]))
        .where(func.json_extract(EntryWatcher.spec, "$.kind") == "price")))
    count = int(db.scalar(select(func.count()).select_from(Entry).where(
        Entry.list_id == row.id, Entry.deleted_at.is_(None))) or 0)
    changed = max([row.updated_at, *(entry.created_at for entry in found), *(entry.updated_at for entry in found)])
    marks = _marks(db, [entry.id for entry in found]) if show_notes else {}
    files = {entry_id: uploads.file_kind(version) for entry_id, version in
             uploads.newest_files(db, [entry.id for entry in found if not entry.url]).items()}
    shown = []
    for entry in found:
        has_price = entry.id in priced and entry.price is not None
        shown.append({
            "id": entry.id,
            "title": entries.shown_title(entry),
            # MARK-35 AC-7: the entry's mark before its title.
            "color": entry.color,
            "symbol": entry.symbol,
            "host": entry.host,
            "url": entry.url,
            # MARK-27 AC-11: an entry without an address says its file's kind, never the file.
            **({"file": files[entry.id]} if not entry.url and entry.id in files else {}),
            "preview": f"/api/g/{token}/entries/{entry.id}/preview" if entry.preview_at is not None else None,
            "price": entry.price if has_price else None,
            "price_text": entry.price_text if has_price else "",
            "dead": bool(entry.dead),
            "note": entry.note if show_notes else "",
            # MARK-26 AC-11: only with "Notizen zeigen", otherwise not even the key.
            **({"highlights": marks.get(entry.id, [])} if show_notes else {}),
        })
    return {
        "state": "open",
        "list": {"name": row.name, "owner": _owner_name(db, row), "count": count, "changed_at": changed.isoformat(),
                 "show_notes": show_notes, "color": row.color, "symbol": row.symbol},
        "entries": shown,
        # MARK-28 AC-9: the list's own order of these entries, for the sorting "Eigene Reihenfolge".
        "order": [entry.id for entry in sorted(found, key=lambda entry: (entry.position, -entry.id))],
        # MARK-30 AC-8, EC-9: the list's feeds, never for a link with a password.
        **({} if nexteilen.guest.needs_password(link) else {"feeds": {"rss": f"/g/{token}/rss",
                                                                      "atom": f"/g/{token}/atom"}}),
    }


def _marks(db: DbSession, entry_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """The highlights a guest sees with "Notizen zeigen" (MARK-26 AC-11): text, colour and note, no names."""
    out: dict[int, list[dict[str, Any]]] = {}
    if not entry_ids:
        return out
    rows = db.scalars(select(Highlight).where(Highlight.entry_id.in_(entry_ids))
                      .order_by(Highlight.entry_id, Highlight.version_id.desc(), Highlight.start))
    for row in rows:
        out.setdefault(row.entry_id, []).append({"text": row.quote, "color": row.color, "note": row.note})
    return out


def _admitted(link: Any, request: Request) -> bool:
    return nexteilen.guest.admitted(link, request.cookies.get(MARK_COOKIE))


@router.get("/{token}", summary="What a guest sees of a list behind its link")
def page(token: str, request: Request, db: DbSession) -> dict[str, Any]:
    _kind_found, found, link = _lookup(db, token)
    if isinstance(found, Entry):
        return _entry_page(db, token, found, link, request)
    row = found
    if nexteilen.guest.needs_password(link) and not _admitted(link, request):
        head = {"list": {"name": row.name, "owner": _owner_name(db, row)}}
        until = _locked(link, request)
        if until is not None:
            return {"state": "locked", "until": until.isoformat(), **head}
        return {"state": "password", **head}
    return _open(db, token, row, link)


def _entry_page(db: DbSession, token: str, entry: Entry, link: Any, request: Request) -> dict[str, Any]:
    """MARK-31 AC-2, AC-6: the password first, with the entry's title only."""
    if nexteilen.guest.needs_password(link) and not _admitted(link, request):
        head = {"kind": "entry", "entry": {"title": entries.shown_title(entry)}}
        until = _locked(link, request)
        if until is not None:
            return {"state": "locked", "until": until.isoformat(), **head}
        return {"state": "password", **head}
    return entry_guest.open_view(db, token, entry, nexteilen.guest.options_of(_kind(sharing.ENTRY_KIND), link))


@router.post("/{token}/password", summary="Open a list behind a link with its password")
def password(token: str, body: PasswordIn, request: Request, response: Response, db: DbSession) -> dict[str, Any]:
    _kind_found, _row, link = _lookup(db, token)
    try:
        given = nexteilen.guest.check_password(link, body.password, sender=client_ip(request))
    except nexteilen.ShareError as exc:
        if exc.code == "share_password_locked":
            until = exc.until or _locked(link, request)
            raise error("guest_locked", "Too many wrong passwords. Try again later.", 429,
                        until=until.isoformat() if until is not None else "") from exc
        if exc.code != "share_password_wrong":
            raise
        raise error("guest_password_wrong", "The password is not right.", 401, fields=["password"]) from exc
    if given.mark:
        max_age = None
        if given.expires_at is not None:
            max_age = max(0, int((given.expires_at - nexteilen.guest._now()).total_seconds()))
        response.set_cookie(MARK_COOKIE, given.mark, max_age=max_age, path=f"/api/g/{token}", httponly=True,
                            samesite="lax", secure=request.url.scheme == "https")
    logger.info("Guest link opened with its password")
    return {"state": "open"}


@router.get("/{token}/entries/{entry_id}/preview", summary="An entry's own preview picture, for a guest")
def preview(token: str, entry_id: int, request: Request) -> FileResponse:
    with SessionLocal() as db:
        _kind_found, row, link = _lookup(db, token)
        if nexteilen.guest.needs_password(link) and not _admitted(link, request):
            raise _gone()
        entry = db.get(Entry, entry_id)
        # MARK-31 EC-4: the link of an entry shows the preview of that entry only.
        inside = entry is not None and (entry.id == row.id if isinstance(row, Entry) else entry.list_id == row.id)
        if entry is None or not inside or entry.deleted_at is not None or entry.preview_at is None:
            raise error("not_found", "Not found.", 404)
    path = archive.entry_dir(entry_id) / archive.PREVIEW
    if not path.is_file():
        raise error("not_found", "Not found.", 404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# --- The archive copy of one entry (MARK-31 AC-4, EC-4, EC-5, EC-6) ---------------------------------------------------

#: What a guest's copy may do: the sandbox of MARK-24, nothing loads, nobody is told where it was opened from.
_GUEST_COPY = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
               "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin"}


def _archived(db: DbSession, token: str, request: Request) -> tuple[Any, dict[str, bool]]:
    """The newest version of the entry behind a link with "Archivkopie zeigen", and the link's options; else 404."""
    _kind_found, entry, link = _lookup(db, token)
    if not isinstance(entry, Entry):
        raise error("not_found", "Not found.", 404)
    if nexteilen.guest.needs_password(link) and not _admitted(link, request):
        raise _gone()
    options = nexteilen.guest.options_of(_kind(sharing.ENTRY_KIND), link)
    version = entry_guest.newest(db, entry.id) if options.get("show_archive") else None
    if version is None:
        raise error("not_found", "Not found.", 404)
    return version, options


def _missing() -> Exception:
    return error("not_found", "Not found.", 404)


@router.get("/{token}/shot", summary="The screenshot of an entry's newest version, for a guest")
def shot(token: str, request: Request, db: DbSession) -> FileResponse:
    version, _options = _archived(db, token, request)
    path = entry_guest.shot_path(version)
    if path is None:
        raise _missing()
    return FileResponse(path, media_type="image/jpeg", headers=_GUEST_COPY)


@router.get("/{token}/copy", summary="The HTML copy of an entry's newest version, for a guest")
def copy(token: str, request: Request, db: DbSession) -> FileResponse:
    version, _options = _archived(db, token, request)
    path = entry_guest.copy_path(version)
    if path is None:
        raise _missing()
    return FileResponse(path, media_type="text/html; charset=utf-8",
                        headers={**_GUEST_COPY, "Content-Security-Policy": HTML_POLICY})


@router.get("/{token}/file", summary="The PDF or picture of an entry's newest version, for a guest")
def file(token: str, request: Request, db: DbSession) -> FileResponse:
    version, _options = _archived(db, token, request)
    path = entry_guest.file_path(version) if version.kind in (uploads.PDF, uploads.IMAGE) else None
    if path is None:
        raise _missing()
    kind = version.file_type or "application/octet-stream"
    inline = kind in ("application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "image/avif")
    # Browsers show no PDF in a sandbox (as MARK-24); a picture gets one.
    policy = "default-src 'none'" if kind == "application/pdf" else "default-src 'none'; sandbox"
    return FileResponse(path, media_type=kind if inline else "application/octet-stream",
                        headers={**_GUEST_COPY, "Content-Security-Policy": policy},
                        filename=version.upload_name or version.file_name,
                        content_disposition_type="inline" if inline else "attachment")


@router.get("/{token}/read", summary="The reading view of an entry's newest version, for a guest")
def read(token: str, request: Request, db: DbSession) -> dict[str, Any]:
    version, options = _archived(db, token, request)
    if version.text_dropped:
        raise _missing()
    return entry_guest.reading(db, version, bool(options.get("show_notes")))
