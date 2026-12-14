"""MARK-11 Bewerten und Kommentieren: votes and comments on the entries of shared lists, their numbers, names, the
filter "Noch nicht bewertet", the history of comments and changes, mentions that notify over the person's ways and
beats, and what happens when the list is no longer shared, an account goes or an entry is copied."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models_notify import NotifyItem
from app.models_talk import EntryComment, EntryVote
from tests.conftest import PASSWORD, make_account, new_client
from tests.test_mark8 import Hook, _fire, _run, _setup, _to


@pytest.fixture
def ntfy():
    hook = Hook()
    yield hook
    hook.close()


def _list(client, name: str = "Ferien") -> int:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
    assert answer.status_code == 200, answer.text
    return answer.json()["id"]


def _save(client, list_id: int, url: str) -> int:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def _share(client, list_id: int, account_id: int, level: str = "edit") -> None:
    answer = client.put(f"/api/sharing/list/{list_id}/people/{account_id}", json={"level": level},
                        headers={"X-Nexmark-Share-Mail": "off"})
    assert answer.status_code == 200, answer.text


def _unshare(client, list_id: int, account_id: int) -> None:
    answer = client.delete(f"/api/sharing/list/{list_id}/people/{account_id}")
    assert answer.status_code in (200, 204), answer.text


def _vote(client, entry_id: int, value: int):
    return client.put(f"/api/entries/{entry_id}/vote", json={"value": value})


def _talk(client, entry_id: int) -> dict:
    answer = client.get(f"/api/entries/{entry_id}/talk")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _say(client, entry_id: int, text: str, key: str = ""):
    return client.post(f"/api/entries/{entry_id}/comments", json={"text": text, "key": key})


def _rows(client, list_id: int, **query) -> dict:
    answer = client.get("/api/entries", params={"list_id": list_id, **query})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _family(client):
    """A list of the owner (Tester), shared with Anna (read) and Ben (edit), with three entries."""
    anna, ben = make_account("anna"), make_account("ben")
    list_id = _list(client)
    _share(client, list_id, anna.id, "read")
    _share(client, list_id, ben.id, "edit")
    ids = [_save(client, list_id, f"https://example.com/haus-{n}") for n in range(3)]
    return list_id, ids, anna, ben


# --- Votes (AC-1, AC-2, AC-5, AC-6, AC-7, AC-10, EC-1, EC-7) -----------------------------------------------------------


def test_ac1_ac10_ec1_ec7_for_against_back_and_changed_one_vote_each_also_with_read(client, account):
    """MARK-11 AC-1, AC-10, EC-1, EC-7: Anna with "Lesen" votes for, the same again keeps one vote, against changes
    it, 0 takes it back; every person has at most one; a wrong value is refused."""
    _list_id, ids, anna, ben = _family(client)
    entry = ids[0]
    with new_client(anna) as other:
        shown = _vote(other, entry, 1).json()
        assert shown["up"] == 1 and shown["down"] == 0 and shown["mine"] == 1
        shown = _vote(other, entry, 1).json()  # a double click, two windows
        assert shown["up"] == 1 and shown["mine"] == 1
        shown = _vote(other, entry, -1).json()
        assert shown["up"] == 0 and shown["down"] == 1 and shown["mine"] == -1
        shown = _vote(other, entry, 0).json()
        assert shown["up"] == 0 and shown["down"] == 0 and shown["mine"] == 0
        assert _code(_vote(other, entry, 2)) == "invalid_input"
        _vote(other, entry, 1)
    with new_client(ben) as other:
        assert _vote(other, entry, 1).json()["up"] == 2
    shown = _vote(client, entry, -1).json()
    assert shown["up"] == 2 and shown["down"] == 1 and shown["mine"] == -1
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(EntryVote).where(EntryVote.entry_id == entry)) == 3


def test_ec7_two_windows_at_once_the_second_first_vote_changes_the_first(client, account, monkeypatch):
    """MARK-11 EC-7: the same person votes in two windows at once; the second window still read "no vote" when the
    first one's row arrived. It changes that row instead of failing: one vote, the second window's value."""
    _list_id, ids, anna, _ben = _family(client)
    entry = ids[0]
    from app.services import talk

    with new_client(anna) as other:
        assert _vote(other, entry, 1).status_code == 200
        real = talk.select

        def blind(*args, **kwargs):
            query = real(*args, **kwargs)
            # The second window's read of the own vote comes too early and finds nothing.
            if len(args) == 1 and args[0] is EntryVote:
                return query.where(EntryVote.id < 0)
            return query

        monkeypatch.setattr(talk, "select", blind)
        answer = _vote(other, entry, -1)
        monkeypatch.setattr(talk, "select", real)
        assert answer.status_code == 200, answer.text
        assert answer.json()["down"] == 1 and answer.json()["up"] == 0 and answer.json()["mine"] == -1
    with SessionLocal() as db:
        rows = db.scalars(select(EntryVote).where(EntryVote.entry_id == entry)).all()
        assert [(row.account_id, row.value) for row in rows] == [(anna.id, -1)]


def test_ac2_ac5_ac6_numbers_on_every_row_sorted_by_votes_and_names(client, account):
    """MARK-11 AC-2, AC-5, AC-6: every row carries for, against and the number of comments; "Meiste Stimmen" puts
    the most liked first; the entry names who voted how."""
    list_id, ids, anna, ben = _family(client)
    with new_client(anna) as other:
        _vote(other, ids[2], 1)
        _vote(other, ids[1], -1)
        assert _say(other, ids[2], "Nah am Strand").status_code == 201
    with new_client(ben) as other:
        _vote(other, ids[2], 1)
        _vote(other, ids[0], 1)
    rows = _rows(client, list_id, sort="votes")["items"]
    assert [row["id"] for row in rows] == [ids[2], ids[0], ids[1]]
    talk = {row["id"]: row["talk"] for row in rows}
    assert talk[ids[2]] == {"up": 2, "down": 0, "mine": 0, "comments": 1}
    assert talk[ids[1]]["down"] == 1
    summary = _talk(client, ids[2])["votes"]
    assert [person["name"] for person in summary["up_people"]] == ["Anna", "Ben"] and summary["down_people"] == []


def test_ac7_not_yet_voted_is_per_person_with_its_number(client, account):
    """MARK-11 AC-7: "Noch nicht bewertet" shows only the entries the person has not voted on, its number too."""
    list_id, ids, anna, _ben = _family(client)
    with new_client(anna) as other:
        _vote(other, ids[0], 1)
        _vote(other, ids[1], -1)
        found = _rows(other, list_id, filter="unvoted")
        assert [row["id"] for row in found["items"]] == [ids[2]] and found["counts"]["unvoted"] == 1
    found = _rows(client, list_id, filter="unvoted")
    assert found["counts"]["unvoted"] == 3


# --- Not shared (AC-11, EC-12, EC-13) -------------------------------------------------------------------------------


def test_ac11_ec13_an_unshared_list_has_no_votes_hidden_while_unshared_back_when_shared(client, account):
    """MARK-11 AC-11, EC-13: in a list nobody else has there are no votes, comments or filter; when the last person
    is taken off they are hidden but kept, and shared again they are back."""
    own = _list(client, "Nur ich")
    entry = _save(client, own, "https://example.com/allein")
    assert _code(_vote(client, entry, 1)) == "list_not_shared"
    assert _code(_say(client, entry, "Hallo")) == "list_not_shared"
    assert _talk(client, entry) == {"shared": False, "votes": None, "items": [], "owner": True}
    found = _rows(client, own, filter="unvoted")
    assert found["items"] == [] and found["counts"]["unvoted"] == 0
    assert all(row["talk"] is None for row in _rows(client, own)["items"])
    assert client.get(f"/api/lists/{own}").json()["shared"] is False

    clara = make_account("clara")
    _share(client, own, clara.id, "read")
    assert client.get(f"/api/lists/{own}").json()["shared"] is True
    with new_client(clara) as other:
        _vote(other, entry, 1)
        _say(other, entry, "Gefällt mir")
    second = _save(client, own, "https://example.com/zweite")
    _unshare(client, own, clara.id)
    assert all(row["talk"] is None and row["votes"] is None for row in _rows(client, own)["items"])
    # "Meiste Stimmen" does not give the hidden votes away: the order is the plain one.
    assert [row["id"] for row in _rows(client, own, sort="votes")["items"]] == [entry, second]
    assert _talk(client, entry)["shared"] is False
    _share(client, own, clara.id, "read")
    again = _talk(client, entry)
    assert again["votes"]["up"] == 1 and [item["text"] for item in again["items"]] == ["Gefällt mir"]


def test_ec12_who_leaves_or_is_taken_off_keeps_name_and_votes(client, account):
    """MARK-11 EC-12: Anna leaves, Ben is taken off: their votes keep counting and their comments keep their names."""
    list_id, ids, anna, ben = _family(client)
    with new_client(anna) as other:
        _vote(other, ids[0], 1)
        _say(other, ids[0], "Toll")
        assert other.delete(f"/api/sharing/list/{list_id}/people/{anna.id}").status_code in (200, 204)
    with new_client(ben) as other:
        _vote(other, ids[0], -1)
    _unshare(client, list_id, ben.id)
    clara = make_account("clara")
    _share(client, list_id, clara.id, "read")  # still shared, so the votes show
    talk = _talk(client, ids[0])
    assert talk["votes"]["up"] == 1 and talk["votes"]["down"] == 1
    assert talk["items"][0]["author"]["name"] == "Anna"


# --- Comments (AC-3, AC-4, AC-8, EC-2, EC-4, EC-8, EC-11) -------------------------------------------------------------


def test_ac3_ac4_ec1_ec4_write_trimmed_change_own_delete_own_and_owner_deletes_any(client, account):
    """MARK-11 AC-3, AC-4, EC-1, EC-4: a comment with name, picture and time, trimmed at both ends, umlauts, emoji and
    line breaks kept; empty or only spaces refused; the author changes and deletes its own; others' comments only
    the owner deletes, not "Bearbeiten"."""
    _list_id, ids, anna, ben = _family(client)
    entry = ids[0]
    with new_client(anna) as other:
        assert _code(_say(other, entry, "   \n ")) == "comment_empty"
        made = _say(other, entry, "  Zu weit vom Strand 🏖️\nÄrgerlich  ")
        assert made.status_code == 201
        comment = made.json()
        assert comment["text"] == "Zu weit vom Strand 🏖️\nÄrgerlich"
        assert comment["author"]["name"] == "Anna" and "avatar" in comment["author"]
        assert datetime.fromisoformat(comment["created_at"]).utcoffset() is not None  # EC-11: the page shows it local
        assert comment["mine"] and comment["may_edit"] and comment["may_delete"]
        changed = other.patch(f"/api/comments/{comment['id']}", json={"text": "Doch nah genug"}).json()
        assert changed["text"] == "Doch nah genug" and changed["edited_at"]
        own = _say(other, entry, "Weg damit").json()
        assert other.delete(f"/api/comments/{own['id']}").status_code == 204
    with new_client(ben) as other:
        shown = _talk(other, entry)["items"][0]
        assert not shown["mine"] and not shown["may_edit"] and not shown["may_delete"]
        assert _code(other.patch(f"/api/comments/{comment['id']}", json={"text": "x"})) == "comment_not_yours"
        assert _code(other.delete(f"/api/comments/{comment['id']}")) == "comment_not_yours"
    assert _talk(client, entry)["items"][0]["may_delete"] is True
    assert client.delete(f"/api/comments/{comment['id']}").status_code == 204
    assert _talk(client, entry)["items"] == []


def test_ec2_html_stays_text(client, account):
    """MARK-11 EC-2: HTML in a comment is kept as text, the page shows it so (and links only for http and https)."""
    _list_id, ids, _anna, _ben = _family(client)
    text = '<img src=x onerror=alert(1)> <a href="javascript:alert(1)">x</a>'
    assert _say(client, ids[0], text).json()["text"] == text


def test_ec11_two_time_zones_see_the_same_moment_each_in_their_own_zone(client, account):
    """MARK-11 EC-11: the time at a comment goes out as one moment with its offset, the same for a person in Berlin
    and one in New York; each browser shows it in its own zone ("heute 09:15" there, "heute 03:15" here)."""
    _list_id, ids, anna, _ben = _family(client)
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    said = _say(client, ids[0], "Zu weit vom Strand").json()
    with new_client(anna) as other:
        assert other.put("/api/me/zone", json={"zone": "America/New_York"}).status_code == 204
        seen_there = _talk(other, ids[0])["items"][0]["created_at"]
    seen_here = _talk(client, ids[0])["items"][0]["created_at"]
    here, there = datetime.fromisoformat(seen_here), datetime.fromisoformat(seen_there)
    # Never a wall clock without its zone: that would show Berlin's hour in New York.
    assert here.utcoffset() is not None and there.utcoffset() is not None
    assert here == there == datetime.fromisoformat(said["created_at"])


def test_ec8_the_same_send_twice_makes_one_comment(client, account):
    """MARK-11 EC-8: a double click on "Senden" (the same key) makes the comment once."""
    _list_id, ids, _anna, _ben = _family(client)
    first = _say(client, ids[0], "Einmal", key="k-1").json()
    second = _say(client, ids[0], "Einmal", key="k-1").json()
    assert first["id"] == second["id"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(EntryComment)) == 1


def test_ac8_comments_and_changes_in_one_history_by_time(client, account):
    """MARK-11 AC-8: comments and the watchers' changes in one history, oldest first; a change with its sentence."""
    _list_id, ids, anna, _ben = _family(client)
    _to(9)
    _say(client, ids[0], "Erst ich")
    _to(10)
    event = _fire(ids[0])
    _to(11)
    with new_client(anna) as other:
        _say(other, ids[0], "Dann Anna")
    items = _talk(client, ids[0])["items"]
    assert [item["type"] for item in items] == ["comment", "event", "comment"]
    assert items[1]["id"] == event and items[1]["sentence"]["key"] == "price_down"


# --- Mentions (AC-9, EC-6) ------------------------------------------------------------------------------------------


def _anna_on_ntfy(anna, hook: Hook, list_id: int, **beats) -> None:
    with new_client(anna) as other:
        _setup(other, hook)
        if beats:
            answer = other.put(f"/api/lists/{list_id}/notify", json={"beats": beats})
            assert answer.status_code == 200, answer.text


def test_ac9_a_mention_notifies_at_once_a_comment_without_mention_nobody(client, account, ntfy):
    """MARK-11 AC-9, EC-6: "@Anna" tells Anna at once over her ways (one kind "sofort" for the list); a later comment
    without a mention tells nobody, nor does "@Olga" (no access) or an unknown name; the people to mention are only
    those who see the list."""
    list_id, ids, anna, _ben = _family(client)
    make_account("olga")
    _anna_on_ntfy(anna, ntfy, list_id)
    _to(12)
    people = client.get(f"/api/entries/{ids[0]}/mentions").json()["people"]
    assert sorted(person["name"] for person in people) == ["Anna", "Ben"]
    assert _say(client, ids[0], "@Anna schau mal, ob das passt").status_code == 201
    assert _run() == 1
    body = ntfy.posts[0][1]
    assert body["title"] == "Tester hat dich bei „https://example.com/haus-0“ erwähnt"
    assert body["message"] == "@Anna schau mal, ob das passt · Ferien"
    _say(client, ids[0], "Noch ein Gedanke ohne Erwähnung")
    _say(client, ids[0], "@Olga und @Niemand")
    assert _run() == 0 and len(ntfy.posts) == 1


def test_ac9_the_beat_of_the_list_daily_off_and_quiet_hours(client, account, ntfy):
    """MARK-11 AC-9: with no kind "sofort" the mention goes with the daily notice; with everything "aus" nothing goes
    out; in the quiet hours it waits for their end."""
    # The entries come at the test's own time too: made at the real hour, they fell out of the day's window whenever
    # the run was late in the day.
    _to(12)
    list_id, ids, anna, _ben = _family(client)
    _anna_on_ntfy(anna, ntfy, list_id, price="daily", word="daily", dead="daily", any="daily")
    _say(client, ids[0], "@Anna für heute Abend")
    assert _run() == 0
    _to(18, 1)
    assert _run() == 1
    assert ntfy.posts[0][1]["message"].startswith("0 Änderungen · 0 tote Seiten · 3 neue Einträge · 1 Erwähnung")

    with new_client(anna) as other:
        other.put(f"/api/lists/{list_id}/notify", json={"beats": {"price": "off", "word": "off", "dead": "off",
                                                                  "any": "off"}})
    _to(12)
    _say(client, ids[1], "@Anna hörst du?")
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(NotifyItem).where(NotifyItem.comment_id.is_not(None))) == 1

    with new_client(anna) as other:
        other.put(f"/api/lists/{list_id}/notify", json={"beats": {"price": "now"}})
    _to(23)
    _say(client, ids[2], "@Anna spät noch")
    assert _run() == 0
    _to(7, 1)
    assert _run() == 1 and len(ntfy.posts) == 2


# --- Accounts, trash, copies (EC-3, EC-9, EC-10) ---------------------------------------------------------------------


def test_ec3_a_deleted_account_leaves_votes_that_count_and_comments_of_a_former_account(client, account, operator):
    """MARK-11 EC-3: the operator deletes Ben: his vote keeps counting, his comment stays without a name."""
    _list_id, ids, _anna, ben = _family(client)
    with new_client(ben) as other:
        _vote(other, ids[0], 1)
        _say(other, ids[0], "Von Ben")
    gone = client.request("DELETE", f"/api/accounts/{ben.id}", json={"current_password": PASSWORD})
    assert gone.status_code == 204, gone.text
    talk = _talk(client, ids[0])
    assert talk["votes"]["up"] == 1 and talk["votes"]["up_people"] == [None]
    assert talk["items"][0]["author"] is None and talk["items"][0]["text"] == "Von Ben"


def test_ec9_ec10_trash_keeps_votes_and_comments_a_copy_has_none(client, account):
    """MARK-11 EC-9, EC-10: an entry in the trash and back has its votes and comments; a copy into another list has
    neither."""
    _list_id, ids, anna, _ben = _family(client)
    with new_client(anna) as other:
        _vote(other, ids[0], 1)
        _say(other, ids[0], "Bleibt")
    assert client.delete(f"/api/entries/{ids[0]}").status_code == 204
    assert client.post(f"/api/entries/{ids[0]}/restore").status_code == 200
    talk = _talk(client, ids[0])
    assert talk["votes"]["up"] == 1 and len(talk["items"]) == 1
    other_list = _list(client, "Anderswo")
    clara = make_account("clara")
    _share(client, other_list, clara.id, "read")
    copy = client.post(f"/api/entries/{ids[0]}/copy", json={"list_id": other_list})
    assert copy.status_code == 201, copy.text
    assert copy.json()["talk"] == {"up": 0, "down": 0, "mine": 0, "comments": 0}
    assert copy.json()["votes"] is None


# --- The search (MARK-9) ---------------------------------------------------------------------------------------------


def test_the_search_finds_comments_of_shared_lists_only(client, account):
    """MARK-11 with MARK-9 AC-6, EC-13: "Größe" in a comment is found as a comment with its writer and number, also
    as "grosse"; not while the list is not shared."""
    list_id, ids, anna, ben = _family(client)
    with new_client(anna) as other:
        made = _say(other, ids[1], "Die Größe der Sauna passt").json()
    found = client.get("/api/search", params={"q": "grosse", "found_in": "comment"}).json()
    assert [item["entry"]["id"] for item in found["items"]] == [ids[1]]
    hit = found["items"][0]["hit"]
    assert hit["place"] == "comment" and hit["person"]["name"] == "Anna" and hit["ref"] == made["id"]
    _unshare(client, list_id, anna.id)
    _unshare(client, list_id, ben.id)
    assert client.get("/api/search", params={"q": "grosse", "found_in": "comment"}).json()["items"] == []
