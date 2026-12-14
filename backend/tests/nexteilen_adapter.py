"""nexteilen contract tests: nexmark's adapter (copied once from the module's template, now nexmark's file).

The contract tests in ``backend/tests/nexteilen/`` run the module inside nexmark: its configuration
(``services/sharing.py``), its routes under ``/api/sharing`` (nexmark has no iPhone app ways yet), a list as the thing
(``read``/``edit``, a link for guests with a password and the switch ``show_notes``), the sidebar (``GET /api/lists``:
own and "Mit mir geteilt") as what a person sees, and the guest page's API (``/api/g/<token>``, MARK-12) as what a
guest's browser opens. The database is the one of the test session.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from teilen_contract import StandardAdapter

ROLES = ("owner", "friend", "other")
TAB = {"X-Nexmark-Client": "tab-teilen00"}
_names = itertools.count()


class Adapter(StandardAdapter):
    package = "app.vendor.nexteilen"
    post_package = "app.vendor.nexpost"
    prefix = "/api/sharing"
    app_prefix: str | None = None
    hello: str | None = None
    has_owner = True
    words_places: tuple[str, ...] = ("frontend/src",)
    old_words_kept: tuple[tuple[str, str, str], ...] = ()
    hands_over = True

    def start(self) -> None:
        from app.db import SessionLocal
        from app.models import MEMBER, OPERATOR, Account
        from app.security import hash_password
        from app.services import sharing

        sharing.install()
        sharing.configure()
        self.ids: dict[str, int] = {}
        self.clients: list[Any] = []
        run = next(_names)
        with SessionLocal() as db:
            for role in ROLES:
                row = Account(name=f"teilen{run}{role}", display_name=f"{role.capitalize()} {run}",
                              email=f"{role}{run}@example.com", role=OPERATOR if role == "owner" else MEMBER,
                              password_hash=hash_password("correct horse battery"))
                db.add(row)
                db.commit()
                self.ids[role] = row.id

    def stop(self) -> None:
        for found in self.clients:
            found.close()

    def client(self, role: str) -> Any:
        from fastapi.testclient import TestClient

        from app.db import SessionLocal
        from app.main import app
        from app.models import Account
        from app.security import SESSION_COOKIE, start_session

        made = TestClient(app, base_url="https://mark.example.com", headers=TAB)
        if role in self.ids:
            with SessionLocal() as db:
                row = db.get(Account, self.ids[role])
                assert row is not None
                made.cookies.set(SESSION_COOKIE, start_session(db, row, "127.0.0.1", "contract"))
        self.clients.append(made)
        return made

    def device(self, role: str) -> Any:
        raise NotImplementedError("nexmark has no app ways yet")

    def account_id(self, role: str) -> Any:
        return self.ids[role]

    def address(self, role: str) -> str:
        from app.db import SessionLocal
        from app.models import Account

        with SessionLocal() as db:
            row = db.get(Account, self.ids[role])
            assert row is not None
            return row.email

    def thing(self) -> tuple[str, Any]:
        made = self.client("owner").post("/api/lists", json={"name": f"Urlaub {next(_names)}", "color": "blue",
                                                              "symbol": "plane", "watch_defaults": []})
        assert made.status_code == 200, made.text
        return "list", made.json()["id"]

    def guest_thing(self) -> tuple[str, Any] | None:
        return self.thing()

    def unshareable(self) -> tuple[str, Any] | None:
        listed = self.client("owner").get("/api/lists").json()
        inbox = next(row for row in listed["own"] if row["inbox"])
        return "list", inbox["id"]

    def sees(self, role: str, kind: str, thing_id: Any) -> bool:
        listed = self.client(role).get("/api/lists")
        assert listed.status_code == 200, listed.text
        body = listed.json()
        return any(row["id"] == thing_id for row in body["own"] + body["shared"])

    def _token(self, url: str) -> str:
        path = urlsplit(url).path
        assert path.startswith("/g/"), url
        return path.removeprefix("/g/")

    def guest_visit(self, url: str, password: str | None = None, mark: str | None = None) -> tuple[str, str | None]:
        from app.routers.guest import MARK_COOKIE

        guest = self.client("anonymous")
        token = self._token(url)
        if mark:
            guest.cookies.set(MARK_COOKIE, mark, path=f"/api/g/{token}")
        if password is not None:
            answer = guest.post(f"/api/g/{token}/password", json={"password": password})
            if answer.status_code == 429:
                return "locked", None
            if answer.status_code == 401:
                return "wrong", None
            if answer.status_code == 404:
                return "gone", None
            assert answer.status_code == 200, answer.text
            mark = answer.cookies.get(MARK_COOKIE) or guest.cookies.get(MARK_COOKIE) or mark
            if mark:
                guest.cookies.set(MARK_COOKIE, mark, path=f"/api/g/{token}")
        page = guest.get(f"/api/g/{token}")
        if page.status_code == 404:
            return "gone", None
        body = page.json()
        state = body["state"]
        if state == "open":
            return "open", mark
        return state, None

    def guest_opens(self, url: str) -> bool:
        return self.client("anonymous").get(f"/api/g/{self._token(url)}").status_code == 200

    def guest_option_shows(self, url: str, key: str, mark: str | None = None) -> bool:
        assert key == "show_notes", key
        page = self.client("anonymous").get(f"/api/g/{self._token(url)}")
        assert page.status_code == 200, page.text
        return bool(page.json()["list"]["show_notes"])

    def allow_guest_links(self, allowed: bool) -> None:
        from app.db import SessionLocal
        from app.services import settings_service

        with SessionLocal() as db:
            settings_service.save(db, {"guest_links": allowed})

    def option_shows(self, role: str, kind: str, thing_id: Any, key: str) -> bool:
        raise NotImplementedError("a share of a list has no switches")

    def switch_share_mail(self, role: str, on: bool) -> None:
        response = self.client(role).put("/api/notify", json={"shared": on})
        assert response.status_code == 200, response.text
        assert response.json()["shared"] is on

    def block(self, role: str) -> None:
        from app.db import SessionLocal
        from app.models import Account, utcnow

        with SessionLocal() as db:
            row = db.get(Account, self.ids[role])
            assert row is not None
            row.blocked_at = utcnow()
            db.commit()

    def unblock(self, role: str) -> None:
        from app.db import SessionLocal
        from app.models import Account

        with SessionLocal() as db:
            row = db.get(Account, self.ids[role])
            assert row is not None
            row.blocked_at = None
            db.commit()

    @contextmanager
    def store(self) -> Iterator[Any]:
        from app.db import SessionLocal
        from app.services.sharing import TeilenStore

        with SessionLocal() as db:
            yield TeilenStore(db, base="https://mark.example.com")
