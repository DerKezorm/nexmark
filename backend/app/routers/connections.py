"""MCP keys (module schluessel): the routes of the shared key module for the cards "KI-Werkzeuge (MCP)" (Mein Konto ›
Verbindungen) and "Schnittstellen" (Server › Verbindungen) under ``/api/connections``, browser sessions only
(``deps.DEVICE_REFUSED_PREFIXES``). nexmark's keys are MCP keys only; programs reach nexmark through ``/api/mcp``
(``routers/mcp.py``).
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Request

from ..deps import DbSession, require_account, require_operator
from ..services import settings_service
from ..services.schluessel_store import CONFIG, SchluesselStore
from ..vendor.nexschluessel import api


def _store(db: DbSession) -> Iterator[SchluesselStore]:
    yield SchluesselStore(db)


def _address(request: Request) -> str:
    from ..db import SessionLocal

    with SessionLocal() as db:
        public = settings_service.public_url(db)
    return public or str(request.base_url).rstrip("/")


router = APIRouter()
router.include_router(api.router(config=CONFIG, store=_store, account=require_account, operator=require_operator,
                                 address=_address, tags=["keys"]))
