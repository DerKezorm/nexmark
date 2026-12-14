"""Lists (MARK-2): access, the fixed inbox, making, changing, ordering, the trash of 30 days.

**Access** (``reach``): the owner, or a person with a row in ``list_shares`` (``read`` or ``edit``; MARK-10 makes
them). A list nobody may see answers ``not_found``, exactly like one that does not exist. A list that went to the trash
answers ``list_gone`` to the people who had it (EC-8), so a window open on it says clearly that it is gone and saves
nothing half. Renaming, designing, deleting and sharing are the owner's (``owner_only``, EC-3); the watchers' defaults
also "Bearbeiten" (AC-12, D20); "Lesen" changes nothing (``read_only``).

**The inbox** (AC-13): every account has one, made the first time anything asks (``ensure_inbox``; a unique partial
index keeps it one even when two requests make it at once). It has no name of its own (the page names it "Eingang" or
"Inbox"), stands first, and cannot be renamed or deleted (``inbox_fixed``).

**Where the features dock on:**

- ``ENTRY_COUNTS``: the number of entries per list (MARK-3).
- ``UNSEEN_COUNTS``: per list the number of changes the account has not seen (MARK-7; AC-3).
- ``ALL_ENTRIES``: the number of "Alle Einträge" of an account (MARK-3; AC-11).
- ``BEFORE_PURGE``: what goes with a list for good (the archived files of its entries, MARK-4).
- ``ON_DEFAULTS``: the defaults are applied to the entries that follow them (MARK-5 AC-14).
- ``ON_TRASH``: a list goes into the trash (MARK-12: its link for guests ends at once, D18).

**Nesting** (MARK-22): an own list may lie in another own list (``parent_id``), at most ``DEPTH_MOST`` levels, never in
itself or below itself, never the inbox. The tree is the owner's alone: a shared list stands flat for the others, they
never learn the names above it (``describe`` gives ``parent_id``/``path`` only to the owner). A list goes into the
trash with everything below it (``trashed_with``) and comes back with it.
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import Account, utcnow
from ..models_lists import (
    DEFAULT_COLOR,
    DEFAULT_SYMBOL,
    DEPTH_MOST,
    EDIT,
    INBOX_SYMBOL,
    LEVELS,
    NAME_MAX,
    OLD_COLORS,
    OWNER,
    PALETTE,
    READ,
    ROWS,
    TRASH_DAYS,
    VIEWS,
    BookmarkList,
    ListPlace,
    ListShare,
)
from . import account_cleanup, cleanup, watch_spec
from .symbols import SYMBOLS

logger = logging.getLogger("nexmark.lists")

#: Per list (ids given) the number of its entries outside the trash (MARK-3).
ENTRY_COUNTS: list[Callable[[Session, list[int]], dict[int, int]]] = []
#: Per list the changes the account has not seen yet (MARK-7).
UNSEEN_COUNTS: list[Callable[[Session, int, list[int]], dict[int, int]]] = []
#: The lists among these with a link for guests that holds (MARK-12 AC-11: the globe of the sidebar, the owner's).
GUEST_LINKED: list[Callable[[Session, list[int]], set[int]]] = []
#: The number of "Alle Einträge" for an account (MARK-3).
ALL_ENTRIES: list[Callable[[Session, int], int]] = []
#: Called with the ids of lists that go for good, before their rows go (MARK-4: their archived files).
BEFORE_PURGE: list[Callable[[Session, list[int]], None]] = []
ON_DEFAULTS: list[Callable[[Session, BookmarkList], None]] = []
#: A list goes into the trash (MARK-12: its link for guests ends, D18).
ON_TRASH: list[Callable[[Session, int], None]] = []

SECTION_OWN = "own"
SECTION_SHARED = "shared"


# --- Names and looks -----------------------------------------------------------------------------------------------


def clean_name(raw: Any) -> str:
    """Blanks at both ends go (EC-1); an empty name or one of blanks only is refused, as is one too long."""
    text = unicodedata.normalize("NFC", str(raw or "")).strip()
    if not text:
        raise error("name_required", "A list needs a name.", 422, fields=["name"])
    if len(text) > NAME_MAX:
        raise error("name_too_long", "The name is too long.", 422, fields=["name"], most=NAME_MAX)
    return text


#: An own colour beside the palette: exactly ``#rrggbb`` (any case, stored in lower case), as in nexnotes. Short forms
#: (``#fff``), names (``crimson``) and anything else are refused, so every device draws the same.
OWN_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def color_or_none(raw: Any) -> str | None:
    """The colour as stored (finding T9): a key of the palette, ``#rrggbb`` in lower case or ``""`` for none; a key from
    before T9 as the palette's colour (``amber`` is ``honey``). None for anything else."""
    if not isinstance(raw, str):
        return None
    if raw == "" or raw in PALETTE:
        return raw
    if raw in OLD_COLORS:
        return OLD_COLORS[raw]
    return raw.lower() if OWN_COLOR.fullmatch(raw) else None


def clean_color(raw: Any) -> str:
    color = color_or_none(raw)
    if color is None:
        raise error("invalid_input", "The input is not valid.", 422, fields=["color"])
    return color


def clean_symbol(raw: Any) -> str:
    """Any symbol of the ui kit's catalogue (finding T9), the old eight and the inbox's among them."""
    if not isinstance(raw, str) or raw not in SYMBOLS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["symbol"])
    return raw


def taken_color(raw: Any) -> str:
    """A colour from elsewhere (an import): as stored when it is one, else none."""
    color = color_or_none(raw)
    return DEFAULT_COLOR if color is None else color


def taken_symbol(raw: Any) -> str:
    """A symbol from elsewhere (an import): as given when the catalogue holds it, else the bookmark."""
    return raw if isinstance(raw, str) and raw in SYMBOLS else DEFAULT_SYMBOL


def taken_view(raw: Any) -> str:
    """A list's view from elsewhere (an import, MARK-33 EC-6): as given when nexmark knows it, else rows."""
    return raw if isinstance(raw, str) and raw in VIEWS else ROWS


def clean_defaults(db: Session, raw: Any) -> list[dict[str, Any]]:
    try:
        return watch_spec.clean_all(db, raw)
    except watch_spec.SpecError as problem:
        raise error("invalid_watcher", "A watcher is not valid.", 422, fields=["watch_defaults"],
                    field=problem.field) from None


# --- Access --------------------------------------------------------------------------------------------------------


def _owner_gone(db: Session, owner_id: int) -> bool:
    owner = db.get(Account, owner_id)
    return owner is None or owner.deleted_at is not None


def level_of(db: Session, row: BookmarkList, account_id: int) -> str | None:
    """``owner``, ``edit``, ``read`` or None for a list this account does not have (the trash aside)."""
    if row.owner_id == account_id:
        return OWNER
    if _owner_gone(db, row.owner_id):
        return None
    level = db.scalar(select(ListShare.level).where(ListShare.list_id == row.id, ListShare.account_id == account_id))
    return level if level in LEVELS else None


def gone() -> Exception:
    return error("list_gone", "This list is no longer there.", 404)


def reach(db: Session, list_id: int, account_id: int, need: str = READ) -> tuple[BookmarkList, str]:
    """The list and the account's level, or the refusal: ``not_found`` for a list it never had, ``list_gone`` for one
    in the trash, ``read_only`` / ``owner_only`` for a level too low."""
    row = db.get(BookmarkList, list_id)
    level = level_of(db, row, account_id) if row is not None else None
    if row is None or level is None:
        raise error("not_found", "Not found.", 404)
    if row.deleted_at is not None:
        raise gone()
    if need == EDIT and level == READ:
        raise error("read_only", "You can only read this list.", 403)
    if need == OWNER and level != OWNER:
        raise error("owner_only", "Only the owner of the list may do this.", 403)
    return row, level


def visible_ids(db: Session, account_id: int, *, editable: bool = False) -> list[int]:
    """Every list the account sees outside the trash (own and shared); ``editable``: only where it may change things."""
    own = select(BookmarkList.id).where(BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None))
    shared = (select(BookmarkList.id).join(ListShare, ListShare.list_id == BookmarkList.id)
              .join(Account, Account.id == BookmarkList.owner_id)
              .where(ListShare.account_id == account_id, BookmarkList.deleted_at.is_(None),
                     Account.deleted_at.is_(None)))
    if editable:
        shared = shared.where(ListShare.level == EDIT)
    return list(db.scalars(own.union(shared)))


# --- The tree (MARK-22) -------------------------------------------------------------------------------------------


def _alive_own(db: Session, owner_id: int) -> list[BookmarkList]:
    return list(db.scalars(select(BookmarkList).where(BookmarkList.owner_id == owner_id,
                                                      BookmarkList.deleted_at.is_(None))))


def _parent_map(rows: list[BookmarkList]) -> dict[int, int | None]:
    """Each list's parent among these rows; one whose parent is not among them stands on top."""
    ids = {row.id for row in rows}
    return {row.id: (row.parent_id if row.parent_id in ids and not row.inbox else None) for row in rows}


def chain(db: Session, row: BookmarkList) -> list[BookmarkList]:
    """The lists above ``row``, the top one first (alive and of the same owner only)."""
    found: list[BookmarkList] = []
    seen = {row.id}
    current = row
    while current.parent_id is not None and current.parent_id not in seen:
        above = db.get(BookmarkList, current.parent_id)
        if above is None or above.deleted_at is not None or above.owner_id != row.owner_id or above.inbox:
            break
        found.insert(0, above)
        seen.add(above.id)
        current = above
    return found


def below(db: Session, row: BookmarkList, *, alive: bool = True) -> list[BookmarkList]:
    """Every list below ``row`` (children, their children ...), of the same owner."""
    statement = select(BookmarkList).where(BookmarkList.owner_id == row.owner_id)
    if alive:
        statement = statement.where(BookmarkList.deleted_at.is_(None))
    rows = list(db.scalars(statement))
    children: dict[int, list[BookmarkList]] = {}
    for each in rows:
        if each.parent_id is not None:
            children.setdefault(each.parent_id, []).append(each)
    found: list[BookmarkList] = []
    todo = [row.id]
    seen = {row.id}
    while todo:
        for child in children.get(todo.pop(), []):
            if child.id not in seen:
                seen.add(child.id)
                found.append(child)
                todo.append(child.id)
    return found


def _height(db: Session, row: BookmarkList) -> int:
    """How many levels ``row`` and what lies below it take (1: no list below)."""
    rows = [row, *below(db, row)]
    parents = _parent_map(rows)
    depth: dict[int, int] = {}

    def level(list_id: int) -> int:
        if list_id not in depth:
            above = parents.get(list_id)
            depth[list_id] = 1 if list_id == row.id or above is None else level(above) + 1
        return depth[list_id]

    return max(level(each.id) for each in rows)


def _check_parent(db: Session, row: BookmarkList | None, owner_id: int, parent_id: int | None,
                  height: int = 1) -> BookmarkList | None:
    """The list above for ``row`` (None: on top), or the refusal (EC-1 to EC-3)."""
    if parent_id is None:
        return None
    parent = db.get(BookmarkList, parent_id)
    if parent is None or parent.owner_id != owner_id or parent.deleted_at is not None:
        raise error("not_found", "Not found.", 404)
    if parent.inbox:
        raise error("inbox_fixed", "The inbox holds no lists.", 409)
    if row is not None and (parent.id == row.id or parent.id in {each.id for each in below(db, row)}):
        raise error("parent_loop", "A list cannot lie in itself.", 409)
    if len(chain(db, parent)) + 1 + height > DEPTH_MOST:
        raise error("too_deep", f"At most {DEPTH_MOST} levels.", 409, most=DEPTH_MOST)
    return parent


def _siblings(db: Session, account_id: int, owner_id: int, parent_id: int | None) -> list[BookmarkList]:
    rows = [row for row in _alive_own(db, owner_id) if not row.inbox]
    parents = _parent_map(rows)
    level = [row for row in rows if parents[row.id] == parent_id]
    places = {place.list_id: place for place in db.scalars(
        select(ListPlace).where(ListPlace.account_id == account_id,
                                ListPlace.list_id.in_([row.id for row in level])))} if level else {}
    return _sorted(level, places)


#: One hanging at a time (EC-7): the check and the write of one never interleave with another's, so two requests at
#: once ("A into B", "B into A") cannot both pass the check. nexmark runs in one process.
_hanging = threading.Lock()


def set_parent(db: Session, row: BookmarkList, account_id: int, parent_id: int | None,
               before: int | None = None) -> None:
    """Hangs an own list into another own list, or on top (AC-3, AC-4), before ``before`` among its new siblings or
    last. Refused for the inbox, a loop, more than ``DEPTH_MOST`` levels."""
    if row.inbox:
        raise error("inbox_fixed", "The inbox cannot be renamed or deleted.", 409)
    with _hanging:
        # What another request hung meanwhile counts: read the tree again inside the lock.
        db.expire_all()
        _check_parent(db, row, row.owner_id, parent_id, _height(db, row))
        _hang(db, row, account_id, parent_id, before)


def _hang(db: Session, row: BookmarkList, account_id: int, parent_id: int | None, before: int | None) -> None:
    row.parent_id = parent_id
    row.updated_at = utcnow()
    order = [each.id for each in _siblings(db, account_id, row.owner_id, parent_id) if each.id != row.id]
    at = order.index(before) if before in order else len(order)
    order.insert(at, row.id)
    for position, list_id in enumerate(order):
        _place(db, account_id, list_id).position = position
    db.commit()
    logger.info("List hung id=%s into=%s", row.id, parent_id)


def detach(db: Session, row: BookmarkList) -> None:
    """A list changes its owner (MARK-10 hand over, B396): it leaves the tree of the old owner, and the lists below
    it that stay with the old owner stand on top of their tree."""
    for child in db.scalars(select(BookmarkList).where(BookmarkList.parent_id == row.id,
                                                       BookmarkList.owner_id != row.owner_id)):
        child.parent_id = None
    row.parent_id = None


# --- The inbox -----------------------------------------------------------------------------------------------------


def ensure_inbox(db: Session, account_id: int) -> BookmarkList:
    """The account's inbox, made now if it has none yet (AC-13)."""
    found = db.scalar(select(BookmarkList).where(BookmarkList.owner_id == account_id, BookmarkList.inbox.is_(True)))
    if found is not None:
        return found
    try:
        with db.begin_nested():
            row = BookmarkList(owner_id=account_id, name="", inbox=True, symbol=INBOX_SYMBOL, color=DEFAULT_COLOR,
                               watch_defaults=[])
            db.add(row)
        db.commit()
        return row
    except IntegrityError:
        db.rollback()
        made = db.scalar(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                    BookmarkList.inbox.is_(True)))
        if made is None:
            raise
        return made


# --- What the page gets --------------------------------------------------------------------------------------------


def person(row: Account | None) -> dict[str, Any] | None:
    if row is None or row.deleted_at is not None:
        return None
    return {"id": row.id, "name": row.display_name or row.name,
            "avatar": row.avatar_at.isoformat() if row.avatar_at else None}


def _counted(hooks: list, db: Session, *args: Any) -> dict[int, int]:
    total: dict[int, int] = {}
    for hook in hooks:
        for key, value in hook(db, *args).items():
            total[key] = total.get(key, 0) + int(value)
    return total


def shares_of(db: Session, list_id: int) -> list[dict[str, Any]]:
    """Who else has the list, with their level, the oldest share first (the head of the list, AC-10)."""
    rows = db.execute(select(ListShare, Account).join(Account, Account.id == ListShare.account_id)
                      .where(ListShare.list_id == list_id, Account.deleted_at.is_(None))
                      .order_by(ListShare.created_at, ListShare.id)).all()
    return [{**(person(account) or {}), "level": share.level} for share, account in rows if share.level in LEVELS]


def _has_shares(db: Session, list_id: int) -> bool:
    return db.scalar(select(ListShare.id).join(Account, Account.id == ListShare.account_id)
                     .where(ListShare.list_id == list_id, Account.deleted_at.is_(None)).limit(1)) is not None


def describe(db: Session, row: BookmarkList, level: str, account_id: int, *, place: ListPlace | None = None,
             entries: int | None = None, unseen: int | None = None) -> dict[str, Any]:
    if place is None:
        place = db.get(ListPlace, (account_id, row.id))
    if entries is None:
        entries = _counted(ENTRY_COUNTS, db, [row.id]).get(row.id, 0)
    if unseen is None:
        unseen = _counted(UNSEEN_COUNTS, db, account_id, [row.id]).get(row.id, 0)
    view = place.view if place is not None and place.view in VIEWS else ""
    above = chain(db, row) if level == OWNER else []
    return {
        "id": row.id,
        "name": row.name,
        # The tree is the owner's (MARK-22): the others see the list flat and never the names above it.
        "parent_id": above[-1].id if above else None,
        "path": [each.name for each in above],
        "depth": len(above) + 1,
        "inbox": row.inbox,
        "color": row.color,
        "symbol": row.symbol,
        "level": level,
        "owner": person(db.get(Account, row.owner_id)),
        "default_view": row.default_view,
        "own_view": view,
        "view": view or row.default_view,
        "watch_defaults": watch_spec.shown(db, row.watch_defaults),
        "keep_default": row.keep_default,
        # "Hat Zugriff" is the owner's (MARK-10 AC-9, module teilen T4); the others see the owner and their level.
        "shared_with": shares_of(db, row.id) if level == OWNER else [],
        # Whether others have the list (MARK-11: votes and comments only then).
        "shared": level != OWNER or _has_shares(db, row.id),
        # The list has a link for guests that holds; only the owner sees it (MARK-12 AC-11).
        "guest_link": level == OWNER and any(row.id in hook(db, [row.id]) for hook in GUEST_LINKED),
        "entries": entries,
        "unseen": unseen,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def _sorted(rows: list[BookmarkList], places: dict[int, ListPlace]) -> list[BookmarkList]:
    def key(row: BookmarkList) -> tuple[int, int, float, int]:
        place = places.get(row.id)
        position = place.position if place is not None and place.position is not None else None
        return (0 if row.inbox else 1, 0 if position is not None else 1, position or 0, row.created_at.timestamp(),
                row.id)

    return sorted(rows, key=key)  # type: ignore[arg-type]


def _tree_sorted(rows: list[BookmarkList], places: dict[int, ListPlace]) -> list[BookmarkList]:
    """The own lists as the sidebar's tree reads top to bottom (MARK-22): each list followed by the lists below it,
    every level in the account's order."""
    parents = _parent_map(rows)
    children: dict[int | None, list[BookmarkList]] = {}
    for row in rows:
        children.setdefault(parents[row.id], []).append(row)
    out: list[BookmarkList] = []

    def walk(parent_id: int | None, seen: set[int]) -> None:
        for row in _sorted(children.get(parent_id, []), places):
            if row.id in seen:
                continue
            seen.add(row.id)
            out.append(row)
            walk(row.id, seen)

    seen: set[int] = set()
    walk(None, seen)
    # A loop that slipped in anyway (an old database, a write from outside) never hides its lists: they stand on top.
    for row in _sorted([row for row in rows if row.id not in seen], places):
        if row.id not in seen:
            seen.add(row.id)
            out.append(row)
            walk(row.id, seen)
    return out


def tree_order(db: Session, account_id: int, rows: list[BookmarkList]) -> list[BookmarkList]:
    """Own lists in the order the sidebar's tree reads them (export, import, MARK-22)."""
    ids = [row.id for row in rows]
    places = {place.list_id: place for place in db.scalars(
        select(ListPlace).where(ListPlace.account_id == account_id, ListPlace.list_id.in_(ids)))} if ids else {}
    return _tree_sorted(rows, places)


def listing(db: Session, account_id: int) -> dict[str, Any]:
    """The sidebar: own lists (the inbox first, then in the account's order, AC-7), lists shared with it, the number
    of "Alle Einträge" and of own lists in the trash."""
    ensure_inbox(db, account_id)
    own = list(db.scalars(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                     BookmarkList.deleted_at.is_(None))))
    shared_rows = db.execute(
        select(BookmarkList, ListShare.level).join(ListShare, ListShare.list_id == BookmarkList.id)
        .join(Account, Account.id == BookmarkList.owner_id)
        .where(ListShare.account_id == account_id, BookmarkList.deleted_at.is_(None), Account.deleted_at.is_(None))
    ).all()
    shared_level = {row.id: level for row, level in shared_rows if level in LEVELS}
    shared = [row for row, level in shared_rows if level in LEVELS]
    ids = [row.id for row in own + shared]
    places = {place.list_id: place for place in db.scalars(
        select(ListPlace).where(ListPlace.account_id == account_id, ListPlace.list_id.in_(ids)))} if ids else {}
    entries = _counted(ENTRY_COUNTS, db, ids) if ids else {}
    unseen = _counted(UNSEEN_COUNTS, db, account_id, ids) if ids else {}

    def one(row: BookmarkList, level: str) -> dict[str, Any]:
        return describe(db, row, level, account_id, place=places.get(row.id), entries=entries.get(row.id, 0),
                        unseen=unseen.get(row.id, 0))

    trash = db.scalar(select(func.count()).select_from(BookmarkList).where(
        BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_not(None),
        BookmarkList.with_account.is_(False))) or 0
    return {
        "own": [one(row, OWNER) for row in _tree_sorted(own, places)],
        "shared": [one(row, shared_level[row.id]) for row in _sorted(shared, places)],
        "all_entries": sum(hook(db, account_id) for hook in ALL_ENTRIES),
        "trash": int(trash),
        # The beats a watcher may have on this server (MARK-18 AC-1), for the dialogs.
        "allowed_every": watch_spec.allowed_every(db),
    }


# --- Making and changing -------------------------------------------------------------------------------------------


def create(db: Session, account_id: int, *, name: Any, color: Any = DEFAULT_COLOR, symbol: Any = DEFAULT_SYMBOL,
           watch_defaults: Any, parent_id: int | None = None) -> BookmarkList:
    """A new list of the account (AC-1); the same name twice is fine (EC-10); ``parent_id``: below an own list
    (MARK-22 AC-1), last among its siblings."""
    ensure_inbox(db, account_id)
    _check_parent(db, None, account_id, parent_id)
    row = BookmarkList(owner_id=account_id, name=clean_name(name), color=clean_color(color),
                       symbol=clean_symbol(symbol), watch_defaults=clean_defaults(db, watch_defaults),
                       parent_id=parent_id)
    db.add(row)
    db.commit()
    logger.info("List made id=%s", row.id)
    return row


def change(db: Session, row: BookmarkList, changes: dict[str, Any]) -> None:
    """The owner's "Allgemein" (AC-4): name, colour, symbol, default view. The inbox keeps its name."""
    if "name" in changes and changes["name"] is not None:
        if row.inbox:
            raise error("inbox_fixed", "The inbox cannot be renamed or deleted.", 409)
        row.name = clean_name(changes["name"])
    if changes.get("color") is not None:
        row.color = clean_color(changes["color"])
    if changes.get("symbol") is not None:
        # Every list may take any symbol of the catalogue; the inbox's own is one of them.
        row.symbol = clean_symbol(changes["symbol"])
    if changes.get("default_view") is not None:
        if changes["default_view"] not in VIEWS:
            raise error("invalid_input", "The input is not valid.", 422, fields=["default_view"])
        row.default_view = changes["default_view"]
    row.updated_at = utcnow()
    db.commit()


def set_defaults(db: Session, row: BookmarkList, raw: Any, apply: bool = False) -> None:
    """The watchers' defaults of a list (AC-12): for every new entry, and with ``apply`` for the entries that follow
    them too ("Vorgabe"; MARK-5 AC-14). Entries with own watchers stay as they are."""
    row.watch_defaults = clean_defaults(db, raw)
    row.updated_at = utcnow()
    if apply:
        for hook in ON_DEFAULTS:
            hook(db, row)
    db.commit()


def _place(db: Session, account_id: int, list_id: int) -> ListPlace:
    place = db.get(ListPlace, (account_id, list_id))
    if place is None:
        place = ListPlace(account_id=account_id, list_id=list_id, position=None, view="")
        db.add(place)
    return place


def set_view(db: Session, account_id: int, list_id: int, view: str) -> None:
    """The person's own choice of rows, tiles or masonry (AC-8, D16, MARK-33 AC-1); "" goes back to the owner's
    default."""
    if view not in (*VIEWS, ""):
        raise error("invalid_input", "The input is not valid.", 422, fields=["view"])
    _place(db, account_id, list_id).view = view
    db.commit()


def reorder(db: Session, account_id: int, section: str, ids: list[int], *, level: bool = False,
            parent_id: int | None = None) -> None:
    """The account's order of one section of the sidebar (AC-7); the inbox stays first whatever comes. ``level``: only
    the own lists right below ``parent_id`` (None: on top), MARK-22."""
    if section == SECTION_OWN and level:
        allowed = {row.id for row in _siblings(db, account_id, account_id, parent_id)}
    elif section == SECTION_OWN:
        allowed = set(db.scalars(select(BookmarkList.id).where(
            BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_(None), BookmarkList.inbox.is_(False))))
    elif section == SECTION_SHARED:
        allowed = set(visible_ids(db, account_id)) - set(db.scalars(select(BookmarkList.id).where(
            BookmarkList.owner_id == account_id)))
    else:
        raise error("invalid_input", "The input is not valid.", 422, fields=["section"])
    order = [list_id for list_id in dict.fromkeys(ids) if list_id in allowed]
    for position, list_id in enumerate(order):
        _place(db, account_id, list_id).position = position
    db.commit()


# --- The trash -----------------------------------------------------------------------------------------------------


def trash(db: Session, row: BookmarkList, by: int) -> None:
    """Into the trash with everything in it, gone from every sidebar (AC-5)."""
    if row.inbox:
        raise error("inbox_fixed", "The inbox cannot be renamed or deleted.", 409)
    now = utcnow()
    with_it = below(db, row)
    row.deleted_at = now
    row.deleted_by = by
    row.trashed_with = None
    # Everything below goes with it (MARK-22 AC-7) and comes back with it.
    for child in with_it:
        child.deleted_at, child.deleted_by, child.trashed_with = now, by, row.id
    for each in (row, *with_it):
        for hook in ON_TRASH:
            hook(db, each.id)
    db.commit()
    logger.info("List into the trash id=%s with=%d", row.id, len(with_it))


def trash_question(db: Session, row: BookmarkList) -> dict[str, int]:
    """What the question before the trash names (MARK-22 AC-7): the lists below and every entry of all of them."""
    with_it = below(db, row)
    counts = _counted(ENTRY_COUNTS, db, [row.id, *(each.id for each in with_it)])
    return {"sublists": len(with_it), "entries": sum(counts.values())}


def trash_listing(db: Session, account_id: int) -> list[dict[str, Any]]:
    """The owner's lists in the trash (AC-6: only the owner sees them), the newest first."""
    rows = db.scalars(select(BookmarkList).where(
        BookmarkList.owner_id == account_id, BookmarkList.deleted_at.is_not(None),
        BookmarkList.with_account.is_(False), BookmarkList.trashed_with.is_(None))
        .order_by(BookmarkList.deleted_at.desc(), BookmarkList.id.desc())).all()
    counts = _counted(ENTRY_COUNTS, db, [row.id for row in rows]) if rows else {}
    ids = [row.id for row in rows]
    sublists = dict(db.execute(select(BookmarkList.trashed_with, func.count()).where(
        BookmarkList.trashed_with.in_(ids)).group_by(BookmarkList.trashed_with)).all()) if ids else {}
    return [{"id": row.id, "name": row.name, "color": row.color, "symbol": row.symbol,
             "deleted_at": row.deleted_at.isoformat() if row.deleted_at else None,
             "until": (row.deleted_at + timedelta(days=TRASH_DAYS)).isoformat() if row.deleted_at else None,
             "entries": counts.get(row.id, 0), "sublists": int(sublists.get(row.id, 0))} for row in rows]


def restore(db: Session, list_id: int, account_id: int) -> BookmarkList:
    """Back from the trash with entries, watchers, archive and shares (AC-6); only the owner, only within 30 days."""
    row = db.get(BookmarkList, list_id)
    if row is None or row.owner_id != account_id or row.deleted_at is None or row.with_account \
            or row.trashed_with is not None:
        raise error("not_found", "Not found.", 404)
    row.deleted_at = None
    row.deleted_by = None
    row.updated_at = utcnow()
    for child in db.scalars(select(BookmarkList).where(BookmarkList.trashed_with == row.id)):
        child.deleted_at, child.deleted_by, child.trashed_with = None, None, None
    # A list deleted on its own whose list above is not back stands on top (MARK-22 EC-5).
    if row.parent_id is not None:
        above = db.get(BookmarkList, row.parent_id)
        if above is None or above.deleted_at is not None or above.owner_id != row.owner_id:
            row.parent_id = None
    db.commit()
    logger.info("List back from the trash id=%s", row.id)
    return row


def _purge(db: Session, ids: list[int]) -> None:
    if not ids:
        return
    for hook in BEFORE_PURGE:
        hook(db, ids)
    # Lists that stayed when the list above them went for good stand on top (an older database has no foreign key).
    db.execute(update(BookmarkList).where(BookmarkList.parent_id.in_(ids), BookmarkList.id.not_in(ids))
               .values(parent_id=None))
    db.execute(delete(BookmarkList).where(BookmarkList.id.in_(ids)))


def purge_due(db: Session) -> int:
    """Lists more than 30 days in the trash go for good (AC-5), by the server's clock."""
    moment = utcnow() - timedelta(days=TRASH_DAYS)
    ids = list(db.scalars(select(BookmarkList.id).where(BookmarkList.deleted_at.is_not(None),
                                                        BookmarkList.deleted_at <= moment)))
    _purge(db, ids)
    db.commit()
    if ids:
        logger.info("Lists gone for good count=%d", len(ids))
    return len(ids)


def _purge_job() -> None:
    with SessionLocal() as db:
        purge_due(db)


cleanup.register("lists-trash", _purge_job, every=3600)


# --- The account side ----------------------------------------------------------------------------------------------


def _counts(db: Session, account_id: int) -> account_cleanup.Counts:
    own = list(db.scalars(select(BookmarkList.id).where(BookmarkList.owner_id == account_id,
                                                        BookmarkList.deleted_at.is_(None))))
    shared = db.scalar(select(func.count(func.distinct(ListShare.list_id))).where(ListShare.list_id.in_(own))) \
        if own else 0
    return account_cleanup.Counts(lists=len(own), shared=int(shared or 0))


def _deleted(db: Session, account_id: int) -> None:
    """MARK-10 EC-2: the shared lists the deletion did not hand over (``sharing.hand_over_for`` runs first, in the
    same transaction) go into the trash (so they are gone for the people they were shared with, their links for guests
    end); the lists nobody else had rest with the account until it goes for good."""
    shared = select(ListShare.list_id)
    rows = db.scalars(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                 BookmarkList.deleted_at.is_(None), BookmarkList.id.in_(shared)))
    now = utcnow()
    for row in rows:
        row.deleted_at, row.deleted_by, row.with_account = now, account_id, True
        for hook in ON_TRASH:
            hook(db, row.id)
    db.commit()


def _restored(db: Session, account_id: int) -> None:
    """The account came back within its 30 days: its shared lists come out of the trash with it."""
    for row in db.scalars(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                     BookmarkList.with_account.is_(True))):
        row.deleted_at, row.deleted_by, row.with_account = None, None, False
    db.commit()


def _purged(db: Session, account_id: int) -> None:
    """Gone for good with the account: every list it owned (EC-11, "Nicht geteilte Listen werden mit dem Konto
    gelöscht")."""
    _purge(db, list(db.scalars(select(BookmarkList.id).where(BookmarkList.owner_id == account_id))))


account_cleanup.register_counter(_counts)
account_cleanup.on_deleted(_deleted)
account_cleanup.on_restored(_restored)
account_cleanup.on_purged(_purged)

