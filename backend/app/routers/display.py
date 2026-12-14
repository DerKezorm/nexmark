"""How I see my entries (MARK-33): the view of "Alle Einträge", the columns of tiles and masonry, the fields.

- ``GET /api/me/display``: ``{all_view, columns: {tiles|masonry: {phone|tablet|desktop: "auto" | n}}, fields:
  {image, symbol, title, site, description, tags, list, date, watch: bool}}`` with the defaults filled in.
- ``PUT /api/me/display`` with any part of it (``{"columns": {"masonry": {"desktop": 5}}}``): kept for the account
  on every device, the rest stays; an unknown view, size, number (above 2 / 4 / 6) or field, or the title off: 422.

Every row carries the shape of its preview as ``preview_ratio`` (height by width), ``services/display.py``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from ..deps import Account, DbSession
from ..services import display

router = APIRouter(tags=["display"])


class DisplayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all_view: Any = None
    columns: Any = None
    fields: Any = None


@router.get("/api/me/display", summary="How I see my entries: view of all entries, columns, fields")
def current(account: Account) -> dict[str, Any]:
    return display.current(account)


@router.put("/api/me/display", summary="Change how I see my entries; what is not named stays")
def change(body: DisplayIn, account: Account, db: DbSession) -> dict[str, Any]:
    return display.change(db, account, body.model_dump(exclude_unset=True))
