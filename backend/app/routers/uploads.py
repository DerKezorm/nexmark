"""Files as entries (MARK-27).

- ``POST /api/entries/upload`` (form: ``file``, ``list_id?``, ``title?``, ``note?``, ``tags?`` as a JSON list,
  ``key?``): a new entry without an address with the file as its first version (AC-1, AC-2); 201 with the entry.
- ``POST /api/entries/{id}/versions/upload`` (form: ``file``): the file as the entry's newest version (AC-5).
- ``PUT /api/entries/{id}/preview`` (form: ``file``): an own preview picture (AC-6); ``DELETE``: the page's picture
  again ("Bild der Seite nehmen").

Uploading needs "Bearbeiten" on the list; a guest, a reader and the key of the browser extension get 403 (EC-4).
A file of another kind answers 415 ``file_kind`` (EC-1), a bigger one 413 ``file_too_big`` with ``most`` (MB) before
the body is whole (EC-2), a full data folder 507 ``no_room`` (EC-3); a body that stops halfway makes nothing (EC-8).
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.requests import ClientDisconnect

from ..db import SessionLocal
from ..deps import Account
from ..errors import error
from ..models_lists import EDIT
from ..services import entries, once, uploads

router = APIRouter(tags=["uploads"])


class _Counted:
    """The request's body, stopped as soon as it is bigger than ``most`` (EC-2)."""

    def __init__(self, request: Request, most: int) -> None:
        self.receive = request.receive
        self.most = most
        self.seen = 0

    async def __call__(self) -> Any:
        message = await self.receive()
        if message.get("type") == "http.request":
            self.seen += len(message.get("body", b""))
            if self.seen > self.most:
                raise _TooBig
        return message


class _TooBig(Exception):
    pass


async def read_form(request: Request, most: int) -> tuple[str, bytes, dict[str, str]]:
    """The one file of the form (name and bytes) and its other fields."""
    limit = most + uploads.FORM_EXTRA
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit:
        raise uploads.too_big(most)
    counted = _Counted(request, limit)
    reading = Request(request.scope, counted)
    try:
        form = await reading.form(max_files=1, max_fields=20, max_part_size=64 * 1024)
    except _TooBig:
        raise uploads.too_big(most) from None
    except ClientDisconnect:
        raise error("upload_stopped", "The upload stopped before the file was whole.", 400) from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise error("invalid_input", "The input is not valid.", 422, fields=["file"])
        data = await file.read(most + 1)
        if len(data) > most:
            raise uploads.too_big(most)
        if not data:
            raise uploads.kind_error()
        fields = {key: value for key, value in form.items() if isinstance(value, str)}
        return file.filename or "", data, fields
    finally:
        await form.close()


def _tags(raw: str) -> list[Any]:
    if not raw:
        return []
    try:
        found = json.loads(raw)
    except ValueError:
        raise error("invalid_input", "The input is not valid.", 422, fields=["tags"]) from None
    if not isinstance(found, list):
        raise error("invalid_input", "The input is not valid.", 422, fields=["tags"])
    return found


def _list_id(raw: str) -> int | None:
    if not raw:
        return None
    if not raw.isdigit():
        raise error("invalid_input", "The input is not valid.", 422, fields=["list_id"])
    return int(raw)


@router.post("/api/entries/upload", status_code=201, summary="Save a file as an entry without an address")
async def upload_entry(request: Request, account: Account) -> dict[str, Any]:
    name, data, fields = await read_form(request, uploads.FILE_MOST)
    key = fields.get("key", "")[:64]

    def save() -> dict[str, Any]:
        with SessionLocal() as db, once.held("upload", account.id, key) as found:
            made = found()
            if made is not None:
                entry, _list_row, _level = entries.reach(db, made, account.id)
                return entries.detail(db, entry, account.id)
            entry = uploads.create(db, account.id, name=name, data=data, list_id=_list_id(fields.get("list_id", "")),
                                   title=fields.get("title") or None, note=fields.get("note", ""),
                                   tags=_tags(fields.get("tags", "")))
            once.remember("upload", account.id, key, entry.id)
            return entries.detail(db, entry, account.id)

    return await run_in_threadpool(save)


def _reach_editable(entry_id: int, account_id: int) -> None:
    with SessionLocal() as db:
        entries.reach(db, entry_id, account_id, EDIT)


@router.post("/api/entries/{entry_id}/versions/upload", summary="Add a file as the newest version of an entry")
async def upload_version(entry_id: int, request: Request, account: Account) -> dict[str, Any]:
    # Rights first: nobody without "Bearbeiten" gets to send 25 MB (EC-4).
    await run_in_threadpool(_reach_editable, entry_id, account.id)
    name, data, _fields = await read_form(request, uploads.FILE_MOST)

    def save() -> dict[str, Any]:
        with SessionLocal() as db:
            entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
            uploads.add_version(db, entry, name=name, data=data)
            return entries.detail(db, entry, account.id)

    return await run_in_threadpool(save)


@router.put("/api/entries/{entry_id}/preview", summary="An own picture as the entry's preview")
async def own_preview(entry_id: int, request: Request, account: Account) -> dict[str, Any]:
    await run_in_threadpool(_reach_editable, entry_id, account.id)
    _name, data, _fields = await read_form(request, uploads.PREVIEW_MOST)

    def save() -> dict[str, Any]:
        with SessionLocal() as db:
            entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
            uploads.set_preview(db, entry, data)
            return entries.detail(db, entry, account.id)

    return await run_in_threadpool(save)


@router.delete("/api/entries/{entry_id}/preview", summary="The page's picture as the preview again")
def page_preview(entry_id: int, account: Account) -> dict[str, Any]:
    with SessionLocal() as db:
        entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
        uploads.page_preview(db, entry)
        return entries.detail(db, entry, account.id)
