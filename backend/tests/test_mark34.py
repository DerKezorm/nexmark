"""MARK-34 Klickziel: what a click on an entry opens, chosen per account (``GET``/``PUT /api/me/click``, default
``original``), and the targets every row and entry carries (``click`` with ``reader`` and ``copy``): the newest
version with text to read, and of the newest version with any copy its HTML copy, else its PDF, else its file, else
its screenshot. Opening any target counts as read, a person with "Lesen" has all of them, a backup keeps the choice.
The page's side is ``frontend/src/mark34.test.tsx``, the real browser ``test_mark34_browser.py``."""

from __future__ import annotations

import sqlite3
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import event, select

from app import clock
from app.db import SessionLocal
from app.db import engine as db_engine
from app.models import Account
from app.models_archive import Version
from app.models_entries import Entry
from app.services import archive, backup_hooks, backups, click, entries, scheduler

from .conftest import make_account, new_client
from .test_mark3 import _list, _save, _share
from .test_mark9 import _find, _ids, _set
from .test_mark27 import _made_entry, _pdf

LONG = "Ein langer Artikel über das Ferienhaus am See, mit Steg, Sauna und Kamin. " * 6
SHORT = "Nur ein Bild."


def _saved(client, url: str, list_id: int | None = None) -> dict[str, Any]:
    answer = _save(client, url, list_id)
    assert answer.status_code == 201, answer.text
    return answer.json()


def _version(entry_id: int, *, ago: int = 0, text: str = "", html: int = 0, pdf: int = 0, file: int = 0,
             shot: int = 0, dropped: bool = False, text_dropped: bool = False) -> int:
    """A version ``ago`` minutes old with the copies given by their sizes (0: none)."""
    with SessionLocal() as db:
        version = Version(entry_id=entry_id, created_at=clock.now() - timedelta(minutes=ago), reason="change",
                          kind="page", folder=f"v{time.monotonic_ns()}", text=text, html_bytes=html, pdf_bytes=pdf,
                          file_name="file.pdf" if file else "", file_type="application/pdf" if file else "",
                          file_bytes=file, shot_bytes=shot, shot_dropped=dropped, text_dropped=text_dropped)
        db.add(version)
        db.commit()
        return version.id


def _row(client, entry_id: int, list_id: int | None = None) -> dict[str, Any]:
    answer = client.get("/api/entries", params={"list_id": list_id} if list_id else {})
    assert answer.status_code == 200, answer.text
    [row] = [item for item in answer.json()["items"] if item["id"] == entry_id]
    return row


def _click(client, entry_id: int, list_id: int | None = None) -> dict[str, Any]:
    return _row(client, entry_id, list_id)["click"]


def _copy(entry_id: int, version_id: int, kind: str) -> dict[str, Any]:
    path = {"html": "html", "pdf": "pdf", "file": "file", "shot": "shot"}[kind]
    return {"kind": kind, "version": version_id, "open": f"/api/entries/{entry_id}/versions/{version_id}/{path}"}


# --- The choice (AC-1) -----------------------------------------------------------------------------------------------


def test_ac1_the_choice_is_the_original_page_by_default_kept_at_the_account_and_checked(client, account):
    """MARK-34 AC-1: every account starts with "Originalseite öffnen"; a choice holds at once and in another browser
    of the account, leaves its other preferences alone, and nothing but the four targets is taken."""
    assert client.get("/api/me/click").json() == {"target": "original"}
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    for target in ("reader", "copy", "detail", "original", "reader"):
        answer = client.put("/api/me/click", json={"target": target})
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"target": target}
    assert client.get("/api/me/click").json() == {"target": "reader"}
    with new_client(account) as other_browser:
        assert other_browser.get("/api/me/click").json() == {"target": "reader"}
    for wrong in ("", "page", "READER", "x" * 17):
        refused = client.put("/api/me/click", json={"target": wrong})
        assert refused.status_code == 422, wrong
    assert client.get("/api/me/click").json() == {"target": "reader"}
    with SessionLocal() as db:
        prefs = db.get(Account, account.id).preferences
    assert prefs["zone"] == "Europe/Berlin" and prefs["click"] == "reader"
    # An older or broken value reads as the default.
    with SessionLocal() as db:
        row = db.get(Account, account.id)
        row.preferences = {**prefs, "click": "somewhere"}
        db.commit()
    assert client.get("/api/me/click").json() == {"target": "original"}


def test_ac1_each_account_has_its_own_choice_and_needs_to_be_signed_in(client, account):
    """MARK-34 AC-1: another account keeps its own; without an account nothing."""
    assert client.put("/api/me/click", json={"target": "copy"}).status_code == 200
    ben = make_account("ben")
    with new_client(ben) as ben_client:
        assert ben_client.get("/api/me/click").json() == {"target": "original"}
    with new_client(None) as nobody:
        assert nobody.get("/api/me/click").status_code == 401
        assert nobody.put("/api/me/click", json={"target": "copy"}).status_code == 401


# --- The targets in the row (AC-5, AC-6, EC-2 to EC-4, EC-6, EC-8) ---------------------------------------------------


def test_ac6_ec3_the_copy_of_the_newest_version_html_before_pdf_before_file_before_screenshot(client, account):
    """MARK-34 AC-6, EC-3: per kind of copy the right one of the newest version; a missing HTML copy gives the PDF of
    the same version, then the file, then the screenshot."""
    made = _list(client)
    cases = {
        "html": {"html": 900, "pdf": 800, "file": 700, "shot": 600},
        "pdf": {"pdf": 800, "file": 700, "shot": 600},
        "file": {"file": 700, "shot": 600},
        "shot": {"shot": 600},
    }
    for kind, copies in cases.items():
        entry = _saved(client, f"https://example.com/{kind}", made["id"])
        version = _version(entry["id"], text=LONG, **copies)
        assert _click(client, entry["id"], made["id"])["copy"] == _copy(entry["id"], version, kind), kind


def test_ec3_never_an_older_version_when_the_newest_has_a_copy(client, account):
    """MARK-34 EC-3: the newest version with only a screenshot wins over an older one with an HTML copy; a newer
    version without any copy (all gone by the age limits) gives way to the one before."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    _version(entry["id"], ago=30, html=900, pdf=800, shot=600)
    newest = _version(entry["id"], ago=20, shot=600)
    assert _click(client, entry["id"])["copy"] == _copy(entry["id"], newest, "shot")
    _version(entry["id"], ago=10, html=900, pdf=800, shot=600, dropped=True)
    _version(entry["id"], ago=5, text=LONG)
    assert _click(client, entry["id"])["copy"] == _copy(entry["id"], newest, "shot")


def test_ec2_without_a_version_or_with_every_copy_gone_there_is_no_copy(client, account):
    """MARK-34 EC-2: no version yet, or copies gone by the age limits: ``copy`` is null (the page falls back)."""
    made = _list(client)
    bare = _saved(client, "https://example.com/new", made["id"])
    gone = _saved(client, "https://example.com/gone", made["id"])
    _version(gone["id"], ago=10, html=900, pdf=800, shot=600, dropped=True)
    _version(gone["id"], ago=5, text=LONG)
    assert _click(client, bare["id"]) == {"reader": None, "copy": None}
    assert _click(client, gone["id"])["copy"] is None


def test_ac5_ec4_the_reading_view_of_the_newest_version_with_text_to_read(client, account):
    """MARK-34 AC-5, EC-4: the newest version with enough kept text; a newer one with a few words (a picture) or whose
    text the age limits took gives way to an older one; none with text: null."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    older = _version(entry["id"], ago=30, text=LONG)
    _version(entry["id"], ago=20, text=SHORT, shot=600)
    assert _click(client, entry["id"])["reader"] == older
    newest = _version(entry["id"], ago=10, text=LONG, html=900)
    assert _click(client, entry["id"])["reader"] == newest
    _set_version(newest, text_dropped=True)
    assert _click(client, entry["id"])["reader"] == older
    picture = _saved(client, "https://example.com/picture", made["id"])
    _version(picture["id"], text=SHORT, file=700, shot=600)
    _version(picture["id"], ago=5, text="x" * (click.READ_LEAST - 1))
    assert _click(client, picture["id"])["reader"] is None
    # The reading view of the version named shows its text (the page's target leads somewhere).
    shown = client.get(f"/api/entries/{entry['id']}/versions/{older}/reader")
    assert shown.status_code == 200 and shown.json()["blocks"]


def _set_version(version_id: int, **values) -> None:
    with SessionLocal() as db:
        version = db.get(Version, version_id)
        for name, value in values.items():
            setattr(version, name, value)
        db.commit()


def test_ec6_a_home_network_bookmark_without_a_version_has_neither(client, account):
    """MARK-34 EC-6: a bookmark into the home network (no fetch, no version): neither reading view nor copy, so the
    page opens the original page."""
    made = _list(client)
    entry = _saved(client, "http://192.168.1.20/admin", made["id"])
    scheduler.run_pending()
    row = _row(client, entry["id"])
    assert row["archive_state"] == "local"
    assert row["click"] == {"reader": None, "copy": None}
    assert row["url"] == "http://192.168.1.20/admin"


def test_ac3_ac6_an_entry_without_an_address_has_its_file_as_original_and_as_copy(client, account):
    """MARK-34 AC-3, AC-6: a file entry (MARK-27) opens its file as the original; its newest version's file is also
    its copy; a PDF with text is readable."""
    long_pdf = _pdf(text="Rechnung " + "Heizung Wartung Kessel " * 12)
    made = _made_entry(client, data=long_pdf, list_id=str(_list(client)["id"]))
    row = _row(client, made["id"])
    assert row["url"] == "" and row["file"]["kind"] == "pdf"
    assert row["click"]["copy"]["kind"] == "file"
    assert row["click"]["copy"]["open"] == row["file"]["open"]
    assert client.get(row["click"]["copy"]["open"]).status_code == 200


def test_ec8_every_row_carries_its_targets_with_two_queries_and_a_new_version_shows_at_the_next_load(client, account):
    """MARK-34 EC-8: the targets stand in the rows of a page of entries (and in the entry), found with the same two
    queries for 5 entries as for 40; a version that came after loading shows at the next load."""
    made = _list(client)
    saved = [_saved(client, f"https://example.com/{n}", made["id"]) for n in range(40)]
    for entry in saved[::3]:
        _version(entry["id"], text=LONG, html=900)

    def counted(found: list[Entry]) -> int:
        statements: list[str] = []

        def note(_conn, _cursor, statement, *_rest):
            statements.append(statement)

        with SessionLocal() as db:
            rows = list(db.scalars(select(Entry).where(Entry.id.in_([entry["id"] for entry in found]))))
            event.listen(db_engine, "before_cursor_execute", note)
            try:
                click.row_extra(db, account.id, rows)
            finally:
                event.remove(db_engine, "before_cursor_execute", note)
        return len(statements)

    assert counted(saved[:5]) == counted(saved) == 2
    page = client.get("/api/entries", params={"list_id": made["id"], "limit": 50}).json()["items"]
    assert len(page) == 40 and all("click" in item for item in page)
    late = saved[1]
    assert _click(client, late["id"]) == {"reader": None, "copy": None}
    version = _version(late["id"], text=LONG, pdf=800)
    assert _click(client, late["id"]) == {"reader": version, "copy": _copy(late["id"], version, "pdf")}
    detail = client.get(f"/api/entries/{late['id']}").json()
    assert detail["click"] == {"reader": version, "copy": _copy(late["id"], version, "pdf")}


def test_ec8_the_home_page_carries_the_targets_too(client, account):
    """MARK-34 AC-2, EC-8: the entries of the home page (MARK-21) come with their targets."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    version = _version(entry["id"], text=LONG, html=900)
    home = client.get("/api/home").json()
    rows = [item for section in home["sections"] for item in section["items"] if item["id"] == entry["id"]]
    assert rows and all(row["click"] == {"reader": version, "copy": _copy(entry["id"], version, "html")}
                        for row in rows)


# --- Read, rights, backup (AC-10, AC-11) -----------------------------------------------------------------------------


def _files(entry_id: int, version_id: int) -> None:
    """Writes the HTML copy and the screenshot of a version where the archive keeps them."""
    with SessionLocal() as db:
        version = db.get(Version, version_id)
        folder = archive.version_dir(version)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / archive.HTML_FILE).write_text("<html><body><p>" + LONG + "</p></body></html>", encoding="utf-8")
    (folder / archive.SHOT).write_bytes(b"\xff\xd8\xff\xe0fake")


def test_ac10_opening_any_target_counts_as_read(client, account):
    """MARK-34 AC-10 (with MARK-29 EC-9): the details (``opened``), the reading view, and the original page or the
    copy (the page tells ``POST /read`` on the click) each make the entry read for this account."""
    made = _list(client)
    four = [_saved(client, f"https://example.com/{n}", made["id"]) for n in range(4)]
    for entry in four:
        _files(entry["id"], _version(entry["id"], text=LONG, html=900, shot=600))
    assert set(_ids(_find(client, "ist:ungelesen"))) == {entry["id"] for entry in four}
    detail, reader, original, copy = four
    assert client.get(f"/api/entries/{detail['id']}", params={"opened": "true"}).status_code == 200
    target = _click(client, reader["id"])["reader"]
    assert client.get(f"/api/entries/{reader['id']}/versions/{target}/reader").status_code == 200
    assert client.post(f"/api/entries/{original['id']}/read").status_code == 204
    opened = _click(client, copy["id"])["copy"]["open"]
    assert client.get(opened).status_code == 200
    assert set(_ids(_find(client, "ist:ungelesen"))) == {copy["id"]}
    assert client.post(f"/api/entries/{copy['id']}/read").status_code == 204
    assert _ids(_find(client, "ist:ungelesen")) == []


def test_ac11_a_reader_of_a_shared_list_has_every_target_and_an_own_choice(client, account):
    """MARK-34 AC-11: with "Lesen" the rows carry the same targets, the reading view, the copy and the screenshot open,
    the person's own choice holds beside the owner's, and opening counts as read for that person only."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    _set(entry["id"], tracks_reads=True)
    version = _version(entry["id"], text=LONG, html=900, shot=600)
    _files(entry["id"], version)
    assert client.put("/api/me/click", json={"target": "copy"}).status_code == 200
    ben = make_account("ben")
    _share(made["id"], ben.id, "read")
    with new_client(ben) as ben_client:
        row = _row(ben_client, entry["id"], made["id"])
        assert row["level"] == "read"
        assert row["click"] == {"reader": version, "copy": _copy(entry["id"], version, "html")}
        assert ben_client.put("/api/me/click", json={"target": "reader"}).status_code == 200
        assert ben_client.get("/api/me/click").json() == {"target": "reader"}
        assert ben_client.get(f"/api/entries/{entry['id']}/versions/{version}/reader").status_code == 200
        assert ben_client.get(row["click"]["copy"]["open"]).status_code == 200
        assert ben_client.get(f"/api/entries/{entry['id']}/versions/{version}/shot").status_code == 200
        assert entry["id"] not in _ids(_find(ben_client, "ist:ungelesen"))
    assert client.get("/api/me/click").json() == {"target": "copy"}
    assert entry["id"] in _ids(_find(client, "ist:ungelesen"))
    # Somebody without the list gets no targets and no copy.
    cara = make_account("cara")
    with new_client(cara) as cara_client:
        listed = cara_client.get("/api/entries").json()["items"]
        assert entry["id"] not in [item["id"] for item in listed]
        assert cara_client.get(row["click"]["copy"]["open"]).status_code == 404


def test_ac1_a_backup_keeps_the_choice(client, operator, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """MARK-34 AC-1: the choice lies at the account in the database, so a backup brings it back."""
    assert client.put("/api/me/click", json={"target": "reader"}).status_code == 200
    backup = backups.create(kind=backups.MANUAL)
    assert client.put("/api/me/click", json={"target": "original"}).status_code == 200
    new = tmp_path / "new-server"
    new.mkdir()
    settings = SimpleNamespace(database_path=new / "nexmark.db", data_dir=new, archive_dir=new / "archive")
    monkeypatch.setattr(backup_hooks, "get_settings", lambda: settings)
    pending = tmp_path / "pending"
    pending.mkdir()
    hooks = backup_hooks.NexmarkHooks()
    hooks.unpack(backups.folder() / backup.name, pending)
    hooks.apply(pending)
    with sqlite3.connect(new / "nexmark.db") as connection:
        [(prefs,)] = connection.execute("SELECT preferences FROM accounts WHERE id = ?", (operator.id,)).fetchall()
    assert '"click": "reader"' in prefs


def test_the_targets_hook_is_registered_once(client, account):
    """The rows get ``click`` from one hook of ``entries.ROW_EXTRA``."""
    assert entries.ROW_EXTRA.count(click.row_extra) == 1


# --- After the review ------------------------------------------------------------------------------------------------


def _written(entry_id: int, *, text: str, html: bytes) -> int:
    """A version as ``archive.write`` keeps a fetched page: its text and its HTML copy."""
    from app.services import fetcher

    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        page = fetcher.Page("ok", status=200, final_url=entry.url, kind="page")
        page.text, page.html, page.title = text, html, "Artikel"
        version = archive.write(db, entry, page, archive.MANUAL)
        db.commit()
        return version.id


def test_review_b1_ac5_an_html_copy_with_an_outline_is_readable_though_the_text_is_short(client, account):
    """MARK-34 review B1, AC-5: a version whose text is short but whose HTML copy holds an article the reading view
    shows is the reading-view target (as the reading view itself takes the outline); a copy with nothing to read (a
    picture, EC-4) stays no target."""
    made = _list(client)
    entry = _saved(client, "https://example.com/artikel", made["id"])
    article = ("<html><body><article><h1>Ferienhaus</h1>" + "<p>" + LONG + "</p>" * 1
               + "</article></body></html>").encode()
    version = _written(entry["id"], text="Kurz.", html=article)
    assert _click(client, entry["id"])["reader"] == version
    shown = client.get(f"/api/entries/{entry['id']}/versions/{version}/reader")
    assert shown.status_code == 200 and shown.json()["blocks"]
    picture = _saved(client, "https://example.com/bild", made["id"])
    _written(picture["id"], text=SHORT, html=b"<html><body><img src='data:,'><p>Bild</p></body></html>")
    assert _click(client, picture["id"])["reader"] is None
    _set_version(version, shot_dropped=True)
    assert _click(client, entry["id"])["reader"] is None


def test_review_b2_ac6_a_file_name_without_bytes_is_no_file_copy(client, account):
    """MARK-34 review B2, AC-6: a version that names a file but holds none of it (0 bytes) offers its screenshot, not
    the file; one that holds nothing else is no copy at all, so the version before gives its copy."""
    made = _list(client)
    entry = _saved(client, "https://example.com/leer", made["id"])
    version = _version(entry["id"], ago=30, text=LONG, shot=600)
    _set_version(version, file_name="file.pdf", file_type="application/pdf", file_bytes=0)
    assert _click(client, entry["id"], made["id"])["copy"] == _copy(entry["id"], version, "shot")
    empty = _version(entry["id"], ago=10, text=LONG)
    _set_version(empty, file_name="file.pdf", file_type="application/pdf", file_bytes=0)
    assert _click(client, entry["id"], made["id"])["copy"] == _copy(entry["id"], version, "shot")
