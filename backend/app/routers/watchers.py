"""The watchers of an entry and the defaults of a list (MARK-5).

- ``GET /api/entries/{id}/watchers``: ``follows_default``, the list with its defaults, the beats allowed on this
  server, ``file_only`` (a PDF or picture: only every change) and every watcher with what it found.
- ``POST /api/entries/{id}/watchers`` ``{kind, every?, price_when?, target?, words?, area?, exclusions?,
  threshold?}``: one more watcher ("Wächter hinzufügen"); the entry is then "Eigene".
- ``PATCH /api/entries/{id}/watchers/{watcher}``: only the fields sent (the last change wins per field); ``area``
  ``{selector, name}`` sets the area (by a click into the screenshot, or with MARK-13 through the extension), null
  "Ganze Seite".
- ``DELETE …/{watcher}``: "Wächter entfernen". ``POST …/{watcher}/check``: "Jetzt prüfen" (``asked`` false while a
  check runs). ``POST …/{watcher}/pause`` and ``/resume``.
- ``POST /api/entries/{id}/watchers/default``: back to the list's defaults ("Vorgabe").
- ``GET /api/entries/{id}/events``: what the watchers found, newest first.
- ``GET /api/entries/{id}/price``: the one price of the newest version ("Preis erkannt"), null for none or several;
  with ``?selector=`` the price in that area of the newest version ("Gefunden: …" right after choosing it), with
  ``known`` false when the version does not know the area.
- ``POST /api/watch/price`` ``{text, struck?, currency?}``: the price in a text (an area's text, "Gefunden: …"), the
  texts the page shows struck through left out, a bare number in ``currency`` (the browser extension's bar).
- ``GET /api/lists/{id}/watchers``: every entry of the list with its watchers, "Vorgabe" or "Eigene", and the numbers.

Reading needs "Lesen" on the list, changing "Bearbeiten" (AC-15).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..errors import error
from ..models_entries import EntryWatcher
from ..models_lists import EDIT
from ..services import archive, entries, lists, prices, watchers

router = APIRouter(tags=["watchers"])


class PriceIn(BaseModel):
    text: str = Field(max_length=20000)
    struck: list[str] = Field(default_factory=list, max_length=50)
    currency: str = Field(default="", max_length=8)


def _watcher(db: DbSession, entry_id: int, watcher_id: int) -> EntryWatcher:
    row = db.get(EntryWatcher, watcher_id)
    if row is None or row.entry_id != entry_id:
        raise error("not_found", "Not found.", 404)
    return row


def _overview(db: DbSession, entry_id: int, account_id: int) -> dict[str, Any]:
    entry, list_row, level = entries.reach(db, entry_id, account_id)
    return watchers.overview(db, entry, list_row, level)


@router.get("/api/entries/{entry_id}/watchers", summary="The watchers of an entry with what they found")
def listing(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    return _overview(db, entry_id, account.id)


@router.post("/api/entries/{entry_id}/watchers", summary="One more watcher (the entry then has its own)")
def add(entry_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    watchers.add(db, entry, body)
    return _overview(db, entry_id, account.id)


@router.post("/api/entries/{entry_id}/watchers/default", summary="Back to the list's defaults")
def follow(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    watchers.follow(db, entry)
    return _overview(db, entry_id, account.id)


@router.patch("/api/entries/{entry_id}/watchers/{watcher_id}", summary="Change a watcher; only the fields sent")
def change(entry_id: int, watcher_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    watchers.update(db, entry, _watcher(db, entry_id, watcher_id), body)
    return _overview(db, entry_id, account.id)


@router.delete("/api/entries/{entry_id}/watchers/{watcher_id}", summary="Remove a watcher")
def remove(entry_id: int, watcher_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    watchers.remove(db, entry, _watcher(db, entry_id, watcher_id))
    return _overview(db, entry_id, account.id)


@router.post("/api/entries/{entry_id}/watchers/{watcher_id}/check", summary="Check now")
def check(entry_id: int, watcher_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    asked = watchers.check_now(db, entry, _watcher(db, entry_id, watcher_id))
    return {**_overview(db, entry_id, account.id), "asked": asked}


@router.post("/api/entries/{entry_id}/watchers/{watcher_id}/pause", summary="Pause a watcher")
def pause(entry_id: int, watcher_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entries.reach(db, entry_id, account.id, EDIT)
    watchers.pause(db, _watcher(db, entry_id, watcher_id), account.id)
    return _overview(db, entry_id, account.id)


@router.post("/api/entries/{entry_id}/watchers/{watcher_id}/resume", summary="Resume a paused watcher")
def resume(entry_id: int, watcher_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entries.reach(db, entry_id, account.id, EDIT)
    watchers.resume(db, _watcher(db, entry_id, watcher_id))
    return _overview(db, entry_id, account.id)


@router.get("/api/entries/{entry_id}/events", summary="What the watchers found, newest first")
def events(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    return {"events": watchers.events_of(db, entry.id)}


@router.get("/api/entries/{entry_id}/price", summary="The one price of the newest version, or of one area of it")
def page_price(entry_id: int, account: Account, db: DbSession,
               selector: str | None = Query(default=None, max_length=2000)) -> dict[str, Any]:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    known, found = watchers.price_on(archive.latest(db, entry.id), {"selector": selector} if selector else None)
    return {"price": prices.shown(found) if found else None, "known": known}


@router.post("/api/watch/price", summary="The price in a text (an area's)")
def text_price(body: PriceIn, account: Account) -> dict[str, Any]:
    del account
    struck = {price.value for each in body.struck for price in prices.find(each[:200])}
    facts = prices.Facts(currency=prices.sign(body.currency), struck=struck)
    found = prices.main(body.text, area=True, facts=facts)
    return {"price": prices.shown(found) if found else None}


@router.get("/api/lists/{list_id}/watchers", summary="Every entry of a list with its watchers, Vorgabe or Eigene")
def of_list(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    row, _level = lists.reach(db, list_id, account.id)
    return watchers.list_watchers(db, row)
