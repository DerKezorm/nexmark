"""MARK-7 Änderungen ansehen: "Neu geändert" per person, seen and "Alles als gesehen markieren", "Letzte Änderungen"
with days in the person's zone, filters and pages, the history with versions and sentences, the comparison of two
versions (page, area, the area's border, files, versions no longer kept), the trash and a share taken back. The pages
come from the stand-in transport and browser of ``test_mark4``; the clock moves instead of waiting."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import clock
from app.db import SessionLocal
from app.db import engine as db_engine
from app.models_archive import Version
from app.models_changes import UnseenEvent
from app.models_entries import Entry, EntryWatcher
from app.models_lists import ListShare
from app.models_watch import WatchEvent
from app.services import alive, changes, watchers

from .conftest import make_account, new_client
from .test_mark3 import _share
from .test_mark4 import Engine, Site, _list, _save, make_site
from .test_mark5 import BASE, HOST, _change, _events, _later, _page, _round, _watched, make_engine


@pytest.fixture
def site() -> Site:
    return make_site()


@pytest.fixture
def engine() -> Engine:
    return make_engine()


def _recent(client, **params) -> dict:
    answer = client.get("/api/changes", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _history(client, entry_id: int, **params) -> dict:
    answer = client.get(f"/api/entries/{entry_id}/history", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _row(client, entry: dict) -> dict:
    return client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]


def _unseen(client, list_id: int) -> int:
    found = client.get("/api/lists").json()
    for row in found["own"] + found["shared"]:
        if row["id"] == list_id:
            return row["unseen"]
    raise AssertionError(f"list {list_id} not seen")


def _dead(entry_id: int, reason: str = "http_404") -> None:
    """The dead check (MARK-6) says the page is gone, as its duty would."""
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        alive._event(db, entry, "dead", {"key": "dead", "values": {"reason": reason, "since": clock.now().isoformat()}},
                     clock.now())
        db.commit()


def _versions(entry_id: int) -> list[Version]:
    with SessionLocal() as db:
        found = list(db.scalars(select(Version).where(Version.entry_id == entry_id).order_by(Version.id)))
        for version in found:
            db.expunge(version)
        return found


def _at(moment: datetime) -> None:
    clock.shift(moment - clock.now())


# --- Per person, seen (AC-1, AC-6, AC-7, AC-11, EC-10) ------------------------------------------------------------------


def test_ac1_ac7_ec10_new_change_is_per_person_and_opening_sees_it(client, account, site, engine):
    """MARK-7 AC-1, AC-7, EC-10: a price falls: "Neu geändert" for the owner and for Anna who shares the list; the
    owner opens the entry: the page still shows it this once, then it is gone for him, Anna still sees it new."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    anna = make_account("anna")
    _share(entry["list"]["id"], anna.id, "read")
    _change(client, site, entry["id"], "Preis: 1.090 €")
    assert _row(client, entry)["changed"] is True and _unseen(client, entry["list"]["id"]) == 1
    with new_client(anna) as other:
        assert _row(other, entry)["changed"] is True
    opened = client.get(f"/api/entries/{entry['id']}", params={"opened": True}).json()
    assert opened["changed"] is True
    assert client.get(f"/api/entries/{entry['id']}").json()["changed"] is False
    assert _row(client, entry)["changed"] is False and _unseen(client, entry["list"]["id"]) == 0
    # Opened twice, in two windows: no harm (EC-10).
    assert client.get(f"/api/entries/{entry['id']}", params={"opened": True}).status_code == 200
    with new_client(anna) as other:
        assert _row(other, entry)["changed"] is True and _unseen(other, entry["list"]["id"]) == 1
        item = _recent(other)["items"][0]
        assert item["new"] is True and item["owner"]["name"] == "Tester"


def test_ac11_the_filter_changed_counts_only_unseen_changes_of_the_person(client, account, site, engine):
    """MARK-7 AC-11: "Geändert" shows the entries with a change the person has not seen; a dead page alone does not
    make an entry "Neu geändert" (it counts in "Letzte Änderungen")."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    site.add("https://other.example.com/", _page("Anderes"))
    other = _save(client, "https://other.example.com/", entry["list"]["id"])
    _change(client, site, entry["id"], "Preis: 1.090 €")
    _dead(other["id"])
    found = client.get("/api/entries", params={"list_id": entry["list"]["id"], "filter": "changed"}).json()
    assert [item["id"] for item in found["items"]] == [entry["id"]] and found["counts"]["changed"] == 1
    assert _unseen(client, entry["list"]["id"]) == 2, _recent(client)["items"]
    client.get(f"/api/entries/{entry['id']}", params={"opened": True})
    found = client.get("/api/entries", params={"list_id": entry["list"]["id"], "filter": "changed"}).json()
    assert found["items"] == [] and found["counts"]["changed"] == 0


def test_ac6_ec10_mark_all_seen_for_every_list_or_one_twice_is_once(client, account, site, engine):
    """MARK-7 AC-6, EC-10: "Alles als gesehen markieren" with the filter "Liste" sees that list only; without, all;
    twice does no harm; for the person only."""
    one = _watched(client, site, "Preis: 100 €", kind="price")
    two = _watched(client, site, "Preis: 200 €", url="https://two.example.com/", kind="price")
    anna = make_account("anna")
    _share(one["list"]["id"], anna.id, "read")
    site.add("https://two.example.com/", _page("Preis: 190 €"))
    _change(client, site, one["id"], "Preis: 90 €")
    assert _recent(client)["new_total"] == 2
    assert client.post("/api/changes/seen", json={"list_id": one["list"]["id"]}).status_code == 204
    assert _unseen(client, one["list"]["id"]) == 0 and _unseen(client, two["list"]["id"]) == 1
    for _ in range(2):
        assert client.post("/api/changes/seen", json={}).status_code == 204
    assert _recent(client)["new_total"] == 0 and _recent(client, only_new=True)["items"] == []
    with new_client(anna) as other:
        assert _recent(other)["new_total"] == 1
        stranger = client.post("/api/changes/seen", json={"list_id": 99999})
        assert stranger.status_code == 404


# --- "Letzte Änderungen" (AC-2, AC-8, AC-10, AC-13, EC-5, EC-7, EC-16) -------------------------------------------------


def test_ec5_without_changes_the_page_is_empty(client, account):
    """MARK-7 EC-5: nothing changed yet: no items, no number."""
    found = _recent(client)
    assert found["items"] == [] and found["new_total"] == 0 and found["next"] is None


def test_ac2_ac10_ac13_ac8_newest_first_with_filters_lists_and_others(client, account, site, engine):
    """MARK-7 AC-2, AC-10, AC-13, AC-8: changes of all lists newest first with title, list, sentence and kind of
    watcher; filters kind, list and only new; a list shared with me names its owner; a dead page counts in the
    sidebar numbers."""
    price = _watched(client, site, "Preis: 1.240 €", kind="price")
    words = _watched(client, site, "Juli: belegt", url="https://w.example.com/", kind="word_appears",
                     words=["buchbar"])
    site.add("https://w.example.com/", _page("Juli: buchbar"))
    _change(client, site, price["id"], "Preis: 1.090 €")
    _dead(price["id"])
    found = _recent(client)
    assert found["items"][0]["topic"] == "dead"
    assert sorted(item["topic"] for item in found["items"][1:]) == ["price", "word"]
    first = next(item for item in found["items"] if item["topic"] == "price")
    assert first["title"] and first["list"]["name"] == price["list"]["name"] and first["watch_kind"] == "price"
    assert first["sentence"]["key"] == "price_down" and first["new"] is True and first["host"] == "shop.example.com"
    assert first["version_before"] and first["version_after"]
    assert [item["topic"] for item in _recent(client, topic="price")["items"]] == ["price"]
    assert [item["entry_id"] for item in _recent(client, list_id=words["list"]["id"])["items"]] == [words["id"]]
    assert client.get("/api/changes", params={"topic": "nope"}).status_code == 422
    assert _unseen(client, price["list"]["id"]) == 2
    # Bens list shared with me: its owner in the row, the names of the others under the list.
    ben = make_account("ben")
    with new_client(ben) as other:
        shared = _watched(other, site, "Preis: 50 €", url="https://ben.example.com/", kind="price")
        _share(shared["list"]["id"], account.id, "read")
        _change(other, site, shared["id"], "Preis: 40 €", url="https://ben.example.com/")
    item = _recent(client)["items"][0]
    assert item["owner"]["name"] == "Ben" and item["new"] is True
    assert _recent(client, list_id=shared["list"]["id"])["others"]["names"] == ["Ben"]


def test_ec7_ten_thousand_changes_come_a_page_at_a_time_and_quickly(client, account, site, engine):
    """MARK-7 EC-7: 10,000 changes: pages of 100 in under a second each, the numbers too."""
    entry = _watched(client, site, "Preis: 1.000 €", kind="price")
    with SessionLocal() as db:
        start = clock.now() - timedelta(days=30)
        events = [WatchEvent(entry_id=entry["id"], kind="change", topic="price", created_at=start
                             + timedelta(minutes=index), sentence={"key": "price_down", "values": {}})
                  for index in range(10_000)]
        db.add_all(events)
        db.flush()
        db.add_all([UnseenEvent(account_id=account.id, event_id=event.id, entry_id=entry["id"]) for event in events])
        db.commit()
    began = time.monotonic()
    page = _recent(client)
    assert len(page["items"]) == 100 and page["new_total"] == 10_000
    second = _recent(client, before=page["next"])
    assert second["items"][0]["created_at"] < page["items"][-1]["created_at"]
    assert _unseen(client, entry["list"]["id"]) == 10_000
    assert time.monotonic() - began < 3
    assert len(_history(client, entry["id"])["items"]) <= 100


def test_ec16_days_are_the_persons_also_across_midnight_and_summer_time(client, account, site, engine):
    """MARK-7 EC-16: a change at 23:59 in Berlin is that day in Berlin and in New York (17:59); one at 05:30 in Berlin
    the next day there and the day before in New York; the change of summer time does not shift the day; a zone that
    does not exist: 422."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price", every="15m")
    tomorrow = (clock.now() + timedelta(days=1)).date()
    _at(datetime(tomorrow.year, tomorrow.month, tomorrow.day, 22, 59, tzinfo=UTC))  # 23:59 in Berlin
    _change(client, site, entry["id"], "Preis: 1.090 €", hours=0)
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    found = _recent(client)
    assert found["items"][0]["day"] == tomorrow.isoformat() and found["zone"] == "Europe/Berlin"
    assert client.put("/api/me/zone", json={"zone": "America/New_York"}).status_code == 204
    assert _recent(client)["items"][0]["day"] == tomorrow.isoformat()
    _later(5.5)  # 05:29 in Berlin, 23:29 in New York
    _change(client, site, entry["id"], "Preis: 990 €", hours=0.02)
    after = (tomorrow + timedelta(days=1)).isoformat()
    assert [item["day"] for item in _recent(client)["items"]] == [tomorrow.isoformat()] * 2
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    found = _recent(client)
    assert [item["day"] for item in found["items"]] == [after, tomorrow.isoformat()] and found["today"] == after
    berlin = changes.zone_of(None).__class__("Europe/Berlin")
    assert changes.local_day(datetime(2027, 3, 27, 22, 59, tzinfo=UTC), berlin) == "2027-03-27"
    assert changes.local_day(datetime(2027, 3, 27, 23, 1, tzinfo=UTC), berlin) == "2027-03-28"
    assert changes.local_day(datetime(2027, 3, 28, 21, 59, tzinfo=UTC), berlin) == "2027-03-28"  # 23:59 summer time
    assert changes.local_day(datetime(2027, 3, 28, 22, 1, tzinfo=UTC), berlin) == "2027-03-29"
    bad = client.put("/api/me/zone", json={"zone": "Mars/Olympus"})
    assert bad.status_code == 422


# --- The history (AC-3, AC-12, AC-14, EC-1, EC-11) ---------------------------------------------------------------------


def test_ac3_ac12_versions_with_one_line_per_watcher_and_the_area_chosen(client, account, site, engine):
    """MARK-7 AC-3, AC-12: the versions newest first, each with the sentences of its watchers (two watchers that
    fired at the same check: two lines in one version), the area chosen as its own line, opening at one change sees
    that one."""
    site.add(HOST, _page("Preis: 1.240 €", "Juli: belegt"))
    entry = _save(client, HOST, _list(client)["id"], watchers=[{"kind": "price"}, {"kind": "any"}])
    _round()
    _change(client, site, entry["id"], "Preis: 1.090 €", "Juli: buchbar")
    found = _history(client, entry["id"])
    versions = [item for item in found["items"] if item["item"] == "version"]
    assert [version["reason"] for version in versions] == ["change", "first"]
    assert sorted(event["topic"] for event in versions[0]["events"]) == ["any", "price"]
    assert all(event["new"] for event in versions[0]["events"]) and found["total"] == 2
    assert found["first_version"] == versions[1]["id"]
    # "Bereich gewählt" stands in the history and counts as no change.
    row = found["watchers"][0]
    engine.areas_found = {"#preis": "1.090 €"}
    assert client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}",
                        json={"area": {"selector": "#preis", "name": "Preisbox"}}).status_code == 200
    found = _history(client, entry["id"])
    assert found["area_changes"][0]["area"] == "Preisbox"
    assert found["items"][0]["item"] == "event" and found["items"][0]["kind"] == "area_set"
    assert _recent(client)["new_total"] == 2
    # Opened at one change: that one is seen, the answer still marks it.
    event = versions[0]["events"][0]["id"]
    assert _history(client, entry["id"], event=event)["items"][1]["events"][0]["new"] is True
    assert _recent(client)["new_total"] == 1


def test_ec11_ac14_a_dead_page_keeps_its_history_and_pages_of_versions(client, account, site, engine):
    """MARK-7 EC-11, AC-14: the page is gone: the history shows the versions and the dead line; more than a page of
    versions comes with "next"."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    _dead(entry["id"])
    found = _history(client, entry["id"])
    assert [item["kind"] if item["item"] == "event" else "version" for item in found["items"]] == ["dead", "version"]
    for _ in range(3):
        client.post(f"/api/entries/{entry['id']}/archive")
        _later(1)
        _round()
    page = _history(client, entry["id"], limit=2)
    assert len([item for item in page["items"] if item["item"] == "version"]) == 2 and page["next"]
    rest = _history(client, entry["id"], limit=2, before=page["next"])
    assert {item["id"] for item in rest["items"] if item["item"] == "version"}.isdisjoint(
        {item["id"] for item in page["items"] if item["item"] == "version"})


def test_ec1_ac3_a_stranger_sees_no_history(client, account, site, engine):
    """MARK-7 AC-3: the history and the comparison need the list."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    stranger = make_account("eve")
    with new_client(stranger) as other:
        assert other.get(f"/api/entries/{entry['id']}/history").status_code == 404
        assert other.get(f"/api/entries/{entry['id']}/compare", params={"a": 1, "b": 2}).status_code == 404
        assert _recent(other)["items"] == []


# --- Comparing (AC-4, AC-9, EC-2, EC-3, EC-9, EC-12, EC-14) ------------------------------------------------------------


def test_ac4_ec9_lines_removed_and_new_with_what_stayed_folded(client, account, site, engine):
    """MARK-7 AC-4, EC-9: removed lines ``del``, new lines ``add``, three lines around each change, the rest folded
    with its lines; the text of the page always as text."""
    many = [f"Absatz {index} über das Haus am See." for index in range(20)]
    entry = _watched(client, site, *many, kind="any")
    _change(client, site, entry["id"], *many[:10], "Neuer Absatz mit Sauna.", *many[11:])
    first, second = _versions(entry["id"])
    found = client.get(f"/api/entries/{entry['id']}/compare", params={"a": second.id, "b": first.id,
                                                                    "scope": "page"}).json()
    assert found["before"]["id"] == first.id and found["file"] is False
    kinds = [row["t"] for row in found["rows"]]
    assert kinds.count("del") == 1 and kinds.count("add") == 1 and kinds.count("skip") == 2
    removed = next(row for row in found["rows"] if row["t"] == "del")
    assert removed["x"] == many[10]
    assert sum(len(row["lines"]) for row in found["rows"] if row["t"] == "skip") + kinds.count("same") \
        == found["lines"] - 2


def test_ec2_a_huge_change_comes_whole_and_quickly():
    """MARK-7 EC-2: thousands of changed lines: every one is there (the page shows 200 and "Alles zeigen")."""
    old = "\n".join(f"Zeile {index}" for index in range(3000))
    new = "\n".join(f"Zeile {index} neu" for index in range(3000))
    began = time.monotonic()
    found = changes.diff(old, new)
    assert found["changed"] == 6000 and time.monotonic() - began < 3
    assert changes.diff("a\nb", "a\nb")["same"] is True


def test_ac9_ec3_area_or_page_and_the_border_where_the_area_was_chosen(client, account, site, engine):
    """MARK-7 AC-9, EC-3: with an area, "Nur Bereich" compares its text and "Ganze Seite" the page; across the moment
    the area was chosen both stand apart: the whole page before, the area after, with the moment it was set."""
    entry = _watched(client, site, *BASE, kind="any")
    row = _history(client, entry["id"])["watchers"][0]
    _later(1)
    engine.areas_found = {"#preis": "1.240 €"}
    client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}",
                 json={"area": {"selector": "#preis", "name": "Preisbox"}})
    _round()
    engine.areas_found = {"#preis": "1.090 €"}
    _change(client, site, entry["id"], *BASE[:3], "Stand: neu")
    engine.areas_found = {"#preis": "990 €"}
    engine.text = "Text aus dem Browser.\nStand: neuer"
    _change(client, site, entry["id"], *BASE[:3], "Stand: neuer")
    versions = _versions(entry["id"])
    assert len(versions) == 3 and versions[-1].areas == {"#preis": "990 €"}

    def compare(one: Version, two: Version, **params) -> dict:
        answer = client.get(f"/api/entries/{entry['id']}/compare", params={"a": one.id, "b": two.id, **params})
        assert answer.status_code == 200, answer.text
        return answer.json()

    area = compare(versions[1], versions[2], scope="area", area="#preis")
    assert area["scope"] == "area" and [(r["t"], r["x"]) for r in area["rows"]] == [("del", "1.090 €"),
                                                                                    ("add", "990 €")]
    page = compare(versions[1], versions[2], scope="page")
    assert page["scope"] == "page" and ("add", "Stand: neuer") in [(r["t"], r["x"]) for r in page["rows"]]
    split = compare(versions[0], versions[2], scope="area", area="#preis")
    assert split["split"]["area"] == "Preisbox" and split["split"]["set_at"] and split["split"]["from"] == ""
    assert split["split"]["after"] == ["990 €"] and split["rows"] == []
    assert split["split"]["before"] == changes._lines(versions[0].text)


def test_ec12_a_file_has_no_text_comparison(client, account, site, engine):
    """MARK-7 EC-12: a PDF changed: "Datei geändert", no lines."""
    site.add("https://shop.example.com/a.pdf", b"%PDF-1.4 eins", kind="application/pdf")
    made = _list(client)
    entry = _save(client, "https://shop.example.com/a.pdf", made["id"], watchers=[{"kind": "any"}])
    _round()
    site.add("https://shop.example.com/a.pdf", b"%PDF-1.4 zwei", kind="application/pdf")
    _later()
    _round()
    first, second = _versions(entry["id"])
    found = client.get(f"/api/entries/{entry['id']}/compare", params={"a": first.id, "b": second.id}).json()
    assert found["file"] is True and found["rows"] == [] and found["same"] is False


def test_ec14_a_version_no_longer_kept_cannot_be_compared(client, account, site, engine):
    """MARK-7 EC-14: the keeping deleted the version before: the comparison says so (404), the change in "Letzte
    Änderungen" has no version before any more."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    _change(client, site, entry["id"], "Preis: 1.090 €")
    first, second = _versions(entry["id"])
    with SessionLocal() as db:
        db.delete(db.get(Version, first.id))
        db.commit()
    gone = client.get(f"/api/entries/{entry['id']}/compare", params={"a": first.id, "b": second.id})
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "version_gone"
    assert _recent(client)["items"][0]["version_before"] is None


# --- Trash and shares (EC-15) ------------------------------------------------------------------------------------------


def test_ec15_trash_and_a_share_taken_back_hide_changes_and_bring_them_back(client, account, site, engine):
    """MARK-7 EC-15: an entry in the trash leaves "Letzte Änderungen" and the numbers, restored it is back; Anna
    loses the share: she sees nothing of it, shared again her unseen are there."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    anna = make_account("anna")
    _share(entry["list"]["id"], anna.id, "read")
    _change(client, site, entry["id"], "Preis: 1.090 €")
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    assert _recent(client)["items"] == [] and _recent(client)["new_total"] == 0
    assert client.post(f"/api/entries/{entry['id']}/restore").status_code == 200
    assert _recent(client)["new_total"] == 1
    with SessionLocal() as db:
        db.query(ListShare).filter_by(account_id=anna.id).delete()
        db.commit()
    with new_client(anna) as other:
        assert _recent(other)["items"] == [] and _recent(other)["new_total"] == 0
    _share(entry["list"]["id"], anna.id, "read")
    with new_client(anna) as other:
        assert _recent(other)["new_total"] == 1


# --- Events written before MARK-7 ------------------------------------------------------------------------------------


def test_older_events_get_their_topic_and_a_watcher_still_changed_stays_new(client, account, site, engine):
    """MARK-7 AC-1, AC-10 on update: events of before get their topic; the watcher's change nobody opened yet is new
    for everybody who has the list."""
    entry = _watched(client, site, "Preis: 1.240 €", kind="price")
    _change(client, site, entry["id"], "Preis: 1.090 €")
    with SessionLocal() as db:
        db.execute(text("UPDATE watch_events SET topic = ''"))
        db.execute(text("DELETE FROM unseen_events"))
        db.commit()
    with db_engine.begin() as connection:
        changes._topics_of_older_events(connection)
    assert [event.topic for event in _events(entry["id"])] == ["price"]
    assert _recent(client)["new_total"] == 1
    with SessionLocal() as db:
        assert db.scalar(select(EntryWatcher.state).where(EntryWatcher.entry_id == entry["id"])) == watchers.CHANGED
