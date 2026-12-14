"""Voting and commenting on the entries of shared lists (MARK-11).

- **Only in shared lists** (AC-11): a list counts as shared while its owner shares it with at least one account that is
  not deleted. Not shared any more, votes and comments are kept but hidden (EC-13); shared again, they are back.
- **Who may:** everybody who sees the list votes and comments, "Lesen" too (AC-10, D10). One's own comment is changed
  and deleted by its author; other people's comments only by the owner of the list (AC-4).
- **Votes** (AC-1, EC-7): one per person and entry, set to a value (``1``, ``-1``, ``0`` takes it back), so a double
  click or two windows end in one state. ``entries.votes`` keeps "for minus against" for "Meiste Stimmen" (AC-5), null
  without any vote.
- **Comments** are flat (D19): text as the person wrote it, the ends trimmed (EC-4), shown as text (EC-2).
- **Mentions** (AC-9, EC-6): "@Name" of a person who sees the list (the display name or the user name, the longest
  that fits); the person gets a notice over its own ways for the list, at once (with quiet hours) when it has at
  least one kind "sofort" there, else with its daily or weekly notice, nothing when all are "aus". A comment without
  a mention tells nobody.
- **The history** of an entry (AC-8): comments and the watchers' events together, by time.
- **The search** (MARK-9): ``search.COMMENTS`` finds comments of shared lists; ``ref`` is the comment's number.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

from sqlalchemy import Select, case, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import clock
from ..errors import error
from ..models import Account, utcnow
from ..models_entries import Entry
from ..models_lists import OWNER, BookmarkList, ListShare
from ..models_notify import NotifyItem
from ..models_talk import DOWN, UP, EntryComment, EntryVote
from ..models_watch import AREA_SET, WatchEvent
from . import account_cleanup, changes, entries, lists, notify, search
from .folding import searchable

logger = logging.getLogger("nexmark.talk")

TEXT_MAX = 5000
#: The newest comments and events an entry's page shows at most.
HISTORY_MAX = 500


# --- Shared or not ---------------------------------------------------------------------------------------------------


def shared_ids(db: Session, list_ids: list[int] | set[int]) -> set[int]:
    """The lists among these that are shared with at least one account that is not deleted."""
    ids = list(set(list_ids))
    if not ids:
        return set()
    return set(db.scalars(select(ListShare.list_id).join(Account, Account.id == ListShare.account_id)
                          .where(ListShare.list_id.in_(ids), Account.deleted_at.is_(None)).distinct()))


def is_shared(db: Session, list_id: int) -> bool:
    return bool(shared_ids(db, [list_id]))


def _reach(db: Session, entry_id: int, account_id: int) -> tuple[Entry, BookmarkList, str]:
    entry, list_row, level = entries.reach(db, entry_id, account_id)
    if not is_shared(db, list_row.id):
        raise error("list_not_shared", "Votes and comments are only for shared lists.", 409)
    return entry, list_row, level


# --- Votes -----------------------------------------------------------------------------------------------------------


def _recount(db: Session, entry: Entry) -> None:
    found = dict(db.execute(select(EntryVote.value, func.count()).where(EntryVote.entry_id == entry.id)
                            .group_by(EntryVote.value)).tuples().all())
    up, down = int(found.get(UP, 0)), int(found.get(DOWN, 0))
    entry.votes = None if not up and not down else up - down


def vote(db: Session, entry_id: int, account_id: int, value: int) -> dict[str, Any]:
    entry, _list_row, _level = _reach(db, entry_id, account_id)
    if value not in (UP, DOWN, 0):
        raise error("invalid_input", "The input is not valid.", 422, fields=["value"])
    row = db.scalar(select(EntryVote).where(EntryVote.entry_id == entry.id, EntryVote.account_id == account_id))
    if value == 0:
        if row is not None:
            db.delete(row)
    elif row is None:
        # The same person's first vote may come from two windows at once: the second one meets the first one's row
        # and changes it instead of failing on the unique pair.
        try:
            with db.begin_nested():
                db.add(EntryVote(entry_id=entry.id, account_id=account_id, value=value))
        except IntegrityError:
            db.execute(update(EntryVote).where(EntryVote.entry_id == entry.id, EntryVote.account_id == account_id)
                       .values(value=value))
    else:
        row.value = value
    db.flush()
    _recount(db, entry)
    db.commit()
    return summary(db, entry, account_id)


def _counts(db: Session, entry_ids: list[int], account_id: int) -> dict[int, dict[str, int]]:
    out = {entry_id: {"up": 0, "down": 0, "mine": 0, "comments": 0} for entry_id in entry_ids}
    if not entry_ids:
        return out
    for entry_id, value, count in db.execute(select(EntryVote.entry_id, EntryVote.value, func.count())
                                             .where(EntryVote.entry_id.in_(entry_ids))
                                             .group_by(EntryVote.entry_id, EntryVote.value)):
        out[entry_id]["up" if value == UP else "down"] += int(count)
    for entry_id, value in db.execute(select(EntryVote.entry_id, EntryVote.value)
                                      .where(EntryVote.entry_id.in_(entry_ids), EntryVote.account_id == account_id)):
        out[entry_id]["mine"] = int(value)
    for entry_id, count in db.execute(select(EntryComment.entry_id, func.count())
                                      .where(EntryComment.entry_id.in_(entry_ids)).group_by(EntryComment.entry_id)):
        out[entry_id]["comments"] = int(count)
    return out


def _row_extra(db: Session, account_id: int, found: list[Entry]) -> dict[int, dict[str, Any]]:
    """``talk`` on every row and entry: the numbers in a shared list; in one that is not, null and no ``votes``
    either: they are kept but hidden (AC-2, AC-11, EC-13)."""
    shared = shared_ids(db, {entry.list_id for entry in found})
    counts = _counts(db, [entry.id for entry in found if entry.list_id in shared], account_id)
    return {entry.id: {"talk": counts[entry.id]} if entry.list_id in shared else {"talk": None, "votes": None}
            for entry in found}


entries.ROW_EXTRA.append(_row_extra)


def _people(db: Session, ids: list[int | None]) -> list[dict[str, Any] | None]:
    found = {row.id: row for row in db.scalars(select(Account).where(Account.id.in_([i for i in ids if i])))}
    return [lists.person(found.get(account_id)) if account_id else None for account_id in ids]


def summary(db: Session, entry: Entry, account_id: int) -> dict[str, Any]:
    """The votes of an entry with the names of who voted how (AC-6), the own vote."""
    rows = db.execute(select(EntryVote.account_id, EntryVote.value).where(EntryVote.entry_id == entry.id)
                      .order_by(EntryVote.created_at, EntryVote.id)).all()
    up = [account for account, value in rows if value == UP]
    down = [account for account, value in rows if value == DOWN]
    mine = next((value for account, value in rows if account == account_id), 0)
    return {"up": len(up), "down": len(down), "mine": mine, "up_people": _people(db, up),
            "down_people": _people(db, down)}


# --- Comments --------------------------------------------------------------------------------------------------------


def _clean(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise error("comment_empty", "The comment is empty.", 422, fields=["text"])
    if len(cleaned) > TEXT_MAX:
        raise error("comment_too_long", "The comment is too long.", 422, fields=["text"], max=TEXT_MAX)
    return cleaned


def _comment_view(db: Session, row: EntryComment, account_id: int, owner_id: int) -> dict[str, Any]:
    author = db.get(Account, row.author_id) if row.author_id else None
    mine = row.author_id == account_id
    return {"type": "comment", "id": row.id, "author": lists.person(author), "text": row.text,
            "created_at": row.created_at.isoformat(), "edited_at": row.edited_at.isoformat() if row.edited_at else None,
            "mine": mine, "may_edit": mine, "may_delete": mine or owner_id == account_id}


def people_of(db: Session, list_id: int) -> list[Account]:
    """Everybody who sees the list (the owner and the shared people), the people to mention (EC-6)."""
    ids = changes.people_of(db, list_id)
    return list(db.scalars(select(Account).where(Account.id.in_(ids), Account.deleted_at.is_(None))
                           .order_by(Account.display_name, Account.name)))


def mentionable(db: Session, entry_id: int, account_id: int) -> list[dict[str, Any]]:
    _entry, list_row, _level = _reach(db, entry_id, account_id)
    return [{**(lists.person(row) or {}), "handle": row.name} for row in people_of(db, list_row.id)
            if row.id != account_id]


def mentioned(db: Session, list_id: int, text: str, author_id: int) -> list[int]:
    """The people the text mentions with "@Name": only those who see the list, never the author (EC-6)."""
    folded = text.casefold()
    found: list[int] = []
    for row in people_of(db, list_id):
        if row.id == author_id:
            continue
        for name in sorted({row.display_name or "", row.name or ""}, key=len, reverse=True):
            if name and re.search(r"@" + re.escape(name.casefold()) + r"(?![\w])", folded):
                found.append(row.id)
                break
    return found


def _mention_beat(db: Session, account: Account, list_id: int) -> str | None:
    """The beat of a mention: "now" when the person has a kind on "sofort" for the list, else its daily or weekly
    notice, None when all are "aus" (AC-9)."""
    beats, _ways, _bundle = notify.list_setting(db, account.id, list_id)
    chosen = set(beats.values())
    for beat in ("now", "daily", "weekly"):
        if beat in chosen:
            return beat
    return None


def _tell(db: Session, comment: EntryComment, entry: Entry, people: list[int]) -> None:
    now = clock.now()
    for account_id in people:
        account = db.get(Account, account_id)
        if account is None or account.deleted_at is not None:
            continue
        settings = notify.prefs(account)
        if not notify.ways_for(db, account, entry.list_id, settings):
            continue
        beat = _mention_beat(db, account, entry.list_id)
        if beat is None:
            continue
        due, deferred = notify.due_for(beat, now, changes.zone_of(account), settings)
        db.add(NotifyItem(account_id=account_id, event_id=None, comment_id=comment.id, entry_id=entry.id,
                          list_id=entry.list_id, beat=beat, due_at=due, deferred=deferred, created_at=now))


def add_comment(db: Session, entry_id: int, account_id: int, text: str) -> dict[str, Any]:
    entry, list_row, _level = _reach(db, entry_id, account_id)
    cleaned = _clean(text)
    row = EntryComment(entry_id=entry.id, author_id=account_id, text=cleaned, search_text=searchable(cleaned),
                       created_at=utcnow())
    db.add(row)
    db.flush()
    _tell(db, row, entry, mentioned(db, list_row.id, cleaned, account_id))
    db.commit()
    logger.info("Comment added id=%s entry=%s", row.id, entry.id)
    return _comment_view(db, row, account_id, list_row.owner_id)


def _comment(db: Session, comment_id: int, account_id: int) -> tuple[EntryComment, Entry, BookmarkList]:
    row = db.get(EntryComment, comment_id)
    if row is None:
        raise error("not_found", "Not found.", 404)
    entry, list_row, _level = _reach(db, row.entry_id, account_id)
    return row, entry, list_row


def comment_shown(db: Session, comment_id: int, account_id: int) -> dict[str, Any] | None:
    """A comment as its page shows it, or None when it is gone (a second "Senden" with the same key, EC-8)."""
    row = db.get(EntryComment, comment_id)
    if row is None:
        return None
    _entry, list_row, _level = entries.reach(db, row.entry_id, account_id)
    return _comment_view(db, row, account_id, list_row.owner_id)


def change_comment(db: Session, comment_id: int, account_id: int, text: str) -> dict[str, Any]:
    row, _entry, list_row = _comment(db, comment_id, account_id)
    if row.author_id != account_id:
        raise error("comment_not_yours", "Only its author changes a comment.", 403)
    cleaned = _clean(text)
    if cleaned != row.text:
        row.text, row.search_text, row.edited_at = cleaned, searchable(cleaned), utcnow()
        db.commit()
    return _comment_view(db, row, account_id, list_row.owner_id)


def delete_comment(db: Session, comment_id: int, account_id: int) -> None:
    row, _entry, list_row = _comment(db, comment_id, account_id)
    if row.author_id != account_id and list_row.owner_id != account_id:
        raise error("comment_not_yours", "Only its author or the owner of the list deletes a comment.", 403)
    db.delete(row)
    db.commit()
    logger.info("Comment deleted id=%s", comment_id)


def history(db: Session, entry_id: int, account_id: int) -> dict[str, Any]:
    """Votes and the history "Kommentare und Änderungen" of an entry, oldest first (AC-6, AC-8)."""
    entry, list_row, level = entries.reach(db, entry_id, account_id)
    if not is_shared(db, list_row.id):
        return {"shared": False, "votes": None, "items": [], "owner": level == OWNER}
    comments = list(db.scalars(select(EntryComment).where(EntryComment.entry_id == entry.id)
                               .order_by(EntryComment.created_at.desc(), EntryComment.id.desc()).limit(HISTORY_MAX)))
    events = list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry.id, WatchEvent.kind != AREA_SET)
                             .order_by(WatchEvent.created_at.desc(), WatchEvent.id.desc()).limit(HISTORY_MAX)))
    items: list[tuple[datetime, int, dict[str, Any]]] = []
    for row in comments:
        items.append((row.created_at, 1, _comment_view(db, row, account_id, list_row.owner_id)))
    for event in events:
        items.append((event.created_at, 0, {"type": "event", "id": event.id, "kind": event.kind,
                                            "sentence": event.sentence, "created_at": event.created_at.isoformat()}))
    items.sort(key=lambda item: (item[0], item[1], item[2]["id"]))
    shown = [item[2] for item in items[-HISTORY_MAX:]]
    return {"shared": True, "votes": summary(db, entry, account_id), "items": shown, "owner": level == OWNER}


# --- "Noch nicht bewertet" (AC-7) ------------------------------------------------------------------------------------


def _unvoted(db: Session, account_id: int) -> Any:
    """Entries of shared lists the account has not voted on yet."""
    own_vote = exists().where(EntryVote.entry_id == Entry.id, EntryVote.account_id == account_id)
    return _shared_list() & ~own_vote


entries.EXTRA_FILTERS["unvoted"] = _unvoted


def _shared_list() -> Any:
    return exists().where(ListShare.list_id == Entry.list_id,
                          ListShare.account_id.in_(select(Account.id).where(Account.deleted_at.is_(None))))


def _votes_shown() -> Any:
    """The votes "Meiste Stimmen" sorts by: none in a list nobody else has, they are hidden there (EC-13)."""
    return case((_shared_list(), Entry.votes), else_=None)


entries.VOTES_ORDER.append(_votes_shown)


# --- The search (MARK-9) ---------------------------------------------------------------------------------------------


def _found(db: Session, query: search.Query, among: Select) -> list[search.Found]:
    """The comments that hold the word, among the entries the search may look at, only in shared lists (EC-13)."""
    rows = db.scalars(select(EntryComment).join(Entry, Entry.id == EntryComment.entry_id)
                      .where(EntryComment.entry_id.in_(among), query.where(EntryComment.search_text), _shared_list())
                      .order_by(EntryComment.created_at.desc(), EntryComment.id.desc()))
    return [search.Found(entry_id=row.entry_id, text=row.text, person_id=row.author_id, at=row.created_at, ref=row.id)
            for row in rows]


search.COMMENTS.append(_found)


# --- Accounts --------------------------------------------------------------------------------------------------------


def _purged(db: Session, account_id: int) -> None:
    """The account goes for good: its votes and comments stay without a person and keep counting (EC-3)."""
    for row in db.scalars(select(EntryVote).where(EntryVote.account_id == account_id)):
        row.account_id = None
    for row in db.scalars(select(EntryComment).where(EntryComment.author_id == account_id)):
        row.author_id = None
    db.flush()


account_cleanup.on_purged(_purged)
