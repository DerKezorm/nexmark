"""Where the features report back to the accounts.

The frame knows no lists. The features that bring lists (MARK-2), entries (MARK-3), watchers (MARK-5), sharing
(MARK-10) and public links (MARK-12) register here what the accounts side needs from them:

- ``Counter``: how many lists, entries and watchers an account has, how many of its lists are shared, how many public
  links stop working (the question before deleting an account), and the bytes its archived pages take.
- ``Listener``: an account was deleted (brought back within 30 days), brought back, removed for good after 30 days,
  shut out (blocked or deleted) or back in.

Nothing here ever reads a file: the operator sees numbers, never content.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import astuple, dataclass

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Counts:
    """What deleting an account takes away, in numbers, and the room it takes."""

    lists: int = 0
    entries: int = 0
    watchers: int = 0
    #: Its lists shared with other accounts.
    shared: int = 0
    #: Its public links: they stop working.
    public_links: int = 0
    #: The bytes its archived pages take.
    bytes: int = 0


Counter = Callable[[Session, int], Counts]
Listener = Callable[[Session, int], None]

_counters: list[Counter] = []
_deleted: list[Listener] = []
_restored: list[Listener] = []
_purged: list[Listener] = []
_out: list[Listener] = []
_back: list[Listener] = []


def register_counter(counter: Counter) -> None:
    _counters.append(counter)


def on_deleted(listener: Listener) -> None:
    _deleted.append(listener)


def on_restored(listener: Listener) -> None:
    _restored.append(listener)


def on_purged(listener: Listener) -> None:
    _purged.append(listener)


def on_out(listener: Listener) -> None:
    _out.append(listener)


def on_back(listener: Listener) -> None:
    _back.append(listener)


def counts(db: Session, account_id: int) -> Counts:
    total = Counts()
    for counter in _counters:
        found = counter(db, account_id)
        total = Counts(*(a + b for a, b in zip(astuple(total), astuple(found), strict=True)))
    return total


def _each(listeners: list[Listener], db: Session, account_id: int) -> None:
    for listener in listeners:
        listener(db, account_id)


def account_deleted(db: Session, account_id: int) -> None:
    _each(_deleted, db, account_id)


def account_restored(db: Session, account_id: int) -> None:
    _each(_restored, db, account_id)


def account_purged(db: Session, account_id: int) -> None:
    _each(_purged, db, account_id)


def account_out(db: Session, account_id: int) -> None:
    _each(_out, db, account_id)


def account_back(db: Session, account_id: int) -> None:
    _each(_back, db, account_id)
