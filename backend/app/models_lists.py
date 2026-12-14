"""Lists (MARK-2): who owns them, who else may see them, and where each person keeps them in the sidebar.

- ``lists``: one row per list. Every account has one fixed list, its inbox (``inbox``): it cannot be deleted or
  renamed and stands first. A deleted list rests in the trash for 30 days (``deleted_at``), with everything in it,
  then it goes for good.
- ``list_shares``: who else may see a list, with ``read`` or ``edit``. The sharing of MARK-10 (module teilen) fills
  it; the owner never has a row.
- ``list_guest_links``: the link for guests of a list (MARK-12, module teilen): the hash of its token to find it, the
  token sealed with the server's key (the owner copies the same address again), its last day, its password as the
  module hashed it and its switches (``show_notes``). One per list at most.
- ``list_places``: per person and list, the place in the sidebar and the view the person chose (rows, tiles or
  masonry, MARK-33; empty follows the owner's default view, D16).

Lists nest (MARK-22): ``parent_id`` names the list a list lies in, always one of the same owner; the inbox neither
lies in one nor holds one; at most ``DEPTH_MOST`` levels. A list that went into the trash with the list above it
names that list in ``trashed_with``; it comes back with it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

READ = "read"
EDIT = "edit"
OWNER = "owner"
LEVELS = (READ, EDIT)

ROWS = "rows"
TILES = "tiles"
#: MARK-33: cards with the preview in its own shape, packed in columns.
MASONRY = "masonry"
VIEWS = (ROWS, TILES, MASONRY)

#: The twelve colours of the palette, by key, as nexnotes has them for its folders (finding T9); the page knows the same
#: keys (``frontend/src/lists/palette.ts``). Beside them a list may carry an own colour (``#rrggbb``) or none (``""``).
PALETTE: dict[str, str] = {
    "honey": "#f2c14e",
    "orange": "#fb923c",
    "red": "#fb7185",
    "berry": "#e36fd8",
    "violet": "#a78bfa",
    "blue": "#60a5fa",
    "sky": "#38bdf8",
    "teal": "#2dd4bf",
    "green": "#4ade80",
    "lime": "#a3e635",
    "gray": "#9a9aa8",
    "silver": "#d4d4d8",
}
#: Keys of the eight colours before T9 that the palette names otherwise; stored lists, backups and exports may still
#: carry them. Read as the palette's colour, never written again.
OLD_COLORS: dict[str, str] = {"amber": "honey", "grey": "gray"}
#: What a new list carries unless its owner picks otherwise: no colour, the bookmark.
DEFAULT_COLOR = ""
DEFAULT_SYMBOL = "bookmark"
INBOX_SYMBOL = "inbox"
#: How long a deleted list rests in the trash.
TRASH_DAYS = 30
NAME_MAX = 200
#: How many levels lists nest (MARK-22 EC-2): a list on top is level 1.
DEPTH_MOST = 5


class BookmarkList(Base):
    __tablename__ = "lists"
    __table_args__ = (
        # One inbox per account, also when two requests make it at once.
        Index("one_inbox_per_account", "owner_id", unique=True, sqlite_where=text("inbox = 1")),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    #: As typed, without blanks at the ends; the inbox has none (the page names it in its language).
    name: Mapped[str] = mapped_column(String(NAME_MAX), default="")
    color: Mapped[str] = mapped_column(String(16), default=DEFAULT_COLOR)
    symbol: Mapped[str] = mapped_column(String(32), default=DEFAULT_SYMBOL)
    inbox: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: What a person who chose nothing sees (AC-8); the owner sets it.
    default_view: Mapped[str] = mapped_column(String(8), default=ROWS, server_default=ROWS)
    #: The watchers every new entry gets (MARK-5 AC-7): a list of specs (``services/watch_spec``); empty: none.
    watch_defaults: Mapped[Any] = mapped_column(JSON, default=list)
    #: How many versions an entry keeps unless it says otherwise (MARK-4 AC-5): ``all``, ``50``, ``10``.
    keep_default: Mapped[str] = mapped_column(String(8), default="all", server_default="all")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    #: Went into the trash because its owner's account was deleted (EC-11); it comes back with the account.
    with_account: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The list this one lies in (MARK-22); null: on top.
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("lists.id", ondelete="SET NULL"), nullable=True,
                                                  index=True)
    #: Went into the trash together with this list above it (MARK-22 AC-7) and comes back with it.
    trashed_with: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ListShare(Base):
    __tablename__ = "list_shares"
    __table_args__ = (UniqueConstraint("list_id", "account_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(8), default=READ)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ListGuestLink(Base):
    __tablename__ = "list_guest_links"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    sealed: Mapped[str] = mapped_column(String(400), default="")
    since: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    expires_on: Mapped[str] = mapped_column(String(10), default="", server_default="")
    by_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(400), default="", server_default="")
    options: Mapped[Any] = mapped_column(JSON, default=dict)


class EntryGuestLink(Base):
    """The link for guests of one entry (MARK-31), the module teilen's like a list's. ``owner_id`` the owner of the
    entry's list when it was made: once another account owns the entry, the link has ended (EC-3)."""

    __tablename__ = "entry_guest_links"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), unique=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    sealed: Mapped[str] = mapped_column(String(400), default="")
    since: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    expires_on: Mapped[str] = mapped_column(String(10), default="", server_default="")
    by_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(400), default="", server_default="")
    options: Mapped[Any] = mapped_column(JSON, default=dict)


class ListPlace(Base):
    __tablename__ = "list_places"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), primary_key=True)
    #: The place in its section of the sidebar; null: after the placed ones, by age.
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: ``rows``, ``tiles``, ``masonry`` (MARK-33) or "" (the list's default view).
    view: Mapped[str] = mapped_column(String(8), default="", server_default="")

