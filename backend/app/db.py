"""SQLite connection and the addition of new columns at start.

There is no Alembic. New tables come from ``create_all``, new columns from ``_add_missing_columns``.
Renaming or dropping never happens automatically. One rebuild exists: a table of nexmark's own (``NEVER_AGAIN``) that an
older version made without ``AUTOINCREMENT``, or with a column required that may now stay empty, is copied once into
one as the model has it (``_count_on``), rows and numbers unchanged.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable, Iterator
from enum import Enum
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from . import (
    models_accounts,  # noqa: F401  (its tables belong to the schema of every start)
    models_archive,  # noqa: F401  (the archive of pages, MARK-4)
    models_changes,  # noqa: F401  (what each person has not seen, MARK-7)
    models_entries,  # noqa: F401  (entries, MARK-3)
    models_extension,  # noqa: F401  (the browser extension, MARK-13)
    models_feeds,  # noqa: F401  (feed subscriptions, MARK-30)
    models_home,  # noqa: F401  (pinning and the home page, MARK-21)
    models_lists,  # noqa: F401  (lists, MARK-2)
    models_mcp,  # noqa: F401  (MCP keys and the AI tools, MARK-17)
    models_notify,  # noqa: F401  (notifications, MARK-8)
    models_reading,  # noqa: F401  (highlights in the reading view, MARK-26)
    models_rearchive,  # noqa: F401  (archiving again as a job, MARK-36)
    models_search,  # noqa: F401  (the search over the page text, MARK-9)
    models_talk,  # noqa: F401  (votes and comments, MARK-11)
    models_transfer,  # noqa: F401  (imports and exports, MARK-15, MARK-16)
    models_watch,  # noqa: F401  (what the watchers found, MARK-5)
)
from .config import get_settings
from .models import Base
from .services.storage import check_data_dir, named_data_dir

logger = logging.getLogger("nexmark.db")

_settings = get_settings()
check_data_dir(_settings.data_dir, named=named_data_dir())

#: How long a write waits for another one to finish. Every writer keeps its transactions short; this is the margin
#: for a slow disk, not a wait anybody should see.
BUSY_SECONDS = 15

# No pool with an upper bound: with the default pool the sixteenth concurrent request would block the event
# loop waiting for a connection. Opening a SQLite connection costs a fraction of a millisecond.
engine = create_engine(
    f"sqlite:///{_settings.database_path}",
    connect_args={"check_same_thread": False, "timeout": BUSY_SECONDS},
    poolclass=NullPool,
    # A failed statement names its values in the exception, and exceptions reach the log: never names of files or
    # hashes.
    hide_parameters=True,
)


@event.listens_for(engine, "connect")
def _pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute(f"PRAGMA busy_timeout={BUSY_SECONDS * 1000}")
    cursor.execute("PRAGMA synchronous=NORMAL")
    # What a row held is overwritten when it goes: a deleted entry leaves no plain text behind in
    # free pages of the file.
    cursor.execute("PRAGMA secure_delete=ON")
    cursor.close()
    # SQLite's own lower() and LIKE fold only ASCII: "Ä" never met "ä". This folds like ``paths.fold``.
    dbapi_connection.create_function("nx_fold", 1, _fold, deterministic=True)
    dbapi_connection.create_function("nx_sort", 1, _sort, deterministic=True)


def _fold(value: Any) -> str | None:
    return None if value is None else unicodedata.normalize("NFC", str(value)).casefold()


#: A run of digits, compared by its value.
_DIGITS = re.compile(r"\d+")


def sort_key(value: str) -> str:
    """A text as a reader sorts it: case and accents only break ties (`Ärger` with the A, not after `Zodiac`), and
    numbers as numbers (`Topic 2` before `Topic 10`, review P4.15)."""
    folded = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char)).replace("ß", "ss")
    natural = _DIGITS.sub(lambda found: found.group().zfill(20), plain)
    return f"{natural}\x00{value.casefold()}"


def _sort(value: Any) -> str | None:
    return None if value is None else sort_key(str(value))


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


#: nexmark's own tables with a number for a key (lists, entries, watchers, versions, comments ... from MARK-2 on): each
#: feature adds the names of its tables here. Every one is made with ``sqlite_autoincrement`` (a test checks it), so a
#: number once used is never handed out again: without it SQLite gives the number of a deleted highest row once more,
#: and an old link ``/lists/<id>`` or a stored picture would open something else. The tables of the frame (accounts,
#: sessions: the modules' scheme) are not in it.
NEVER_AGAIN: list[str] = ["lists", "list_shares", "entries", "entry_watchers", "tags", "versions", "watch_events",
                         "notify_items", "notify_sends", "search_rows", "list_guest_links", "entry_votes",
                         "entry_comments", "imports", "exports", "api_keys", "mcp_requests", "highlights", "feeds",
                         "entry_guest_links", "rearchive_jobs", "rearchive_items"]
#: Steps that belong to a column a newer version added (``table.column``): each runs once, at the start that added
#: the column, with a connection inside one transaction (the features register theirs, e.g. MARK-4, MARK-5).
MIGRATIONS: dict[str, Callable[[Any], None]] = {}


def init_db() -> None:
    Base.metadata.create_all(engine)
    added = _add_missing_columns()
    _count_on()
    steps = [MIGRATIONS[name] for name in added if name in MIGRATIONS]
    if steps:
        with engine.begin() as connection:
            for step in steps:
                step(connection)
    # create_all makes the indexes of new tables only; one added to an existing table comes here.
    for table in Base.metadata.sorted_tables:
        for table_index in table.indexes:
            table_index.create(engine, checkfirst=True)
    # What the shared account module needs of a database of an older version (only adding).
    from .services import konten_wanderung

    konten_wanderung.run(engine, added=added)


def _counts_on(sql: str | None) -> bool:
    return bool(sql) and "AUTOINCREMENT" in str(sql).upper()


def _loosened(connection: Any, name: str) -> bool:
    """Whether the model lets a column of the table stay empty that the table on disk still requires: SQLite cannot
    change that in place."""
    table = Base.metadata.tables[name]
    required = {row[1] for row in connection.execute(text(f'PRAGMA table_info("{name}")')).all() if row[3]}
    return any(column.nullable and not column.primary_key and column.name in required for column in table.columns)


def _count_on() -> None:
    """Rebuilds the tables of ``NEVER_AGAIN`` that an older version made without ``AUTOINCREMENT`` or with a column
    required that may now stay empty: the same rows under the same numbers, and from then on no number twice. The way
    SQLite describes for a change of a table (https://sqlite.org/lang_altertable.html#otheralter): foreign keys off, a
    new table, the rows copied, the old one dropped, the new one renamed, the keys checked. A backup first."""
    with engine.connect() as connection:
        found = dict(connection.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'table'")).all())
        stale = [name for name in NEVER_AGAIN
                 if name in found and (not _counts_on(found[name]) or _loosened(connection, name))]
    if not stale:
        return
    from sqlalchemy.schema import CreateTable

    from .services import backups

    backups.create(kind=backups.UPDATE, note="before rebuilding tables")
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN")
        for name in stale:
            table = Base.metadata.tables[name]
            have = {row[1] for row in cursor.execute(f'PRAGMA table_info("{name}")').fetchall()}
            columns = ", ".join(f'"{column.name}"' for column in table.columns if column.name in have)
            made = str(CreateTable(table).compile(dialect=engine.dialect)).strip()
            made = made.replace(f"CREATE TABLE {name} (", f'CREATE TABLE "_new_{name}" (', 1)
            cursor.execute(made)
            copy = f'INSERT INTO "_new_{name}" ({columns}) SELECT {columns} FROM "{name}"'  # noqa: S608  (own tables)
            cursor.execute(copy)
            cursor.execute(f'DROP TABLE "{name}"')
            cursor.execute(f'ALTER TABLE "_new_{name}" RENAME TO "{name}"')
        broken = cursor.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise RuntimeError(f"Foreign keys broken after the rebuild: {len(broken)}")
        cursor.execute("COMMIT")
        logger.info("Rebuilt tables count=%d", len(stale))
    except Exception:
        raw.rollback()
        raise
    finally:
        cursor = raw.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        raw.close()


def _sql_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, Enum):
        value = value.value
    return "'" + str(value).replace("'", "''") + "'"


def start_value(column: Any) -> str | None:
    """The SQL of the value the rows already there get when ``column`` is added to their table, or None. The
    ``server_default`` first: it is what a table made new holds, and it can be a list or an expression a Python
    default (``default=list``, a function) cannot be written as (MARK-32 review B1). A plain Python value after it."""
    if column.server_default is not None:
        given = column.server_default.arg
        if isinstance(given, str):
            return _sql_literal(given)
        return str(given.compile(dialect=engine.dialect, compile_kwargs={"literal_binds": True}))
    if column.default is not None and getattr(column.default, "is_scalar", False):
        return _sql_literal(column.default.arg)
    return None


def _add_missing_columns() -> list[str]:
    """Adds the columns a newer version brings, with their defaults; answers which (``table.column``), so that a
    migration that belongs to a column runs exactly once, at the start that made it."""
    inspector = inspect(engine)
    missing = [
        column
        for table in Base.metadata.sorted_tables
        if inspector.has_table(table.name)
        for column in table.columns
        if column.name not in {existing["name"] for existing in inspector.get_columns(table.name)}
    ]
    if missing:
        # A schema change is the moment a backup is worth most: the way back if the new version goes wrong.
        from .services import backups

        backups.create(kind=backups.UPDATE, note="before adding columns")
    added: list[str] = []
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                default = start_value(column)
                if not column.nullable and default is None:
                    raise RuntimeError(
                        f"Column {table.name}.{column.name} is required but has no default. "
                        "Give it a server_default before starting."
                    )
                column_type = column.type.compile(dialect=engine.dialect)
                statement = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {column_type}'
                if default is not None:
                    statement += f" DEFAULT {default}"
                connection.execute(text(statement))
                logger.info("Added column name=%s", f"{table.name}.{column.name}")
                added.append(f"{table.name}.{column.name}")
    return added
