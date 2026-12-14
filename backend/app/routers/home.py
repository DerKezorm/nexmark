"""Pinning entries and the home page (MARK-21).

- ``PUT /api/entries/{id}/pin`` and ``DELETE /api/entries/{id}/pin``: pin or unpin for me only; any entry I see, also
  with "Lesen"; twice does no harm.
- ``GET /api/home``: my sections in my order with up to 6 entries each and their number; ``layout`` and ``default``.
- ``PUT /api/home/layout`` ``{sections: ["pinned", "changed", "recent", "list:<id>", ...]}``: keeps them for me.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import home

router = APIRouter(tags=["home"])


class LayoutIn(BaseModel):
    sections: list[str] = Field(default_factory=list, max_length=100)


@router.put("/api/entries/{entry_id}/pin", summary="Pin an entry, for me only")
def pin(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    return home.pin(db, entry_id, account.id)


@router.delete("/api/entries/{entry_id}/pin", summary="Unpin an entry")
def unpin(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    return home.unpin(db, entry_id, account.id)


@router.get("/api/home", summary="My home page: my sections with their newest entries")
def page(account: Account, db: DbSession) -> dict[str, Any]:
    return home.page(db, account.id)


@router.put("/api/home/layout", summary="Keep the sections of my home page and their order")
def save_layout(body: LayoutIn, account: Account, db: DbSession) -> dict[str, Any]:
    home.save_layout(db, account.id, body.sections)
    return home.page(db, account.id)
