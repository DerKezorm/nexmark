"""Notifications (MARK-8): notices about changes and dead pages by mail, ntfy and nexsift, at once or gathered, per
list and person, with quiet hours. The app shows every change anyway ("Letzte Änderungen", MARK-7); without a way
chosen nothing else happens and nothing fails.

How a notice comes about:

1. ``_on_event`` (a hook of ``watchers.ON_EVENT``, after MARK-7's): for everybody who has the entry's list, the beat
   of the event's kind (the entry's own, else the list's, else the defaults: price, word and dead at once, every
   change daily) and the moment it is due (now, the end of the quiet hours, the daily or weekly moment, in the
   person's time zone). A notice "at once" only for events the watcher marked to tell (one per watcher and hour,
   MARK-5); dead and back always. Written as ``notify_items``; nothing goes out here.
2. ``gather`` (the duty, every minute): the due items per person, still reachable (EC-6), formed into notices:
   single ones, a bundle (5 or more at once, more than 4 in an hour, or gathered over the quiet hours), the daily and
   the weekly one; one ``notify_sends`` row per way.
3. ``deliver``: each send built now in the person's language and sent: mail through the post module at once, ntfy
   and nexsift as JSON behind ``netguard`` (the home network only where the operator allows it, D8). A way that fails
   tries again every 15 minutes and shows its trouble in the settings (EC-1), for at most three days.

The account's settings stand in ``accounts.preferences["notify"]``; what a person sets for a list or an entry in
``notify_lists`` / ``notify_entries``. Unsubscribing from a mail works with a signed link without signing in and only
for mail (AC-12).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
from collections.abc import Callable
from datetime import datetime, time, timedelta, tzinfo
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import clock
from ..errors import error
from ..models import Account
from ..models_entries import Entry
from ..models_lists import BookmarkList
from ..models_notify import (
    BEATS,
    DONE,
    DROPPED,
    KINDS,
    SENT,
    WAITING,
    WAYS,
    NotifyEntry,
    NotifyItem,
    NotifyList,
    NotifySend,
)
from ..models_watch import AREA_SET, WatchEvent
from ..security import decrypt_secret, encrypt_secret, server_key
from ..vendor import nexpost
from . import changes, cleanup, entries, lists, netguard, notify_words, watchers
from .post_store import PostStore

logger = logging.getLogger("nexmark.notify")

DEFAULT_BEATS = {"price": "now", "word": "now", "dead": "now", "any": "daily"}
RETRY = timedelta(minutes=15)
GIVE_UP = timedelta(days=3)
#: From this many notices at once (or in an hour) a bundle comes instead of single ones (AC-9, EC-3).
BUNDLE_AT = 5
HOUR = timedelta(hours=1)
#: A second "Probe senden" within this time gives the first one's result (EC-10).
PROBE_GAP = timedelta(seconds=10)
KEEP_DONE = timedelta(days=30)
TIMEOUT = httpx.Timeout(10.0)
USER_AGENT = "nexmark"
TOPIC = re.compile(r"[A-Za-z0-9_-]{1,64}")
CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
URL_MAX = 500
_SECRET = "notify-nexsift"

#: MARK-10: who added entries to a shared list, for the daily and weekly notice (``account_id, list_ids, since,
#: until`` -> ``[(list_id, name, count)]``).
NEW_ENTRIES: list[Callable[[Session, int, list[int], datetime, datetime], list[tuple[int, str, int]]]] = []
#: httpx transport for ntfy and nexsift (tests may replace it).
TRANSPORT: list[httpx.BaseTransport | None] = [None]


# --- The account's settings -----------------------------------------------------------------------------------------


def _defaults() -> dict[str, Any]:
    return {
        "mail": False,
        "ntfy": {"on": False, "server": "", "topic": ""},
        "nexsift": {"on": False, "url_enc": ""},
        "quiet": {"on": True, "from": "22:00", "to": "07:00"},
        "daily": "18:00",
        "weekly": {"day": 6, "time": "18:00"},
        "weekly_mail": True,
        "daily_mail": True,
        #: "Wenn jemand etwas mit dir teilt" (module teilen, MARK-10 AC-6): the mail of a new share.
        "shared": True,
        "probes": {},
    }


def prefs(account: Account | None) -> dict[str, Any]:
    """The account's notification settings, with the defaults for what it never set (AC-3, AC-5, AC-6)."""
    stored = (account.preferences or {}).get("notify") if account is not None and isinstance(
        account.preferences, dict) else None
    out = _defaults()
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in out and isinstance(out[key], dict) and isinstance(value, dict):
                out[key] = {**out[key], **value}
            elif key in out:
                out[key] = value
    return out


def _store(db: Session, account: Account, value: dict[str, Any]) -> None:
    row = db.get(Account, account.id) or account
    all_prefs = dict(row.preferences or {}) if isinstance(row.preferences, dict) else {}
    all_prefs["notify"] = value
    row.preferences = all_prefs


def nexsift_url(settings: dict[str, Any]) -> str:
    return decrypt_secret(str(settings["nexsift"].get("url_enc") or ""), _SECRET)


def mail_ready(db: Session, account: Account) -> bool:
    """A mail server set up by the operator and a confirmed address of the account (EC-2)."""
    store = PostStore(db)
    return bool(store.mail_settings().host) and store.recipient(account.id) is not None


def configured(db: Session, account: Account, settings: dict[str, Any] | None = None) -> dict[str, bool]:
    """Which ways the account could use: mail ready, ntfy with server and topic, nexsift with its address."""
    settings = settings or prefs(account)
    return {
        "mail": mail_ready(db, account),
        "ntfy": bool(settings["ntfy"].get("server") and settings["ntfy"].get("topic")),
        "nexsift": bool(nexsift_url(settings)),
    }


def account_ways(db: Session, account: Account, settings: dict[str, Any] | None = None) -> set[str]:
    """The ways ticked in the account and usable."""
    settings = settings or prefs(account)
    ready = configured(db, account, settings)
    ticked = {"mail": bool(settings["mail"]), "ntfy": bool(settings["ntfy"].get("on")),
              "nexsift": bool(settings["nexsift"].get("on"))}
    return {way for way in WAYS if ticked[way] and ready[way]}


def ways_for(db: Session, account: Account, list_id: int, settings: dict[str, Any] | None = None) -> set[str]:
    """The ways of one list: the account's, or those chosen for this list among the usable ones (AC-8)."""
    settings = settings or prefs(account)
    row = db.get(NotifyList, (account.id, list_id))
    if row is None or row.ways is None:
        return account_ways(db, account, settings)
    ready = configured(db, account, settings)
    return {way for way in WAYS if ready[way] and bool((row.ways or {}).get(way))}


def _clock(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not CLOCK.fullmatch(text):
        raise error("invalid_input", "The input is not valid.", 422, fields=[field])
    return text


def _web_address(value: Any, field: str) -> str:
    text = str(value or "").strip()
    parts = urlsplit(text)
    if (len(text) > URL_MAX or parts.scheme.lower() not in ("http", "https") or not parts.hostname
            or any(char.isspace() for char in text)):
        raise error("invalid_input", "The input is not valid.", 422, fields=[field])
    return text


def save(db: Session, account: Account, body: dict[str, Any]) -> None:
    """Changes what is given; trims spaces at the ends, refuses what cannot work (EC-9) and mail without a mail
    server or a confirmed address (EC-2)."""
    settings = prefs(account)
    if "mail" in body:
        want = bool(body["mail"])
        if want and not mail_ready(db, account):
            raise error("mail_not_ready", "Mail cannot be sent yet.", 422, fields=["mail"])
        settings["mail"] = want
    if isinstance(body.get("ntfy"), dict):
        given = body["ntfy"]
        ntfy = dict(settings["ntfy"])
        if "server" in given:
            server = str(given["server"] or "").strip()
            ntfy["server"] = _web_address(server, "ntfy.server").rstrip("/") if server else ""
        if "topic" in given:
            topic = str(given["topic"] or "").strip()
            if topic and not TOPIC.fullmatch(topic):
                raise error("invalid_input", "The input is not valid.", 422, fields=["ntfy.topic"])
            ntfy["topic"] = topic
        if "on" in given:
            ntfy["on"] = bool(given["on"])
        if ntfy["on"]:
            missing = [name for name, key in (("ntfy.server", "server"), ("ntfy.topic", "topic")) if not ntfy[key]]
            if missing:
                raise error("invalid_input", "The input is not valid.", 422, fields=missing)
        settings["ntfy"] = ntfy
    if isinstance(body.get("nexsift"), dict):
        given = body["nexsift"]
        nexsift = dict(settings["nexsift"])
        if "url" in given:
            url = str(given["url"] or "").strip()
            nexsift["url_enc"] = encrypt_secret(_web_address(url, "nexsift.url"), _SECRET) if url else ""
        if "on" in given:
            nexsift["on"] = bool(given["on"])
        if nexsift["on"] and not nexsift.get("url_enc"):
            raise error("invalid_input", "The input is not valid.", 422, fields=["nexsift.url"])
        settings["nexsift"] = nexsift
    if isinstance(body.get("quiet"), dict):
        given = body["quiet"]
        quiet = dict(settings["quiet"])
        if "on" in given:
            quiet["on"] = bool(given["on"])
        for key in ("from", "to"):
            if key in given:
                quiet[key] = _clock(given[key], f"quiet.{key}")
        settings["quiet"] = quiet
    if "daily" in body:
        settings["daily"] = _clock(body["daily"], "daily")
    if isinstance(body.get("weekly"), dict):
        given = body["weekly"]
        weekly = dict(settings["weekly"])
        if "day" in given:
            day = given["day"]
            if not isinstance(day, int) or isinstance(day, bool) or not 0 <= day <= 6:
                raise error("invalid_input", "The input is not valid.", 422, fields=["weekly.day"])
            weekly["day"] = day
        if "time" in given:
            weekly["time"] = _clock(given["time"], "weekly.time")
        settings["weekly"] = weekly
    for key in ("weekly_mail", "daily_mail", "shared"):
        if key in body:
            settings[key] = bool(body[key])
    _store(db, account, settings)
    db.flush()
    _due_again(db, account, settings)


# --- Beats ----------------------------------------------------------------------------------------------------------


def _beat(value: Any, default: str) -> str:
    return value if value in BEATS else default


def list_setting(db: Session, account_id: int, list_id: int) -> tuple[dict[str, str], dict[str, bool] | None, bool]:
    """The person's beats for the list, its own ways (None: the account's) and bundling."""
    row = db.get(NotifyList, (account_id, list_id))
    stored = (row.beats or {}) if row is not None else {}
    beats = {kind: _beat(stored.get(kind), DEFAULT_BEATS[kind]) for kind in KINDS}
    return beats, (row.ways if row is not None else None), (row.bundle if row is not None else True)


def beat_of(db: Session, account_id: int, entry: Entry, topic: str) -> tuple[str, bool, bool]:
    """The beat of an event of this kind for this person: ``(beat, through the quiet hours, the entry's own)``."""
    own = db.get(NotifyEntry, (account_id, entry.id))
    if own is not None and own.beat in BEATS:
        return own.beat, own.quiet_through, True
    beats, _ways, _bundle = list_setting(db, account_id, entry.list_id)
    return beats.get(topic, DEFAULT_BEATS.get(topic, "now")), False, False


def _hm(text: str) -> time:
    hour, minute = text.split(":")
    return time(int(hour), int(minute))


def in_quiet(local: datetime, settings: dict[str, Any]) -> bool:
    quiet = settings["quiet"]
    if not quiet.get("on"):
        return False
    start, end, now = _hm(quiet["from"]), _hm(quiet["to"]), local.time().replace(second=0, microsecond=0)
    if start == end:
        return False
    return start <= now < end if start < end else now >= start or now < end


def _at(day: Any, moment: time, zone: tzinfo) -> datetime:
    return datetime.combine(day, moment).replace(tzinfo=zone)


def next_moment(now: datetime, moment: time, zone: tzinfo, weekday: int | None = None) -> datetime:
    """The next time the clock in the person's zone shows ``moment`` (on ``weekday``, 0 = Monday), after ``now``;
    right across the change of summer time (EC-5)."""
    local = now.astimezone(zone)
    for ahead in range(9):
        day = (local + timedelta(days=ahead)).date()
        if weekday is not None and day.weekday() != weekday:
            continue
        found = _at(day, moment, zone)
        if found > local:
            return found.astimezone(now.tzinfo)
    return now + timedelta(days=1)


def due_for(beat: str, now: datetime, zone: tzinfo, settings: dict[str, Any], quiet_through: bool = False
            ) -> tuple[datetime, bool]:
    """When a notice of this beat is due, and whether it is held back (quiet hours)."""
    if beat == "daily":
        return next_moment(now, _hm(settings["daily"]), zone), False
    if beat == "weekly":
        return next_moment(now, _hm(settings["weekly"]["time"]), zone, int(settings["weekly"]["day"])), False
    if not quiet_through and in_quiet(now.astimezone(zone), settings):
        return next_moment(now, _hm(settings["quiet"]["to"]), zone), True
    return now, False


def _due_again(db: Session, account: Account, settings: dict[str, Any]) -> None:
    """New moments or quiet hours: the waiting notices of the daily and weekly kind and those held for the quiet
    hours move with them."""
    zone = changes.zone_of(account)
    now = clock.now()
    for item in db.scalars(select(NotifyItem).where(NotifyItem.account_id == account.id,
                                                    NotifyItem.state == WAITING)):
        if item.beat in ("daily", "weekly") or (item.beat == "now" and item.deferred):
            own = db.get(NotifyEntry, (account.id, item.entry_id))
            item.due_at, deferred = due_for(item.beat, now, zone, settings, bool(own and own.quiet_through))
            item.deferred = deferred if item.beat == "now" else False


def _zone_moved(db: Session, account: Account) -> None:
    """The browser told a new zone (EC-5): what waits for a moment of the day or the end of the quiet hours moves
    to that moment in the new zone."""
    _due_again(db, account, prefs(account))


changes.ON_ZONE.append(_zone_moved)


# --- From an event to waiting notices ---------------------------------------------------------------------------------


def _on_event(db: Session, event: WatchEvent) -> None:
    """Waiting notices for everybody who has the list and a way to be told (AC-2, AC-7, AC-14, AC-16, EC-11)."""
    if event.kind == AREA_SET or not event.topic:
        return
    entry = db.get(Entry, event.entry_id)
    if entry is None or entry.deleted_at is not None:
        return
    now = clock.now()
    db.flush()
    for account_id in sorted(changes.people_of(db, entry.list_id)):
        account = db.get(Account, account_id)
        if account is None or account.deleted_at is not None:
            continue
        settings = prefs(account)
        if not ways_for(db, account, entry.list_id, settings):
            continue  # EC-4 of the round: no way, everything stays in the app
        beat, through, _own = beat_of(db, account_id, entry, event.topic)
        if beat == "off" or (beat == "now" and not event.notify):
            continue
        due, deferred = due_for(beat, now, changes.zone_of(account), settings, through)
        db.add(NotifyItem(account_id=account_id, event_id=event.id, entry_id=entry.id, list_id=entry.list_id,
                          beat=beat, due_at=due, deferred=deferred, created_at=now))


watchers.ON_EVENT.append(_on_event)


# --- Gathering the due notices ----------------------------------------------------------------------------------------


def _reachable(db: Session, account_id: int, entry_id: int) -> bool:
    """The entry is still there and the person still has its list (EC-6)."""
    entry = db.get(Entry, entry_id)
    if entry is None or entry.deleted_at is not None:
        return False
    row = db.get(BookmarkList, entry.list_id)
    return row is not None and row.deleted_at is None and lists.level_of(db, row, account_id) is not None


def _recent_singles(db: Session, account_id: int, now: datetime) -> list[datetime]:
    rows = db.execute(select(NotifySend.items, NotifySend.created_at).where(
        NotifySend.account_id == account_id, NotifySend.form == "one", NotifySend.created_at > now - HOUR)).all()
    first: dict[int, datetime] = {}
    for items, at in rows:
        if items:
            first.setdefault(int(items[0]), at)
    return sorted(first.values())


def _mail_allowed(db: Session, account_id: int, settings: dict[str, Any], form: str, item: NotifyItem) -> bool:
    if form == "weekly" and not settings.get("weekly_mail", True):
        return False
    if form == "daily" and not settings.get("daily_mail", True):
        return False
    own = db.get(NotifyEntry, (account_id, item.entry_id))
    return not (own is not None and own.mail_off)


def _forms(db: Session, account_id: int, items: list[NotifyItem], now: datetime
           ) -> list[tuple[str, list[NotifyItem], bool]]:
    """The notices the due items make: single ones, a bundle, the daily and the weekly one (AC-5, AC-6, AC-9)."""
    nows = [item for item in items if item.beat == "now"]
    # A mention (MARK-11) always goes on its own, never in a bundle of changes.
    bundled = [item for item in nows if item.comment_id is None and list_setting(db, account_id, item.list_id)[2]]
    singles = [item for item in nows if item not in bundled]
    out: list[tuple[str, list[NotifyItem], bool]] = []
    if bundled:
        held = any(item.deferred for item in bundled)
        recent = _recent_singles(db, account_id, now)
        if len(bundled) >= BUNDLE_AT or (held and len(bundled) >= 2):
            out.append(("bundle", bundled, held))
            bundled = []
        elif len(recent) + len(bundled) >= BUNDLE_AT and recent:
            # More than four in an hour: the rest waits and goes out together when the hour is over.
            until = recent[0] + HOUR
            for item in bundled:
                item.due_at, item.deferred = max(until, now + timedelta(minutes=1)), True
            bundled = []
        singles.extend(bundled)
    out.extend(("one", [item], item.deferred) for item in sorted(singles, key=lambda item: item.id))
    for form in ("daily", "weekly"):
        group = [item for item in items if item.beat == form]
        if group:
            out.append((form, group, False))
    return out


def gather(db: Session, now: datetime | None = None) -> int:
    """The due waiting notices into sends, one per way; answers how many sends were made."""
    now = now or clock.now()
    due = list(db.scalars(select(NotifyItem).where(NotifyItem.state == WAITING, NotifyItem.due_at <= now)
                          .order_by(NotifyItem.account_id, NotifyItem.id)))
    made = 0
    by_account: dict[int, list[NotifyItem]] = {}
    for item in due:
        by_account.setdefault(item.account_id, []).append(item)
    for account_id, items in by_account.items():
        account = db.get(Account, account_id)
        if account is None or account.deleted_at is not None:
            for item in items:
                item.state = DROPPED
            continue
        keep = []
        for item in items:
            if _reachable(db, account_id, item.entry_id):
                keep.append(item)
            else:
                item.state = DROPPED
        settings = prefs(account)
        for form, group, deferred in _forms(db, account_id, keep, now):
            for way in WAYS:
                chosen = [item for item in group if way in ways_for(db, account, item.list_id, settings)
                          and (way != "mail" or _mail_allowed(db, account_id, settings, form, item))]
                if not chosen:
                    continue
                db.add(NotifySend(account_id=account_id, way=way, form=form, items=[item.id for item in chosen],
                                  since=now, deferred=deferred, next_at=now, created_at=now,
                                  key=f"{account_id}:{form}:{group[0].id}:{way}"))
                made += 1
            for item in group:
                item.state = DONE
    db.commit()
    return made


# --- Sending ----------------------------------------------------------------------------------------------------------


class WayError(Exception):
    """A way failed: ``code`` (``unreachable``, ``status``, ``home``, ``mail``), the host and more."""

    def __init__(self, code: str, host: str = "", detail: str = "") -> None:
        super().__init__(code)
        self.code, self.host, self.detail = code, host, detail

    def shown(self) -> dict[str, str]:
        return {"code": self.code, "host": self.host, "detail": self.detail}


_PORTS = {"http": 80, "https": 443}


def post_json(db: Session, url: str, payload: dict[str, Any]) -> None:
    """One JSON POST to an address the person gave, pinned to the address ``netguard`` checked; no redirects."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if scheme not in _PORTS or not host:
        raise WayError("unreachable", host)
    port = parts.port or _PORTS[scheme]
    try:
        address = netguard.check(host, port, allow_home=netguard.home_allowed(db))
    except netguard.Blocked:
        raise WayError("home", host) from None
    except netguard.Unreachable:
        raise WayError("unreachable", host) from None
    pinned = f"[{address}]" if ":" in address else address
    target = urlunsplit((scheme, f"{pinned}:{port}", parts.path or "/", parts.query, ""))
    shown_host = f"[{host}]" if ":" in host else host
    headers = {"Host": shown_host if parts.port in (None, _PORTS[scheme]) else f"{shown_host}:{port}",
               "User-Agent": USER_AGENT, "Content-Type": "application/json"}
    extensions = {"sni_hostname": host} if scheme == "https" else {}
    try:
        with httpx.Client(transport=TRANSPORT[0], timeout=TIMEOUT, follow_redirects=False) as client:
            request = client.build_request("POST", target, headers=headers, extensions=extensions,
                                           content=json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            response = client.send(request)
    except httpx.HTTPError as problem:
        logger.info("Notice not delivered host=%s reason=%s", host, type(problem).__name__)
        raise WayError("unreachable", host) from None
    if not 200 <= response.status_code < 300:
        raise WayError("status", host, str(response.status_code))


def _ntfy(db: Session, settings: dict[str, Any], notice: notify_words.Notice) -> None:
    ntfy = settings["ntfy"]
    payload: dict[str, Any] = {"topic": ntfy["topic"], "title": notice.title, "message": notice.message,
                               "priority": notice.priority}
    if notice.url:
        payload["click"] = notice.url
    post_json(db, f"{ntfy['server'].rstrip('/')}/", payload)


def _nexsift(db: Session, settings: dict[str, Any], notice: notify_words.Notice) -> None:
    post_json(db, nexsift_url(settings), {"title": notice.title, "message": notice.message,
                                          "priority": notice.priority, "url": notice.url})


def _mail(db: Session, account: Account, notice: notify_words.Notice, kind: str, key: str) -> None:
    store = PostStore(db)
    to = nexpost.app_letters.recipient(store, account.id)
    if to is None or not store.mail_settings().host:
        raise WayError("mail", "", "mail_off")
    try:
        letter = nexpost.app_letters.write(
            to, kind=kind, subject=notice.subject, paragraphs=notice.paragraphs, text=notice.text,
            body_html=notice.body, footer="", unsubscribe=notice.unsubscribe,
            unsubscribe_page=notice.unsubscribe_page, key=key)
        nexpost.outbox.deliver_now(store, letter)
    except nexpost.MailError as problem:
        raise WayError("mail", "", problem.code) from None
    except ValueError:
        raise WayError("mail", "", "mail_failed") from None


def send_notice(db: Session, account: Account, way: str, notice: notify_words.Notice, *, kind: str, key: str,
                settings: dict[str, Any] | None = None) -> None:
    settings = settings or prefs(account)
    if way == "mail":
        _mail(db, account, notice, kind, key)
    elif way == "ntfy":
        _ntfy(db, settings, notice)
    elif way == "nexsift":
        _nexsift(db, settings, notice)


def deliver(db: Session, now: datetime | None = None) -> int:
    """Every send due: built now, sent, tried again in 15 minutes when its way fails (EC-1, EC-6, EC-7)."""
    from . import notify_build

    now = now or clock.now()
    failed: set[tuple[int, str]] = set()
    sent = 0
    for send in list(db.scalars(select(NotifySend).where(NotifySend.state == WAITING, NotifySend.next_at <= now)
                                .order_by(NotifySend.id))):
        account = db.get(Account, send.account_id)
        if account is None or account.deleted_at is not None:
            send.state = DROPPED
            db.commit()
            continue
        if (send.account_id, send.way) in failed:
            send.next_at = now + RETRY
            db.commit()
            continue
        settings = prefs(account)
        if not configured(db, account, settings)[send.way]:
            send.state = DROPPED
            db.commit()
            continue
        items = [item for item in db.scalars(select(NotifyItem).where(NotifyItem.id.in_(send.items or [])))
                 if _reachable(db, send.account_id, item.entry_id)]
        if not items:
            send.state = DROPPED
            db.commit()
            continue
        try:
            notice = notify_build.build(db, account, send, items, settings)
            send_notice(db, account, send.way, notice, kind=f"notify.{send.form}", key=f"notify:{send.key}",
                        settings=settings)
        except WayError as problem:
            failed.add((send.account_id, send.way))
            send.tries += 1
            send.error = json.dumps(problem.shown())
            send.failing_since = send.failing_since or now
            send.next_at = now + RETRY
            if now - send.created_at >= GIVE_UP:
                send.state = DROPPED
            logger.info("Notice failed way=%s account=%s code=%s", send.way, send.account_id, problem.code)
            db.commit()
            continue
        send.state, send.sent_at, send.error = SENT, now, ""
        sent += 1
        db.commit()
    return sent


def run(db: Session, now: datetime | None = None) -> int:
    """One round of the duty: gather, send, forget what is long done."""
    now = now or clock.now()
    gather(db, now)
    sent = deliver(db, now)
    old = now - KEEP_DONE
    db.execute(delete(NotifyItem).where(NotifyItem.state != WAITING, NotifyItem.created_at < old))
    db.execute(delete(NotifySend).where(NotifySend.state != WAITING, NotifySend.created_at < old))
    db.commit()
    return sent


def _duty() -> None:
    from ..db import SessionLocal

    with SessionLocal() as db:
        run(db)


cleanup.register("notify", _duty, every=60)


# --- The trouble of a way, the test notice ----------------------------------------------------------------------------


def trouble(db: Session, account_id: int) -> dict[str, Any]:
    """Per way that fails now: since when, how many notices wait and the last reason (EC-1)."""
    out: dict[str, Any] = {}
    for way in WAYS:
        rows = list(db.scalars(select(NotifySend).where(NotifySend.account_id == account_id, NotifySend.way == way,
                                                        NotifySend.state == WAITING)
                               .order_by(NotifySend.id)))
        failing = [row for row in rows if row.failing_since is not None]
        if not failing:
            continue
        reason = json.loads(failing[-1].error or "{}")
        out[way] = {"since": min(row.failing_since for row in failing if row.failing_since).isoformat(),
                    "waiting": len(rows), **reason}
    return out


def probe(db: Session, account: Account, way: str) -> dict[str, Any]:
    """"Probe senden": one test notice on the way, at once; its result stays beside the way (AC-1, EC-10)."""
    from . import notify_build

    if way not in WAYS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["way"])
    settings = prefs(account)
    now = clock.now()
    before = settings["probes"].get(way)
    if isinstance(before, dict) and before.get("at"):
        try:
            if now - datetime.fromisoformat(before["at"]) < PROBE_GAP:
                return before
        except ValueError:
            pass
    if not configured(db, account, settings)[way]:
        raise error("invalid_input", "The input is not valid.", 422, fields=[way])
    result: dict[str, Any] = {"at": now.isoformat(), "ok": True}
    try:
        send_notice(db, account, way, notify_build.probe_notice(db, account), kind="notify.probe",
                    key=f"notify:probe:{account.id}:{way}:{now.timestamp():.0f}", settings=settings)
    except WayError as problem:
        result = {"at": now.isoformat(), "ok": False, **problem.shown()}
    settings = prefs(db.get(Account, account.id) or account)
    settings["probes"] = {**settings["probes"], way: result}
    _store(db, account, settings)
    db.commit()
    return result


# --- Unsubscribing from a mail (AC-12) --------------------------------------------------------------------------------


def _mark(payload: str) -> str:
    return hmac.new(server_key(), f"notify-stop:{payload}".encode(), hashlib.sha256).hexdigest()[:32]


def stop_token(account_id: int, scope: str) -> str:
    """A link that ends one kind of mail of one person without signing in: ``entry:<id>``, ``all``, ``weekly``,
    ``daily``."""
    payload = base64.urlsafe_b64encode(f"{account_id}:{scope}".encode()).decode().rstrip("=")
    return f"{payload}.{_mark(payload)}"


def read_stop(token: str) -> tuple[int, str] | None:
    if not token or token.count(".") != 1 or len(token) > 200:
        return None
    payload, mark = token.split(".")
    if not hmac.compare_digest(mark.encode("utf-8", "replace"), _mark(payload).encode()):
        return None
    try:
        account, scope = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode().split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    if not account.isdigit() or not (scope in ("all", "weekly", "daily") or re.fullmatch(r"entry:\d+", scope)):
        return None
    return int(account), scope


def _stop_target(db: Session, token: str) -> tuple[Account, str]:
    found = read_stop(token)
    account = db.get(Account, found[0]) if found else None
    if found is None or account is None or account.deleted_at is not None:
        raise error("not_found", "Not found.", 404)
    return account, found[1]


def stop_info(db: Session, token: str) -> dict[str, Any]:
    account, scope = _stop_target(db, token)
    settings = prefs(account)
    out: dict[str, Any] = {"scope": scope.split(":")[0], "title": ""}
    if scope.startswith("entry:"):
        entry = db.get(Entry, int(scope.split(":")[1]))
        out["title"] = (entries.shown_title(entry)) if entry is not None else ""
        own = db.get(NotifyEntry, (account.id, int(scope.split(":")[1])))
        out["stopped"] = bool(own and own.mail_off)
    elif scope == "all":
        out["stopped"] = not settings["mail"]
    else:
        out["stopped"] = not settings.get(f"{scope}_mail", True)
    return out


def stop(db: Session, token: str, *, undo: bool = False) -> dict[str, Any]:
    """Ends (or brings back) one kind of mail; ntfy and nexsift stay as they are."""
    account, scope = _stop_target(db, token)
    settings = prefs(account)
    if scope.startswith("entry:"):
        entry_id = int(scope.split(":")[1])
        if db.get(Entry, entry_id) is None:
            raise error("not_found", "Not found.", 404)
        own = db.get(NotifyEntry, (account.id, entry_id))
        if own is None:
            own = NotifyEntry(account_id=account.id, entry_id=entry_id, beat=None)
            db.add(own)
        own.mail_off = not undo
    elif scope == "all":
        if undo and not mail_ready(db, account):
            raise error("mail_not_ready", "Mail cannot be sent yet.", 422, fields=["mail"])
        settings["mail"] = undo
        _store(db, account, settings)
    else:
        settings[f"{scope}_mail"] = undo
        _store(db, account, settings)
    db.commit()
    logger.info("Mail %s account=%s scope=%s", "back" if undo else "unsubscribed", account.id, scope.split(":")[0])
    return stop_info(db, token)


# --- What the pages show --------------------------------------------------------------------------------------------


def _probe_shown(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) and value.get("at") else None


def shown(db: Session, account: Account) -> dict[str, Any]:
    """The settings page (AC-1, AC-3, AC-5, AC-6, AC-15, EC-1, EC-2)."""
    settings = prefs(account)
    store = PostStore(db)
    to = store.recipient(account.id)
    ready = configured(db, account, settings)
    rows = []
    for list_id in lists.visible_ids(db, account.id):
        row = db.get(BookmarkList, list_id)
        if row is None:
            continue
        beats, ways, bundle = list_setting(db, account.id, list_id)
        level = lists.level_of(db, row, account.id)
        rows.append({"id": row.id, "name": row.name, "inbox": row.inbox, "color": row.color,
                     "owner": lists.person(db.get(Account, row.owner_id)) if level != lists.OWNER else None,
                     "beats": beats, "own_ways": ways is not None, "bundle": bundle})
    rows.sort(key=lambda row: (row["owner"] is not None, not row["inbox"], row["name"].lower()))
    return {
        "ways": {
            "mail": {"on": bool(settings["mail"]) and ready["mail"], "ready": ready["mail"],
                     "server": bool(store.mail_settings().host), "address": to.address if to else "",
                     "probe": _probe_shown(settings["probes"].get("mail"))},
            "ntfy": {"on": bool(settings["ntfy"]["on"]), "server": settings["ntfy"]["server"],
                     "topic": settings["ntfy"]["topic"], "probe": _probe_shown(settings["probes"].get("ntfy"))},
            "nexsift": {"on": bool(settings["nexsift"]["on"]), "url": nexsift_url(settings),
                        "probe": _probe_shown(settings["probes"].get("nexsift"))},
        },
        "trouble": trouble(db, account.id),
        "quiet": settings["quiet"],
        "daily": settings["daily"],
        "weekly": settings["weekly"],
        "weekly_mail": bool(settings["weekly_mail"]),
        "daily_mail": bool(settings["daily_mail"]),
        "shared": bool(settings.get("shared", True)),
        "zone": changes.shown_zone(account),
        "defaults": DEFAULT_BEATS,
        "lists": rows,
    }


def list_shown(db: Session, account: Account, row: BookmarkList) -> dict[str, Any]:
    """The dialog "Meldungen für „<Liste>“" (AC-2, AC-8, AC-10)."""
    beats, ways, bundle = list_setting(db, account.id, row.id)
    settings = prefs(account)
    own = []
    for entry, setting in db.execute(select(Entry, NotifyEntry).join(NotifyEntry, NotifyEntry.entry_id == Entry.id)
                                     .where(NotifyEntry.account_id == account.id, Entry.list_id == row.id,
                                            Entry.deleted_at.is_(None), NotifyEntry.beat.is_not(None))
                                     .order_by(Entry.id)).all():
        own.append({"id": entry.id, "title": entries.shown_title(entry), "beat": setting.beat,
                    "quiet_through": setting.quiet_through})
    others = [person["name"] for person in
              ([lists.person(db.get(Account, row.owner_id))] + lists.shares_of(db, row.id))
              if person and person.get("id") != account.id]
    return {"beats": beats, "ways": ways, "bundle": bundle, "account_ways": sorted(account_ways(db, account, settings)),
            "ready": configured(db, account, settings), "entries": own, "others": others, "defaults": DEFAULT_BEATS}


def save_list(db: Session, account: Account, row: BookmarkList, body: dict[str, Any]) -> None:
    setting = db.get(NotifyList, (account.id, row.id))
    if setting is None:
        setting = NotifyList(account_id=account.id, list_id=row.id, beats={}, ways=None, bundle=True)
        db.add(setting)
    if isinstance(body.get("beats"), dict):
        beats = dict(setting.beats or {})
        for kind, value in body["beats"].items():
            if kind not in KINDS or value not in BEATS:
                raise error("invalid_input", "The input is not valid.", 422, fields=[f"beats.{kind}"])
            beats[kind] = value
        setting.beats = beats
    if "ways" in body:
        given = body["ways"]
        if given is None:
            setting.ways = None
        elif isinstance(given, dict):
            setting.ways = {way: bool(given.get(way)) for way in WAYS}
        else:
            raise error("invalid_input", "The input is not valid.", 422, fields=["ways"])
    if "bundle" in body:
        setting.bundle = bool(body["bundle"])
    db.commit()


def entry_shown(db: Session, account: Account, entry: Entry) -> dict[str, Any]:
    """The line at the entry: its own beat or the list's (AC-10)."""
    own = db.get(NotifyEntry, (account.id, entry.id))
    beats, _ways, _bundle = list_setting(db, account.id, entry.list_id)
    return {"beat": own.beat if own is not None else None, "quiet_through": bool(own and own.quiet_through),
            "mail_off": bool(own and own.mail_off), "list_beats": beats}


def save_entry(db: Session, account: Account, entry: Entry, body: dict[str, Any]) -> None:
    own = db.get(NotifyEntry, (account.id, entry.id))
    if own is None:
        own = NotifyEntry(account_id=account.id, entry_id=entry.id, beat=None)
        db.add(own)
    if "beat" in body:
        beat = body["beat"]
        if beat is not None and beat not in BEATS:
            raise error("invalid_input", "The input is not valid.", 422, fields=["beat"])
        own.beat = beat
    if "quiet_through" in body:
        own.quiet_through = bool(body["quiet_through"])
    if "mail_off" in body:
        own.mail_off = bool(body["mail_off"])
    db.commit()
