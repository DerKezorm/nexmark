"""What a click on an entry opens, per account (MARK-34).

- ``GET /api/me/click``: ``{target}``, one of ``original`` (default), ``detail``, ``reader``, ``copy``.
- ``PUT /api/me/click`` ``{target}``: keeps it for the account on every device (AC-1); anything else 422.

Every row and entry says where its targets lead (``click`` with ``reader`` and ``copy``, ``services/click.py``).
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import click

router = APIRouter(tags=["click"])


class ClickIn(BaseModel):
    target: str = Field(max_length=16)


@router.get("/api/me/click", summary="What a click on an entry opens for me")
def current(account: Account) -> dict[str, str]:
    return {"target": click.target_of(account)}


@router.put("/api/me/click", summary="Choose what a click on an entry opens for me")
def choose(body: ClickIn, account: Account, db: DbSession) -> dict[str, str]:
    return {"target": click.choose(db, account, body.target)}
