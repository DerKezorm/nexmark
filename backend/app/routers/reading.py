"""The reading view and its highlights (MARK-26).

- ``GET /api/entries/{id}/versions/{version}/reader``: the blocks of the version (``services/reader``), where they came
  from (``html``, ``text``), its highlights and ``may_mark`` (owner and "Bearbeiten", AC-4, EC-1). No text: ``blocks``
  empty (EC-2).
- ``POST /api/entries/{id}/versions/{version}/highlights {start, end, color, note?}``: a highlight on global places of
  the blocks (``reader.flat``); 409 ``highlight_overlap`` when it would overlap another (EC-3, EC-5).
- ``PATCH /api/highlights/{id} {color?, note?}``, ``DELETE /api/highlights/{id}`` (AC-5).
- ``GET /api/entries/{id}/highlights``: every highlight of the entry, newest version first, with who and the version's
  date (AC-6).

Reading needs "Lesen" on the list, changing "Bearbeiten"; guests and the extension's key get nothing (EC-9).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import entries, highlights, reads

router = APIRouter(tags=["reading"])


class HighlightIn(BaseModel):
    start: int = Field(ge=0, le=10_000_000)
    end: int = Field(ge=0, le=10_000_000)
    color: str = Field(default="yellow", max_length=16)
    note: str = Field(default="", max_length=4000)


class HighlightChange(BaseModel):
    color: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=4000)


@router.get("/api/entries/{entry_id}/versions/{version_id}/reader", summary="The reading view of a version")
def reader_view(entry_id: int, version_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    shown = highlights.view(db, account.id, entry_id, version_id)
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    reads.mark(db, entry, account.id)  # MARK-29 EC-9
    return shown


@router.post("/api/entries/{entry_id}/versions/{version_id}/highlights", status_code=201,
             summary="Highlight a passage of a version")
def add(entry_id: int, version_id: int, body: HighlightIn, account: Account, db: DbSession) -> dict[str, Any]:
    return highlights.create(db, account.id, entry_id, version_id, body.model_dump())


@router.patch("/api/highlights/{highlight_id}", summary="Change the colour or the note of a highlight")
def change(highlight_id: int, body: HighlightChange, account: Account, db: DbSession) -> dict[str, Any]:
    return highlights.change(db, account.id, highlight_id, body.model_dump(exclude_unset=True))


@router.delete("/api/highlights/{highlight_id}", status_code=204, summary="Remove a highlight")
def remove(highlight_id: int, account: Account, db: DbSession) -> Response:
    highlights.remove(db, account.id, highlight_id)
    return Response(status_code=204)


@router.get("/api/entries/{entry_id}/highlights", summary="Every highlight of an entry")
def of_entry(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entries.reach(db, entry_id, account.id)
    return {"highlights": highlights.of_entry(db, entry_id)}
