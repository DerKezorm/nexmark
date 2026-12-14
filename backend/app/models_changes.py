"""What each person has not seen yet (MARK-7): one row per person and event, made when the event is written for
everybody who has the entry's list then (its owner and every share). Seeing a change takes its row away; the trash
and a share taken back hide rows through the queries, without deleting them (EC-15)."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class UnseenEvent(Base):
    __tablename__ = "unseen_events"
    __table_args__ = (Index("ix_unseen_events_account_entry", "account_id", "entry_id"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("watch_events.id", ondelete="CASCADE"), primary_key=True)
    entry_id: Mapped[int] = mapped_column(Integer, ForeignKey("entries.id", ondelete="CASCADE"), index=True)
