"""Votes and comments on the entries of shared lists (MARK-11).

- ``PUT /api/entries/{id}/vote {value}``: ``1`` "Dafür", ``-1`` "Dagegen", ``0`` takes the own vote back; the same
  request twice ends in the same state (EC-7). Answers the votes with the names (AC-6).
- ``GET /api/entries/{id}/talk``: the votes and the history "Kommentare und Änderungen" (comments and the watchers'
  events, oldest first, AC-8); ``shared`` false in a list nobody else has (AC-11, EC-13).
- ``POST /api/entries/{id}/comments {text, key}``: a comment; the same ``key`` again gives the same comment (EC-8).
  "@Name" of a person who sees the list tells that person (AC-9).
- ``PATCH`` / ``DELETE /api/comments/{id}``: the author changes and deletes its own; the owner of the list deletes any
  (AC-4).
- ``GET /api/entries/{id}/mentions``: the people one may mention (EC-6).

Everybody who sees the list may, "Lesen" too (D10); in a list that is not shared: 409 ``list_not_shared``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import once, talk

router = APIRouter(tags=["talk"])


class VoteIn(BaseModel):
    value: int


class CommentIn(BaseModel):
    text: str = Field(default="", max_length=20000)
    key: str = Field(default="", max_length=64)


class CommentChange(BaseModel):
    text: str = Field(default="", max_length=20000)


@router.put("/api/entries/{entry_id}/vote", summary="Vote for or against an entry, or take the own vote back")
def vote(entry_id: int, body: VoteIn, account: Account, db: DbSession) -> dict[str, Any]:
    return talk.vote(db, entry_id, account.id, body.value)


@router.get("/api/entries/{entry_id}/talk", summary="Votes and the history of comments and changes of an entry")
def history(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    return talk.history(db, entry_id, account.id)


@router.get("/api/entries/{entry_id}/mentions", summary="The people who see the list, to mention with @")
def mentions(entry_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    return {"people": talk.mentionable(db, entry_id, account.id)}


@router.post("/api/entries/{entry_id}/comments", status_code=201, summary="Comment on an entry")
def add_comment(entry_id: int, body: CommentIn, account: Account, db: DbSession) -> dict[str, Any]:
    with once.held("comment", account.id, body.key) as found:
        made = found()
        before = talk.comment_shown(db, made, account.id) if made is not None else None
        if before is not None:
            return before
        shown = talk.add_comment(db, entry_id, account.id, body.text)
        once.remember("comment", account.id, body.key, shown["id"])
        return shown


@router.patch("/api/comments/{comment_id}", summary="Change the own comment")
def change_comment(comment_id: int, body: CommentChange, account: Account, db: DbSession) -> dict[str, Any]:
    return talk.change_comment(db, comment_id, account.id, body.text)


@router.delete("/api/comments/{comment_id}", status_code=204, summary="Delete a comment (its author, the list's owner)")
def delete_comment(comment_id: int, account: Account, db: DbSession) -> Response:
    talk.delete_comment(db, comment_id, account.id)
    return Response(status_code=204)
