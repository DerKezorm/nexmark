"""MARK-2 Listen: making, naming, designing, ordering, viewing and deleting lists, the fixed inbox, the trash."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models_lists import BookmarkList, ListShare
from app.services import lists as lists_service
from app.services import once
from tests.conftest import PASSWORD, make_account, new_client, sign_in


def _share(list_id: int, account_id: int, level: str) -> None:
    """What the sharing of MARK-10 will do: a row in ``list_shares``."""
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


def _make(client, name: str = "Urlaub", **extra):
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane", **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def test_ac1_make_a_list_with_colour_symbol_and_no_watcher_by_default(client, account):
    """MARK-2 AC-1: a list with name, colour and symbol; no watcher default unless chosen."""
    made = _make(client, "Urlaub 2027")
    assert made["name"] == "Urlaub 2027"
    assert made["color"] == "blue" and made["symbol"] == "plane"
    assert made["watch_defaults"] == []
    assert made["level"] == "owner"
    assert made["view"] == "rows"
    listing = client.get("/api/lists").json()
    assert [row["name"] for row in listing["own"]] == ["", "Urlaub 2027"]


def test_ac19_every_colour_of_the_palette_an_own_one_none_and_every_symbol_of_the_catalogue(client, account):
    """MARK-2 AC-19 (finding T9): the server takes the twelve colours of the palette (the same keys as the page),
    an own colour as #rrggbb (stored in lower case), none, and every symbol of the ui kit's catalogue, as nexnotes
    does for its folders; made with the defaults a list has no colour and the bookmark."""
    from app.models_lists import PALETTE
    from app.services.symbols import SYMBOLS

    for color in PALETTE:
        made = client.post("/api/lists", json={"name": color, "color": color, "symbol": "plane"})
        assert made.status_code == 200 and made.json()["color"] == color, color
    own = client.post("/api/lists", json={"name": "Eigen", "color": "#1E3A8A", "symbol": "plane"})
    assert own.status_code == 200 and own.json()["color"] == "#1e3a8a"
    plain = client.post("/api/lists", json={"name": "Ohne"}).json()
    assert (plain["color"], plain["symbol"]) == ("", "bookmark")
    for symbol in SYMBOLS:
        answer = client.patch(f"/api/lists/{plain['id']}", json={"symbol": symbol})
        assert answer.status_code == 200, symbol
    assert client.get(f"/api/lists/{plain['id']}").json()["symbol"] == SYMBOLS[-1]
    cleared = client.patch(f"/api/lists/{own.json()['id']}", json={"color": ""})
    assert cleared.status_code == 200 and cleared.json()["color"] == ""


def test_ec16_short_forms_names_and_unknown_symbols_are_refused(client, account):
    """MARK-2 EC-16 (finding T9): only exactly #rrggbb or a key of the palette; no short form, no other name, no
    blank; a symbol outside the catalogue is refused too, and nothing changes."""
    made = _make(client, "Fest", color="#1e3a8a")
    for wrong in ("#fff", "crimson", "#12345", "#1234567", "#12345g", "1e3a8a", "rgb(1,2,3)", "#1e3a8a ", "Blue"):
        refused = client.patch(f"/api/lists/{made['id']}", json={"color": wrong})
        assert refused.status_code == 422 and _code(refused) == "invalid_input", wrong
        assert client.post("/api/lists", json={"name": "Nein", "color": wrong}).status_code == 422, wrong
    for wrong in ("skull-crossbones", "Bookmark", "bookmark ", "<svg>", ""):
        refused = client.patch(f"/api/lists/{made['id']}", json={"symbol": wrong})
        assert refused.status_code == 422 and _code(refused) == "invalid_input", wrong
    again = client.get(f"/api/lists/{made['id']}").json()
    assert (again["color"], again["symbol"]) == ("#1e3a8a", "plane")


def test_ec15_colours_and_symbols_from_before_t9_still_read(client, account):
    """MARK-2 EC-15 (finding T9): lists stored with the eight colours of before keep them (``blue`` is a key of the
    palette still; ``amber`` and ``grey`` read as honey and gray), an old inbox keeps ``grey``; a request with an old
    key stores the palette's name; the old symbols are symbols of the catalogue."""
    made = _make(client, "Alt")
    inbox = client.get("/api/lists").json()["own"][0]
    assert (inbox["color"], inbox["symbol"]) == ("", "inbox")
    with SessionLocal() as db:
        db.get(BookmarkList, made["id"]).color = "amber"
        db.get(BookmarkList, inbox["id"]).color = "grey"
        db.commit()
    rows = {row["id"]: row for row in client.get("/api/lists").json()["own"]}
    assert rows[made["id"]]["color"] == "amber" and rows[inbox["id"]]["color"] == "grey"
    assert client.patch(f"/api/lists/{made['id']}", json={"color": "grey"}).json()["color"] == "gray"
    assert client.patch(f"/api/lists/{made['id']}", json={"color": "amber"}).json()["color"] == "honey"
    for old in ("bookmark", "plane", "shopping-cart", "ticket", "utensils", "house", "star", "heart", "inbox"):
        assert client.patch(f"/api/lists/{made['id']}", json={"symbol": old}).status_code == 200, old


def test_ac19_the_backend_knows_the_palette_and_the_catalogue_of_the_page():
    """MARK-2 AC-19 (finding T9): the palette of the page (``lists/palette.ts``) and the ui kit's catalogue are the
    ones the server takes."""
    import re
    from pathlib import Path

    from app.models_lists import PALETTE
    from app.services.symbols import SYMBOLS

    root = Path(__file__).resolve().parents[2] / "frontend" / "src"
    source = (root / "lists" / "palette.ts").read_text(encoding="utf-8")
    assert dict(re.findall(r"\{ key: '([a-z-]+)', hex: '(#[0-9a-f]{6})' \}", source)) == PALETTE
    catalogue = (root / "vendor" / "nexui" / "symbolCatalogue.ts").read_text(encoding="utf-8")
    names = re.findall(r"\{ name: '([a-z0-9-]+)', icon: \w+, group: '\w+', words: '[^']*'(?:, was: '[a-z0-9-]+')? \}",
                       catalogue)
    assert tuple(names) == SYMBOLS
    assert len(SYMBOLS) == len(set(SYMBOLS)) >= 250
    assert all(len(name) <= 32 for name in SYMBOLS)



def test_ac1_watch_defaults_when_making(client, account):
    """MARK-2 AC-1 with MARK-5 AC-7: watcher and beat chosen when making the list are kept."""
    made = _make(client, watch_defaults=[{"kind": "price", "every": "6h"}])
    assert made["watch_defaults"] == [{"kind": "price", "every": "6h", "price_when": "falls"}]
    bad = client.post("/api/lists", json={"name": "x", "color": "blue", "symbol": "plane",
                                          "watch_defaults": [{"kind": "word_appears", "every": "1h", "words": []}]})
    assert bad.status_code == 422 and _code(bad) == "invalid_watcher"
    bad = client.post("/api/lists", json={"name": "x", "color": "blue", "symbol": "plane",
                                          "watch_defaults": [{"kind": "any", "every": "5m"}]})
    assert bad.status_code == 422


def test_ec1_empty_name_refused_and_blanks_trimmed(client, account):
    """MARK-2 EC-1: an empty name or blanks only is refused; blanks at the ends go."""
    for name in ("", "   ", "\t \n"):
        answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
        assert answer.status_code == 422 and _code(answer) == "name_required"
    assert _make(client, "  Wunschliste  ")["name"] == "Wunschliste"
    long = client.post("/api/lists", json={"name": "x" * 201, "color": "blue", "symbol": "plane"})
    assert long.status_code == 422 and _code(long) == "name_too_long"


def test_ec2_html_and_emoji_stay_text(client, account):
    """MARK-2 EC-2: a name with HTML or emoji is stored and given back exactly as typed (the page shows it as text)."""
    other = make_account("anna")
    made = _make(client, "<b>x</b> 🎒")
    _share(made["id"], other.id, "read")
    with new_client(other) as second:
        assert second.get("/api/lists").json()["shared"][0]["name"] == "<b>x</b> 🎒"


def test_ec4_double_click_makes_one_list(client, account):
    """MARK-2 EC-4: the same key twice gives the same list, never a second one."""
    once.forget()
    first = _make(client, "Tickets", key="k-1")
    second = _make(client, "Tickets", key="k-1")
    assert first["id"] == second["id"]
    assert [row["name"] for row in client.get("/api/lists").json()["own"]].count("Tickets") == 1


def test_ec10_same_name_twice(client, account):
    """MARK-2 EC-10: two lists "Urlaub" in the same account are made and kept apart."""
    first, second = _make(client, "Urlaub"), _make(client, "Urlaub")
    assert first["id"] != second["id"]
    names = [row["name"] for row in client.get("/api/lists").json()["own"]]
    assert names.count("Urlaub") == 2


def test_ac13_ec5_new_account_has_its_inbox_on_top(client, account):
    """MARK-2 AC-13, EC-5: a new account has the fixed inbox first; nothing else, all entries 0."""
    listing = client.get("/api/lists").json()
    assert len(listing["own"]) == 1
    inbox = listing["own"][0]
    assert inbox["inbox"] is True and inbox["name"] == "" and inbox["symbol"] == "inbox"
    assert listing["shared"] == []
    assert listing["all_entries"] == 0
    # Asked again: still one inbox.
    assert len(client.get("/api/lists").json()["own"]) == 1
    _make(client, "Aaa")
    assert client.get("/api/lists").json()["own"][0]["inbox"] is True


def test_ac13_inbox_cannot_be_renamed_or_deleted(client, account):
    """MARK-2 AC-13: the inbox can be neither renamed nor deleted; otherwise it is a list like any."""
    inbox = client.get("/api/lists").json()["own"][0]
    renamed = client.patch(f"/api/lists/{inbox['id']}", json={"name": "Post"})
    assert renamed.status_code == 409 and _code(renamed) == "inbox_fixed"
    deleted = client.delete(f"/api/lists/{inbox['id']}")
    assert deleted.status_code == 409 and _code(deleted) == "inbox_fixed"
    recoloured = client.patch(f"/api/lists/{inbox['id']}", json={"color": "green", "default_view": "tiles"})
    assert recoloured.status_code == 200 and recoloured.json()["color"] == "green"
    defaults = client.put(f"/api/lists/{inbox['id']}/watch-defaults", json={"watch_defaults": [{"kind": "any"}]})
    assert defaults.status_code == 200


def test_ac13_inbox_made_once_when_asked_at_once(account):
    """MARK-2 AC-13: two requests that make the inbox at once still give one."""
    with SessionLocal() as one, SessionLocal() as two:
        first = lists_service.ensure_inbox(one, account.id)
        second = lists_service.ensure_inbox(two, account.id)
        assert first.id == second.id
    with SessionLocal() as db:
        assert len(db.scalars(select(BookmarkList).where(BookmarkList.inbox.is_(True))).all()) == 1


def test_ac2_own_and_shared_apart_with_owner(client, account):
    """MARK-2 AC-2: own lists under "own", shared ones under "shared" with their owner (name and picture)."""
    owner = make_account("anna")
    with new_client(owner) as other:
        theirs = _make(other, "Küche neu")
    _share(theirs["id"], account.id, "edit")
    _make(client, "Urlaub")
    listing = client.get("/api/lists").json()
    assert [row["name"] for row in listing["own"]] == ["", "Urlaub"]
    assert [row["name"] for row in listing["shared"]] == ["Küche neu"]
    shared = listing["shared"][0]
    assert shared["owner"]["id"] == owner.id and shared["owner"]["name"] == "Anna"
    assert "avatar" in shared["owner"]
    assert shared["level"] == "edit"


def test_ac3_unseen_changes_per_list(client, account):
    """MARK-2 AC-3: the sidebar number per list is what MARK-7 reports as unseen for the account."""
    made = _make(client)
    hook = lambda db, account_id, ids: {made["id"]: 4} if account_id == account.id else {}
    lists_service.UNSEEN_COUNTS.append(hook)
    try:
        listing = client.get("/api/lists").json()
        assert {row["id"]: row["unseen"] for row in listing["own"]}[made["id"]] == 4
    finally:
        lists_service.UNSEEN_COUNTS.remove(hook)


def test_ac4_owner_changes_seen_by_everyone(client, account):
    """MARK-2 AC-4: the owner renames and redesigns; a person it is shared with sees it at once."""
    other = make_account("anna")
    made = _make(client)
    _share(made["id"], other.id, "edit")
    changed = client.patch(f"/api/lists/{made['id']}",
                           json={"name": "Urlaub 2027", "color": "orange", "symbol": "star", "default_view": "tiles"})
    assert changed.status_code == 200
    with new_client(other) as second:
        seen = second.get(f"/api/lists/{made['id']}").json()
        assert (seen["name"], seen["color"], seen["symbol"], seen["view"]) == ("Urlaub 2027", "orange", "star",
                                                                                "tiles")


def test_ec3_edit_and_read_may_not_rename_design_or_delete(client, account):
    """MARK-2 EC-3: a person with edit or read cannot delete, rename or design the list; the server refuses."""
    editor, reader = make_account("anna"), make_account("bert")
    made = _make(client)
    _share(made["id"], editor.id, "edit")
    _share(made["id"], reader.id, "read")
    for person in (editor, reader):
        with new_client(person) as other:
            for answer in (other.patch(f"/api/lists/{made['id']}", json={"name": "Meins"}),
                           other.patch(f"/api/lists/{made['id']}", json={"color": "red"}),
                           other.delete(f"/api/lists/{made['id']}")):
                assert answer.status_code == 403 and _code(answer) == "owner_only"
    assert client.get(f"/api/lists/{made['id']}").json()["name"] == "Urlaub"


def test_a_stranger_does_not_see_the_list(client, account):
    """MARK-2 AC-2: a list nobody shared with an account is "not found" for it, as if it did not exist."""
    stranger = make_account("fremd")
    made = _make(client)
    with new_client(stranger) as other:
        answer = other.get(f"/api/lists/{made['id']}")
        assert answer.status_code == 404 and _code(answer) == "not_found"
        assert other.get("/api/lists").json()["shared"] == []


def test_ac12_edit_may_change_watch_defaults_read_may_not(client, account):
    """MARK-2 AC-12: edit may change and save the watchers' defaults; read only sees them, the server refuses."""
    editor, reader = make_account("anna"), make_account("bert")
    made = _make(client)
    _share(made["id"], editor.id, "edit")
    _share(made["id"], reader.id, "read")
    with new_client(editor) as other:
        answer = other.put(f"/api/lists/{made['id']}/watch-defaults",
                           json={"watch_defaults": [{"kind": "word_appears", "every": "1d", "words": [" ausverkauft "]}]})
        assert answer.status_code == 200
        assert answer.json()["watch_defaults"] == [{"kind": "word_appears", "every": "1d", "words": ["ausverkauft"]}]
    with new_client(reader) as other:
        assert other.get(f"/api/lists/{made['id']}").json()["watch_defaults"][0]["kind"] == "word_appears"
        answer = other.put(f"/api/lists/{made['id']}/watch-defaults", json={"watch_defaults": []})
        assert answer.status_code == 403 and _code(answer) == "read_only"


def test_ac5_delete_puts_the_list_into_the_trash_for_everybody(client, account):
    """MARK-2 AC-5: deleting asks with the number of entries; the list is gone from every sidebar, in the trash."""
    other = make_account("anna")
    made = _make(client)
    _share(made["id"], other.id, "edit")
    hook = lambda db, ids: {made["id"]: 7} if made["id"] in ids else {}
    lists_service.ENTRY_COUNTS.append(hook)
    try:
        # The dialog asks with the number of entries: the list carries it.
        assert client.get(f"/api/lists/{made['id']}").json()["entries"] == 7
        assert client.delete(f"/api/lists/{made['id']}").status_code == 204
        assert made["id"] not in [row["id"] for row in client.get("/api/lists").json()["own"]]
        trash = client.get("/api/lists/trash").json()
        assert [row["id"] for row in trash] == [made["id"]] and trash[0]["entries"] == 7
        assert client.get("/api/lists").json()["trash"] == 1
    finally:
        lists_service.ENTRY_COUNTS.remove(hook)
    with new_client(other) as second:
        assert second.get("/api/lists").json()["shared"] == []


def test_ac6_restore_brings_list_and_shares_back_trash_only_for_the_owner(client, account):
    """MARK-2 AC-6: the owner restores within 30 days with its shares; only the owner sees the trash."""
    other = make_account("anna")
    made = _make(client, watch_defaults=[{"kind": "any", "every": "1h"}])
    _share(made["id"], other.id, "edit")
    client.delete(f"/api/lists/{made['id']}")
    with new_client(other) as second:
        assert second.get("/api/lists/trash").json() == []
        refused = second.post(f"/api/lists/trash/{made['id']}/restore")
        assert refused.status_code == 404
    clock.shift(timedelta(days=29))
    sign_in(client, account)
    back = client.post(f"/api/lists/trash/{made['id']}/restore")
    assert back.status_code == 200
    assert back.json()["watch_defaults"] == [{"kind": "any", "every": "1h"}]
    with new_client(other) as second:
        shared = second.get("/api/lists").json()["shared"]
        assert [row["id"] for row in shared] == [made["id"]] and shared[0]["level"] == "edit"


def test_ac5_gone_for_good_after_30_days(client, account):
    """MARK-2 AC-5: after 30 days in the trash the list is gone for good (by the server's clock)."""
    made = _make(client)
    client.delete(f"/api/lists/{made['id']}")
    clock.shift(timedelta(days=29, hours=23))
    with SessionLocal() as db:
        assert lists_service.purge_due(db) == 0
    clock.shift(timedelta(hours=2))
    gone_ids: list[list[int]] = []
    lists_service.BEFORE_PURGE.append(lambda db, ids: gone_ids.append(ids))
    try:
        with SessionLocal() as db:
            assert lists_service.purge_due(db) == 1
    finally:
        lists_service.BEFORE_PURGE.pop()
    assert gone_ids == [[made["id"]]]
    # (The session of 30 days ago ran out; the trash is asked from the service.)
    with SessionLocal() as db:
        assert lists_service.trash_listing(db, account.id) == []
        assert db.get(BookmarkList, made["id"]) is None


def test_ec8_working_in_a_list_the_owner_deleted(client, account):
    """MARK-2 EC-8: the next step of a person in a deleted list gets "list is gone" and changes nothing."""
    other = make_account("anna")
    made = _make(client)
    _share(made["id"], other.id, "edit")
    client.delete(f"/api/lists/{made['id']}")
    with new_client(other) as second:
        for answer in (second.get(f"/api/lists/{made['id']}"),
                       second.put(f"/api/lists/{made['id']}/watch-defaults", json={"watch_defaults": []}),
                       second.put(f"/api/lists/{made['id']}/view", json={"view": "tiles"})):
            assert answer.status_code == 404 and _code(answer) == "list_gone"


def test_ac7_own_order_per_account_inbox_stays_first(client, account):
    """MARK-2 AC-7: the account's order stays for it, per section; the inbox stays on top; others untouched."""
    other = make_account("anna")
    a, b, c = _make(client, "A"), _make(client, "B"), _make(client, "C")
    inbox = client.get("/api/lists").json()["own"][0]["id"]
    assert client.put("/api/lists/order", json={"section": "own", "ids": [c["id"], inbox, a["id"], b["id"]]}).status_code \
        == 204
    assert [row["name"] for row in client.get("/api/lists").json()["own"]] == ["", "C", "A", "B"]
    # Shared lists in their own section and the owner's order untouched by another's.
    _share(a["id"], other.id, "read")
    _share(b["id"], other.id, "read")
    with new_client(other) as second:
        assert second.put("/api/lists/order", json={"section": "shared", "ids": [b["id"], a["id"]]}).status_code == 204
        assert [row["name"] for row in second.get("/api/lists").json()["shared"]] == ["B", "A"]
        # Somebody else's list is not one's own section.
        second.put("/api/lists/order", json={"section": "own", "ids": [a["id"]]})
    assert [row["name"] for row in client.get("/api/lists").json()["own"]] == ["", "C", "A", "B"]
    # A new list comes after the placed ones.
    _make(client, "D")
    assert [row["name"] for row in client.get("/api/lists").json()["own"]] == ["", "C", "A", "B", "D"]


def test_ac8_own_view_per_person_default_by_owner(client, account):
    """MARK-2 AC-8: each person keeps their own view; who chose none sees the owner's default (rows unless set)."""
    other = make_account("anna")
    made = _make(client)
    _share(made["id"], other.id, "read")
    client.patch(f"/api/lists/{made['id']}", json={"default_view": "tiles"})
    with new_client(other) as second:
        assert second.get(f"/api/lists/{made['id']}").json()["view"] == "tiles"
        assert second.put(f"/api/lists/{made['id']}/view", json={"view": "rows"}).json()["view"] == "rows"
        assert second.get(f"/api/lists/{made['id']}").json()["view"] == "rows"
    assert client.get(f"/api/lists/{made['id']}").json()["view"] == "tiles"
    client.put(f"/api/lists/{made['id']}/view", json={"view": "rows"})
    client.patch(f"/api/lists/{made['id']}", json={"default_view": "rows"})
    with new_client(other) as second:
        assert second.get(f"/api/lists/{made['id']}").json()["own_view"] == "rows"
    assert _make(client, "Neu")["view"] == "rows"
    bad = client.put(f"/api/lists/{made['id']}/view", json={"view": "cards"})
    assert bad.status_code == 422


def test_ac10_head_names_shares_and_watch_default(client, account):
    """MARK-2 AC-10: a list names who else has it with which level, and its watcher default."""
    other = make_account("anna")
    made = _make(client, watch_defaults=[{"kind": "price", "every": "6h"}])
    _share(made["id"], other.id, "edit")
    seen = client.get(f"/api/lists/{made['id']}").json()
    assert [(row["name"], row["level"]) for row in seen["shared_with"]] == [("Anna", "edit")]
    assert seen["watch_defaults"][0]["kind"] == "price"


def test_ac11_all_entries_number(client, account):
    """MARK-2 AC-11: "Alle Einträge" carries the number MARK-3 reports for the account."""
    hook = lambda db, account_id: 23
    lists_service.ALL_ENTRIES.append(hook)
    try:
        assert client.get("/api/lists").json()["all_entries"] == 23
    finally:
        lists_service.ALL_ENTRIES.remove(hook)


def test_ec11_deleted_account_shared_lists_to_trash_unshared_go_with_it(client, account):
    """MARK-2 EC-11 (without a choice): a deleted account's shared lists go into the trash (gone for the others),
    come back with the account, and go for good with it; unshared lists go with the account."""
    owner = make_account("anna")
    other = make_account("bert")
    with new_client(owner) as theirs:
        shared = _make(theirs, "Geteilt")
        alone = _make(theirs, "Allein")
    _share(shared["id"], other.id, "edit")
    with new_client(other) as second:
        assert [row["id"] for row in second.get("/api/lists").json()["shared"]] == [shared["id"]]
    impact = client.get(f"/api/accounts/{owner.id}/impact").json()
    assert impact["lists"] == 3 and impact["shared"] == 1
    assert client.request("DELETE", f"/api/accounts/{owner.id}", json={"current_password": PASSWORD}).status_code \
        == 204
    with new_client(other) as second:
        assert second.get("/api/lists").json()["shared"] == []
        assert _code(second.get(f"/api/lists/{shared['id']}")) == "not_found"
    with SessionLocal() as db:
        row = db.get(BookmarkList, shared["id"])
        assert row is not None and row.deleted_at is not None and row.with_account
        assert db.get(BookmarkList, alone["id"]).deleted_at is None
    # Brought back: the shared list is there again.
    assert client.post(f"/api/accounts/{owner.id}/restore", json={"current_password": PASSWORD}).status_code == 200
    with new_client(other) as second:
        assert [row["id"] for row in second.get("/api/lists").json()["shared"]] == [shared["id"]]
    # Deleted again and gone for good: every list of the account goes.
    client.request("DELETE", f"/api/accounts/{owner.id}", json={"current_password": PASSWORD})
    from app.services.konten_store import KontenStore

    with SessionLocal() as db:
        store = KontenStore(db)
        store.purge_account(owner.id)
        store.commit()
    with SessionLocal() as db:
        assert db.scalars(select(BookmarkList).where(BookmarkList.owner_id == owner.id)).all() == []


def test_ec12_blocked_account_keeps_everything(client, account):
    """MARK-2 EC-12: a blocked account's shared lists stay unchanged for the others."""
    owner = make_account("anna")
    other = make_account("bert")
    with new_client(owner) as theirs:
        shared = _make(theirs, "Geteilt")
    _share(shared["id"], other.id, "read")
    assert client.post(f"/api/accounts/{owner.id}/block", json={"current_password": PASSWORD}).status_code == 204
    with new_client(other) as second:
        listed = second.get("/api/lists").json()["shared"]
        assert [row["id"] for row in listed] == [shared["id"]]


def test_ec9_second_window_sees_changes_on_reload(client, account):
    """MARK-2 EC-9: what one window makes, renames or reorders, another window of the same person gets on reload."""
    with new_client(account) as window:
        made = _make(client, "Neu")
        assert made["id"] in [row["id"] for row in window.get("/api/lists").json()["own"]]
        client.patch(f"/api/lists/{made['id']}", json={"name": "Anders"})
        assert "Anders" in [row["name"] for row in window.get("/api/lists").json()["own"]]


def test_lists_need_an_account():
    """MARK-2: the lists belong to accounts; without a session nothing is answered."""
    with new_client() as anonymous:
        assert anonymous.get("/api/lists").status_code == 401
