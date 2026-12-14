"""MARK-20 the page "Tags": the overview counts what the account sees, renaming, merging and deleting change only the
entries it may change, a change of case only where nobody else is touched, the search finds the new names."""

from __future__ import annotations

import time

from app.db import SessionLocal
from app.models_entries import Entry, EntryTag, Tag
from app.models_lists import ListShare
from app.services import entries as entries_service
from tests.conftest import make_account, new_client


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


def _list(client, name: str = "Reisen") -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int | None = None, tags: list[str] | None = None) -> int:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id, "tags": tags or []})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def _tags(entry_id: int) -> list[str]:
    with SessionLocal() as db:
        return entries_service.tag_names(db.get(Entry, entry_id))


def _overview(client) -> list[dict]:
    answer = client.get("/api/tags/overview")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_ac1_the_overview_counts_visible_entries_without_the_trash(client, account):
    """MARK-20 AC-1, AC-8: tags of own and shared lists with their number, by name, ``read_only`` for entries in lists
    the account only reads; trash and lists of strangers do not count."""
    _save(client, "https://example.com/a", tags=["Rezepte", "Ärger"])
    gone = _save(client, "https://example.com/b", tags=["Rezepte", "Alt"])
    client.delete(f"/api/entries/{gone}")
    other = make_account("ben")
    with new_client(other) as ben:
        read = _list(ben, "Bens")
        _share(read["id"], account.id, "read")
        _save(ben, "https://example.com/c", read["id"], tags=["rezepte"])
        hidden = _list(ben, "Geheim")
        _save(ben, "https://example.com/d", hidden["id"], tags=["Geheim"])
    assert _overview(client) == [
        {"name": "Ärger", "count": 1, "read_only": 0},
        {"name": "Rezepte", "count": 2, "read_only": 1},
    ]
    stranger = make_account("cleo")
    with new_client(stranger) as cleo:
        assert _overview(cleo) == []


def test_ac4_rename_changes_own_and_edit_entries_ac8_read_only_keeps_it_ac9_search(client, account):
    """MARK-20 AC-4, AC-8, AC-9: the new name on every entry the account may change (own and "Bearbeiten"), entries
    in read-only lists keep the old one, the search finds the new name."""
    mine = _save(client, "https://example.com/a", tags=["Rezept", "Juli"])
    other = make_account("ben")
    with new_client(other) as ben:
        edit = _list(ben, "Bearbeiten")
        _share(edit["id"], account.id, "edit")
        shared = _save(ben, "https://example.com/b", edit["id"], tags=["Rezept"])
        read = _list(ben, "Lesen")
        _share(read["id"], account.id, "read")
        kept = _save(ben, "https://example.com/c", read["id"], tags=["Rezept"])
    answer = client.post("/api/tags/rename", json={"from": "rezept", "to": "  Kochen  "})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"changed": 2, "kept": 1, "name": "Kochen"}
    assert _tags(mine) == ["Kochen", "Juli"] and _tags(shared) == ["Kochen"] and _tags(kept) == ["Rezept"]
    found = client.get("/api/entries", params={"tag": "kochen"}).json()["items"]
    assert {row["id"] for row in found} == {mine, shared}
    assert client.get("/api/entries", params={"q": "Kochen"}).json()["items"]
    assert {row["name"] for row in _overview(client)} == {"Kochen", "Juli", "Rezept"}


def test_ac5_a_name_that_exists_asks_first_and_merges_ec7_keeps_it_once(client, account):
    """MARK-20 AC-5, AC-6, EC-7: renaming onto a tag the account sees answers ``tag_exists``; with ``merge`` the
    entries carry the target, one with both keeps it once, and the old tag is gone."""
    a = _save(client, "https://example.com/a", tags=["Rezept"])
    both = _save(client, "https://example.com/b", tags=["Rezepte", "Rezept"])
    asked = client.post("/api/tags/rename", json={"from": "Rezept", "to": "rezepte"})
    assert asked.status_code == 409 and asked.json()["detail"]["name"] == "Rezepte"
    assert _tags(a) == ["Rezept"]
    merged = client.post("/api/tags/rename", json={"from": "Rezept", "to": "rezepte", "merge": True})
    assert merged.json() == {"changed": 2, "kept": 0, "name": "Rezepte"}
    assert _tags(a) == ["Rezepte"] and _tags(both) == ["Rezepte"]
    _save(client, "https://example.com/c", tags=["Kochen"])
    refused = client.post("/api/tags/rename", json={"from": "Kochen", "to": "Rezepte"})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "tag_exists" and refused.json()["detail"]["name"] == "Rezepte"
    done = client.post("/api/tags/rename", json={"from": "Kochen", "to": "Rezepte", "merge": True})
    assert done.json()["changed"] == 1
    assert [row["name"] for row in _overview(client)] == ["Rezepte"]
    with SessionLocal() as db:
        assert db.query(Tag).filter(Tag.name == "Kochen").count() == 0


def test_ac6_merge_with_another_tag(client, account):
    """MARK-20 AC-6: "Zusammenführen mit …" onto another tag; the same tag twice is refused."""
    a = _save(client, "https://example.com/a", tags=["Rezept", "Abend"])
    b = _save(client, "https://example.com/b", tags=["Kochen"])
    answer = client.post("/api/tags/merge", json={"from": "Rezept", "to": "Kochen"})
    assert answer.status_code == 200 and answer.json()["changed"] == 1
    assert _tags(a) == ["Kochen", "Abend"] and _tags(b) == ["Kochen"]
    assert client.post("/api/tags/merge", json={"from": "Kochen", "to": "kochen"}).status_code == 422
    assert client.post("/api/tags/merge", json={"from": "Kochen", "to": "Gibtsnicht"}).status_code == 404


def test_ac7_delete_takes_it_off_the_entries_they_stay(client, account):
    """MARK-20 AC-7, AC-8: the tag goes off every entry the account may change; the entries stay; read-only keep it."""
    a = _save(client, "https://example.com/a", tags=["Alt", "Neu"])
    other = make_account("ben")
    with new_client(other) as ben:
        read = _list(ben, "Lesen")
        _share(read["id"], account.id, "read")
        kept = _save(ben, "https://example.com/c", read["id"], tags=["Alt"])
    answer = client.post("/api/tags/delete", json={"name": "alt"})
    assert answer.json() == {"changed": 1, "kept": 1}
    assert _tags(a) == ["Neu"] and _tags(kept) == ["Alt"]
    assert client.get(f"/api/entries/{a}").status_code == 200


def test_ec1_empty_or_too_long_names_are_refused(client, account):
    """MARK-20 EC-1: empty, blank or more than 50 characters are refused; blanks at the ends go."""
    _save(client, "https://example.com/a", tags=["Alt"])
    for name, code in (("", "tag_empty"), ("   ", "tag_empty"), ("x" * 51, "tag_too_long")):
        answer = client.post("/api/tags/rename", json={"from": "Alt", "to": name})
        assert answer.status_code == 422 and answer.json()["detail"]["code"] == code, name
    assert client.post("/api/tags/rename", json={"from": "Gibtsnicht", "to": "Neu"}).status_code == 404


def test_ec2_a_change_of_case_only_where_nobody_else_is_touched(client, account):
    """MARK-20 EC-2: "reisen" → "Reisen" changes the one spelling while the tag hangs only on entries the account may
    change; on an entry it only reads (or one it never sees) the spelling stays."""
    a = _save(client, "https://example.com/a", tags=["reisen"])
    answer = client.post("/api/tags/rename", json={"from": "reisen", "to": "Reisen"})
    assert answer.status_code == 200 and answer.json()["name"] == "Reisen"
    assert _tags(a) == ["Reisen"]
    other = make_account("ben")
    with new_client(other) as ben:
        _save(ben, "https://example.com/b", tags=["Reisen"])
    refused = client.post("/api/tags/rename", json={"from": "Reisen", "to": "REISEN"})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "tag_elsewhere"
    assert _tags(a) == ["Reisen"]


def test_ec5_a_tag_nobody_touched_stays(client, account):
    """MARK-20 EC-5: changing one tag leaves every other tag of the entries as it was, in its place."""
    a = _save(client, "https://example.com/a", tags=["Eins", "Zwei", "Drei"])
    client.post("/api/tags/rename", json={"from": "Zwei", "to": "Second"})
    client.post("/api/tags/delete", json={"name": "Drei"})
    assert _tags(a) == ["Eins", "Second"]


def test_ec4_ten_thousand_entries_stay_quick(client, account):
    """MARK-20 EC-4: with 10,000 entries the overview and a rename answer in well under 3 s."""
    made = _list(client, "Viele")
    with SessionLocal() as db:
        tag = Tag(fold="viel", name="Viel")
        db.add(tag)
        db.flush()
        for n in range(10_000):
            entry = Entry(list_id=made["id"], url=f"https://example.org/{n}", url_key=f"example.org/{n}",
                          host="example.org", added_by=account.id)
            db.add(entry)
            db.flush()
            db.add(EntryTag(entry_id=entry.id, tag_id=tag.id, position=0))
        db.commit()
    start = time.monotonic()
    assert _overview(client) == [{"name": "Viel", "count": 10_000, "read_only": 0}]
    answer = client.post("/api/tags/rename", json={"from": "Viel", "to": "Mehr"})
    assert answer.json()["changed"] == 10_000
    assert time.monotonic() - start < 3
