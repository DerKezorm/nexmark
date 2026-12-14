"""Links in and out (MARK-15 import, MARK-16 export): one row per import and per export, each worked off in the
background (``services/transfer_worker.py``).

- ``imports``: a file that was uploaded (browser bookmarks, a Linkwarden export, a nexmark ZIP) or a Linkwarden server
  read directly. It goes ``reading`` → ``read`` (the summary for the page) → ``running`` (worked off in pieces, ``done``
  counts the items taken so far) → ``done``; or ``failed`` with a code. The items themselves wait in
  ``<data_dir>/transfer/imports/<id>/items.json``, the uploaded file beside them; both go with the row.
- ``exports``: one file the account asked for (HTML, ZIP with JSON, CSV). It goes ``waiting`` → ``running`` → ``done``
  (the file under ``<data_dir>/transfer/exports/<id>/``, ready for seven days) → ``expired`` (the file is gone, the row
  stays to say so); or ``failed`` (a restart in the middle, a full disk). A file is written as ``.part`` and only named
  when it is whole, so a half one is never offered.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

#: Where the items come from.
BOOKMARKS = "bookmarks"
LINKWARDEN = "linkwarden"
LINKWARDEN_SERVER = "linkwarden_server"
NEXMARK = "nexmark"
#: MARK-23
POCKET = "pocket"
WALLABAG = "wallabag"
OMNIVORE = "omnivore"
SOURCES = (BOOKMARKS, LINKWARDEN, LINKWARDEN_SERVER, NEXMARK, POCKET, WALLABAG, OMNIVORE)

READING = "reading"
READ = "read"
RUNNING = "running"
DONE = "done"
FAILED = "failed"
STATES = (READING, READ, RUNNING, DONE, FAILED)


class ImportJob(Base):
    __tablename__ = "imports"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(24))
    #: The name of the uploaded file as the browser gave it (shown, never used as a path), or the server's address.
    file_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    state: Mapped[str] = mapped_column(String(16), default=READING, server_default=READING, index=True)
    #: Why it failed (``not_bookmarks``, ``empty``, ``zip_newer``, ``lw_key`` …), for the page's sentence.
    error: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: What reading found: the collections with their numbers, known and unusable links, tags, archive sizes.
    summary: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: What the person chose: the target of each collection, what comes along, the watchers.
    plan: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: The collection's key → the list it goes to, fixed at the start (new lists made then).
    targets: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: How many items there are and how many are worked off: a restart goes on from ``done`` (EC-9).
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: What came of it: lists made and used, entries made, skipped by reason with examples (AC-3).
    result: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: A Linkwarden server read directly: its address and the key, sealed, only while the import lasts (AC-10).
    server_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    server_key: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


#: The formats of an export (MARK-16 AC-1).
HTML = "html"
ZIP = "zip"
CSV = "csv"
FORMATS = (HTML, ZIP, CSV)

WAITING = "waiting"
EXPIRED = "expired"
EXPORT_STATES = (WAITING, RUNNING, DONE, FAILED, EXPIRED)


class ExportJob(Base):
    __tablename__ = "exports"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    format: Mapped[str] = mapped_column(String(8))
    #: Which lists: ``own`` (all own lists) or the number of one list; ``shared``: lists shared with the account too.
    lists: Mapped[str] = mapped_column(String(24), default="own", server_default="own")
    shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Only for the ZIP: the screenshots of the versions, the archived copies (PDFs, pictures) of the pages (AC-6).
    shots: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    copies: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    state: Mapped[str] = mapped_column(String(16), default=WAITING, server_default=WAITING, index=True)
    #: Why it failed: ``interrupted`` (a restart), ``no_space`` (the disk was full), ``failed``.
    error: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: The file's name for the download (never a path the person chose) and its size.
    file_name: Mapped[str] = mapped_column(String(128), default="", server_default="")
    size: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    entries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: MARK-27 AC-9: entries without an address the bookmark file leaves out.
    left_out: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: Whether the mail "Export fertig" went out (AC-8).
    mailed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    #: Seven days after it was finished (AC-7).
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, index=True)
