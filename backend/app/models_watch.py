"""What the watchers found (MARK-5), for the views (MARK-7) and the notifications (MARK-8).

- ``watch_events``: one row per thing worth telling: a change (``change``), an aim reached (``target``: a price under
  the target, a word found), an area gone (``area_missing``); MARK-6 adds ``dead`` and ``back``. Each names its
  watcher, the sentence (a key with values the page words), the versions before and after, and whether it is to be
  told (``notify``: at most one an hour per watcher, MARK-5 AC-11; the rest wait for MARK-8's digest).
- ``topic``: what the event is about (MARK-7, MARK-8); ``area_set`` marks a chosen area in the history (MARK-7).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, false
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

CHANGE = "change"
TARGET = "target"
AREA_MISSING = "area_missing"
DEAD = "dead"
BACK = "back"
#: An area chosen or changed at a watcher (MARK-7: "area chosen" in the history); not a change, never told.
AREA_SET = "area_set"
KINDS = (CHANGE, TARGET, AREA_MISSING, DEAD, BACK, AREA_SET)
#: What an event is about, for the filters of MARK-7 and the beats of MARK-8: a price, a word, any change, the page.
TOPICS = ("price", "word", "any", "dead")


class WatchEvent(Base):
    __tablename__ = "watch_events"
    __table_args__ = (
        Index("ix_watch_events_entry_at", "entry_id", "created_at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    #: Null for what concerns the page, not one watcher (MARK-6).
    watcher_id: Mapped[int | None] = mapped_column(ForeignKey("entry_watchers.id", ondelete="SET NULL"),
                                                   nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    sentence: Mapped[Any] = mapped_column(JSON, default=dict)
    version_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notify: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: ``TOPICS``; "" for ``area_set`` (MARK-7 fills it when the event is written).
    topic: Mapped[str] = mapped_column(String(8), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
