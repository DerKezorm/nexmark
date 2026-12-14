"""Feeds (MARK-30): subscriptions of the account, and the feeds of a list's link for guests.

- ``GET /api/feeds``: the account's subscriptions with their state (AC-5).
- ``POST /api/feeds/check {url}``: whether the address is a feed, or a page naming one; its title and number of
  articles (AC-1). Refusals ``feed_no_answer``, ``feed_not_feed``, ``feed_home``, ``feed_too_big`` (422).
- ``POST /api/feeds {url, list_id, every, name}``: subscribes (``every`` 1, 6 or 24 hours) and pulls at once;
  ``feed_exists`` (409) for an address subscribed already.
- ``PATCH /api/feeds/{id} {name?, list_id?, every?, paused?}``, ``DELETE /api/feeds/{id}`` (the entries stay),
  ``POST /api/feeds/{id}/pull`` ("Jetzt prüfen") (AC-6).
- The key of the browser extension reaches only ``check`` and subscribing (EC-8, ``deps.EXTENSION_REACHES``).
- ``GET /g/{token}/rss`` and ``/g/{token}/atom``: RSS 2.0 and Atom of a list behind its link for guests, the newest
  50 entries (AC-8); 404 like the guest page once the link ends, and always for a link with a password (AC-9, EC-9).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import feeds, netguard, sharing
from ..vendor import nexteilen
from . import guest

router = APIRouter(prefix="/api/feeds", tags=["feeds"])
guest_router = APIRouter(tags=["guest"])


class CheckIn(BaseModel):
    url: str = Field(default="", max_length=4000)


class SubscribeIn(BaseModel):
    url: str = Field(default="", max_length=4000)
    list_id: Any = None
    every: Any = 6
    name: str = Field(default="", max_length=1000)


@router.get("", summary="The feeds the account subscribed to")
def listing(account: Account, db: DbSession) -> dict[str, Any]:
    return {"items": feeds.listing(db, account.id)}


@router.post("/check", summary="Whether an address is a feed, its title and number of articles")
def check(body: CheckIn, account: Account, db: DbSession) -> dict[str, Any]:
    allow_home = netguard.home_allowed(db)
    return feeds.check(allow_home, body.url)


@router.post("", summary="Subscribe to a feed", status_code=201)
def subscribe(body: SubscribeIn, account: Account, db: DbSession) -> dict[str, Any]:
    feed = feeds.subscribe(db, account.id, url=body.url, list_id=body.list_id, every=body.every, name=body.name)
    feed_id = feed.id
    feeds.pull(feed_id)
    db.expire_all()
    return feeds.view(db, feeds.mine(db, account.id, feed_id))


@router.patch("/{feed_id}", summary="Change, pause or go on with a feed")
def change(feed_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    return feeds.view(db, feeds.change(db, account.id, feed_id, body))


@router.delete("/{feed_id}", status_code=204, summary="Unsubscribe; the entries stay")
def drop(feed_id: int, account: Account, db: DbSession) -> Response:
    feeds.drop(db, account.id, feed_id)
    return Response(status_code=204)


@router.post("/{feed_id}/pull", summary="Pull a feed now")
def pull(feed_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    feeds.mine(db, account.id, feed_id)
    feeds.pull(feed_id)
    db.expire_all()
    return feeds.view(db, feeds.mine(db, account.id, feed_id))


def _guest_feed(token: str, kind: str, request: Request, db: DbSession) -> Response:
    row, link = guest._found(db, token)
    if nexteilen.guest.needs_password(link):
        raise guest._gone()
    show_notes = bool(nexteilen.guest.options_of(guest._kind(), link).get("show_notes"))
    page_url = f"{sharing.guest_base(db, str(request.base_url).rstrip('/'))}/g/{token}"
    body = feeds.guest_feed(db, row, kind, page_url, f"{page_url}/{kind}", show_notes, guest._owner_name(db, row))
    media = "application/rss+xml" if kind == "rss" else "application/atom+xml"
    return Response(body, media_type=f"{media}; charset=utf-8",
                    headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'none'; sandbox"})


@guest_router.get("/g/{token}/rss", summary="RSS 2.0 of a list behind its link for guests")
def guest_rss(token: str, request: Request, db: DbSession) -> Response:
    return _guest_feed(token, "rss", request, db)


@guest_router.get("/g/{token}/atom", summary="Atom of a list behind its link for guests")
def guest_atom(token: str, request: Request, db: DbSession) -> Response:
    return _guest_feed(token, "atom", request, db)
