"""The page from the account's own browser (MARK-32): the extension sends, when the account wants it, the visible part
of the page as a JPEG and the page's HTML along with saving, as the account sees it (a page behind a sign-in that the
server cannot fetch).

**The version** (``capture``): reason ``browser``, kind ``page`` (``via_browser`` keeps meaning "the server's
browser"). The HTML goes through the strict rewriter of MARK-24 with ``page_copy.BlankFields`` (nothing that runs or
loads, no typed value, EC-2, AC-6) and is served in the sandbox like every HTML copy; its text feeds the search, the
comparison and the reading mode (AC-7). The screenshot must be a JPEG; it becomes the entry's preview when it has none.
The address the page was taken on stays as the version's ``final_url`` (EC-5). Limits: HTML ``HTML_MOST``, screenshot
``SHOT_MOST`` (AC-8); at most ``HOUR_MOST`` versions from the browser per account and hour (EC-9), counted in memory.

**The first version** (AC-11): a version from the browser is the entry's first; the server makes none of its own
(``archive_due_at`` goes), and a save that says a capture follows (``wait_first``) gives the browser a moment before
the server would fetch.

**"Nur aus dem Browser erreichbar"** (AC-9, AC-10, EC-10): an entry with a version from the browser that the server
does not reach itself (no answer, an error, 401/403/404/410/429, a redirect to another page) is ``browser_only``:
the check for dead pages counts no failure and makes no event, a watcher makes no version and no event and shows the
state. The first answer 2xx on the same page ends it silently. A dead entry that gets a version from the browser
changes to it silently. ``rearchive.ONLY_BROWSER`` skips such entries.
"""

from __future__ import annotations

import io
import logging
import threading
from collections import deque
from datetime import timedelta
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from .. import clock
from ..errors import error
from ..models import utcnow
from ..models_archive import BROWSER, PAGE, Version
from ..models_entries import Entry, EntryWatcher
from . import archive, entries, fetcher, rearchive, uploads

logger = logging.getLogger("nexmark.from_browser")

#: AC-8: the most of each part; together the size of an uploaded file (MARK-27).
HTML_MOST = 15 * 1024 * 1024
SHOT_MOST = 10 * 1024 * 1024
#: The most pixels of the screenshot: the visible part of a page on an 8K screen has 33 million; more is a picture
#: built to fill the memory when the preview decodes it (review B6).
SHOT_PIXELS_MOST = 40_000_000
#: EC-9: versions from the browser per account and hour.
HOUR_MOST = 60
HOUR = 3600.0
#: AC-11: how long the server waits with its own first version when the save says a capture follows.
FIRST_WAIT = timedelta(minutes=2)
#: The capture's own address and title, at most.
URL_MOST = 4096
TITLE_MOST = 2000

_lock = threading.Lock()
_sent: dict[int, deque[float]] = {}


def forget() -> None:
    """The tests: no memory of captures."""
    with _lock:
        _sent.clear()


def _count(account_id: int, now: float | None = None) -> None:
    """EC-9: one more version from the browser for the account, or 429 when there were ``HOUR_MOST`` in the hour."""
    now = clock.now().timestamp() if now is None else now
    with _lock:
        seen = _sent.setdefault(account_id, deque())
        while seen and now - seen[0] > HOUR:
            seen.popleft()
        if len(seen) >= HOUR_MOST:
            raise error("too_many_captures", "Too many pages sent from the browser just now.", 429)
        seen.append(now)


def _uncount(account_id: int) -> None:
    with _lock:
        seen = _sent.get(account_id)
        if seen:
            seen.pop()


def shot_too_big() -> Exception:
    return error("shot_too_big", "The screenshot is too big.", 413, most=SHOT_MOST // (1024 * 1024))


def html_too_big() -> Exception:
    return error("html_too_big", "The page is too big to send.", 413, most=HTML_MOST // (1024 * 1024))


def _shot_size(data: bytes) -> tuple[int, int]:
    """The pixel size of a JPEG; anything else is refused (415)."""
    found: tuple[str, int, int] | None = None
    if data[:3] == b"\xff\xd8\xff":
        try:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as image:
                found = (str(image.format), int(image.width), int(image.height))
        except Exception:  # noqa: BLE001 (not a picture Pillow reads)
            found = None
    if found is None or found[0] != "JPEG":
        raise uploads.kind_error()
    if found[1] * found[2] > SHOT_PIXELS_MOST:
        raise shot_too_big()
    return found[1], found[2]


def _clean_url(raw: Any, entry: Entry) -> str:
    text = str(raw or "").strip()[:URL_MOST]
    if text.lower().startswith(("http://", "https://")):
        return text
    return entry.url


def page_of(entry: Entry, *, shot: bytes | None, html: bytes | None, url: Any, title: Any) -> fetcher.Page:
    """The ``fetcher.Page`` ``archive.write`` keeps for what the browser sent (AC-1, AC-6, EC-2, EC-5)."""
    if not shot and not html:
        raise error("invalid_input", "Neither a screenshot nor a page came.", 422, fields=["shot", "html"])
    if shot and len(shot) > SHOT_MOST:
        raise shot_too_big()
    if html and len(html) > HTML_MOST:
        raise html_too_big()
    page = fetcher.Page("ok", status=200, final_url=_clean_url(url, entry), kind=PAGE)
    if shot:
        page.shot = shot
        page.shot_size = _shot_size(shot)
    else:
        page.shot_missing = "not_sent"
    if html:
        cleaned, found_title, text = uploads.clean_html(html, blank_fields=True)
        page.html, page.text, page.title = cleaned, text, found_title
    else:
        page.html_missing = "not_sent"
    given = " ".join(str(title or "").split())[:TITLE_MOST]
    page.title = page.title or given
    return page


def has_browser(db: Session, entry_id: int) -> bool:
    """Whether the entry has at least one version from the browser (AC-9)."""
    return bool(db.scalar(select(exists().where(Version.entry_id == entry_id, Version.reason == BROWSER))))


def unreachable(entry: Entry, page: fetcher.Page) -> bool:
    """Whether the server's own fetch did not reach the page (AC-9): no answer, an error, a refusal or an answer from
    another page than the saved one. A home-network bookmark is never fetched (EC-8)."""
    from .alive import elsewhere

    if page.state == "local":
        return False
    return not page.ok or elsewhere(entry.url, page.final_url)


def settle(db: Session, entry: Entry, page: fetcher.Page) -> bool | None:
    """One fetch of an entry with a version from the browser (AC-9, AC-10): True when the page is "Nur aus dem
    Browser erreichbar" now (nothing else of the fetch counts), False when the server reaches it again (the state
    ends silently), None for an entry without such a version."""
    if page.state == "local" or not has_browser(db, entry.id):
        return None
    if unreachable(entry, page):
        if not entry.browser_only:
            logger.info("Page only reachable from the browser entry=%s", entry.id)
        _quiet(entry)
        entry.browser_only = True
        return True
    if entry.browser_only:
        logger.info("Page reachable again by the server entry=%s", entry.id)
    entry.browser_only = False
    return False


def _quiet(entry: Entry) -> None:
    """No failures, no "dead", no "Gesperrt", no redirect hint: the page is the browser's (AC-9, EC-10)."""
    entry.dead = False
    entry.dead_since = None
    entry.dead_reason = ""
    entry.fail_count = 0
    entry.fail_first_at = None
    entry.fail_last_at = None
    entry.fail_reason = ""
    entry.alive_blocked = None
    entry.redirect_to = ""
    entry.back_at = None


def capture(db: Session, account_id: int, entry: Entry, *, shot: bytes | None, html: bytes | None, url: Any,
            title: Any) -> Version:
    """AC-1, AC-4: what the browser sent as a new version of ``entry`` (the caller checked "Bearbeiten")."""
    # EC-9 first (review B7): a capture over the limit costs no cleaning of up to 15 MB.
    _count(account_id)
    try:
        page = page_of(entry, shot=shot, html=html, url=url, title=title)
    except Exception:
        _uncount(account_id)
        raise
    try:
        version = archive.write(db, entry, page, BROWSER)
    except archive.Full:
        _uncount(account_id)
        raise uploads.no_room() from None
    if shot and entry.preview_at is None:
        archive.write_preview(entry, shot)
    if not entry.page_title and page.title:
        entry.page_title = page.title[:TITLE_MOST]
        entries.reindex(entry)
    if page.title and entry.fetch_state in (entries.PENDING, entries.FAILED):
        # The title came from the browser: no "Die Seite antwortet gerade nicht" and no more quick looks at a page
        # that turns the server away (the daily check of MARK-6 still looks).
        entry.fetch_state = entries.OK
        entry.fetched_at = utcnow()
        entry.next_fetch_at = None
    # AC-11: the version from the browser is the first; the server makes none of its own. A home-network bookmark
    # stays one (EC-8).
    entry.archive_due_at = None
    entry.archive_tries = 0
    if entry.archive_state != "local":
        entry.archive_state = "ok"
        entry.archive_error = ""
        if entry.dead or entry.alive_blocked or entry.fail_count or entry.redirect_to:
            # EC-10: dead (or refused) before: "Nur aus dem Browser erreichbar" now, silently.
            _quiet(entry)
            entry.browser_only = True
        # The server looks soon whether it reaches the page itself.
        entry.alive_due_at = utcnow()
    entry.updated_at = utcnow()
    db.commit()
    logger.info("Version from the browser entry=%s version=%s shot=%s html=%s", entry.id, version.id,
                version.shot_bytes, version.html_bytes)
    return version


def wait_first(db: Session, entry: Entry) -> None:
    """AC-11: the save says a capture follows: the server's own first version waits a moment for it. So do the check
    for dead pages and the entry's watchers (AC-9, review B2): a page that turns the server away (a 404 of a private
    page) would otherwise be dead, with its event and notification, before the capture arrives and makes it "Nur aus
    dem Browser erreichbar". Should no capture come, everything runs as usual after the moment."""
    later = utcnow() + FIRST_WAIT
    if entry.archive_due_at is not None:
        entry.archive_due_at = later
    if entry.alive_due_at is None or entry.alive_due_at < later:
        entry.alive_due_at = later
    for row in db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry.id)):
        if row.next_check_at is not None and row.next_check_at < later:
            row.next_check_at = later


def _only_browser(db: Session, ids: list[int]) -> set[int]:
    if not ids:
        return set()
    return set(db.scalars(select(Entry.id).where(Entry.id.in_(ids), Entry.browser_only.is_(True))))


rearchive.ONLY_BROWSER.append(_only_browser)


__all__ = ["HOUR_MOST", "HTML_MOST", "SHOT_MOST", "capture", "has_browser", "settle", "unreachable", "wait_first"]
