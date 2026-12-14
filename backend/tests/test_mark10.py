"""MARK-10 Teilen mit Konten: sharing a list with accounts of the server over the module teilen (``/api/sharing``),
the rights of "Lesen" and "Bearbeiten", leaving, handing over when an account is deleted."""

from __future__ import annotations

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Account, utcnow
from app.models_lists import BookmarkList, ListShare
from app.vendor.nexpost.testing import catch_mail
from tests.conftest import PASSWORD, make_account, new_client


def _make(client, name: str = "Urlaub 2027") -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int) -> dict:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _share(client, list_id: int, account_id: int, level: str = "edit", **headers):
    return client.put(f"/api/sharing/list/{list_id}/people/{account_id}", json={"level": level}, headers=headers)


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _sees(client, list_id: int) -> bool:
    body = client.get("/api/lists").json()
    return any(row["id"] == list_id for row in body["own"] + body["shared"])


def _shares(list_id: int) -> list[tuple[int, str]]:
    with SessionLocal() as db:
        return [(row.account_id, row.level) for row in db.scalars(select(ListShare).where(ListShare.list_id == list_id))]


def _mailed(caught) -> list[str]:
    return [letter.to.lower() for letter in caught.letters if letter.kind == "share"]


def test_ac1_ac6_ec6_the_row_names_no_addresses_and_tapping_shares_at_once(client, account):
    """MARK-10 AC-1, AC-6, EC-6: the people of the server without oneself, blocked or deleted ones and without any
    address; tapping shares at once with the chosen level, the person sees the list under "Mit mir geteilt" with the
    owner's name; "Hat Zugriff" names since when and how many entries the person added."""
    clara = make_account("clara")
    blocked = make_account("blocked")
    gone = make_account("gone")
    with SessionLocal() as db:
        db.get(Account, blocked.id).blocked_at = utcnow()
        db.get(Account, gone.id).deleted_at = utcnow()
        db.commit()
    people = client.get("/api/sharing/people")
    assert people.status_code == 200
    assert [person["id"] for person in people.json()["people"]] == [clara.id]
    assert "@" not in people.text
    lst = _make(client)
    answer = _share(client, lst["id"], clara.id, "edit")
    assert answer.status_code == 200, answer.text
    assert "@" not in answer.text
    view = client.get(f"/api/sharing/list/{lst['id']}").json()
    assert view["owner"]["id"] == account.id
    assert [(row["person"]["id"], row["level"]) for row in view["people"]] == [(clara.id, "edit")]
    assert view["levels"] == ["read", "edit"]
    with new_client(clara) as other:
        shared = other.get("/api/lists").json()["shared"]
        assert [(row["id"], row["level"], row["owner"]["name"]) for row in shared] == [(lst["id"], "edit", "Tester")]
        _save(other, "https://example.com/a", lst["id"])
        _save(other, "https://example.com/b", lst["id"])
    _save(client, "https://example.com/c", lst["id"])
    extra = client.get(f"/api/lists/{lst['id']}/sharing-extra").json()["people"]
    assert [(row["id"], row["added"]) for row in extra] == [(clara.id, 2)]
    assert extra[0]["since"]
    # The level is changed per person under "Hat Zugriff".
    assert _share(client, lst["id"], clara.id, "read").status_code == 200
    assert _shares(lst["id"]) == [(clara.id, "read")]


def test_ec6_an_address_finds_only_when_whole_and_names_none(client, account):
    """MARK-10 EC-6: the search finds an address only when it matches whole, never oneself, and answers no address."""
    clara = make_account("clara")
    found = client.get("/api/sharing/people", params={"address": "CLARA@example.com"})
    assert found.status_code == 200 and [person["id"] for person in found.json()["people"]] == [clara.id]
    assert "@" not in found.text
    assert client.get("/api/sharing/people", params={"address": "clara@example"}).json()["people"] == []
    assert client.get("/api/sharing/people", params={"address": "tester@example.com"}).json()["people"] == []


def test_ec7_a_server_without_other_accounts_has_an_empty_row(client, account):
    """MARK-10 EC-7: nobody else on the server: the row is empty, the guest link stays possible."""
    lst = _make(client)
    assert client.get("/api/sharing/people").json()["people"] == []
    view = client.get(f"/api/sharing/list/{lst['id']}").json()
    assert view["people"] == [] and view["guest"]["offered"] is True


def test_ac6_the_mail_goes_with_the_tick_on_and_the_persons_switch_on(client, account):
    """MARK-10 AC-6: the module's mail goes to a new person only when "Neuen Personen eine Mail schicken" is on (the
    page sends ``X-Nexmark-Share-Mail: off`` otherwise) and the person's own switch is on; the share holds anyway."""
    clara, olga, ben = make_account("clara"), make_account("olga"), make_account("ben")
    lst = _make(client)
    with catch_mail() as caught:
        assert _share(client, lst["id"], clara.id).status_code == 200
        assert _share(client, lst["id"], olga.id, **{"X-Nexmark-Share-Mail": "off"}).status_code == 200
    assert _mailed(caught) == ["clara@example.com"]
    with new_client(ben) as other:
        switched = other.put("/api/notify", json={"shared": False})
        assert switched.status_code == 200 and switched.json()["shared"] is False
    with catch_mail() as caught:
        assert _share(client, lst["id"], ben.id).status_code == 200
    assert _mailed(caught) == []
    assert {row[0] for row in _shares(lst["id"])} == {clara.id, olga.id, ben.id}
    # Changing the level sends nothing.
    with catch_mail() as caught:
        _share(client, lst["id"], clara.id, "read")
    assert _mailed(caught) == []


def test_ec9_without_a_mail_server_the_share_holds(client, account):
    """MARK-10 EC-9: no mail server set up: the share counts, only no mail goes."""
    clara = make_account("clara")
    lst = _make(client)
    assert _share(client, lst["id"], clara.id).status_code == 200
    with new_client(clara) as other:
        assert _sees(other, lst["id"])


def test_ac2_read_sees_everything_and_changes_nothing(client, account):
    """MARK-10 AC-2: "Lesen" sees entries and their history but may not save, change, delete, move, set watchers or
    defaults, share, make the guest link, rename, design or delete the list."""
    clara = make_account("clara")
    lst = _make(client)
    own = _make(client, "Eigene")
    entry = _save(client, "https://example.com/a", lst["id"])
    _share(client, lst["id"], clara.id, "read")
    with new_client(clara) as other:
        mine = _make(other, "Meine")
        assert other.get(f"/api/entries/{entry['id']}").status_code == 200
        assert other.get(f"/api/entries/{entry['id']}/events").status_code == 200
        assert other.get(f"/api/entries/{entry['id']}/versions").status_code == 200
        assert other.post("/api/entries", json={"url": "https://example.com/x", "list_id": lst["id"]}).status_code == 403
        assert other.patch(f"/api/entries/{entry['id']}", json={"note": "x"}).status_code == 403
        assert other.delete(f"/api/entries/{entry['id']}").status_code == 403
        assert other.post(f"/api/entries/{entry['id']}/move", json={"list_id": mine["id"]}).status_code == 403
        assert other.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any"}).status_code == 403
        assert other.put(f"/api/lists/{lst['id']}/watch-defaults", json={"watch_defaults": []}).status_code == 403
        assert other.patch(f"/api/lists/{lst['id']}", json={"name": "Neu"}).status_code == 403
        assert other.patch(f"/api/lists/{lst['id']}", json={"color": "red"}).status_code == 403
        assert other.delete(f"/api/lists/{lst['id']}").status_code == 403
        assert _share(other, lst["id"], account.id, "read").status_code == 403
        assert other.put(f"/api/sharing/list/{lst['id']}/guest-link", json={"expires_on": None}).status_code == 403
        assert other.post(f"/api/entries/{entry['id']}/copy", json={"list_id": mine["id"]}).status_code == 201
        assert other.post(f"/api/entries/{entry['id']}/copy", json={"list_id": own["id"]}).status_code in (403, 404)


def test_ac3_edit_works_on_entries_and_defaults_but_not_the_list(client, account):
    """MARK-10 AC-3: "Bearbeiten" saves, changes, deletes, sets watchers and the list's defaults; moving out, sharing,
    the guest link, renaming, designing and deleting the list stay with the owner."""
    clara = make_account("clara")
    lst = _make(client)
    entry = _save(client, "https://example.com/a", lst["id"])
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        mine = _make(other, "Meine")
        assert other.post("/api/entries", json={"url": "https://example.com/x", "list_id": lst["id"]}).status_code == 201
        changed = other.patch(f"/api/entries/{entry['id']}", json={"title": "Hotel", "note": "Ruhig", "tags": ["see"]})
        assert changed.status_code == 200 and changed.json()["tags"] == ["see"]
        assert other.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any"}).status_code == 200
        assert other.put(f"/api/lists/{lst['id']}/watch-defaults",
                         json={"watch_defaults": [{"kind": "any", "every": "1d"}]}).status_code == 200
        assert other.post(f"/api/entries/{entry['id']}/move", json={"list_id": mine["id"]}).status_code == 403
        assert other.patch(f"/api/lists/{lst['id']}", json={"name": "Neu"}).status_code == 403
        assert other.delete(f"/api/lists/{lst['id']}").status_code == 403
        assert _share(other, lst["id"], make_account("olga").id, "read").status_code == 403
        assert other.put(f"/api/sharing/list/{lst['id']}/guest-link", json={"expires_on": None}).status_code == 403
        assert other.delete(f"/api/entries/{entry['id']}").status_code == 204


def test_ac4_ec1_who_added_an_entry_and_a_former_account(client, account, operator):
    """MARK-10 AC-4, EC-1: the entry says who added it and when; after the account is deleted the entry stays and
    names nobody (the page shows "ehemaliges Konto")."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        entry = _save(other, "https://example.com/a", lst["id"])
    shown = client.get(f"/api/entries/{entry['id']}").json()
    assert shown["added_by"]["id"] == clara.id and shown["added_by"]["name"] == "Clara"
    assert shown["created_at"]
    gone = client.request("DELETE", f"/api/accounts/{clara.id}", json={"current_password": PASSWORD})
    assert gone.status_code == 204, gone.text
    shown = client.get(f"/api/entries/{entry['id']}")
    assert shown.status_code == 200 and shown.json()["added_by"] is None


def test_ac5_ec4_taking_the_share_back_hides_the_list_and_keeps_the_entries(client, account):
    """MARK-10 AC-5, EC-4: "Entfernen" hides the list from the person at once (sidebar, the list, its entries, search);
    what the person added stays in the list."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        entry = _save(other, "https://example.com/hotel", lst["id"])
        assert client.delete(f"/api/sharing/list/{lst['id']}/people/{clara.id}").status_code in (200, 204)
        assert not _sees(other, lst["id"])
        assert other.get(f"/api/lists/{lst['id']}").status_code == 404
        assert other.get(f"/api/entries/{entry['id']}").status_code == 404
        assert other.get("/api/entries", params={"q": "hotel"}).json()["items"] == []
    assert client.get(f"/api/entries/{entry['id']}").json()["added_by"]["id"] == clara.id


def test_ac7_leaving_hides_the_list_keeps_everything_and_sends_no_mail(client, account):
    """MARK-10 AC-7: the person leaves; the list goes for it, the owner keeps everything and gets no mail; back only
    when the owner shares again."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        entry = _save(other, "https://example.com/a", lst["id"])
        view = other.get(f"/api/lists/{lst['id']}").json()
        assert view["level"] == "edit"
        with catch_mail() as caught:
            left = other.delete(f"/api/sharing/list/{lst['id']}/people/{clara.id}")
        assert left.status_code == 204
        assert caught.letters == []
        assert not _sees(other, lst["id"])
        assert client.get(f"/api/entries/{entry['id']}").status_code == 200
        _share(client, lst["id"], clara.id, "read")
        assert _sees(other, lst["id"])


def test_ac5_ac7_taken_off_or_left_the_list_is_gone_from_search_and_recent_changes(client, account):
    """MARK-10 AC-5, AC-7: after "Entfernen" and after "Liste verlassen" the list's entries no longer turn up in the
    person's search or "Letzte Änderungen"; before, they did."""
    from app import clock
    from app.models_watch import WatchEvent

    clara = make_account("clara")
    lst = _make(client)
    entry = client.post("/api/entries", json={"url": "https://example.com/s", "list_id": lst["id"],
                                              "title": "Seehotel Bodensee"}).json()
    with SessionLocal() as db:
        db.add(WatchEvent(entry_id=entry["id"], kind="change", topic="price", created_at=clock.now(),
                          sentence={"key": "price_down", "values": {}}))
        db.commit()

    def seen(other) -> tuple[list[int], list[int]]:
        found = other.get("/api/search", params={"q": "seehotel"}).json()["items"]
        recent = other.get("/api/changes").json()["items"]
        return ([item["entry"]["id"] for item in found],
                [item["entry_id"] for item in recent])

    with new_client(clara) as other:
        for leave in (False, True):
            _share(client, lst["id"], clara.id, "read")
            assert seen(other) == ([entry["id"]], [entry["id"]])
            gone = other if leave else client
            assert gone.delete(f"/api/sharing/list/{lst['id']}/people/{clara.id}").status_code in (200, 204)
            assert seen(other) == ([], [])


def test_ac9_a_shared_person_sees_neither_the_dialog_nor_who_has_access(client, account):
    """MARK-10 AC-9: the person sees "Von <Besitzer> · du: <Recht>" (owner and level of the list) but not the dialog
    and not "Hat Zugriff"."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "read")
    with new_client(clara) as other:
        view = other.get(f"/api/lists/{lst['id']}").json()
        assert view["owner"]["id"] == account.id and view["level"] == "read"
        assert view["shared_with"] == []
        assert other.get(f"/api/sharing/list/{lst['id']}").status_code == 403
        assert other.get(f"/api/lists/{lst['id']}/sharing-extra").status_code == 403


def test_the_inbox_is_no_list_to_share(client, account):
    """MARK-10 (B-decision): the inbox of an account is never shared, neither with a person nor by a guest link."""
    clara = make_account("clara")
    inbox = next(row for row in client.get("/api/lists").json()["own"] if row["inbox"])
    assert _share(client, inbox["id"], clara.id).status_code >= 400
    assert _shares(inbox["id"]) == []


def test_ec2_deleting_an_account_hands_lists_over_or_puts_them_in_the_trash(client, account, operator):
    """MARK-10 EC-2: the deletion asks per shared list who takes it over; that person becomes the owner, the other
    shares stay; without a choice the list goes into the trash and is gone for everybody; unshared lists go with the
    account."""
    olga, clara, ben = make_account("olga"), make_account("clara"), make_account("ben")
    with new_client(olga) as owner:
        handed = _make(owner, "Wünsche")
        trashed = _make(owner, "Urlaub")
        alone = _make(owner, "Privat")
        _share(owner, handed["id"], clara.id, "edit")
        _share(owner, handed["id"], ben.id, "read")
        _share(owner, trashed["id"], clara.id, "read")
        entry = _save(owner, "https://example.com/a", handed["id"])
    question = client.get(f"/api/sharing/accounts/{olga.id}/handover").json()
    assert sorted(thing["name"] for thing in question["things"]) == ["Urlaub", "Wünsche"]
    bad = client.request("DELETE", f"/api/accounts/{olga.id}",
                         json={"current_password": PASSWORD, "handover": {f"list:{handed['id']}": str(account.id)}})
    assert bad.status_code == 422 and _code(bad) == "share_handover_invalid"
    with SessionLocal() as db:
        assert db.get(Account, olga.id).deleted_at is None
    done = client.request("DELETE", f"/api/accounts/{olga.id}",
                          json={"current_password": PASSWORD,
                                "handover": {f"list:{handed['id']}": str(clara.id), f"list:{trashed['id']}": ""}})
    assert done.status_code == 204, done.text
    with SessionLocal() as db:
        assert db.get(BookmarkList, handed["id"]).owner_id == clara.id
        assert db.get(BookmarkList, trashed["id"]).deleted_at is not None
        assert db.get(BookmarkList, alone["id"]).deleted_at is None  # rests with the account until it goes for good
    assert _shares(handed["id"]) == [(ben.id, "read")]
    with new_client(clara) as other:
        own = [row["id"] for row in other.get("/api/lists").json()["own"]]
        assert handed["id"] in own and not _sees(other, trashed["id"])
        assert other.get(f"/api/entries/{entry['id']}").json()["added_by"] is None
    with new_client(ben) as other:
        assert _sees(other, handed["id"])


def test_ec3_from_a_shared_list_one_copies_only_the_owner_moves(client, account):
    """MARK-10 EC-3: a person without the list copies into an own list (an own entry); moving is the owner's; moved into
    an unshared list the entry is gone for the others."""
    clara = make_account("clara")
    lst = _make(client)
    private = _make(client, "Privat")
    entry = _save(client, "https://example.com/a", lst["id"])
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        mine = _make(other, "Meine")
        copied = other.post(f"/api/entries/{entry['id']}/copy", json={"list_id": mine["id"]})
        assert copied.status_code == 201 and copied.json()["id"] != entry["id"]
        assert other.post(f"/api/entries/{entry['id']}/move", json={"list_id": mine["id"]}).status_code == 403
        assert client.post(f"/api/entries/{entry['id']}/move", json={"list_id": private["id"]}).status_code == 200
        assert other.get(f"/api/entries/{entry['id']}").status_code == 404
        assert other.get(f"/api/entries/{copied.json()['id']}").status_code == 200


def test_ec5_down_to_read_counts_at_once_and_keeps_what_the_person_did(client, account):
    """MARK-10 EC-5: from "Bearbeiten" to "Lesen" counts at once; the person's entries and watchers stay."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "edit")
    with new_client(clara) as other:
        entry = _save(other, "https://example.com/a", lst["id"])
        assert other.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any"}).status_code == 200
        _share(client, lst["id"], clara.id, "read")
        assert other.patch(f"/api/entries/{entry['id']}", json={"note": "x"}).status_code == 403
        assert other.get(f"/api/entries/{entry['id']}/watchers").json()["watchers"]


def test_ec8_the_same_tap_twice_makes_one_share(client, account):
    """MARK-10 EC-8: a double click makes no second share; the state after is the real one."""
    clara = make_account("clara")
    lst = _make(client)
    assert _share(client, lst["id"], clara.id).status_code == 200
    assert _share(client, lst["id"], clara.id).status_code == 200
    assert _shares(lst["id"]) == [(clara.id, "edit")]
    assert client.delete(f"/api/sharing/list/{lst['id']}/people/{clara.id}").status_code in (200, 204)
    assert client.delete(f"/api/sharing/list/{lst['id']}/people/{clara.id}").status_code in (200, 204)


def test_ec11_the_trash_hides_the_list_and_brings_the_shares_back(client, account):
    """MARK-10 EC-11: the list in the trash is gone for everybody shared; only the owner sees the trash; back from it
    the shares are there again."""
    clara = make_account("clara")
    lst = _make(client)
    _share(client, lst["id"], clara.id, "edit")
    assert client.delete(f"/api/lists/{lst['id']}").status_code == 204
    with new_client(clara) as other:
        assert not _sees(other, lst["id"])
        assert other.get("/api/lists/trash").json() == []
        assert client.post(f"/api/lists/trash/{lst['id']}/restore").status_code == 200
        assert _sees(other, lst["id"])


def test_ec13_a_change_on_an_old_state_is_refused_and_shows_the_new(client, account):
    """MARK-10 EC-13: two people change the same note; the second, sent with the state it knew, gets 409 and nothing is
    lost."""
    clara = make_account("clara")
    lst = _make(client)
    entry = _save(client, "https://example.com/a", lst["id"])
    _share(client, lst["id"], clara.id, "edit")
    known = client.get(f"/api/entries/{entry['id']}").json()["updated_at"]
    with new_client(clara) as other:
        first = other.patch(f"/api/entries/{entry['id']}", json={"note": "von Clara", "seen": known})
        assert first.status_code == 200
    second = client.patch(f"/api/entries/{entry['id']}", json={"note": "von mir", "seen": known})
    assert second.status_code == 409 and _code(second) == "entry_changed"
    assert client.get(f"/api/entries/{entry['id']}").json()["note"] == "von Clara"


def test_ec14_a_blocked_owner_keeps_everything_and_the_others_work_on(client, account):
    """MARK-10 EC-14: the owner's account is blocked; lists and shares stay, the shared people work on."""
    olga, clara = make_account("olga"), make_account("clara")
    with new_client(olga) as owner:
        lst = _make(owner)
        _share(owner, lst["id"], clara.id, "edit")
    with SessionLocal() as db:
        db.get(Account, olga.id).blocked_at = utcnow()
        db.commit()
    with new_client(clara) as other:
        assert _sees(other, lst["id"])
        assert other.post("/api/entries", json={"url": "https://example.com/x", "list_id": lst["id"]}).status_code == 201


def test_ec15_edit_restores_an_entry_someone_else_deleted_read_does_not(client, account):
    """MARK-10 EC-15: a person with "Bearbeiten" brings back an entry someone else deleted; "Lesen" may not."""
    clara, ben = make_account("clara"), make_account("ben")
    lst = _make(client)
    entry = _save(client, "https://example.com/a", lst["id"])
    _share(client, lst["id"], clara.id, "edit")
    _share(client, lst["id"], ben.id, "read")
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    with new_client(ben) as reader:
        assert reader.post(f"/api/entries/{entry['id']}/restore").status_code in (403, 404)
    with new_client(clara) as other:
        assert other.post(f"/api/entries/{entry['id']}/restore").status_code == 200


def test_ac6_the_switch_for_the_mail_is_on_from_the_start(client, account):
    """MARK-10 AC-6: "Wenn jemand etwas mit dir teilt" (My account › Notifications) is on until switched off."""
    assert client.get("/api/notify").json()["shared"] is True
    assert client.put("/api/notify", json={"shared": False}).json()["shared"] is False
    assert client.get("/api/notify").json()["shared"] is False
