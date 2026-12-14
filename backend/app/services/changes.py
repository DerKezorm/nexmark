"""Seeing what changed (MARK-7): "Neu geändert" per person, "Letzte Änderungen", the history of an entry's versions
and the comparison of two versions as text and as picture.

**Per person** (AC-7): every event the watchers or the dead check write (``watch_events``, MARK-5, MARK-6) gets a row
in ``unseen_events`` for everybody who has the entry's list at that moment, its owner and every share. Seeing takes
the rows away: opening the entry (``entries.ON_OPEN``), opening the history at one change, "Alles als gesehen
markieren" for all lists or one (AC-6). Taking rows away twice does no harm (EC-10). An entry in the trash or a list
the person no longer has hides its rows in every query, nothing is deleted (EC-15).

**"Neu geändert"** on a row and the filter "Geändert" count changes and aims reached (``change``, ``target``); a dead
page, one back again and an area gone count in "Letzte Änderungen" and in the numbers of the sidebar, their row says
it in its own words (MARK-6, MARK-5).

**Days** are the person's (EC-16): the page tells the server the browser's time zone (``PUT /api/me/zone``, kept in
``account.preferences``); without one the server's (``TZ``), else UTC.

**The comparison** is a diff of lines on the server: lines that stayed show with three lines around a change, the
rest as pieces that open with their lines (EC-2). Comparing only the area takes its text from the version
(``versions.areas``; older versions: the block in ``boxes.json``); a version made before the area was chosen has none,
then both stand apart with the moment the area was set (EC-3). A PDF or a picture has no text comparison (EC-12).
"""

from __future__ import annotations

import difflib
import json
import logging
import os
from collections.abc import Callable, Iterable
from datetime import datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import and_, delete, exists, func, or_, select, text
from sqlalchemy.orm import Session

from ..db import MIGRATIONS
from ..errors import error
from ..models import Account, utcnow
from ..models_archive import PAGE, Version
from ..models_changes import UnseenEvent
from ..models_entries import Entry, EntryWatcher
from ..models_lists import BookmarkList, ListShare
from ..models_watch import AREA_SET, BACK, CHANGE, DEAD, TARGET, TOPICS, WatchEvent
from . import archive, entries, lists, urls, watchers

logger = logging.getLogger("nexmark.changes")

#: Kinds of event that make an entry "Neu geändert" (AC-1, AC-11).
CHANGED_KINDS = (CHANGE, TARGET)
#: Rows of "Letzte Änderungen" and versions of the history per page (EC-7).
PAGE_SIZE = 100
PAGE_MOST = 500
#: Lines that stay shown around a change in the comparison.
CONTEXT = 3
#: Above this many line pairs between the first and the last change the middle is shown as replaced as a whole,
#: so a page of thousands of changed lines stays quick (EC-2).
DIFF_MOST = 2_000_000
ZONE_MAX = 64


# --- The person's time zone (EC-16) ------------------------------------------------------------------------------


def _server_zone() -> tzinfo:
    try:
        return ZoneInfo(os.environ.get("TZ", "").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def zone_name(account: Account | None) -> str:
    prefs = (account.preferences or {}) if account is not None else {}
    found = prefs.get("zone") if isinstance(prefs, dict) else None
    return found if isinstance(found, str) else ""


def zone_of(account: Account | None) -> tzinfo:
    name = zone_name(account)
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return _server_zone()


def shown_zone(account: Account | None) -> str:
    return zone_name(account) or str(getattr(_server_zone(), "key", "UTC"))


#: Called with the session and the account after its zone changed: MARK-8 moves what waits for a moment of the day.
ON_ZONE: list[Callable[[Session, Account], None]] = []


def remember_zone(db: Session, account: Account, name: str) -> None:
    """The browser's zone (``Intl…timeZone``) when it is a real one; anything else: 422."""
    zone = (name or "").strip()
    try:
        if not zone or len(zone) > ZONE_MAX:
            raise ValueError
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise error("invalid_input", "The input is not valid.", 422, fields=["zone"]) from None
    if zone == zone_name(account):
        return
    row = db.get(Account, account.id) or account
    prefs = dict(row.preferences or {}) if isinstance(row.preferences, dict) else {}
    prefs["zone"] = zone
    row.preferences = prefs
    account.preferences = prefs
    for hook in ON_ZONE:
        hook(db, row)
    db.commit()


def local_day(moment: datetime, zone: tzinfo) -> str:
    return moment.astimezone(zone).date().isoformat()


# --- What an event is about ----------------------------------------------------------------------------------------


def topic_of(db: Session, event: WatchEvent) -> str:
    """``price``, ``word``, ``any`` or ``dead`` (the filter "Art" of AC-10 and the beat of MARK-8)."""
    if event.kind == AREA_SET:
        return ""
    if event.kind in (DEAD, BACK):
        return "dead"
    key = str((event.sentence or {}).get("key") or "")
    if key.startswith("price"):
        return "price"
    if key.startswith("word"):
        return "word"
    if key in ("paragraphs", "file_changed"):
        return "any"
    row = db.get(EntryWatcher, event.watcher_id) if event.watcher_id else None
    kind = str((row.spec or {}).get("kind") or "") if row is not None else ""
    return {"price": "price", "word_appears": "word", "word_gone": "word"}.get(kind, "any")


def people_of(db: Session, list_id: int) -> set[int]:
    """Everybody who has the list: its owner and every share, without deleted accounts."""
    row = db.get(BookmarkList, list_id)
    if row is None:
        return set()
    found = {row.owner_id, *db.scalars(select(ListShare.account_id).where(ListShare.list_id == list_id))}
    gone = set(db.scalars(select(Account.id).where(Account.id.in_(found), Account.deleted_at.is_not(None))))
    return found - gone


def _on_event(db: Session, event: WatchEvent) -> None:
    """A new event: its topic, and unseen for everybody who has the list now (AC-7, AC-12: each event counts)."""
    event.topic = topic_of(db, event)
    if event.kind == AREA_SET:
        return
    entry = db.get(Entry, event.entry_id)
    if entry is None:
        return
    db.flush()
    for account_id in people_of(db, entry.list_id):
        db.merge(UnseenEvent(account_id=account_id, event_id=event.id, entry_id=entry.id))


watchers.ON_EVENT.insert(0, _on_event)


# --- Unseen, seen and the numbers ------------------------------------------------------------------------------------


def _visible_unseen(db: Session, account_id: int, list_ids: Iterable[int] | None = None):
    ids = list(list_ids) if list_ids is not None else lists.visible_ids(db, account_id)
    return (select(UnseenEvent.event_id, Entry.list_id, UnseenEvent.entry_id)
            .join(Entry, Entry.id == UnseenEvent.entry_id)
            .where(UnseenEvent.account_id == account_id, Entry.deleted_at.is_(None), Entry.list_id.in_(ids)))


def _changed_entries(db: Session, account_id: int):
    """The entries with a change this person has not seen ("Neu geändert", filter "Geändert"; AC-1, AC-11)."""
    return (select(UnseenEvent.entry_id).join(WatchEvent, WatchEvent.id == UnseenEvent.event_id)
            .where(UnseenEvent.account_id == account_id, WatchEvent.kind.in_(CHANGED_KINDS)))


def _unseen_counts(db: Session, account_id: int, list_ids: list[int]) -> dict[int, int]:
    """Per list the changes this person has not seen (the sidebar, AC-8; MARK-2 B13)."""
    found = db.execute(select(Entry.list_id, func.count()).select_from(UnseenEvent)
                       .join(Entry, Entry.id == UnseenEvent.entry_id)
                       .where(UnseenEvent.account_id == account_id, Entry.deleted_at.is_(None),
                              Entry.list_id.in_(list_ids))
                       .group_by(Entry.list_id)).all()
    return {list_id: int(number) for list_id, number in found}


def unseen_total(db: Session, account_id: int) -> int:
    ids = lists.visible_ids(db, account_id)
    if not ids:
        return 0
    return int(db.scalar(select(func.count()).select_from(_visible_unseen(db, account_id, ids).subquery())) or 0)


def seen_entry(db: Session, entry: Entry, account_id: int | None = None) -> None:
    """The person opened the entry: every change of it is seen, for this person only (AC-6, AC-7)."""
    if account_id is None:
        return
    db.execute(delete(UnseenEvent).where(UnseenEvent.account_id == account_id, UnseenEvent.entry_id == entry.id))
    db.commit()


def seen_events(db: Session, account_id: int, ids: Iterable[int]) -> None:
    wanted = [int(each) for each in ids]
    if wanted:
        db.execute(delete(UnseenEvent).where(UnseenEvent.account_id == account_id, UnseenEvent.event_id.in_(wanted)))
        db.commit()


def seen_all(db: Session, account_id: int, list_id: int | None = None) -> None:
    """"Alles als gesehen markieren": every list, or one with the filter "Liste" (AC-6). Twice is once (EC-10)."""
    if list_id is not None:
        lists.reach(db, list_id, account_id)
        in_list = select(Entry.id).where(Entry.list_id == list_id)
        db.execute(delete(UnseenEvent).where(UnseenEvent.account_id == account_id,
                                             UnseenEvent.entry_id.in_(in_list)))
    else:
        db.execute(delete(UnseenEvent).where(UnseenEvent.account_id == account_id))
    db.commit()


entries.CHANGED.append(_changed_entries)
entries.ON_OPEN.append(seen_entry)
lists.UNSEEN_COUNTS.append(_unseen_counts)


# --- "Letzte Änderungen" (AC-2, AC-10, AC-13, EC-5 to EC-7, EC-16) ----------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _watch_kind(spec: dict[str, Any] | None) -> str:
    """"Preis", "Preis mit Ziel", "Wort", "Jede Änderung" (the meta of a row)."""
    if not spec:
        return ""
    kind = str(spec.get("kind") or "")
    if kind == "price":
        return "price_target" if spec.get("price_when") == "below" else "price"
    return kind


def _version_ids(db: Session, ids: set[int]) -> set[int]:
    ids.discard(None)  # type: ignore[arg-type]
    if not ids:
        return set()
    return set(db.scalars(select(Version.id).where(Version.id.in_(ids))))


def _others(db: Session, account_id: int, list_ids: list[int]) -> dict[str, Any] | None:
    """The first list of these that somebody else has too, with their names (AC-7: the sentence under the list)."""
    for list_id in list_ids:
        names = []
        for person_id in sorted(people_of(db, list_id) - {account_id}):
            row = db.get(Account, person_id)
            if row is not None:
                names.append(row.display_name or row.name)
        if names:
            found = db.get(BookmarkList, list_id)
            return {"list": {"id": list_id, "name": found.name if found else "", "inbox": bool(found and found.inbox)},
                    "names": names}
    return None


def recent(db: Session, account: Account, *, topic: str = "", list_id: int | None = None, only_new: bool = False,
           before: int | None = None, limit: int = PAGE_SIZE) -> dict[str, Any]:
    """Every change of every list the person sees, newest first, a page at a time; each with its day in the person's
    zone. ``new_total`` counts every unseen change, whatever the filters."""
    if topic and topic not in TOPICS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["topic"])
    visible = lists.visible_ids(db, account.id)
    ids = visible
    if list_id is not None:
        if list_id not in visible:
            lists.reach(db, list_id, account.id)
        ids = [list_id]
    limit = max(1, min(limit, PAGE_MOST))
    zone = zone_of(account)
    query = (select(WatchEvent, Entry).join(Entry, Entry.id == WatchEvent.entry_id)
             .where(Entry.list_id.in_(ids), Entry.deleted_at.is_(None), WatchEvent.kind != AREA_SET))
    if topic:
        query = query.where(WatchEvent.topic == topic)
    if only_new:
        query = query.where(exists().where(UnseenEvent.account_id == account.id,
                                           UnseenEvent.event_id == WatchEvent.id))
    if before is not None:
        mark = db.get(WatchEvent, before)
        if mark is not None:
            query = query.where(or_(WatchEvent.created_at < mark.created_at,
                                    and_(WatchEvent.created_at == mark.created_at, WatchEvent.id < mark.id)))
    found = db.execute(query.order_by(WatchEvent.created_at.desc(), WatchEvent.id.desc()).limit(limit + 1)).all()
    more = len(found) > limit
    found = found[:limit]
    event_ids = [event.id for event, _ in found]
    unseen = set(db.scalars(select(UnseenEvent.event_id).where(UnseenEvent.account_id == account.id,
                                                               UnseenEvent.event_id.in_(event_ids)))) \
        if event_ids else set()
    list_rows = {row.id: row for row in db.scalars(select(BookmarkList).where(
        BookmarkList.id.in_({entry.list_id for _, entry in found})))}
    owners = {row.id: row for row in db.scalars(select(Account).where(
        Account.id.in_({row.owner_id for row in list_rows.values()})))}
    specs = dict(db.execute(select(EntryWatcher.id, EntryWatcher.spec).where(
        EntryWatcher.id.in_({event.watcher_id for event, _ in found if event.watcher_id}))).all())
    newest = dict(db.execute(select(Version.entry_id, func.max(Version.created_at)).where(
        Version.entry_id.in_({entry.id for _, entry in found})).group_by(Version.entry_id)).all())
    there = _version_ids(db, {event.version_before for event, _ in found} | {event.version_after for event, _ in found})
    items = []
    for event, entry in found:
        list_row = list_rows[entry.list_id]
        owner = owners.get(list_row.owner_id)
        items.append({
            "id": event.id,
            "entry_id": entry.id,
            "title": entries.shown_title(entry),
            "url": entry.url,
            "host": urls.host_of(entry.url),
            "list": {"id": list_row.id, "name": list_row.name, "inbox": list_row.inbox, "color": list_row.color},
            "owner": lists.person(owner) if list_row.owner_id != account.id else None,
            "kind": event.kind,
            "topic": event.topic,
            "sentence": event.sentence,
            "watcher_id": event.watcher_id,
            "watch_kind": _watch_kind(specs.get(event.watcher_id)) if event.watcher_id else "",
            "created_at": event.created_at.isoformat(),
            "day": local_day(event.created_at, zone),
            "new": event.id in unseen,
            "archived_at": _iso(newest.get(entry.id)),
            "version_before": event.version_before if event.version_before in there else None,
            "version_after": event.version_after if event.version_after in there else None,
        })
    return {
        "items": items,
        "next": str(event_ids[-1]) if more and event_ids else None,
        "new_total": unseen_total(db, account.id),
        "today": local_day(utcnow(), zone),
        "zone": shown_zone(account),
        "others": _others(db, account.id, ids),
    }


# --- The history of an entry (AC-3, AC-12, AC-14, EC-1, EC-7, EC-11, EC-14) ------------------------------------------


def _event_shown(event: WatchEvent, unseen: set[int]) -> dict[str, Any]:
    return {"id": event.id, "kind": event.kind, "topic": event.topic, "sentence": event.sentence,
            "watcher_id": event.watcher_id, "created_at": event.created_at.isoformat(), "new": event.id in unseen,
            "version_before": event.version_before, "version_after": event.version_after}


def watchers_of(db: Session, entry_id: int) -> list[dict[str, Any]]:
    out = []
    for row in watchers.rows_of(db, entry_id):
        spec = row.spec or {}
        out.append({"id": row.id, "kind": spec.get("kind"), "price_when": spec.get("price_when"),
                    "every": spec.get("every"), "area": spec.get("area") or None})
    return out


def area_changes(db: Session, entry_id: int) -> list[dict[str, Any]]:
    found = db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry_id, WatchEvent.kind == AREA_SET)
                       .order_by(WatchEvent.created_at, WatchEvent.id))
    return [{"at": event.created_at.isoformat(), "watcher_id": event.watcher_id,
             "area": (event.sentence or {}).get("values", {}).get("area", ""),
             "selector": (event.sentence or {}).get("values", {}).get("selector", "")} for event in found]


def _cursor(db: Session, entry_id: int, before: str | None) -> tuple[datetime, str, int] | None:
    """``v<id>`` or ``e<id>``: the last item of the page before."""
    if not before or before[0] not in "ve" or not before[1:].isdigit():
        return None
    number = int(before[1:])
    row = db.get(Version, number) if before[0] == "v" else db.get(WatchEvent, number)
    if row is None or row.entry_id != entry_id:
        return None
    return row.created_at, before[0], number


def _older(column_at: Any, column_id: Any, mark: tuple[datetime, str, int] | None, kind: str) -> Any:
    if mark is None:
        return True
    at, mark_kind, number = mark
    if mark_kind == kind:
        return or_(column_at < at, and_(column_at == at, column_id < number))
    return column_at < at


def history(db: Session, entry: Entry, list_row: BookmarkList, level: str, account: Account, *,
            before: str | None = None, limit: int = PAGE_SIZE) -> dict[str, Any]:
    """The versions of an entry and the events without a version (dead, back, area gone, area chosen),
    newest first, a page at a time; each version with the sentences of its events (one line per watcher, AC-12)."""
    limit = max(1, min(limit, PAGE_MOST))
    mark = _cursor(db, entry.id, before)
    versions = list(db.scalars(select(Version).where(Version.entry_id == entry.id,
                                                     _older(Version.created_at, Version.id, mark, "v"))
                               .order_by(Version.created_at.desc(), Version.id.desc()).limit(limit + 1)))
    loose = list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry.id,
                                                     WatchEvent.version_after.is_(None),
                                                     _older(WatchEvent.created_at, WatchEvent.id, mark, "e"))
                            .order_by(WatchEvent.created_at.desc(), WatchEvent.id.desc()).limit(limit + 1)))
    merged: list[tuple[datetime, int, str, Any]] = [(row.created_at, row.id, "v", row) for row in versions]
    merged += [(row.created_at, row.id, "e", row) for row in loose]
    merged.sort(key=lambda item: (item[0], item[2] == "v", item[1]), reverse=True)
    more = len(merged) > limit
    merged = merged[:limit]
    shown_versions = [row for _, _, kind, row in merged if kind == "v"]
    ids = [version.id for version in shown_versions]
    events = list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry.id,
                                                      WatchEvent.version_after.in_(ids)))) if ids else []
    events += [row for _, _, kind, row in merged if kind == "e"]
    unseen = set(db.scalars(select(UnseenEvent.event_id).where(
        UnseenEvent.account_id == account.id, UnseenEvent.event_id.in_([event.id for event in events])))) \
        if events else set()
    by_version: dict[int, list[WatchEvent]] = {}
    for event in events:
        if event.version_after is not None:
            by_version.setdefault(event.version_after, []).append(event)
    items: list[dict[str, Any]] = []
    for _, _, kind, row in merged:
        if kind == "v":
            own = sorted(by_version.get(row.id, []), key=lambda event: event.id)
            items.append({**archive.shown(row), "item": "version",
                          "events": [_event_shown(event, unseen) for event in own],
                          "new": any(event.id in unseen for event in own)})
        else:
            items.append({"item": "event", **_event_shown(row, unseen)})
    last = merged[-1] if merged else None
    first = db.scalar(select(Version.id).where(Version.entry_id == entry.id)
                      .order_by(Version.created_at, Version.id).limit(1))
    return {
        "entry": {"id": entry.id, "title": entries.shown_title(entry), "url": entry.url,
                  "host": urls.host_of(entry.url), "level": level, "dead": entry.dead,
                  "list": {"id": list_row.id, "name": list_row.name, "inbox": list_row.inbox,
                           "color": list_row.color}},
        "items": items,
        "total": archive.count(db, entry.id),
        "first_version": first,
        "next": f"{last[2]}{last[1]}" if more and last else None,
        "watchers": watchers_of(db, entry.id),
        "area_changes": area_changes(db, entry.id),
        "keep": entry.keep,
        "keep_list": list_row.keep_default,
    }


# --- Comparing two versions (AC-4, AC-9, EC-2, EC-3, EC-9, EC-12, EC-14) ---------------------------------------------


def _lines(value: str) -> list[str]:
    return [line.strip() for line in (value or "").split("\n") if line.strip()]


def _collapse(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs of lines that stayed: three lines around each change, the rest one piece with its lines."""
    out: list[dict[str, Any]] = []
    index = 0
    while index < len(rows):
        if rows[index]["t"] != "same":
            out.append(rows[index])
            index += 1
            continue
        end = index
        while end < len(rows) and rows[end]["t"] == "same":
            end += 1
        run = rows[index:end]
        head = CONTEXT if index > 0 else 0
        tail = CONTEXT if end < len(rows) else 0
        if len(run) <= head + tail + 1:
            out.extend(run)
        else:
            out.extend(run[:head])
            out.append({"t": "skip", "lines": [row["x"] for row in run[head:len(run) - tail]]})
            out.extend(run[len(run) - tail:])
        index = end
    return out


def diff(old: str, new: str) -> dict[str, Any]:
    """The lines of two texts: removed (``del``), new (``add``), the same (``same``), long same runs as ``skip``."""
    before, after = _lines(old), _lines(new)
    start = 0
    while start < len(before) and start < len(after) and before[start] == after[start]:
        start += 1
    end = 0
    while end < len(before) - start and end < len(after) - start and before[-1 - end] == after[-1 - end]:
        end += 1
    middle_old = before[start:len(before) - end]
    middle_new = after[start:len(after) - end]
    rows: list[dict[str, Any]] = [{"t": "same", "x": line} for line in before[:start]]
    if len(middle_old) * len(middle_new) > DIFF_MOST:
        rows += [{"t": "del", "x": line} for line in middle_old] + [{"t": "add", "x": line} for line in middle_new]
    else:
        matcher = difflib.SequenceMatcher(None, middle_old, middle_new, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                rows += [{"t": "same", "x": line} for line in middle_old[i1:i2]]
                continue
            rows += [{"t": "del", "x": line} for line in middle_old[i1:i2]]
            rows += [{"t": "add", "x": line} for line in middle_new[j1:j2]]
    rows += [{"t": "same", "x": line} for line in before[len(before) - end:]] if end else []
    changed = sum(1 for row in rows if row["t"] != "same")
    return {"rows": _collapse(rows) if changed else [], "changed": changed, "lines": len(rows), "same": not changed}


def area_text(version: Version, selector: str) -> str | None:
    """The text of an area in a version: kept with it, else its block in ``boxes.json``; None: not in this version."""
    if isinstance(version.areas, dict) and selector in version.areas:
        found = version.areas[selector]
        return str(found) if found is not None else None
    path = archive.version_dir(version) / archive.BOXES
    try:
        boxes = json.loads(path.read_text(encoding="utf-8")).get("boxes", [])
    except (OSError, ValueError, AttributeError):
        return None
    for box in boxes:
        if isinstance(box, list) and len(box) >= 6 and box[4] == selector:
            return str(box[5])
    return None


def _brief(version: Version) -> dict[str, Any]:
    return {"id": version.id, "created_at": version.created_at.isoformat(), "kind": version.kind,
            "shot": bool(version.shot_bytes) and not version.shot_dropped, "shot_cut": version.shot_cut,
            "shot_width": version.shot_width, "shot_height": version.shot_height,
            "file": bool(version.file_bytes) and not version.shot_dropped, "file_type": version.file_type,
            "text_dropped": version.text_dropped, "sentence": version.sentence, "reason": version.reason}


def _version_of(db: Session, entry: Entry, version_id: int) -> Version:
    version = db.get(Version, version_id)
    if version is None or version.entry_id != entry.id:
        raise error("version_gone", "This version is no longer kept.", 404)
    return version


def compare(db: Session, entry: Entry, one: int, other: int, *, scope: str = "area",
            selector: str = "") -> dict[str, Any]:
    """Two versions of an entry, the older first, as text: the whole page or one area."""
    first, second = _version_of(db, entry, one), _version_of(db, entry, other)
    older, newer = sorted((first, second), key=lambda version: (version.created_at, version.id))
    out: dict[str, Any] = {"before": _brief(older), "after": _brief(newer), "scope": "page", "area": None,
                           "file": older.kind != PAGE or newer.kind != PAGE, "dropped": False, "split": None,
                           "area_fallback": False, "rows": [], "changed": 0, "lines": 0, "same": False}
    if out["file"]:
        out["same"] = bool(older.digest) and older.digest == newer.digest
        return out
    if older.text_dropped or newer.text_dropped:
        out["dropped"] = True
        return out
    old_text, new_text = older.text, newer.text
    if scope == "area" and selector:
        sets = area_changes(db, entry.id)
        mine = [change for change in sets if change["selector"] == selector]
        watcher_id = mine[-1]["watcher_id"] if mine else None
        area = next((row["area"] for row in watchers_of(db, entry.id)
                     if row["area"] and row["area"].get("selector") == selector), None)
        name = (area or {}).get("name", "") or (mine[-1]["area"] if mine else "")
        out["area"] = {"selector": selector, "name": name}
        out["scope"] = "area"
        # The area of this watcher was set between the two (EC-3): both stand apart, each as it was watched.
        border = [change for change in sets if change["watcher_id"] == watcher_id
                  and older.created_at.isoformat() < change["at"] <= newer.created_at.isoformat()] \
            if watcher_id is not None else []
        if border:
            earlier = [change for change in sets if change["watcher_id"] == watcher_id
                       and change["at"] <= older.created_at.isoformat()]
            was = earlier[-1]["selector"] if earlier else ""
            was_text = (area_text(older, was) if was else None)
            now_text = area_text(newer, selector)
            out["split"] = {"set_at": border[-1]["at"], "area": name, "from": earlier[-1]["area"] if was else "",
                            "before": _lines(was_text if was_text is not None else old_text),
                            "after": _lines(now_text if now_text is not None else new_text)}
            return out
        before_area, after_area = area_text(older, selector), area_text(newer, selector)
        if before_area is not None and after_area is not None:
            old_text, new_text = before_area, after_area
        else:
            out["scope"] = "page"
            out["area_fallback"] = True
    out.update(diff(old_text, new_text))
    return out


def short_diff(db: Session, event: WatchEvent, most: int = 6) -> list[tuple[str, str]]:
    """The first changed lines of an event's change ("Kurz-Diff", MARK-8 AC-4): ``("-", line)`` and ``("+", line)``."""
    if not event.version_before or not event.version_after:
        return []
    entry = db.get(Entry, event.entry_id)
    if entry is None:
        return []
    row = db.get(EntryWatcher, event.watcher_id) if event.watcher_id else None
    area = (row.spec or {}).get("area") if row is not None else None
    try:
        found = compare(db, entry, event.version_before, event.version_after, scope="area" if area else "page",
                        selector=(area or {}).get("selector", ""))
    except HTTPException:  # a version gone since (EC-14): no lines
        return []
    out = [("-" if row_["t"] == "del" else "+", row_["x"]) for row_ in found.get("rows", [])
           if row_["t"] in ("del", "add")]
    return out[:most]


# --- Events written before MARK-7 -------------------------------------------------------------------------------------


def _topics_of_older_events(connection: Any) -> None:
    """Events of before get their topic; the newest change of a watcher still "Neu geändert" is unseen for everybody
    who has the list, as it was for all of them together until now."""
    specs = {row_id: (json.loads(spec) if isinstance(spec, str) else spec or {})
             for row_id, spec in connection.execute(text("SELECT id, spec FROM entry_watchers")).all()}
    for event_id, kind, sentence, watcher_id in connection.execute(text(
            "SELECT id, kind, sentence, watcher_id FROM watch_events")).all():
        values = json.loads(sentence) if isinstance(sentence, str) else (sentence or {})
        key = str((values or {}).get("key") or "")
        if kind == AREA_SET:
            topic = ""
        elif kind in (DEAD, BACK):
            topic = "dead"
        elif key.startswith("price"):
            topic = "price"
        elif key.startswith("word"):
            topic = "word"
        elif key in ("paragraphs", "file_changed"):
            topic = "any"
        else:
            spec_kind = str((specs.get(watcher_id) or {}).get("kind") or "")
            topic = {"price": "price", "word_appears": "word", "word_gone": "word"}.get(spec_kind, "any")
        connection.execute(text("UPDATE watch_events SET topic = :topic WHERE id = :id"),
                           {"topic": topic, "id": event_id})
    newest = connection.execute(text(
        "SELECT MAX(ev.id), ev.entry_id, e.list_id FROM watch_events ev "
        "JOIN entry_watchers w ON w.id = ev.watcher_id JOIN entries e ON e.id = ev.entry_id "
        "WHERE w.state = 'changed' AND ev.kind IN ('change', 'target') GROUP BY ev.watcher_id")).all()
    for event_id, entry_id, list_id in newest:
        people = {row[0] for row in connection.execute(text(
            "SELECT owner_id FROM lists WHERE id = :id UNION SELECT account_id FROM list_shares WHERE list_id = :id"),
            {"id": list_id}).all()}
        for account_id in people:
            connection.execute(text(
                "INSERT OR IGNORE INTO unseen_events (account_id, event_id, entry_id) VALUES (:a, :e, :n)"),
                {"a": account_id, "e": event_id, "n": entry_id})


MIGRATIONS["watch_events.topic"] = _topics_of_older_events
