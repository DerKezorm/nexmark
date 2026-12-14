"""Seeing what changed (MARK-7).

- ``GET /api/changes?topic&list_id&only_new&before&limit``: "Letzte Änderungen", every change of every list the
  account sees, newest first, 100 a page (``next`` for the following one). ``topic``: ``price``, ``word``, ``any``,
  ``dead``. Each item has its ``day`` in the account's time zone, the answer ``today``, ``new_total`` (unseen, whatever
  the filters) and ``others`` (a list of these that other people have too, with their names).
- ``POST /api/changes/seen`` ``{list_id?, events?}``: "Alles als gesehen markieren" (every list, or one), or the
  events given. Seen is per person.
- ``GET /api/entries/{id}/history?before&event``: the versions of an entry with the sentences of their events, the
  events without a version and the areas chosen; ``event``: opened at this change, which is seen then (the answer
  still marks it new).
- ``GET /api/entries/{id}/compare?a&b&scope&area``: two versions as lines (``del``, ``add``, ``same``, ``skip``);
  ``scope`` ``area`` with the area's ``selector`` or ``page``. A version no longer kept: 404 ``version_gone``.
- ``PUT /api/me/zone`` ``{zone}``: the browser's time zone, for the days of "Letzte Änderungen" (and the times of
  MARK-8's notices).

Reading needs "Lesen" on the list.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import changes, entries

router = APIRouter(tags=["changes"])


class Seen(BaseModel):
    list_id: int | None = None
    events: list[int] | None = Field(default=None, max_length=1000)


class ZoneIn(BaseModel):
    zone: str = Field(max_length=changes.ZONE_MAX)


@router.get("/api/changes", summary="Every change of every list I see, newest first")
def recent(account: Account, db: DbSession, topic: str = "", list_id: int | None = None, only_new: bool = False,
           before: int | None = None, limit: int = changes.PAGE_SIZE) -> dict[str, Any]:
    return changes.recent(db, account, topic=topic, list_id=list_id, only_new=only_new, before=before, limit=limit)


@router.post("/api/changes/seen", status_code=204, summary="Mark changes as seen, for me only")
def seen(body: Seen, account: Account, db: DbSession) -> Response:
    if body.events is not None:
        changes.seen_events(db, account.id, body.events)
    else:
        changes.seen_all(db, account.id, body.list_id)
    return Response(status_code=204)


@router.get("/api/entries/{entry_id}/history", summary="The versions of an entry with what changed")
def history(entry_id: int, account: Account, db: DbSession, before: str = "", event: int | None = None,
            limit: int = changes.PAGE_SIZE) -> dict[str, Any]:
    entry, list_row, level = entries.reach(db, entry_id, account.id)
    shown = changes.history(db, entry, list_row, level, account, before=before[:24] or None, limit=limit)
    if event is not None:
        changes.seen_events(db, account.id, [event])
    return shown


@router.get("/api/entries/{entry_id}/compare", summary="Two versions of an entry as lines")
def compare(entry_id: int, a: int, b: int, account: Account, db: DbSession, scope: str = "area",
            area: str = "") -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    return changes.compare(db, entry, a, b, scope=scope, selector=area[:2000])


@router.put("/api/me/zone", status_code=204, summary="My time zone (the browser's)")
def zone(body: ZoneIn, account: Account, db: DbSession) -> Response:
    changes.remember_zone(db, account, body.zone)
    return Response(status_code=204)
