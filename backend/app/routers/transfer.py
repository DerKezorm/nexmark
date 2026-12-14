"""Settings › "Import und Export": the import (MARK-15) and the export (MARK-16). Only for the page in a signed-in
browser (never a key); every import and export belongs to its account, somebody else's answers like none.

- ``GET /api/transfer/imports``: ``limits`` (``file_mb`` for bookmark files and Linkwarden exports, ``zip_mb`` for a
  nexmark ZIP) and ``current``, the account's latest import (or null): ``id``, ``source``, ``file_name``, ``state``
  (``reading``, ``read``, ``running``, ``done``, ``failed``), ``error`` (``not_bookmarks``, ``not_linkwarden``,
  ``not_nexmark``, ``zip_newer``, ``zip_broken``, ``empty``, ``too_large``, ``lw_address``, ``lw_home``,
  ``lw_unreachable``, ``lw_key``, ``lw_version``), ``summary`` (``links``, ``known``, ``tags``, ``not_web``,
  ``invalid``, ``collections`` with ``key``/``name``/``count``/``known``, ``suggest`` per collection, ``archive``
  and ``archive_bytes`` from a Linkwarden server, ``versions``/``shots``/``copies`` from a ZIP), ``total``, ``done``,
  ``result`` (``lists_new``, ``lists_used``, ``entries``, ``skipped`` and ``examples`` per reason: ``known``,
  ``in_list``, ``not_web``, ``invalid``, ``not_chosen``) and ``lists`` (the account's own lists, the targets).
- ``POST /api/transfer/imports?source=<source>&name=<file>`` (``bookmarks``, ``linkwarden``, ``nexmark``, ``pocket``,
  ``wallabag``, ``omnivore``) with the file as the body: the
  import starts reading. Too large: 413 ``too_large`` with ``max_mb`` (EC-14). A running import: 409
  ``import_running``.
- ``POST /api/transfer/imports/linkwarden`` with ``url`` and ``key``: reads a Linkwarden server directly (AC-10).
- ``POST /api/transfer/imports/{id}/start`` with the plan (``targets``, ``tags``, ``notes``, ``skip_known``,
  ``archive``, ``watchers``): starts the import; a second time changes nothing (EC-10).
- ``DELETE /api/transfer/imports/{id}``: "Abbrechen" before the start, or the result put away after the end.
- ``GET /api/transfer/exports``: ``own`` and ``shared`` lists to choose from (``id``, ``name``, ``inbox``/``owner``,
  ``count``, ``shots`` and ``copies`` in bytes) and ``exports``, the account's exports (``id``, ``format`` html, zip
  or csv, ``lists``, ``shared``, ``shots``, ``copies``, ``state`` waiting, running, done, failed or expired,
  ``error``, ``size``, ``entries``, ``created_at``, ``finished_at``, ``expires_at``).
- ``POST /api/transfer/exports`` with ``format``, ``lists`` (``own`` or a list's number), ``shared``, ``shots``,
  ``copies`` and ``key``: asks for an export; a second click answers the same one (EC-12).
- ``GET /api/transfer/exports/{id}/file``: the file of a done export, only to its account (EC-8).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..db import SessionLocal
from ..deps import Account, DbSession, browser_only
from ..errors import error
from ..models_transfer import ImportJob
from ..services import exporter, import_sources, importer, transfer_worker

router = APIRouter(prefix="/api/transfer", tags=["transfer"])


def _browser(request: Request) -> None:
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        raise browser_only()


Browser = Depends(_browser)


def _own_import(db: DbSession, account_id: int, job_id: int) -> ImportJob:
    job = db.get(ImportJob, job_id)
    if job is None or job.account_id != account_id:
        raise error("not_found", "Not found.", 404)
    return job


class ServerIn(BaseModel):
    url: str = ""
    key: str = ""


@router.get("/imports", summary="The latest import of the account and the upload limits",
            dependencies=[Browser])
def current(account: Account, db: DbSession) -> dict[str, Any]:
    job = importer.latest(db, account.id)
    return {"limits": importer.limits(), "current": importer.view(db, job) if job is not None else None}


def _too_large(most: int) -> Exception:
    return error("too_large", "The file is too large.", 413, max_mb=max(1, most // (1024 * 1024)))


def _begin(account_id: int, source: str, name: str) -> tuple[int, Path]:
    with SessionLocal() as db:
        job, path = importer.begin_upload(db, account_id, source, name)
        return job.id, path


def _view(job_id: int) -> dict[str, Any]:
    with SessionLocal() as db:
        job = db.get(ImportJob, job_id)
        if job is None:
            raise error("not_found", "Not found.", 404)
        return importer.view(db, job)


@router.post("/imports", summary="Upload a file to import", dependencies=[Browser])
async def upload(request: Request, account: Account, source: str = "", name: str = "") -> dict[str, Any]:
    most = importer.zip_most() if source in importer.ZIPS else import_sources.FILE_MOST
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > most:
        raise _too_large(most)
    job_id, path = await run_in_threadpool(_begin, account.id, source, name)
    received = 0
    try:
        handle = await run_in_threadpool(path.open, "wb")
        try:
            async for chunk in request.stream():
                received += len(chunk)
                if received > most:
                    raise _too_large(most)
                handle.write(chunk)
        finally:
            handle.close()
    except BaseException:
        await run_in_threadpool(importer.abandon, job_id)
        raise
    transfer_worker.wake()
    return await run_in_threadpool(_view, job_id)


@router.post("/imports/linkwarden", summary="Read a Linkwarden server directly", dependencies=[Browser])
def from_server(body: ServerIn, account: Account, db: DbSession) -> dict[str, Any]:
    job = importer.begin_server(db, account.id, body.url, body.key)
    transfer_worker.wake()
    return importer.view(db, job)


@router.post("/imports/{job_id}/start", summary="Start an import that was read", dependencies=[Browser])
def start(job_id: int, body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    job = _own_import(db, account.id, job_id)
    importer.start(db, job, body)
    transfer_worker.wake()
    return importer.view(db, job)


@router.delete("/imports/{job_id}", status_code=204, summary="Cancel an import before its start or put its result away",
               dependencies=[Browser])
def dismiss(job_id: int, account: Account, db: DbSession) -> Response:
    job = _own_import(db, account.id, job_id)
    importer.dismiss(db, job)
    return Response(status_code=204)


@router.get("/exports", summary="The lists to export and the account's exports", dependencies=[Browser])
def exports(account: Account, db: DbSession) -> dict[str, Any]:
    return {**exporter.choices(db, account.id), "exports": exporter.listing(db, account.id)}


@router.post("/exports", summary="Ask for an export", dependencies=[Browser])
def ask_export(body: dict[str, Any], account: Account, db: DbSession) -> dict[str, Any]:
    return exporter.view(exporter.ask(db, account.id, body))


@router.get("/exports/{job_id}/file", summary="Download a done export", dependencies=[Browser])
def export_file(job_id: int, account: Account, db: DbSession) -> FileResponse:
    path, name = exporter.file_of(db, account.id, job_id)
    kinds = {"html": "text/html; charset=utf-8", "zip": "application/zip", "csv": "text/csv; charset=utf-8"}
    return FileResponse(path, media_type=kinds.get(name.rsplit(".", 1)[-1], "application/octet-stream"),
                        filename=name, headers={"Cache-Control": "no-store"})
