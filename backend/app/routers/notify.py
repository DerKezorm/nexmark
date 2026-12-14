"""Notifications (MARK-8).

- ``GET /api/notify``: the account's ways (mail, ntfy, nexsift) with the last test and the trouble of a failing way,
  quiet hours, the daily and weekly moments in the account's time zone, the defaults and every list with its beats.
- ``PUT /api/notify``: changes what is given: ``mail``, ``ntfy {on, server, topic}``, ``nexsift {on, url}``,
  ``quiet {on, from, to}``, ``daily`` ("18:00"), ``weekly {day (0 = Monday), time}``, ``weekly_mail``,
  ``daily_mail``. Spaces at the ends go; a server without http/https, an empty topic or one with spaces, nexsift
  without an address: 422 ``invalid_input`` with ``fields``. Mail without a mail server or a confirmed address: 422
  ``mail_not_ready``.
- ``POST /api/notify/probe {way}``: one test notice at once; the result stays beside the way.
- ``GET`` / ``PUT /api/lists/{id}/notify``: the person's beats for a list per kind (``price``, ``word``, ``dead``,
  ``any``: ``now``, ``daily``, ``weekly``, ``off``), its ways (null: the account's) and bundling; "Lesen" is enough,
  each person sets only their own.
- ``GET`` / ``PUT /api/entries/{id}/notify``: an entry's own beat (null: the list's), ``quiet_through``,
  ``mail_off``.
- ``GET /api/notify/stop?t=``, ``POST /api/notify/stop?t=`` (also as the one click of ``List-Unsubscribe-Post``),
  ``POST /api/notify/stop/undo?t=``: unsubscribing from a mail without signing in; only mail, never ntfy or nexsift.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from .. import middleware
from ..deps import Account, DbSession
from ..services import entries, lists, notify

router = APIRouter(tags=["notify"])

#: The one click of a mail program (RFC 8058) brings no header of nexmark's; the signed link is the wall.
middleware.PROGRAM_PATHS = middleware.PROGRAM_PATHS | {"/api/notify/stop"}


def _me(db, account):
    """The account in this request's session (the one of the sign-in check is another), so that a change is seen."""
    return db.get(type(account), account.id) or account


class ProbeIn(BaseModel):
    way: str


@router.get("/api/notify", summary="My notification settings")
def shown(account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    return notify.shown(db, account)


@router.put("/api/notify", summary="Change my notification settings")
def save(body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    notify.save(db, account, body)
    db.commit()
    return notify.shown(db, account)


@router.post("/api/notify/probe", summary="Send a test notice on one way")
def probe(body: ProbeIn, account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    return notify.probe(db, account, body.way)


@router.get("/api/lists/{list_id}/notify", summary="My notices for a list")
def list_shown(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    row, _level = lists.reach(db, list_id, account.id)
    return notify.list_shown(db, account, row)


@router.put("/api/lists/{list_id}/notify", summary="Change my notices for a list")
def list_save(list_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    row, _level = lists.reach(db, list_id, account.id)
    notify.save_list(db, account, row, body)
    return notify.list_shown(db, account, row)


@router.get("/api/entries/{entry_id}/notify", summary="My notices for an entry")
def entry_shown(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    entry, _row, _level = entries.reach(db, entry_id, account.id)
    return notify.entry_shown(db, account, entry)


@router.put("/api/entries/{entry_id}/notify", summary="Change my notices for an entry")
def entry_save(entry_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    account = _me(db, account)
    entry, _row, _level = entries.reach(db, entry_id, account.id)
    notify.save_entry(db, account, entry, body)
    return notify.entry_shown(db, account, entry)


async def _token(request: Request, t: str) -> str:
    if t:
        return t
    try:
        body = await request.json()
    except ValueError:
        return ""
    return str(body.get("t") or "") if isinstance(body, dict) else ""


@router.get("/api/notify/stop", summary="What a link from a mail unsubscribes from")
def stop_info(db: DbSession, t: str = "") -> dict[str, Any]:
    return notify.stop_info(db, t)


@router.post("/api/notify/stop", summary="Unsubscribe from a kind of mail, without signing in")
async def stop(request: Request, db: DbSession, t: str = "") -> dict[str, Any]:
    return notify.stop(db, await _token(request, t))


@router.post("/api/notify/stop/undo", summary="Take an unsubscription back")
async def stop_undo(request: Request, db: DbSession, t: str = "") -> dict[str, Any]:
    return notify.stop(db, await _token(request, t), undo=True)
