"""Pinning and the home page (MARK-21).

- ``entry_pins``: an entry one account pinned, and when; personal, also in shared lists and with "Lesen" (AC-2). It
  stays while the entry moves or lies in the trash (EC-1, EC-4) and goes with the entry or the account (EC-7).
- ``home_layouts``: the sections of an account's home page in their order, as JSON: ``pinned``, ``changed``,
  ``recent`` and ``list:<id>`` (B405). No row: the default (AC-4).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow


class EntryPin(Base):
    __tablename__ = "entry_pins"
    __table_args__ = (UniqueConstraint("account_id", "entry_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    pinned_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class HomeLayout(Base):
    __tablename__ = "home_layouts"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    sections: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)
