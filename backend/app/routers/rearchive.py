"""Archiving again as a job (MARK-36).

For the person (the browser only, EC-1; "Lesen" may not):
- ``POST /api/rearchive/plan`` ``{list_id, sublists?}`` or ``{ids}``: what a job would take (the dialog, AC-4):
  ``count``, ``skipped`` by reason (``no_address``, ``home_network``, ``browser_only``, ``waiting``, and for a
  selection ``gone`` and ``read_only``), ``has_sublists``, ``bytes`` (the estimate).
- ``POST /api/rearchive`` with the same and ``key?``: starts the job (201 ``{job, plan}``; ``job`` null when nothing is
  left to fetch).
- ``GET /api/rearchive/mine``: the person's running jobs and the finished ones not closed (the bar, AC-7).
- ``POST /api/rearchive/{id}/cancel`` (the starter or the operator, AC-6), ``/close`` (the starter, a finished job),
  ``/retry`` (the starter: a new job of the failed entries, AC-12).

For the operator:
- ``POST /api/rearchive/all/plan`` and ``POST /api/rearchive/all``: every entry of the server (AC-3).
- ``GET /api/rearchive/jobs``: every running job with its starter (the card "Archiv verwalten").
- ``GET /api/rearchive/queue?running=&waiting=&failed=``: the sections of the queue, the first 100 rows each unless more
  are asked for (AC-9); other accounts' entries with their website only (EC-2).
- ``POST /api/rearchive/queue/{entry_id}/retry``: a failed entry waits again (AC-10);
  ``POST /api/rearchive/queue/retry``: all failed entries as a job.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..deps import Account, DbSession, OperatorAccount, browser_only
from ..errors import error
from ..services import rearchive

router = APIRouter(tags=["rearchive"])


class Scope(BaseModel):
    list_id: int | None = None
    sublists: bool = False
    ids: list[int] | None = Field(default=None, max_length=rearchive.MOST_SELECTED * 10)
    key: str = Field(default="", max_length=64)


class Keyed(BaseModel):
    key: str = Field(default="", max_length=64)


def _browser(request: Request) -> None:
    """EC-1: no key of the extension, of a device or of a program starts or stops a job."""
    if request.headers.get("authorization"):
        raise browser_only()


def _plan(db: DbSession, account_id: int, body: Scope) -> rearchive.Plan:
    if body.ids is not None:
        return rearchive.plan_selection(db, account_id, body.ids)
    if body.list_id is None:
        raise error("invalid_input", "The input is not valid.", 422, fields=["list_id", "ids"])
    return rearchive.plan_list(db, account_id, body.list_id, body.sublists)


def _started(db: DbSession, account: Any, plan: rearchive.Plan, job: Any) -> JSONResponse:
    shown = rearchive.describe(db, [job], account)[0] if job is not None else None
    return JSONResponse({"job": shown, "plan": plan.shown(db, with_ids=True)}, status_code=201)


@router.post("/api/rearchive/plan", summary="What archiving a list or a selection again would take")
def plan(body: Scope, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    _browser(request)
    return _plan(db, account.id, body).shown(db)


@router.post("/api/rearchive", summary="Archive a list or a selection again, as a job", status_code=201)
def start(body: Scope, request: Request, account: Account, db: DbSession) -> JSONResponse:
    _browser(request)
    found = _plan(db, account.id, body)
    scope = "selection" if body.ids is not None else "list"
    job = rearchive.start(db, account.id, found, scope=scope, list_id=body.list_id if scope == "list" else None,
                          sublists=body.sublists and scope == "list", key=body.key)
    return _started(db, account, found, job)


@router.get("/api/rearchive/mine", summary="My running jobs and the finished ones not closed yet")
def mine(account: Account, db: DbSession) -> dict[str, Any]:
    return {"jobs": rearchive.mine(db, account)}


@router.post("/api/rearchive/all/plan", summary="What archiving every entry of the server again would take")
def all_plan(operator: OperatorAccount, db: DbSession) -> dict[str, Any]:
    return rearchive.plan_all(db, operator.id).shown(db)


@router.post("/api/rearchive/all", summary="Archive every entry of the server again, as a job", status_code=201)
def all_start(body: Keyed, operator: OperatorAccount, db: DbSession) -> JSONResponse:
    found = rearchive.plan_all(db, operator.id)
    job = rearchive.start(db, operator.id, found, scope="all", wide=True, key=body.key)
    return _started(db, operator, found, job)


@router.get("/api/rearchive/jobs", summary="Every running job (the operator)")
def jobs(operator: OperatorAccount, db: DbSession) -> dict[str, Any]:
    return {"jobs": rearchive.running_jobs(db, operator)}


@router.get("/api/rearchive/queue", summary="The queue of archive copies (the operator)")
def queue(operator: OperatorAccount, db: DbSession,
          running: int = Query(default=rearchive.QUEUE_ROWS, ge=1, le=rearchive.QUEUE_MOST),
          waiting: int = Query(default=rearchive.QUEUE_ROWS, ge=1, le=rearchive.QUEUE_MOST),
          failed: int = Query(default=rearchive.QUEUE_ROWS, ge=1, le=rearchive.QUEUE_MOST)) -> dict[str, Any]:
    return rearchive.queue(db, operator, {"running": running, "waiting": waiting, "failed": failed})


@router.post("/api/rearchive/queue/retry", summary="Try every failed entry again, as a job", status_code=201)
def queue_retry_all(body: Keyed, operator: OperatorAccount, db: DbSession) -> JSONResponse:
    found = rearchive.plan_failed(db, operator.id)
    job = rearchive.start(db, operator.id, found, scope="retry", wide=True, key=body.key)
    return _started(db, operator, found, job)


@router.post("/api/rearchive/queue/{entry_id}/retry", summary="Try a failed entry again")
def queue_retry(entry_id: int, operator: OperatorAccount, db: DbSession) -> dict[str, Any]:
    rearchive.retry_entry(db, entry_id)
    return {"ok": True}


@router.post("/api/rearchive/{job_id}/cancel", summary="Stop a job")
def cancel(job_id: int, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    _browser(request)
    job = rearchive.job_of(db, job_id, account, operator_may=True)
    rearchive.cancel(db, job)
    return rearchive.describe(db, [job], account)[0]


@router.post("/api/rearchive/{job_id}/close", summary="Close the bar of a finished job")
def close(job_id: int, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    _browser(request)
    job = rearchive.job_of(db, job_id, account)
    rearchive.close(db, job)
    return {"ok": True}


@router.post("/api/rearchive/{job_id}/retry", summary="A new job of a job's failed entries", status_code=201)
def retry(job_id: int, body: Keyed, request: Request, account: Account, db: DbSession) -> JSONResponse:
    _browser(request)
    job = rearchive.job_of(db, job_id, account)
    made = rearchive.retry_job(db, job, account.id, key=body.key)
    shown = rearchive.describe(db, [made], account)[0] if made is not None else None
    return JSONResponse({"job": shown}, status_code=201)
