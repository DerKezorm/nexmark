"""Entries (MARK-3): a link in a list, with its title, note, tags and own watchers.

- ``entries``: one row per link in a list. The same address in another list is another entry with its own archive and
  watchers (D1). A deleted entry rests in the trash for 30 days (``deleted_at``), then it goes for good.
- ``entry_watchers``: the entry's watchers (MARK-5), each with what it looks for (``spec``) and what it found. An
  entry that follows its list's defaults (``follows_default``, "Vorgabe") has them as rows too, written from the
  defaults when it came into the list or when the defaults were applied to the existing entries.
- ``tags``: one tag per spelling without case and accents (``fold``), shown as first written (MARK-3 AC-15).
- ``entry_tags``: which entry carries which tag.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

PENDING = "pending"
OK = "ok"
FAILED = "failed"
#: An address in the home network while the operator has not allowed those (D8): kept as a bookmark, never fetched.
LOCAL = "local"
FETCH_STATES = (PENDING, OK, FAILED, LOCAL)

TRASH_DAYS = 30
URL_MAX = 2048
TITLE_MAX = 500
NOTE_MAX = 20000
TAG_MAX = 50
TAGS_MOST = 30


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (
        Index("entries_list_key", "list_id", "url_key"),
        Index("entries_list_created", "list_id", "created_at"),
        Index("entries_list_position", "list_id", "position"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    #: As saved (blanks at the ends gone).
    url: Mapped[str] = mapped_column(Text)
    #: The address as compared for doubles (``services/urls.key``).
    url_key: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(String(255), default="")
    #: What the page says (MARK-4 keeps it current); empty until fetched.
    page_title: Mapped[str] = mapped_column(Text, default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    image_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: The page needs the browser (MARK-4 AC-2: its content comes from JavaScript), learnt at a fetch: ``simple``,
    #: ``browser`` or "" (not fetched yet); ``always_browser`` is the account's "Immer im Browser laden" (AC-3).
    load_mode: Mapped[str] = mapped_column(String(8), default="", server_default="")
    always_browser: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: How many versions stay (MARK-4 AC-5): ``all``, ``50``, ``10``; null follows the list's ``keep_default``.
    keep: Mapped[str | None] = mapped_column(String(8), nullable=True)
    #: The archive (MARK-4): ``pending`` (the first version is due), ``ok``, ``failed`` (``archive_error`` says why),
    #: ``full`` (the data folder is full, EC-8), ``local`` (home network, AC-12). ``archive_due_at``: a version is
    #: wanted then (the first one, "Jetzt archivieren", the next try after a failure); null: none is wanted.
    archive_state: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    archive_error: Mapped[str] = mapped_column(String(32), default="", server_default="")
    archive_due_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    archive_tries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: The entry has its own copy of the page's picture (``archive/<id>/preview.jpg``), made then.
    preview_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: MARK-28: the place in the list's own order, smallest first (``services/order.py``); new ones come on top.
    position: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    #: MARK-28 EC-7: the neighbours above and below when it went into the trash, "above,below" ("" for an edge).
    trash_place: Mapped[str] = mapped_column(String(48), default="", server_default="")
    #: MARK-27 AC-6: the preview is a picture the account uploaded; a fetch never replaces it.
    preview_own: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: A fetch for the entry runs since then (the page shows "läuft"); a start clears it (EC-9).
    running_since: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    running_browser: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The title a person gave it; null follows the page.
    own_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: MARK-35: the entry's colour and symbol as a list has them (``lists.color_or_none``, ``services/symbols``):
    #: a key of the palette, ``#rrggbb`` or "" for none; a lucide name of the ui kit's catalogue or "" for none. An
    #: entry from before carries neither (EC-8), nothing is inherited from the list.
    color: Mapped[str] = mapped_column(String(16), default="", server_default="")
    symbol: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: Who wrote the note last (MARK-9: "In der Notiz von <Person>"); null: nobody, or an account that is gone.
    note_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    fetch_state: Mapped[str] = mapped_column(String(16), default=PENDING, server_default=PENDING)
    fetch_tries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_fetch_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    fetched_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: The watchers of the list's defaults count (MARK-5 "Vorgabe"); off: the entry's own (``entry_watchers``).
    follows_default: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    #: The price the watcher read last (MARK-5), its text as the page wrote it.
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_text: Mapped[str] = mapped_column(String(64), default="", server_default="")
    #: Votes in favour (MARK-11); null: nobody voted.
    votes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: The page is dead (MARK-6).
    dead: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Whether "ungelesen" applies (MARK-29 EC-9): new entries yes, the ones from before that change count as read
    #: for everybody (the column came with a default of false).
    tracks_reads: Mapped[bool] = mapped_column(Boolean, default=True, server_default=false())
    #: Whether the page is still there (MARK-6): the next daily check, the failures in a row, since when it is dead
    #: and why, when it answered again after how long and whether its content changed, where it leads now, and a
    #: website that refuses (403/429).
    alive_due_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    alive_checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    fail_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fail_first_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    fail_last_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    fail_reason: Mapped[str] = mapped_column(String(32), default="", server_default="")
    dead_since: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    dead_reason: Mapped[str] = mapped_column(String(32), default="", server_default="")
    back_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    back_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    back_changed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    redirect_to: Mapped[str] = mapped_column(Text, default="", server_default="")
    alive_blocked: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: MARK-32 AC-9: the server does not reach the page, but a version came from the account's browser: "Nur aus dem
    #: Browser erreichbar" instead of dead or refused (``services/from_browser``).
    browser_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The last change sentence or state (MARK-5) and when.
    last_change: Mapped[str] = mapped_column(Text, default="", server_default="")
    last_change_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: The sentence of the last change as a key with values (MARK-5), worded by the page in its language.
    last_sentence: Mapped[Any] = mapped_column(JSON, nullable=True)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    #: Taken over by an import (MARK-15) and not yet answered nexmark: its page being dead at the first look tells
    #: nobody at once (EC-5); the first answer ends it.
    import_quiet: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    #: Saved, last changed or put into the trash by an AI program (MARK-17 AC-11): ``{"key": <key's name>,
    #: "approved_by": <name> or "", "at": <ISO moment>}``; null: by a person in nexmark.
    added_via: Mapped[Any] = mapped_column(JSON, nullable=True)
    changed_via: Mapped[Any] = mapped_column(JSON, nullable=True)
    deleted_via: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: Title, address, note and tags folded (``services/folding``) for the search in a list (MARK-3 AC-9).
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: The shown title as it sorts (``db.sort_key``).
    title_sort: Mapped[str] = mapped_column(Text, default="", server_default="")


class EntryWatcher(Base):
    __tablename__ = "entry_watchers"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    #: The spec as ``services/watch_spec`` keeps it.
    spec: Mapped[Any] = mapped_column(JSON, default=dict)
    #: ``watching``, ``changed``, ``target`` (the aim was reached), ``no_price`` (no single price, EC-2),
    #: ``area_missing`` (EC-1), ``blocked`` (EC-4).
    state: Mapped[str] = mapped_column(String(16), default="watching", server_default="watching")
    #: What the next check compares with (the last successful one, EC-5): the text without noise, the price, the
    #: words that were there, the file's checksum. ``base_set`` is off until the first check.
    base_set: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    base_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    base_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_words: Mapped[Any] = mapped_column(JSON, nullable=True, default=list)
    base_digest: Mapped[str] = mapped_column(String(64), default="", server_default="")
    #: The price read last, as the page wrote it ("1.240 € pro Woche"), with its number and currency.
    found_price: Mapped[Any] = mapped_column(JSON, nullable=True)
    last_check_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: The answer of the last check: ``{"key": ..., "values": {...}}`` (a sentence the page words) or an error.
    last_result: Mapped[Any] = mapped_column(JSON, nullable=True)
    last_ok: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    next_check_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    #: Asked to look now ("Jetzt prüfen", a changed watcher): the beat does not hold it back (EC-6).
    asked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Refusals in a row (403, 429); from 3 the watcher checks daily until the page answers again (EC-4).
    blocks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    blocked_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paused_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: The last change or aim reached and the last one that was to be told (at most one an hour, AC-11).
    last_event_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_notified_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_sentence: Mapped[Any] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, default=utcnow)


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fold: Mapped[str] = mapped_column(String(TAG_MAX * 4), unique=True)
    name: Mapped[str] = mapped_column(String(TAG_MAX * 4))


class EntryTag(Base):
    __tablename__ = "entry_tags"

    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
