"""The search (MARK-9): over all lists an account sees, in title, address, note, tags, comments and the archived text
of every version kept.

**How texts compare** (EC-2, EC-4): as ``services/folding`` folds them. A text holds its folded and its bare form
(``folding.searchable``), the word is looked for in its folded and its bare form (``folding.terms``); so "Grosse"
finds "Größe", "Größe" finds "Grosse", "ae" finds "ä" and the other way round, and
``%``, ``*``, quotes are text. Blanks at the ends do not count, runs of blanks inside count as one, an empty word
does not search.

**Where it looks:**

- Title, address, note and tags of an entry: its ``search_text`` (MARK-3), with ``LIKE``.
- The text of the versions: a full-text index of SQLite (``search_index``, FTS5 with trigrams, contentless), one row
  per version (``models_search.SearchRow``). A phrase in a trigram index finds parts of words, so "sauna" finds
  "Fass-Sauna" as well; it needs three letters, a shorter word leaves the page text out. The search always joins the
  version (its text not dropped, MARK-18) and the entry (not in the trash, in a list the account sees): a version gone
  (EC-8), the trash (EC-7) and a list no longer shared (EC-3) are out at once, before the tidying takes their rows.
- Comments (MARK-11): ``COMMENTS``, see there.

**Keeping the index current:** a new version goes in with its own transaction (``archive.ON_VERSION``). Versions
made another way (a copy, a restore, an older version of nexmark: the migration) come through the mark
``search_state.upto``: version numbers are never handed out twice, so every version above it still waits. The job
"search-index" takes them every minute in pieces (and right after the start, for a big archive in the background);
a search takes up to ``CATCH_UP_SEARCH`` of them first. While some wait the answer says ``building``. The job also
takes away rows of versions gone. The index is never in a backup and is built again after a restore.

**Operators** (MARK-29, ``search_ops``): the line is cut into words, word groups in quotation marks and operators
(``tag:``, ``liste:``, ``site:``, ``ist:``, ``hat:``, ``vor:``, ``nach:``, German and English), each may be negated
with a minus. Everything holds at once: each word is its own condition (``clause``), a negated one is the condition
turned round, the operators narrow the entries that may be searched (``_operators``), before the words look. The
places of a hit are shown for the first word searched for; a line of operators only has no places, newest first.

**The answer** (``search``): entries, not places (EC-9), the best first: a find in title, address, note or tags, then
in a comment, then only in the page text, each newest first; ``PAGE`` per page. Each entry brings its first place with
an excerpt and how many there are; ``places`` gives all of them (up to ``PLACES_MOST``).
"""

from __future__ import annotations

import logging
import sqlite3
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import (
    Select,
    and_,
    case,
    column,
    exists,
    false,
    func,
    literal,
    literal_column,
    or_,
    select,
    table,
    text,
)
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from .. import clock
from ..db import MIGRATIONS, SessionLocal
from ..errors import error
from ..models import Account
from ..models_archive import Version
from ..models_entries import Entry, EntryTag, EntryWatcher, Tag
from ..models_home import EntryPin
from ..models_lists import BookmarkList
from ..models_reading import Highlight
from ..models_search import SearchRow, SearchState
from . import archive, backup_hooks, changes, cleanup, entries, lists, reads, search_ops
from .folding import fold, locate, searchable, spans, squeeze, terms
from .search_ops import Token

logger = logging.getLogger("nexmark.search")

#: Entries per page of the answer (EC-6).
PAGE = 20
#: Places shown per entry at most ("N weitere Treffer zeigen", EC-9).
PLACES_MOST = 50
#: A word needs this many letters (folded) to search the page text: the trigram index cannot find less.
TEXT_LEAST = 3
#: How many waiting versions a search indexes itself before it answers; the job takes the rest.
CATCH_UP_SEARCH = 200
#: How many versions the job indexes per transaction (short writes, the app keeps answering).
CATCH_UP_PIECE = 500
#: The length of an excerpt around the word: before and after it.
BEFORE = 60
AFTER = 140
#: How many places in one version the page of the entry marks at most (AC-7).
VERSION_PLACES_MOST = 20
#: Places counted in one version at most; past it the answer says ``more`` ("mehr als 10.000-mal").
VERSION_COUNT_MOST = 10_000

FOUND_IN = ("all", "text", "title", "comment")
STATES = ("any", "changed", "dead", "unwatched")

INDEX = "search_index"
_CREATE = (f"CREATE VIRTUAL TABLE IF NOT EXISTS {INDEX} USING fts5(body, tokenize='trigram', content='', "
           "contentless_delete=1)")


# --- Comments (MARK-11) ----------------------------------------------------------------------------------------------


@dataclass
class Found:
    """A comment that holds the word: the entry, the comment's text, who wrote it (``person_id`` None: an account that
    is gone, "ehemaliges Konto"), when, and anything the feature wants back (``ref``, e.g. the comment's number)."""

    entry_id: int
    text: str
    person_id: int | None
    at: datetime | None = None
    ref: Any = None
    #: Where it was found: a comment (MARK-11) or a highlight with its note (MARK-26, only for "Überall").
    place: str = "comment"


@dataclass
class Query:
    """The word as searched: ``text`` squeezed, ``folded``, ``forms`` (folded and bare, ``folding.terms``);
    ``where(column)`` is the condition on a column that holds ``folding.searchable`` text, ``matches(text)`` tells it
    for a text in Python."""

    text: str
    folded: str = field(init=False)
    forms: list[str] = field(init=False)

    def __post_init__(self) -> None:
        self.text = squeeze(self.text)
        self.folded = fold(self.text)
        self.forms = terms(self.text)

    def __bool__(self) -> bool:
        return bool(self.folded)

    @property
    def patterns(self) -> list[str]:
        return ["%" + form.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                for form in self.forms]

    @property
    def pattern(self) -> str:
        return self.patterns[0]

    def where(self, column: Any) -> ColumnElement[bool]:
        return or_(*(column.like(pattern, escape="\\") for pattern in self.patterns))

    def matches(self, value: str | None) -> bool:
        return bool(value) and locate(value or "", self.text) is not None

    @property
    def phrase(self) -> str | None:
        """The FTS expression for the page text (each form a phrase), or None for a word too short."""
        if len(self.folded) < TEXT_LEAST:
            return None
        return " OR ".join('"' + form.replace('"', '""') + '"' for form in self.forms if len(form) >= TEXT_LEAST)


#: The comments' door: each function gets the session, the word and ``among`` (a select of the entry ids that may be
#: searched: lists the account sees, not in the trash, the filters list, tag and state) and answers the comments that
#: hold the word (``query.where(column)`` on a column with ``folding.searchable`` text, or ``query.matches``). MARK-11
#: adds its function here. Comments count only for "Überall" and "Kommentar" (AC-6).
COMMENTS: list[Callable[[Session, Query, Select], list[Found]]] = []


# --- The index ------------------------------------------------------------------------------------------------------


def _has_index(db: Session) -> bool:
    return db.scalar(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"), {"name": INDEX}) is not None


def ensure(db: Session) -> None:
    """The index table and the mark exist (a virtual table is no model, ``create_all`` does not make it)."""
    if not _has_index(db):
        db.execute(text(_CREATE))
    if db.get(SearchState, 1) is None:
        db.add(SearchState(id=1, upto=0))
        db.flush()


def body(value: str) -> str:
    """What the index holds of a text: squeezed, folded and bare."""
    return searchable(squeeze(value))


def _put(db: Session, version_id: int, entry_id: int, value: str) -> None:
    if db.scalar(select(SearchRow.id).where(SearchRow.version_id == version_id)) is not None:
        return
    row = SearchRow(version_id=version_id, entry_id=entry_id)
    db.add(row)
    db.flush()
    db.execute(text(f"INSERT INTO {INDEX}(rowid, body) VALUES (:id, :body)"), {"id": row.id, "body": body(value)})  # noqa: S608 (a constant name)


def index_version(db: Session, entry: Entry, version: Version) -> None:
    """A new version into the index, in the transaction that made it (``archive.ON_VERSION``)."""
    try:
        ensure(db)
        if version.text and not version.text_dropped:
            _put(db, version.id, entry.id, version.text)
    except Exception:
        # The search must never keep a version from being saved: the job takes it later.
        logger.exception("A version could not go into the search entry=%s version=%s", entry.id, version.id)


def waiting(db: Session) -> bool:
    """Whether versions still wait for the index."""
    state = db.get(SearchState, 1)
    newest = db.scalar(select(func.max(Version.id))) or 0
    return newest > (state.upto if state else 0)


def catch_up(db: Session, most: int | None = None) -> int:
    """Indexes the versions above the mark, up to ``most`` (all of them when None), in pieces; answers how many were
    looked at. Each piece holds the write lock first, so it reads what is committed."""
    done = 0
    while most is None or done < most:
        piece = CATCH_UP_PIECE if most is None else min(CATCH_UP_PIECE, most - done)
        ensure(db)
        db.execute(text("UPDATE search_state SET upto = upto WHERE id = 1"))
        upto = db.scalar(select(SearchState.upto).where(SearchState.id == 1)) or 0
        found = db.execute(select(Version.id, Version.entry_id, Version.text, Version.text_dropped)
                           .where(Version.id > upto).order_by(Version.id).limit(piece)).all()
        if not found:
            db.commit()
            break
        for version_id, entry_id, value, dropped in found:
            if value and not dropped:
                _put(db, version_id, entry_id, value)
        db.execute(text("UPDATE search_state SET upto = :upto WHERE id = 1"), {"upto": found[-1][0]})
        db.commit()
        done += len(found)
        if len(found) < piece:
            break
    return done


def _drop_rows(db: Session, ids: list[int]) -> None:
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        marks = ",".join(str(int(number)) for number in part)
        db.execute(text(f"DELETE FROM {INDEX} WHERE rowid IN ({marks})"))  # noqa: S608 (numbers only)
        db.execute(SearchRow.__table__.delete().where(SearchRow.id.in_(part)))


def tidy(db: Session) -> int:
    """Takes away the rows of versions gone or whose text the server dropped (MARK-18), and index rows without a row
    (a database cleared under the index). Answers how many."""
    ensure(db)
    gone = list(db.scalars(select(SearchRow.id).where(~exists().where(
        Version.id == SearchRow.version_id, Version.text_dropped.is_(False)))))
    _drop_rows(db, gone)
    loose = [number for (number,) in db.execute(text(
        f"SELECT rowid FROM {INDEX} WHERE rowid NOT IN (SELECT id FROM search_rows)"))]  # noqa: S608
    for start in range(0, len(loose), 500):
        marks = ",".join(str(int(number)) for number in loose[start:start + 500])
        db.execute(text(f"DELETE FROM {INDEX} WHERE rowid IN ({marks})"))  # noqa: S608
    db.commit()
    return len(gone) + len(loose)


def _job() -> None:
    with SessionLocal() as db:
        catch_up(db)
        tidy(db)


def _before_purge(db: Session, ids: list[int]) -> None:
    """Entries that go for good take their rows with them."""
    if not ids or not _has_index(db):
        return
    _drop_rows(db, list(db.scalars(select(SearchRow.id).where(SearchRow.entry_id.in_(ids)))))


def _forget(connection: sqlite3.Connection) -> None:
    """The index out of a database (a backup's copy, a restored one): it is built again from the versions."""
    connection.execute(f"DROP TABLE IF EXISTS {INDEX}")
    tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "search_rows" in tables:
        connection.execute("DELETE FROM search_rows")
    if "search_state" in tables:
        connection.execute("DELETE FROM search_state")


def _keep_out(connection: sqlite3.Connection) -> None:
    _forget(connection)


def _after_restore(connection: sqlite3.Connection, _archive: Path) -> None:
    _forget(connection)


archive.ON_VERSION.append(index_version)
entries.BEFORE_PURGE.append(_before_purge)
backup_hooks.keep_out(_keep_out)
backup_hooks.after_restore_step(_after_restore)
cleanup.register("search-index", _job, every=60)


# --- Finding entries ------------------------------------------------------------------------------------------------


_FTS = table(INDEX, column("rowid"))


def _in_text(phrase: str, *columns: Any) -> Select:
    """``columns`` of the kept versions whose text holds the phrase."""
    return (select(*columns).select_from(_FTS)
            .join(SearchRow, SearchRow.id == _FTS.c.rowid)
            .join(Version, Version.id == SearchRow.version_id)
            .where(literal_column(INDEX).op("MATCH")(phrase), Version.text_dropped.is_(False)))


def _text_entries(query: Query) -> Select | None:
    """The entries whose kept versions hold the word."""
    phrase = query.phrase
    return None if phrase is None else _in_text(phrase, SearchRow.entry_id)


def _comments(db: Session, query: Query, among: Select) -> list[Found]:
    out: list[Found] = []
    for hook in COMMENTS:
        out.extend(hook(db, query, among))
    return out


def _comments_for(db: Session, query: Query, among: Select, found_in: str) -> list[Found]:
    found = _comments(db, query, among) if found_in in ("all", "comment") else []
    return found if found_in == "all" else [one for one in found if one.place == "comment"]


def _short_in_text(query: Query, narrowed: Select) -> Select:
    """MARK-29 AC-1: a word too short for the index, looked for in the text of the kept versions of the entries the
    longer words of the line already found (``narrowed``), never of every entry."""
    wanted = {query.text, *query.forms}
    return select(Version.entry_id).where(
        Version.entry_id.in_(narrowed), Version.text_dropped.is_(False),
        or_(*(Version.text.like("%" + _like(form) + "%", escape="\\") for form in wanted if form)))


def clause(db: Session, query: Query, among: Select, found_in: str = "all",
           narrowed: Select | None = None) -> tuple[ColumnElement[bool], Any, list[Found]]:
    """The condition for entries that hold the word where ``found_in`` says, their rank (0 entry fields, 1 comment,
    2 page text) and the comments found. ``narrowed``: the entries the longer words found, where a short word looks
    in the page text too."""
    found = _comments_for(db, query, among, found_in)
    in_fields = query.where(Entry.search_text) if found_in in ("all", "text", "title") else false()
    in_comment = Entry.id.in_({one.entry_id for one in found}) if found else false()
    texts = _text_entries(query) if found_in in ("all", "text") and _has_index(db) else None
    if texts is None and narrowed is not None and found_in in ("all", "text") and query.phrase is None:
        texts = _short_in_text(query, narrowed)
    in_text = Entry.id.in_(texts) if texts is not None else false()
    rank = case((in_fields, 0), (in_comment, 1), else_=2)
    return or_(in_fields, in_comment, in_text), rank, found


# --- Operators (MARK-29) ---------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """The line taken apart: the tokens, the words searched for and the negated ones, each as a ``Query``."""

    tokens: list[Token]
    words: list[Query]
    nots: list[Query]

    @property
    def first(self) -> Query | None:
        return self.words[0] if self.words else None

    @property
    def searched(self) -> bool:
        """Whether anything in the line has an effect (an operator with a wrong value has none, EC-2)."""
        return bool(self.words or self.nots or any(token.kind == "op" and token.active for token in self.tokens))


def plan(raw: str) -> Plan:
    tokens = search_ops.parse(raw)
    words: list[Query] = []
    nots: list[Query] = []
    for token in tokens:
        if token.kind == "op":
            continue
        query = Query(token.value)
        if query:
            (nots if token.neg else words).append(query)
    # Every word counts (AC-1). One shorter than three letters cannot use the index of the page text (B129); next to
    # longer words it looks in the text of what they found (``_words``), alone only in the entry's fields.
    return Plan(tokens, words, nots)


def _like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _named_lists(db: Session, account_id: int, name: str) -> list[int]:
    """The lists the account sees that carry this name, with the lists below each it sees (AC-4, EC-3, EC-4)."""
    visible = set(lists.visible_ids(db, account_id))
    wanted = fold(squeeze(name))
    found: set[int] = set()
    for row in db.scalars(select(BookmarkList).where(BookmarkList.id.in_(visible))):
        if fold(row.name) == wanted:
            found.add(row.id)
            found.update(child.id for child in lists.below(db, row) if child.id in visible)
    return sorted(found)


def _site(value: str) -> ColumnElement[bool]:
    """The website and its subdomains: ``example.com`` finds ``www.example.com`` and ``shop.example.com``."""
    host = value.strip().lower()
    if "://" in host:
        host = urlsplit(host).hostname or ""
    host = host.split("/")[0].removeprefix("www.").strip(".")
    if not host:
        return false()
    return and_(Entry.url != "", or_(Entry.host == host, Entry.host.like("%." + _like(host), escape="\\")))


def _day_start(day: str, zone: Any) -> datetime:
    return datetime.fromisoformat(day).replace(tzinfo=zone).astimezone(UTC)


def _operator(db: Session, account_id: int, zone: Any, token: Token) -> ColumnElement[bool]:
    """The condition of one operator on ``Entry`` (AC-4, AC-5)."""
    key, value = token.key, token.value
    if key == "tag":
        tagged = select(EntryTag.entry_id).join(Tag, Tag.id == EntryTag.tag_id).where(Tag.fold == fold(squeeze(value)))
        return Entry.id.in_(tagged)
    if key == "list":
        ids = _named_lists(db, account_id, value)
        return Entry.list_id.in_(ids) if ids else false()
    if key == "site":
        return _site(value)
    if key in ("before", "after"):
        start = _day_start(token.norm, zone)
        return Entry.created_at < start if key == "before" else Entry.created_at >= start
    if key == "is":
        if token.norm == "dead":
            return Entry.dead.is_(True)
        if token.norm == "pinned":
            return exists().where(EntryPin.entry_id == Entry.id, EntryPin.account_id == account_id)
        if token.norm == "unread":
            return reads.unread(account_id)
        if token.norm == "watched":
            return exists().where(EntryWatcher.entry_id == Entry.id)
        if token.norm == "changed":
            changed = entries._changed_ids(db, account_id)
            return Entry.id.in_(changed) if changed is not None else false()
        return Entry.url == ""
    if token.norm == "price":
        return Entry.price.is_not(None)
    if token.norm == "note":
        return Entry.note != ""
    if token.norm == "highlight":
        return exists().where(Highlight.entry_id == Entry.id)
    return exists().where(EntryTag.entry_id == Entry.id)


def _operators(db: Session, account_id: int, tokens: list[Token]) -> ColumnElement[bool] | None:
    """All operators of the line that have an effect, at once; a negated one turned round (AC-3)."""
    active = [token for token in tokens if token.kind == "op" and token.active]
    if not active:
        return None
    zone = changes.zone_of(db.get(Account, account_id))
    parts = []
    for token in active:
        condition = _operator(db, account_id, zone, token)
        parts.append(~condition if token.neg else condition)
    return and_(*parts)


def _words(db: Session, chosen: Plan, among: Select, found_in: str) -> tuple[list[ColumnElement[bool]], Any,
                                                                          list[Found]]:
    """The conditions of the words (each one, AND), the rank and the comments found, both for the first word."""
    conditions: list[ColumnElement[bool]] = []
    rank: Any = literal(0)
    found: list[Found] = []
    longer = [(position, query) for position, query in enumerate(chosen.words) if query.phrase is not None]
    shorter = [(position, query) for position, query in enumerate(chosen.words) if query.phrase is None]
    for position, query in longer:
        condition, its_rank, its_found = clause(db, query, among, found_in)
        conditions.append(condition)
        if position == 0:
            rank, found = its_rank, its_found
    narrowed = select(Entry.id).where(Entry.id.in_(among), *conditions) if longer else None
    for position, query in shorter:
        condition, its_rank, its_found = clause(db, query, among, found_in, narrowed)
        conditions.append(condition)
        if position == 0:
            rank, found = its_rank, its_found
    # A negated word leaves an entry out wherever it stands in it, whatever "Gefunden in" says (AC-3): fields,
    # description, comments, highlights and page text; a short word looks in the page text of what the rest of the
    # line found.
    kept = select(Entry.id).where(Entry.id.in_(among), *conditions) if conditions else among
    for query in chosen.nots:
        condition, _rank, _found = clause(db, query, among, "all", kept)
        conditions.append(~or_(condition, _in_description(query)))
    return conditions, rank, found


def _in_description(query: Query) -> ColumnElement[bool]:
    """The word in the description the page gave (kept as written, so folded here: ``nx_fold`` and every form)."""
    forms = {query.text.casefold(), *query.forms}
    return or_(*(func.nx_fold(Entry.description).like("%" + _like(form) + "%", escape="\\")
                 for form in forms if form))


def suggest_sites(db: Session, account_id: int, typed: str, most: int = 8) -> list[str]:
    """The websites of the entries the account sees that start with (then hold) the typed text, the most used first."""
    ids = lists.visible_ids(db, account_id)
    if not ids:
        return []
    wanted = typed.strip().lower().removeprefix("www.")
    statement = (select(Entry.host, func.count()).where(Entry.list_id.in_(ids), Entry.deleted_at.is_(None),
                                                         Entry.url != "", Entry.host != "")
                 .group_by(Entry.host))
    if wanted:
        statement = statement.where(Entry.host.like("%" + _like(wanted) + "%", escape="\\"))
    found = db.execute(statement).all()
    found.sort(key=lambda row: (not row[0].startswith(wanted), -row[1], row[0]))
    return [host for host, _count in found[:most]]


def list_scope(db: Session, account_id: int, row: BookmarkList, raw: str) -> list[int]:
    """The lists "In der Liste suchen" looks in: the open one, and with ``liste:`` the ones below it too (AC-10)."""
    if not search_ops.has_list(search_ops.parse(raw)):
        return [row.id]
    visible = set(lists.visible_ids(db, account_id))
    return [row.id] + [child.id for child in lists.below(db, row) if child.id in visible]


def matching(db: Session, account_id: int, list_ids: list[int], raw: str) -> ColumnElement[bool]:
    """The condition of the line for ``GET /api/entries?q`` (MARK-3 AC-9 is this search, B136; MARK-29 AC-9)."""
    chosen = plan(raw)
    if not chosen.searched:
        return literal(True)
    among = select(Entry.id).where(Entry.list_id.in_(list_ids), Entry.deleted_at.is_(None))
    operators = _operators(db, account_id, chosen.tokens)
    if operators is not None:
        among = among.where(operators)
    conditions, _rank, _found = _words(db, chosen, among, "all")
    return and_(Entry.id.in_(among), *conditions)


def _base(db: Session, account_id: int, list_id: int | None, tag: str, state: str,
          tokens: list[Token] | None = None) -> Select:
    if list_id is not None:
        row, _level = lists.reach(db, list_id, account_id)
        ids = [row.id]
        if tokens and search_ops.has_list(tokens):
            visible = set(lists.visible_ids(db, account_id))
            ids += [child.id for child in lists.below(db, row) if child.id in visible]
    else:
        ids = lists.visible_ids(db, account_id)
    base = select(Entry.id).where(Entry.list_id.in_(ids), Entry.deleted_at.is_(None))
    operators = _operators(db, account_id, tokens or [])
    if operators is not None:
        base = base.where(operators)
    if tag.strip():
        tagged = select(EntryTag.entry_id).join(Tag, Tag.id == EntryTag.tag_id).where(Tag.fold == fold(tag.strip()))
        base = base.where(Entry.id.in_(tagged))
    if state == "changed":
        changed = entries._changed_ids(db, account_id)
        base = base.where(Entry.id.in_(changed) if changed is not None else false())
    elif state == "dead":
        base = base.where(Entry.dead.is_(True))
    elif state == "unwatched":
        base = base.where(~exists().where(EntryWatcher.entry_id == Entry.id))
    return base


def _check(found_in: str, state: str) -> None:
    if found_in not in FOUND_IN or state not in STATES:
        raise error("invalid_input", "The input is not valid.", 422, fields=["found_in", "state"])


# --- Places and excerpts ---------------------------------------------------------------------------------------------


def excerpt(value: str, span: tuple[int, int]) -> dict[str, str]:
    """The text around a find as plain text (EC-5): ``before``, ``match``, ``after``, cut at a blank where one is
    near, with "…" where the text goes on."""
    normal = unicodedata.normalize("NFC", value)
    first, last = span
    start = max(0, first - BEFORE)
    if start > 0:
        blank = normal.find(" ", start, first)
        start = blank + 1 if 0 <= blank < first else start
    end = min(len(normal), last + AFTER)
    if end < len(normal):
        blank = normal.rfind(" ", last, end)
        end = blank if blank > last else end
    before = squeeze(normal[start:first]) + (" " if first > start and normal[first - 1].isspace() else "")
    after = (" " if end > last and normal[last].isspace() else "") + squeeze(normal[last:end])
    return {"before": ("… " if start > 0 else "") + before.lstrip(),
            "match": squeeze(normal[first:last]),
            "after": after.rstrip() + (" …" if end < len(normal) else "")}


def _place(kind: str, value: str, query: Query, **more: Any) -> dict[str, Any] | None:
    span = locate(value, query.text)
    if span is None:
        return None
    return {"place": kind, **excerpt(value, span), **more}


def _local(when: datetime, zone: Any) -> str:
    return when.astimezone(zone).strftime("%Y-%m-%dT%H:%M")


def _version_hits(db: Session, query: Query, ids: list[int]) -> dict[int, list[tuple[int, datetime]]]:
    """The kept versions of the entries that hold the word, newest first: ``{entry: [(version, made)]}``."""
    phrase = query.phrase
    if phrase is None or not ids or not _has_index(db):
        return {}
    found = db.execute(_in_text(phrase, SearchRow.entry_id, Version.id, Version.created_at)
                       .where(SearchRow.entry_id.in_(ids))
                       .order_by(Version.created_at.desc(), Version.id.desc())).all()
    out: dict[int, list[tuple[int, datetime]]] = {}
    for entry_id, version_id, made in found:
        out.setdefault(entry_id, []).append((version_id, made))
    return out


def _people(db: Session, ids: set[int | None]) -> dict[int, dict[str, Any] | None]:
    wanted = {number for number in ids if number is not None}
    if not wanted:
        return {}
    return {row.id: lists.person(row) for row in db.scalars(select(Account).where(Account.id.in_(wanted)))}


def places(db: Session, account: Account, entry: Entry, query: Query, found_in: str, tags: list[str],
           comments: list[Found], versions: list[tuple[int, datetime]], *, most: int = PLACES_MOST,
           texts: int | None = None) -> list[dict[str, Any]]:
    """The places of one entry in their order (title, address, tags, note, comments, versions newest first), each
    with its excerpt. ``texts``: how many versions get their excerpt (the others are only counted)."""
    out: list[dict[str, Any]] = []
    zone = changes.zone_of(account)
    if found_in in ("all", "text", "title"):
        title = entries.shown_title(entry)
        hit = _place("title", title, query)
        if hit is None and entry.page_title and entry.page_title != title:
            hit = _place("title", entry.page_title, query)
        if hit is not None:
            out.append(hit)
        hit = _place("url", entry.url, query) if entry.url != title else None
        if hit is not None:
            out.append(hit)
        for name in tags:
            hit = _place("tag", name, query, tag=name)
            if hit is not None:
                out.append(hit)
        if entry.note:
            hit = _place("note", entry.note, query)
            if hit is not None:
                people = _people(db, {entry.note_by})
                hit["person"] = people.get(entry.note_by) if entry.note_by is not None else None
                out.append(hit)
    if found_in in ("all", "comment"):
        people = _people(db, {one.person_id for one in comments})
        for one in comments:
            if found_in == "comment" and one.place != "comment":
                continue
            hit = _place(one.place, one.text, query)
            if hit is None:
                continue
            hit["person"] = people.get(one.person_id) if one.person_id is not None else None
            if one.at is not None:
                hit["at"] = one.at.isoformat()
                hit["at_local"] = _local(one.at, zone)
            hit["ref"] = one.ref
            out.append(hit)
    if found_in in ("all", "text") and versions:
        room = max(0, most - len(out))
        shown = versions[:room]
        full = len(shown) if texts is None else min(texts, len(shown))
        bodies = dict(db.execute(select(Version.id, Version.text).where(
            Version.id.in_([version_id for version_id, _made in shown[:full]]))).tuples().all()) if full else {}
        for position, (version_id, made) in enumerate(shown):
            hit: dict[str, Any] | None = {"place": "text"}
            if position < full:
                hit = _place("text", bodies.get(version_id, ""), query)
                if hit is None:
                    continue
            hit.update(version_id=version_id, at=made.isoformat(), at_local=_local(made, zone), dead=entry.dead)
            out.append(hit)
    return out[:most]


# --- The answers ----------------------------------------------------------------------------------------------------


def search(db: Session, account: Account, *, raw: str = "", tag: str = "", list_id: int | None = None,
           found_in: str = "all", state: str = "any", offset: int = 0) -> dict[str, Any]:
    """One page of the search (AC-1 to AC-6, EC-1 to EC-9)."""
    _check(found_in, state)
    chosen = plan(raw)
    query = chosen.first
    zone = changes.zone_of(account)
    answer: dict[str, Any] = {"query": squeeze(raw[:search_ops.LINE_MOST]), "tag": tag.strip(), "searched": False,
                              "total": 0, "lists": 0, "items": [], "next": None, "building": False,
                              "today": clock.now().astimezone(zone).strftime("%Y-%m-%d"),
                              "yesterday": (clock.now().astimezone(zone) - timedelta(days=1)).strftime("%Y-%m-%d")}
    if not chosen.searched and not tag.strip():
        return answer
    if any(each.phrase is not None for each in chosen.words + chosen.nots) and waiting(db):
        catch_up(db, CATCH_UP_SEARCH)
        answer["building"] = waiting(db)
    base = _base(db, account.id, list_id, tag, state, chosen.tokens)
    conditions, rank, found = _words(db, chosen, base, found_in)
    statement = select(Entry).where(Entry.id.in_(base), *conditions)
    offset = max(0, offset)
    counted = statement.with_only_columns(Entry.id, Entry.list_id).subquery()
    total = int(db.scalar(select(func.count()).select_from(counted)) or 0)
    in_lists = int(db.scalar(select(func.count(func.distinct(counted.c.list_id)))) or 0)
    page = list(db.scalars(statement.order_by(rank, Entry.created_at.desc(), Entry.id.desc())
                           .offset(offset).limit(PAGE + 1)))
    more = len(page) > PAGE
    page = page[:PAGE]
    rows = entries.rows(db, account.id, page)
    by_entry: dict[int, list[Found]] = {}
    for one in found:
        by_entry.setdefault(one.entry_id, []).append(one)
    versions = _version_hits(db, query, [entry.id for entry in page]) if query and found_in in ("all", "text") \
        else {}
    items = []
    for entry, row in zip(page, rows, strict=True):
        hits = places(db, account, entry, query, found_in, row["tags"], by_entry.get(entry.id, []),
                      versions.get(entry.id, []), texts=1) if query else []
        items.append({"entry": row, "hit": hits[0] if hits else None, "total_hits": len(hits)})
    answer.update(searched=True, total=total, lists=in_lists, items=items,
                  next=str(offset + PAGE) if more else None)
    return answer


def search_ids(db: Session, account: Account, *, raw: str = "", tag: str = "", list_id: int | None = None,
               found_in: str = "all", state: str = "any", most: int = 1000) -> dict[str, Any]:
    """Every hit of the same search, best first, at most ``most`` ("Alle auswählen", MARK-19 AC-3, B401)."""
    _check(found_in, state)
    chosen = plan(raw)
    if not chosen.searched and not tag.strip():
        return {"ids": [], "more": False}
    base = _base(db, account.id, list_id, tag, state, chosen.tokens)
    conditions, rank, _found = _words(db, chosen, base, found_in)
    statement = select(Entry.id).where(Entry.id.in_(base), *conditions)
    found = list(db.scalars(statement.order_by(rank, Entry.created_at.desc(), Entry.id.desc()).limit(most + 1)))
    return {"ids": found[:most], "more": len(found) > most}


def entry_places(db: Session, account: Account, entry_id: int, *, raw: str, found_in: str = "all") -> dict[str, Any]:
    """Every place of one entry ("N weitere Treffer zeigen", AC-2, EC-9)."""
    _check(found_in, "any")
    entry, _list, _level = entries.reach(db, entry_id, account.id)
    query = Query(search_ops.first_text(raw))
    if not query:
        return {"places": [], "total": 0}
    among = select(Entry.id).where(Entry.id == entry.id)
    found = _comments(db, query, among) if found_in in ("all", "comment") else []
    versions = _version_hits(db, query, [entry.id]) if found_in in ("all", "text") else {}
    tags = entries._tag_names_of(entry)
    hits = places(db, account, entry, query, found_in, tags, [one for one in found if one.entry_id == entry.id],
                  versions.get(entry.id, []))
    return {"places": hits, "total": len(hits)}


def version_places(db: Session, account: Account, entry_id: int, version_id: int, raw: str) -> dict[str, Any]:
    """Where the word stands in one version of an entry (AC-7)."""
    entry, _list, _level = entries.reach(db, entry_id, account.id)
    version = db.get(Version, version_id)
    if version is None or version.entry_id != entry.id:
        raise error("not_found", "Not found.", 404)
    zone = changes.zone_of(account)
    query = Query(search_ops.first_text(raw))
    out: list[dict[str, str]] = []
    count = 0
    capped = False
    if query and not version.text_dropped:
        found = spans(version.text, query.text, VERSION_COUNT_MOST)
        count, capped = len(found.spans), found.capped
        out = [excerpt(version.text, span) for span in found.spans[:VERSION_PLACES_MOST]]
    now = clock.now().astimezone(zone)
    return {"version_id": version.id, "at": version.created_at.isoformat(), "today": now.strftime("%Y-%m-%d"),
            "yesterday": (now - timedelta(days=1)).strftime("%Y-%m-%d"),
            "at_local": _local(version.created_at, zone), "text_dropped": version.text_dropped,
            "places": out, "total": count, "more": capped, "dead": entry.dead,
            "shot": bool(version.shot_bytes) and not version.shot_dropped}


# --- Who wrote the note ----------------------------------------------------------------------------------------------


def _note_by_for_older_entries(connection: Any) -> None:
    """Notes written before nexmark kept their writer belong to whoever saved the entry."""
    connection.execute(text("UPDATE entries SET note_by = added_by WHERE note != ''"))


MIGRATIONS["entries.note_by"] = _note_by_for_older_entries
