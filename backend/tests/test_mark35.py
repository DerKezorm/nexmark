"""MARK-35 symbol and colour of an entry: the same palette and catalogue as a list's (finding T9), "" for none; changed
field by field over ``PATCH /api/entries/{id}`` and ``POST /api/entries/bulk`` (``look``), carried along by copying,
moving, the trash, the ZIP (export and import), a backup and the AI tools; shown to guests. The page's side is
``frontend/src/mark35.test.tsx``."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select, text

from app.db import MIGRATIONS, SessionLocal
from app.db import engine as db_engine
from app.models_entries import Entry
from app.models_lists import PALETTE
from app.models_notify import NotifyItem
from app.models_watch import WatchEvent
from app.services import backup_hooks, backups, bulk, entries
from app.services.symbols import SYMBOLS

from .conftest import make_account, new_client
from .test_mark3 import _code, _list, _save, _share
from .test_mark12 import _link, _open
from .test_mark13 import _connect, _ext
from .test_mark15 import _entries, _read, _run
from .test_mark16 import _file, _made
from .test_mark17 import _key, _ok, _refused, _switch
from .test_mark31 import _entry_link


def _saved(client, url: str, list_id: int | None = None, **extra) -> dict[str, Any]:
    answer = _save(client, url, list_id, **extra)
    assert answer.status_code == 201, answer.text
    return answer.json()


def _patch(client, entry_id: int, **body):
    return client.patch(f"/api/entries/{entry_id}", json=body)


def _look(entry_id: int) -> tuple[str, str]:
    with SessionLocal() as db:
        row = db.get(Entry, entry_id)
        assert row is not None
        return row.color, row.symbol


def _marked(entry_id: int, color: str, symbol: str) -> None:
    with SessionLocal() as db:
        row = db.get(Entry, entry_id)
        row.color, row.symbol = color, symbol
        db.commit()


# --- The fields and their check (AC-3, AC-12, EC-2, EC-4, EC-6, EC-8) ----------------------------------------------


def test_ac3_a_new_entry_carries_nothing_and_nothing_comes_from_the_list(client, account):
    """MARK-35 AC-3: without a choice an entry has no colour and no symbol, also in a list with both."""
    made = _list(client, "Reisen", color="red", symbol="plane")
    entry = _saved(client, "https://example.com/a", made["id"])
    assert entry["color"] == "" and entry["symbol"] == ""
    assert _look(entry["id"]) == ("", "")


def test_ac12_ec2_patch_changes_only_the_field_sent_and_refuses_what_is_not_known(client, account):
    """MARK-35 AC-12, EC-2: ``color`` or ``symbol`` alone changes only that field; a key of the palette, ``#rrggbb``
    (kept in lower case) and "" are colours, a symbol of the catalogue and "" are symbols; anything else is 422 and
    nothing changes, also not the title sent along."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"], title="Hotel", note="Zimmer 3", tags=["Urlaub"])
    answer = _patch(client, entry["id"], color="honey")
    assert answer.status_code == 200, answer.text
    shown = answer.json()
    assert (shown["color"], shown["symbol"], shown["title"], shown["note"], shown["tags"]) == \
        ("honey", "", "Hotel", "Zimmer 3", ["Urlaub"])
    assert _patch(client, entry["id"], symbol="star").json()["color"] == "honey"
    assert _look(entry["id"]) == ("honey", "star")
    assert _patch(client, entry["id"], color="#A1B2C3").json()["color"] == "#a1b2c3"
    for wrong in ("pink", "#fff", "#12345g", "rgb(1,2,3)", None, 5):
        refused = _patch(client, entry["id"], color=wrong, title="Anders")
        assert refused.status_code == 422, (wrong, refused.text)
    for wrong in ("unicorn-face", "Star", None, 3):
        refused = _patch(client, entry["id"], symbol=wrong, title="Anders")
        assert refused.status_code == 422, (wrong, refused.text)
    assert _look(entry["id"]) == ("#a1b2c3", "star")
    assert client.get(f"/api/entries/{entry['id']}").json()["title"] == "Hotel"
    cleared = _patch(client, entry["id"], color="", symbol="").json()
    assert (cleared["color"], cleared["symbol"]) == ("", "")


def test_ec6_every_colour_of_the_palette_and_every_symbol_of_the_catalogue_is_taken():
    """MARK-35 EC-6: the same palette and catalogue as the lists (``symbols.py`` follows the ui kit, MARK-2 AC-19)."""
    assert all(entries.clean_color(key) == key for key in PALETTE)
    assert all(entries.clean_symbol(name) == name for name in SYMBOLS)
    assert entries.clean_symbol("") == "" and entries.clean_color("") == ""
    # A colour stored before T9 reads as the palette's (as a list's).
    assert entries.clean_color("amber") == "honey"


def test_ac12_a_mark_is_no_change_of_the_page_and_sends_nothing(client, account):
    """MARK-35 AC-12: setting colour and symbol makes no "Neu geändert", no event of a watcher and no message."""
    made = _list(client, watch_defaults=[{"kind": "any", "every": "1d"}])
    entry = _saved(client, "https://example.com/a", made["id"])
    shown = _patch(client, entry["id"], color="red", symbol="flag").json()
    assert shown["changed"] is False
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(WatchEvent)) == 0
        assert db.scalar(select(func.count()).select_from(NotifyItem)) == 0
    page = client.get("/api/entries", params={"list_id": made["id"], "filter": "changed"}).json()
    assert page["items"] == []


def test_ec4_colour_and_title_by_two_people_both_stay_the_last_colour_wins(client, account):
    """MARK-35 EC-4: one changes the colour, the other the title: both stay; both change the colour: the last wins."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    ben = make_account("ben")
    _share(made["id"], ben.id, "edit")
    with new_client(ben) as other:
        assert _patch(client, entry["id"], color="blue").status_code == 200
        assert _patch(other, entry["id"], title="Von Ben").status_code == 200
        assert _patch(other, entry["id"], color="green").status_code == 200
    shown = client.get(f"/api/entries/{entry['id']}").json()
    assert (shown["title"], shown["color"]) == ("Von Ben", "green")


def test_review_b1_ec4_a_mark_by_someone_else_does_not_refuse_a_change_sent_with_seen(client, account):
    """MARK-35 review B1, EC-4: the entry page sends its changes with the ``updated_at`` it knew (``seen``). A colour
    or symbol set meanwhile by someone else (on the entry or several at once) leaves ``updated_at``, so the title and
    the note sent with the old ``seen`` are written (200) and both changes stay; a change of the content still
    refuses an old ``seen`` (409)."""
    from datetime import timedelta

    from app import clock

    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    ben = make_account("ben")
    _share(made["id"], ben.id, "edit")
    with new_client(ben) as other:
        seen = other.get(f"/api/entries/{entry['id']}").json()["updated_at"]
        clock.shift(timedelta(seconds=2))
        assert _patch(client, entry["id"], color="blue").status_code == 200
        clock.shift(timedelta(seconds=2))
        answer = _patch(other, entry["id"], title="Von Ben", seen=seen)
        assert answer.status_code == 200, answer.text
        seen = answer.json()["updated_at"]
        clock.shift(timedelta(seconds=2))
        assert client.post("/api/entries/bulk", json={"action": "look", "ids": [entry["id"]],
                                                      "symbol": "heart"}).status_code == 200
        clock.shift(timedelta(seconds=2))
        assert _patch(other, entry["id"], note="Notiz von Ben", seen=seen).status_code == 200
        clock.shift(timedelta(seconds=2))
        assert _patch(client, entry["id"], title="Von Anna").status_code == 200
        refused = _patch(other, entry["id"], note="zu spät", seen=seen)
        assert refused.status_code == 409 and _code(refused) == "entry_changed"
    shown = client.get(f"/api/entries/{entry['id']}").json()
    assert (shown["title"], shown["note"], shown["color"], shown["symbol"]) == ("Von Anna", "Notiz von Ben", "blue",
                                                                                 "heart")


def test_review_b2_the_symbol_is_at_most_32_characters_everywhere(client, account):
    """MARK-35 review B2: the symbol takes at most 32 characters on every way in, as the column and the MCP schema."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    long = "a" * 33
    assert _patch(client, entry["id"], symbol=long).status_code == 422
    assert _save(client, "https://example.com/b", made["id"], symbol=long).status_code == 422
    answer = client.post("/api/entries/bulk", json={"action": "look", "ids": [entry["id"]], "symbol": long})
    assert answer.status_code == 422
    from app.routers.entries import BulkIn, EntryChange, EntryIn

    for model in (EntryIn, EntryChange, BulkIn):
        assert any(getattr(each, "max_length", None) == 32 for each in model.model_fields["symbol"].metadata)


def test_ec8_an_update_from_before_adds_both_empty_without_moving_content(client, account):
    """MARK-35 EC-8: a database from before this change gets both columns, every entry there carries nothing; no
    migration of content runs for them."""
    from app import db as db_module

    made = _list(client)
    old = _saved(client, "https://example.com/old", made["id"])
    with db_engine.begin() as connection:
        connection.execute(text('ALTER TABLE "entries" DROP COLUMN "color"'))
        connection.execute(text('ALTER TABLE "entries" DROP COLUMN "symbol"'))
    db_module.init_db()
    columns = {row[1] for row in db_engine.connect().execute(text("PRAGMA table_info(entries)")).all()}
    assert {"color", "symbol"} <= columns
    assert "entries.color" not in MIGRATIONS and "entries.symbol" not in MIGRATIONS
    assert _look(old["id"]) == ("", "")
    shown = client.get(f"/api/entries/{old['id']}").json()
    assert (shown["color"], shown["symbol"]) == ("", "")


# --- Rights (EC-1) ---------------------------------------------------------------------------------------------------


def test_ec1_read_and_the_extensions_key_may_not_change_it_everybody_sees_it(client, account):
    """MARK-35 EC-1: "Lesen" gets 403 and nothing changes, "Bearbeiten" may; the browser extension's key gets 403
    ``extension_scope`` for colour and symbol, its other changes still go; everybody with access sees the mark."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    _patch(client, entry["id"], color="violet", symbol="heart")
    reader, editor = make_account("rita"), make_account("eddi")
    other = _list(client, "Geteilt")
    shared = _saved(client, "https://example.com/b", other["id"])
    _share(made["id"], reader.id, "read")
    _share(other["id"], editor.id, "edit")
    with new_client(reader) as rita:
        seen = rita.get(f"/api/entries/{entry['id']}").json()
        assert (seen["color"], seen["symbol"]) == ("violet", "heart")
        refused = _patch(rita, entry["id"], color="red")
        assert refused.status_code == 403 and _code(refused) == "read_only"
    with new_client(editor) as eddi:
        assert _patch(eddi, shared["id"], symbol="star").status_code == 200
    assert _look(entry["id"]) == ("violet", "heart")
    assert _look(shared["id"]) == ("", "star")
    token, _answer = _connect(client)
    with _ext(token) as ext:
        for body in ({"color": "red"}, {"symbol": "flag"}, {"title": "X", "color": ""}):
            refused = ext.patch(f"/api/entries/{entry['id']}", json=body)
            assert refused.status_code == 403 and _code(refused) == "extension_scope", body
        assert ext.patch(f"/api/entries/{entry['id']}", json={"title": "Von der Erweiterung"}).status_code == 200
    assert _look(entry["id"]) == ("violet", "heart")


# --- Copying, moving, the trash (AC-8, EC-5) -------------------------------------------------------------------------


def test_ac8_ec5_copy_move_and_the_trash_keep_the_mark(client, account):
    """MARK-35 AC-8, EC-5: a copy carries the same colour and symbol, a moved entry keeps them, an entry back from the
    trash carries them again."""
    source, target, third = _list(client, "A"), _list(client, "B"), _list(client, "C")
    entry = _saved(client, "https://example.com/a", source["id"])
    _patch(client, entry["id"], color="#123456", symbol="plane")
    copy = client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": target["id"]})
    assert copy.status_code == 201, copy.text
    assert (copy.json()["color"], copy.json()["symbol"]) == ("#123456", "plane")
    moved = client.post(f"/api/entries/{entry['id']}/move", json={"list_id": third["id"]})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["color"], moved.json()["symbol"]) == ("#123456", "plane")
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    back = client.post(f"/api/entries/{entry['id']}/restore")
    assert back.status_code == 200, back.text
    assert (back.json()["color"], back.json()["symbol"]) == ("#123456", "plane")


# --- Several at once (AC-6) ------------------------------------------------------------------------------------------


def test_ac6_several_at_once_with_reasons_for_the_rest(client, account):
    """MARK-35 AC-6: ``look`` sets what is given on every entry the account may edit; "Lesen" and gone are skipped with
    their reason; a colour alone leaves the symbols; a wrong colour or nothing given refuses before anything changes;
    at most 1,000 (MARK-19)."""
    own = _list(client, "Eigen")
    a = _saved(client, "https://example.com/a", own["id"])["id"]
    b = _saved(client, "https://example.com/b", own["id"])["id"]
    _patch(client, b, symbol="flag")
    ben = make_account("ben")
    with new_client(ben) as other:
        edit, read = _list(other, "Bens Reise"), _list(other, "Bens Bücher")
        _share(edit["id"], account.id, "edit")
        _share(read["id"], account.id, "read")
        in_edit = _saved(other, "https://example.com/c", edit["id"])["id"]
        in_read = _saved(other, "https://example.com/d", read["id"])["id"]
    answer = client.post("/api/entries/bulk", json={"action": "look", "ids": [a, b, in_edit, in_read, 999999],
                                                    "color": "teal", "symbol": "star"})
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["done"] == 3 and found["ids"] == [a, b, in_edit]
    assert found["skipped"] == {"read_only": [in_read], "gone": [999999]}
    assert _look(a) == _look(b) == _look(in_edit) == ("teal", "star")
    assert _look(in_read) == ("", "")
    only = client.post("/api/entries/bulk", json={"action": "look", "ids": [a, b], "color": ""}).json()
    assert only["done"] == 2 and _look(a) == ("", "star") and _look(b) == ("", "star")
    for body in ({"color": "pink"}, {"symbol": "unicorn-face"}, {}):
        refused = client.post("/api/entries/bulk", json={"action": "look", "ids": [a, b], **body})
        assert refused.status_code == 422, (body, refused.text)
    assert _look(a) == ("", "star")
    too_many = client.post("/api/entries/bulk", json={"action": "look", "ids": list(range(1, bulk.MOST + 2)),
                                                      "color": "red"})
    assert too_many.status_code == 422


# --- ZIP, backup (AC-9, AC-10, EC-3) ---------------------------------------------------------------------------------


def _rewritten(data: bytes, change) -> bytes:
    """The ZIP with its manifest changed by ``change``, every other member as it was."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            body = source.read(name)
            if name == "nexmark.json":
                manifest = json.loads(body)
                change(manifest)
                body = json.dumps(manifest).encode("utf-8")
            target.writestr(name, body)
    return out.getvalue()


def test_ac9_the_zip_carries_colour_and_symbol_and_the_import_takes_them(client, account):
    """MARK-35 AC-9: every entry in the ZIP has ``color`` and ``symbol`` ("" without a choice); the import of the own ZIP
    in another account takes both."""
    made = _list(client, "Reisen")
    marked = _saved(client, "https://example.com/hotel", made["id"])
    plain = _saved(client, "https://example.com/plain", made["id"])
    _patch(client, marked["id"], color="#a1b2c3", symbol="plane")
    data = _file(client, _made(client, format="zip"))
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("nexmark.json"))
    shown = {each["url"]: (each["color"], each["symbol"]) for each in manifest["entries"]}
    assert shown == {"https://example.com/hotel": ("#a1b2c3", "plane"), plain["url"]: ("", "")}
    other = make_account("ben")
    with new_client(other) as ben:
        job = _read(ben, "nexmark", data, "nexmark.zip")
        done = _run(ben, job)
        assert done["state"] == "done", done
        rows = {row.url: (row.color, row.symbol) for row in _entries(other.id)}
    assert rows == {"https://example.com/hotel": ("#a1b2c3", "plane"), "https://example.com/plain": ("", "")}


def test_ec3_an_unknown_colour_or_symbol_from_elsewhere_becomes_none_the_rest_arrives(client, account):
    """MARK-35 EC-3: a ZIP with a colour and a symbol nexmark does not know: the entry comes without them, with its
    title and note; a colour stored before T9 reads as the palette's."""
    made = _list(client, "Reisen")
    one = _saved(client, "https://example.com/one", made["id"], title="Eins", note="Notiz")
    _saved(client, "https://example.com/two", made["id"])
    _patch(client, one["id"], color="red", symbol="star")
    data = _file(client, _made(client, format="zip"))

    def strange(manifest: dict[str, Any]) -> None:
        for each in manifest["entries"]:
            if each["url"].endswith("/one"):
                each["color"], each["symbol"] = "mauve", "unicorn-face"
            else:
                each["color"], each["symbol"] = "amber", 42

    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", _rewritten(data, strange), "nexmark.zip"), notes=True)
        assert done["state"] == "done" and done["result"]["entries"] == 2, done
        rows = {row.url: row for row in _entries(other.id)}
    first, second = rows["https://example.com/one"], rows["https://example.com/two"]
    assert (first.color, first.symbol, first.own_title, first.note) == ("", "", "Eins", "Notiz")
    assert (second.color, second.symbol) == ("honey", "")


def test_ac10_a_backup_brings_back_every_mark(client, operator, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """MARK-35 AC-10: restored on another data folder, every entry carries its colour and symbol again."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    bare = _saved(client, "https://example.com/b", made["id"])
    _patch(client, entry["id"], color="#0a0b0c", symbol="gem")
    backup = backups.create(kind=backups.MANUAL)
    _patch(client, entry["id"], color="", symbol="")
    new = tmp_path / "new-server"
    new.mkdir()
    settings = SimpleNamespace(database_path=new / "nexmark.db", data_dir=new, archive_dir=new / "archive")
    monkeypatch.setattr(backup_hooks, "get_settings", lambda: settings)
    pending = tmp_path / "pending"
    pending.mkdir()
    hooks = backup_hooks.NexmarkHooks()
    hooks.unpack(backups.folder() / backup.name, pending)
    hooks.apply(pending)
    with sqlite3.connect(new / "nexmark.db") as connection:
        found = {row[0]: (row[1], row[2]) for row in connection.execute(
            "SELECT id, color, symbol FROM entries").fetchall()}
    assert found == {entry["id"]: ("#0a0b0c", "gem"), bare["id"]: ("", "")}


# --- Guests (AC-7) ---------------------------------------------------------------------------------------------------


def test_ac7_guests_of_the_list_and_of_the_entry_see_the_mark(client, account):
    """MARK-35 AC-7: the guest page of the list and that of one entry give colour and symbol per entry."""
    made = _list(client)
    entry = _saved(client, "https://example.com/a", made["id"])
    _saved(client, "https://example.com/b", made["id"])
    _patch(client, entry["id"], color="berry", symbol="gift")
    listed = _open(_link(client, made["id"])).json()
    shown = {each["url"]: (each["color"], each["symbol"]) for each in listed["entries"]}
    assert shown == {"https://example.com/a": ("berry", "gift"), "https://example.com/b": ("", "")}
    alone = _open(_entry_link(client, entry["id"])).json()
    assert (alone["entry"]["color"], alone["entry"]["symbol"]) == ("berry", "gift")


# --- Where the page shows it (AC-2) ----------------------------------------------------------------------------------


def test_ac2_all_entries_the_search_and_the_home_page_give_the_mark(client, account):
    """MARK-35 AC-2: "Alle Einträge", the search and the pinned entries of the home page give colour and symbol."""
    made = _list(client)
    entry = _saved(client, "https://example.com/zebra", made["id"])
    _patch(client, entry["id"], color="lime", symbol="star")
    every = client.get("/api/entries").json()["items"]
    assert [(row["color"], row["symbol"]) for row in every] == [("lime", "star")]
    hits = client.get("/api/search", params={"q": "zebra"}).json()["items"]
    assert [(hit["entry"]["color"], hit["entry"]["symbol"]) for hit in hits] == [("lime", "star")]
    assert client.put(f"/api/entries/{entry['id']}/pin").status_code in (200, 204)
    home = client.get("/api/home").json()
    pinned = next(section for section in home["sections"] if section["key"] == "pinned")
    assert [(row["color"], row["symbol"]) for row in pinned["items"]] == [("lime", "star")]


# --- The AI tools (AC-11) --------------------------------------------------------------------------------------------


@pytest.fixture
def writer(client, account) -> str:
    _switch(client)
    return _key(client)["secret"]


def test_ac11_the_tools_read_and_set_colour_and_symbol(client, account, writer):
    """MARK-35 AC-11, EC-2: list_entries, read_entry and search give ``color`` and ``symbol``; save_entry and update_entry
    take both as new optional fields, with the origin of the change; a wrong value is refused and changes nothing;
    in a list shared for reading the tool says why not."""
    made = _list(client)
    saved = _ok(writer, "save_entry", url="https://example.com/zebra", list_id=made["id"], color="sky",
                symbol="ticket")
    entry_id = saved["entry"]["id"]
    assert (saved["entry"]["color"], saved["entry"]["symbol"]) == ("sky", "ticket")
    plain = _ok(writer, "save_entry", url="https://example.com/plain", list_id=made["id"])
    assert (plain["entry"]["color"], plain["entry"]["symbol"]) == ("", "")
    listed = _ok(writer, "list_entries", list_id=made["id"])["entries"]
    assert {row["id"]: (row["color"], row["symbol"]) for row in listed}[entry_id] == ("sky", "ticket")
    read = _ok(writer, "read_entry", entry_id=entry_id)
    assert (read["color"], read["symbol"]) == ("sky", "ticket")
    found = _ok(writer, "search", query="zebra")["results"]
    assert [(hit["entry"]["color"], hit["entry"]["symbol"]) for hit in found] == [("sky", "ticket")]
    changed = _ok(writer, "update_entry", entry_id=entry_id, color="#ffffff", symbol="")
    assert (changed["entry"]["color"], changed["entry"]["symbol"]) == ("#ffffff", "")
    assert changed["entry"]["last_changed_by"]
    with SessionLocal() as db:
        assert db.get(Entry, entry_id).changed_via["key"] == "Notebook"
    assert "not valid" in _refused(writer, "update_entry", entry_id=entry_id, color="pink", title="Anders")
    assert "not valid" in _refused(writer, "update_entry", entry_id=entry_id, symbol="unicorn-face")
    _refused(writer, "save_entry", url="https://example.com/new", list_id=made["id"], color="pink")
    assert _look(entry_id) == ("#ffffff", "")
    assert all(row.url != "https://example.com/new" for row in _entries(account.id))
    ben = make_account("ben")
    with new_client(ben) as other:
        theirs = _list(other, "Bens Bücher")
        _share(theirs["id"], account.id, "read")
        foreign = _saved(other, "https://example.com/b", theirs["id"])
    _refused(writer, "update_entry", entry_id=foreign["id"], color="red")
    assert _look(foreign["id"]) == ("", "")
