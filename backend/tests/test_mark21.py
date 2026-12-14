"""MARK-21 pinning and the home page: personal pins (read too, not seen by others, filter with number, trash, taking
away, moving, twice), the home page's sections with their entries, the layout per account, the account going for good
and the backup."""

from __future__ import annotations

import sqlite3
import zipfile
from datetime import timedelta

from app.db import SessionLocal
from app.models import Account, utcnow
from app.models_entries import Entry
from app.models_home import EntryPin, HomeLayout
from app.models_lists import ListShare
from app.services import backup_hooks, backups
from tests.conftest import PASSWORD, make_account, new_client


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


def _list(client, name: str = "Reisen") -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int | None = None) -> int:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def _home(client) -> dict:
    answer = client.get("/api/home")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _section(client, key: str) -> dict:
    return next(section for section in _home(client)["sections"] if section["key"] == key)


def test_ac1_pin_any_entry_one_sees_also_read_ac2_others_do_not_see_it(client, account):
    """MARK-21 AC-1, AC-2: pin with "Lesen" too; the row and the entry say ``pinned``; somebody else with access sees
    it unpinned; an entry of a stranger's list is not found."""
    other = make_account("ben")
    with new_client(other) as ben:
        read = _list(ben, "Bens")
        _share(read["id"], account.id, "read")
        shared = _save(ben, "https://example.com/r", read["id"])
        hidden = _save(ben, "https://example.com/h", _list(ben, "Geheim")["id"])
        assert client.put(f"/api/entries/{shared}/pin").json() == {"pinned": True}
        assert client.get(f"/api/entries/{shared}").json()["pinned"] is True
        assert ben.get(f"/api/entries/{shared}").json()["pinned"] is False
        assert ben.get("/api/entries", params={"filter": "pinned"}).json()["items"] == []
        assert client.put(f"/api/entries/{hidden}/pin").status_code == 404
    assert client.get("/api/entries", params={"list_id": read["id"]}).json()["items"][0]["pinned"] is True
    assert client.delete(f"/api/entries/{shared}/pin").json() == {"pinned": False}
    assert client.get(f"/api/entries/{shared}").json()["pinned"] is False


def test_ac3_the_filter_pinned_with_its_number(client, account):
    """MARK-21 AC-3: the filter "Angeheftet" in a list and in all entries, with a number like the other filters."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"])
    _save(client, "https://example.com/b", made["id"])
    c = _save(client, "https://example.com/c")
    client.put(f"/api/entries/{a}/pin")
    client.put(f"/api/entries/{c}/pin")
    in_list = client.get("/api/entries", params={"list_id": made["id"], "filter": "pinned"}).json()
    assert [row["id"] for row in in_list["items"]] == [a] and in_list["counts"]["pinned"] == 1
    every = client.get("/api/entries", params={"filter": "pinned"}).json()
    assert {row["id"] for row in every["items"]} == {a, c} and every["counts"]["pinned"] == 2
    assert every["counts"]["all"] == 3


def test_ec1_trash_and_taking_away_hide_it_ec4_moving_keeps_it_ec5_twice_once(client, account):
    """MARK-21 EC-1, EC-4, EC-5: pinned twice is one row; moved stays pinned; in the trash it is missing and comes back
    pinned; a list taken away hides it."""
    made = _list(client)
    other = _list(client, "Anders")
    a = _save(client, "https://example.com/a", made["id"])
    client.put(f"/api/entries/{a}/pin")
    client.put(f"/api/entries/{a}/pin")
    with SessionLocal() as db:
        assert db.query(EntryPin).filter(EntryPin.entry_id == a).count() == 1
    assert client.post("/api/entries/bulk", json={"action": "move", "ids": [a], "target": other["id"]}).status_code \
        == 200
    assert [row["id"] for row in _section(client, "pinned")["items"]] == [a]
    client.delete(f"/api/entries/{a}")
    assert _section(client, "pinned")["items"] == []
    assert client.get("/api/entries", params={"filter": "pinned"}).json()["counts"]["pinned"] == 0
    assert client.post(f"/api/entries/{a}/restore").status_code == 200
    assert [row["id"] for row in _section(client, "pinned")["items"]] == [a]
    ben = make_account("ben")
    with new_client(ben) as ben_client:
        theirs = _list(ben_client, "Bens")
        entry = _save(ben_client, "https://example.com/b", theirs["id"])
        _share(theirs["id"], account.id, "read")
        client.put(f"/api/entries/{entry}/pin")
        assert len(_section(client, "pinned")["items"]) == 2
        with SessionLocal() as db:
            db.query(ListShare).filter(ListShare.list_id == theirs["id"]).delete()
            db.commit()
    assert [row["id"] for row in _section(client, "pinned")["items"]] == [a]


def test_ac4_the_default_sections_and_the_empty_start(client, account):
    """MARK-21 AC-4: by default "Angeheftet", "Zuletzt geändert", "Neueste" in this order."""
    page = _home(client)
    assert page["layout"] == ["pinned", "changed", "recent"] == page["default"]
    assert [section["key"] for section in page["sections"]] == ["pinned", "changed", "recent"]
    assert all(section["items"] == [] and section["total"] == 0 for section in page["sections"])


def test_ac5_to_ac8_the_sections_show_six_newest_first(client, account):
    """MARK-21 AC-5 to AC-8: pinned by the newest pin, newest saved, newest change with its sentence, a list's newest;
    at most 6 with the number there are."""
    made = _list(client)
    ids = [_save(client, f"https://example.com/{n}", made["id"]) for n in range(8)]
    for entry_id in (ids[2], ids[0], ids[5]):
        client.put(f"/api/entries/{entry_id}/pin")
    with SessionLocal() as db:
        for n, entry_id in enumerate((ids[1], ids[3])):
            row = db.get(Entry, entry_id)
            row.last_change = f"Preis gesunken {n}"
            row.last_change_at = utcnow() - timedelta(hours=5 - n)
        db.commit()
    assert client.put("/api/home/layout", json={"sections": ["pinned", "changed", "recent", f"list:{made['id']}"]}) \
        .status_code == 200
    page = {section["key"]: section for section in _home(client)["sections"]}
    assert [row["id"] for row in page["pinned"]["items"]] == [ids[5], ids[0], ids[2]]
    assert [row["id"] for row in page["changed"]["items"]] == [ids[3], ids[1]]
    assert page["changed"]["items"][0]["last_change"] == "Preis gesunken 1"
    assert [row["id"] for row in page["recent"]["items"]] == list(reversed(ids))[:6]
    assert page["recent"]["total"] == 8
    listed = page[f"list:{made['id']}"]
    assert listed["list"]["name"] == "Reisen" and listed["total"] == 8 and len(listed["items"]) == 6


def test_ac9_the_layout_is_checked_and_kept_ac10_per_account_on_the_server(client, account):
    """MARK-21 AC-9, AC-10, EC-3: the order is kept on the server for the account (another browser sees it), each once;
    unknown keys and lists one does not see are refused; nothing chosen is allowed."""
    made = _list(client)
    saved = client.put("/api/home/layout", json={"sections": ["recent", f"list:{made['id']}", "recent", "pinned"]})
    assert saved.json()["layout"] == ["recent", f"list:{made['id']}", "pinned"]
    with new_client(account) as other_browser:
        assert other_browser.get("/api/home").json()["layout"] == ["recent", f"list:{made['id']}", "pinned"]
    ben = make_account("ben")
    with new_client(ben) as ben_client:
        theirs = _list(ben_client, "Bens")
        assert ben_client.get("/api/home").json()["layout"] == ["pinned", "changed", "recent"]
    for wrong in (["everything"], [f"list:{theirs['id']}"], ["list:x"]):
        assert client.put("/api/home/layout", json={"sections": wrong}).status_code == 422, wrong
    assert client.put("/api/home/layout", json={"sections": []}).json()["sections"] == []


def test_ec2_a_list_gone_leaves_its_section_out_and_back_with_it(client, account):
    """MARK-21 EC-2: a list of the home page in the trash is left out without an error; restored, it is back."""
    made = _list(client)
    client.put("/api/home/layout", json={"sections": [f"list:{made['id']}", "recent"]})
    assert client.delete(f"/api/lists/{made['id']}").status_code in (200, 204)
    page = _home(client)
    assert [section["key"] for section in page["sections"]] == ["recent"]
    assert page["layout"] == [f"list:{made['id']}", "recent"]
    assert client.post(f"/api/lists/trash/{made['id']}/restore").status_code == 200
    assert [section["key"] for section in _home(client)["sections"]] == [f"list:{made['id']}", "recent"]


def test_ec2_the_layout_saved_again_while_the_list_is_gone_keeps_it(client, account):
    """MARK-21 EC-2, AC-9: "Startseite anpassen" saved while a kept list is in the trash keeps its section, which comes
    back with the list; a list never kept and not seen is still refused."""
    made = _list(client)
    other = _list(client, "Andere")
    client.put("/api/home/layout", json={"sections": [f"list:{made['id']}", "recent"]})
    assert client.delete(f"/api/lists/{made['id']}").status_code in (200, 204)
    assert client.delete(f"/api/lists/{other['id']}").status_code in (200, 204)
    saved = client.put("/api/home/layout", json={"sections": ["recent", f"list:{made['id']}"]})
    assert saved.status_code == 200, saved.text
    refused = client.put("/api/home/layout", json={"sections": ["recent", f"list:{other['id']}"]})
    assert refused.status_code == 422
    assert client.post(f"/api/lists/trash/{made['id']}/restore").status_code == 200
    assert [section["key"] for section in _home(client)["sections"]] == ["recent", f"list:{made['id']}"]


def test_ec7_pins_and_layout_go_with_the_account_the_entries_stay(client, account):
    """MARK-21 EC-7: the account gone for good takes its pins and its home page; the entries of the list stay."""
    owner_list = _list(client, "Gemeinsam")
    entry = _save(client, "https://example.com/a", owner_list["id"])
    zoe = make_account("zoe")
    _share(owner_list["id"], zoe.id, "edit")
    with new_client(zoe) as zoe_client:
        zoe_client.put(f"/api/entries/{entry}/pin")
        zoe_client.put("/api/home/layout", json={"sections": ["recent"]})
    assert client.request("DELETE", f"/api/accounts/{zoe.id}", json={"current_password": PASSWORD}).status_code == 204
    with SessionLocal() as db:
        db.get(Account, zoe.id).deleted_at = utcnow() - timedelta(days=31)
        db.commit()
        from app.services import accounts

        assert accounts.purge_deleted(db) == 1
        assert db.query(EntryPin).filter(EntryPin.account_id == zoe.id).count() == 0
        assert db.get(HomeLayout, zoe.id) is None
        assert db.get(Entry, entry) is not None


def test_ec8_a_backup_holds_pins_and_layout(client, account, tmp_path):
    """MARK-21 EC-8: the database in a backup carries the pins and the home page as they were."""
    entry = _save(client, "https://example.com/a")
    client.put(f"/api/entries/{entry}/pin")
    client.put("/api/home/layout", json={"sections": ["recent", "pinned"]})
    made = backups.create(kind=backups.MANUAL)
    with zipfile.ZipFile(backups.folder() / made.name) as archive:
        (tmp_path / "db.sqlite").write_bytes(archive.read(backup_hooks.DATABASE_ENTRY))
    with sqlite3.connect(tmp_path / "db.sqlite") as copy:
        assert copy.execute("SELECT entry_id FROM entry_pins").fetchall() == [(entry,)]
        assert copy.execute("SELECT sections FROM home_layouts").fetchone()[0] == '["recent", "pinned"]'
