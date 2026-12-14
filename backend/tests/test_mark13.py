"""MARK-13 Browser-Erweiterung, the server's side: connecting in a browser tab with a code and PKCE, the key of a
connected browser (independent of the session, revocable in nexmark and from the popup), the lists it may offer, where
a click saves, the inbox when a list is no longer writable, doubles, another list for the entry just saved, the index
of saved addresses for the comparison in the browser, and "Verbundene Browser" with "Tasten und Vorgaben". The
extension's own logic is tested in `frontend/src/mark13.extension.test.ts`."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models import ApiToken
from app.models_changes import UnseenEvent
from app.models_entries import Entry, EntryWatcher
from app.models_lists import BookmarkList, ListShare
from app.models_watch import WatchEvent
from app.services import apitokens, extension, urls, watch_spec
from tests.conftest import TAB, make_account, new_client

VECTORS = Path(__file__).resolve().parents[2] / "extension" / "test" / "url-keys.json"
VERIFIER = "v" * 20 + "erifier-0123456789-abcdefghijklmno"


def _challenge(verifier: str = VERIFIER) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _connect(client, name: str = "Chrome auf Linux") -> tuple[str, dict]:
    """The way of AC-1: the signed-in page allows, the extension trades the code with its verifier."""
    allowed = client.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": name})
    assert allowed.status_code == 200, allowed.text
    assert allowed.headers["cache-control"] == "no-store"
    with new_client() as plain:
        answer = plain.post("/api/extension/token", json={"code": allowed.json()["code"], "code_verifier": VERIFIER})
    assert answer.status_code == 200, answer.text
    return answer.json()["token"], answer.json()


def _ext(token: str):
    """The extension: no cookie, its key in the header, its own client name."""
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app, base_url="http://testserver",
                      headers={"Authorization": f"Bearer {token}", "X-Nexmark-Client": "nexmark-extension"})


def _list(client, name: str, **extra) -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane", **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


# --- Connecting ----------------------------------------------------------------------------------------------------


def test_ac1_connect_in_the_browser_tab_gives_a_key_with_the_prefix_nmk(client, account):
    """MARK-13 AC-1: the page (signed in) allows the extension; the extension gets a key ``nmk_…`` for its code and
    verifier, shown once, kept as its SHA-256 only; the hello says that nexmark answers here."""
    with new_client() as plain:
        hello = plain.get("/api/extension/hello").json()
    assert hello["app"] == "nexmark" and hello["api"] == extension.API and hello["min_extension_api"] >= 1
    token, answer = _connect(client)
    assert token.startswith("nmk_") and answer["account"]["name"] == "tester"
    assert answer["connection"]["name"] == "Chrome auf Linux"
    with SessionLocal() as db:
        row = db.scalar(select(ApiToken).where(ApiToken.kind == apitokens.TOKEN_EXTENSION))
        assert row is not None and row.token_hash == apitokens.digest(token) and token not in (row.prefix or "")[5:]
    with _ext(token) as ext:
        state = ext.get("/api/extension/state")
    assert state.status_code == 200, state.text
    assert state.json()["account"]["display_name"] == "Tester" and state.json()["connection"]["id"] == row.id


def test_ac1_connect_only_from_a_signed_in_browser_never_with_a_key(client, account):
    """MARK-13 AC-1: allowing needs the browser session; a key cannot allow another extension, and without sign-in
    nothing is allowed."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        refused = ext.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": "x"})
    assert refused.status_code == 403 and _code(refused) == "browser_only"
    with new_client() as plain:
        nobody = plain.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": "x"})
    assert nobody.status_code == 401


def test_ec15_code_once_only_with_the_right_verifier_and_for_five_minutes(client, account):
    """MARK-13 EC-15: a code is good once, only with the verifier of the extension that opened the tab, and only for
    five minutes; a refused or abandoned connection leaves no key behind."""
    code = client.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": "Firefox"}).json()["code"]
    with new_client() as plain:
        wrong = plain.post("/api/extension/token", json={"code": code, "code_verifier": "w" * 50})
        assert wrong.status_code == 400 and _code(wrong) == "code_invalid"
        good = plain.post("/api/extension/token", json={"code": code, "code_verifier": VERIFIER})
        assert good.status_code == 200
        again = plain.post("/api/extension/token", json={"code": code, "code_verifier": VERIFIER})
        assert again.status_code == 400 and _code(again) == "code_invalid"
        late = client.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": "x"}).json()["code"]
        clock.shift(timedelta(minutes=extension.CODE_MINUTES, seconds=1))
        expired = plain.post("/api/extension/token", json={"code": late, "code_verifier": VERIFIER})
        assert expired.status_code == 400
        # Three wrong verifiers and the code is gone, also for the right one.
        clock.reset()
        guessed = client.post("/api/extension/connect", json={"code_challenge": _challenge(), "name": "x"}).json()["code"]
        for _ in range(extension.CODE_TRIES):
            plain.post("/api/extension/token", json={"code": guessed, "code_verifier": "g" * 50})
        assert plain.post("/api/extension/token", json={"code": guessed, "code_verifier": VERIFIER}).status_code == 400
    with SessionLocal() as db:
        assert len(db.scalars(select(ApiToken).where(ApiToken.kind == apitokens.TOKEN_EXTENSION)).all()) == 1
    bad = client.post("/api/extension/connect", json={"code_challenge": "short", "name": "x"})
    assert bad.status_code == 422


def test_ac9_disconnect_from_the_popup_or_in_nexmark_ends_the_key(client, account):
    """MARK-13 AC-9, EC-2: "Trennen" in the popup or under "Verbundene Browser" ends the connection on the server; the
    extension then hears ``connection_ended`` (its "Nicht mehr verbunden")."""
    first, _ = _connect(client, "Chrome auf Linux")
    second, _ = _connect(client, "Edge auf Windows")
    with _ext(first) as ext:
        assert ext.delete("/api/extension/connection").status_code == 204
        gone = ext.get("/api/extension/state")
    assert gone.status_code == 401 and _code(gone) == "connection_ended"
    listed = client.get("/api/extension/connections").json()["connections"]
    assert [row["name"] for row in listed] == ["Edge auf Windows"]
    assert client.delete(f"/api/extension/connections/{listed[0]['id']}").status_code == 204
    with _ext(second) as ext:
        assert _code(ext.get("/api/extension/state")) == "connection_ended"
    assert client.get("/api/extension/connections").json()["connections"] == []


def test_ac16_connected_browsers_with_since_and_last_active_only_the_own(client, account):
    """MARK-13 AC-16: "Verbundene Browser" names browser and device, since when, last active; another account's
    browsers are neither listed nor removable; a key never manages connections."""
    token, _ = _connect(client, "Chrome auf Linux")
    with _ext(token) as ext:
        ext.get("/api/extension/state")
        assert ext.get("/api/extension/connections").status_code == 403
    rows = client.get("/api/extension/connections").json()["connections"]
    assert rows[0]["name"] == "Chrome auf Linux" and rows[0]["created_at"] and rows[0]["last_used_at"]
    other = make_account("anna")
    with new_client(other) as anna:
        assert anna.get("/api/extension/connections").json()["connections"] == []
        assert anna.delete(f"/api/extension/connections/{rows[0]['id']}").status_code == 404


def test_ec16_the_key_works_without_any_browser_session(client, account):
    """MARK-13 EC-16: the sign-in in nexmark ends (signed out, every session gone); the extension keeps saving while
    its connection holds."""
    token, _ = _connect(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    with _ext(token) as ext:
        saved = ext.post("/api/extension/save", json={"url": "https://example.com/a"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["state"] == "saved"


def test_ec2_a_blocked_account_ends_the_connection(client, account):
    """MARK-13 EC-2: an account blocked by the operator takes its connections along; the extension is not connected
    any more."""
    other = make_account("ben")
    with new_client(other) as ben:
        token, _ = _connect(ben)
    with SessionLocal() as db:
        apitokens.revoke_all(db, other.id)
    with _ext(token) as ext:
        assert _code(ext.get("/api/extension/state")) == "connection_ended"


def test_ec14_hello_names_the_versions_for_too_old_on_either_side():
    """MARK-13 EC-14: the hello carries the server's interface and the oldest extension it serves, so the extension
    can say which side is too old."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as plain:
        hello = plain.get("/api/extension/hello").json()
    assert {"app", "version", "api", "min_extension_api"} <= set(hello)
    assert hello["min_extension_api"] <= hello["api"]


def test_ac18_the_keys_reach_nothing_of_the_operator_or_the_account(client, account):
    """MARK-13 AC-18 and the wall around a key: an extension's key opens no settings of the operator, no keys, no second
    factor; it acts as its account only, and only on the extension's ways (Prüfung 2, C1: the page's list of lists is
    not one of them, the lists come with ``/api/extension/state``)."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert ext.get("/api/server/check-keep").status_code == 403
        assert ext.put("/api/extension/prefs", json={"bell": False}).status_code == 403
        assert ext.get("/api/lists").status_code == 403
        assert ext.get("/api/extension/state").status_code == 200


# --- Lists, choices, saving -------------------------------------------------------------------------------------


def test_ac13_only_writable_lists_with_the_inbox_first_and_the_owner_of_shared_ones(client, account):
    """MARK-13 AC-13, AC-3: the extension offers the inbox first, own lists, and shared lists only where the account may
    edit, each shared one with its owner ("von <Name>")."""
    anna = make_account("anna")
    with new_client(anna) as other:
        kitchen = _list(other, "Küche neu")
        recipes = _list(other, "Rezepte")
    _share(kitchen["id"], account.id, "edit")
    _share(recipes["id"], account.id, "read")
    holiday = _list(client, "Urlaub 2027")
    token, _ = _connect(client)
    with _ext(token) as ext:
        state = ext.get("/api/extension/state").json()
    names = [(row["name"], row["inbox"], row["owner"]) for row in state["lists"]]
    assert names[0] == ("", True, None)
    assert ("Urlaub 2027", False, None) in names and ("Küche neu", False, "Anna") in names
    assert all(row["id"] != recipes["id"] for row in state["lists"])
    assert holiday["id"] in [row["id"] for row in state["lists"]]


def test_ac19_ec4_first_save_without_own_list_lands_in_the_inbox(client, account):
    """MARK-13 AC-19, EC-4: an account that never used a list saves into "Eingang", which is the last used list then;
    the inbox cannot be deleted."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        state = ext.get("/api/extension/state").json()
        inbox = state["lists"][0]
        assert state["recent"] == [inbox["id"]] and state["default_list"] == inbox["id"]
        saved = ext.post("/api/extension/save", json={"url": "https://example.com/first"}).json()
    assert saved["entry"]["list"]["id"] == inbox["id"] and saved["entry"]["list"]["inbox"] is True
    assert client.delete(f"/api/lists/{inbox['id']}").status_code in (403, 409, 422)


def test_ac2_ac17_a_click_saves_into_the_last_used_list_or_the_chosen_one(client, account):
    """MARK-13 AC-2, AC-17: without a list the save goes where a click goes: the last used list (factory), or the list
    chosen under "Tasten und Vorgaben"; "Immer fragen" is told to the extension (``default_list`` null)."""
    holiday = _list(client, "Urlaub 2027")
    tickets = _list(client, "Tickets")
    token, _ = _connect(client)
    with _ext(token) as ext:
        first = ext.post("/api/extension/save", json={"url": "https://example.com/a", "list_id": holiday["id"]}).json()
        assert first["entry"]["list"]["id"] == holiday["id"]
        state = ext.get("/api/extension/state").json()
        assert state["prefs"] == {"target": "last", "bell": True} and state["default_list"] == holiday["id"]
        assert state["recent"][0] == holiday["id"]
        click = ext.post("/api/extension/save", json={"url": "https://example.com/b"}).json()
        assert click["entry"]["list"]["id"] == holiday["id"]
        assert client.put("/api/extension/prefs", json={"target": tickets["id"]}).status_code == 200
        chosen = ext.post("/api/extension/save", json={"url": "https://example.com/c"}).json()
        assert chosen["entry"]["list"]["id"] == tickets["id"]
        client.put("/api/extension/prefs", json={"target": "ask", "bell": False})
        state = ext.get("/api/extension/state").json()
    assert state["default_list"] is None and state["prefs"] == {"target": "ask", "bell": False}
    prefs = client.get("/api/extension/prefs").json()
    assert prefs["target"] == "ask" and prefs["bell"] is False and len(prefs["lists"]) == 3


def test_ac17_a_list_one_may_only_read_cannot_be_the_default(client, account):
    """MARK-13 AC-17, AC-13: "Klick aufs Symbol speichert in" offers only writable lists; an unknown choice is refused."""
    anna = make_account("anna")
    with new_client(anna) as other:
        recipes = _list(other, "Rezepte")
    _share(recipes["id"], account.id, "read")
    refused = client.put("/api/extension/prefs", json={"target": recipes["id"]})
    assert refused.status_code == 403
    assert client.put("/api/extension/prefs", json={"target": "sometimes"}).status_code == 422


def test_ec5_ec9_the_page_already_in_the_list_is_not_saved_twice(client, account):
    """MARK-13 EC-5, EC-9: a page already in the list, also with other ``utm_`` parts, gives the existing entry
    (``already``, with list and date); a double click with the same key gives the same entry."""
    holiday = _list(client, "Urlaub 2027")
    token, _ = _connect(client)
    with _ext(token) as ext:
        first = ext.post("/api/extension/save", json={"url": "https://example.com/haus?utm_source=a",
                                                       "list_id": holiday["id"], "key": "k1"}).json()
        twice = ext.post("/api/extension/save", json={"url": "https://example.com/haus?utm_source=a",
                                                       "list_id": holiday["id"], "key": "k1"}).json()
        again = ext.post("/api/extension/save", json={"url": "https://example.com/haus?utm_medium=b",
                                                       "list_id": holiday["id"], "key": "k2"}).json()
    assert first["state"] == "saved" and twice["entry"]["id"] == first["entry"]["id"]
    assert again["state"] == "already" and again["entry"]["id"] == first["entry"]["id"]
    assert again["entry"]["created_at"] and again["entry"]["list"]["name"] == "Urlaub 2027"
    with SessionLocal() as db:
        assert len(db.scalars(select(Entry)).all()) == 1


def test_ec6_the_same_page_in_another_list_is_its_own_entry_and_says_also_in(client, account):
    """MARK-13 EC-6 (D1): saving the page into a further list makes an entry of its own; the answer names "steht auch
    in <Liste>"."""
    holiday = _list(client, "Urlaub 2027")
    wishes = _list(client, "Wunschliste")
    token, _ = _connect(client)
    with _ext(token) as ext:
        first = ext.post("/api/extension/save", json={"url": "https://example.com/x", "list_id": holiday["id"]}).json()
        second = ext.post("/api/extension/save", json={"url": "https://example.com/x", "list_id": wishes["id"]}).json()
    assert second["state"] == "saved" and second["entry"]["id"] != first["entry"]["id"]
    assert [row["list"]["name"] for row in second["entry"]["also_in"]] == ["Urlaub 2027"]


def test_ec7_a_list_no_longer_writable_saves_into_the_inbox_and_names_it(client, account):
    """MARK-13 EC-7: the default list or the list of a queued page was deleted, the right taken away or left: the page
    lands in "Eingang" and the answer names the list (for "<Liste> ist nicht mehr beschreibbar, gespeichert in
    Eingang")."""
    anna = make_account("anna")
    with new_client(anna) as other:
        kitchen = _list(other, "Küche neu")
    _share(kitchen["id"], account.id, "edit")
    gone = _list(client, "Alt")
    token, _ = _connect(client)
    client.put("/api/extension/prefs", json={"target": gone["id"]})
    assert client.delete(f"/api/lists/{gone['id']}").status_code == 204
    with SessionLocal() as db:
        share = db.scalar(select(ListShare).where(ListShare.list_id == kitchen["id"]))
        share.level = "read"
        db.commit()
    with _ext(token) as ext:
        by_default = ext.post("/api/extension/save", json={"url": "https://example.com/1"}).json()
        queued = ext.post("/api/extension/save", json={"url": "https://example.com/2", "list_id": kitchen["id"]}).json()
        with SessionLocal() as db:
            db.execute(ListShare.__table__.delete())
            db.commit()
        left = ext.post("/api/extension/save", json={"url": "https://example.com/3", "list_id": kitchen["id"]}).json()
    for answer, name in ((by_default, "Alt"), (queued, "Küche neu"), (left, "Küche neu")):
        assert answer["entry"]["list"]["inbox"] is True, answer
        assert answer["fallback"]["name"] == name


def test_ac2_another_list_moves_the_entry_just_saved(client, account):
    """MARK-13 AC-2: "Gespeichert in <Liste ▾>" moves the entry just saved; out of a shared list (where only the owner
    moves) the person who added it gets it in the new list and the old one goes into the trash."""
    holiday = _list(client, "Urlaub 2027")
    tickets = _list(client, "Tickets")
    anna = make_account("anna")
    with new_client(anna) as other:
        kitchen = _list(other, "Küche neu")
    _share(kitchen["id"], account.id, "edit")
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = ext.post("/api/extension/save", json={"url": "https://example.com/m", "list_id": holiday["id"]}).json()
        moved = ext.post(f"/api/extension/entries/{entry['entry']['id']}/list", json={"list_id": tickets["id"]}).json()
        assert moved["id"] == entry["entry"]["id"] and moved["list"]["id"] == tickets["id"]
        shared = ext.post("/api/extension/save", json={"url": "https://example.com/k", "list_id": kitchen["id"]}).json()
        out = ext.post(f"/api/extension/entries/{shared['entry']['id']}/list", json={"list_id": holiday["id"]})
        assert out.status_code == 200, out.text
        assert out.json()["list"]["id"] == holiday["id"]
        assert ext.get(f"/api/entries/{shared['entry']['id']}").status_code == 404
        state = ext.get("/api/extension/state").json()
    assert state["recent"][0] == holiday["id"]


def test_ac2_mark10_ec3_out_of_a_shared_list_only_the_entry_just_saved_changes_its_list(client, account):
    """MARK-13 AC-2, MARK-10 EC-3 (only the owner moves): out of somebody else's list "Gespeichert in <Liste ▾>" takes
    only the entry the person saved a moment ago; an older one, one with a vote or a comment of others, or one
    another person added stays where it is."""
    from datetime import timedelta

    from app.db import SessionLocal
    from app.models_entries import Entry
    from app.services import extension as extension_service

    holiday = _list(client, "Urlaub 2027")
    anna = make_account("anna")
    with new_client(anna) as other:
        kitchen = _list(other, "Küche neu")
        hers = other.post("/api/entries", json={"url": "https://example.com/anna", "list_id": kitchen["id"]}).json()
    _share(kitchen["id"], account.id, "edit")
    token, _ = _connect(client)
    with _ext(token) as ext:
        def save(url: str) -> int:
            return ext.post("/api/extension/save", json={"url": url, "list_id": kitchen["id"]}).json()["entry"]["id"]

        def out(entry_id: int):
            return ext.post(f"/api/extension/entries/{entry_id}/list", json={"list_id": holiday["id"]})

        assert out(hers["id"]).status_code == 403
        old = save("https://example.com/old")
        with SessionLocal() as db:
            db.get(Entry, old).created_at -= extension_service.JUST_SAVED + timedelta(minutes=1)
            db.commit()
        answer = out(old)
        assert answer.status_code == 403 and answer.json()["detail"]["code"] == "owner_only"
        voted = save("https://example.com/voted")
        with new_client(anna) as other:
            assert other.put(f"/api/entries/{voted}/vote", json={"value": 1}).status_code == 200
        assert out(voted).status_code == 403
        said = save("https://example.com/said")
        with new_client(anna) as other:
            assert other.post(f"/api/entries/{said}/comments", json={"text": "Schön", "key": "k"}).status_code == 201
        assert out(said).status_code == 403
        for entry_id in (hers["id"], old, voted, said):
            assert ext.get(f"/api/entries/{entry_id}").json()["list"]["id"] == kitchen["id"]
        assert out(save("https://example.com/fresh")).status_code == 200


def test_ac11_remove_puts_the_entry_into_the_trash(client, account):
    """MARK-13 AC-11: "Entfernen" puts the entry into the trash (MARK-3); the index no longer has the address."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = ext.post("/api/extension/save", json={"url": "https://example.com/r"}).json()["entry"]
        assert ext.delete(f"/api/entries/{entry['id']}").status_code == 204
        index = ext.get("/api/extension/saved").json()
    assert index["items"] == []
    assert [row["id"] for row in client.get("/api/entries/trash").json()] == [entry["id"]]


def test_ac2_title_note_tags_change_through_the_popup(client, account):
    """MARK-13 AC-2, AC-11: the popup changes title, note and tags of the entry just saved, each field alone; the title
    the browser showed stands until nexmark's own fetch has the page's."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = ext.post("/api/extension/save", json={"url": "https://example.com/t",
                                                       "page_title": "Ferienhaus Seeblick"}).json()["entry"]
        assert entry["title"] == "Ferienhaus Seeblick" and entry["own_title"] is None
        changed = ext.patch(f"/api/entries/{entry['id']}", json={"note": "Mit Steg", "tags": ["Juli", "See"]}).json()
        assert changed["note"] == "Mit Steg" and changed["tags"] == ["Juli", "See"]
        titled = ext.patch(f"/api/entries/{entry['id']}", json={"title": "Seeblick"}).json()
    assert titled["title"] == "Seeblick" and titled["note"] == "Mit Steg"


def test_ac10_the_answer_carries_the_watchers_of_the_list(client, account):
    """MARK-13 AC-10: the saved entry names the watchers the list gave it ("Von der Liste: Preis-Wächter, alle 6
    Std.")."""
    holiday = _list(client, "Urlaub 2027", watch_defaults=[{"kind": "price", "every": "6h"}])
    token, _ = _connect(client)
    with _ext(token) as ext:
        saved = ext.post("/api/extension/save", json={"url": "https://example.com/w", "list_id": holiday["id"]}).json()
    entry = saved["entry"]
    assert entry["follows_default"] is True
    assert [(spec["kind"], spec["every"]) for spec in entry["watchers"]] == [("price", "6h")]


def test_ac6_watch_an_area_saves_the_page_with_the_watcher_or_adds_it(client, account):
    """MARK-13 AC-6, AC-20: "Beobachten" on a page not saved yet saves it with the watcher of the chosen area; on a
    saved page (and from the dialog in nexmark) the watcher with the area is added to the same entry."""
    holiday = _list(client, "Wunschliste")
    token, _ = _connect(client)
    spec = {"kind": "price", "every": "6h", "price_when": "below", "target": 300,
            "area": {"selector": "#price", "name": "Preisblock"}}
    with _ext(token) as ext:
        saved = ext.post("/api/extension/save", json={"url": "https://shop.example.com/a", "list_id": holiday["id"],
                                                       "watchers": [spec]}).json()
        entry = saved["entry"]
        assert entry["follows_default"] is False
        assert entry["watchers"][0]["kind"] == "price"
        other = ext.post("/api/extension/save", json={"url": "https://shop.example.com/b"}).json()["entry"]
        added = ext.post(f"/api/entries/{other['id']}/watchers",
                         json={"kind": "any", "every": "1d", "area": {"selector": "main > p", "name": "Text"}})
    assert added.status_code == 200, added.text
    with SessionLocal() as db:
        areas = [row.spec.get("area") for row in db.scalars(select(EntryWatcher).order_by(EntryWatcher.id))]
    assert areas == [{"selector": "#price", "name": "Preisblock"}, {"selector": "main > p", "name": "Text"}]


def test_ec17_the_beats_start_at_the_servers_shortest(client, account):
    """MARK-13 EC-17: with the shortest beat raised by the operator, the extension is offered only the beats from it
    on, and a shorter one is refused."""
    client.put("/api/server/check-keep", json={"values": {**client.get("/api/server/check-keep").json()["values"],
                                                          "shortest_interval": "1h"}, "confirm": True})
    token, _ = _connect(client)
    with _ext(token) as ext:
        state = ext.get("/api/extension/state").json()
        refused = ext.post("/api/extension/save", json={"url": "https://example.com/q",
                                                         "watchers": [{"kind": "any", "every": "15m"}]})
    assert state["allowed_every"] == ["1h", "6h", "1d", "7d"]
    assert refused.status_code == 422


# --- The comparison in the browser ------------------------------------------------------------------------------


def test_ac14_ec10_the_index_of_saved_addresses_follows_saving_and_deleting(client, account):
    """MARK-13 AC-14, EC-10: the extension gets every saved address key the account sees, with entry, list and
    "changed"; a save or delete elsewhere shows in the next index; an unchanged index answers 304."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        empty = ext.get("/api/extension/saved")
        assert empty.json()["items"] == [] and empty.headers["etag"]
        client.post("/api/entries", json={"url": "https://Example.com/Haus?utm_source=x#top"})
        index = ext.get("/api/extension/saved", headers={"If-None-Match": empty.headers["etag"]})
        assert index.status_code == 200
        key, entry_id, list_id, changed = index.json()["items"][0]
        assert key == "https://example.com/Haus" and changed == 0
        same = ext.get("/api/extension/saved", headers={"If-None-Match": index.headers["etag"]})
        assert same.status_code == 304
        with SessionLocal() as db:
            # A change the account has not seen ("Neu geändert", MARK-7).
            event = WatchEvent(entry_id=entry_id, kind="change", topic="any", created_at=clock.now(),
                               sentence={"key": "paragraphs", "values": {}})
            db.add(event)
            db.flush()
            db.add(UnseenEvent(account_id=account.id, event_id=event.id, entry_id=entry_id))
            db.commit()
        assert ext.get("/api/extension/saved").json()["items"][0][3] == 1
        # Opening the entry sees it (the popup over a changed page does the same).
        client.get(f"/api/entries/{entry_id}?opened=true")
        assert ext.get("/api/extension/saved").json()["items"][0][3] == 0
        client.delete(f"/api/entries/{entry_id}")
        assert ext.get("/api/extension/saved").json()["items"] == []
    assert list_id


def test_ac14_the_index_covers_shared_lists_and_nothing_else(client, account):
    """MARK-13 AC-14, EC-10: shared lists count, other people's private lists never."""
    anna = make_account("anna")
    with new_client(anna) as other:
        kitchen = _list(other, "Küche neu")
        secret = _list(other, "Geheim")
        other.post("/api/entries", json={"url": "https://example.com/shared", "list_id": kitchen["id"]})
        other.post("/api/entries", json={"url": "https://example.com/private", "list_id": secret["id"]})
    _share(kitchen["id"], account.id, "read")
    token, _ = _connect(client)
    with _ext(token) as ext:
        keys = [row[0] for row in ext.get("/api/extension/saved").json()["items"]]
    assert keys == ["https://example.com/shared"]


def test_ec11_ten_thousand_addresses_in_one_index(client, account):
    """MARK-13 EC-11: 10,000 saved addresses come in one index that stays small enough to hold in the browser."""
    with SessionLocal() as db:
        from app.services import lists as lists_service

        inbox = lists_service.ensure_inbox(db, account.id)
        db.add_all([Entry(list_id=inbox.id, url=f"https://example.com/p/{n}", url_key=f"https://example.com/p/{n}",
                          host="example.com", added_by=account.id) for n in range(10000)])
        db.commit()
    token, _ = _connect(client)
    with _ext(token) as ext:
        answer = ext.get("/api/extension/saved")
    assert len(answer.json()["items"]) == 10000
    assert len(answer.content) < 600_000


@pytest.mark.parametrize("given,expected", json.loads(VECTORS.read_text(encoding="utf-8")))
def test_ac14_url_keys_match_the_extensions_vectors(given: str, expected: str):
    """MARK-13 AC-14, EC-5: the address keys the extension computes in the browser are the server's; the same vectors
    are checked against the extension's code in `frontend/src/mark13.extension.test.ts`."""
    assert urls.key(given) == expected


def test_ac14_hello_and_token_need_no_session_but_everything_else_does(client, account):
    """MARK-13 AC-14: only the hello and the trade of a code are open; the index and saving need the key."""
    with new_client() as plain:
        assert plain.get("/api/extension/hello").status_code == 200
        assert plain.get("/api/extension/saved").status_code == 401
        assert plain.post("/api/extension/save", json={"url": "https://example.com"}).status_code == 401
        assert plain.post("/api/extension/token", json={}).status_code == 400
    assert TAB


def test_watch_spec_helpers_unchanged_for_the_extension(client, account):
    """MARK-13 EC-17: the extension's beats are exactly the server's (``watch_spec.allowed_every``)."""
    with SessionLocal() as db:
        assert watch_spec.allowed_every(db) == ["15m", "1h", "6h", "1d", "7d"]
        assert db.scalar(select(BookmarkList)) is None


# --- The key reaches only the extension's ways (Prüfung 2, C1) -------------------------------------------------------

EXTENSION_SOURCES = Path(__file__).resolve().parents[2] / "extension" / "src"


def _concrete(path: str) -> str:
    """A route's path with every parameter filled in (``/api/entries/{entry_id}`` → ``/api/entries/1``)."""
    import re

    return re.sub(r"\{[^}]+\}", "1", path)


def _account_routes() -> list[tuple[str, str]]:
    """Every (method, path) of the app whose route needs a signed-in account (``require_account``, also behind
    ``require_operator`` and the modules' own dependencies), read from ``app.routes``."""
    from fastapi.routing import iter_route_contexts

    from app.deps import require_account
    from app.main import app

    def needs(dependant) -> bool:
        return any(sub.call is require_account or needs(sub) for sub in dependant.dependencies)

    found = []
    for route in iter_route_contexts(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and needs(dependant):
            found.extend((method, route.path) for method in sorted(route.methods or ()))
    return found


def test_ac14_ac9_the_extensions_key_reaches_only_its_own_ways_on_every_route(client, account):
    """MARK-13 AC-14, AC-9 (Prüfung 2, C1; also MARK-10/11/12/17): the key of a connected browser reaches its own
    routes and exactly the page routes the extension calls; every other route of the app that needs an account
    (sharing, links for guests, deleting lists, comments, votes, the account, signing out everywhere, the operator)
    answers 401 or 403 to it. Read from ``app.routes``, so a new route is covered by itself."""
    from app.deps import extension_reaches

    token, _ = _connect(client)
    routes = _account_routes()
    assert len(routes) > 150
    refused, reached = [], []
    with _ext(token) as ext:
        for method, path in routes:
            if extension_reaches(method, _concrete(path)):
                reached.append((method, path))
                continue
            answer = ext.request(method, _concrete(path))
            if answer.status_code not in (401, 403):
                refused.append((method, path, answer.status_code))
    assert refused == []
    # What stays open is the extension's own and the few page routes it calls; nothing else slipped in.
    assert {(m, p) for m, p in reached if not p.startswith("/api/extension/")} == {
        ("GET", "/api/entries/{entry_id}"), ("PATCH", "/api/entries/{entry_id}"), ("DELETE", "/api/entries/{entry_id}"),
        ("POST", "/api/entries/{entry_id}/watchers"), ("POST", "/api/lists"), ("POST", "/api/watch/price"),
        # MARK-30 EC-8: subscribing to the feed of a page, nothing else of the feeds.
        ("POST", "/api/feeds"), ("POST", "/api/feeds/check"),
    }
    with _ext(token) as ext:
        # The refusal names its reason.
        assert ext.get("/api/lists").json()["detail"]["code"] == "extension_scope"
        assert ext.post("/api/auth/logout-all").json()["detail"]["code"] == "extension_scope"


def test_ac6_ac11_every_call_of_the_extension_is_one_of_its_ways_and_each_way_is_used(client, account):
    """MARK-13 AC-6, AC-11 (Prüfung 2, C1): the calls in ``extension/src`` (read from the code) all lie inside
    ``EXTENSION_REACHES``, and every way there outside ``/api/extension`` is called by the extension: the list grows
    only with the extension."""
    import re

    from app.deps import EXTENSION_REACHES, extension_reaches

    calls = set()
    for source in EXTENSION_SOURCES.glob("*.ts"):
        if source.name == "demo.ts":
            continue
        text = source.read_text(encoding="utf-8")
        for method, path in re.findall(r"'(GET|POST|PUT|PATCH|DELETE)',\s*['`](/api/[^'`]+)['`]", text):
            calls.add((method, re.sub(r"\$\{[^}]+\}", "1", path).split("?")[0]))
    assert ("POST", "/api/extension/save") in calls and ("POST", "/api/watch/price") in calls
    assert [call for call in calls if not extension_reaches(*call)] == []
    for methods, pattern in EXTENSION_REACHES[1:]:
        assert any(method in methods and pattern.match(path) for method, path in calls), pattern.pattern


def test_ac2_ac6_ac11_the_extensions_ways_still_work_with_its_key(client, account):
    """MARK-13 AC-2, AC-6, AC-11 (Prüfung 2, C1): with the limit in place the extension still saves, opens, changes,
    makes a list, reads a price, adds a watcher and puts the entry into the trash."""
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert ext.get("/api/extension/state").status_code == 200
        made = ext.post("/api/lists", json={"name": "Urlaub"})
        assert made.status_code == 200, made.text
        saved = ext.post("/api/extension/save", json={"url": "https://example.com/a", "list_id": made.json()["id"]})
        assert saved.status_code == 200, saved.text
        entry = saved.json()["entry"]["id"]
        assert ext.get(f"/api/entries/{entry}?opened=true").status_code == 200
        assert ext.patch(f"/api/entries/{entry}", json={"note": "gut"}).status_code == 200
        assert ext.post("/api/watch/price", json={"text": "349,00 €"}).status_code == 200
        watcher = ext.post(f"/api/entries/{entry}/watchers", json={"kind": "any", "every": "6h"})
        assert watcher.status_code in (200, 201), watcher.text
        assert ext.delete(f"/api/entries/{entry}").status_code in (200, 204)
        assert ext.delete(f"/api/lists/{made.json()['id']}").status_code == 403
