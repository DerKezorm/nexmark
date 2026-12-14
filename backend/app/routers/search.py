"""The search (MARK-9) over every list the account sees.

- ``GET /api/search?q&tag&list_id&found_in=all|text|title|comment&state=any|changed|dead|unwatched&cursor``: one
  page of entries that hold the word (or carry the tag), the best first, each with its first place and how many
  there are; ``total`` entries in ``lists`` lists, ``next`` for the next page, ``building`` while the index still
  takes in older versions, ``today``/``yesterday`` in the account's zone (for "heute 09:12").
- ``GET /api/search/ids`` with the same parameters: every hit, best first, at most 1,000, ``more`` past that.
- ``GET /api/search/places?entry_id&q&found_in``: every place of one entry ("N weitere Treffer zeigen").
- ``GET /api/search/version?entry_id&version_id&q``: where the word stands in one version (AC-7).

A place: ``place`` (``title``, ``url``, ``tag``, ``note``, ``comment``, ``text``), the excerpt as plain text
(``before``, ``match``, ``after``), ``person`` for a note or comment (null: an account that is gone), ``at`` and
``at_local`` (the account's zone) for a comment or version, ``version_id`` and ``dead`` for a version.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from ..deps import Account, DbSession
from ..services import search

router = APIRouter(prefix="/api/search", tags=["search"])

#: Longer lines are cut to 500 characters by the search itself, without an error (MARK-29 EC-8).
_WORD = 4000


def _offset(cursor: str | None) -> int:
    try:
        return max(0, int(cursor or 0))
    except ValueError:
        return 0


@router.get("")
def find(account: Account, db: DbSession, q: str = Query("", max_length=_WORD), tag: str = Query("", max_length=100),
         list_id: int | None = None, found_in: str = "all", state: str = "any",
         cursor: str | None = Query(None, max_length=12)) -> dict[str, Any]:
    return search.search(db, account, raw=q, tag=tag, list_id=list_id, found_in=found_in, state=state,
                         offset=_offset(cursor))


@router.get("/ids")
def ids(account: Account, db: DbSession, q: str = Query("", max_length=_WORD), tag: str = Query("", max_length=100),
        list_id: int | None = None, found_in: str = "all", state: str = "any") -> dict[str, Any]:
    """Every hit of the search, best first, at most 1,000 ("Alle auswählen", MARK-19 AC-3)."""
    return search.search_ids(db, account, raw=q, tag=tag, list_id=list_id, found_in=found_in, state=state)


@router.get("/sites")
def sites(account: Account, db: DbSession, q: str = Query("", max_length=_WORD)) -> list[str]:
    """The websites of the entries the account sees, for ``site:`` (MARK-29 AC-7), the most used first, at most 8."""
    return search.suggest_sites(db, account.id, q[:255])


@router.get("/places")
def places(account: Account, db: DbSession, entry_id: int, q: str = Query("", max_length=_WORD),
           found_in: str = "all") -> dict[str, Any]:
    return search.entry_places(db, account, entry_id, raw=q, found_in=found_in)


@router.get("/version")
def version(account: Account, db: DbSession, entry_id: int, version_id: int,
            q: str = Query("", max_length=_WORD)) -> dict[str, Any]:
    return search.version_places(db, account, entry_id, version_id, q)
