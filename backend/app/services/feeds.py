"""Feeds in both directions (MARK-30).

(a) Subscriptions (``models_feeds``): an account subscribes to a feed's address (or a page naming one in its head,
AC-1) into a list it may add to, with a beat of 1, 6 or 24 hours. ``pull`` fetches the feed through the simple fetch
behind the home-network wall at every hop (``fetcher.get``, at most 5 MB, EC-1, EC-2) and makes its new articles into
entries like saving does (``entries.create``: the list's default watchers, the archive, the search, AC-3), with the
origin "Aus dem Feed <Name>" (``added_via`` ``{"feed": name}``). The first pull takes the newest 20, every later one
at most 100 (EC-5); every article of a feed is remembered (``feed_items``) whether it became an entry or not, so old
ones never follow and a deleted one never comes back (AC-2, AC-4). An address already in the list, in the trash too,
makes no second entry. A list in the trash, gone or out of reach makes nothing and says why; it runs on when the list
is back (EC-3). A blocked account's feeds rest, a deleted account's go with it (EC-7). After 5 failed pulls in a row
a feed is pulled daily until it answers again (EC-2); a permanent redirect moves its address (EC-11).

The beat: ``next_at`` after each pull, so a server that was off pulls each feed once (EC-6). The job "feeds" looks
every minute and pulls what is due in a thread of its own, so a slow feed holds up no other job.

(b) The feeds of a list's link for guests (``/g/<token>/rss`` and ``/atom``, ``rss`` and ``atom``): RSS 2.0 or
Atom with the list's name and its newest 50 entries (title, address, date, the note only with "Notizen zeigen",
AC-8). Written with ElementTree, control characters dropped, so it is valid XML whatever the titles hold (EC-10).
"""

from __future__ import annotations

import html
import logging
import re
import threading
from datetime import datetime, timedelta
from typing import Any
from xml.etree import ElementTree

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import Account, utcnow
from ..models_entries import Entry
from ..models_feeds import EVERY_HOURS, NAME_MAX, Feed, FeedItem
from ..models_lists import BookmarkList
from . import cleanup, entries, fetcher, lists, netguard, scheduler, urls
from .feeds_read import NotFeed, Parsed, discover, looks_like_html, parse

logger = logging.getLogger("nexmark.feeds")

#: The largest feed read (EC-2).
FEED_MOST = 5 * 1024 * 1024
#: Articles the first pull takes, and the most any later one takes (AC-2, EC-5).
FIRST_MOST = 20
PULL_MOST = 100
#: Failed pulls in a row after which a feed is pulled daily (EC-2).
SLOW_AFTER = 5
#: Feeds one account may have (a choice of the build, B497).
FEEDS_MOST = 200
#: Feeds pulled in one round of the job; the rest follow a minute later.
ROUND_MOST = 30
#: Entries in the feed of a guest link (AC-8).
GUEST_MOST = 50

OK, ERROR, NEW = "ok", "error", "new"
#: Why a feed fails, as the card says it (AC-5).
NO_ANSWER, NOT_FEED, HOME, LIST_GONE, NO_RIGHT, TOO_BIG = (
    "no_answer", "not_feed", "home", "list_gone", "no_right", "too_big")

_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


class FeedError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --- Fetching -------------------------------------------------------------------------------------------------------


def _get(url: str, allow_home: bool) -> fetcher.Raw:
    raw = fetcher.get(url, allow_home=allow_home, most=FEED_MOST)
    if raw.state == "local":
        raise FeedError(HOME)
    if raw.error == "too_big":
        raise FeedError(TOO_BIG)
    if raw.state != "ok" or raw.status is None or not 200 <= raw.status < 300:
        raise FeedError(NO_ANSWER)
    return raw


def fetch(url: str, allow_home: bool) -> tuple[Parsed, str, str]:
    """The feed at ``url`` (or the first one the page there names in its head), the address it was read at, and the
    address it moved to for good ("" when it did not)."""
    raw = _get(url, allow_home)
    if looks_like_html(raw.content_type, raw.body):
        named = discover(raw.body, raw.final_url or url, raw.charset)
        if not named:
            raise FeedError(NOT_FEED)
        url = named[0]["url"]
        raw = _get(url, allow_home)
        if looks_like_html(raw.content_type, raw.body):
            raise FeedError(NOT_FEED)
    try:
        parsed = parse(raw.body, raw.final_url or url)
    except NotFeed:
        raise FeedError(NOT_FEED) from None
    return parsed, raw.final_url or url, (raw.final_url if raw.moved else "")


# The codes the page and the extension name the reasons by (``errors.feed_*``).
REFUSALS = {"no_answer": "feed_no_answer", "not_feed": "feed_not_feed", "home": "feed_home", "too_big": "feed_too_big"}


def _refusal(code: str) -> HTTPException:
    return error(REFUSALS.get(code, "feed_not_feed"), "This feed cannot be read.", 422)


def check(allow_home: bool, raw_url: Any) -> dict[str, Any]:
    """AC-1: whether the address is a feed, its title and how many articles it holds now."""
    url = urls.clean(raw_url)
    try:
        parsed, read_at, moved = fetch(url, allow_home)
    except FeedError as problem:
        raise _refusal(problem.code) from None
    return {"url": moved or read_at, "title": parsed.title, "count": len(parsed.articles)}


# --- Subscriptions --------------------------------------------------------------------------------------------------


def _every(raw: Any) -> int:
    if not isinstance(raw, int) or isinstance(raw, bool) or raw not in EVERY_HOURS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["every"])
    return raw


def _name(raw: Any, fallback: str) -> str:
    text = " ".join(str(raw or "").split())[:NAME_MAX]
    return text or fallback[:NAME_MAX]


def _list_for(db: Session, account_id: int, raw: Any) -> BookmarkList:
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise error("invalid_input", "The input is not valid.", 422, fields=["list_id"])
    row, _level = lists.reach(db, raw, account_id, lists.EDIT)
    return row


def subscribe(db: Session, account_id: int, *, url: Any, list_id: Any, every: Any, name: Any = "") -> Feed:
    """A new subscription; its first pull is due at once (``pull`` right after, from the route)."""
    clean = urls.clean(url)
    row = _list_for(db, account_id, list_id)
    hours = _every(every)
    mine = list(db.scalars(select(Feed).where(Feed.account_id == account_id)))
    if any(urls.key(each.url) == urls.key(clean) for each in mine):
        raise error("feed_exists", "This feed is already subscribed.", 409)
    if len(mine) >= FEEDS_MOST:
        raise error("feeds_full", "There are too many feeds.", 409, most=FEEDS_MOST)
    feed = Feed(account_id=account_id, list_id=row.id, url=clean, name=_name(name, urls.host_of(clean)),
                every=hours, next_at=utcnow())
    db.add(feed)
    db.commit()
    logger.info("Feed subscribed id=%s list=%s", feed.id, row.id)
    return feed


def mine(db: Session, account_id: int, feed_id: int) -> Feed:
    feed = db.get(Feed, feed_id)
    if feed is None or feed.account_id != account_id:
        raise error("not_found", "Not found.", 404)
    return feed


def change(db: Session, account_id: int, feed_id: int, body: dict[str, Any]) -> Feed:
    """AC-6: name, list, beat; pausing and going on."""
    feed = mine(db, account_id, feed_id)
    if "name" in body:
        feed.name = _name(body["name"], feed.name or urls.host_of(feed.url))
    if "list_id" in body:
        feed.list_id = _list_for(db, account_id, body["list_id"]).id
        if feed.error in (LIST_GONE, NO_RIGHT):
            feed.next_at = utcnow()
    if "every" in body:
        hours = _every(body["every"])
        if hours != feed.every and feed.checked_at is not None and feed.failures < SLOW_AFTER:
            feed.next_at = feed.checked_at + timedelta(hours=hours)
        feed.every = hours
    if "paused" in body:
        paused = bool(body["paused"])
        if feed.paused and not paused and (feed.next_at is None or feed.next_at < utcnow()):
            feed.next_at = utcnow()
        feed.paused = paused
    db.commit()
    return feed


def drop(db: Session, account_id: int, feed_id: int) -> None:
    """AC-6: unsubscribing leaves the entries it made."""
    db.delete(mine(db, account_id, feed_id))
    db.commit()
    logger.info("Feed dropped id=%s", feed_id)


def view(db: Session, feed: Feed) -> dict[str, Any]:
    row = db.get(BookmarkList, feed.list_id) if feed.list_id is not None else None
    return {
        "id": feed.id, "url": feed.url, "name": feed.name, "every": feed.every, "paused": feed.paused,
        "state": feed.state, "error": feed.error,
        "list": {"id": row.id, "name": row.name, "inbox": row.inbox} if row is not None else None,
        "checked_at": feed.checked_at.isoformat() if feed.checked_at else None,
        "new_last": feed.new_last, "new_at": feed.new_at.isoformat() if feed.new_at else None,
        "created_at": feed.created_at.isoformat(),
    }


def listing(db: Session, account_id: int) -> list[dict[str, Any]]:
    return [view(db, feed) for feed in db.scalars(
        select(Feed).where(Feed.account_id == account_id).order_by(func.lower(Feed.name), Feed.id))]


# --- Pulling --------------------------------------------------------------------------------------------------------


def _resting(db: Session, account_id: int) -> bool:
    account = db.get(Account, account_id)
    return account is None or account.blocked_at is not None or account.deleted_at is not None


def _target(db: Session, feed: Feed) -> BookmarkList | str:
    """The list the feed adds to, or why it may not (EC-3)."""
    row = db.get(BookmarkList, feed.list_id) if feed.list_id is not None else None
    if row is None or row.deleted_at is not None:
        return LIST_GONE
    if lists.level_of(db, row, feed.account_id) not in (lists.OWNER, lists.EDIT):
        return NO_RIGHT
    return row


def _failed(feed: Feed, code: str, now: datetime, count: bool = True) -> None:
    feed.state, feed.error = ERROR, code
    feed.checked_at = now
    if count:
        feed.failures += 1
    hours = 24 if feed.failures >= SLOW_AFTER else feed.every
    feed.next_at = now + timedelta(hours=hours)


def _in_list(db: Session, list_id: int, key: str) -> bool:
    """AC-4: the address is in the list already, in its trash too."""
    return db.scalar(select(Entry.id).where(Entry.list_id == list_id, Entry.url_key == key).limit(1)) is not None


def pull(feed_id: int, now: datetime | None = None) -> int:
    """One pull of one feed; answers how many entries it made."""
    now = now or utcnow()
    with SessionLocal() as db:
        feed = db.get(Feed, feed_id)
        if feed is None or _resting(db, feed.account_id):
            return 0
        target = _target(db, feed)
        if isinstance(target, str):
            _failed(feed, target, now, count=False)
            db.commit()
            return 0
        url, allow_home = feed.url, netguard.home_allowed(db)
    try:
        parsed, read_at, moved = fetch(url, allow_home)
    except FeedError as problem:
        with SessionLocal() as db:
            feed = db.get(Feed, feed_id)
            if feed is not None:
                _failed(feed, problem.code, now)
                db.commit()
        logger.info("Feed failed id=%s reason=%s", feed_id, problem.code)
        return 0
    made = 0
    with SessionLocal() as db:
        feed = db.get(Feed, feed_id)
        if feed is None:
            return 0
        target = _target(db, feed)
        if isinstance(target, str):
            _failed(feed, target, now, count=False)
            db.commit()
            return 0
        known = set(db.scalars(select(FeedItem.url_key).where(FeedItem.feed_id == feed.id)))
        # The first pull that gets through, also after failed ones before it (AC-2).
        first = not known
        most = FIRST_MOST if first else PULL_MOST
        account_id, list_id, name = feed.account_id, target.id, feed.name
        fresh: list[tuple[str, str, str]] = []
        for article in parsed.articles:
            key = urls.key(article.url)
            if key in known:
                continue
            known.add(key)
            db.add(FeedItem(feed_id=feed.id, url_key=key))
            if len(fresh) < most and not _in_list(db, list_id, key):
                fresh.append((article.url, article.title, key))
        if moved and moved != feed.url:
            feed.url = moved
        db.commit()
        for url_of, title, _key in fresh:
            try:
                entry, _fetch = entries.create(db, account_id, url=url_of, list_id=list_id, title=title or None)
            except HTTPException as problem:
                logger.info("Feed entry refused id=%s reason=%s", feed_id,
                            (problem.detail or {}).get("code") if isinstance(problem.detail, dict) else "")
                if problem.status_code == 409:
                    continue
                break
            entry.added_via = {"feed": name, "feed_id": feed_id, "at": now.isoformat()}
            db.commit()
            made += 1
        feed = db.get(Feed, feed_id)
        if feed is not None:
            feed.state, feed.error, feed.failures = OK, "", 0
            feed.checked_at = now
            feed.next_at = now + timedelta(hours=feed.every)
            feed.new_last = made
            if made:
                feed.new_at = now
            db.commit()
    if made:
        scheduler.wake()
    logger.info("Feed pulled id=%s new=%s read_at_moved=%s", feed_id, made, bool(moved) or read_at != url)
    return made


def due(now: datetime | None = None, most: int = ROUND_MOST) -> list[int]:
    now = now or utcnow()
    with SessionLocal() as db:
        return list(db.scalars(
            select(Feed.id).join(Account, Account.id == Feed.account_id)
            .where(Feed.paused.is_(False), Feed.next_at.is_not(None), Feed.next_at <= now,
                   Account.blocked_at.is_(None), Account.deleted_at.is_(None))
            .order_by(Feed.next_at, Feed.id).limit(most)))


def run_due(now: datetime | None = None) -> int:
    """Every feed that is due, one after the other (the job, and the tests with a moved clock)."""
    made = 0
    for feed_id in due(now):
        try:
            made += pull(feed_id, now)
        except Exception:
            logger.exception("Feed pull failed id=%s", feed_id)
    return made


_busy = threading.Lock()


def _job() -> None:
    if _busy.locked():
        return

    def work() -> None:
        with _busy:
            run_due()

    threading.Thread(target=work, name="nexmark-feeds", daemon=True).start()


cleanup.register("feeds", _job, every=60)


# --- The feeds of a guest link (b) ----------------------------------------------------------------------------------


def _clean(text: str) -> str:
    return _CONTROL.sub("", text or "")


def _stamp(moment: datetime) -> str:
    return moment.strftime("%a, %d %b %Y %H:%M:%S +0000")


def guest_feed(db: Session, row: BookmarkList, kind: str, page_url: str, self_url: str, show_notes: bool,
               author: str = "") -> bytes:
    """AC-8, EC-10: RSS 2.0 (``rss``) or Atom (``atom``) of a list behind its guest link. Readers take an RSS title
    and description as HTML: there the text is escaped as HTML first, so nothing in it becomes markup. Atom says
    ``type="text"`` by default and names the owner as its author (RFC 4287 4.1.1)."""
    found = list(db.scalars(select(Entry).where(Entry.list_id == row.id, Entry.deleted_at.is_(None))
                            .order_by(Entry.created_at.desc(), Entry.id.desc()).limit(GUEST_MOST)))
    changed = max([row.updated_at, *(entry.created_at for entry in found)])
    title = _clean(row.name)
    if kind == "rss":
        rss = ElementTree.Element("rss", {"version": "2.0", "xmlns:atom": "http://www.w3.org/2005/Atom"})
        channel = ElementTree.SubElement(rss, "channel")
        ElementTree.SubElement(channel, "title").text = html.escape(title, quote=False)
        ElementTree.SubElement(channel, "link").text = page_url
        ElementTree.SubElement(channel, "description").text = html.escape(title, quote=False)
        ElementTree.SubElement(channel, "atom:link", {"href": self_url, "rel": "self",
                                                      "type": "application/rss+xml"})
        ElementTree.SubElement(channel, "lastBuildDate").text = _stamp(changed)
        for entry in found:
            item = ElementTree.SubElement(channel, "item")
            ElementTree.SubElement(item, "title").text = html.escape(_clean(entries.shown_title(entry)), quote=False)
            ElementTree.SubElement(item, "link").text = entry.url or page_url
            ElementTree.SubElement(item, "guid", {"isPermaLink": "false"}).text = f"{self_url}#{entry.id}"
            ElementTree.SubElement(item, "pubDate").text = _stamp(entry.created_at)
            if show_notes and entry.note:
                ElementTree.SubElement(item, "description").text = html.escape(_clean(entry.note), quote=False)
        document = rss
    else:
        atom = "http://www.w3.org/2005/Atom"
        feed = ElementTree.Element("feed", {"xmlns": atom})
        ElementTree.SubElement(feed, "title").text = title
        ElementTree.SubElement(feed, "id").text = self_url
        ElementTree.SubElement(feed, "updated").text = changed.isoformat()
        ElementTree.SubElement(feed, "link", {"href": page_url, "rel": "alternate"})
        ElementTree.SubElement(feed, "link", {"href": self_url, "rel": "self"})
        writer = ElementTree.SubElement(feed, "author")
        ElementTree.SubElement(writer, "name").text = _clean(author) or "nexmark"
        for entry in found:
            item = ElementTree.SubElement(feed, "entry")
            ElementTree.SubElement(item, "title").text = _clean(entries.shown_title(entry))
            ElementTree.SubElement(item, "id").text = f"{self_url}#{entry.id}"
            ElementTree.SubElement(item, "link", {"href": entry.url or page_url})
            ElementTree.SubElement(item, "updated").text = entry.created_at.isoformat()
            if show_notes and entry.note:
                ElementTree.SubElement(item, "summary").text = _clean(entry.note)
        document = feed
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ElementTree.tostring(document, encoding="utf-8",
                                                                             xml_declaration=False)


# --- Export and import (AC-10) --------------------------------------------------------------------------------------


def exported(db: Session, account_id: int, keys: dict[int, str]) -> list[dict[str, Any]]:
    """The account's subscriptions for the ZIP, each with the key of its list in it (or none)."""
    return [{"name": feed.name, "url": feed.url, "every": feed.every,
             "list": keys.get(feed.list_id or 0)}
            for feed in db.scalars(select(Feed).where(Feed.account_id == account_id).order_by(Feed.id))]


def read_exported(raw: Any) -> list[dict[str, Any]]:
    """The subscriptions of a ZIP as far as they hold; whatever does not is left out."""
    out = []
    for each in raw[:FEEDS_MOST] if isinstance(raw, list) else []:
        if not isinstance(each, dict):
            continue
        try:
            url = urls.clean(each.get("url"))
        except HTTPException:
            continue
        every = each.get("every") if each.get("every") in EVERY_HOURS else 6
        out.append({"name": _name(each.get("name"), urls.host_of(url)), "url": url, "every": every,
                    "list": each.get("list") if isinstance(each.get("list"), str) else None})
    return out


def restore(db: Session, account_id: int, found: list[dict[str, Any]], targets: dict[str, Any]) -> int:
    """AC-10: the subscriptions of an imported ZIP come back paused, into the list their list went to."""
    have = {urls.key(feed.url) for feed in db.scalars(select(Feed).where(Feed.account_id == account_id))}
    made = 0
    for each in found:
        key = urls.key(each["url"])
        if key in have or len(have) >= FEEDS_MOST:
            continue
        have.add(key)
        target = targets.get(each["list"]) if each["list"] else None
        db.add(Feed(account_id=account_id, list_id=target if isinstance(target, int) else None, url=each["url"],
                    name=each["name"], every=each["every"], paused=True, next_at=None))
        made += 1
    return made
