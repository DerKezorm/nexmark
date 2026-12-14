"""MARK-15 Import: browser bookmarks, Linkwarden (export file and server, against a local test server) and nexmark's
ZIP become lists and entries, worked off in the background."""
from __future__ import annotations

import io
import json
import threading
import zipfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models_archive import Version
from app.models_entries import Entry, EntryTag, EntryWatcher, Tag
from app.models_lists import EDIT, BookmarkList, ListShare
from app.models_transfer import ImportJob
from app.models_watch import WatchEvent
from app.services import alive, import_sources, importer, scheduler, settings_service, transfer_worker, watchers

from .conftest import make_account, new_client
from .test_mark3 import _list, _save

CHROME = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<!-- This is an automatically generated file. -->
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
    <DT><H3 ADD_DATE="1600000000" LAST_MODIFIED="1700000000" PERSONAL_TOOLBAR_FOLDER="true">Lesezeichenleiste</H3>
    <DL><p>
        <DT><A HREF="https://example.com/start" ADD_DATE="1262304000">  Startseite 🚀 Grüße  </A>
        <DT><A HREF="javascript:alert(1)" ADD_DATE="1600000000">Skript</A>
        <DT><H3 ADD_DATE="1600000000">Reisen</H3>
        <DL><p>
            <DT><A HREF="https://example.com/rom" ADD_DATE="1500000000">&lt;b&gt;Rom&lt;/b&gt; &lt;script&gt;x&lt;/script&gt;</A>
            <DT><H3 ADD_DATE="1600000000">Italien</H3>
            <DL><p>
                <DT><A HREF="https://example.com/florenz">Florenz</A>
                <DT><A HREF="file:///home/me/plan.pdf">Plan</A>
            </DL><p>
        </DL><p>
    </DL><p>
    <DT><A HREF="https://example.com/lose" ADD_DATE="1400000000">Lose</A>
    <DT><A HREF="" ADD_DATE="1400000000">Leer</A>
</DL><p>
"""

FIREFOX = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Lesezeichen-Menü</H1>
<DL><p>
    <DT><A HREF="place:sort=8&maxResults=10" ADD_DATE="1600000000">Meistbesucht</A>
    <DT><A HREF="https://example.org/menu" ADD_DATE="1600000000" TAGS="kochen,Rezepte">Im Menü</A>
    <DD>Gute Rezepte
    <DT><H3 ADD_DATE="1600000000" PERSONAL_TOOLBAR_FOLDER="true">Lesezeichen-Symbolleiste</H3>
    <DL><p>
        <DT><A HREF="https://example.org/bar" ADD_DATE="1600000000" TAGS="Kochen">In der Leiste</A>
    </DL><p>
    <HR>
    <DT><H3 ADD_DATE="1600000000" UNFILED_BOOKMARKS_FOLDER="true">Weitere Lesezeichen</H3>
    <DL><p>
        <DT><H3>Arbeit</H3>
        <DL><p>
            <DT><A HREF="https://example.org/work">Arbeit</A>
        </DL><p>
    </DL><p>
</DL>
"""

SAFARI = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<HTML>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<Title>Lesezeichen</Title>
<H1>Lesezeichen</H1>
<DT><H3 FOLDED>Favoriten</H3>
<DL><p>
<DT><A HREF="https://example.net/fav">Favorit</A>
</DL><p>
<DT><H3 FOLDED>Leseliste</H3>
<DL><p>
<DT><A HREF="https://example.net/read">Lesen</A>
</DL><p>
</HTML>
"""

EMPTY = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
    <DT><H3>Leer</H3>
    <DL><p>
    </DL><p>
</DL><p>
"""


def _linkwarden(**extra: Any) -> dict[str, Any]:
    return {
        "id": 1, "name": "Me", "username": "me",
        "collections": [
            {"id": 10, "name": "Unorganized", "parentId": None, "links": [
                {"id": 100, "name": "Ohne", "url": "https://lw.example/loose", "description": "", "tags": [],
                 "createdAt": "2021-05-01T10:00:00.000Z", "collectionId": 10}]},
            {"id": 11, "name": "Rezepte", "parentId": None, "links": [
                {"id": 101, "name": "Kuchen", "url": "https://lw.example/kuchen", "description": "Lecker",
                 "tags": [{"id": 1, "name": "Backen"}, {"id": 2, "name": "backen"}],
                 "createdAt": "2020-01-02T03:04:05.000Z", "collectionId": 11},
                {"id": 102, "name": "Schon da", "url": "https://lw.example/known", "description": "",
                 "tags": [{"id": 3, "name": "Alt"}], "createdAt": "2020-01-03T03:04:05.000Z", "collectionId": 11}]},
            {"id": 12, "name": "Italien", "parentId": 13, "links": [
                {"id": 103, "name": "Florenz", "url": "https://lw.example/florenz", "description": "",
                 "tags": [], "createdAt": None, "collectionId": 12}]},
            {"id": 13, "name": "Reisen", "parentId": None, "links": []},
        ], **extra}


def _upload(client, source: str, data: bytes | str, name: str = "bookmarks.html"):
    body = data.encode() if isinstance(data, str) else data
    return client.post(f"/api/transfer/imports?source={source}&name={name}", content=body)


def _current(client) -> dict[str, Any]:
    answer = client.get("/api/transfer/imports")
    assert answer.status_code == 200, answer.text
    return answer.json()["current"]


def _read(client, source: str, data: bytes | str, name: str = "bookmarks.html") -> dict[str, Any]:
    answer = _upload(client, source, data, name)
    assert answer.status_code == 200, answer.text
    assert answer.json()["state"] == "reading"
    transfer_worker.run_pending()
    return _current(client)


def _plan(job: dict[str, Any], **extra: Any) -> dict[str, Any]:
    targets = {}
    for key, target in job["summary"]["suggest"].items():
        targets[key] = target if target.get("new") != "" else {"new": "Ohne Ordner"}
    return {"targets": targets, **extra}


def _run(client, job: dict[str, Any], **extra: Any) -> dict[str, Any]:
    answer = client.post(f"/api/transfer/imports/{job['id']}/start", json=_plan(job, **extra))
    assert answer.status_code == 200, answer.text
    transfer_worker.run_pending()
    return _current(client)


def _entries(account_id: int) -> list[Entry]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(Entry).join(BookmarkList, BookmarkList.id == Entry.list_id)
                               .where(BookmarkList.owner_id == account_id).order_by(Entry.id)))
        for row in rows:
            db.expunge(row)
        return rows


def _list_names(account_id: int) -> dict[int, str]:
    with SessionLocal() as db:
        return {row.id: row.name for row in db.scalars(select(BookmarkList).where(BookmarkList.owner_id == account_id,
                                                                                  BookmarkList.inbox.is_(False)))}


def _tags(entry_id: int) -> list[str]:
    with SessionLocal() as db:
        return list(db.scalars(select(Tag.name).join(EntryTag, EntryTag.tag_id == Tag.id)
                               .where(EntryTag.entry_id == entry_id).order_by(EntryTag.position)))


# --- Browser bookmarks ----------------------------------------------------------------------------------------------


def test_ac1_ec3_ec7_ec8_ec15_chrome_folders_become_lists_with_paths(client, account):
    """MARK-15 AC-1, AC-5, AC-6, EC-3, EC-7, EC-8, EC-15: a Chrome file is read with its folders (nested ones with the
    whole path, the bookmarks bar no part of the path below it, links outside every folder as "Ohne Ordner", into the
    inbox unless chosen otherwise), the
    addresses that are no web pages are named, umlauts and emoji stay, blanks at the ends go, HTML stays text, and
    every entry keeps the date of the file."""
    job = _read(client, "bookmarks", CHROME)
    assert job["state"] == "read", job
    summary = job["summary"]
    assert [(row["key"], row["count"]) for row in summary["collections"]] == [
        ("Lesezeichenleiste", 1), ("Reisen", 1), ("Reisen / Italien", 1), ("", 1)]
    assert summary["links"] == 4 and summary["not_web"] == 3
    done = _run(client, job)
    assert done["state"] == "done", done
    assert done["result"]["entries"] == 4
    assert done["result"]["lists_new"] == 3 and done["result"]["lists_used"] == 1
    assert done["result"]["skipped"]["not_web"] == 3
    assert {row["title"] for row in done["result"]["examples"]["not_web"]} == {"Skript", "Plan", "Leer"}
    names = set(_list_names(account.id).values())
    # A nested folder is a list below its folder's list (MARK-22 AC-9, which replaced the path in the name of EC-3).
    assert names == {"Lesezeichenleiste", "Reisen", "Italien"}
    with SessionLocal() as db:
        by_name = {row.name: row for row in db.scalars(select(BookmarkList).where(
            BookmarkList.owner_id == account.id))}
        assert by_name["Italien"].parent_id == by_name["Reisen"].id and by_name["Reisen"].parent_id is None
    rows = {row.url: row for row in _entries(account.id)}
    assert rows["https://example.com/start"].own_title == "Startseite 🚀 Grüße"
    assert rows["https://example.com/rom"].own_title == "<b>Rom</b> <script>x</script>"
    assert rows["https://example.com/start"].created_at == datetime(2010, 1, 1, tzinfo=UTC)
    assert rows["https://example.com/florenz"].created_at.date() == datetime.now(UTC).date()


def test_ac1_firefox_and_safari_files_with_tags_and_descriptions(client, account):
    """MARK-15 AC-1, AC-7: Firefox (menu at the top, bar and "other bookmarks" as the browser's own folders, tags,
    descriptions) and Safari (folders at the top) are read; tags with the same name count once."""
    job = _read(client, "bookmarks", FIREFOX)
    assert [row["key"] for row in job["summary"]["collections"]] == ["Lesezeichen-Symbolleiste", "Arbeit", ""]
    assert job["summary"]["tags"] == 2
    assert job["summary"]["not_web"] == 1
    _run(client, job)
    rows = {row.url: row for row in _entries(account.id)}
    assert rows["https://example.org/menu"].note == "Gute Rezepte"
    assert _tags(rows["https://example.org/menu"].id) == ["kochen", "Rezepte"]
    client.delete(f"/api/transfer/imports/{job['id']}")
    job = _read(client, "bookmarks", SAFARI)
    assert [row["key"] for row in job["summary"]["collections"]] == ["Favoriten", "Leseliste"]


def test_ac6_lists_of_the_same_name_are_chosen_and_targets_can_be_changed(client, account):
    """MARK-15 AC-6: an own list with the same name is chosen, else a new one; a collection can go into any own list
    or be left out ("Nicht übernehmen")."""
    reisen = _list(client, "reisen")
    job = _read(client, "bookmarks", CHROME)
    suggest = job["summary"]["suggest"]
    assert suggest["Reisen"] == {"list": reisen["id"]}
    assert suggest["Reisen / Italien"] == {"new": "Italien"}
    inbox = next(row["id"] for row in job["lists"] if row["inbox"])
    assert suggest[""] == {"list": inbox}
    plan = _plan(job)
    plan["targets"]["Lesezeichenleiste"] = {"skip": True}
    plan["targets"]["Reisen / Italien"] = {"list": reisen["id"]}
    client.post(f"/api/transfer/imports/{job['id']}/start", json=plan)
    transfer_worker.run_pending()
    done = _current(client)
    assert done["result"]["skipped"]["not_chosen"] == 1
    assert done["result"]["lists_new"] == 0 and done["result"]["lists_used"] == 2
    lists_of = {row.url: row.list_id for row in _entries(account.id)}
    assert lists_of["https://example.com/florenz"] == reisen["id"]
    assert lists_of["https://example.com/lose"] == inbox
    assert "https://example.com/start" not in lists_of


def test_ac6_a_list_of_somebody_else_is_no_target(client, account):
    """MARK-15 Out of Scope: only own and new lists are targets, also not a list shared with me for editing
    (MARK-10); the shared one is not offered either."""
    with new_client(make_account("anna")) as anna:
        foreign = _list(anna, "Fremd")
        shared = _list(anna, "Geteilt")
    with SessionLocal() as db:
        db.add(ListShare(list_id=shared["id"], account_id=account.id, level=EDIT))
        db.commit()
    job = _read(client, "bookmarks", CHROME)
    assert shared["id"] not in [row["id"] for row in job["lists"]]
    for target in (foreign, shared):
        plan = _plan(job)
        plan["targets"]["Reisen"] = {"list": target["id"]}
        answer = client.post(f"/api/transfer/imports/{job['id']}/start", json=plan)
        assert answer.status_code == 404
        assert _current(client)["state"] == "read"


# --- Linkwarden export ----------------------------------------------------------------------------------------------


def test_ac2_ac7_ec2_linkwarden_export_with_tags_notes_and_known_links(client, account):
    """MARK-15 AC-2, AC-6, AC-7, EC-2, EC-3, EC-15: collections become lists (sub-collections with their path,
    "Unorganized" as the row without a collection), tags and descriptions come along; a link already in an own list
    is skipped and stays as it is."""
    rezepte = _list(client, "Rezepte")
    elsewhere = _list(client, "Woanders")
    known = _save(client, "https://lw.example/known", elsewhere["id"], note="meins").json()
    job = _read(client, "linkwarden", json.dumps(_linkwarden()), "backup.json")
    summary = job["summary"]
    # "Reisen" holds no link of its own, but stays as the list above "Italien" (MARK-22 AC-9).
    assert [(row["key"], row["name"], row["parent"]) for row in summary["collections"]] == [
        ("Rezepte", "Rezepte", None), ("Reisen", "Reisen", None), ("Reisen / Italien", "Italien", "Reisen"),
        ("", "", None)]
    assert summary["known"] == 1 and summary["tags"] == 2
    assert job["summary"]["suggest"]["Rezepte"] == {"list": rezepte["id"]}
    done = _run(client, job, tags=True, notes=True, skip_known=True)
    assert done["result"]["entries"] == 3
    assert done["result"]["skipped"]["known"] == 1
    rows = {row.url: row for row in _entries(account.id)}
    kuchen = rows["https://lw.example/kuchen"]
    assert kuchen.list_id == rezepte["id"] and kuchen.note == "Lecker"
    assert _tags(kuchen.id) == ["Backen"]
    assert kuchen.created_at == datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert rows["https://lw.example/known"].id == known["id"] and rows["https://lw.example/known"].note == "meins"


def test_ac7_ec2_without_tags_notes_and_skipping_known_ones_become_own_entries(client, account):
    """MARK-15 AC-7, EC-2: without the ticks no tags and no notes come along; with "Schon gespeicherte Links
    überspringen" off a link of another own list becomes an entry of its own, never a second one in the same list."""
    elsewhere = _list(client, "Woanders")
    _save(client, "https://lw.example/known", elsewhere["id"])
    rezepte = _list(client, "Rezepte")
    _save(client, "https://lw.example/kuchen", rezepte["id"])
    job = _read(client, "linkwarden", json.dumps(_linkwarden()), "backup.json")
    done = _run(client, job, tags=False, notes=False, skip_known=False)
    assert done["result"]["skipped"]["in_list"] == 1
    assert done["result"]["skipped"]["known"] == 0
    with SessionLocal() as db:
        copies = db.scalar(select(func.count()).select_from(Entry).where(Entry.url == "https://lw.example/known"))
    assert copies == 2
    rows = {row.url: row for row in _entries(account.id) if row.list_id == rezepte["id"]}
    assert rows["https://lw.example/known"].note == ""
    assert _tags(rows["https://lw.example/known"].id) == []


def test_ec1_a_foreign_file_is_refused(client, account):
    """MARK-15 EC-1: a file that is no bookmark file or Linkwarden export is refused with its reason."""
    job = _read(client, "bookmarks", b"%PDF-1.7 nothing", "doc.pdf")
    assert job["state"] == "failed" and job["error"] == "not_bookmarks"
    job = _read(client, "linkwarden", '{"links": []}', "other.json")
    assert job["state"] == "failed" and job["error"] == "not_linkwarden"
    job = _read(client, "linkwarden", "not json", "other.json")
    assert job["error"] == "not_linkwarden"
    assert _list_names(account.id) == {}


def test_ec6_a_file_without_links_makes_nothing(client, account):
    """MARK-15 EC-6: a valid file without a link says there is nothing to take over and makes nothing."""
    job = _read(client, "bookmarks", EMPTY)
    assert job["state"] == "failed" and job["error"] == "empty"
    assert _list_names(account.id) == {}
    assert _entries(account.id) == []


def test_ec14_a_file_larger_than_the_server_takes_is_refused_with_the_limit(client, account, monkeypatch):
    """MARK-15 EC-14: too large answers 413 ``too_large`` with the limit; nothing of the upload stays."""
    monkeypatch.setattr(import_sources, "FILE_MOST", 1024 * 1024)
    answer = _upload(client, "bookmarks", "x" * (1024 * 1024 + 10))
    assert answer.status_code == 413
    assert answer.json()["detail"] == {"code": "too_large", "message": "The file is too large.", "max_mb": 1}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ImportJob)) == 0
    limits = client.get("/api/transfer/imports").json()["limits"]
    assert limits["file_mb"] == 1 and limits["zip_mb"] > 1000


def test_ac9_cancel_takes_nothing_over(client, account):
    """MARK-15 AC-9: "Abbrechen" before the start takes nothing over."""
    job = _read(client, "bookmarks", CHROME)
    assert client.delete(f"/api/transfer/imports/{job['id']}").status_code == 204
    transfer_worker.run_pending()
    assert _current(client) is None
    assert _entries(account.id) == []
    assert _list_names(account.id) == {}


def test_ec9_a_restart_goes_on_where_it_stood_without_doubles(client, account, monkeypatch):
    """MARK-15 EC-4, EC-9: the import runs in pieces and shows its progress; after a restart it goes on from the last
    piece, nothing twice."""
    monkeypatch.setattr(importer, "PIECE", 2)
    links = "".join(f'<DT><A HREF="https://many.example/{index}">Link {index}</A>\n' for index in range(7))
    job = _read(client, "bookmarks", f"<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n{links}</DL><p>")
    client.post(f"/api/transfer/imports/{job['id']}/start", json=_plan(job))
    assert importer.work()
    middle = _current(client)
    assert middle["state"] == "running" and middle["done"] == 2 and middle["total"] == 7
    importer._forget_items(job["id"])
    transfer_worker.run_pending()
    done = _current(client)
    assert done["state"] == "done" and done["result"]["entries"] == 7
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.url.like("https://many.example/%"))) == 7


def test_ec10_two_clicks_and_the_same_file_twice_make_nothing_twice(client, account):
    """MARK-15 EC-10: a second click on "importieren" changes nothing; the same file again skips what is there."""
    job = _read(client, "bookmarks", CHROME)
    plan = _plan(job)
    first = client.post(f"/api/transfer/imports/{job['id']}/start", json=plan)
    second = client.post(f"/api/transfer/imports/{job['id']}/start", json=plan)
    assert first.status_code == 200 and second.status_code == 200
    transfer_worker.run_pending()
    assert _current(client)["result"]["entries"] == 4
    again = _read(client, "bookmarks", CHROME)
    assert again["summary"]["known"] == 4
    done = _run(client, again)
    assert done["result"]["entries"] == 0 and done["result"]["skipped"]["known"] == 4
    assert len(_entries(account.id)) == 4


def test_ac8_watchers_for_the_new_entries(client, account):
    """MARK-15 AC-8: "Vorgabe der Zielliste" (the list's defaults), "Keine Wächter", "Jede Änderung, täglich"."""
    watched = _list(client, "Reisen", watch_defaults=[{"kind": "price", "every": "1d"}])
    for choice, expected, follows in (("list", [{"kind": "price", "every": "1d", "price_when": "falls"}], True),
                                      ("none", [], False), ("any_daily", [{"kind": "any", "every": "1d"}], False)):
        job = _read(client, "bookmarks", CHROME)
        plan = _plan(job, watchers=choice, skip_known=False)
        plan["targets"] = {key: {"skip": True} for key in plan["targets"]}
        plan["targets"]["Reisen"] = {"list": watched["id"]}
        client.post(f"/api/transfer/imports/{job['id']}/start", json=plan)
        transfer_worker.run_pending()
        assert _current(client)["state"] == "done"
        with SessionLocal() as db:
            entry = db.scalar(select(Entry).where(Entry.list_id == watched["id"]))
            specs = list(db.scalars(select(EntryWatcher.spec).where(EntryWatcher.entry_id == entry.id)))
            assert specs == expected, choice
            assert entry.follows_default is follows
            db.delete(entry)
            db.commit()


def test_ac4_new_entries_wait_for_the_polite_fetch(client, account):
    """MARK-15 AC-4: the new entries are due for the archive's fetch (gap per website, MARK-18); the quick fetch
    without a gap waits a day."""
    job = _read(client, "bookmarks", CHROME)
    _run(client, job)
    for row in _entries(account.id):
        assert row.archive_due_at is not None
        assert row.next_fetch_at is not None and (row.next_fetch_at - row.archive_due_at).total_seconds() > 23 * 3600
        assert row.import_quiet is True


def test_ec13_home_network_addresses_become_entries_and_stay_bookmarks(client, account):
    """MARK-15 EC-13: an address in the home network becomes an entry; it is fetched only when the operator allowed
    the home network (MARK-4)."""
    job = _read(client, "bookmarks", '<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n'
                                     '<DT><A HREF="http://192.168.1.5/admin">Router</A>\n</DL><p>')
    _run(client, job)
    (row,) = _entries(account.id)
    assert row.url == "http://192.168.1.5/admin"
    scheduler.run_pending()
    (row,) = _entries(account.id)
    assert row.archive_state == "local"


def test_ec5_a_dead_page_of_an_imported_entry_tells_nobody_at_once(client, account):
    """MARK-15 EC-5: a page found dead at the first look of an imported entry is an event without a notice now; an
    entry saved by hand still tells; the first answer ends the quiet."""
    job = _read(client, "bookmarks", CHROME)
    _run(client, job)
    imported = _entries(account.id)[0]
    own = _save(client, "https://example.com/own", None).json()
    with SessionLocal() as db:
        for entry_id in (imported.id, own["id"]):
            entry = db.get(Entry, entry_id)
            alive._fail(db, entry, entry.created_at, "http_404", at_once=True)
        db.commit()
        events = {row.entry_id: row.notify for row in db.scalars(select(WatchEvent))}
    assert events == {imported.id: False, own["id"]: True}
    with SessionLocal() as db:
        entry = db.get(Entry, imported.id)

        class _Page:
            ok, status = True, 200

        importer._answered(db, entry, type("Job", (), {"page": _Page()})())
        assert entry.import_quiet is False
        event = WatchEvent(entry_id=entry.id, kind="dead", sentence={}, notify=True)
        db.add(event)
        db.flush()
        for hook in watchers.ON_EVENT[:1]:
            hook(db, event)
        assert event.notify is True
        db.rollback()


def test_only_the_browser_and_only_own_imports(client, account):
    """MARK-15 (rights): imports are for the page in a signed-in browser; another account's import answers like
    none."""
    job = _read(client, "bookmarks", CHROME)
    answer = client.get("/api/transfer/imports", headers={"Authorization": "Bearer nmk_x"})
    assert answer.status_code in (401, 403)
    with new_client(make_account("anna")) as anna:
        assert anna.get("/api/transfer/imports").json()["current"] is None
        assert anna.post(f"/api/transfer/imports/{job['id']}/start", json=_plan(job)).status_code == 404
        assert anna.delete(f"/api/transfer/imports/{job['id']}").status_code == 404


def test_a_new_file_replaces_one_read_but_not_a_running_import(client, account, monkeypatch):
    """MARK-15 AC-5 ("Andere Datei"): a new file replaces one that was read; while an import runs there is no second
    one."""
    first = _read(client, "bookmarks", CHROME)
    second = _read(client, "bookmarks", FIREFOX)
    assert second["id"] != first["id"]
    with SessionLocal() as db:
        assert db.get(ImportJob, first["id"]) is None
    monkeypatch.setattr(importer, "PIECE", 1)
    client.post(f"/api/transfer/imports/{second['id']}/start", json=_plan(second))
    importer.work()
    answer = _upload(client, "bookmarks", CHROME)
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "import_running"


# --- Linkwarden server ----------------------------------------------------------------------------------------------


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(out, "PNG")
    return out.getvalue()


class _Linkwarden:
    """A local Linkwarden: collections, search in pages of two, archives."""

    def __init__(self, key: str = "lw-key", shape: str = "v2") -> None:
        self.key, self.shape = key, shape
        self.asked: list[str] = []
        links = [
            {"id": 1, "name": "Eins", "url": "https://lw.example/1", "description": "erste", "collectionId": 5,
             "createdAt": "2019-06-01T00:00:00.000Z", "tags": [{"name": "Neu"}],
             "image": "archives/5/1.png", "readable": "archives/5/1_readability.json"},
            {"id": 2, "name": "Zwei", "url": "https://lw.example/2", "description": "", "collectionId": 5,
             "createdAt": "2019-06-02T00:00:00.000Z", "tags": [], "image": "unavailable", "readable": None},
            {"id": 3, "name": "Drei", "url": "https://lw.example/3", "description": "", "collectionId": 6,
             "createdAt": "2019-06-03T00:00:00.000Z", "tags": [], "image": None, "readable": None},
        ]
        self.links = links
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                return

            def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                server.asked.append(self.path)
                if self.headers.get("Authorization") != f"Bearer {server.key}":
                    self._send(401, b'{"response": "You must be logged in."}')
                    return
                if server.shape == "odd":
                    self._send(200, b'{"something": "else"}')
                    return
                if self.path == "/api/v1/collections":
                    self._send(200, json.dumps({"response": [
                        {"id": 5, "name": "Lesen", "parentId": None},
                        {"id": 6, "name": "Unorganized", "parentId": None}]}).encode())
                elif self.path.startswith("/api/v1/search"):
                    cursor = int(self.path.split("cursor=")[1]) if "cursor=" in self.path else 0
                    page = server.links[cursor:cursor + 2]
                    following = cursor + 2 if cursor + 2 < len(server.links) else None
                    self._send(200, json.dumps({"data": {"links": page, "nextCursor": following}}).encode())
                elif self.path == "/api/v1/archives/1?format=0":
                    self._send(200, _png(), "image/png")
                elif self.path == "/api/v1/archives/1?format=3":
                    self._send(200, json.dumps({"title": "Eins", "textContent": "Der Text der Seite"}).encode())
                else:
                    self._send(404, b"{}")

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def linkwarden_server():
    server = _Linkwarden()
    yield server
    server.close()


def _home(allowed: bool) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"home_network": allowed})


def _from_server(client, url: str, key: str) -> dict[str, Any]:
    answer = client.post("/api/transfer/imports/linkwarden", json={"url": url, "key": key})
    assert answer.status_code == 200, answer.text
    transfer_worker.run_pending()
    return _current(client)


def test_ac10_ac11_a_linkwarden_server_with_its_archive(client, account, linkwarden_server):
    """MARK-15 AC-10, AC-11: nexmark reads the collections from the server (all pages) and goes on as with a file;
    with the archive ticked, Linkwarden's copy (screenshot and page text) becomes the entry's first version, never the
    PDF; the key is gone after the end."""
    _home(True)
    job = _from_server(client, linkwarden_server.url, "lw-key")
    assert job["state"] == "read", job
    assert job["summary"]["links"] == 3 and job["summary"]["archive"] == 1
    assert job["summary"]["archive_bytes"] > 0
    assert [row["key"] for row in job["summary"]["collections"]] == ["Lesen", ""]
    done = _run(client, job, archive=True)
    assert done["state"] == "done" and done["result"]["entries"] == 3
    rows = {row.url: row for row in _entries(account.id)}
    first = rows["https://lw.example/1"]
    assert first.archive_state == "ok" and first.archive_due_at is None and first.preview_at is not None
    with SessionLocal() as db:
        version = db.scalar(select(Version).where(Version.entry_id == first.id))
        assert version.text == "Der Text der Seite" and version.shot_bytes > 0 and version.reason == "first"
        assert db.get(ImportJob, job["id"]).server_key == ""
    assert rows["https://lw.example/2"].archive_due_at is not None
    assert not any("format=2" in path for path in linkwarden_server.asked)
    assert any("cursor=2" in path for path in linkwarden_server.asked)


def test_ac11_without_the_archive_nexmark_makes_its_own_copy(client, account, linkwarden_server):
    """MARK-15 AC-7, AC-11: without the tick no copy is asked for; the entries wait for nexmark's first version."""
    _home(True)
    job = _from_server(client, linkwarden_server.url, "lw-key")
    _run(client, job, archive=False)
    assert not any("/archives/" in path for path in linkwarden_server.asked)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Version)) == 0


def test_ec11_wrong_key_unreachable_server_and_unknown_answers(client, account, linkwarden_server):
    """MARK-15 EC-11: a wrong key, a server that does not answer and an answer in an unknown form each say what is
    wrong; nothing is imported."""
    _home(True)
    assert _from_server(client, linkwarden_server.url, "wrong")["error"] == "lw_key"
    assert _from_server(client, "http://127.0.0.1:9", "lw-key")["error"] == "lw_unreachable"
    linkwarden_server.shape = "odd"
    assert _from_server(client, linkwarden_server.url, "lw-key")["error"] == "lw_version"
    assert _entries(account.id) == []
    answer = client.post("/api/transfer/imports/linkwarden", json={"url": "ftp://x", "key": "k"})
    assert answer.status_code == 422


def test_ec12_a_linkwarden_server_in_the_home_network_needs_the_operator(client, account, linkwarden_server):
    """MARK-15 EC-12: with home-network addresses not allowed the server is refused with ``lw_home``; the export file
    still goes."""
    _home(False)
    job = _from_server(client, linkwarden_server.url, "lw-key")
    assert job["state"] == "failed" and job["error"] == "lw_home"
    assert linkwarden_server.asked == []
    assert _read(client, "linkwarden", json.dumps(_linkwarden()), "backup.json")["state"] == "read"


# --- nexmark's ZIP --------------------------------------------------------------------------------------------------


def _zip(manifest: dict[str, Any], files: dict[str, bytes] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("nexmark.json", json.dumps(manifest))
        for name, data in (files or {}).items():
            archive.writestr(name, data)
    return out.getvalue()


def _shot() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 10, 200)).save(out, "JPEG")
    return out.getvalue()


def _manifest(version: int = 1) -> dict[str, Any]:
    return {
        "format": "nexmark-export", "format_version": version, "app_version": "0.1.0",
        "created_at": "2026-12-01T10:00:00+00:00",
        "lists": [{"key": "l1", "name": "Reisen", "inbox": False, "color": "green", "symbol": "plane",
                   "watch_defaults": [{"kind": "any", "every": "1d"}]},
                  {"key": "l2", "name": "", "inbox": True, "color": "grey", "symbol": "inbox", "watch_defaults": []}],
        "entries": [
            {"list": "l1", "url": "https://zip.example/hotel", "title": "Mein Hotel", "page_title": "Hotel Seeblick",
             "description": "Am See", "note": "Zimmer 3", "tags": ["Urlaub"], "created_at": "2018-03-04T05:06:07+00:00",
             "watchers": [{"kind": "price", "every": "1d", "price_when": "falls"}], "preview": "entries/1/preview.jpg",
             "versions": [
                 {"created_at": "2018-03-04T06:00:00+00:00", "reason": "first", "kind": "page", "title": "Hotel",
                  "final_url": "https://zip.example/hotel", "text": "entries/1/1/text.txt",
                  "shot": "entries/1/1/shot.jpg", "shot_width": 64, "shot_height": 48, "boxes": None,
                  "file": None, "areas": None},
                 {"created_at": "2019-03-04T06:00:00+00:00", "reason": "change", "kind": "page", "title": "Hotel",
                  "final_url": "https://zip.example/hotel", "text": "entries/1/2/text.txt", "shot": None,
                  "boxes": None, "file": None}]},
            {"list": "l2", "url": "https://zip.example/inbox", "title": None, "page_title": "Im Eingang",
             "note": "", "tags": [], "created_at": None, "watchers": None, "versions": []}]}


def _zip_files() -> dict[str, bytes]:
    return {"entries/1/preview.jpg": _shot(), "entries/1/1/text.txt": b"Erste Fassung",
            "entries/1/1/shot.jpg": _shot(), "entries/1/2/text.txt": b"Zweite Fassung"}


def test_ac12_a_nexmark_zip_with_versions_screenshots_and_watchers_from_the_file(client, account):
    """MARK-15 AC-12 (MARK-16 AC-9): the ZIP's lists are mapped like collections, the inbox to the inbox;
    "Wächter aus der Datei" is chosen; entries come with their versions (dates kept), screenshots and watchers."""
    job = _read(client, "nexmark", _zip(_manifest(), _zip_files()), "nexmark.zip")
    assert job["state"] == "read", job
    assert job["summary"]["links"] == 2 and job["summary"]["versions"] == 2 and job["summary"]["shots"] == 1
    inbox = next(row["id"] for row in job["lists"] if row["inbox"])
    assert job["summary"]["suggest"]["l2"] == {"list": inbox}
    assert job["summary"]["suggest"]["l1"] == {"new": "Reisen"}
    client.post(f"/api/transfer/imports/{job['id']}/start", json={"targets": job["summary"]["suggest"]})
    transfer_worker.run_pending()
    done = _current(client)
    assert done["state"] == "done" and done["plan"]["watchers"] == "file"
    rows = {row.url: row for row in _entries(account.id)}
    hotel = rows["https://zip.example/hotel"]
    assert hotel.own_title == "Mein Hotel" and hotel.page_title == "Hotel Seeblick" and hotel.note == "Zimmer 3"
    assert hotel.created_at == datetime(2018, 3, 4, 5, 6, 7, tzinfo=UTC)
    assert hotel.archive_state == "ok" and hotel.archive_due_at is None and hotel.preview_at is not None
    with SessionLocal() as db:
        made = db.get(BookmarkList, hotel.list_id)
        assert (made.name, made.color, made.symbol) == ("Reisen", "green", "plane")
        assert made.watch_defaults == [{"kind": "any", "every": "1d"}]
        versions = list(db.scalars(select(Version).where(Version.entry_id == hotel.id).order_by(Version.created_at)))
        assert [(row.text, row.reason, row.shot_bytes > 0) for row in versions] == [
            ("Erste Fassung", "first", True), ("Zweite Fassung", "change", False)]
        assert versions[0].created_at == datetime(2018, 3, 4, 6, tzinfo=UTC)
        specs = list(db.scalars(select(EntryWatcher.spec).where(EntryWatcher.entry_id == hotel.id)))
        assert specs == [{"kind": "price", "every": "1d", "price_when": "falls"}]
    assert rows["https://zip.example/inbox"].list_id == inbox
    assert rows["https://zip.example/inbox"].follows_default is True


def test_mark2_ec15_a_zip_from_before_t9_keeps_its_looks_and_unknown_ones_fall_back(client, account):
    """MARK-2 EC-15 (finding T9), MARK-15 AC-12: a ZIP's lists bring their colour and symbol along: the keys of the
    eight colours from before T9 as the palette names them, an own #rrggbb, any symbol of the catalogue; what nexmark
    does not know becomes no colour and the bookmark, the import goes on."""
    manifest = _manifest()
    looks = [("Gelb", "amber", "ticket"), ("Grau", "grey", "heart"), ("Eigen", "#ABCDEF", "sofa"),
             ("Fremd", "crimson", "skull-crossbones"), ("Leer", None, None)]
    for index, (name, color, symbol) in enumerate(looks):
        manifest["lists"].append({"key": f"x{index}", "name": name, "inbox": False, "color": color, "symbol": symbol,
                                  "watch_defaults": []})
        manifest["entries"].append({"list": f"x{index}", "url": f"https://zip.example/{index}", "title": None,
                                    "page_title": name, "note": "", "tags": [], "created_at": None, "watchers": None,
                                    "versions": []})
    job = _read(client, "nexmark", _zip(manifest, _zip_files()), "nexmark.zip")
    assert job["state"] == "read", job
    client.post(f"/api/transfer/imports/{job['id']}/start", json={"targets": job["summary"]["suggest"]})
    transfer_worker.run_pending()
    assert _current(client)["state"] == "done"
    with SessionLocal() as db:
        made = {row.name: (row.color, row.symbol) for row in db.scalars(
            select(BookmarkList).where(BookmarkList.owner_id == account.id, BookmarkList.inbox.is_(False)))}
    assert made["Reisen"] == ("green", "plane")
    assert made["Gelb"] == ("honey", "ticket") and made["Grau"] == ("gray", "heart")
    assert made["Eigen"] == ("#abcdef", "sofa")
    assert made["Fremd"] == ("", "bookmark") and made["Leer"] == ("", "bookmark")


def test_ac12_ec10_the_same_zip_twice_makes_nothing_twice(client, account):
    """MARK-15 AC-12, MARK-16 EC-10: the same ZIP again skips what is there."""
    data = _zip(_manifest(), _zip_files())
    job = _read(client, "nexmark", data, "nexmark.zip")
    client.post(f"/api/transfer/imports/{job['id']}/start", json={"targets": job["summary"]["suggest"]})
    transfer_worker.run_pending()
    again = _read(client, "nexmark", data, "nexmark.zip")
    assert again["summary"]["known"] == 2
    client.post(f"/api/transfer/imports/{again['id']}/start", json={"targets": again["summary"]["suggest"]})
    transfer_worker.run_pending()
    assert _current(client)["result"]["skipped"]["known"] == 2
    assert len(_entries(account.id)) == 2


def test_ac12_newer_broken_and_foreign_zips_are_refused(client, account):
    """MARK-15 AC-12, MARK-16 EC-4, EC-5: a ZIP of a newer nexmark, one with a missing file, one with an odd value in
    its manifest (a width "abc") and one that is no nexmark ZIP are refused with their reason, nothing half made and
    nothing left "wird gelesen"; an older version is read."""
    assert _read(client, "nexmark", _zip(_manifest(2), _zip_files()), "n.zip")["error"] == "zip_newer"
    broken = _zip_files()
    del broken["entries/1/1/shot.jpg"]
    assert _read(client, "nexmark", _zip(_manifest(), broken), "n.zip")["error"] == "zip_broken"
    for odd in ("abc", -5, [1], 1.5):
        wrong = _manifest()
        wrong["entries"][0]["versions"][0]["shot_width"] = odd
        assert _read(client, "nexmark", _zip(wrong, _zip_files()), "n.zip")["error"] == "zip_broken", odd
    assert _read(client, "nexmark", b"PK\x03\x04 nonsense", "n.zip")["error"] == "not_nexmark"
    assert _read(client, "nexmark", _zip({"format": "other"}), "n.zip")["error"] == "not_nexmark"
    assert _list_names(account.id) == {}


def test_import_is_in_never_again():
    """MARK-15: the import's table keeps its numbers (MARK-1)."""
    from app import db as db_module

    assert "imports" in db_module.NEVER_AGAIN
