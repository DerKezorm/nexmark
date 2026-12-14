"""nexmark's side of the shared key module ``vendor/nexschluessel``: its ``AppConfig`` and the ``Store`` over
``api_keys`` (``models_mcp.ApiKey``).

nexmark's keys are MCP keys only: made by hand under Mein Konto › Verbindungen › "KI-Werkzeuge (MCP)" or by a program
that connected by OAuth ("Verbinden", the module ``mcp``). They read ("Lesen") or also write ("Lesen und schreiben")
and reach exactly the lists their account reaches, with its rights; there are no areas to choose. Prefix ``nmk_``, the
one the keys of connected browser extensions have too (those stay rows of ``api_tokens``, ``extension``, and are no
keys of this module). The operator's switch is "MCP-Zugang" (``mcp_enabled``), off on every installation. The module
asks every app for the switch ``api`` too; nexmark has no API keys, so it stays on, opens nothing and is not shown
(``frontend/src/mcp/cards.tsx``).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Account
from ..models_mcp import ApiKey
from ..security import account_out
from ..vendor import nexschluessel
from ..vendor.nexschluessel import Area, Holder, Key, KeyChange, NewKey
from . import settings_service

#: The prefix of every key of nexmark (B3).
PREFIX = "nmk_"
RIGHTS = (nexschluessel.RIGHT_READ, nexschluessel.RIGHT_WRITE)

CONFIG = nexschluessel.AppConfig(
    app_name="nexmark",
    kinds=(
        nexschluessel.KeyKind(id=nexschluessel.KIND_MCP, prefix=PREFIX, rights=RIGHTS,
                              switch=nexschluessel.SWITCH_MCP, programs_count=True),
    ),
    switches=(nexschluessel.SWITCH_API, nexschluessel.SWITCH_MCP),
    programs=True,
    mcp_path="/api/mcp",
)

#: The operator's switches under the names nexmark stores them by.
SWITCH_KEYS = {nexschluessel.SWITCH_API: "api_enabled", nexschluessel.SWITCH_MCP: "mcp_enabled"}


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _key(row: ApiKey) -> Key:
    return Key(
        id=row.id,
        account_id=row.account_id,
        kind=nexschluessel.KIND_MCP,
        name=row.name,
        right=row.right if row.right in RIGHTS else nexschluessel.RIGHT_READ,
        prefix=row.prefix,
        created_at=_aware(row.created_at),
        last_used_at=_aware(row.last_used_at),
        expires_at=_aware(row.expires_at),
        blocked_at=_aware(row.blocked_at),
        program=row.client_id is not None,
    )


class SchluesselStore:
    """``nexschluessel.Store`` over ``api_keys``, inside one session (one request)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _rows(self, *where: object) -> list[Key]:
        query = select(ApiKey).where(*where).order_by(ApiKey.id.desc())  # type: ignore[arg-type]
        return [_key(row) for row in self.db.scalars(query)]

    def keys_of(self, account_id: object) -> list[Key]:
        return self._rows(ApiKey.account_id == int(str(account_id)))

    def all_keys(self) -> list[Key]:
        return self._rows()

    def key(self, key_id: object) -> Key | None:
        try:
            row = self.db.get(ApiKey, int(str(key_id)))
        except ValueError:
            return None
        return _key(row) if row is not None else None

    def key_by_hash(self, token_hash: str) -> Key | None:
        row = self.db.scalar(select(ApiKey).where(ApiKey.token_hash == token_hash))
        return _key(row) if row is not None else None

    def add_key(self, new: NewKey) -> Key:
        row = ApiKey(account_id=int(str(new.account_id)), name=new.name, right=new.right, token_hash=new.token_hash,
                     prefix=new.prefix, created_at=new.created_at, expires_at=new.expires_at)
        self.db.add(row)
        self.db.flush()
        return _key(row)

    def change_key(self, key_id: object, change: KeyChange) -> Key:
        row = self.db.get(ApiKey, int(str(key_id)))
        assert row is not None
        if change.name is not None:
            row.name = change.name
        if change.right is not None:
            row.right = change.right
        self.db.flush()
        return _key(row)

    def remove_key(self, key_id: object) -> None:
        from ..models_mcp import McpSpent, McpToolRight

        row = self.db.get(ApiKey, int(str(key_id)))
        if row is not None:
            self.db.query(McpSpent).filter(McpSpent.key_id == row.id).delete()
            self.db.query(McpToolRight).filter(McpToolRight.key_id == row.id).delete()
            self.db.delete(row)
            self.db.flush()

    def set_blocked(self, key_id: object, when: datetime | None) -> None:
        row = self.db.get(ApiKey, int(str(key_id)))
        if row is not None:
            row.blocked_at = when
            self.db.flush()

    def touch(self, key_id: object, when: datetime) -> None:
        row = self.db.get(ApiKey, int(str(key_id)))
        if row is not None:
            row.last_used_at = when
            self.db.flush()

    def holder(self, account_id: object) -> Holder | None:
        row = self.db.get(Account, int(str(account_id)))
        if row is None:
            return None
        return Holder(id=row.id, name=row.name, display_name=row.display_name or "", out=account_out(row))

    def areas_of(self, account_id: object, kind: str) -> list[Area]:
        """A key reaches what its account reaches (MARK-17 AC-2): no areas to choose."""
        return []

    def keys_wait(self, account_id: object) -> bool:
        """The account owes a second factor, by the rule of the shared account module (``second_factor`` without a
        session: a provider's check for one sign-in does not count for keys)."""
        from ..vendor import nexkonten
        from .konten_store import KontenStore

        return KontenStore(self.db).second_factor(int(str(account_id))) == nexkonten.SECOND_FACTOR_REQUIRED

    def switch(self, name: str) -> bool:
        return bool(settings_service.get(self.db, SWITCH_KEYS[name]))

    def set_switch(self, name: str, on: bool) -> None:
        settings_service.save(self.db, {SWITCH_KEYS[name]: bool(on)}, commit=False)

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
