"""MARK-1, the frame: what the server has to keep before there is a list.

AC-1 the setup of a fresh server, AC-4 a backup holds the database, the key and every file of the page archive, AC-5
it comes back whole on a new server and the features' steps after a restore see it, AC-6 the built-in languages of
the module sprachen, AC-7 a visitor without a session gets nothing but the sign-in while the pages of a public link
stay outside it (and the address for guests answers nothing else, EC-3), EC-1 a session that ended changes nothing,
EC-2 the app starts without a headless browser, EC-4 no mail server: a letter waits and nothing fails, EC-7 a backup
of an older version takes the defaults of new settings, EC-8 a wrong variable or data folder stops the start with
the reason in the log and no port opened. What the page shows is ``frontend/src/mark1.test.tsx``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import config, guest_host
from app.db import SessionLocal
from app.main import app as the_app
from app.models import OPERATOR, Account, AuthSession
from app.services import backup_hooks, backups, locales, settings_service, storage
from app.vendor import nexpost, nexsprachen

from .conftest import SETUP_CODE, make_account

GOOD = "a long enough password"
BACKEND = Path(__file__).resolve().parents[1]


def _archive_dir() -> Path:
    return config.get_settings().archive_dir


def _put_in_archive(rel: str, content: bytes) -> Path:
    path = _archive_dir() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


# --- AC-1 -----------------------------------------------------------------------------------------------------------


def test_mark1_ac1_a_fresh_server_leads_through_the_setup_of_the_module_konten(client: TestClient) -> None:
    state = client.get("/api/setup").json()
    assert state["needs_setup"] is True and state["signed_in"] is False and state["code_required"] is True
    wrong = client.post("/api/setup", json={"code": "not the code", "display_name": "Boss", "password": GOOD})
    assert wrong.status_code in (401, 403, 422) and wrong.json()["detail"]["code"] == "setup_code_wrong"
    made = client.post("/api/setup", json={"code": SETUP_CODE, "display_name": "Boss", "password": GOOD})
    assert made.status_code == 200 and made.json()["role"] == OPERATOR
    after = client.get("/api/setup").json()
    assert after["needs_setup"] is False and after["signed_in"] is True
    assert client.get("/api/auth/me").json()["name"] == "boss"


# --- AC-4 -----------------------------------------------------------------------------------------------------------


def test_mark1_ac4_a_backup_holds_the_database_the_key_and_every_file_of_the_page_archive(client: TestClient,
                                                                                           operator: Account) -> None:
    shot = b"\x89PNG a screenshot of a version"
    _put_in_archive("7/12/screen.png", shot)
    _put_in_archive("7/12/page.txt", b"the text of the page")
    made = backups.create(kind=backups.MANUAL)
    with zipfile.ZipFile(backups.folder() / made.name) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read(backup_hooks.MANIFEST))
        assert archive.read("archive/7/12/screen.png") == shot
    # The key goes in when it lies in the data folder (the tests set NEXMARK_SECRET_KEY instead).
    assert names - {backup_hooks.SECRET_ENTRY} == {backup_hooks.MANIFEST, backup_hooks.DATABASE_ENTRY,
                                                   "archive/7/12/screen.png", "archive/7/12/page.txt"}
    assert manifest["archive"]["7/12/screen.png"] == [len(shot), hashlib.sha256(shot).hexdigest()]
    assert manifest["files"] == 2 and manifest["bytes"] == len(shot) + len(b"the text of the page")
    described = backup_hooks.NexmarkHooks().describe(backups.folder() / made.name)
    assert described.facts == {"accounts": 1, "files": 2}
    checked = backup_hooks.NexmarkHooks().check(backups.folder() / made.name)
    assert checked.database_ok is True and checked.files_ok is True and checked.damaged == []


def test_mark1_ac4_only_the_files_of_the_archive_go_in_never_a_link_out_of_it(client: TestClient, operator: Account,
                                                                              tmp_path: Path) -> None:
    secret = tmp_path / "outside.txt"
    secret.write_bytes(b"not nexmark's")
    _put_in_archive("1/screen.png", b"shot")
    (_archive_dir() / "1" / "link.txt").symlink_to(secret)
    # A hidden work file (a half written screenshot of a fetch): no name the archive allows.
    _put_in_archive("1/.screen.png.part", b"half")
    made = backups.create(kind=backups.MANUAL)
    with zipfile.ZipFile(backups.folder() / made.name) as archive:
        archived = [name for name in archive.namelist() if name.startswith("archive/")]
        assert archived == ["archive/1/screen.png"]
        assert not any(b"not nexmark's" in archive.read(name) for name in archive.namelist())


def test_mark1_ac4_the_features_count_their_tables_and_keep_out_what_does_not_belong(client: TestClient,
                                                                                     operator: Account) -> None:
    """The hooks the features take (``count`` for lists, entries, watchers; ``keep_out``): the manifest and the
    facts beside a backup count what the archive holds."""
    with sqlite3.connect(config.get_settings().database_path) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS test_lists (id INTEGER PRIMARY KEY, gone INTEGER)")
        connection.execute("DELETE FROM test_lists")
        connection.executemany("INSERT INTO test_lists (gone) VALUES (?)", [(0,), (0,), (1,)])
    backup_hooks.count("lists", "test_lists")

    @backup_hooks.keep_out
    def gone(copy: sqlite3.Connection) -> None:
        copy.execute("DELETE FROM test_lists WHERE gone = 1")

    try:
        made = backups.create(kind=backups.MANUAL)
        described = backup_hooks.NexmarkHooks().describe(backups.folder() / made.name)
    finally:
        backup_hooks.KEEP_OUT.remove(gone)
        del backup_hooks.COUNTED["lists"]
        with sqlite3.connect(config.get_settings().database_path) as connection:
            connection.execute("DROP TABLE test_lists")
    assert described.facts == {"accounts": 1, "lists": 2, "files": 0}


def test_mark1_ac4_a_changed_screenshot_or_a_stray_member_makes_the_backup_damaged(client: TestClient,
                                                                                    operator: Account,
                                                                                    tmp_path: Path) -> None:
    _put_in_archive("3/screen.png", b"the real screenshot")
    made = backups.create(kind=backups.MANUAL)
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(backups.folder() / made.name) as original, zipfile.ZipFile(tampered, "w") as copy:
        for name in original.namelist():
            body = original.read(name)
            copy.writestr(name, b"the fake screenshot" if name == "archive/3/screen.png" else body)
        copy.writestr("files/somewhere/else.jpg", b"not in a backup of nexmark")
    checked = backup_hooks.NexmarkHooks().check(tampered)
    assert checked.database_ok is True and checked.files_ok is False
    assert checked.damaged == ["3/screen.png", "files/somewhere/else.jpg"]


# --- AC-5, EC-7 -----------------------------------------------------------------------------------------------------


def test_mark1_ac5_a_backup_comes_back_whole_on_a_new_server_and_the_steps_after_it_see_the_archive(
        client: TestClient, operator: Account, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Packed here, laid out and swapped in on another data folder (the new server): the database without the old
    sessions, the key, the page archive whole; the features' steps after a restore (``AFTER_RESTORE``: the watchers
    go on, MARK-5) get the restored database and the archive's folder. The run with real lists and watchers is the
    throwaway instance's."""
    _put_in_archive("9/1/screen.png", b"shot of version one")
    made = backups.create(kind=backups.MANUAL)
    source = backups.folder() / made.name
    new = tmp_path / "new-server"
    (new / "archive" / "old").mkdir(parents=True)
    (new / "archive" / "old" / "left.png").write_bytes(b"of the new server before")
    settings = SimpleNamespace(database_path=new / "nexmark.db", data_dir=new, archive_dir=new / "archive")
    monkeypatch.setattr(backup_hooks, "get_settings", lambda: settings)
    pending = tmp_path / "pending"
    pending.mkdir()
    seen: list[tuple[int, Path]] = []

    @backup_hooks.after_restore_step
    def watchers_go_on(connection: sqlite3.Connection, archive: Path) -> None:
        seen.append((connection.execute("SELECT count(*) FROM accounts").fetchone()[0], archive))

    hooks = backup_hooks.NexmarkHooks()
    try:
        hooks.unpack(source, pending)
        hooks.apply(pending)
    finally:
        backup_hooks.AFTER_RESTORE.remove(watchers_go_on)
    assert seen == [(1, new / "archive")]
    assert (new / "archive" / "9" / "1" / "screen.png").read_bytes() == b"shot of version one"
    # The archive is swapped as a whole: what lay there before is gone, nothing is set aside any more.
    assert not (new / "archive" / "old").exists()
    assert list(new.glob("archive.replaced-*")) == []
    with sqlite3.connect(new / "nexmark.db") as connection:
        assert connection.execute("SELECT name FROM accounts").fetchall() == [(operator.name,)]
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0


def test_mark1_ac5_a_failed_restore_puts_the_archive_back(client: TestClient, operator: Account,
                                                          monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    new = tmp_path / "server"
    (new / "archive").mkdir(parents=True)
    (new / "archive" / "kept.png").write_bytes(b"stays")
    settings = SimpleNamespace(database_path=new / "nexmark.db", data_dir=new, archive_dir=new / "archive")
    monkeypatch.setattr(backup_hooks, "get_settings", lambda: settings)
    pending = tmp_path / "pending"
    (pending / "archive").mkdir(parents=True)
    # No database in the staged folder: the copy fails after the archive was swapped.
    with pytest.raises(FileNotFoundError):
        backup_hooks.NexmarkHooks().apply(pending)
    assert (new / "archive" / "kept.png").read_bytes() == b"stays"


def test_mark1_ec7_settings_a_backup_does_not_know_take_their_default(client: TestClient, operator: Account) -> None:
    """An older backup knows fewer settings: what it lacks is read with the value from the factory (the schema only
    adds, ``db.init_db``; the settings fall back to ``DEFAULTS``)."""
    with SessionLocal() as db:
        settings_service.save(db, {"public_url": "https://mark.example.com"})
    with sqlite3.connect(config.get_settings().database_path) as connection:
        connection.execute("DELETE FROM settings WHERE key != 'public_url'")
    with SessionLocal() as db:
        values = settings_service.get_all(db)
    assert values["public_url"] == "https://mark.example.com"
    for key, default in settings_service.DEFAULTS.items():
        if key != "public_url":
            assert values[key] == default, key


# --- AC-6 -----------------------------------------------------------------------------------------------------------


def test_mark1_ac6_the_built_in_languages_are_those_of_the_module_sprachen(client: TestClient,
                                                                            operator: Account) -> None:
    assert locales.BUILT_IN == nexsprachen.AppConfig(app_name="x", folder=Path(".")).built_in
    listed = client.get("/api/locales").json()
    assert [(entry["code"], entry["name"], entry["built_in"]) for entry in listed] == [
        ("de", "Deutsch", True), ("en", "English", True)]
    for code in ("de", "en"):
        assert client.put("/api/me/language", json={"language": code}).json()["language"] == code


# --- AC-7, EC-3 -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/settings", "/api/server/storage/backups", "/api/accounts",
                                  "/api/server/space"])
def test_mark1_ac7_without_a_session_the_app_answers_only_sign_in_required(client: TestClient, path: str) -> None:
    make_account("kim")
    answer = client.get(path)
    assert answer.status_code == 401, (path, answer.text)
    assert answer.json()["detail"]["code"] == "sign_in_required"


def test_mark1_ac7_the_page_itself_is_the_app_which_sends_to_the_sign_in(client: TestClient) -> None:
    """The pages are one app: without a session the browser gets it and goes to /login there (``App.tsx``), with no
    data of an account in it."""
    make_account("kim")
    setup = client.get("/api/setup").json()
    assert setup["needs_setup"] is False and setup["signed_in"] is False
    assert set(setup) >= {"needs_setup", "signed_in"} and "name" not in setup and "email" not in setup


def test_mark1_ac7_the_paths_of_a_public_link_are_the_only_guest_paths() -> None:
    for path in ("/g/AbC-12_x", "/g/AbC-12_x/", "/api/g/AbC-12_x", "/api/g/AbC-12_x/entries/3", "/api/locales/de",
                 "/assets/index-1a2b.js", "/favicon.svg", "/logo.svg", "/theme.js"):
        assert guest_host.GUEST_PATHS.match(path), path
    for path in ("/", "/login", "/settings", "/api/setup", "/api/auth/me", "/api/g", "/g/../api/setup", "/b/abc",
                 "/api/accounts", "/g/abc/settings"):
        assert not guest_host.GUEST_PATHS.match(path), path


@pytest.mark.parametrize("host", ["links.example.com", "LINKS.example.com:443", "links.example.com.:8443"])
def test_mark1_ec3_the_address_for_guests_answers_the_guest_paths_only(client: TestClient, operator: Account,
                                                                       host: str) -> None:
    """Only the public links open to the outside (MARK-12), the app and its sign-in inside: on the address for guests
    nothing but the guest paths answers, whatever form of the host a proxy hands on."""
    with SessionLocal() as db:
        settings_service.save(db, {"guest_url": "https://links.example.com", "public_url": "https://mark.example.com"})
    guest_host.forget()
    walled = client.get("/api/auth/me", headers={"Host": host})
    assert walled.status_code == 404 and walled.json()["detail"]["code"] == "not_found"
    assert client.get("/api/setup", headers={"Host": host}).status_code == 404
    # A guest path passes the wall (no feature answers it yet: the route's own "not found", not the wall's).
    assert client.get("/api/locales", headers={"Host": host}).status_code == 200
    # The normal address answers everything as before.
    assert client.get("/api/auth/me", headers={"Host": "mark.example.com"}).status_code == 200


def test_mark1_ec3_without_an_address_for_guests_every_host_is_the_app(client: TestClient, operator: Account) -> None:
    guest_host.forget()
    assert settings_service.DEFAULTS["guest_url"] == ""
    assert client.get("/api/auth/me", headers={"Host": "anything.example.com"}).status_code == 200


# --- EC-1 -----------------------------------------------------------------------------------------------------------


def test_mark1_ec1_a_session_that_ended_changes_nothing_and_says_sign_in_required(client: TestClient,
                                                                                  operator: Account) -> None:
    """The page then asks for the sign-in over the place it was at (``mark1.test.tsx``); here: the change sent with
    the ended session is not half made."""
    assert client.put("/api/me/language", json={"language": "en"}).status_code == 200
    with SessionLocal() as db:
        db.execute(delete(AuthSession))
        db.commit()
    refused = client.put("/api/me/language", json={"language": "de"})
    assert refused.status_code == 401 and refused.json()["detail"]["code"] == "sign_in_required"
    with SessionLocal() as db:
        assert db.get(Account, operator.id).language == "en"


# --- EC-2 -----------------------------------------------------------------------------------------------------------


def test_mark1_ec2_the_app_starts_without_a_headless_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """No Chromium, no Playwright: the frame needs neither; the page browser of MARK-4 is loaded only when a page needs
    it, and without it the fetch says so at the entry (MARK-4 EC-10)."""
    from app.services import browser

    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    monkeypatch.setattr(browser._chromium, "checked", False)
    monkeypatch.setattr(browser, "ENGINE", [browser._chromium_render])
    with TestClient(the_app) as fresh:
        assert fresh.get("/api/health").status_code == 200
    assert browser.state() == "none"
    assert browser.render("https://example.com/", allow_home=False).error == "browser_missing"


# --- EC-4 -----------------------------------------------------------------------------------------------------------


def test_mark1_ec4_without_a_mail_server_a_letter_waits_and_nothing_fails(client: TestClient,
                                                                          operator: Account) -> None:
    """No mail server: the app knows it (``mail`` false, the hint stays in the app), and a letter a feature writes
    goes into the outbox without an error and waits there. The notice in the app itself comes with MARK-8."""
    from app.services import post_store

    assert client.get("/api/auth/me").json()["mail"] is False
    kim = make_account("kim", email="kim@example.com")
    with post_store.own_store() as store:
        to = nexpost.app_letters.recipient(store, kim.id)
        if to is None:
            to = nexpost.model.Recipient("kim@example.com", "de", "Kim", "")
        letter = nexpost.app_letters.write(to, kind="watcher.changed", subject="Eine Seite hat sich geändert",
                                           paragraphs=["Der Preis ist gefallen."], key="mark1:ec4")
        nexpost.outbox.queue(store, letter)
        store.commit()
        nexpost.outbox.run_once(store)
        store.commit()
        assert nexpost.outbox.waiting(store) in (1, None)
    assert client.get("/api/auth/me").status_code == 200


# --- EC-8 -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("variable", "value"), [("NEXMARK_SESSION_DAYS", "many"), ("NEXMARK_COOKIE_SECURE", "maybe"),
                                                 ("NEXMARK_PUBLIC_URL", "mark.example.com")])
def test_mark1_ec8_a_wrong_variable_stops_the_start_and_names_value_and_what_is_allowed(
        variable: str, value: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv(variable, value)
    config.get_settings.cache_clear()
    caplog.set_level(logging.CRITICAL, logger="nexmark")
    try:
        with pytest.raises(config.StartupError) as stopped:
            config.get_settings()
    finally:
        monkeypatch.delenv(variable)
        config.get_settings.cache_clear()
    assert stopped.value.code == 2
    said = " ".join(record.getMessage() for record in caplog.records)
    assert f"{variable} has the value {value!r}, which is not valid. Allowed:" in said


def test_mark1_ec8_a_named_data_folder_that_is_missing_stops_the_start(tmp_path: Path,
                                                                       caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.CRITICAL, logger="nexmark.storage")
    with pytest.raises(config.StartupError) as stopped:
        storage.check_data_dir(tmp_path / "not-mounted", named=True)
    assert stopped.value.code == 3
    assert str(tmp_path / "not-mounted") in caplog.text


def test_mark1_ec8_a_data_folder_nexmark_cannot_write_to_stops_the_start(tmp_path: Path,
                                                                         caplog: pytest.LogCaptureFixture) -> None:
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0o500)
    try:
        if os.access(closed, os.W_OK):
            pytest.skip("this user writes everywhere (root)")
        caplog.set_level(logging.CRITICAL, logger="nexmark.storage")
        with pytest.raises(config.StartupError) as stopped:
            storage.check_data_dir(closed, named=True)
        assert stopped.value.code == 3
        assert str(closed) in caplog.text
    finally:
        closed.chmod(0o700)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.mark.parametrize("case", ["missing", "variable"])
def test_mark1_ec8_the_server_process_ends_with_a_code_names_the_reason_and_opens_no_port(case: str,
                                                                                         tmp_path: Path) -> None:
    """The real start, as the container runs it: uvicorn with the app. It ends by itself with a code other than 0,
    the reason in its output, and the port was never opened."""
    port = _free_port()
    env = {key: value for key, value in os.environ.items() if not key.startswith("NEXMARK_")}
    env["NEXMARK_DATA_DIR"] = str(tmp_path / "not-mounted") if case == "missing" else str(tmp_path)
    if case == "variable":
        env["NEXMARK_SESSION_DAYS"] = "many"
    done = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60, check=False)
    said = done.stdout + done.stderr
    assert done.returncode != 0
    assert ("not-mounted" in said) if case == "missing" else ("NEXMARK_SESSION_DAYS has the value 'many'" in said)
    with socket.socket() as probe, pytest.raises(OSError):
        probe.settimeout(1)
        probe.connect(("127.0.0.1", port))
    assert "Uvicorn running" not in said


def test_mark1_ec8_no_operation_under_a_subpath() -> None:
    """No variable for a base path, no root path in the app, and the compose file serves at the root."""
    fields = set(config.Settings.model_fields)
    assert not fields & {"root_path", "base_path", "base_url", "subpath", "prefix", "path_prefix"}
    assert the_app.root_path == ""
    compose = (Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text(encoding="utf-8")
    assert "ROOT_PATH" not in compose and "BASE_PATH" not in compose


# --- The tables of the features: never a number twice ---------------------------------------------------------------


def test_mark1_the_tables_of_the_features_count_on_and_an_older_one_is_rebuilt_with_its_rows(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """``db.NEVER_AGAIN``: a table of nexmark's own with a number for a key never gives a number twice (a deleted
    list's number never comes back, so no old link or watcher meets a new list). One an older version made without
    ``AUTOINCREMENT`` is rebuilt once, rows and numbers unchanged."""
    from sqlalchemy import Column, Integer, String, Table, text

    from app import db as database
    from app.models import Base

    for name in database.NEVER_AGAIN:
        assert Base.metadata.tables[name].kwargs.get("sqlite_autoincrement") is True, name
    probe = Table("test_never_again", Base.metadata, Column("id", Integer, primary_key=True),
                  Column("title", String, nullable=False), sqlite_autoincrement=True)
    monkeypatch.setattr(database, "NEVER_AGAIN", ["test_never_again"])
    try:
        with database.engine.begin() as connection:
            connection.execute(text("CREATE TABLE test_never_again (id INTEGER PRIMARY KEY, title VARCHAR NOT NULL)"))
            connection.execute(text("INSERT INTO test_never_again (id, title) VALUES (1, 'Urlaub'), (5, 'Wunsch')"))
        database._count_on()
        with database.engine.begin() as connection:
            assert "AUTOINCREMENT" in connection.scalar(
                text("SELECT sql FROM sqlite_master WHERE name = 'test_never_again'")).upper()
            assert connection.execute(text("SELECT id, title FROM test_never_again ORDER BY id")).all() == [
                (1, "Urlaub"), (5, "Wunsch")]
            connection.execute(text("DELETE FROM test_never_again WHERE id = 5"))
            connection.execute(text("INSERT INTO test_never_again (title) VALUES ('Neu')"))
            assert connection.scalar(text("SELECT max(id) FROM test_never_again")) == 6
    finally:
        with database.engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS test_never_again"))
        Base.metadata.remove(probe)
