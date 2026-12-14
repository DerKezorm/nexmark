"""How an account sees its entries (MARK-33): the view of "Alle Einträge", the number of columns of tiles and masonry
per size of the window, and the fields a row or a card shows.

**The settings** stand in ``accounts.preferences["display"]``; only what the account chose is stored, everything else
is the default, so an account from before MARK-33 sees what it always saw (EC-9). They live in the database, so they
hold in every browser of the account and go with a backup; the ZIP export and the AI tools leave them alone (AC-13).

- ``all_view``: ``rows`` (default), ``tiles`` or ``masonry`` for "Alle Einträge" (AC-3); a list keeps its own view
  in ``list_places`` and its default in ``lists.default_view`` (MARK-2).
- ``columns``: per card view (``tiles``, ``masonry``) and size (``phone`` below 640 px, ``tablet`` up to 1023 px,
  ``desktop`` from 1024 px) ``auto`` (default) or a number from 1 to the most of that size: 2, 4, 6 (AC-6, AC-7).
- ``fields``: on or off per field (AC-9); all but ``description`` and ``date`` on by default, ``title`` always on
  (AC-10).

``change`` takes any part of it (``{"columns": {"masonry": {"desktop": 5}}}``) and leaves the rest; anything the
page does not know is refused with 422 (EC-6). What is stored and no longer known reads as the default.

**The shape of the preview** comes with every row (``preview_ratio``, height by width, ``entries.ROW_EXTRA``), so the
masonry keeps the room of a picture before it loads and no card jumps (AC-5, EC-5). It is read from the head of the
preview's file, once per entry and preview (kept by the moment it was made), never stored.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any

from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account
from ..models_entries import Entry
from ..models_lists import MASONRY, ROWS, TILES, VIEWS
from . import archive, entries

KEY = "display"
CARD_VIEWS = (TILES, MASONRY)
#: The sizes of the window and the most columns each takes (AC-7).
SIZES: dict[str, int] = {"phone": 2, "tablet": 4, "desktop": 6}
AUTO = "auto"
FIELDS = ("image", "symbol", "title", "site", "description", "tags", "list", "date", "watch")
#: Off by default: rows and tiles showed neither before (AC-9).
OFF_BY_DEFAULT = ("description", "date")
#: Never off (AC-10).
ALWAYS = "title"


def _stored(account: Account | None) -> dict[str, Any]:
    prefs = account.preferences if account is not None and isinstance(account.preferences, dict) else {}
    found = prefs.get(KEY)
    return found if isinstance(found, dict) else {}


def _count(value: Any, size: str) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= SIZES[size]


def current(account: Account | None) -> dict[str, Any]:
    """The account's settings with the defaults filled in; a stored value no longer known reads as the default."""
    stored = _stored(account)
    view = stored.get("all_view")
    columns_in = stored.get("columns") if isinstance(stored.get("columns"), dict) else {}
    columns: dict[str, dict[str, Any]] = {}
    for kind in CARD_VIEWS:
        own = columns_in.get(kind) if isinstance(columns_in.get(kind), dict) else {}
        columns[kind] = {size: own[size] if _count(own.get(size), size) else AUTO for size in SIZES}
    fields_in = stored.get("fields") if isinstance(stored.get("fields"), dict) else {}
    fields = {name: fields_in[name] if isinstance(fields_in.get(name), bool) else name not in OFF_BY_DEFAULT
              for name in FIELDS}
    fields[ALWAYS] = True
    return {"all_view": view if view in VIEWS else ROWS, "columns": columns, "fields": fields}


def _refuse(field: str) -> None:
    raise error("invalid_input", "The input is not valid.", 422, fields=[field])


def change(db: Session, account: Account, body: dict[str, Any]) -> dict[str, Any]:
    """Keeps what ``body`` names (any of ``all_view``, ``columns``, ``fields``) and leaves the rest (AC-3, AC-6, AC-9);
    one unknown value refuses all of it with 422, nothing is kept (AC-7, EC-6)."""
    stored = _stored(account)
    out: dict[str, Any] = {key: value for key, value in stored.items() if key in ("all_view", "columns", "fields")}
    for key in body:
        if key not in ("all_view", "columns", "fields"):
            _refuse(key)
    if "all_view" in body:
        if body["all_view"] not in VIEWS:
            _refuse("all_view")
        out["all_view"] = body["all_view"]
    if "columns" in body:
        given = body["columns"]
        if not isinstance(given, dict):
            _refuse("columns")
        columns = {kind: dict(value) for kind, value in (out.get("columns") or {}).items()
                   if kind in CARD_VIEWS and isinstance(value, dict)}
        for kind, sizes in given.items():
            if kind not in CARD_VIEWS or not isinstance(sizes, dict):
                _refuse("columns")
            for size, value in sizes.items():
                if size not in SIZES or not (value == AUTO or _count(value, size)):
                    _refuse("columns")
                columns.setdefault(kind, {})[size] = value
        out["columns"] = columns
    if "fields" in body:
        given = body["fields"]
        if not isinstance(given, dict):
            _refuse("fields")
        fields = {name: value for name, value in (out.get("fields") or {}).items()
                  if name in FIELDS and isinstance(value, bool)}
        for name, value in given.items():
            if name not in FIELDS or not isinstance(value, bool) or (name == ALWAYS and not value):
                _refuse("fields")
            if name != ALWAYS:
                fields[name] = value
        out["fields"] = fields
    row = db.get(Account, account.id) or account
    prefs = dict(row.preferences or {}) if isinstance(row.preferences, dict) else {}
    prefs[KEY] = out
    row.preferences = prefs
    account.preferences = prefs
    db.commit()
    return current(account)


# --- The shape of the preview (AC-5) --------------------------------------------------------------------------------

#: Per entry and moment of its preview the height by width; the oldest go first.
_RATIOS: OrderedDict[tuple[int, float], float | None] = OrderedDict()
_RATIOS_MOST = 50_000
_ratios_lock = threading.Lock()


def _read_ratio(entry_id: int) -> float | None:
    """Height by width of the preview's file, from its head only; None when it cannot be read."""
    try:
        from PIL import Image

        with Image.open(archive.entry_dir(entry_id) / archive.PREVIEW) as image:
            width, height = image.size
    except Exception:  # noqa: BLE001 (gone, broken or not a picture: the page keeps the tile's shape)
        return None
    if width <= 0 or height <= 0:
        return None
    return round(height / width, 4)


def ratio_of(entry: Entry) -> float | None:
    """The shape of an entry's preview; read once per preview."""
    if entry.preview_at is None:
        return None
    key = (entry.id, entry.preview_at.timestamp())
    with _ratios_lock:
        if key in _RATIOS:
            _RATIOS.move_to_end(key)
            return _RATIOS[key]
    found = _read_ratio(entry.id)
    with _ratios_lock:
        _RATIOS[key] = found
        while len(_RATIOS) > _RATIOS_MOST:
            _RATIOS.popitem(last=False)
    return found


def forget_ratios() -> None:
    with _ratios_lock:
        _RATIOS.clear()


def row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """``preview_ratio`` of every entry shown with a preview (AC-5)."""
    del db, account_id
    return {entry.id: {"preview_ratio": ratio_of(entry)} for entry in found if entry.preview_at is not None}


entries.ROW_EXTRA.append(row_extra)
