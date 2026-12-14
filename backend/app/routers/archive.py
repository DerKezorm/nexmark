"""The archive of an entry (MARK-4).

- ``GET /api/entries/{id}/versions?limit``: the versions, newest first, with ``total``, ``keep`` (the entry's own
  choice, null: the list's), ``keep_list`` and ``keep_server`` (MARK-18).
- ``GET /api/entries/{id}/versions/{version}/shot``: the screenshot (JPEG); ``/file``: the PDF or picture as it was;
  ``/boxes``: the blocks of the page with their place, text and CSS selector (choosing an area, MARK-5 and MARK-13).
- ``GET /api/entries/{id}/versions/{version}/pdf`` and ``/html`` (``?download=1``: as a download named after title and
  date): the page as a PDF and as one HTML file (MARK-24 AC-3). The HTML comes in a sandbox without scripts, with
  nothing from outside and no way to nexmark or the account (AC-4); nobody without reading rights gets either (EC-6).
- ``GET /api/entries/{id}/preview``: the entry's own preview picture.
- ``POST /api/entries/{id}/archive``: "Jetzt archivieren" (AC-8), a new version as soon as the website allows.
- ``PATCH /api/entries/{id}/archive`` ``{keep?, always_browser?, confirm?}``: "Fassungen aufbewahren" (``all``, ``50``,
  ``10``, null: as the list) and "Immer im Browser laden" (AC-3). A lower ``keep`` that deletes versions answers 409
  ``keep_less`` with ``versions`` until ``confirm`` is true (EC-6).
- ``PUT /api/lists/{id}/keep`` ``{keep_default, confirm?}``: the list's choice for its entries, the same way.

Reading needs "Lesen" on the list, changing "Bearbeiten".
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..errors import error
from ..models import utcnow
from ..models_archive import Version
from ..models_lists import EDIT
from ..services import archive, entries, lists, scheduler

router = APIRouter(tags=["archive"])

_PRIVATE = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox"}


class ArchiveChange(BaseModel):
    keep: str | None = Field(default=None, max_length=8)
    always_browser: bool | None = None
    confirm: bool = False


class ListKeep(BaseModel):
    keep_default: str = Field(default="all", max_length=8)
    confirm: bool = False


def _keep(value: Any, allow_none: bool) -> str | None:
    if value is None and allow_none:
        return None
    if value not in archive.KEEPS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["keep"])
    return str(value)


#: MARK-24 AC-4: the HTML copy runs nothing, loads nothing and lives in an origin of its own.
_HTML_POLICY = ("sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; "
                "form-action 'none'; base-uri 'none'; frame-ancestors 'self'")
_COPY_HEADERS = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff",
                 "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin"}


def _download_name(version: Version, ending: str) -> str:
    """"<title> <date>.<ending>": the title in letters, digits and a few signs, at most 80 of them (AC-3)."""
    title = re.sub(r"[^\w .,()+-]+", " ", version.title or "", flags=re.UNICODE)
    title = " ".join(title.split())[:80].strip(" .") or "page"
    return f"{title} {version.created_at.strftime('%Y-%m-%d')}.{ending}"


def _version(db: DbSession, entry_id: int, version_id: int) -> Version:
    version = db.get(Version, version_id)
    if version is None or version.entry_id != entry_id:
        raise error("not_found", "Not found.", 404)
    return version


@router.get("/api/entries/{entry_id}/versions", summary="The versions of an entry, newest first")
def versions(entry_id: int, account: Account, db: DbSession,
             limit: int | None = Query(default=None, ge=1, le=1000)) -> dict[str, Any]:
    entry, list_row, _level = entries.reach(db, entry_id, account.id)
    return archive.listing(db, entry, list_row, limit)


@router.get("/api/entries/{entry_id}/versions/{version_id}/shot", summary="The screenshot of a version")
def shot(entry_id: int, version_id: int, account: Account, db: DbSession) -> FileResponse:
    entries.reach(db, entry_id, account.id)
    version = _version(db, entry_id, version_id)
    path = archive.version_dir(version) / archive.SHOT
    if not version.shot_bytes or version.shot_dropped or not path.is_file():
        raise error("not_found", "Not found.", 404)
    return FileResponse(path, media_type="image/jpeg", headers=_PRIVATE)


@router.get("/api/entries/{entry_id}/versions/{version_id}/file", summary="The PDF or picture of a version, as it was")
def file(entry_id: int, version_id: int, account: Account, db: DbSession, download: bool = False) -> FileResponse:
    entries.reach(db, entry_id, account.id)
    version = _version(db, entry_id, version_id)
    path = archive.version_dir(version) / version.file_name if version.file_name else None
    if path is None or version.shot_dropped or not path.is_file():
        raise error("not_found", "Not found.", 404)
    kind = version.file_type or "application/octet-stream"
    inline = kind in ("application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "image/avif")
    # MARK-27 AC-3: an uploaded file downloads with its own name.
    name = version.upload_name or version.file_name
    if download:
        return FileResponse(path, media_type="application/octet-stream", headers=_PRIVATE, filename=name,
                            content_disposition_type="attachment")
    return FileResponse(path, media_type=kind if inline else "application/octet-stream", headers=_PRIVATE,
                        filename=name, content_disposition_type="inline" if inline else "attachment")


def _copy(db: DbSession, account_id: int, entry_id: int, version_id: int, name: str) -> tuple[Version, Any]:
    entries.reach(db, entry_id, account_id)
    version = _version(db, entry_id, version_id)
    path = archive.version_dir(version) / name
    size = version.pdf_bytes if name == archive.PDF_FILE else version.html_bytes
    if not size or version.shot_dropped or not path.is_file():
        raise error("not_found", "Not found.", 404)
    return version, path


@router.get("/api/entries/{entry_id}/versions/{version_id}/pdf", summary="The page of a version as a PDF")
def pdf(entry_id: int, version_id: int, account: Account, db: DbSession, download: bool = False) -> FileResponse:
    version, path = _copy(db, account.id, entry_id, version_id, archive.PDF_FILE)
    # No sandbox here: browsers show no PDF in one. The PDF comes from nexmark's own browser.
    return FileResponse(path, media_type="application/pdf", headers=_COPY_HEADERS,
                        filename=_download_name(version, "pdf"),
                        content_disposition_type="attachment" if download else "inline")


@router.get("/api/entries/{entry_id}/versions/{version_id}/html", summary="The page of a version as one HTML file")
def html(entry_id: int, version_id: int, account: Account, db: DbSession, download: bool = False) -> FileResponse:
    version, path = _copy(db, account.id, entry_id, version_id, archive.HTML_FILE)
    if download:
        return FileResponse(path, media_type="application/octet-stream", headers=_COPY_HEADERS,
                            filename=version.upload_name or _download_name(version, "html"),
                            content_disposition_type="attachment")
    return FileResponse(path, media_type="text/html; charset=utf-8",
                        headers={**_COPY_HEADERS, "Content-Security-Policy": _HTML_POLICY})


@router.get("/api/entries/{entry_id}/versions/{version_id}/boxes",
            summary="Where the blocks of the page lie (choosing an area)")
def boxes(entry_id: int, version_id: int, account: Account, db: DbSession) -> JSONResponse:
    entries.reach(db, entry_id, account.id)
    version = _version(db, entry_id, version_id)
    path = archive.version_dir(version) / archive.BOXES
    if not path.is_file():
        return JSONResponse({"size": [version.shot_width, version.shot_height], "boxes": []})
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        found = {"size": [version.shot_width, version.shot_height], "boxes": []}
    return JSONResponse(found, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/entries/{entry_id}/preview", summary="The entry's own preview picture")
def preview(entry_id: int, account: Account, db: DbSession) -> FileResponse:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    path = archive.entry_dir(entry.id) / archive.PREVIEW
    if entry.preview_at is None or not path.is_file():
        raise error("not_found", "Not found.", 404)
    return FileResponse(path, media_type="image/jpeg", headers=_PRIVATE)


@router.post("/api/entries/{entry_id}/archive", summary="Archive now: a new version with text and screenshot")
def archive_now(entry_id: int, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    if entry.archive_state == "local":
        raise error("home_network", "Addresses in the home network are not fetched.", 409)
    if not entry.url:
        raise error("no_address", "Without an address there is nothing to fetch.", 409)
    entry.archive_due_at = utcnow()
    db.commit()
    background.add_task(scheduler.wake)
    return entries.detail(db, entry, account.id)


@router.patch("/api/entries/{entry_id}/archive",
              summary="How many versions stay, and whether the page always opens in the browser")
def change(entry_id: int, body: ArchiveChange, account: Account, db: DbSession) -> dict[str, Any]:
    entry, list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    given = body.model_fields_set
    if "keep" in given:
        keep = _keep(body.keep, allow_none=True)
        going = archive.surplus_count(db, entry, list_row, keep if keep is not None else list_row.keep_default)
        if going and not body.confirm:
            raise error("keep_less", "Fewer versions stay. Confirm to delete the oldest.", 409, versions=going)
        entry.keep = keep
        archive.trim(db, entry, list_row)
    if "always_browser" in given and body.always_browser is not None:
        entry.always_browser = body.always_browser
    entry.updated_at = utcnow()
    db.commit()
    return entries.detail(db, entry, account.id)


@router.put("/api/lists/{list_id}/keep", summary="How many versions the entries of a list keep")
def list_keep(list_id: int, body: ListKeep, account: Account, db: DbSession) -> dict[str, Any]:
    list_row, level = lists.reach(db, list_id, account.id, EDIT)
    keep = _keep(body.keep_default, allow_none=False)
    assert keep is not None
    going = archive.list_surplus(db, list_row, keep)
    if going and not body.confirm:
        raise error("keep_less", "Fewer versions stay. Confirm to delete the oldest.", 409, versions=going)
    list_row.keep_default = keep
    db.flush()
    archive.trim_list(db, list_row)
    db.commit()
    return lists.describe(db, list_row, level, account.id)
