"""Watchers (MARK-5): what an entry is watched for, checked by rules, without AI.

Every entry has its watchers as rows (``entry_watchers``); one that follows its list's defaults ("Vorgabe") has them
written from the defaults (``entries.follow_defaults``), one with own watchers ("Eigene") keeps them. Changing a
watcher at the entry makes the entry "Eigene" (AC-7); pausing, resuming and "Jetzt prüfen" do not.

**Checking** is a duty of the scheduler (MARK-4): one fetch serves every due watcher of an entry and the archive.
Each watcher compares the page (or its area, without its exclusions, the noise taken out) with what it learnt at its
last successful check (EC-5):

- every change (``any``): paragraphs changed, new or gone, from a share of changed text on (``threshold``); a PDF or
  picture by its checksum;
- ``price``: the page's one price (the shop's own data first; in an area its first price that is not struck through,
  else its first bare number; ``services/prices``), compared by ``price_when``;
- ``word_appears`` / ``word_gone``: the words folded (case, umlauts, ß; EC-7), whole words only.

The first look only learns the page. A change or an aim reached makes a version (MARK-4 AC-4), writes the sentence
to the entry and an event (``watch_events``, ``ON_EVENT``) for MARK-7 and MARK-8. A page that refuses (403, 429) is
no change; from three refusals in a row the watcher checks daily, until the page answers (EC-4).
"""

from __future__ import annotations

import difflib
import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from ..db import MIGRATIONS
from ..errors import error
from ..models import Account, utcnow
from ..models_archive import CHANGE, IMAGE, PAGE, PDF
from ..models_entries import LOCAL, Entry, EntryWatcher
from ..models_lists import BookmarkList
from ..models_watch import AREA_MISSING, AREA_SET, TARGET, WatchEvent
from ..models_watch import CHANGE as EVENT_CHANGE
from . import archive, entries, fetcher, lists, noise, prices, scheduler, watch_spec
from .folding import fold

logger = logging.getLogger("nexmark.watchers")

WATCHING = "watching"
CHANGED = "changed"
TARGET_STATE = "target"
NO_PRICE = "no_price"
MISSING = "area_missing"
BLOCKED = "blocked"
#: MARK-32 AC-10: the server does not reach the page, the last version came from the account's browser.
BROWSER_ONLY = "browser_only"
STATES = (WATCHING, CHANGED, TARGET_STATE, NO_PRICE, MISSING, BLOCKED, BROWSER_ONLY)

#: Refusals in a row after which a watcher checks only daily (EC-4).
BLOCKS_DAILY = 3
DAILY = timedelta(days=1)
#: At most one notification per watcher in this time (AC-11; the rest wait for MARK-8's digest).
NOTIFY_GAP = timedelta(hours=1)
#: The fields of a watcher one may change one by one (EC-11).
FIELDS = ("kind", "every", "price_when", "target", "words", "area", "exclusions", "threshold")
#: Changing these makes the watcher learn the page anew.
_RELEARN = ("kind", "price_when", "words", "area", "exclusions")

#: An event was written (MARK-7: "Neu geändert" and the history; MARK-8: notifications, only ``notify``). Called in
#: the session that wrote it, before the commit; the event's ``version_after`` is filled once the version is written.
ON_EVENT: list[Callable[[Session, WatchEvent], None]] = []


# --- Shown -----------------------------------------------------------------------------------------------------------


def _interval(db: Session, row: EntryWatcher) -> timedelta:
    if row.blocks >= BLOCKS_DAILY:
        return DAILY
    every = watch_spec.effective_every(db, str((row.spec or {}).get("every") or watch_spec.DEFAULT_EVERY))
    return timedelta(minutes=watch_spec.EVERY_MINUTES[every])


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def describe(db: Session, row: EntryWatcher, people: dict[int, Account] | None = None) -> dict[str, Any]:
    """One watcher as the page shows it: what it looks for and what it found (AC-12, AC-13)."""
    spec = watch_spec.shown(db, [row.spec])
    paused_by = None
    if row.paused_by is not None:
        account = (people or {}).get(row.paused_by) or db.get(Account, row.paused_by)
        paused_by = lists.person(account)
    return {
        "id": row.id,
        "spec": spec[0] if spec else dict(row.spec or {}),
        "state": row.state,
        "found_price": row.found_price,
        "last_check_at": _iso(row.last_check_at),
        "last_result": row.last_result,
        "last_ok": row.last_ok,
        "next_check_at": None if row.paused_at else _iso(row.next_check_at),
        "blocks": row.blocks,
        "blocked_status": row.blocked_status,
        "daily": row.blocks >= BLOCKS_DAILY,
        "paused": row.paused_at is not None,
        "paused_at": _iso(row.paused_at),
        "paused_by": paused_by,
        "last_event_at": _iso(row.last_event_at),
        "last_sentence": row.last_sentence,
    }


def rows_of(db: Session, entry_id: int) -> list[EntryWatcher]:
    return list(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry_id)
                           .order_by(EntryWatcher.position, EntryWatcher.id)))


def file_only(db: Session, entry: Entry) -> bool:
    """A PDF or a picture behind the address: only "Jede Änderung" and "Nur Seite tot" (AC-1, MARK-4 EC-5)."""
    newest = archive.latest_fetched(db, entry.id)
    return newest is not None and newest.kind in (PDF, IMAGE)


def overview(db: Session, entry: Entry, list_row: BookmarkList, level: str) -> dict[str, Any]:
    """The watchers of an entry for the dialog and the box on the entry's page."""
    found = rows_of(db, entry.id)
    people = {row.id: row for row in db.scalars(select(Account).where(
        Account.id.in_({row.paused_by for row in found if row.paused_by is not None})))}
    return {
        "entry_id": entry.id,
        "level": level,
        "follows_default": entry.follows_default,
        "list": {"id": list_row.id, "name": list_row.name, "inbox": list_row.inbox},
        "list_defaults": watch_spec.shown(db, list_row.watch_defaults),
        "allowed_every": watch_spec.allowed_every(db),
        "file_only": file_only(db, entry),
        "watchers": [describe(db, row, people) for row in found],
    }


def _row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """The watchers' states of every entry, in the order of ``watchers`` (for the cards, AC-13)."""
    del account_id
    ids = [entry.id for entry in found]
    out: dict[int, dict[str, Any]] = {entry_id: {"watch_states": []} for entry_id in ids}
    rows = db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id.in_(ids))
                      .order_by(EntryWatcher.entry_id, EntryWatcher.position, EntryWatcher.id))
    for row in rows:
        out[row.entry_id]["watch_states"].append(describe(db, row))
    for entry in found:
        out[entry.id]["last_sentence"] = entry.last_sentence
    return out


def list_watchers(db: Session, list_row: BookmarkList) -> dict[str, Any]:
    """"Liste bearbeiten › Wächter": every entry with its watchers and the mark "Vorgabe" or "Eigene" (AC-14)."""
    found = list(db.scalars(select(Entry).where(Entry.list_id == list_row.id, Entry.deleted_at.is_(None))
                            .order_by(Entry.created_at.desc(), Entry.id.desc())))
    specs: dict[int, list[Any]] = {entry.id: [] for entry in found}
    for entry_id, spec in db.execute(select(EntryWatcher.entry_id, EntryWatcher.spec)
                                     .where(EntryWatcher.entry_id.in_(list(specs)))
                                     .order_by(EntryWatcher.position, EntryWatcher.id)):
        specs[entry_id].append(spec)
    shown_title = entries.shown_title
    return {
        "defaults": watch_spec.shown(db, list_row.watch_defaults),
        "total": len(found),
        "following": sum(1 for entry in found if entry.follows_default),
        "own": sum(1 for entry in found if not entry.follows_default),
        "entries": [{"id": entry.id, "title": shown_title(entry), "host": entry.host,
                     "follows_default": entry.follows_default, "watchers": watch_spec.shown(db, specs[entry.id])}
                    for entry in found],
    }




# --- Changing (AC-1, AC-7, AC-9, AC-10, AC-11, AC-15, EC-8, EC-11) -------------------------------------------------


def _clean(db: Session, entry: Entry, raw: Any) -> dict[str, Any]:
    try:
        spec = watch_spec.clean(db, raw)
    except watch_spec.SpecError as problem:
        raise error("invalid_watcher", "A watcher is not valid.", 422, fields=[problem.field],
                    field=problem.field) from None
    if spec["kind"] != "any" and file_only(db, entry):
        raise error("file_only", "Only every change can be watched in a file.", 422, fields=["kind"])
    return spec


def _own(entry: Entry) -> None:
    entry.follows_default = False
    entry.updated_at = utcnow()


def _relearn(row: EntryWatcher) -> None:
    row.base_set = False
    row.base_text = ""
    row.base_price = None
    row.base_words = []
    row.base_digest = ""
    row.found_price = None
    row.state = WATCHING
    row.last_result = None
    row.next_check_at = utcnow()
    row.asked = True


def add(db: Session, entry: Entry, raw: Any) -> EntryWatcher:
    """"Wächter hinzufügen": one more watcher with its own kind (AC-11). A home-network bookmark has none (MARK-4
    AC-12)."""
    if entry.fetch_state == LOCAL or entry.archive_state == "local":
        raise error("home_network", "Addresses in the home network are not fetched.", 409)
    if not entry.url:
        # MARK-27 AC-7: an entry without an address has nothing to watch.
        raise error("no_address", "Without an address there is nothing to watch.", 409)
    found = rows_of(db, entry.id)
    if len(found) >= watch_spec.MOST:
        raise error("too_many_watchers", "This entry has as many watchers as it may.", 422, most=watch_spec.MOST)
    spec = _clean(db, entry, raw)
    position = (found[-1].position + 1) if found else 0
    row = EntryWatcher(entry_id=entry.id, position=position, spec=spec, next_check_at=utcnow(), created_at=utcnow())
    db.add(row)
    _own(entry)
    evaluate_latest(db, entry, row)
    db.commit()
    scheduler.wake()
    return row


def update(db: Session, entry: Entry, row: EntryWatcher, changes: dict[str, Any]) -> None:
    """Writes the fields given and only those (EC-11: the last change wins per field). ``area`` null: the whole page
    ("Ganze Seite")."""
    merged = dict(row.spec or {})
    for name in FIELDS:
        if name in changes:
            if changes[name] is None:
                merged.pop(name, None)
            else:
                merged[name] = changes[name]
    spec = _clean(db, entry, merged)
    relearn = any((row.spec or {}).get(name) != spec.get(name) for name in _RELEARN)
    if spec != row.spec:
        if (row.spec or {}).get("area") != spec.get("area"):
            _area_set(db, entry, row, spec.get("area"))
        row.spec = spec
        _own(entry)
        if relearn:
            _relearn(row)
            evaluate_latest(db, entry, row)
        else:
            row.next_check_at = min(row.next_check_at or utcnow(), (row.last_check_at or utcnow())
                                    + _interval(db, row))
    db.commit()
    scheduler.wake()


def price_on(version: Any, area: dict[str, Any] | None) -> tuple[bool, prices.Price | None]:
    """The price of a version, of the whole page or of an area: whether the version knows the text it needs, and the
    price found there (MARK-5 AC-20)."""
    if version is None or version.kind != PAGE:
        return False, None
    facts = prices.Facts.load(version.offers)
    if area:
        text = archive.area_text(version, str(area.get("selector") or ""))
        if text is None:
            return False, None
        return True, prices.main(text, area=True, facts=facts)
    if version.text_dropped or not version.text:
        return facts.offer is not None, facts.offer
    return True, prices.main(version.text, facts=facts)


def evaluate_latest(db: Session, entry: Entry, row: EntryWatcher) -> None:
    """A price watcher just set or changed (an area chosen, MARK-5 AC-20): what it finds on the newest version, at
    once, instead of at the next check. It only shows the price (or that the area holds none); what it
    compares with is still learnt at the next check, which comes at once (``_relearn``), so a block's text shortened
    in the version never makes a change."""
    spec = row.spec or {}
    if spec.get("kind") != "price":
        return
    known, found = price_on(archive.latest_fetched(db, entry.id), spec.get("area"))
    if not known:
        return
    if found is None:
        row.state = NO_PRICE
        row.found_price = None
        row.last_result = {"key": "no_price", "values": {"area": (spec.get("area") or {}).get("name", "")}}
        return
    row.found_price = prices.shown(found)
    row.state = WATCHING
    row.last_result = {"key": "learnt_price", "values": {"new": found.value, "currency": found.currency,
                                                          "unit": found.unit}}
    entry.price = found.value
    entry.price_text = found.text[:64]


def _area_set(db: Session, entry: Entry, row: EntryWatcher, area: dict[str, Any] | None) -> None:
    """The area was chosen or changed: a line in the history (MARK-7, "area chosen"), never a change."""
    area = area or {}
    event = WatchEvent(entry_id=entry.id, watcher_id=row.id, kind=AREA_SET, notify=False, created_at=utcnow(),
                       sentence={"key": "area_set", "values": {"area": area.get("name", ""),
                                                               "selector": area.get("selector", "")}})
    db.add(event)
    db.flush()
    for hook in ON_EVENT:
        hook(db, event)


def remove(db: Session, entry: Entry, row: EntryWatcher) -> None:
    """"Wächter entfernen"."""
    db.delete(row)
    _own(entry)
    db.commit()


def follow(db: Session, entry: Entry) -> None:
    """Back to the list's defaults ("Vorgabe der Liste")."""
    entries.follow_defaults(db, entry)
    entry.updated_at = utcnow()
    db.commit()
    scheduler.wake()


def pause(db: Session, row: EntryWatcher, account_id: int) -> None:
    """Pausing (AC-10): no more checks until "Fortsetzen"; the dead check (MARK-6) goes on."""
    if row.paused_at is None:
        row.paused_at = utcnow()
        row.paused_by = account_id
        db.commit()


def resume(db: Session, row: EntryWatcher) -> None:
    if row.paused_at is not None:
        row.paused_at = None
        row.paused_by = None
        now = utcnow()
        if row.next_check_at is None or row.next_check_at < now:
            row.next_check_at = now
        db.commit()
        scheduler.wake()


def check_now(db: Session, entry: Entry, row: EntryWatcher) -> bool:
    """"Jetzt prüfen" (AC-9): at once; while a check runs, nothing more (EC-9). Answers whether one was asked."""
    if entry.running_since is not None:
        return False
    row.next_check_at = utcnow()
    row.asked = True
    db.commit()
    scheduler.wake()
    return True


def seen(db: Session, entry: Entry, account_id: int | None = None) -> None:
    """Somebody opened the entry: the watcher's state "changed" goes back to watching. "Neu geändert" itself is per
    person (MARK-7, ``services/changes``)."""
    touched = False
    for row in rows_of(db, entry.id):
        if row.state == CHANGED:
            row.state = WATCHING
            touched = True
    if touched:
        db.commit()


# --- Comparing (AC-2 to AC-5, AC-8, EC-1, EC-2, EC-3, EC-7) ----------------------------------------------------------


def _without(text: str, parts: list[str]) -> str:
    """The text without the lines of its exclusions (AC-3)."""
    if not parts:
        return text
    gone = {line.strip() for part in parts for line in part.split("\n") if line.strip()}
    return "\n".join(line for line in text.split("\n") if line.strip() not in gone)


def paragraphs(old: str, new: str) -> tuple[int, int, int, float]:
    """Paragraphs changed, new and gone between two texts (lines without noise), and the share of changed text in
    per cent."""
    before, after = old.split("\n") if old else [], new.split("\n") if new else []
    changed = added = removed = 0
    touched = 0
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        old_lines, new_lines = i2 - i1, j2 - j1
        if tag == "replace":
            both = min(old_lines, new_lines)
            changed += both
            added += new_lines - both
            removed += old_lines - both
        elif tag == "insert":
            added += new_lines
        else:
            removed += old_lines
        touched += max(sum(len(line) for line in before[i1:i2]), sum(len(line) for line in after[j1:j2]))
    whole = max(len(old), len(new), 1)
    return changed, added, removed, min(100.0, touched * 100.0 / whole)


def _present(text: str, words: list[str]) -> list[str]:
    folded = fold(text)
    return [word for word in words
            if re.search(r"(?<!\w)" + re.escape(fold(word)) + r"(?!\w)", folded)]


def _percent(old: float, new: float) -> int:
    return round((new - old) * 100 / old) if old else 0


class _Outcome:
    """What one check found for one watcher."""

    def __init__(self) -> None:
        self.state: str | None = None
        self.result: dict[str, Any] | None = None
        #: An event: (kind, sentence).
        self.event: tuple[str, dict[str, Any]] | None = None


def _sentence(key: str, values: dict[str, Any], area: dict[str, Any] | None) -> dict[str, Any]:
    if area and area.get("name"):
        values = {**values, "area": area["name"]}
    return {"key": key, "values": values}


def compare(row: EntryWatcher, page: fetcher.Page) -> _Outcome:
    """One watcher against a page that answered: updates what it learnt and says what it found."""
    spec = row.spec or {}
    kind = spec.get("kind")
    area = spec.get("area")
    out = _Outcome()
    if page.kind in (PDF, IMAGE):
        digest = page.digest()
        if kind != "any":
            out.result = {"key": "file_only", "values": {}}
        elif not row.base_set:
            row.base_digest, row.base_set = digest, True
            out.result = {"key": "learnt", "values": {}}
        elif digest != row.base_digest:
            row.base_digest = digest
            out.state = CHANGED
            out.event = (EVENT_CHANGE, {"key": "file_changed", "values": {}})
        else:
            out.result = {"key": "unchanged", "values": {}}
        return out
    if area:
        text = page.areas.get(area["selector"])
        if text is None:
            if row.state != MISSING:
                out.event = (AREA_MISSING, {"key": "area_missing", "values": {"area": area.get("name", "")}})
            out.state = MISSING
            out.result = {"key": "area_missing", "values": {"area": area.get("name", "")}}
            return out
    else:
        text = page.text
    exclusions = [page.areas.get(part["selector"]) or "" for part in spec.get("exclusions") or []]
    text = _without(text or "", exclusions)
    if kind == "price":
        return _compare_price(row, spec, text, area, out, page.facts)
    if kind in ("word_appears", "word_gone"):
        return _compare_words(row, spec, text, area, out)
    return _compare_text(row, spec, text, area, out)


def _compare_text(row: EntryWatcher, spec: dict[str, Any], text: str, area: Any, out: _Outcome) -> _Outcome:
    normal = noise.normalize(text)
    if not row.base_set:
        row.base_text, row.base_set = normal, True
        out.state = WATCHING if row.state in (MISSING, NO_PRICE) else None
        out.result = {"key": "learnt", "values": {}}
        return out
    changed, added, removed, share = paragraphs(row.base_text, normal)
    if row.state == MISSING:
        out.state = WATCHING
    if not (changed or added or removed):
        out.result = {"key": "unchanged", "values": {}}
        return out
    threshold = spec.get("threshold")
    if threshold and share < threshold:
        out.result = {"key": "below_threshold", "values": {"percent": round(share), "threshold": threshold}}
        return out
    row.base_text = normal
    out.state = CHANGED
    out.event = (EVENT_CHANGE, _sentence("paragraphs", {"changed": changed, "added": added, "removed": removed},
                                         area))
    return out


def _compare_price(row: EntryWatcher, spec: dict[str, Any], text: str, area: Any, out: _Outcome,
                   facts: prices.Facts | None = None) -> _Outcome:
    found = prices.main(text, area=bool(area), facts=facts)
    if found is None:
        out.state = NO_PRICE
        out.result = {"key": "no_price", "values": {"area": area.get("name", "") if area else ""}}
        return out
    row.found_price = prices.shown(found)
    when = spec.get("price_when") or "falls"
    target = spec.get("target")
    new = found.value
    old = row.base_price if row.base_set else None
    row.base_price, row.base_set = new, True
    below = when == "below" and target is not None and new < float(target)
    values = {"new": new, "currency": found.currency, "unit": found.unit}
    if old is None:
        out.state = TARGET_STATE if below else WATCHING
        out.result = {"key": "learnt_price", "values": values}
        return out
    out.state = TARGET_STATE if below else (row.state if row.state in (CHANGED,) else WATCHING)
    if new == old:
        out.result = {"key": "unchanged_price", "values": values}
        return out
    values = {**values, "old": old, "percent": _percent(old, new)}
    key = "price_down" if new < old else "price_up"
    if when == "below":
        if below and old >= float(target):
            out.event = (TARGET, _sentence("price_below", {**values, "target": target}, area))
        else:
            out.result = {"key": key, "values": values}
        return out
    if when == "falls" and new > old:
        out.result = {"key": key, "values": values}
        return out
    out.state = CHANGED
    out.event = (EVENT_CHANGE, _sentence(key, values, area))
    return out


def _compare_words(row: EntryWatcher, spec: dict[str, Any], text: str, area: Any, out: _Outcome) -> _Outcome:
    words = list(spec.get("words") or [])
    present = _present(text, words)
    appears = spec.get("kind") == "word_appears"
    if not row.base_set:
        row.base_words, row.base_set = present, True
        reached = bool(present) if appears else len(present) < len(words)
        out.state = TARGET_STATE if reached else WATCHING
        out.result = {"key": "learnt_words", "values": {"present": present}}
        return out
    before = set(row.base_words or [])
    row.base_words = present
    if appears:
        new = [word for word in present if word not in before]
        if new:
            out.state = TARGET_STATE
            out.event = (TARGET, _sentence("word_appears", {"word": new[0], "words": new}, area))
        else:
            out.state = TARGET_STATE if present else WATCHING
            out.result = {"key": "words_present" if present else "words_absent", "values": {"present": present}}
        return out
    gone = [word for word in words if word in before and word not in present]
    if gone:
        out.state = TARGET_STATE
        out.event = (TARGET, _sentence("word_gone", {"word": gone[0], "words": gone}, area))
    else:
        out.state = TARGET_STATE if len(present) < len(words) and row.state == TARGET_STATE else WATCHING
        out.result = {"key": "words_present" if present else "words_absent", "values": {"present": present}}
    return out


# --- The scheduler's duty (AC-6, AC-9, AC-10, EC-4, EC-5, EC-6, EC-9, EC-10) -----------------------------------------


def _active():
    return and_(EntryWatcher.paused_at.is_(None), EntryWatcher.next_check_at.is_not(None))


def _due_rows(db: Session, entry: Entry, now: datetime) -> list[EntryWatcher]:
    return [row for row in rows_of(db, entry.id)
            if row.paused_at is None and row.next_check_at is not None and row.next_check_at <= now]


class WatchDuty:
    """The watchers' checks: due by their beat, caught up after a restart (``next_check_at`` lies in the database),
    never two at once for an entry (the scheduler runs one fetch per entry)."""

    name = "check"

    def due(self, db: Session, now: datetime) -> list[tuple[int, datetime]]:
        found = db.execute(
            select(EntryWatcher.entry_id, EntryWatcher.next_check_at)
            .join(Entry, Entry.id == EntryWatcher.entry_id)
            .join(BookmarkList, BookmarkList.id == Entry.list_id)
            .where(_active(), EntryWatcher.next_check_at <= now, Entry.deleted_at.is_(None),
                   BookmarkList.deleted_at.is_(None), Entry.archive_state != "local", Entry.url != "")
        ).all()
        out: dict[int, datetime] = {}
        for entry_id, at in found:
            if entry_id not in out or at < out[entry_id]:
                out[entry_id] = at
        return list(out.items())

    def soon(self, db: Session, until: datetime) -> list[tuple[int, datetime]]:
        """What falls due by ``until``: a job's fetch keeps clear of it (MARK-36 EC-7)."""
        return self.due(db, until)

    def wants(self, db: Session, entry: Entry, now: datetime) -> scheduler.Want | None:
        due = []
        for row in _due_rows(db, entry, now):
            # A beat raised by the operator since (EC-6): the watcher waits for the new one.
            if not row.asked and row.last_check_at is not None \
                    and row.last_check_at + _interval(db, row) > now + timedelta(seconds=1):
                row.next_check_at = row.last_check_at + _interval(db, row)
                continue
            due.append(row)
        if not due:
            return None
        areas: list[str] = []
        for row in due:
            spec = row.spec or {}
            if spec.get("area"):
                areas.append(spec["area"]["selector"])
            areas.extend(part["selector"] for part in spec.get("exclusions") or [])
        return scheduler.Want(browser=bool(areas), areas=tuple(dict.fromkeys(areas)))

    def done(self, db: Session, entry: Entry, job: scheduler.Job) -> None:
        page = job.page
        assert page is not None
        now = utcnow()
        due = _due_rows(db, entry, job.now)
        if page.state == LOCAL and archive.count(db, entry.id) == 0:
            for row in due:
                row.next_check_at = None
            return
        # An uploaded file is never the "before" of a change (MARK-27 AC-5).
        before = archive.latest_fetched(db, entry.id)
        events: list[WatchEvent] = []
        from . import from_browser

        # MARK-32 AC-10: a page only the account's browser reaches makes no version and no event.
        only_browser = from_browser.has_browser(db, entry.id) and from_browser.unreachable(entry, page)
        for row in due:
            row.last_check_at = now
            row.asked = False
            if only_browser:
                row.state = BROWSER_ONLY
                row.last_result = {"key": "browser_only", "values": {}}
                row.last_ok = False
                row.next_check_at = now + _interval(db, row)
                continue
            if row.state == BROWSER_ONLY:
                row.state = WATCHING
            if not page.ok:
                if page.status in fetcher.BLOCKED_CODES:
                    row.blocks += 1
                    row.blocked_status = page.status
                    row.state = BLOCKED
                    row.last_result = {"key": "blocked", "values": {"status": page.status, "tries": row.blocks,
                                                                    "daily": row.blocks >= BLOCKS_DAILY}}
                else:
                    row.last_result = {"key": "failed", "values": {"error": page.error or "no_answer"}}
                row.last_ok = False
                row.next_check_at = now + _interval(db, row)
                continue
            if row.blocks or row.state == BLOCKED:
                row.blocks = 0
                row.blocked_status = None
                row.state = WATCHING
            outcome = compare(row, page)
            row.last_ok = True
            if outcome.state is not None:
                row.state = outcome.state
            if outcome.event is not None:
                kind, sentence = outcome.event
                row.last_result = sentence
                events.append(self._event(db, entry, row, kind, sentence, before, now))
            else:
                row.last_result = outcome.result
            if row.found_price and (row.spec or {}).get("kind") == "price":
                entry.price = row.found_price.get("value")
                entry.price_text = str(row.found_price.get("text") or "")[:64]
            row.next_check_at = now + _interval(db, row)
        if events:
            db.flush()
            ids = [event.id for event in events]
            for event in events:
                if event.kind != AREA_MISSING:
                    job.want_version(CHANGE, event.watcher_id, event.sentence)
                for hook in ON_EVENT:
                    hook(db, event)
            job.after.append(lambda session, _entry, done_job: _versions_of(session, ids, done_job))

    def _event(self, db: Session, entry: Entry, row: EntryWatcher, kind: str, sentence: dict[str, Any],
               before: Any, now: datetime) -> WatchEvent:
        notify = row.last_notified_at is None or now - row.last_notified_at >= NOTIFY_GAP
        if notify:
            row.last_notified_at = now
        row.last_event_at = now
        row.last_sentence = sentence
        if kind != AREA_MISSING:
            entry.last_sentence = sentence
            entry.last_change_at = now
        event = WatchEvent(entry_id=entry.id, watcher_id=row.id, kind=kind, sentence=sentence,
                           version_before=before.id if before else None, notify=notify, created_at=now)
        db.add(event)
        logger.info("Watcher found something entry=%s watcher=%s kind=%s", entry.id, row.id, kind)
        return event

    def next_at(self, db: Session) -> datetime | None:
        return db.scalar(select(EntryWatcher.next_check_at).join(Entry, Entry.id == EntryWatcher.entry_id)
                         .where(_active(), Entry.deleted_at.is_(None))
                         .order_by(EntryWatcher.next_check_at).limit(1))


def _versions_of(db: Session, ids: list[int], job: scheduler.Job) -> None:
    if job.made is None:
        return
    for event in db.scalars(select(WatchEvent).where(WatchEvent.id.in_(ids))):
        if event.kind != AREA_MISSING:
            event.version_after = job.made.id


scheduler.DUTIES.append(WatchDuty())


entries.ROW_EXTRA.append(_row_extra)
entries.ON_OPEN.append(seen)


def events_of(db: Session, entry_id: int, limit: int = 50) -> list[dict[str, Any]]:
    """The events of an entry, newest first (for MARK-7's history)."""
    found = db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry_id)
                       .order_by(WatchEvent.created_at.desc(), WatchEvent.id.desc()).limit(limit))
    return [{"id": event.id, "watcher_id": event.watcher_id, "kind": event.kind, "sentence": event.sentence,
             "version_before": event.version_before, "version_after": event.version_after, "notify": event.notify,
             "created_at": event.created_at.isoformat()} for event in found]


# --- Entries saved before MARK-5 -------------------------------------------------------------------------------------


def _rows_for_entries_following_defaults(connection: Any) -> None:
    """Entries that followed their list's defaults get them as rows once (the defaults were read live before)."""
    found = connection.execute(text(
        "SELECT e.id, l.watch_defaults FROM entries e JOIN lists l ON l.id = e.list_id "
        "WHERE e.follows_default = 1")).all()
    now = utcnow().astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
    for entry_id, defaults in found:
        specs = json.loads(defaults) if isinstance(defaults, str) else (defaults or [])
        connection.execute(text("DELETE FROM entry_watchers WHERE entry_id = :id"), {"id": entry_id})
        for position, spec in enumerate(specs):
            connection.execute(text(
                "INSERT INTO entry_watchers (entry_id, position, spec, state, next_check_at, created_at) "
                "VALUES (:id, :position, :spec, 'watching', :now, :now)"),
                {"id": entry_id, "position": position, "spec": json.dumps(spec), "now": now})


MIGRATIONS["entry_watchers.state"] = _rows_for_entries_following_defaults
