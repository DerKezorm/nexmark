"""Lists (MARK-2): the sidebar, making, changing, ordering, the own view, the watchers' defaults, the trash.

Every answer about one list has the same shape (``services/lists.describe``): ``id``, ``name`` (empty for the inbox,
``inbox`` true), ``color``, ``symbol``, ``level`` (``owner``, ``edit``, ``read``), ``owner``, ``default_view``,
``own_view``, ``view``, ``watch_defaults``, ``shared_with``, ``entries``, ``unseen``, and for the owner the tree
(MARK-22): ``parent_id``, ``path`` (the names above, the top one first), ``depth``. Programs (the browser extension
MARK-13, MARK-17) use the same routes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..models_lists import DEFAULT_COLOR, DEFAULT_SYMBOL, EDIT, OWNER
from ..services import lists, once

router = APIRouter(prefix="/api/lists", tags=["lists"])


class ListIn(BaseModel):
    name: str = Field(default="", max_length=2000)
    #: A key of the palette, an own ``#rrggbb`` or "" for none (finding T9).
    color: str = Field(default=DEFAULT_COLOR, max_length=16)
    #: Any symbol of the ui kit's catalogue (a lucide name).
    symbol: str = Field(default=DEFAULT_SYMBOL, max_length=32)
    #: The watchers every new entry of the list gets (``services/watch_spec``); empty: none (the default).
    watch_defaults: list[Any] = Field(default_factory=list, max_length=50)
    #: The same key for a second click: the same list, never a second one (EC-4).
    key: str = Field(default="", max_length=64)
    #: Below this own list (MARK-22 AC-1); none: on top.
    parent_id: int | None = None


class ParentIn(BaseModel):
    #: The own list it goes into; null: on top (MARK-22 AC-3, AC-4).
    parent: int | None = None
    #: The sibling it stands before; none: last.
    before: int | None = None


class ListChange(BaseModel):
    name: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, max_length=16)
    symbol: str | None = Field(default=None, max_length=32)
    default_view: str | None = Field(default=None, max_length=8)


class DefaultsIn(BaseModel):
    watch_defaults: list[Any] = Field(default_factory=list, max_length=50)
    #: Also for the entries that follow the defaults ("Vorgaben auch auf bestehende Einträge anwenden").
    apply: bool = False


class ViewIn(BaseModel):
    view: str = Field(default="", max_length=8)


class OrderIn(BaseModel):
    section: str = Field(max_length=8)
    ids: list[int] = Field(max_length=10000)
    #: Only the own lists right below this one (null: on top), MARK-22; left out: the whole section as before.
    parent: int | None = None


@router.get("", summary="The own lists (the inbox first), the lists shared with me, the number of all entries")
def listing(account: Account, db: DbSession) -> dict[str, Any]:
    return lists.listing(db, account.id)


@router.post("", summary="Make a list")
def make(body: ListIn, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("list", account.id, body.key) as found:
        made = found()
        if made is not None:
            row, level = lists.reach(db, made, account.id)
            return lists.describe(db, row, level, account.id)
        row = lists.create(db, account.id, name=body.name, color=body.color, symbol=body.symbol,
                           watch_defaults=body.watch_defaults, parent_id=body.parent_id)
        once.remember("list", account.id, body.key, row.id)
        return lists.describe(db, row, OWNER, account.id)


@router.put("/order", status_code=204, summary="Put one section of the sidebar in my order")
def order(body: OrderIn, account: Account, db: DbSession) -> Response:
    lists.reorder(db, account.id, body.section, body.ids, level="parent" in body.model_fields_set,
                  parent_id=body.parent)
    return Response(status_code=204)


@router.get("/trash", summary="My lists in the trash (30 days)")
def trash(account: Account, db: DbSession) -> list[dict[str, Any]]:
    return lists.trash_listing(db, account.id)


@router.post("/trash/{list_id}/restore", summary="Bring a list back from the trash")
def restore(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    row = lists.restore(db, list_id, account.id)
    return lists.describe(db, row, OWNER, account.id)


@router.get("/{list_id}", summary="One list")
def one(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    row, level = lists.reach(db, list_id, account.id)
    return lists.describe(db, row, level, account.id)


@router.patch("/{list_id}", summary="Rename or design a list, or set its default view (the owner)")
def change(list_id: int, body: ListChange, account: Account, db: DbSession) -> dict[str, Any]:
    row, level = lists.reach(db, list_id, account.id, OWNER)
    lists.change(db, row, body.model_dump(exclude_unset=True))
    return lists.describe(db, row, level, account.id)


@router.put("/{list_id}/parent", summary="Hang an own list into another own list, or on top (the owner)")
def parent(list_id: int, body: ParentIn, account: Account, db: DbSession) -> dict[str, Any]:
    row, level = lists.reach(db, list_id, account.id, OWNER)
    lists.set_parent(db, row, account.id, body.parent, body.before)
    return lists.describe(db, row, level, account.id)


@router.get("/{list_id}/trash-question", summary="What the question before the trash names: lists below, entries")
def trash_question(list_id: int, account: Account, db: DbSession) -> dict[str, int]:
    row, _level = lists.reach(db, list_id, account.id, OWNER)
    return lists.trash_question(db, row)


@router.put("/{list_id}/watch-defaults", summary="The watchers every new entry of the list gets (owner and edit)")
def defaults(list_id: int, body: DefaultsIn, account: Account, db: DbSession) -> dict[str, Any]:
    row, level = lists.reach(db, list_id, account.id, EDIT)
    lists.set_defaults(db, row, body.watch_defaults, body.apply)
    return lists.describe(db, row, level, account.id)


@router.put("/{list_id}/view", summary="My own view of a list: rows, tiles, masonry, or the list's default")
def view(list_id: int, body: ViewIn, account: Account, db: DbSession) -> dict[str, Any]:
    row, level = lists.reach(db, list_id, account.id)
    lists.set_view(db, account.id, row.id, body.view)
    return lists.describe(db, row, level, account.id)


@router.delete("/{list_id}", status_code=204, summary="Put a list into the trash (the owner; never the inbox)")
def delete(list_id: int, account: Account, db: DbSession) -> Response:
    row, _level = lists.reach(db, list_id, account.id, OWNER)
    lists.trash(db, row, account.id)
    return Response(status_code=204)
