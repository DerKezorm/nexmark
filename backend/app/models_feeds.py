"""Feeds (MARK-30): RSS and Atom feeds an account subscribed to, and what each one already brought.

- ``feeds``: one subscription of one account. Its articles land as entries in ``list_id`` (null: the list went for
  good, "Liste gibt es nicht mehr"). ``every`` is the beat in hours (1, 6, 24); ``next_at`` when it is due, set after
  each pull, so a server that was off pulls once and not once for every beat it missed (EC-6). ``state`` ``ok`` or
  ``error`` with ``error``; ``failures`` counts the failed pulls in a row (from 5 on daily, EC-2). ``url`` follows a
  permanent redirect (EC-11).
- ``feed_items``: the keys (``urls.key``) of the articles a feed already made into entries, so a deleted one never
  comes back (AC-4). Without a number of its own: the feed and the key are the key.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

EVERY_HOURS = (1, 6, 24)
NAME_MAX = 200


class Feed(Base):
    __tablename__ = "feeds"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    list_id: Mapped[int | None] = mapped_column(ForeignKey("lists.id", ondelete="SET NULL"), nullable=True, index=True)
    url: Mapped[str] = mapped_column(String(2048))
    name: Mapped[str] = mapped_column(String(NAME_MAX), default="")
    every: Mapped[int] = mapped_column(Integer, default=6)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[str] = mapped_column(String(12), default="new")
    error: Mapped[str] = mapped_column(String(40), default="")
    failures: Mapped[int] = mapped_column(Integer, default=0)
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    next_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
    new_last: Mapped[int] = mapped_column(Integer, default=0)
    new_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class FeedItem(Base):
    __tablename__ = "feed_items"

    feed_id: Mapped[int] = mapped_column(ForeignKey("feeds.id", ondelete="CASCADE"), primary_key=True)
    url_key: Mapped[str] = mapped_column(String(2048), primary_key=True)
