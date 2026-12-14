"""The search over the archived page text (MARK-9).

The text of every version lies folded in a full-text index of SQLite (``search_index``, FTS5 with trigrams, made by
``services/search.ensure``: a virtual table is no model). These tables tie its rows to versions and entries:

- ``search_rows``: one row per indexed version; its ``id`` is the row's number in ``search_index``. The search always
  joins the version and the entry, so a version gone (MARK-4, MARK-18) or an entry in the trash never shows, even
  before the clean-up took its row away.
- ``search_state``: one row, the highest version number already looked at (``upto``): version numbers never come
  again (``AUTOINCREMENT``), so everything above it still has to be indexed.
"""

from __future__ import annotations

from sqlalchemy import Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class SearchRow(Base):
    __tablename__ = "search_rows"
    __table_args__ = (Index("search_rows_version", "version_id", unique=True), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(Integer)
    entry_id: Mapped[int] = mapped_column(Integer, index=True)


class SearchState(Base):
    __tablename__ = "search_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    upto: Mapped[int] = mapped_column(Integer, default=0)
