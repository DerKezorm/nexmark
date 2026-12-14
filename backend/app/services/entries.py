"""Entries (MARK-3): saving a link into a list, changing it field by field, moving, copying, the trash of 30 days, and
the list of entries with filters, sorting, search and pages.

**Access** follows the list (``lists.reach``): reading needs any level, saving, changing and deleting "Bearbeiten" or
the owner, moving out of a list only the owner of that list (AC-3); copying into an own list needs only "Lesen" on the
source (AC-14). An entry in the trash answers ``entry_gone`` (EC-12); one in a list the account cannot see is
``not_found``.

**Per field** (EC-14): a change carries only the fields it changes, and each is written as it comes; so the last
change wins per field and fields nobody touched stay.

**Where the features dock on:**

- ``CHANGED``: the entries of an account with changes it has not seen ("Neu geändert", filter "Geändert"; MARK-7),
  as a select of entry ids.
- ``ON_COPY``: a copy was made (MARK-4 carries the newest version over as the start of the copy's archive).
- ``BEFORE_PURGE``: entries that go for good (MARK-4: their archive).
- ``ROW_EXTRA``: more fields per entry in lists and details (MARK-5 watcher state, MARK-11 votes ...).
- ``EXTRA_FILTERS``: more filters of the list of entries, with their numbers (MARK-11 "Noch nicht bewertet").
- ``ON_OPEN``: somebody opened an entry's page, ``GET /api/entries/{id}?opened=true`` (MARK-5: "Neu geändert" seen,
  MARK-6: "Wieder erreichbar" seen; MARK-7 keeps that per person).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import Select, and_, delete, exists, false, func, or_, select
from sqlalchemy.orm import Session, object_session

from ..db import SessionLocal, sort_key
from ..errors import error
from ..models import Account, utcnow
from ..models_entries import (
    FAILED,
    LOCAL,
    NOTE_MAX,
    OK,
    PENDING,
    TAG_MAX,
    TAGS_MOST,
    TITLE_MAX,
    TRASH_DAYS,
    Entry,
    EntryTag,
    EntryWatcher,
    Tag,
)
from ..models_lists import EDIT, OWNER, READ, BookmarkList
from . import account_cleanup, cleanup, lists, netguard, page_meta, urls, watch_spec
from .folding import fold, like_pattern, searchable, squeeze
from .symbols import SYMBOLS

logger = logging.getLogger("nexmark.entries")

CHANGED: list[Callable[[Session, int], Select]] = []
ON_COPY: list[Callable[[Session, Entry, Entry], None]] = []
BEFORE_PURGE: list[Callable[[Session, list[int]], None]] = []
ROW_EXTRA: list[Callable[[Session, int, list[Entry]], dict[int, dict[str, Any]]]] = []
ON_OPEN: list[Callable[[Session, Entry, int], None]] = []
#: More filters by name, each a clause for the account (MARK-11 "unvoted": "Noch nicht bewertet").
EXTRA_FILTERS: dict[str, Callable[[Session, int], Any]] = {}
#: What "Meiste Stimmen" sorts by; MARK-11 leaves out the hidden votes of a list nobody else has (EC-13).
VOTES_ORDER: list[Callable[[], Any]] = []

FILTERS = ("all", "changed", "watched", "dead")
SORTS = ("newest", "changed", "title", "price", "votes", "custom")
PAGE_MOST = 200
PAGE_DEFAULT = 50
#: Waits between tries to fetch a page that did not answer (EC-4); then once a day.
RETRY_DELAYS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6))
RETRY_LATER = timedelta(days=1)


# --- Fetching ------------------------------------------------------------------------------------------------------

#: The slim fetch (MARK-4 may put the full one here).
FETCH: list[Callable[..., page_meta.Meta]] = [page_meta.fetch]

_PREVIEW_SECONDS = 600.0
_previews: dict[tuple[int, str], tuple[float, page_meta.Meta]] = {}
_previews_lock = threading.Lock()


def _remember_preview(account_id: int, url_key: str, meta: page_meta.Meta) -> None:
    now = time.monotonic()
    with _previews_lock:
        for name in [name for name, (at, _) in _previews.items() if now - at > _PREVIEW_SECONDS]:
            _previews.pop(name, None)
        _previews[(account_id, url_key)] = (now, meta)


def _preview_of(account_id: int, url_key: str) -> page_meta.Meta | None:
    with _previews_lock:
        found = _previews.get((account_id, url_key))
    return found[1] if found and time.monotonic() - found[0] <= _PREVIEW_SECONDS else None


def forget() -> None:
    """The tests."""
    with _previews_lock:
        _previews.clear()


def _apply(entry: Entry, meta: page_meta.Meta) -> None:
    now = utcnow()
    entry.fetch_state = meta.state
    if meta.state == OK:
        entry.page_title = meta.title
        entry.description = meta.description
        entry.image_url = meta.image_url
        entry.fetched_at = now
        entry.fetch_tries = 0
        entry.next_fetch_at = None
    elif meta.state == LOCAL:
        entry.next_fetch_at = None
        drop_watchers(entry)
    else:
        delay = RETRY_DELAYS[entry.fetch_tries] if entry.fetch_tries < len(RETRY_DELAYS) else RETRY_LATER
        entry.fetch_tries += 1
        entry.next_fetch_at = now + delay
    _index(entry, _tag_names_of(entry))


def reindex(entry: Entry) -> None:
    """The search text again, after a field changed from outside (MARK-4 fills the title from its fetch)."""
    _index(entry, _tag_names_of(entry))


def fetch_now(entry_id: int) -> None:
    """Fetches title, description and picture of one entry (after saving, and from the job). No session stays open
    while the page is asked."""
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        if entry is None or entry.deleted_at is not None:
            return
        url, allow_home = entry.url, netguard.home_allowed(db)
    meta = FETCH[0](url, allow_home=allow_home)
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        if entry is None or entry.url != url:
            return
        _apply(entry, meta)
        db.commit()


def _fetch_job() -> None:
    """Entries whose page did not answer yet get their title and picture as soon as it does (EC-4); with the home
    network allowed since, the bookmarks of the home network too."""
    with SessionLocal() as db:
        due = or_(and_(Entry.fetch_state.in_((PENDING, FAILED)),
                       or_(Entry.next_fetch_at.is_(None), Entry.next_fetch_at <= utcnow())))
        if netguard.home_allowed(db):
            due = or_(due, Entry.fetch_state == LOCAL)
        ids = list(db.scalars(select(Entry.id).where(due, Entry.deleted_at.is_(None))
                              .order_by(Entry.next_fetch_at).limit(20)))
    for entry_id in ids:
        try:
            fetch_now(entry_id)
        except Exception:
            logger.exception("Fetching an entry failed id=%s", entry_id)


cleanup.register("entries-fetch", _fetch_job, every=300)


# --- Tags ----------------------------------------------------------------------------------------------------------


def clean_tags(raw: Any) -> list[str]:
    """The tags as given, blanks at the ends gone, empty ones dropped, each once regardless of case (AC-15)."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise error("invalid_input", "The input is not valid.", 422, fields=["tags"])
    found: dict[str, str] = {}
    for item in raw:
        name = " ".join(str(item).split()) if isinstance(item, str | int | float) else ""
        if not name:
            continue
        if len(name) > TAG_MAX:
            raise error("tag_too_long", "A tag is too long.", 422, fields=["tags"], most=TAG_MAX)
        found.setdefault(fold(name), name)
    if len(found) > TAGS_MOST:
        raise error("too_many_tags", f"An entry has at most {TAGS_MOST} tags.", 422, fields=["tags"], most=TAGS_MOST)
    return list(found.values())


def _tag(db: Session, name: str) -> Tag:
    """The tag of this spelling (the first one written stays, AC-15)."""
    key = fold(name)
    found = db.scalar(select(Tag).where(Tag.fold == key))
    if found is None:
        found = Tag(fold=key, name=name)
        db.add(found)
        db.flush()
    return found


def _set_tags(db: Session, entry: Entry, names: list[str]) -> None:
    db.execute(delete(EntryTag).where(EntryTag.entry_id == entry.id))
    for position, name in enumerate(names):
        db.add(EntryTag(entry_id=entry.id, tag_id=_tag(db, name).id, position=position))
    db.flush()


def _tags_of(db: Session, ids: list[int]) -> dict[int, list[str]]:
    if not ids:
        return {}
    rows = db.execute(select(EntryTag.entry_id, Tag.name).join(Tag, Tag.id == EntryTag.tag_id)
                      .where(EntryTag.entry_id.in_(ids)).order_by(EntryTag.position, Tag.id)).all()
    found: dict[int, list[str]] = {entry_id: [] for entry_id in ids}
    for entry_id, name in rows:
        found[entry_id].append(name)
    return found


def _tag_names_of(entry: Entry) -> list[str]:
    db = Session.object_session(entry)
    return _tags_of(db, [entry.id]).get(entry.id, []) if db is not None and entry.id is not None else []


def tag_names(entry: Entry) -> list[str]:
    return _tag_names_of(entry)


def set_tags_of(db: Session, entry: Entry, names: list[str]) -> None:
    """Exactly these tags, written and found by the search; no commit (MARK-19, MARK-20)."""
    _set_tags(db, entry, names)
    _index(entry, names)


def suggest_tags(db: Session, account_id: int, query: str = "", most: int = 20) -> list[str]:
    """The tags on entries the account may see, those starting with the typed text first (AC-10)."""
    ids = lists.visible_ids(db, account_id)
    if not ids:
        return []
    rows = (select(Tag.name, Tag.fold).join(EntryTag, EntryTag.tag_id == Tag.id)
            .join(Entry, Entry.id == EntryTag.entry_id)
            .where(Entry.list_id.in_(ids), Entry.deleted_at.is_(None)).distinct())
    typed = fold(query.strip())
    if typed:
        rows = rows.where(Tag.fold.like(like_pattern(query), escape="\\"))
    found = db.execute(rows).all()
    found.sort(key=lambda row: (not row[1].startswith(typed), sort_key(row[0])))
    return [name for name, _ in found[:most]]


# --- What an entry shows -------------------------------------------------------------------------------------------


def shown_title(entry: Entry) -> str:
    return entry.own_title or entry.page_title or entry.url


def _index(entry: Entry, tags: list[str]) -> None:
    title = shown_title(entry)
    named = entry.url or entry.host  # MARK-27: the file's name of an entry without an address
    entry.search_text = searchable(squeeze(" ".join([title, entry.page_title, named, entry.note, *tags])))
    entry.title_sort = sort_key(title)


def _specs(db: Session, entry: Entry) -> list[dict[str, Any]]:
    """The entry's watchers; one that follows its list's defaults has them as rows too (MARK-5 AC-7, AC-14)."""
    own = db.scalars(select(EntryWatcher.spec).where(EntryWatcher.entry_id == entry.id)
                     .order_by(EntryWatcher.position, EntryWatcher.id)).all()
    return watch_spec.shown(db, list(own))


def _changed_ids(db: Session, account_id: int) -> Select | None:
    if not CHANGED:
        return None
    selects = [hook(db, account_id) for hook in CHANGED]
    return selects[0] if len(selects) == 1 else selects[0].union(*selects[1:])


def _list_brief(row: BookmarkList) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "inbox": row.inbox, "color": row.color, "symbol": row.symbol}


def rows(db: Session, account_id: int, found: list[Entry]) -> list[dict[str, Any]]:
    """The entries as the list shows them (AC-5)."""
    if not found:
        return []
    ids = [entry.id for entry in found]
    tags = _tags_of(db, ids)
    list_rows = {row.id: row for row in db.scalars(select(BookmarkList).where(
        BookmarkList.id.in_({entry.list_id for entry in found})))}
    people = {row.id: row for row in db.scalars(select(Account).where(
        Account.id.in_({entry.added_by for entry in found if entry.added_by is not None})))}
    levels = {list_id: lists.level_of(db, row, account_id) for list_id, row in list_rows.items()}
    changed_select = _changed_ids(db, account_id)
    changed = set(db.scalars(select(Entry.id).where(Entry.id.in_(ids), Entry.id.in_(changed_select)))) \
        if changed_select is not None else set()
    extra: dict[int, dict[str, Any]] = {}
    for hook in ROW_EXTRA:
        for entry_id, values in hook(db, account_id, found).items():
            extra.setdefault(entry_id, {}).update(values)
    out = []
    for entry in found:
        list_row = list_rows[entry.list_id]
        out.append({
            "id": entry.id,
            "list": _list_brief(list_row),
            "level": levels.get(entry.list_id),
            "url": entry.url,
            # MARK-27 AC-8: an entry without an address shows the name of its file instead of the website.
            "host": urls.host_of(entry.url) if entry.url else entry.host,
            "title": shown_title(entry),
            "own_title": entry.own_title,
            "page_title": entry.page_title,
            "description": entry.description,
            "image_url": entry.image_url,
            "note": entry.note,
            "tags": tags.get(entry.id, []),
            # MARK-35: the entry's mark, "" for none.
            "color": entry.color,
            "symbol": entry.symbol,
            "fetch_state": entry.fetch_state,
            "added_by": lists.person(people.get(entry.added_by)) if entry.added_by else None,
            "created_at": entry.created_at.isoformat(),
            "updated_at": entry.updated_at.isoformat(),
            "follows_default": entry.follows_default,
            "watchers": _specs(db, entry),
            "price": entry.price,
            "price_text": entry.price_text,
            "votes": entry.votes,
            "dead": entry.dead,
            # MARK-32 AC-9: "Nur aus dem Browser erreichbar".
            "browser_only": entry.browser_only,
            "last_change": entry.last_change,
            "last_change_at": entry.last_change_at.isoformat() if entry.last_change_at else None,
            "changed": entry.id in changed,
            **extra.get(entry.id, {}),
        })
    return out


def also_in(db: Session, entry: Entry, account_id: int) -> list[dict[str, Any]]:
    """Other entries of the same address in lists the account sees (AC-11; only lists it sees, MARK-10)."""
    ids = [list_id for list_id in lists.visible_ids(db, account_id) if list_id != entry.list_id]
    if not ids or not entry.url_key:
        return []
    found = db.execute(select(Entry.id, BookmarkList).join(BookmarkList, BookmarkList.id == Entry.list_id)
                       .where(Entry.url_key == entry.url_key, Entry.list_id.in_(ids), Entry.deleted_at.is_(None))
                       .order_by(Entry.id)).all()
    return [{"entry_id": entry_id, "list": _list_brief(row)} for entry_id, row in found]


def detail(db: Session, entry: Entry, account_id: int) -> dict[str, Any]:
    """One entry with everything its page shows (AC-13)."""
    row = rows(db, account_id, [entry])[0]
    list_row = db.get(BookmarkList, entry.list_id)
    row["also_in"] = also_in(db, entry, account_id)
    row["list_watch_defaults"] = watch_spec.shown(db, list_row.watch_defaults if list_row else [])
    return row


# --- Access --------------------------------------------------------------------------------------------------------


def reach(db: Session, entry_id: int, account_id: int, need: str = READ) -> tuple[Entry, BookmarkList, str]:
    entry = db.get(Entry, entry_id)
    if entry is None:
        raise error("not_found", "Not found.", 404)
    list_row = db.get(BookmarkList, entry.list_id)
    if list_row is None or lists.level_of(db, list_row, account_id) is None:
        raise error("not_found", "Not found.", 404)
    if entry.deleted_at is not None:
        raise error("entry_gone", "This entry is no longer there.", 404)
    list_row, level = lists.reach(db, entry.list_id, account_id, need)
    return entry, list_row, level


def _editable_list(db: Session, list_id: int | None, account_id: int) -> BookmarkList:
    if list_id is None:
        return lists.ensure_inbox(db, account_id)
    row, _level = lists.reach(db, list_id, account_id, EDIT)
    return row


def duplicate_in(db: Session, list_id: int, url_key: str) -> Entry | None:
    if not url_key:
        return None  # MARK-27 EC-6: an entry without an address has no doubles
    return db.scalar(select(Entry).where(Entry.list_id == list_id, Entry.url_key == url_key,
                                         Entry.deleted_at.is_(None)).order_by(Entry.id).limit(1))


def _duplicate_values(db: Session, found: Entry, list_row: BookmarkList) -> dict[str, Any]:
    added = db.get(Account, found.added_by) if found.added_by else None
    return {"id": found.id, "title": shown_title(found), "list_id": list_row.id, "list_name": list_row.name,
            "list_inbox": list_row.inbox, "added_by": lists.person(added), "created_at": found.created_at.isoformat()}


def _duplicate_error(db: Session, found: Entry, list_row: BookmarkList) -> Exception:
    """EC-2: the page is already in this list; the answer names the entry so the dialog can open it."""
    return error("duplicate", "This page is already in the list.", 409, entry=_duplicate_values(db, found, list_row))


# --- Preview, saving -----------------------------------------------------------------------------------------------


def preview(db: Session, account_id: int, raw_url: Any, list_id: int | None) -> dict[str, Any]:
    """What the dialog shows for an address: whether it is one, the page's title and picture or that it does not
    answer, and whether it is already in the chosen list (AC-1, EC-1, EC-2, EC-4)."""
    url = urls.clean(raw_url)
    key = urls.key(url)
    duplicate = None
    if list_id is not None:
        list_row, _level = lists.reach(db, list_id, account_id)
        found = duplicate_in(db, list_row.id, key)
        if found is not None:
            duplicate = _duplicate_values(db, found, list_row)
    meta = _preview_of(account_id, key)
    if meta is None:
        meta = FETCH[0](url, allow_home=netguard.home_allowed(db))
        _remember_preview(account_id, key, meta)
    return {"url": url, "host": urls.host_of(url), "state": meta.state, "title": meta.title,
            "description": meta.description, "image_url": meta.image_url, "duplicate": duplicate,
            "price": meta.price}


def create(db: Session, account_id: int, *, url: Any, list_id: int | None, title: Any = None, note: Any = "",
           tags: Any = None, watchers: Any = None, color: Any = "", symbol: Any = "") -> tuple[Entry, bool]:
    """A new entry; without a list into the inbox (MARK-2 AC-13). ``watchers`` None follows the list's defaults.
    Answers the entry and whether its page still has to be fetched."""
    clean_url = urls.clean(url)
    key = urls.key(clean_url)
    list_row = _editable_list(db, list_id, account_id)
    found = duplicate_in(db, list_row.id, key)
    if found is not None:
        raise _duplicate_error(db, found, list_row)
    names = clean_tags(tags)
    own = None if watchers is None else _clean_watchers(db, watchers)
    entry = Entry(list_id=list_row.id, url=clean_url, url_key=key, host=urls.host_of(clean_url),
                  own_title=_clean_title(title), note=_clean_note(note), added_by=account_id,
                  color=clean_color(color), symbol=clean_symbol(symbol),
                  note_by=account_id if str(note or "").strip() else None,
                  follows_default=own is None, fetch_state=PENDING)
    meta = _preview_of(account_id, key)
    db.add(entry)
    db.flush()
    _set_tags(db, entry, names)
    _set_watchers(db, entry, own if own is not None else list(list_row.watch_defaults or []))
    if meta is not None:
        _apply(entry, meta)
    else:
        _index(entry, names)
    # The first version (MARK-4 AC-1); a home-network address stays a bookmark (MARK-4 AC-12).
    if entry.fetch_state == LOCAL:
        entry.archive_state = "local"
    else:
        entry.archive_due_at = utcnow()
    db.commit()
    logger.info("Entry saved id=%s list=%s", entry.id, list_row.id)
    return entry, meta is None


def clean_color(raw: Any) -> str:
    """MARK-35 EC-2: an entry's colour as a list's (a key of the palette, ``#rrggbb``, "" for none), else 422."""
    return lists.clean_color(raw)


def clean_symbol(raw: Any) -> str:
    """MARK-35 EC-2: a symbol of the catalogue or "" for none ("Ohne Symbol"), else 422."""
    return "" if raw == "" else lists.clean_symbol(raw)


def taken_color(raw: Any) -> str:
    """MARK-35 EC-3: a colour from a file (an import): as stored when it is one, else none."""
    color = lists.color_or_none(raw)
    return "" if color is None else color


def taken_symbol(raw: Any) -> str:
    """MARK-35 EC-3: a symbol from a file: as given when the catalogue holds it, else none."""
    return raw if isinstance(raw, str) and raw in SYMBOLS else ""


def _clean_title(raw: Any) -> str | None:
    if raw is None:
        return None
    text = " ".join(str(raw).split())
    if len(text) > TITLE_MAX:
        raise error("title_too_long", "The title is too long.", 422, fields=["title"], most=TITLE_MAX)
    return text or None


def _clean_note(raw: Any) -> str:
    text = str(raw or "").strip()
    if len(text) > NOTE_MAX:
        raise error("note_too_long", "The note is too long.", 422, fields=["note"], most=NOTE_MAX)
    return text


def _clean_watchers(db: Session, raw: Any) -> list[dict[str, Any]]:
    try:
        return watch_spec.clean_all(db, raw)
    except watch_spec.SpecError as problem:
        raise error("invalid_watcher", "A watcher is not valid.", 422, fields=["watchers"],
                    field=problem.field) from None


def _set_watchers(db: Session, entry: Entry, specs: list[dict[str, Any]]) -> None:
    """The entry's watchers as given; a watcher that stays the same at its place keeps what it found (MARK-5). A new
    one looks at the page at its next round (its first look only learns the page)."""
    old = list(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry.id)
                          .order_by(EntryWatcher.position, EntryWatcher.id)))
    if entry.fetch_state == LOCAL or entry.archive_state == "local" or not entry.url:
        specs = []  # a home-network bookmark (MARK-4 AC-12) and an entry without address (MARK-27 AC-7) have none
    now = utcnow()
    for position, spec in enumerate(specs):
        if position < len(old) and old[position].spec == spec:
            continue
        if position < len(old):
            db.delete(old[position])
        db.add(EntryWatcher(entry_id=entry.id, position=position, spec=spec, next_check_at=now, created_at=now))
    for row in old[len(specs):]:
        db.delete(row)
    db.flush()


def drop_watchers(entry: Entry) -> None:
    """A home-network bookmark has no watcher, not even from the list's defaults (MARK-4 AC-12)."""
    db = object_session(entry)
    if db is None or entry.id is None:
        return
    db.execute(delete(EntryWatcher).where(EntryWatcher.entry_id == entry.id))


def follow_defaults(db: Session, entry: Entry, list_row: BookmarkList | None = None) -> None:
    """The entry follows its list's defaults ("Vorgabe") and has their watchers (MARK-5 AC-7, AC-18)."""
    list_row = list_row or db.get(BookmarkList, entry.list_id)
    entry.follows_default = True
    _set_watchers(db, entry, list(list_row.watch_defaults or []) if list_row else [])


def _apply_defaults(db: Session, list_row: BookmarkList) -> None:
    """The list's new defaults for every entry that follows them (MARK-5 AC-14, "auf bestehende anwenden")."""
    for entry in db.scalars(select(Entry).where(Entry.list_id == list_row.id, Entry.follows_default.is_(True))):
        _set_watchers(db, entry, list(list_row.watch_defaults or []))


lists.ON_DEFAULTS.append(_apply_defaults)


# --- Changing ------------------------------------------------------------------------------------------------------


#: MARK-35: the fields of an entry's mark; a change of only these is no change of the entry's content.
LOOK = frozenset({"color", "symbol"})


def change(db: Session, entry: Entry, changes: dict[str, Any], by: int | None = None) -> None:
    """Writes the fields given and only those (EC-14): ``title`` (empty: the page's again), ``note``, ``tags``,
    ``watchers`` (null: the list's defaults), ``color`` and ``symbol`` (MARK-35; a mark, no change of the page: nothing
    counts as "Neu geändert", AC-12). ``by``: the account that changes it (the note's writer, MARK-9).
    Every field is checked before any is written (MARK-35 EC-2: a wrong colour changes nothing)."""
    names = None
    color = clean_color(changes["color"]) if "color" in changes else None
    symbol = clean_symbol(changes["symbol"]) if "symbol" in changes else None
    if color is not None:
        entry.color = color
    if symbol is not None:
        entry.symbol = symbol
    if "title" in changes:
        entry.own_title = _clean_title(changes["title"])
    if "note" in changes:
        note = _clean_note(changes["note"])
        if note != entry.note:
            entry.note_by = by if note else None
        entry.note = note
    if "tags" in changes:
        names = clean_tags(changes["tags"])
        _set_tags(db, entry, names)
    if "watchers" in changes:
        if changes["watchers"] is None:
            follow_defaults(db, entry)
        else:
            entry.follows_default = False
            _set_watchers(db, entry, _clean_watchers(db, changes["watchers"]))
    if any(name not in LOOK for name in changes):
        # Colour and symbol alone leave ``updated_at`` (MARK-35 EC-4, review B1): a page open elsewhere that sends its
        # change with the ``updated_at`` it knew (``seen``) is not refused for someone else's mark.
        entry.updated_at = utcnow()
    _index(entry, names if names is not None else _tag_names_of(entry))
    db.commit()


def move(db: Session, entry: Entry, source: BookmarkList, target_id: int, account_id: int) -> None:
    """Into another list the account may edit, with archive and own watchers; an entry with the default follows the
    new list's (AC-3). Only out of an own list (D1: from other people's lists one copies)."""
    if source.owner_id != account_id:
        raise error("owner_only", "Only the owner of the list may do this.", 403)
    target, _level = lists.reach(db, target_id, account_id, EDIT)
    if target.id == source.id:
        return
    found = duplicate_in(db, target.id, entry.url_key)
    if found is not None:
        raise _duplicate_error(db, found, target)
    entry.list_id = target.id
    entry.updated_at = utcnow()
    if entry.follows_default:
        follow_defaults(db, entry, target)
    db.commit()
    logger.info("Entry moved id=%s to=%s", entry.id, target.id)


def copy(db: Session, entry: Entry, target_id: int, account_id: int, *, own_only: bool = True) -> Entry:
    """A separate entry in an own list of the account, with title, note and tags; no votes, comments or watchers,
    the target's defaults count (AC-14). Allowed with "Lesen" on the source. ``own_only`` False: any list the account
    may edit (the browser extension's "Gespeichert in", MARK-13, which saves into shared lists as well)."""
    target, level = lists.reach(db, target_id, account_id, EDIT)
    if own_only and level != OWNER:
        raise error("not_own_list", "A copy goes into one of your own lists.", 403)
    found = duplicate_in(db, target.id, entry.url_key)
    if found is not None:
        raise _duplicate_error(db, found, target)
    names = _tag_names_of(entry)
    made = Entry(list_id=target.id, url=entry.url, url_key=entry.url_key, host=entry.host,
                 page_title=entry.page_title, description=entry.description, image_url=entry.image_url,
                 own_title=entry.own_title, note=entry.note, note_by=entry.note_by, fetch_state=entry.fetch_state,
                 color=entry.color, symbol=entry.symbol,
                 fetch_tries=entry.fetch_tries, next_fetch_at=entry.next_fetch_at, fetched_at=entry.fetched_at,
                 added_by=account_id, follows_default=True)
    db.add(made)
    db.flush()
    _set_tags(db, made, names)
    _index(made, names)
    _set_watchers(db, made, list(target.watch_defaults or []))
    for hook in ON_COPY:
        hook(db, entry, made)
    db.commit()
    logger.info("Entry copied id=%s to=%s as=%s", entry.id, target.id, made.id)
    return made


# --- The trash -----------------------------------------------------------------------------------------------------


def trash(db: Session, entry: Entry, by: int) -> None:
    entry.deleted_at = utcnow()
    entry.deleted_by = by
    entry.deleted_via = None
    db.commit()
    logger.info("Entry into the trash id=%s", entry.id)


def _restorable_lists(db: Session, account_id: int) -> list[int]:
    return lists.visible_ids(db, account_id, editable=True)


def trash_listing(db: Session, account_id: int) -> list[dict[str, Any]]:
    """Deleted entries of the lists where the account is owner or "Bearbeiten", whoever deleted them (AC-4)."""
    ids = _restorable_lists(db, account_id)
    if not ids:
        return []
    found = list(db.scalars(select(Entry).where(Entry.list_id.in_(ids), Entry.deleted_at.is_not(None))
                            .order_by(Entry.deleted_at.desc(), Entry.id.desc()).limit(500)))
    shown = rows(db, account_id, found)
    people = {row.id: row for row in db.scalars(select(Account).where(
        Account.id.in_({entry.deleted_by for entry in found if entry.deleted_by is not None})))}
    for row, entry in zip(shown, found, strict=True):
        row["deleted_at"] = entry.deleted_at.isoformat() if entry.deleted_at else None
        row["until"] = (entry.deleted_at + timedelta(days=TRASH_DAYS)).isoformat() if entry.deleted_at else None
        row["deleted_by"] = lists.person(people.get(entry.deleted_by)) if entry.deleted_by else None
    return shown


def restore(db: Session, entry_id: int, account_id: int) -> Entry:
    entry = db.get(Entry, entry_id)
    if entry is None or entry.deleted_at is None or entry.list_id not in _restorable_lists(db, account_id):
        raise error("not_found", "Not found.", 404)
    found = duplicate_in(db, entry.list_id, entry.url_key)
    if found is not None:
        raise _duplicate_error(db, found, db.get(BookmarkList, entry.list_id))  # type: ignore[arg-type]
    entry.deleted_at = None
    entry.deleted_by = None
    entry.deleted_via = None
    entry.updated_at = utcnow()
    db.commit()
    logger.info("Entry back from the trash id=%s", entry.id)
    return entry


def purge_due(db: Session) -> int:
    moment = utcnow() - timedelta(days=TRASH_DAYS)
    ids = list(db.scalars(select(Entry.id).where(Entry.deleted_at.is_not(None), Entry.deleted_at <= moment)))
    if ids:
        for hook in BEFORE_PURGE:
            hook(db, ids)
        db.execute(delete(Entry).where(Entry.id.in_(ids)))
    # Tags no entry carries any more.
    db.execute(delete(Tag).where(~exists().where(EntryTag.tag_id == Tag.id)))
    db.commit()
    if ids:
        logger.info("Entries gone for good count=%d", len(ids))
    return len(ids)


def _purge_job() -> None:
    with SessionLocal() as db:
        purge_due(db)


cleanup.register("entries-trash", _purge_job, every=3600)


def _purge_with_lists(db: Session, list_ids: list[int]) -> None:
    """A list goes for good: its entries' archives first (the rows go with the list)."""
    ids = list(db.scalars(select(Entry.id).where(Entry.list_id.in_(list_ids))))
    if ids:
        for hook in BEFORE_PURGE:
            hook(db, ids)


lists.BEFORE_PURGE.append(_purge_with_lists)


# --- The list of entries -------------------------------------------------------------------------------------------


def _watched():
    return exists().where(EntryWatcher.entry_id == Entry.id)


def listing(db: Session, account_id: int, *, list_id: int | None, shown: str = "all", order: str = "newest",
            query: str = "", tag: str = "", offset: int = 0, limit: int = PAGE_DEFAULT,
            ascending: bool | None = None) -> dict[str, Any]:
    """One page of the entries of a list (or of all lists the account sees, AC-11), with the numbers of the filters
    (AC-7), sorted (AC-8), searched (AC-9) and by tag."""
    base, clauses = _listing_base(db, account_id, list_id=list_id, shown=shown, order=order, query=query, tag=tag)
    limit = max(1, min(limit, PAGE_MOST))
    offset = max(0, offset)

    def count(clause: Any) -> int:
        statement = base if clause is None else base.where(clause)
        return int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)

    counts = {name: count(clause) for name, clause in clauses.items()}
    statement = _ordered(base if clauses[shown] is None else base.where(clauses[shown]), order, ascending)
    found = list(db.scalars(statement.offset(offset).limit(limit + 1)))
    more = len(found) > limit
    return {"items": rows(db, account_id, found[:limit]), "counts": counts,
            "next": str(offset + limit) if more else None}


def listing_ids(db: Session, account_id: int, *, list_id: int | None, shown: str = "all", order: str = "newest",
                query: str = "", tag: str = "", ascending: bool | None = None, most: int = 1000) -> dict[str, Any]:
    """Every entry of the same view as ``listing``, in its order, at most ``most`` (MARK-19 AC-3, B401)."""
    base, clauses = _listing_base(db, account_id, list_id=list_id, shown=shown, order=order, query=query, tag=tag)
    statement = _ordered(base if clauses[shown] is None else base.where(clauses[shown]), order, ascending)
    found = list(db.scalars(statement.with_only_columns(Entry.id).limit(most + 1)))
    return {"ids": found[:most], "more": len(found) > most}


def _listing_base(db: Session, account_id: int, *, list_id: int | None, shown: str, order: str, query: str,
                  tag: str) -> tuple[Select, dict[str, Any]]:
    if (shown not in FILTERS and shown not in EXTRA_FILTERS) or order not in SORTS \
            or (order == "custom" and list_id is None):
        raise error("invalid_input", "The input is not valid.", 422, fields=["filter", "sort"])
    from . import search

    if list_id is not None:
        list_row, _level = lists.reach(db, list_id, account_id)
        # With "liste:" the lists below the open one count too (MARK-29 AC-10).
        ids = search.list_scope(db, account_id, list_row, query) if query.strip() else [list_row.id]
    else:
        ids = lists.visible_ids(db, account_id)
    base = select(Entry).join(BookmarkList, BookmarkList.id == Entry.list_id) \
        .where(Entry.list_id.in_(ids), Entry.deleted_at.is_(None))
    if query.strip():
        # The same search as MARK-9's (B136), with its operators (MARK-29): title, address, note, tags, comments and
        # the page text.
        base = base.where(search.matching(db, account_id, ids, query))
    if tag.strip():
        tagged = select(EntryTag.entry_id).join(Tag, Tag.id == EntryTag.tag_id).where(Tag.fold == fold(tag.strip()))
        base = base.where(Entry.id.in_(tagged))
    changed_select = _changed_ids(db, account_id)
    clauses = {
        "all": None,
        "changed": Entry.id.in_(changed_select) if changed_select is not None else false(),
        "watched": _watched(),
        "dead": Entry.dead.is_(True),
    }
    for name, clause_of in EXTRA_FILTERS.items():
        clauses[name] = clause_of(db, account_id)
    return base, clauses


def _ordered(statement: Select, order: str, ascending: bool | None) -> Select:
    if order == "newest":
        statement = statement.order_by(Entry.created_at.desc(), Entry.id.desc())
    elif order == "custom":
        # MARK-28: the list's own order, the same for everybody.
        statement = statement.order_by(Entry.position, Entry.id.desc())
    elif order == "changed":
        statement = statement.order_by(func.coalesce(Entry.last_change_at, Entry.created_at).desc(), Entry.id.desc())
    elif order == "title":
        statement = statement.order_by(Entry.title_sort, Entry.id)
    elif order == "price":
        # Cheapest first unless asked the other way; no price last either way.
        price = Entry.price.desc() if ascending is False else Entry.price.asc()
        statement = statement.order_by(Entry.price.is_(None), price, Entry.id)
    else:
        value = VOTES_ORDER[0]() if VOTES_ORDER else Entry.votes
        votes = value.asc() if ascending is True else value.desc()
        statement = statement.order_by(value.is_(None), votes, Entry.id)
    return statement


# --- Numbers for the lists and the account -------------------------------------------------------------------------


def _entry_counts(db: Session, list_ids: list[int]) -> dict[int, int]:
    found = db.execute(select(Entry.list_id, func.count()).where(Entry.list_id.in_(list_ids),
                                                                 Entry.deleted_at.is_(None))
                       .group_by(Entry.list_id)).all()
    return {list_id: int(number) for list_id, number in found}


def _all_entries(db: Session, account_id: int) -> int:
    ids = lists.visible_ids(db, account_id)
    if not ids:
        return 0
    return int(db.scalar(select(func.count()).select_from(Entry).where(Entry.list_id.in_(ids),
                                                                       Entry.deleted_at.is_(None))) or 0)


lists.ENTRY_COUNTS.append(_entry_counts)
lists.ALL_ENTRIES.append(_all_entries)


def _account_counts(db: Session, account_id: int) -> account_cleanup.Counts:
    own = select(BookmarkList.id).where(BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None))
    in_own = and_(Entry.list_id.in_(own), Entry.deleted_at.is_(None))
    entries = db.scalar(select(func.count()).select_from(Entry).where(in_own)) or 0
    watchers = db.scalar(select(func.count()).select_from(EntryWatcher)
                         .join(Entry, Entry.id == EntryWatcher.entry_id).where(in_own)) or 0
    return account_cleanup.Counts(entries=int(entries), watchers=int(watchers))


account_cleanup.register_counter(_account_counts)


from . import order as _order  # noqa: E402,F401 - the own order places every new entry (MARK-28)
