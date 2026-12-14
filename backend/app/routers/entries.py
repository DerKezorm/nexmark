"""Entries (MARK-3): the API the page, the browser extension (MARK-13), the bookmarklet (MARK-14) and the AI tools
(MARK-17) save and change links with.

- ``POST /api/entries/preview`` ``{url, list_id?}``: whether it is a web address, the page's title, description and
  picture (``state``: ``ok``, ``failed`` = the page does not answer, ``local`` = home network, not fetched) and the
  entry it already is in the list (``duplicate``).
- ``POST /api/entries`` ``{url, list_id?, title?, note?, tags?, watchers?, key?}``: saves; without ``list_id`` into the
  inbox. ``watchers`` left out or null follows the list's defaults. The same ``key`` again gives the same entry. A page
  already in the list answers 409 ``duplicate`` with ``entry`` (id, title, list, who, when).
- ``GET /api/entries`` ``?list_id&filter=all|changed|watched|dead&sort=newest|changed|title|price|votes|custom
  &direction=asc|desc&q&tag&cursor&limit``: a page of entries with ``counts`` per filter and ``next`` (the cursor of
  the next page, null at the end). ``direction`` turns price (cheapest first) and votes (most first) round.
  ``custom`` is the list's own order (MARK-28), only with ``list_id``.
- ``POST /api/entries/order`` ``{list_id, ids, after}``: the entries ``ids`` go right below ``after`` (null: on top)
  in the list's own order, keeping their order among themselves; ``after`` "end" puts them last (owner and edit;
  MARK-28).
- ``GET/PATCH/DELETE /api/entries/{id}``: one entry; a change carries only the fields it changes (``title`` empty =
  the page's, ``note``, ``tags``, ``watchers`` null = the list's defaults, ``color`` and ``symbol``: MARK-35, "" for
  none; never with the browser extension's key, 403 ``extension_scope``).
- ``POST /api/entries/{id}/move`` and ``/copy`` ``{list_id}``; ``GET /api/entries/trash``,
  ``POST /api/entries/{id}/restore``; ``GET /api/tags?q`` (the tags the account sees).
- ``GET /api/entries/ids`` with the parameters of the list: every entry of that view in its order, at most 1,000,
  ``more`` if there are more ("Alle auswählen", MARK-19 AC-3).
- ``POST /api/entries/bulk`` ``{action: move|tags|trash|restore|archive|look, ids, target?, tags?, mode: add|replace,
  color?, symbol?, key?}``: several entries at once (MARK-19; ``look`` sets the colour and the symbol given, MARK-35),
  each checked on its own; ``done``, ``ids`` (changed) and ``skipped`` (ids per reason) back.
- ``GET /api/tags/overview``: every tag on entries I see with ``count`` and ``read_only`` (of them in lists I only
  read); ``POST /api/tags/rename`` ``{from, to, merge}``, ``POST /api/tags/merge`` ``{from, to}``,
  ``POST /api/tags/delete`` ``{name}`` change the entries I may change (MARK-20); ``changed`` and ``kept`` back.
  409 ``tag_exists`` (``name``) asks whether to merge, 409 ``tag_elsewhere`` refuses a change of case others see.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession, by_extension
from ..errors import error
from ..models_lists import EDIT, OWNER
from ..services import bulk, entries, once, order, reads, scheduler, tag_admin

router = APIRouter(prefix="/api/entries", tags=["entries"])
tags_router = APIRouter(prefix="/api/tags", tags=["entries"])


class PreviewIn(BaseModel):
    url: str = Field(default="", max_length=4096)
    list_id: int | None = None


class EntryIn(BaseModel):
    url: str = Field(default="", max_length=4096)
    list_id: int | None = None
    title: str | None = Field(default=None, max_length=2000)
    note: str = Field(default="", max_length=40000)
    tags: list[str] = Field(default_factory=list, max_length=200)
    watchers: list[Any] | None = Field(default=None, max_length=50)
    color: str = Field(default="", max_length=16)
    symbol: str = Field(default="", max_length=32)
    key: str = Field(default="", max_length=64)


#: MARK-35: the fields of an entry's mark, which only a person or an AI tool changes (EC-1).
LOOK_FIELDS = ("color", "symbol")


class EntryChange(BaseModel):
    title: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=40000)
    tags: list[str] | None = Field(default=None, max_length=200)
    watchers: list[Any] | None = Field(default=None, max_length=50)
    color: str | None = Field(default=None, max_length=16)
    symbol: str | None = Field(default=None, max_length=32)
    #: The ``updated_at`` the page knew (MARK-10 EC-13): someone changed the entry since, then 409 ``entry_changed``
    #: and nothing is written; the page shows the new state.
    seen: str | None = Field(default=None, max_length=40)


class BulkIn(BaseModel):
    action: str = Field(max_length=16)
    ids: list[int] = Field(default_factory=list, max_length=bulk.MOST)
    target: int | None = None
    tags: list[str] | None = Field(default=None, max_length=200)
    mode: str = Field(default="add", max_length=16)
    color: str | None = Field(default=None, max_length=16)
    symbol: str | None = Field(default=None, max_length=32)
    key: str = Field(default="", max_length=64)


class TargetIn(BaseModel):
    list_id: int
    key: str = Field(default="", max_length=64)


@router.post("/preview", summary="Check an address and fetch the page's title and picture for the save dialog")
def preview(body: PreviewIn, account: Account, db: DbSession) -> dict[str, Any]:
    return entries.preview(db, account.id, body.url, body.list_id)


@router.post("", status_code=201, summary="Save a link (into the inbox without a list)")
def create(body: EntryIn, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("entry", account.id, body.key) as found:
        made = found()
        if made is not None:
            entry, _list_row, _level = entries.reach(db, made, account.id)
            return entries.detail(db, entry, account.id)
        entry, fetch = entries.create(db, account.id, url=body.url, list_id=body.list_id, title=body.title,
                                      note=body.note, tags=body.tags, watchers=body.watchers, color=body.color,
                                      symbol=body.symbol)
        once.remember("entry", account.id, body.key, entry.id)
    if fetch:
        background.add_task(entries.fetch_now, entry.id)
    background.add_task(scheduler.wake)
    return entries.detail(db, entry, account.id)


@router.get("", summary="A page of entries of a list, or of every list I see")
def listing(account: Account, db: DbSession, list_id: int | None = None, filter: str = "all",
            sort: str = "newest", direction: str = "", q: str = "", tag: str = "", cursor: str = "",
            limit: int = 50) -> dict[str, Any]:
    offset = int(cursor) if cursor.isdigit() else 0
    ascending = {"asc": True, "desc": False}.get(direction)
    return entries.listing(db, account.id, list_id=list_id, shown=filter, order=sort, query=q[:200], tag=tag[:200],
                           offset=offset, limit=limit, ascending=ascending)


@router.get("/ids", summary="Every entry of a view of a list, at most 1,000 (\"Alle auswählen\")")
def listing_ids(account: Account, db: DbSession, list_id: int | None = None, filter: str = "all",
                sort: str = "newest", direction: str = "", q: str = "", tag: str = "") -> dict[str, Any]:
    ascending = {"asc": True, "desc": False}.get(direction)
    return entries.listing_ids(db, account.id, list_id=list_id, shown=filter, order=sort, query=q[:200],
                               tag=tag[:200], ascending=ascending, most=bulk.MOST)


class OrderIn(BaseModel):
    list_id: int
    ids: list[Any] = Field(default_factory=list, max_length=1000)
    after: Any = None


@router.post("/order", summary="Put entries at another place in the list's own order")
def put_in_order(body: OrderIn, account: Account, db: DbSession) -> dict[str, Any]:
    return order.place(db, body.list_id, account.id, body.ids, body.after)


@router.post("/bulk", summary="Move, tag, trash, restore or archive several entries at once")
def at_once(body: BulkIn, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    answer = bulk.run(db, account.id, action=body.action, ids=body.ids, target=body.target, tags=body.tags,
                      mode=body.mode, color=body.color, symbol=body.symbol, key=body.key)
    if body.action == "archive" and answer["done"]:
        background.add_task(scheduler.wake)
    return answer


@router.get("/trash", summary="Deleted entries of the lists I own or may edit (30 days)")
def trash(account: Account, db: DbSession) -> list[dict[str, Any]]:
    return entries.trash_listing(db, account.id)


@router.get("/{entry_id}", summary="One entry with everything its page shows")
def one(entry_id: int, account: Account, db: DbSession, opened: bool = False) -> dict[str, Any]:
    """``opened``: somebody opened the entry's page (not a refresh of it); "Neu geändert" and "Wieder erreichbar"
    are seen then (MARK-5, MARK-6, MARK-7). The answer still shows them this once, the next one no longer."""
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    shown = entries.detail(db, entry, account.id)
    if opened:
        for hook in entries.ON_OPEN:
            hook(db, entry, account.id)
    return shown


@router.post("/{entry_id}/read", status_code=204, summary="The entry's link was opened from nexmark (read)")
def read(entry_id: int, account: Account, db: DbSession) -> Response:
    """MARK-29 EC-9: the entry counts as read for this account ("ist:ungelesen")."""
    entry, _list_row, _level = entries.reach(db, entry_id, account.id)
    reads.mark(db, entry, account.id)
    return Response(status_code=204)


@router.patch("/{entry_id}", summary="Change title, note, tags, watchers, colour or symbol; only the fields sent")
def change(entry_id: int, body: EntryChange, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    given = body.model_dump(exclude_unset=True)
    if by_extension(request) and any(field in given for field in LOOK_FIELDS):
        # MARK-35 EC-1: the browser extension's key never sets an entry's mark.
        raise error("extension_scope", "The browser extension's key does not reach this.", 403)
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    seen = given.pop("seen", None)
    if seen and seen != entry.updated_at.isoformat():
        raise error("entry_changed", "Someone changed this entry in the meantime.", 409)
    entries.change(db, entry, given, by=account.id)
    return entries.detail(db, entry, account.id)


@router.post("/{entry_id}/move", summary="Move an entry of an own list into another list I may edit")
def move(entry_id: int, body: TargetIn, account: Account, db: DbSession) -> dict[str, Any]:
    entry, list_row, _level = entries.reach(db, entry_id, account.id, OWNER)
    entries.move(db, entry, list_row, body.list_id, account.id)
    return entries.detail(db, entry, account.id)


@router.post("/{entry_id}/copy", status_code=201, summary="Copy an entry into a list I may edit (also from read)")
def copy(entry_id: int, body: TargetIn, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("copy", account.id, body.key) as found:
        made = found()
        if made is not None:
            entry, _list_row, _level = entries.reach(db, made, account.id)
            return entries.detail(db, entry, account.id)
        source, _list_row, _level = entries.reach(db, entry_id, account.id)
        entry = entries.copy(db, source, body.list_id, account.id)
        once.remember("copy", account.id, body.key, entry.id)
    return entries.detail(db, entry, account.id)


@router.delete("/{entry_id}", status_code=204, summary="Put an entry into the trash (owner and edit)")
def delete(entry_id: int, account: Account, db: DbSession) -> Response:
    entry, _list_row, _level = entries.reach(db, entry_id, account.id, EDIT)
    entries.trash(db, entry, account.id)
    return Response(status_code=204)


@router.post("/{entry_id}/restore", summary="Bring an entry back from the trash")
def restore(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    entry = entries.restore(db, entry_id, account.id)
    return entries.detail(db, entry, account.id)


@tags_router.get("", summary="The tags on entries I see, those starting with the typed text first")
def tag_suggestions(account: Account, db: DbSession, q: str = "") -> list[str]:
    return entries.suggest_tags(db, account.id, q[:100])


class TagRenameIn(BaseModel):
    source: str = Field(alias="from", max_length=400)
    to: str = Field(default="", max_length=400)
    merge: bool = False


class TagNameIn(BaseModel):
    name: str = Field(max_length=400)


@tags_router.get("/overview", summary="Every tag on entries I see, with how many (MARK-20)")
def tag_overview(account: Account, db: DbSession) -> list[dict[str, Any]]:
    return tag_admin.overview(db, account.id)


@tags_router.post("/rename", summary="Rename a tag on the entries I may change; onto an existing one with merge")
def tag_rename(body: TagRenameIn, account: Account, db: DbSession) -> dict[str, Any]:
    return tag_admin.rename(db, account.id, body.source, body.to, body.merge)


@tags_router.post("/merge", summary="Merge a tag into another one on the entries I may change")
def tag_merge(body: TagRenameIn, account: Account, db: DbSession) -> dict[str, Any]:
    return tag_admin.merge_into(db, account.id, body.source, body.to)


@tags_router.post("/delete", summary="Take a tag off the entries I may change; the entries stay")
def tag_delete(body: TagNameIn, account: Account, db: DbSession) -> dict[str, Any]:
    return tag_admin.remove(db, account.id, body.name)
