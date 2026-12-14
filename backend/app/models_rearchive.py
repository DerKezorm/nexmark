"""Archiving again as a job (MARK-36): many entries get a new version one after the other, throttled, with progress,
and a job can be stopped at any time.

- ``rearchive_jobs``: one job. ``account_id`` started it; ``wide`` says whose entries it may reach: the operator's job
  over all entries of the server (all lists of accounts that are neither blocked nor deleted) or, without it, the
  lists the starter may edit (owner or "Bearbeiten"). ``scope`` names what it came from (``selection``, ``list``,
  ``all``, ``retry``), ``list_id`` the list of a ``list`` job, ``sublists`` whether its sublists came with it.
  ``state`` ``running``, ``done`` or ``ended``; an ended job says why in ``end_reason`` (``cancelled``, ``restored``,
  ``account``). ``closed``: the starter closed the bar of a finished job. ``source_id``: the job whose failed entries
  this one tries again (AC-12).
- ``rearchive_items``: one entry of a job, in the order it was added. ``state`` ``waiting``, ``made`` (a new version),
  ``failed`` (with ``reason``), ``skipped`` (with ``reason``: gone, no right, no address, home network) or
  ``cancelled`` (the job ended before it came to it). A waiting item of a running job is what the scheduler's duty
  "rearchive" fetches; nothing about it lives only in memory, so a restart goes on where it stood (AC-11).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, false
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

RUNNING = "running"
DONE = "done"
ENDED = "ended"

WAITING = "waiting"
MADE = "made"
FAILED = "failed"
SKIPPED = "skipped"
CANCELLED = "cancelled"

SCOPES = ("selection", "list", "all", "retry")
END_REASONS = ("cancelled", "restored", "account")


class RearchiveJob(Base):
    __tablename__ = "rearchive_jobs"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    wide: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    scope: Mapped[str] = mapped_column(String(12), default="selection")
    list_id: Mapped[int | None] = mapped_column(ForeignKey("lists.id", ondelete="SET NULL"), nullable=True)
    sublists: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str] = mapped_column(String(12), default=RUNNING, index=True)
    end_reason: Mapped[str] = mapped_column(String(12), default="", server_default="")
    closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class RearchiveItem(Base):
    __tablename__ = "rearchive_items"
    __table_args__ = (Index("rearchive_items_job_state", "job_id", "state"),
                      Index("rearchive_items_entry_state", "entry_id", "state"),
                      {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("rearchive_jobs.id", ondelete="CASCADE"))
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    state: Mapped[str] = mapped_column(String(12), default=WAITING)
    reason: Mapped[str] = mapped_column(String(40), default="", server_default="")
    done_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
