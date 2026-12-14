"""nexschluessel contract tests: nexmark's adapter (copied once from the module's template, now nexmark's file).

The contract tests in ``backend/tests/nexschluessel/`` run the module inside nexmark: its store over ``api_keys``
(``services/schluessel_store.py``), its routes under ``/api/connections`` and the route an MCP key reaches,
``POST /api/mcp``. The database is the one of the test session (``tests/conftest.py`` empties it before every test).
nexmark's keys are MCP keys only, reading or writing, never limited to areas. The operator's MCP switch is off on a
fresh installation; here it is on, as an operator would have it, so that keys can be made (the contract switches it
off where it tests the switch).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from schluessel_contract import LegacyKey, StandardAdapter

NAMES = {"owner": "owner", "other": "other", "operator": "keeper"}


class Adapter(StandardAdapter):
    package = "app.vendor.nexschluessel"
    prefix = "/api/connections"

    def start(self) -> None:
        from fastapi.testclient import TestClient

        from app.db import SessionLocal
        from app.main import app
        from app.models import MEMBER, OPERATOR
        from app.services import settings_service
        from tests.conftest import TAB, make_account

        self._accounts = {
            role: make_account(name, OPERATOR if role == "operator" else MEMBER) for role, name in NAMES.items()
        }
        self._clients: dict[str, Any] = {}
        self._main = TestClient(app, base_url="http://testserver", headers=TAB)
        self._main.__enter__()
        with SessionLocal() as db:
            settings_service.save(db, {"mcp_enabled": True})

    def stop(self) -> None:
        for client in self._clients.values():
            client.close()
        self._main.__exit__(None, None, None)

    def config(self) -> Any:
        from app.services.schluessel_store import CONFIG

        return CONFIG

    def client(self, role: str) -> Any:
        from tests.conftest import new_client

        if role not in self._clients:
            self._clients[role] = new_client(None if role == "anonymous" else self._accounts[role])
        return self._clients[role]

    def legacy_keys(self) -> list[LegacyKey]:
        """nexmark had no MCP keys before the module; the only form is the row its store writes, a key that reads."""
        return [LegacyKey("MCP key", "mcp", "nmk_", "read")]

    def make_legacy(self, spec: LegacyKey, *, account: str = "owner", expired: bool = False) -> str:
        """The row as ``SchluesselStore.add_key`` writes it (SHA-256 of the whole key, the visible start, 90 days); a
        connected browser extension's key beside it (``api_tokens``), which is never a key of the module."""
        from app.db import SessionLocal
        from app.models import ApiToken, utcnow
        from app.models_mcp import ApiKey

        token = spec.prefix + secrets.token_urlsafe(32)
        now = utcnow()
        with SessionLocal() as db:
            db.add(ApiKey(account_id=self._accounts[account].id, name=spec.label, right=spec.right,
                          token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                          prefix=token[: len(spec.prefix) + 4], created_at=now,
                          expires_at=now - timedelta(hours=1) if expired else now + timedelta(days=90)))
            db.add(ApiToken(account_id=self._accounts[account].id, kind="extension", name="Firefox",
                            token_hash=secrets.token_hex(32), prefix="nmk_"))
            db.commit()
        return token

    def probe(self, kind: str, secret: str) -> int:
        return self.client("anonymous").post(
            "/api/mcp", headers={"Authorization": f"Bearer {secret}"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).status_code

    def owe_factor(self) -> None:
        """The operator requires a second factor; the owner has none. Its browser signed in through a provider that
        checks the second factor itself, so the page opens while the keys rest: the provider's check for one sign-in
        does not count for keys."""
        from app.db import SessionLocal
        from app.models import Account
        from app.security import SESSION_COOKIE, start_session
        from app.services import settings_service

        with SessionLocal() as db:
            settings_service.save(db, {"two_factor_required": True})
            row = db.get(Account, self._accounts["owner"].id)
            assert row is not None
            token = start_session(db, row, "127.0.0.1", "contract", provider_checked=True)
        self.client("owner").cookies.set(SESSION_COOKIE, token)

    def foreign_area(self) -> Any:
        """nexmark's keys are never limited to areas."""
        return None
