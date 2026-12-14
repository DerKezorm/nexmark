"""Sharing a list (MARK-10) and its link for guests (MARK-12): the routes of the shared module teilen under
``/api/sharing`` (``vendor/nexteilen``; the dialog "„<Liste>“ teilen", the people of the server, leaving, the
question of the handover when an account is deleted), and what nexmark shows beside them: since when a person has the
list and how many entries it added (the dialog's line "seit … · hat N Einträge hinzugefügt", owner only).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..deps import Account, DbSession
from ..errors import detail
from ..models_lists import OWNER
from ..services import entries, lists, sharing
from ..vendor import nexteilen
from ..vendor.nexteilen import api as nexteilen_api

sharing.install()


def _viewer(account: Account) -> nexteilen.Viewer:
    return sharing.viewer_of(account)


def _refuse(code: str, message: str, status: int, field: str = "") -> Exception:
    return HTTPException(status_code=status, detail=detail(code, message, fields=[field] if field else []))


def _entry_owner(request: Request, account: Account, db: DbSession) -> None:
    """MARK-31 EC-1: only the owner of an entry's list handles its link for guests; whoever else sees the entry gets
    403 (the module would say "not found"), whoever does not 404."""
    if request.path_params.get("kind") != sharing.ENTRY_KIND:
        return
    try:
        entry_id = int(str(request.path_params.get("thing_id", "")))
    except ValueError as exc:
        raise _refuse("not_found", "Not found.", 404) from exc
    entries.reach(db, entry_id, account.id, OWNER)


router = APIRouter()
router.include_router(nexteilen_api.router(
    viewer=_viewer,
    store=sharing.request_store,
    prefix="/api/sharing",
    error=_refuse,
    handover=True,
    schema_names={"LevelIn": "ShareLevelIn", "LinkIn": "ShareLinkIn"},
), dependencies=[Depends(_entry_owner)])


@router.get("/api/lists/{list_id}/sharing-extra", tags=["sharing"],
            summary="Since when each person has the list and how many entries it added (the owner)")
def sharing_extra(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    row, _level = lists.reach(db, list_id, account.id, OWNER)
    return {"people": sharing.people_extra(db, row.id)}
