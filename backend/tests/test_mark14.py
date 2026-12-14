"""MARK-14 Lesezeichen-Skript und Handy-Teilen: the door both use (``/api/quicksave``) and the share target in the
web app's manifest."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models_entries import Entry, EntryWatcher

from .conftest import make_account, new_client
from .test_mark3 import _list, _share

MANIFEST = Path(__file__).resolve().parents[2] / "frontend" / "public" / "manifest.webmanifest"


def _quick(client, url: str, list_id: int, **extra):
    return client.post("/api/quicksave", json={"url": url, "list_id": list_id, **extra})


def _count(url_part: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Entry).where(Entry.url.contains(url_part)))


def _inbox(client) -> int:
    return next(row["id"] for row in client.get("/api/lists").json()["own"] if row["inbox"])


def test_ac2_ac3_choices_offer_inbox_own_and_shared_lists_with_edit_never_read(client, account):
    """MARK-14 AC-2, AC-3: the lists to choose are the inbox, the own ones and the shared ones the account may edit;
    a list shared for reading is not among them; "Zuletzt benutzt" starts with the inbox."""
    own = _list(client, "Urlaub")
    with new_client(make_account("anna")) as anna:
        editable = _list(anna, "Geschenke")
        readable = _list(anna, "Rezepte")
    _share(editable["id"], account.id, "edit")
    _share(readable["id"], account.id, "read")
    answer = client.get("/api/quicksave")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    ids = [row["id"] for row in found["lists"]]
    assert ids[0] == _inbox(client)
    assert own["id"] in ids and editable["id"] in ids
    assert readable["id"] not in ids
    shared = next(row for row in found["lists"] if row["id"] == editable["id"])
    assert shared["owner"] == "Anna"
    assert found["recent"] == [_inbox(client)]


def test_ac3_save_with_title_and_note_remembers_the_list_as_recent(client, account):
    """MARK-14 AC-3: "Sichern" saves the link with the shared title and the note into the chosen list; that list comes
    first in "Zuletzt benutzt" afterwards."""
    trip = _list(client, "Urlaub")
    answer = _quick(client, "https://example.com/hotel", trip["id"], page_title="Hotel  Bergblick", note="Mit See",
                    key="k1")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["state"] == "saved"
    assert body["entry"]["list"]["id"] == trip["id"]
    assert body["entry"]["title"] == "Hotel Bergblick"
    assert body["entry"]["note"] == "Mit See"
    assert client.get("/api/quicksave").json()["recent"][0] == trip["id"]


def test_ac4_watchers_none_list_default_or_every_change(client, account):
    """MARK-14 AC-4, EC-10: without watchers the entry follows the list's default (none when the list has none);
    ``[]`` is "Keiner", one "any" watcher is "Jede Änderung"."""
    watched = _list(client, "Preise", watch_defaults=[{"kind": "price", "every": "6h", "price_when": "falls"}])
    plain = _list(client, "Lesen")

    def kinds(entry_id: int) -> list[str]:
        with SessionLocal() as db:
            return [row.spec["kind"] for row in db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry_id))]

    default = _quick(client, "https://example.com/a", watched["id"]).json()["entry"]
    assert kinds(default["id"]) == ["price"]
    none = _quick(client, "https://example.com/b", watched["id"], watchers=[]).json()["entry"]
    assert kinds(none["id"]) == []
    every = _quick(client, "https://example.com/c", watched["id"], watchers=[{"kind": "any", "every": "6h"}])
    assert kinds(every.json()["entry"]["id"]) == ["any"]
    without = _quick(client, "https://example.com/d", plain["id"]).json()["entry"]
    assert kinds(without["id"]) == []


def test_ac6_a_new_list_is_saved_into(client, account):
    """MARK-14 AC-6: a list made in the window ("+ Neue") is offered and saved into at once."""
    made = _list(client, "Neu am Handy")
    assert made["id"] in [row["id"] for row in client.get("/api/quicksave").json()["lists"]]
    answer = _quick(client, "https://example.com/new", made["id"])
    assert answer.json()["entry"]["list"]["id"] == made["id"]


def test_ec6_the_same_link_with_other_utm_parts_opens_the_entry_there(client, account):
    """MARK-14 EC-6: a link already in the chosen list (also with other ``utm_`` parts) gives that entry, nothing is
    made twice."""
    trip = _list(client, "Urlaub")
    first = _quick(client, "https://example.com/hotel?utm_source=a", trip["id"]).json()["entry"]
    again = _quick(client, "https://example.com/hotel?utm_source=b&utm_medium=c", trip["id"])
    assert again.status_code == 200
    assert again.json()["state"] == "already"
    assert again.json()["entry"]["id"] == first["id"]
    assert _count("example.com/hotel") == 1


def test_ec7_in_another_list_it_is_an_entry_of_its_own_and_names_the_other(client, account):
    """MARK-14 EC-7: the link in another list makes an entry of its own, and the answer names the other list."""
    trip = _list(client, "Urlaub")
    gifts = _list(client, "Geschenke")
    _quick(client, "https://example.com/hotel", trip["id"])
    second = _quick(client, "https://example.com/hotel", gifts["id"]).json()
    assert second["state"] == "saved"
    assert [row["list"]["id"] for row in second["entry"]["also_in"]] == [trip["id"]]
    assert _count("example.com/hotel") == 2


def test_ec8_twice_with_the_same_key_saves_once(client, account):
    """MARK-14 EC-8: "Sichern" twice (or once more after going back) with the same key makes at most one entry."""
    trip = _list(client, "Urlaub")
    one = _quick(client, "https://example.com/twice", trip["id"], key="same").json()
    two = _quick(client, "https://example.com/twice", trip["id"], key="same").json()
    assert one["entry"]["id"] == two["entry"]["id"]
    assert _count("example.com/twice") == 1


def test_ec4_no_web_address_makes_nothing(client, account):
    """MARK-14 EC-4: a text without a link reaches the server as no web address: 422, nothing made."""
    trip = _list(client, "Urlaub")
    answer = _quick(client, "Schau mal, ganz toll", trip["id"])
    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "not_web_address"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entry)) == 0


def test_ac2_a_list_shared_for_reading_is_refused(client, account):
    """MARK-14 AC-2: saving into a list the account may only read is refused, nothing is made."""
    with new_client(make_account("anna")) as anna:
        readable = _list(anna, "Rezepte")
    _share(readable["id"], account.id, "read")
    answer = _quick(client, "https://example.com/r", readable["id"])
    assert answer.status_code in (403, 404)
    assert _count("example.com/r") == 0


def test_ec1_without_a_session_the_door_answers_401(client):
    """MARK-14 EC-1: without a session nothing is saved; the page goes to the sign-in and comes back (frontend)."""
    assert client.get("/api/quicksave").status_code == 401
    assert client.post("/api/quicksave", json={"url": "https://example.com", "list_id": 1}).status_code == 401


def test_ec11_markup_in_the_title_is_kept_as_text(client, account):
    """MARK-14 EC-11: HTML, script and emoji in the shared title stay text as they came."""
    trip = _list(client, "Urlaub")
    title = "<script>alert(1)</script> Hotel 🏨"
    entry = _quick(client, "https://example.com/x", trip["id"], page_title=title).json()["entry"]
    assert entry["title"] == title


def test_ac3_manifest_has_the_share_target():
    """MARK-14 AC-3: the installed web app is a share target: ``/share`` with title, text and url (GET)."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    target = manifest["share_target"]
    assert target["action"] == "/share"
    assert target["method"] == "GET"
    assert target["params"] == {"title": "title", "text": "text", "url": "url"}
