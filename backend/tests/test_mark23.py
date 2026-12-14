"""MARK-23 more sources of the import: Pocket (CSV), Wallabag (JSON), Omnivore (ZIP) through the same course as MARK-15:
the rows "Ungelesen" and "Archiviert", tags, dates, the saved text as the first version, starred articles pinned,
foreign files, special characters, broken ZIPs."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from sqlalchemy import select

from app.db import SessionLocal
from app.models_archive import Version
from app.models_home import EntryPin
from app.services import importer

from .test_mark15 import _entries, _read, _run, _tags

POCKET = (
    "﻿title,url,time_added,tags,status\n"
    '"Rezepte, schnell und ""gut""",https://koch.example/1,1700000000,essen|schnell,unread\n'
    '"Zwei\nZeilen",https://news.example/2,1700000100,,archive\n'
    "Ohne Datum,https://news.example/3,,,unread\n"
    "Böse,javascript:alert(1),1700000200,,unread\n"
    "<script>alert(1)</script> 🎉,https://xss.example/4,1700000300,<b>fett</b>,unread\n"
)


def _wallabag() -> list[dict[str, Any]]:
    return [
        {"id": 1, "title": "Langer Artikel", "url": "https://blog.example/a", "is_archived": 0, "is_starred": 1,
         "created_at": "2023-03-01T10:00:00+0100", "tags": ["lesen", "später"],
         "content": "<h1>Titel</h1><p>Der gespeicherte <b>Text</b>.</p><script>alert(1)</script>"},
        {"id": 2, "title": "Alt", "url": "https://blog.example/b", "is_archived": 1, "is_starred": 0,
         "created_at": "kaputt", "tags": [{"label": "archiv"}], "content": ""},
    ]


def _omnivore(extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("metadata_0_to_1.json", json.dumps([
            {"id": "a", "slug": "erster", "title": "Erster", "description": "Kurz gesagt", "url": "https://om.example/1",
             "state": "Succeeded", "labels": [{"name": "tech"}], "savedAt": "2024-01-02T03:04:05.000Z"},
            {"id": "b", "slug": "zweiter", "title": "Zweiter", "url": "https://om.example/2", "state": "Archived",
             "labels": ["alt"], "savedAt": "2024-02-02T03:04:05.000Z"},
        ]))
        archive.writestr("metadata_2_to_2.json", json.dumps([
            {"id": "c", "slug": "dritter", "title": "Dritter", "url": "https://om.example/3", "state": "Succeeded",
             "labels": [], "savedAt": None}]))
        archive.writestr("content/erster.html", "<article><p>Inhalt des <i>ersten</i> Artikels</p></article>")
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _versions(entry_id: int) -> list[Version]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(Version).where(Version.entry_id == entry_id)))
        for row in rows:
            db.expunge(row)
        return rows


def test_ac2_ec4_ec5_ec6_pocket_with_tags_states_and_special_characters(client, account):
    """MARK-23 AC-2, EC-2, EC-4, EC-5, EC-6: titles with comma, quotes, line break and BOM; tags by ``|``; the rows
    Ungelesen (to the inbox) and Archiviert; no date is the import's day; ``javascript:`` skipped; HTML stays text."""
    job = _read(client, "pocket", POCKET, "part_000000.csv")
    assert job["state"] == "read", job
    assert [(row["key"], row["label"], row["count"]) for row in job["summary"]["collections"]] == [
        ("unread", "unread", 3), ("archive", "archive", 1)]
    assert job["summary"]["not_web"] == 1 and job["summary"]["notes"] == 0
    assert "list" in job["summary"]["suggest"]["unread"] and job["summary"]["suggest"]["archive"] == {"new": ""}
    done = _run(client, job)
    assert done["result"]["entries"] == 4 and done["result"]["skipped"]["not_web"] == 1
    rows = {row.url: row for row in _entries(account.id)}
    first = rows["https://koch.example/1"]
    assert first.own_title == 'Rezepte, schnell und "gut"' and _tags(first.id) == ["essen", "schnell"]
    assert first.created_at.year == 2023
    assert rows["https://news.example/2"].own_title == "Zwei Zeilen"
    assert rows["https://news.example/3"].created_at.date() == rows["https://news.example/3"].updated_at.date()
    assert rows["https://xss.example/4"].own_title == "<script>alert(1)</script> 🎉"
    assert _tags(rows["https://xss.example/4"].id) == ["<b>fett</b>"]


def test_ec4_pocket_with_semicolons(client, account):
    """MARK-23 EC-4: a CSV with ``;`` between the columns reads the same."""
    job = _read(client, "pocket", "title;url;time_added;tags;status\nEins, zwei;https://semi.example/1;1700000000;a|b;"
                                  "unread\n", "pocket.csv")
    assert job["state"] == "read"
    _run(client, job)
    row = _entries(account.id)[0]
    assert row.own_title == "Eins, zwei" and _tags(row.id) == ["a", "b"]


def test_ac3_ac6_wallabag_with_text_states_and_starred_pinned(client, account):
    """MARK-23 AC-3, AC-5, AC-6: archived and unread rows, tags as names or objects, the saved text without HTML as the
    first version without a screenshot (the archive still fetches its own), starred articles pinned."""
    job = _read(client, "wallabag", json.dumps(_wallabag()), "wallabag.json")
    assert job["state"] == "read"
    assert job["summary"]["texts"] == 1 and job["summary"]["starred"] == 1
    done = _run(client, job)
    assert done["result"]["entries"] == 2
    rows = {row.url: row for row in _entries(account.id)}
    long = rows["https://blog.example/a"]
    assert _tags(long.id) == ["lesen", "später"] and long.created_at.year == 2023
    assert long.archive_state == "ok" and long.archive_due_at is not None
    [version] = _versions(long.id)
    assert "Der gespeicherte Text." in version.text and "<b>" not in version.text and "alert" not in version.text
    assert version.shot_bytes == 0 and version.reason == "first"
    old = rows["https://blog.example/b"]
    assert _tags(old.id) == ["archiv"] and _versions(old.id) == []
    with SessionLocal() as db:
        assert list(db.scalars(select(EntryPin.entry_id).where(EntryPin.account_id == account.id))) == [long.id]


def test_ec8_without_text_and_pins_nothing_comes_along(client, account):
    """MARK-23 AC-5, EC-8: "Gespeicherten Text übernehmen" and "Favoriten anheften" off take neither."""
    job = _read(client, "wallabag", json.dumps(_wallabag()), "wallabag.json")
    _run(client, job, text=False, pins=False)
    rows = _entries(account.id)
    assert all(_versions(row.id) == [] for row in rows)
    assert all(row.archive_due_at is not None and row.archive_state != "ok" for row in rows)
    with SessionLocal() as db:
        assert db.scalar(select(EntryPin.id)) is None


def test_ac4_omnivore_with_two_metadata_files_content_and_labels(client, account):
    """MARK-23 AC-4, AC-6: both metadata files, the description as note, labels as tags, Archived as its row, the
    content as the first version."""
    job = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    assert job["state"] == "read", job
    assert [(row["key"], row["count"]) for row in job["summary"]["collections"]] == [("unread", 2), ("archive", 1)]
    assert job["summary"]["texts"] == 1 and job["summary"]["notes"] == 1
    _run(client, job)
    rows = {row.url: row for row in _entries(account.id)}
    first = rows["https://om.example/1"]
    assert first.note == "Kurz gesagt" and _tags(first.id) == ["tech"] and first.created_at.year == 2024
    [version] = _versions(first.id)
    assert "Inhalt des ersten Artikels" in version.text
    assert _tags(rows["https://om.example/2"].id) == ["alt"]
    assert _versions(rows["https://om.example/3"].id) == []


def test_ec7_a_zip_with_a_path_out_of_it_or_a_member_too_large_is_refused(client, account, monkeypatch):
    """MARK-23 EC-7: ``../`` in the ZIP refuses it; so does a member over the limit; the ZIP's limit is the ZIP's."""
    job = _read(client, "omnivore", _omnivore({"../evil.html": b"x"}), "omnivore.zip")
    assert job["state"] == "failed" and job["error"] == "zip_broken"
    from app.services import import_sources

    monkeypatch.setattr(import_sources, "MEMBER_MOST", 10)
    job = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    assert job["state"] == "failed" and job["error"] == "zip_broken"
    assert "omnivore" in importer.ZIPS


def test_ec7_a_zip_too_large_unpacked_or_with_too_many_lists_is_refused(client, account, monkeypatch):
    """MARK-23 EC-7: all members together over the limit refuse the ZIP, as do too many article lists; a saved text
    too large is left out, and a text named by two articles comes with the first only."""
    from app.services import import_sources

    monkeypatch.setattr(import_sources, "UNPACKED_MOST", 100)
    job = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    assert job["state"] == "failed" and job["error"] == "zip_broken"
    monkeypatch.undo()
    monkeypatch.setattr(import_sources, "METADATA_FILES_MOST", 1)
    job = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    assert job["state"] == "failed" and job["error"] == "zip_broken"
    monkeypatch.undo()
    twice = json.dumps([{"slug": "erster", "title": "Noch mal", "url": "https://om.example/9", "state": "Succeeded"}])
    job = _read(client, "omnivore", _omnivore({"metadata_3_to_3.json": twice}), "omnivore.zip")
    assert job["state"] == "read" and job["summary"]["texts"] == 1, job
    monkeypatch.setattr(import_sources, "CONTENT_MOST", 10)
    job = _read(client, "omnivore", _omnivore(), "omnivore2.zip")
    assert job["state"] == "read" and job["summary"]["texts"] == 0, job


def test_ec1_foreign_files_are_refused_per_source(client, account):
    """MARK-23 EC-1: other columns, other JSON, a ZIP without ``metadata_*.json``."""
    assert _read(client, "pocket", "name,link\nA,https://a.example\n", "x.csv")["error"] == "not_pocket"
    assert _read(client, "wallabag", json.dumps({"collections": []}), "x.json")["error"] == "not_wallabag"
    assert _read(client, "wallabag", json.dumps([{"url": "https://a.example"}]), "x.json")["error"] == "not_wallabag"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("nexmark.json", "{}")
    assert _read(client, "omnivore", buffer.getvalue(), "x.zip")["error"] == "not_omnivore"
    assert _read(client, "omnivore", b"no zip", "x.zip")["error"] == "not_omnivore"
    assert _entries(account.id) == []


def test_ec3_valid_files_without_links_make_nothing(client, account):
    """MARK-23 EC-3: a valid file without a link says there is nothing to take over."""
    assert _read(client, "pocket", "title,url,time_added,tags,status\n", "p.csv")["error"] == "empty"
    assert _read(client, "wallabag", "[]", "w.json")["error"] == "empty"


def test_ac7_the_same_file_twice_makes_nothing_twice(client, account, monkeypatch):
    """MARK-23 AC-7: in pieces to the end with its result; the same file again skips the links already there."""
    monkeypatch.setattr(importer, "PIECE_WITH_FILES", 1)
    job = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    done = _run(client, job)
    assert done["state"] == "done" and done["result"]["entries"] == 3
    again = _read(client, "omnivore", _omnivore(), "omnivore.zip")
    assert again["summary"]["known"] == 3
    assert _run(client, again)["result"]["skipped"]["known"] == 3
    assert len(_entries(account.id)) == 3
