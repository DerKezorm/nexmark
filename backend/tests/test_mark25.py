"""MARK-25 "Alle Tabs speichern", the server's side: ``POST /api/extension/save-tabs`` saves every tab of a window into
one list with the extension's key (AC-3, EC-6), counts what was there already, names what could not be saved, saves
nothing into a list gone or only to be read (EC-4), handles home-network addresses like a single save (EC-5), takes at
most 100 (EC-3) and creates nothing twice for the same key (EC-7). The extension's side is tested in
`frontend/src/mark25.extension.test.ts`."""

from __future__ import annotations

from sqlalchemy import select

from app.db import SessionLocal
from app.models_entries import Entry
from app.models_lists import EDIT, READ
from app.services import extension, once
from tests.conftest import make_account, new_client
from tests.test_mark13 import _code, _connect, _ext, _list, _share


def _entries(list_id: int) -> list[Entry]:
    with SessionLocal() as db:
        return list(db.scalars(select(Entry).where(Entry.list_id == list_id, Entry.deleted_at.is_(None))
                               .order_by(Entry.id)))


TABS = [
    {"url": "https://ferienhaus.example.com/seeblick?utm_source=news", "title": "Ferienhaus Seeblick"},
    {"url": "https://bahn.example.com/fahrplan", "title": "  Fahrplan   Bahn "},
    {"url": "https://wetter.example.com/", "title": ""},
]


def test_ac3_every_tab_into_the_list_with_its_title(client, account):
    """MARK-25 AC-3: each tab becomes an entry of the chosen list with the tab's title (until nexmark's own fetch
    brings the page's); the answer counts the saved ones and names the list; the list goes first in "Zuletzt
    benutzt"."""
    trip = _list(client, "Urlaub 2027")
    token, _ = _connect(client)
    with _ext(token) as ext:
        answer = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": TABS, "key": "k-1"})
        state = ext.get("/api/extension/state").json()
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["saved"], body["already"], body["failed"]) == (3, 0, [])
    assert body["list"] == {"id": trip["id"], "name": "Urlaub 2027", "inbox": False}
    rows = _entries(trip["id"])
    assert [row.host for row in rows] == ["ferienhaus.example.com", "bahn.example.com", "wetter.example.com"]
    assert [row.page_title or "" for row in rows] == ["Ferienhaus Seeblick", "Fahrplan Bahn", ""]
    assert state["recent"][0] == trip["id"]


def test_ac3_already_in_the_list_and_duplicates_count_once(client, account):
    """MARK-25 AC-3: a page already in the list is counted as there, never saved twice; two tabs with the same page
    (other tracking parameters) save it once; the other list's copy does not count."""
    trip = _list(client, "Urlaub 2027")
    other = _list(client, "Wunschliste")
    token, _ = _connect(client)
    with _ext(token) as ext:
        ext.post("/api/extension/save", json={"url": TABS[0]["url"], "list_id": trip["id"], "key": "one"})
        ext.post("/api/extension/save", json={"url": TABS[1]["url"], "list_id": other["id"], "key": "two"})
        twice = [*TABS, {"url": "https://bahn.example.com/fahrplan?utm_medium=x", "title": "Fahrplan"}]
        answer = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": twice, "key": "k-2"})
    assert answer.status_code == 200, answer.text
    assert (answer.json()["saved"], answer.json()["already"]) == (2, 1)
    assert len(_entries(trip["id"])) == 3 and len(_entries(other["id"])) == 1


def test_ac3_a_tab_that_cannot_be_saved_names_its_reason(client, account):
    """MARK-25 AC-3: a tab nexmark cannot take (no web address) is named with its reason; the others are saved."""
    trip = _list(client, "Urlaub 2027")
    token, _ = _connect(client)
    tabs = [TABS[0], {"url": "javascript:alert(1)", "title": "Böse"}, {"url": "", "title": "Leer"}]
    with _ext(token) as ext:
        answer = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": tabs, "key": "k-3"})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["saved"] == 1 and body["already"] == 0
    assert [row["title"] for row in body["failed"]] == ["Böse", "Leer"]
    assert all(row["reason"] and row["reason"] != "invalid" for row in body["failed"]), body["failed"]
    assert len(_entries(trip["id"])) == 1


def test_ec4_a_list_gone_or_only_to_read_saves_nothing(client, account):
    """MARK-25 EC-4: a list in the trash, never seen, or shared only to read answers like a single save would say
    it (``list_gone``, ``read_only``), and not one tab is saved, not even into the inbox."""
    gone = _list(client, "Alt")
    assert client.delete(f"/api/lists/{gone['id']}").status_code in (200, 204)
    anna = make_account("anna")
    with SessionLocal() as db:
        from app.models_lists import BookmarkList

        read = BookmarkList(owner_id=anna.id, name="Annas Küche", color="green", symbol="house")
        edit = BookmarkList(owner_id=anna.id, name="Annas Reise", color="blue", symbol="plane")
        db.add_all([read, edit])
        db.commit()
        read_id, edit_id = read.id, edit.id
    _share(read_id, account.id, READ)
    _share(edit_id, account.id, EDIT)
    token, _ = _connect(client)
    with SessionLocal() as db:
        before = db.query(Entry).count()
    with _ext(token) as ext:
        for list_id, code in ((gone["id"], "list_gone"), (999999, "list_gone"), (read_id, "read_only")):
            answer = ext.post("/api/extension/save-tabs", json={"list_id": list_id, "tabs": TABS, "key": ""})
            assert answer.status_code in (403, 404) and _code(answer) == code, (list_id, answer.text)
        with SessionLocal() as db:
            assert db.query(Entry).count() == before
        shared = ext.post("/api/extension/save-tabs", json={"list_id": edit_id, "tabs": TABS[:1], "key": ""})
    assert shared.status_code == 200 and shared.json()["saved"] == 1


def test_ec5_home_network_addresses_like_a_single_save(client, account):
    """MARK-25 EC-5: a tab in the home network is saved as a single save would save it (a bookmark nexmark does not
    fetch from outside); it is not refused."""
    trip = _list(client, "Heimnetz")
    token, _ = _connect(client)
    tabs = [{"url": "http://192.168.1.10:8123/lovelace", "title": "Home Assistant"}]
    with _ext(token) as ext:
        many = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": tabs, "key": "k-5"})
        single = ext.post("/api/extension/save", json={"url": "http://10.0.0.5/", "list_id": trip["id"], "key": "s"})
    assert many.status_code == 200 and many.json()["saved"] == 1 and many.json()["failed"] == []
    rows = {row.host: row for row in _entries(trip["id"])}
    assert single.status_code == 200
    assert rows["192.168.1.10"].fetch_state == rows["10.0.0.5"].fetch_state
    assert rows["192.168.1.10"].archive_state == rows["10.0.0.5"].archive_state


def test_ec3_at_most_100_at_once(client, account):
    """MARK-25 EC-3: 100 tabs are taken, 101 are refused before anything is saved."""
    trip = _list(client, "Viele")
    token, _ = _connect(client)
    tabs = [{"url": f"https://example.com/seite-{n}", "title": f"Seite {n}"} for n in range(extension.TABS_MOST + 1)]
    with _ext(token) as ext:
        refused = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": tabs, "key": "a"})
        assert refused.status_code == 422 and _entries(trip["id"]) == []
        taken = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": tabs[:100], "key": "b"})
    assert taken.status_code == 200 and taken.json()["saved"] == 100


def test_ec7_the_same_key_twice_creates_nothing_twice(client, account):
    """MARK-25 EC-7: a double click (the same key) gives the first answer; nothing is created twice, and the second
    answer still says "saved", not "already"."""
    once.forget()
    trip = _list(client, "Urlaub 2027")
    token, _ = _connect(client)
    with _ext(token) as ext:
        first = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": TABS, "key": "dbl"})
        second = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": TABS, "key": "dbl"})
        fresh = ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": TABS, "key": "new"})
    assert first.json() == second.json() and first.json()["saved"] == 3
    assert (fresh.json()["saved"], fresh.json()["already"]) == (0, 3)
    assert len(_entries(trip["id"])) == 3


def test_ec6_only_with_the_extension_key_or_the_browser_session(client, account):
    """MARK-25 EC-6: the route lies inside what an extension key may reach; without any key it answers 401."""
    trip = _list(client, "Urlaub 2027")
    with new_client() as plain:
        nobody = plain.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": TABS, "key": ""})
    assert nobody.status_code == 401
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert ext.post("/api/extension/save-tabs", json={"list_id": trip["id"], "tabs": [], "key": ""}).status_code \
            == 200
