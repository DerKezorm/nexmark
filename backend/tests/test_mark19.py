"""MARK-19 several entries at once: ``POST /api/entries/bulk`` (move, tags, trash, back, archive again) checks each
entry on its own and says what it skipped and why; ``GET /api/entries/ids`` and ``GET /api/search/ids`` give
"Alle auswählen" its entries."""

from __future__ import annotations

from sqlalchemy import select

from app.db import SessionLocal
from app.models_entries import Entry, EntryTag
from app.models_lists import ListShare
from app.models_rearchive import RearchiveItem
from app.services import entries as entries_service
from tests.conftest import make_account, new_client


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


def _list(client, name: str = "Reisen", **extra) -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane", **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int | None = None, **extra) -> int:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id, **extra})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def _bulk(client, **body):
    return client.post("/api/entries/bulk", json=body)


def _entry(entry_id: int) -> Entry:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        assert found is not None
        db.expunge(found)
        return found


def _tags(entry_id: int) -> list[str]:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        return entries_service.tag_names(found)


def test_ac4_moving_many_with_reasons_for_the_rest(client, account):
    """MARK-19 AC-4, AC-8, EC-1, EC-3: every entry the account may move goes, with the default of the new list for
    those that follow it; the same link in the target, an entry of a list of somebody else and one already there are
    skipped with their reason, the rest is moved."""
    source = _list(client, "Import")
    target = _list(client, "Reisen", watch_defaults=[{"kind": "any", "every": "1d"}])
    a = _save(client, "https://example.com/a", source["id"])
    b = _save(client, "https://example.com/b", source["id"])
    twin = _save(client, "https://example.com/b", target["id"])
    there = _save(client, "https://example.com/c", target["id"])
    other = make_account("ben")
    with new_client(other) as ben:
        foreign = _list(ben, "Bens")
        _share(foreign["id"], account.id, "edit")
        theirs = _save(ben, "https://example.com/d", foreign["id"])
    answer = _bulk(client, action="move", ids=[a, b, there, theirs, 999999], target=target["id"])
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["done"] == 1 and found["ids"] == [a]
    assert found["skipped"] == {"in_target": [b, there], "not_own": [theirs], "gone": [999999]}
    assert _entry(a).list_id == target["id"]
    assert _entry(b).list_id == source["id"] and _entry(twin).list_id == target["id"]
    # The moved entry followed the new list's default.
    with SessionLocal() as db:
        moved = db.get(Entry, a)
        assert [spec["kind"] for spec in entries_service._specs(db, moved)] == ["any"]


def test_ec3_two_selected_with_the_same_link_move_only_the_first(client, account):
    """MARK-19 EC-3: two selected entries with the same link (in two lists) move only the first."""
    one = _list(client, "Eins")
    two = _list(client, "Zwei")
    target = _list(client, "Ziel")
    first = _save(client, "https://example.com/same", one["id"])
    second = _save(client, "https://example.com/same", two["id"])
    found = _bulk(client, action="move", ids=[first, second], target=target["id"]).json()
    assert found["ids"] == [first] and found["skipped"] == {"in_target": [second]}


def test_ec1_read_only_entries_are_skipped_and_a_target_without_edit_is_refused(client, account):
    """MARK-19 EC-1, AC-10: "Lesen" skips each entry; a target the account may not edit refuses the whole action."""
    other = make_account("ben")
    with new_client(other) as ben:
        read = _list(ben, "Nur lesen")
        _share(read["id"], account.id, "read")
        theirs = _save(ben, "https://example.com/r", read["id"])
    mine = _save(client, "https://example.com/m")
    with SessionLocal() as db:
        # Its first version is not waiting any more: archiving again skips an entry that waits (MARK-36 EC-5).
        db.get(Entry, mine).archive_due_at = None
        db.commit()
    for action in ("tags", "archive", "trash"):
        found = _bulk(client, action=action, ids=[theirs, mine], tags=["x"]).json()
        assert found["skipped"] == {"read_only": [theirs]}, action
        assert found["ids"] == [mine], action
    refused = _bulk(client, action="move", ids=[mine], target=read["id"])
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "read_only"
    # A stranger sees nothing of the list: the entry is "gone" for him.
    stranger = make_account("cleo")
    with new_client(stranger) as cleo:
        assert _bulk(cleo, action="trash", ids=[mine]).json()["skipped"] == {"gone": [mine]}
    assert _entry(mine).deleted_at is not None


def test_ac5_tags_added_or_replaced_and_ec4_more_than_thirty_skips(client, account):
    """MARK-19 AC-5, EC-4: "Hinzufügen" adds to the tags each has (same tag in other case once), "Ersetzen" sets
    exactly these, empty takes all away; an entry that would get more than 30 stays as it is; a tag too long refuses
    before anything changes."""
    a = _save(client, "https://example.com/a", tags=["Juli"])
    b = _save(client, "https://example.com/b", tags=[f"t{n}" for n in range(30)])
    found = _bulk(client, action="tags", ids=[a, b], tags=["juli", "See"], mode="add").json()
    assert found["ids"] == [a] and found["skipped"] == {"too_many_tags": [b]}
    assert _tags(a) == ["Juli", "See"]
    assert len(_tags(b)) == 30
    # The search finds the new tag.
    assert client.get("/api/entries", params={"q": "See"}).json()["items"][0]["id"] == a
    _bulk(client, action="tags", ids=[a, b], tags=["Neu"], mode="replace")
    assert _tags(a) == ["Neu"] and _tags(b) == ["Neu"]
    _bulk(client, action="tags", ids=[a], tags=[], mode="replace")
    assert _tags(a) == []
    refused = _bulk(client, action="tags", ids=[b], tags=["x" * 300])
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "tag_too_long"
    assert _tags(b) == ["Neu"]


def test_ac6_trash_and_undo_and_ec9_a_link_back_in_the_list_stays_in_the_trash(client, account):
    """MARK-19 AC-6, EC-9, B402: the selection goes to the trash; "Rückgängig" brings exactly these back, except one
    whose link lies in the list again."""
    a = _save(client, "https://example.com/a")
    b = _save(client, "https://example.com/b")
    keep = _save(client, "https://example.com/keep")
    found = _bulk(client, action="trash", ids=[a, b]).json()
    assert found["done"] == 2
    assert {row["id"] for row in client.get("/api/entries/trash").json()} == {a, b}
    again = _save(client, "https://example.com/b")
    back = _bulk(client, action="restore", ids=found["ids"]).json()
    assert back["ids"] == [a] and back["skipped"] == {"duplicate": [b]}
    assert _entry(a).deleted_at is None and _entry(b).deleted_at is not None
    assert _entry(keep).deleted_at is None and _entry(again).deleted_at is None
    # A trashed entry is "gone" for any other action.
    assert _bulk(client, action="tags", ids=[b], tags=["x"]).json()["skipped"] == {"gone": [b]}


def test_ac7_archive_again_skips_the_home_network(client, account):
    """MARK-19 AC-7, MARK-36 AC-2: each entry waits for a new version in a job, an address of the home network stays
    as it is."""
    a = _save(client, "https://example.com/a")
    home = _save(client, "https://example.com/home")
    with SessionLocal() as db:
        db.get(Entry, home).archive_state = "local"
        db.get(Entry, a).archive_due_at = None
        db.commit()
    found = _bulk(client, action="archive", ids=[a, home]).json()
    assert found["ids"] == [a] and found["skipped"] == {"home_network": [home]}
    with SessionLocal() as db:
        waiting = db.scalars(select(RearchiveItem.entry_id).where(RearchiveItem.job_id == found["job"])).all()
    assert waiting == [a]


def test_ec5_the_same_key_twice_acts_once(client, account):
    """MARK-19 EC-5: a second request with the same key gives the first answer and changes nothing more."""
    a = _save(client, "https://example.com/a")
    first = _bulk(client, action="trash", ids=[a], key="k1").json()
    back = _bulk(client, action="restore", ids=[a]).json()
    assert back["ids"] == [a]
    second = _bulk(client, action="trash", ids=[a], key="k1").json()
    assert second == first
    assert _entry(a).deleted_at is None


def test_ac3_all_ids_of_a_view_with_filter_and_search_at_most_1000(client, account):
    """MARK-19 AC-3, B401: the ids of the same view as the page (list, search, tag), in its order; past the limit
    ``more``."""
    made = _list(client)
    ids = [_save(client, f"https://example.com/{n}", made["id"], tags=["See"] if n % 2 else []) for n in range(5)]
    answer = client.get("/api/entries/ids", params={"list_id": made["id"]}).json()
    assert answer == {"ids": list(reversed(ids)), "more": False}
    tagged = client.get("/api/entries/ids", params={"list_id": made["id"], "tag": "see"}).json()
    assert tagged["ids"] == [ids[3], ids[1]]
    found = client.get("/api/entries/ids", params={"q": "example.com/4"}).json()
    assert found["ids"] == [ids[4]]
    # The limit: more than 1,000 entries straight into the database.
    with SessionLocal() as db:
        for n in range(1001):
            db.add(Entry(list_id=made["id"], url=f"https://example.org/{n}", url_key=f"example.org/{n}",
                         host="example.org", added_by=account.id))
        db.commit()
    many = client.get("/api/entries/ids", params={"list_id": made["id"]}).json()
    assert len(many["ids"]) == 1000 and many["more"] is True
    refused = _bulk(client, action="trash", ids=list(range(1, 1002)))
    assert refused.status_code == 422


def test_ac3_all_ids_of_the_search(client, account):
    """MARK-19 AC-3: "Alle auswählen" in the search takes every hit of the same search."""
    a = _save(client, "https://example.com/a", title="Hotel am See")
    _save(client, "https://example.com/b", title="Bahnhof")
    c = _save(client, "https://example.com/c", note="ein Hotel")
    found = client.get("/api/search/ids", params={"q": "hotel"}).json()
    assert set(found["ids"]) == {a, c} and found["more"] is False
    assert client.get("/api/search/ids").json() == {"ids": [], "more": False}


def test_ec6_each_entry_wholly_or_not_at_all(client, account):
    """MARK-19 EC-6: an entry that cannot be changed leaves the others changed and itself untouched."""
    a = _save(client, "https://example.com/a", tags=["alt"])
    b = _save(client, "https://example.com/b", tags=[f"t{n}" for n in range(30)])
    _bulk(client, action="tags", ids=[a, b], tags=["neu"])
    with SessionLocal() as db:
        count = len(list(db.scalars(select(EntryTag).where(EntryTag.entry_id == b))))
    assert count == 30
    assert _tags(a) == ["alt", "neu"]
