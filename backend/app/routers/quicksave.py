"""Saving without the extension (MARK-14): the bookmarklet's small window (``/save``) and the share target of the
installed web app on a phone (``/share``). Both are pages of the app in a signed-in browser; they ask here.

- ``GET /api/quicksave``: the lists the account may save into (inbox first, own ones, shared ones with edit; never one
  it may only read) and "Zuletzt benutzt", the same lists the extension offers.
- ``POST /api/quicksave`` ``{url, list_id, page_title?, note?, watchers?, key}``: saves the link into the list;
  ``state`` ``saved`` or ``already`` (the link is in that list already, nothing twice, even with other ``utm_``
  parts); the entry comes with ``also_in`` (the same address in other lists). ``watchers`` null follows the list's
  defaults, ``[]`` is none. A second request with the same ``key`` gives the entry made by the first.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import entries, extension, lists, once, scheduler, urls

router = APIRouter(prefix="/api/quicksave", tags=["quicksave"])

#: The browser's title is only a stand-in until nexmark fetched the page itself.
TITLE_MAX = 500


class QuickSaveIn(BaseModel):
    url: str = Field(default="", max_length=4096)
    list_id: int
    page_title: str | None = Field(default=None, max_length=2000)
    note: str = Field(default="", max_length=20000)
    watchers: list[Any] | None = Field(default=None, max_length=10)
    key: str = Field(default="", max_length=64)


@router.get("", summary="The lists to save into and the ones used last")
def choices(account: Account, db: DbSession) -> dict[str, Any]:
    writable = extension.writable_lists(db, account.id)
    return {"lists": writable, "recent": extension.recent_ids(extension.prefs_of(db, account.id), writable)}


@router.post("", summary="Save a link from the bookmarklet or the phone's share menu")
def save(body: QuickSaveIn, background: BackgroundTasks, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("quicksave", account.id, body.key) as found:
        made = found()
        if made is not None:
            entry, _list_row, _level = entries.reach(db, made, account.id)
            return {"state": "saved", "entry": entries.detail(db, entry, account.id)}
        clean = urls.clean(body.url)
        list_row, _level = lists.reach(db, body.list_id, account.id, lists.EDIT)
        existing = entries.duplicate_in(db, list_row.id, urls.key(clean))
        if existing is not None:
            extension.remember_list(db, account.id, list_row.id)
            db.commit()
            return {"state": "already", "entry": entries.detail(db, existing, account.id)}
        entry, fetch = entries.create(db, account.id, url=clean, list_id=list_row.id, note=body.note,
                                      watchers=body.watchers)
        title = " ".join(str(body.page_title or "").split())[:TITLE_MAX]
        if title and not entry.page_title:
            # The title the browser or the sharing app gave, until nexmark's own fetch brings the page's.
            entry.page_title = title
            entries.reindex(entry)
        extension.remember_list(db, account.id, list_row.id)
        db.commit()
        once.remember("quicksave", account.id, body.key, entry.id)
    if fetch:
        background.add_task(entries.fetch_now, entry.id)
    background.add_task(scheduler.wake)
    return {"state": "saved", "entry": entries.detail(db, entry, account.id)}
