"""Server › "Prüfen und Aufbewahren" (MARK-18): the operator's settings for checking and keeping, the numbers above
them and the room on the disk. Only operators (AC-4); every other account gets 403 like the other pages of the server.

- ``GET /api/server/check-keep``: ``values`` (as they count now), ``metrics`` (watchers, accounts, checks and errors
  of today, the next check, the page browser), ``space`` (archives, screenshots, database, free, full) and
  ``full_since``.
- ``PUT /api/server/check-keep`` with ``values`` (the whole set) and ``confirm``: stores them for all accounts. Lower
  limits that would delete versions answer 409 ``keep_less`` with ``versions`` and ``bytes`` until ``confirm`` is
  true (EC-1); a value that may not be stored answers 422 ``invalid_setting`` with ``field`` (EC-5).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..deps import DbSession, OperatorAccount
from ..errors import error
from ..services import check_keep

logger = logging.getLogger("nexmark.settings")

router = APIRouter(prefix="/api/server/check-keep", tags=["server"])


class CheckKeepIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    #: The operator saw how much the lower limits delete and agreed (EC-1).
    confirm: bool = False


def _view(db: DbSession) -> dict[str, Any]:
    found = check_keep.metrics(db)
    room = check_keep.space()
    return {
        "values": check_keep.current(db).values(),
        "metrics": {
            "watchers": found.watchers,
            "accounts": found.accounts,
            "checks_today": found.checks.today,
            "errors_today": found.checks.errors,
            "next_check": found.checks.next_at.isoformat() if found.checks.next_at else None,
            "browser": found.browser,
        },
        "space": {"used": room.used, "archives": room.archives, "screenshots": room.screenshots,
                  "database": room.database, "free": room.free, "full": room.full},
        "full_since": check_keep.full_since(db),
    }


@router.get("", summary="The settings for checking and keeping, with the numbers of the page")
def read(_operator: OperatorAccount, db: DbSession) -> dict[str, Any]:
    return _view(db)


@router.put("", summary="Store the settings for checking and keeping for all accounts")
def save(payload: CheckKeepIn, operator: OperatorAccount, db: DbSession) -> dict[str, Any]:
    try:
        new = check_keep.clean(payload.values)
    except check_keep.Invalid as exc:
        raise error("invalid_setting", "This value cannot be stored here.", 422, field=exc.field) from None
    old = check_keep.current(db)
    versions, size = check_keep.impact(db, old, new)
    if (versions or size) and not payload.confirm:
        raise error("keep_less", "The lower limits delete versions. Confirm to go on.", 409, versions=versions,
                    bytes=size)
    check_keep.save(db, old, new)
    changed = sorted(key for key, value in new.values().items() if old.values()[key] != value)
    logger.info("Checks and keeping changed keys=%s deleted_versions=%s by=%s", ",".join(changed) or "-", versions,
                operator.name)
    return _view(db)
