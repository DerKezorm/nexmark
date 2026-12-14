"""MARK-16 Export: HTML for every browser, a ZIP with JSON that nexmark reads again, a CSV; shared lists on request,
ready for seven days, a mail for large ones, only for the account. The page's side is ``frontend/src/mark16.test.tsx``.
"""

from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import func, select

from app import clock
from app.db import NEVER_AGAIN, SessionLocal
from app.models_accounts import MailOutbox
from app.models_archive import Version
from app.models_entries import Entry, EntryWatcher
from app.models_lists import EDIT, READ, ListShare
from app.models_transfer import ExportJob
from app.services import archive, exporter, fetcher, import_sources, settings_service, talk, transfer, transfer_worker

from .conftest import make_account, new_client
from .test_mark3 import _list, _save
from .test_mark15 import _entries, _read, _run, _tags

URL = "/api/transfer/exports"


def _shot() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 120, 200)).save(out, "JPEG")
    return out.getvalue()


def _version(entry_id: int, text: str, *, shot: bool = True, file: bytes = b"") -> None:
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        page = fetcher.Page(state="ok", status=200, final_url=entry.url, text=text, title="Seite",
                            shot=_shot() if shot else None, shot_size=(64, 48) if shot else (0, 0),
                            boxes=[{"selector": "main", "box": [0, 0, 64, 48]}] if shot else None,
                            kind="pdf" if file else "page", file=file, file_ending="pdf" if file else "",
                            content_type="application/pdf" if file else "")
        archive.write(db, entry, page, archive.FIRST)
        if shot:
            archive.write_preview(entry, _shot())
        db.commit()


def _ask(client, **body: Any) -> dict[str, Any]:
    answer = client.post(URL, json={"format": "zip", **body})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _made(client, **body: Any) -> dict[str, Any]:
    job = _ask(client, **body)
    transfer_worker.run_pending()
    return next(row for row in client.get(URL).json()["exports"] if row["id"] == job["id"])


def _file(client, job: dict[str, Any]) -> bytes:
    answer = client.get(f"{URL}/{job['id']}/file")
    assert answer.status_code == 200, answer.text
    return answer.content


def _manifest(data: bytes) -> tuple[dict[str, Any], set[str], zipfile.ZipFile]:
    handle = zipfile.ZipFile(io.BytesIO(data))
    return json.loads(handle.read("nexmark.json")), set(handle.namelist()), handle


def _letters() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [json.loads(row.letter) for row in db.scalars(select(MailOutbox).order_by(MailOutbox.id))]


def _mail_on() -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"smtp_host": "smtp.example.com", "smtp_from": "mark@example.com",
                                   "public_url": "https://mark.example.com"})


def _stock(client) -> dict[str, Any]:
    """Two own lists with entries, tags, notes, a watcher of its own and versions with screenshots."""
    reisen = _list(client, "Reisen 🌍", watch_defaults=[{"kind": "any", "every": "1d"}])
    rezepte = _list(client, "Rezepte")
    hotel = _save(client, "https://example.com/hotel", reisen["id"], note="Zimmer 3 ✓", tags=["Urlaub"],
                  title="Hotel „Seeblick“ 🏖").json()
    kuchen = _save(client, "https://example.com/kuchen", rezepte["id"], tags=["Backen", "Süß"]).json()
    answer = client.post(f"/api/entries/{kuchen['id']}/watchers", json={"kind": "price", "every": "1d"})
    assert answer.status_code == 200, answer.text
    _version(hotel["id"], "Hotel Seeblick am See")
    _version(kuchen["id"], "Kuchen 12 €", shot=False, file=b"%PDF-1.4 recipe")
    return {"reisen": reisen, "rezepte": rezepte, "hotel": hotel, "kuchen": kuchen}


# --- What the page offers -------------------------------------------------------------------------------------------


def test_ac1_ac4_ac6_the_page_offers_own_lists_with_numbers_shared_ones_apart_and_sizes(client, account):
    """MARK-16 AC-1, AC-4, AC-6: own lists with their numbers (the inbox first), lists shared with the account apart
    with their owner, and the sizes of screenshots and copies for the sentence "Etwa …"."""
    stock = _stock(client)
    with new_client(make_account("anna")) as anna:
        kueche = _list(anna, "Küche neu")
        _save(anna, "https://example.com/herd", kueche["id"])
    with SessionLocal() as db:
        db.add(ListShare(list_id=kueche["id"], account_id=account.id, level=READ))
        db.commit()
    view = client.get(URL).json()
    own = {row["name"]: row for row in view["own"]}
    assert view["own"][0]["inbox"] is True
    assert own["Reisen 🌍"]["count"] == 1 and own["Reisen 🌍"]["shots"] > 0
    assert own["Rezepte"]["copies"] == len(b"%PDF-1.4 recipe")
    assert stock["kuchen"]["id"]
    assert view["shared"] == [{"id": kueche["id"], "name": "Küche neu", "owner": "Anna", "count": 1, "shots": 0,
                               "copies": 0}]
    assert view["exports"] == []


# --- HTML -----------------------------------------------------------------------------------------------------------


def test_ac2_ec2_html_makes_folders_of_lists_and_bookmarks_of_entries_without_watchers(client, account, tmp_path):
    """MARK-16 AC-2, EC-2: a Netscape bookmark file; lists become folders, entries bookmarks with tags and notes,
    emoji and quotes kept, no watchers. nexmark's own bookmark reader (the one of MARK-15) reads it back."""
    _stock(client)
    job = _made(client, format="html")
    assert job["state"] == "done" and job["entries"] == 2 and job["size"] > 0
    data = _file(client, job)
    text = data.decode("utf-8")
    assert text.startswith("<!DOCTYPE NETSCAPE-Bookmark-file-1>")
    assert "Hotel „Seeblick“ 🏖" in text and "Zimmer 3 ✓" in text
    assert "price" not in text and "watch" not in text.lower()
    path = tmp_path / "bookmarks.html"
    path.write_bytes(data)
    found = import_sources.read_bookmarks(path)
    by_url = {item["u"]: item for item in found.items}
    assert by_url["https://example.com/hotel"]["c"] == "Reisen 🌍"
    assert by_url["https://example.com/hotel"]["t"] == "Hotel „Seeblick“ 🏖"
    assert by_url["https://example.com/kuchen"]["g"] == ["Backen", "Süß"]
    assert {row["name"] for row in found.collections} >= {"Reisen 🌍", "Rezepte"}


# --- CSV ------------------------------------------------------------------------------------------------------------


def test_ac5_ec2_ec3_csv_has_a_row_per_entry_and_runs_no_formula(client, account):
    """MARK-16 AC-5, EC-2, EC-3: one row per entry with list, title, link, tags, last price and note; a title, note
    or tag starting with = + - @ gets an apostrophe; emoji stay."""
    reisen = _list(client, "Reisen")
    _save(client, "https://example.com/a", reisen["id"], title="=HYPERLINK(\"http://evil\")", note="@SUM(A1)",
          tags=["-minus", "+plus"])
    _save(client, "https://example.com/b", reisen["id"], title="Ferien 🏝")
    with SessionLocal() as db:
        row = db.scalar(select(Entry).where(Entry.url == "https://example.com/b"))
        row.price, row.price_text = 12.5, "12,50 €"
        db.commit()
    data = _file(client, _made(client, format="csv"))
    assert data.startswith("﻿".encode())
    text = data.decode("utf-8-sig")
    delimiter = ";" if text.splitlines()[0].startswith("Liste") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    assert len(rows) == 3
    assert rows[0][:5] in (["Liste", "Titel", "Link", "Tags", "Letzter Preis"],
                           ["List", "Title", "Link", "Tags", "Last price"])
    evil = next(row for row in rows if row[2] == "https://example.com/a")
    assert evil[1] == "'=HYPERLINK(\"http://evil\")" and evil[5] == "'@SUM(A1)" and evil[3] == "'-minus, +plus"
    holiday = next(row for row in rows if row[2] == "https://example.com/b")
    assert holiday[1] == "Ferien 🏝" and holiday[4] == "12,50 €"
    assert not any(cell.startswith(("=", "+", "-", "@")) for row in rows for cell in row)


def test_ec3_the_cell_guard(client):
    """MARK-16 EC-3: every start of a formula is caught, tab and carriage return too."""
    for start in ("=", "+", "-", "@", "\t", "\r"):
        assert exporter.safe_cell(f"{start}1+1") == f"'{start}1+1"
    assert exporter.safe_cell("Kuchen") == "Kuchen"


# --- ZIP ------------------------------------------------------------------------------------------------------------


def test_ac3_ac6_the_zip_holds_lists_entries_watchers_and_versions_as_text_files_only_on_request(client, account):
    """MARK-16 AC-3, AC-6: lists, entries, notes, tags, watchers with beat, versions as text; screenshots and
    copies only when chosen."""
    stock = _stock(client)
    manifest, names, handle = _manifest(_file(client, _made(client, format="zip")))
    assert manifest["format"] == "nexmark-export" and manifest["format_version"] == transfer.FORMAT_VERSION
    lists = {row["name"]: row for row in manifest["lists"]}
    assert lists["Reisen 🌍"]["watch_defaults"][0]["kind"] == "any"
    assert any(row["inbox"] for row in manifest["lists"])
    entries = {row["url"]: row for row in manifest["entries"]}
    hotel = entries["https://example.com/hotel"]
    assert hotel["note"] == "Zimmer 3 ✓" and hotel["tags"] == ["Urlaub"] and hotel["title"] == "Hotel „Seeblick“ 🏖"
    assert hotel["watchers"] is None
    assert entries["https://example.com/kuchen"]["watchers"][0]["kind"] == "price"
    assert handle.read(hotel["versions"][0]["text"]).decode() == "Hotel Seeblick am See"
    assert hotel["versions"][0]["shot"] is None and hotel["preview"] is None
    assert not any(name.endswith((".jpg", ".pdf")) for name in names)
    assert stock["hotel"]["id"]
    manifest, names, handle = _manifest(_file(client, _made(client, format="zip", shots=True, copies=True)))
    entries = {row["url"]: row for row in manifest["entries"]}
    hotel = entries["https://example.com/hotel"]
    assert handle.read(hotel["versions"][0]["shot"])[:2] == b"\xff\xd8"
    assert hotel["versions"][0]["boxes"] in names and hotel["preview"] in names
    copy = entries["https://example.com/kuchen"]["versions"][0]["file"]
    assert handle.read(copy) == b"%PDF-1.4 recipe"


def test_ac6_screenshots_and_copies_only_for_the_zip(client, account):
    """MARK-16 AC-6: HTML and CSV never carry the choice."""
    job = _ask(client, format="csv", shots=True, copies=True)
    assert job["shots"] is False and job["copies"] is False


def test_ac9_ec10_the_zip_comes_back_in_another_account_and_twice_makes_nothing_twice(client, account):
    """MARK-16 AC-9, EC-10, MARK-15 AC-12: the ZIP read by the import (source "nexmark (ZIP)") of another account makes
    lists, entries, notes, tags, watchers and versions with screenshots and copies; the same ZIP again makes nothing
    twice."""
    _stock(client)
    data = _file(client, _made(client, format="zip", shots=True, copies=True))
    other = make_account("ben")
    with new_client(other) as ben:
        job = _read(ben, "nexmark", data, "nexmark.zip")
        assert job["state"] == "read", job
        done = _run(ben, job, tags=True, notes=True, skip_known=True, watchers="file")
        assert done["state"] == "done" and done["result"]["entries"] == 2
        rows = {row.url: row for row in _entries(other.id)}
        hotel, kuchen = rows["https://example.com/hotel"], rows["https://example.com/kuchen"]
        assert hotel.note == "Zimmer 3 ✓" and hotel.own_title == "Hotel „Seeblick“ 🏖"
        assert _tags(kuchen.id) == ["Backen", "Süß"]
        with SessionLocal() as db:
            versions = list(db.scalars(select(Version).where(Version.entry_id.in_([hotel.id, kuchen.id]))))
            watchers = list(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == kuchen.id)))
        assert {version.text for version in versions} == {"Hotel Seeblick am See", "Kuchen 12 €"}
        assert any(version.shot_bytes for version in versions)
        assert any(version.file_bytes == len(b"%PDF-1.4 recipe") for version in versions)
        assert [watcher.spec["kind"] for watcher in watchers] == ["price"]
        again = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"), skip_known=True)
        assert again["result"]["entries"] == 0
        assert len(_entries(other.id)) == 2


# --- Shared lists ---------------------------------------------------------------------------------------------------


def _shared_kitchen(account) -> tuple[dict[str, Any], int]:
    anna = make_account("anna")
    with new_client(anna) as anna_client:
        kueche = _list(anna_client, "Küche neu")
        herd = _save(anna_client, "https://example.com/herd", kueche["id"], note="@Annas Notiz",
                     tags=["Küche"]).json()
    with SessionLocal() as db:
        db.add(ListShare(list_id=kueche["id"], account_id=account.id, level=EDIT))
        db.commit()
        talk.vote(db, herd["id"], anna.id, 1)
        talk.add_comment(db, herd["id"], anna.id, "Geheimer Kommentar")
        db.commit()
    return kueche, herd["id"]


def test_ac4_ec9_shared_lists_only_on_request_without_votes_and_comments(client, account):
    """MARK-16 AC-4, EC-9: by default only own lists; with "Mit mir geteilte Listen mitnehmen" the shared list comes
    with the entries, notes and tags of its owner, never votes and comments (MARK-11)."""
    _list(client, "Meins")
    kueche, _herd = _shared_kitchen(account)
    manifest, _names, _handle = _manifest(_file(client, _made(client, format="zip")))
    assert "Küche neu" not in {row["name"] for row in manifest["lists"]}
    data = _file(client, _made(client, format="zip", shared=True))
    manifest, _names, _handle = _manifest(data)
    kitchen = next(row for row in manifest["lists"] if row["name"] == "Küche neu")
    assert kitchen["owner"] == "Anna"
    herd = next(row for row in manifest["entries"] if row["url"] == "https://example.com/herd")
    assert herd["note"] == "@Annas Notiz" and herd["tags"] == ["Küche"]
    assert "Geheimer Kommentar" not in data.decode("utf-8", errors="ignore")
    assert "vote" not in json.dumps(manifest)
    for kind in ("csv", "html"):
        text = _file(client, _made(client, format=kind, shared=True)).decode("utf-8-sig")
        assert "https://example.com/herd" in text and "Geheimer Kommentar" not in text
    assert "'@Annas Notiz" in _file(client, _made(client, format="csv", shared=True)).decode("utf-8-sig")
    assert kueche["id"]


def test_ac4_a_share_taken_back_before_the_export_runs_takes_the_list_out(client, account):
    """MARK-16 AC-4 with MARK-10: the rights of sharing decide when the export is made, not when it was asked for."""
    kueche, _herd = _shared_kitchen(account)
    job = _ask(client, format="html", shared=True)
    with SessionLocal() as db:
        db.query(ListShare).filter(ListShare.list_id == kueche["id"]).delete()
        db.commit()
    transfer_worker.run_pending()
    assert "https://example.com/herd" not in _file(client, job).decode()


def test_ac1_one_list_alone_and_never_somebody_elses(client, account):
    """MARK-16 AC-1: one own list alone; a list of somebody else (even shared with the account) is no choice."""
    stock = _stock(client)
    manifest, _names, _handle = _manifest(_file(client, _made(client, lists=stock["rezepte"]["id"])))
    assert [row["name"] for row in manifest["lists"]] == ["Rezepte"]
    kueche, _herd = _shared_kitchen(account)
    assert client.post(URL, json={"format": "zip", "lists": kueche["id"]}).status_code == 422
    with new_client(make_account("cleo")) as cleo:
        foreign = _list(cleo, "Fremd")
    assert client.post(URL, json={"format": "zip", "lists": foreign["id"]}).status_code == 404
    assert client.post(URL, json={"format": "pdf"}).status_code == 422


# --- Empty, ready, expired, somebody else ---------------------------------------------------------------------------


def test_ec1_without_entries_every_format_is_a_valid_empty_file(client, account, tmp_path):
    """MARK-16 EC-1: no entries: a valid HTML, a ZIP the import reads, a CSV with its head only."""
    html = _file(client, _made(client, format="html"))
    path = tmp_path / "empty.html"
    path.write_bytes(html)
    assert html.startswith(b"<!DOCTYPE NETSCAPE-Bookmark-file-1>")
    assert import_sources.read_bookmarks(path).items == []
    manifest, _names, _handle = _manifest(_file(client, _made(client, format="zip")))
    assert manifest["entries"] == []
    text = _file(client, _made(client, format="csv")).decode("utf-8-sig")
    assert len(text.strip().splitlines()) == 1


def test_ac7_ec7_ready_for_seven_days_then_expired_without_download(client, account):
    """MARK-16 AC-7, EC-7: a done export shows format, created, size and until when; after seven days the file is
    deleted and the row says expired, without a download."""
    job = _made(client, format="html")
    assert job["state"] == "done" and job["format"] == "html" and job["size"] > 0
    finished = clock.now()
    assert job["expires_at"][:16] == (finished + timedelta(days=7)).isoformat()[:16]
    folder = transfer.folder("exports", job["id"])
    assert any(folder.iterdir())
    clock.shift(timedelta(days=6, hours=23))
    with SessionLocal() as db:
        assert exporter.expire(db) == 0
    assert client.get(f"{URL}/{job['id']}/file").status_code == 200
    clock.shift(timedelta(hours=2))
    with SessionLocal() as db:
        assert exporter.expire(db) == 1
    row = client.get(URL).json()["exports"][0]
    assert row["state"] == "expired"
    assert not folder.exists()
    assert client.get(f"{URL}/{job['id']}/file").status_code == 404


def test_ec8_nobody_else_fetches_an_export_and_no_key_does(client, account):
    """MARK-16 EC-8: another account gets 404, a program key 403, signed out 401."""
    job = _made(client, format="html")
    with new_client(make_account("dora")) as dora:
        assert dora.get(f"{URL}/{job['id']}/file").status_code == 404
        assert dora.get(URL).json()["exports"] == []
    assert client.get(f"{URL}/{job['id']}/file", headers={"Authorization": "Bearer nmk_x"}).status_code in (401, 403)
    client.cookies.clear()
    assert client.get(f"{URL}/{job['id']}/file").status_code == 401


def test_ec12_two_clicks_make_one_export(client, account):
    """MARK-16 EC-12: the same key twice, or a second click while one waits, answers the same export."""
    first = _ask(client, format="csv", key="k1")
    second = _ask(client, format="csv", key="k1")
    third = _ask(client, format="csv", key="k2")
    assert first["id"] == second["id"] == third["id"]
    transfer_worker.run_pending()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ExportJob)) == 1


# --- Mail -----------------------------------------------------------------------------------------------------------


def test_ac8_a_large_or_slow_export_sends_the_mail_with_a_link_a_small_one_none(client, account, monkeypatch):
    """MARK-16 AC-8: from 100 MB or 1 minute the mail "Export fertig" with the link to "Fertige Exporte" and the day
    it can be fetched until, never the file; a small, quick one sends none."""
    _mail_on()
    _made(client, format="html")
    assert _letters() == []
    monkeypatch.setattr(exporter, "LARGE_BYTES", 1)
    job = _made(client, format="html")
    letters = _letters()
    assert len(letters) == 1
    letter = letters[0]
    assert "https://mark.example.com/settings/import-export?tab=export" in str(letter)
    until = (clock.now() + timedelta(days=7)).astimezone()
    assert str(until.year) in str(letter["text"])
    assert not letter.get("attachments")
    assert job["state"] == "done"
    monkeypatch.setattr(exporter, "LARGE_BYTES", 10**12)
    monkeypatch.setattr(exporter, "SLOW_SECONDS", 0.0)
    _made(client, format="csv")
    assert len(_letters()) == 2


def test_ac8_without_a_mail_server_the_export_is_still_done(client, account, monkeypatch):
    """MARK-16 AC-8: without a mail server no mail, the export is done all the same."""
    monkeypatch.setattr(exporter, "LARGE_BYTES", 1)
    assert _made(client, format="html")["state"] == "done"
    assert _letters() == []


# --- Never half -----------------------------------------------------------------------------------------------------


def test_ec6_a_restart_in_the_middle_fails_the_export_and_leaves_no_half_file(client, account):
    """MARK-16 EC-6: an export running when the server stopped is failed at the next start, its half file gone."""
    job = _ask(client, format="zip")
    with SessionLocal() as db:
        row = db.get(ExportJob, job["id"])
        row.state = "running"
        db.commit()
    folder = transfer.folder("exports", job["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "nexmark-export.zip.part").write_bytes(b"PK half")
    transfer_worker.at_start()
    row = client.get(URL).json()["exports"][0]
    assert row["state"] == "failed" and row["error"] == "interrupted"
    assert not folder.exists()
    assert client.get(f"{URL}/{job['id']}/file").status_code == 404


def test_ec6_a_full_disk_fails_the_export_and_never_offers_a_half_file(client, account, monkeypatch):
    """MARK-16 EC-6: no room while writing: failed with ``no_space``, no file, nothing to download."""
    _stock(client)

    def full(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", full)
    job = _made(client, format="zip", shots=True)
    assert job["state"] == "failed" and job["error"] == "no_space"
    folder = transfer.folder("exports", job["id"])
    assert not any(Path(folder).glob("*")) if folder.exists() else True
    assert client.get(f"{URL}/{job['id']}/file").status_code == 404


def test_exports_are_in_never_again():
    assert "exports" in NEVER_AGAIN
