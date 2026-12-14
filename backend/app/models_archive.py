"""The archive of pages (MARK-4): every version of an entry's page with its text, screenshot or file.

- ``versions``: one row per version. The text lies here (the search of MARK-9 and the comparison of MARK-7 read it),
  the files in ``<data_dir>/archive/<entry id>/<folder>/``: ``shot.jpg`` (the whole page, at most ``SHOT_MOST`` high),
  ``boxes.json`` (where the blocks of the page lie, for choosing an area by a click into the screenshot, MARK-5) and,
  for a PDF or a picture, ``file.<ending>``; from the page browser also ``page.pdf`` and ``page.html`` (MARK-24). A
  version is written files first, row second: a version without its row is swept away at the next start, a row never
  points to half a folder.
- ``check_days``: how many pages the server fetched per day and how many failed (the numbers of MARK-18 AC-5).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow

#: Why a version was made.
FIRST = "first"
MANUAL = "manual"
CHANGE = "change"
COPY = "copy"
#: MARK-27 AC-5: a file the account uploaded.
UPLOAD = "upload"
#: MARK-32 AC-5: the visible part and the HTML of the page as the account's own browser showed it.
BROWSER = "browser"
REASONS = (FIRST, MANUAL, CHANGE, COPY, UPLOAD, BROWSER)

PAGE = "page"
PDF = "pdf"
IMAGE = "image"
KINDS = (PAGE, PDF, IMAGE)

#: The screenshot's width and its greatest height in CSS pixels (EC-3); longer pages are cut there.
SHOT_WIDTH = 1280
SHOT_MOST = 16000
#: The most text a version keeps.
TEXT_MOST = 500_000


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (Index("versions_entry_made", "entry_id", "created_at"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    reason: Mapped[str] = mapped_column(String(16), default=FIRST)
    kind: Mapped[str] = mapped_column(String(8), default=PAGE)
    #: The folder under ``archive/<entry id>/``.
    folder: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: The text or the file, as a sha256: whether two versions hold the same.
    digest: Mapped[str] = mapped_column(String(64), default="", server_default="")
    title: Mapped[str] = mapped_column(Text, default="", server_default="")
    #: Where the page was after its redirects.
    final_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    via_browser: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The screenshot (``shot.jpg``): its size in bytes (0: none), whether it was cut at ``SHOT_MOST`` (EC-3), its
    #: pixel size, and why there is none (``browser_missing``, ``browser_off``, ``browser_failed``).
    shot_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    shot_cut: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    shot_width: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    shot_height: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    shot_missing: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: A PDF or a picture: the file's name in the folder, its type and size.
    file_name: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: MARK-27 AC-3: the name of an uploaded file, for "Herunterladen".
    upload_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    file_type: Mapped[str] = mapped_column(String(64), default="", server_default="")
    file_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: MARK-24: the page as a PDF (``page.pdf``) and as one HTML file (``page.html``): their sizes (0: none) and why
    #: one is missing (``too_large``, ``failed``; empty: not asked for). They go with the screenshot (``shot_dropped``).
    pdf_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    html_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pdf_missing: Mapped[str] = mapped_column(String(32), default="", server_default="")
    html_missing: Mapped[str] = mapped_column(String(32), default="", server_default="")
    #: Gone by the age limits of the server (MARK-18): the screenshot or file, the text.
    shot_dropped: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    text_dropped: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: MARK-34 AC-5: the HTML copy holds an outline the reading view shows though the text is short (decided when the
    #: version is written, ``services/click``). Versions of before: false, as they were judged by their text only.
    outline: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: What made it, when a watcher did (MARK-5): the watcher and its sentence (``services/sentences``).
    watcher_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sentence: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: The text of each watched area at the time (``{selector: text}``), for comparing only the area (MARK-7).
    areas: Mapped[Any] = mapped_column(JSON, nullable=True)
    #: What the page said of its price beside its text (``prices.Facts.stored``: the shop's offer, the currency, the
    #: struck amounts), so a newly chosen area is read on this version at once (MARK-5 AC-20).
    offers: Mapped[Any] = mapped_column(JSON, nullable=True)


class CheckDay(Base):
    __tablename__ = "check_days"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    checks: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
