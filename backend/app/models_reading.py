"""Reading (MARK-26): the highlights in the reading view of a version.

- ``highlights``: a marked passage of one version, its colour and an optional note. It belongs to the entry like the
  note (everybody who sees the list sees it, owner and "Bearbeiten" change it) and stays with the version it was made
  in (AC-7). ``start``/``end`` are places in the text of all blocks of the version (``services/reader.flat``), the end
  not included; ``quote`` is the marked text as it was. A version with highlights keeps its text against the age
  limits (EC-4). It goes with its version or entry; ``by_id`` empty: an account that is gone (EC-8).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

COLORS = ("yellow", "green", "blue", "pink")
NOTE_MAX = 2000
QUOTE_MAX = 20_000


class Highlight(Base):
    __tablename__ = "highlights"
    __table_args__ = (Index("highlights_version_start", "version_id", "start"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(16), default="yellow")
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: ``quote`` and ``note`` folded for the search (``folding.searchable``).
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    by_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class EntryRead(Base):
    """An account opened an entry in nexmark (MARK-29 ``ist:ungelesen``, EC-9): its page, the reading view or its link
    from nexmark. One row per account and entry, the first time kept."""

    __tablename__ = "entry_reads"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True, index=True)
    read_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
