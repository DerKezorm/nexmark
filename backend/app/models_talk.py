"""Votes and comments on entries of shared lists (MARK-11).

- ``entry_votes``: one vote per person and entry, ``+1`` ("Dafür") or ``-1`` ("Dagegen"). When the account goes for
  good the vote stays without a person ("ehemaliges Konto") and keeps counting (EC-3).
- ``entry_comments``: flat comments (no threads, D19) with their author (null: a deleted account), text, time and the
  time of the last change. They stay when the author leaves the list or loses it (EC-12) and while the list is not
  shared (hidden then, EC-13); they go with the entry. The search (MARK-9) finds them in shared lists.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

UP, DOWN = 1, -1


class EntryVote(Base):
    __tablename__ = "entry_votes"
    __table_args__ = (UniqueConstraint("entry_id", "account_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True,
                                                   index=True)
    value: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class EntryComment(Base):
    __tablename__ = "entry_comments"
    __table_args__ = (Index("ix_entry_comments_entry", "entry_id", "created_at"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True,
                                                  index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    #: The text as the search compares it (``folding.searchable``, MARK-9).
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    edited_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
