"""Notifications (MARK-8): what each person set for a list and an entry, the notices waiting for their moment and
what goes out on each way.

- ``notify_lists``: a person's beat per kind for one list (``price``, ``word``, ``dead``, ``any``: ``now``,
  ``daily``, ``weekly``, ``off``), its ways (null: those of the account) and bundling. No row: the defaults.
- ``notify_entries``: a person's own beat for one entry (null: the list's), through the quiet hours or not, and mail
  ended from the mail's footer.
- ``notify_items``: one event (or, MARK-11, one comment that mentions the person) for one person, waiting until it
  is due (at once, at the end of the quiet hours, at the daily or weekly moment). Written by the hook of the event,
  read by the notify duty.
- ``notify_sends``: one notice on one way (a single one, a bundle, the daily or the weekly one) with the items it
  names; tried again every 15 minutes while its way fails.

The account's ways, quiet hours and moments stand in ``accounts.preferences["notify"]`` (``services/notify.py``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

BEATS = ("now", "daily", "weekly", "off")
KINDS = ("price", "word", "dead", "any")
WAYS = ("mail", "ntfy", "nexsift")
WAITING, DONE, DROPPED, SENT = "waiting", "done", "dropped", "sent"


class NotifyList(Base):
    __tablename__ = "notify_lists"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), primary_key=True, index=True)
    beats: Mapped[Any] = mapped_column(JSON, default=dict)
    ways: Mapped[Any] = mapped_column(JSON, nullable=True)
    bundle: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class NotifyEntry(Base):
    __tablename__ = "notify_entries"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True, index=True)
    beat: Mapped[str | None] = mapped_column(String(8), nullable=True)
    quiet_through: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    mail_off: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class NotifyItem(Base):
    __tablename__ = "notify_items"
    __table_args__ = (
        Index("ix_notify_items_due", "state", "due_at"),
        Index("ix_notify_items_account", "account_id", "state"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    #: What the notice is about: an event of a watcher, or (MARK-11) a comment that mentions the person.
    event_id: Mapped[int | None] = mapped_column(ForeignKey("watch_events.id", ondelete="CASCADE"), index=True,
                                                 nullable=True)
    comment_id: Mapped[int | None] = mapped_column(ForeignKey("entry_comments.id", ondelete="CASCADE"), index=True,
                                                   nullable=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    list_id: Mapped[int] = mapped_column(Integer)
    beat: Mapped[str] = mapped_column(String(8))
    due_at: Mapped[datetime] = mapped_column(UtcDateTime)
    #: Held back (quiet hours, too many in an hour): goes out gathered with the others held then.
    deferred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    state: Mapped[str] = mapped_column(String(8), default=WAITING)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class NotifySend(Base):
    __tablename__ = "notify_sends"
    __table_args__ = (
        Index("ix_notify_sends_due", "state", "next_at"),
        Index("ix_notify_sends_account_way", "account_id", "way", "state"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    way: Mapped[str] = mapped_column(String(8))
    #: ``one``, ``bundle``, ``daily``, ``weekly``.
    form: Mapped[str] = mapped_column(String(8))
    items: Mapped[Any] = mapped_column(JSON, default=list)
    #: The moment the notice is about (the daily or weekly one), for the window of new entries of others.
    since: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    deferred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    state: Mapped[str] = mapped_column(String(8), default=WAITING)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    failing_since: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="", server_default="")
    key: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
