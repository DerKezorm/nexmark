"""nexmcp contract tests: nexmark's adapter (copied once from the module's template, now nexmark's file).

The contract tests in ``backend/tests/nexmcp/`` run the module inside nexmark: its store over ``api_keys`` and the
tables of ``models_mcp.py`` (``services/mcp.py``), the routes of ``routers/mcp.py`` and the key module's routes under
``/api/connections``. The database is the one of the test session (``tests/conftest.py`` empties it before every
test). ``owner`` and ``other`` are members with an entry each; ``operator`` switches. nexmark's own tools are tested in
``tests/test_mark17.py``; here a reading tool reads an entry, a changing one makes a list. There is no older form of
MCP to show; MCP starts off.
"""

from __future__ import annotations

from typing import Any

from mcp_contract import LegacyKey, LegacyProgram, StandardAdapter

NAMES = {"owner": "owner", "other": "other", "operator": "keeper"}


class Adapter(StandardAdapter):
    package = "app.vendor.nexmcp"
    keys_prefix = "/api/connections"
    prefix = "/api/connections/mcp"
    has_ai = False
    older_had_mcp_on = False

    def start(self) -> None:
        from fastapi.testclient import TestClient

        from app.db import SessionLocal
        from app.main import app
        from app.models import MEMBER, OPERATOR
        from app.services import entries
        from tests.conftest import TAB, make_account

        self._accounts = {
            role: make_account(name, OPERATOR if role == "operator" else MEMBER) for role, name in NAMES.items()
        }
        self._clients: dict[str, Any] = {}
        self._main = TestClient(app, base_url="http://testserver", headers=TAB)
        self._main.__enter__()
        with SessionLocal() as db:
            self._own = entries.create(db, self._accounts["owner"].id, url="https://example.com/own",
                                       list_id=None, title="Own page")[0].id
            self._foreign = entries.create(db, self._accounts["other"].id, url="https://example.com/secret",
                                           list_id=None, title="Secret of other")[0].id
        from app.services import mcp as service

        self._heard: list[tuple[str, Any]] = []
        self._notify = service.notify

        def heard(event: str, request: Any) -> None:
            self._heard.append((event, request.id))
            self._notify(event, request)

        service.notify = heard

    def start_older(self) -> None:
        """nexmark before the module had no MCP at all: its database differs in nothing the tests read."""
        self.start()

    def stop(self) -> None:
        from app.services import mcp as service

        service.notify = self._notify
        for client in self._clients.values():
            client.close()
        self._main.__exit__(None, None, None)

    def client(self, role: str) -> Any:
        from tests.conftest import new_client

        if role not in self._clients:
            self._clients[role] = new_client(None if role == "anonymous" else self._accounts[role])
        return self._clients[role]

    def config(self) -> Any:
        from app.services.mcp import CONFIG

        return CONFIG

    def keys_config(self) -> Any:
        from app.services.schluessel_store import CONFIG

        return CONFIG

    def read_call(self) -> tuple[str, dict[str, Any]]:
        return "read_entry", {"entry_id": self._own}

    def change_call(self) -> tuple[str, dict[str, Any]]:
        return "create_list", {"name": "From a program"}

    def foreign_call(self) -> tuple[str, dict[str, Any]]:
        return "read_entry", {"entry_id": self._foreign}

    def notified(self) -> list[tuple[str, Any]]:
        return list(self._heard)

    def change_arguments(self, request_id: Any, arguments: str) -> None:
        from app.db import SessionLocal
        from app.models_mcp import McpRequest

        with SessionLocal() as db:
            row = db.get(McpRequest, int(request_id))
            assert row is not None
            row.arguments = arguments
            db.commit()

    def legacy_keys(self) -> list[LegacyKey]:
        return []

    def legacy_program(self) -> LegacyProgram | None:
        return None
