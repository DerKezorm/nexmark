"""Tokens of paired devices (with an iPhone app, later) and the keys of connected browser extensions (``extension``,
MARK-13; ``nmk_``, the prefix the API and MCP keys of MARK-17 share).

A token acts as its account and never sees more. The token itself is shown once; only its SHA-256 is stored, with its
first characters to tell tokens apart. It travels in ``Authorization: Bearer``, never in an address, and never reaches
the log. A blocked or deleted account's tokens count for nothing at once; a token the operator blocked
(``blocked_at``) opens nothing.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import TOKEN_DEVICE, Account, ApiToken, utcnow
from ..security import account_out

logger = logging.getLogger("nexmark.api")

#: A connected browser extension (MARK-13); its rows are the list "Verbundene Browser".
TOKEN_EXTENSION = "extension"
KINDS = (TOKEN_DEVICE, TOKEN_EXTENSION)
LEVELS = ("read", "write")
PREFIXES = {TOKEN_DEVICE: "nmd_", TOKEN_EXTENSION: "nmk_"}
#: ``last_used_at`` is written at most this often.
USED_EVERY = timedelta(minutes=1)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def make(db: Session, account: Account, name: str, *, kind: str = TOKEN_DEVICE, level: str = "write",
         days: int | None = None, commit: bool = True) -> tuple[ApiToken, str]:
    """A new token; the token itself is returned once and never stored."""
    if kind not in KINDS or level not in LEVELS:
        raise ValueError("unknown kind or level")
    token = PREFIXES[kind] + secrets.token_urlsafe(32)
    row = ApiToken(
        account_id=account.id, kind=kind, name=name.strip()[:100] or kind, level=level, token_hash=digest(token),
        prefix=token[: len(PREFIXES[kind]) + 4],
        expires_at=utcnow() + timedelta(days=days) if days else None,
    )
    db.add(row)
    if commit:
        db.commit()
    else:
        db.flush()
    # The token's number only: never a piece of the secret.
    logger.info("Token made account=%s kind=%s token_id=%s", account.name, kind, row.id)
    return row, token


def authenticate(db: Session, token: str | None, kinds: tuple[str, ...] = KINDS) -> tuple[Account, ApiToken] | None:
    """The account and the token behind a bearer token, or None: unknown, of another kind than ``kinds``, run out,
    blocked by the operator, or its account blocked or deleted. Each route names the kinds it takes."""
    if not token or len(token) > 200:
        return None
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest(token)))
    if row is None or row.kind not in kinds or row.blocked_at is not None:
        return None
    now = utcnow()
    if row.expires_at is not None and row.expires_at <= now:
        return None
    account = db.get(Account, row.account_id)
    if account is None or account_out(account):
        return None
    if row.last_used_at is None or now - row.last_used_at > USED_EVERY:
        row.last_used_at = now
        db.commit()
    return account, row


def revoke_all(db: Session, account_id: int) -> int:
    """Every token of the account goes (a block or a delete). Its paired devices are told why when they call next
    (``account_blocked``)."""
    result = db.execute(delete(ApiToken).where(ApiToken.account_id == account_id))
    db.commit()
    return int(getattr(result, "rowcount", 0) or 0)
