"""MARK-33 more views: masonry beside rows and tiles (a list's default view, the own view per person, "Alle Einträge" per
account), the number of columns of tiles and masonry per account and size of the window (``auto`` or 1 to 2 / 4 / 6),
the fields of a row or card per account (title always on), the shape of the preview with every row, the default view
in the ZIP, the account's settings in the backup. The page's side is ``frontend/src/mark33.test.tsx``, the real
browser ``test_mark33_browser.py``."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from app.db import SessionLocal
from app.models import Account
from app.models_entries import Entry
from app.services import archive, backup_hooks, backups, display

from .conftest import make_account, new_client
from .test_mark3 import _code, _list, _save, _share
from .test_mark15 import _read, _run
from .test_mark16 import _file, _made
from .test_mark35 import _rewritten

DEFAULT_FIELDS = {"image": True, "symbol": True, "title": True, "site": True, "description": False, "tags": True,
                  "list": True, "date": False, "watch": True}
AUTO = {"phone": "auto", "tablet": "auto", "desktop": "auto"}


def _display(client) -> dict[str, Any]:
    answer = client.get("/api/me/display")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _put(client, **body):
    return client.put("/api/me/display", json=body)


def _made_list(client, name: str, view: str | None = None) -> dict[str, Any]:
    """A list with one entry (an import takes no empty ZIP), with ``view`` as its default view."""
    made = _list(client, name)
    if view is not None:
        assert client.patch(f"/api/lists/{made['id']}", json={"default_view": view}).status_code == 200
    assert _save(client, f"https://example.com/{name.lower()}", made["id"]).status_code == 201
    return made


def _view(client, list_id: int) -> dict[str, Any]:
    [row] = [row for section in client.get("/api/lists").json().values() if isinstance(section, list)
             for row in section if isinstance(row, dict) and row.get("id") == list_id]
    return row


# --- Views of a list (AC-1, AC-2, EC-6) -----------------------------------------------------------------------------


def test_ac1_masonry_is_the_own_view_of_one_person_and_holds_in_every_browser(client, account):
    """MARK-33 AC-1: a person choosing masonry sees the list so, in another browser of the account as well; the others
    keep their own view (MARK-2 AC-8)."""
    made = _list(client, "Rezepte")
    anna = make_account("anna")
    _share(made["id"], anna.id, "edit")
    with new_client(anna) as other:
        assert other.put(f"/api/lists/{made['id']}/view", json={"view": "tiles"}).status_code == 200
    chosen = client.put(f"/api/lists/{made['id']}/view", json={"view": "masonry"})
    assert chosen.status_code == 200, chosen.text
    assert (chosen.json()["own_view"], chosen.json()["view"]) == ("masonry", "masonry")
    with new_client(account) as second:
        assert _view(second, made["id"])["view"] == "masonry"
    with new_client(anna) as other:
        assert _view(other, made["id"])["view"] == "tiles"
    assert client.put(f"/api/lists/{made['id']}/view", json={"view": ""}).json()["view"] == "rows"


def test_ac2_only_the_owner_sets_masonry_as_the_default_view_and_it_counts_for_who_chose_none(client, account):
    """MARK-33 AC-2: the owner saves masonry as the default view; everybody without an own choice sees it, "Bearbeiten"
    and "Lesen" cannot change it; ``default_view`` knows rows, tiles and masonry."""
    made = _list(client, "Inspiration")
    anna, ben = make_account("anna"), make_account("ben")
    _share(made["id"], anna.id, "edit")
    _share(made["id"], ben.id, "read")
    for view in ("tiles", "rows", "masonry"):
        answer = client.patch(f"/api/lists/{made['id']}", json={"default_view": view})
        assert answer.status_code == 200, answer.text
        assert answer.json()["default_view"] == view
    with new_client(anna) as other:
        assert _view(other, made["id"])["view"] == "masonry"
        refused = other.patch(f"/api/lists/{made['id']}", json={"default_view": "rows"})
        assert refused.status_code == 403
    with new_client(ben) as other:
        assert _view(other, made["id"])["view"] == "masonry"
        assert other.patch(f"/api/lists/{made['id']}", json={"default_view": "tiles"}).status_code == 403
    assert _view(client, made["id"])["default_view"] == "masonry"


def test_ec6_an_unknown_view_of_a_list_is_refused(client, account):
    """MARK-33 EC-6: ``columns`` or anything else as a list's view or default view: 422, nothing changes."""
    made = _list(client, "Reisen")
    for wrong in ("columns", "kanban", "Masonry", "table"):
        own = client.put(f"/api/lists/{made['id']}/view", json={"view": wrong})
        assert own.status_code == 422, wrong
        default = client.patch(f"/api/lists/{made['id']}", json={"default_view": wrong})
        assert default.status_code == 422, wrong
        assert _code(default) == "invalid_input"
    row = _view(client, made["id"])
    assert (row["default_view"], row["own_view"], row["view"]) == ("rows", "", "rows")


# --- The account's settings (AC-3, AC-6, AC-7, AC-9, AC-10, EC-6, EC-9) ---------------------------------------------


def test_ec9_an_account_from_before_sees_what_it_always_saw(client, account):
    """MARK-33 EC-9: without settings (and with the preferences of other features) "Alle Einträge" is rows, every
    column count automatic, the fields as rows and tiles showed them; a list keeps its view."""
    made = _made_list(client, "Alt", "tiles")
    with SessionLocal() as db:
        row = db.get(Account, account.id)
        row.preferences = {"click": "reader", "zone": "Europe/Berlin"}
        db.commit()
    assert _display(client) == {"all_view": "rows", "columns": {"tiles": AUTO, "masonry": AUTO},
                                "fields": DEFAULT_FIELDS}
    assert _view(client, made["id"])["view"] == "tiles"
    assert _put(client, all_view="tiles").status_code == 200
    with SessionLocal() as db:
        prefs = db.get(Account, account.id).preferences
    assert prefs["click"] == "reader" and prefs["zone"] == "Europe/Berlin"


def test_ac3_all_entries_keep_their_view_per_account(client, account):
    """MARK-33 AC-3: "Alle Einträge" starts with rows; a view chosen there holds for the account in another browser
    and is the account's alone."""
    assert _display(client)["all_view"] == "rows"
    for view in ("masonry", "tiles", "rows", "masonry"):
        answer = _put(client, all_view=view)
        assert answer.status_code == 200, answer.text
        assert answer.json()["all_view"] == view
    with new_client(account) as second:
        assert _display(second)["all_view"] == "masonry"
    with new_client(make_account("anna")) as other:
        assert _display(other)["all_view"] == "rows"


def test_ac6_columns_per_view_and_size_leave_the_others_alone(client, account):
    """MARK-33 AC-6: a number for masonry on the desktop changes only that; tiles and the other sizes keep their
    choice; another browser of the account gets it."""
    assert _put(client, columns={"tiles": {"phone": 2}}).status_code == 200
    answer = _put(client, columns={"masonry": {"desktop": 5}})
    assert answer.status_code == 200, answer.text
    columns = answer.json()["columns"]
    assert columns == {"tiles": {**AUTO, "phone": 2}, "masonry": {**AUTO, "desktop": 5}}
    back = _put(client, columns={"masonry": {"desktop": "auto", "tablet": 4}}).json()["columns"]
    assert back == {"tiles": {**AUTO, "phone": 2}, "masonry": {**AUTO, "tablet": 4}}
    with new_client(account) as second:
        assert _display(second)["columns"] == back


def test_ac7_the_server_takes_auto_or_one_to_the_most_of_the_size(client, account):
    """MARK-33 AC-7, EC-6: phone 2, tablet 4, desktop 6 at most, each with ``auto``; 0, 7, above the size's most, a
    text number, true, an unknown size or view: 422, nothing kept."""
    for size, most in (("phone", 2), ("tablet", 4), ("desktop", 6)):
        for value in range(1, most + 1):
            assert _put(client, columns={"tiles": {size: value}}).status_code == 200, (size, value)
        assert _put(client, columns={"masonry": {size: "auto"}}).status_code == 200
        too_many = _put(client, columns={"masonry": {size: most + 1}})
        assert too_many.status_code == 422, size
        assert _code(too_many) == "invalid_input"
    before = _display(client)["columns"]
    for wrong in ({"tiles": {"desktop": 0}}, {"tiles": {"desktop": 7}}, {"masonry": {"phone": 3}},
                  {"tiles": {"desktop": "2"}}, {"tiles": {"desktop": True}}, {"tiles": {"desktop": 2.0}},
                  {"tiles": {"tv": 2}}, {"rows": {"desktop": 2}}, {"columns": {"desktop": 2}},
                  {"tiles": 2}, {"tiles": {"desktop": None}}):
        assert _put(client, columns=wrong).status_code == 422, wrong
    assert _put(client, columns=[1, 2]).status_code == 422
    assert _display(client)["columns"] == before


def test_ac9_ac10_fields_per_account_with_the_title_always_on(client, account):
    """MARK-33 AC-9, AC-10: all fields but description and date on by default; a change holds in every browser of the
    account and leaves the other fields; the title cannot go, an unknown field is refused."""
    assert _display(client)["fields"] == DEFAULT_FIELDS
    answer = _put(client, fields={"tags": False, "date": True, "description": True})
    assert answer.status_code == 200, answer.text
    assert answer.json()["fields"] == {**DEFAULT_FIELDS, "tags": False, "date": True, "description": True}
    assert _put(client, fields={"image": False, "title": True}).json()["fields"]["tags"] is False
    with new_client(account) as second:
        assert _display(second)["fields"] == {**DEFAULT_FIELDS, "tags": False, "date": True, "description": True,
                                              "image": False}
    for wrong in ({"title": False}, {"price": True}, {"tags": "no"}, {"tags": 0}, {"Tags": False}):
        refused = _put(client, fields=wrong)
        assert refused.status_code == 422, wrong
    assert _put(client, fields=["tags"]).status_code == 422
    assert _display(client)["fields"]["title"] is True


def test_ec6_unknown_parts_and_views_are_refused_and_stored_junk_reads_as_the_default(client, account):
    """MARK-33 EC-6: an unknown view of "Alle Einträge" or an unknown part of the settings: 422; a stored value the
    page does not know (a newer or broken one) reads as rows, automatic, the default field."""
    for wrong in ("columns", "", None, 3):
        assert _put(client, all_view=wrong).status_code == 422, wrong
    assert _put(client, layout="grid").status_code == 422
    assert _put(client, all_view="tiles", columns={"tiles": {"desktop": 9}}).status_code == 422
    assert _display(client)["all_view"] == "rows"
    with SessionLocal() as db:
        row = db.get(Account, account.id)
        row.preferences = {"display": {"all_view": "kanban", "columns": {"tiles": {"desktop": 9, "phone": 2},
                                                                        "masonry": "x"},
                                       "fields": {"title": False, "tags": "no", "date": True, "price": True}}}
        db.commit()
    assert _display(client) == {"all_view": "rows", "columns": {"tiles": {**AUTO, "phone": 2}, "masonry": AUTO},
                                "fields": {**DEFAULT_FIELDS, "date": True}}


# --- The shape of the preview (AC-5) --------------------------------------------------------------------------------


def _picture(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (40, 90, 160)).save(out, "PNG")
    return out.getvalue()


def _preview(entry_id: int, width: int, height: int) -> None:
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        assert archive.write_preview(entry, _picture(width, height))
        db.commit()


def _rows(client, list_id: int) -> dict[int, dict[str, Any]]:
    answer = client.get("/api/entries", params={"list_id": list_id})
    assert answer.status_code == 200, answer.text
    return {row["id"]: row for row in answer.json()["items"]}


def test_ac5_every_row_carries_the_shape_of_its_preview(client, account):
    """MARK-33 AC-5: a row with a preview says its height by width, so the page keeps the room before the picture
    loads; a row without one says nothing; a new preview brings its new shape."""
    display.forget_ratios()
    made = _list(client, "Bilder")
    wide = _save(client, "https://example.com/wide", made["id"]).json()
    tall = _save(client, "https://example.com/tall", made["id"]).json()
    bare = _save(client, "https://example.com/bare", made["id"]).json()
    _preview(wide["id"], 1280, 800)
    _preview(tall["id"], 300, 1500)
    rows = _rows(client, made["id"])
    assert rows[wide["id"]]["preview_ratio"] == pytest.approx(0.625, abs=0.01)
    assert rows[tall["id"]]["preview_ratio"] == pytest.approx(5.0, abs=0.01)
    assert "preview_ratio" not in rows[bare["id"]]
    _preview(wide["id"], 300, 600)
    assert _rows(client, made["id"])[wide["id"]]["preview_ratio"] == pytest.approx(4 / 3, abs=0.01)
    single = client.get(f"/api/entries/{tall['id']}").json()
    assert single["preview_ratio"] == pytest.approx(5.0, abs=0.01)


def test_ac5_a_preview_that_cannot_be_read_says_no_shape(client, account):
    """MARK-33 AC-5: a preview file gone or broken gives no shape; the row still comes."""
    display.forget_ratios()
    made = _list(client, "Bilder")
    entry = _save(client, "https://example.com/gone", made["id"]).json()
    _preview(entry["id"], 640, 400)
    (archive.entry_dir(entry["id"]) / archive.PREVIEW).write_bytes(b"not a picture")
    display.forget_ratios()
    assert _rows(client, made["id"])[entry["id"]]["preview_ratio"] is None


# --- ZIP and backup (AC-13) -----------------------------------------------------------------------------------------


def test_ac13_the_zip_carries_the_default_view_and_the_import_takes_it(client, account):
    """MARK-33 AC-13: every list in the ZIP has its ``default_view``; the import of the own ZIP takes it. The account's
    columns and fields are not in the ZIP."""
    _made_list(client, "Rezepte", "masonry")
    _made_list(client, "Werkzeug", "tiles")
    _made_list(client, "Notizen")
    assert _put(client, all_view="masonry", columns={"masonry": {"desktop": 6}}, fields={"tags": False}).status_code \
        == 200
    data = _file(client, _made(client, format="zip"))
    raw = zipfile.ZipFile(io.BytesIO(data)).read("nexmark.json")
    manifest = json.loads(raw)
    shown = {each["name"]: each["default_view"] for each in manifest["lists"]}
    assert shown == {"": "rows", "Rezepte": "masonry", "Werkzeug": "tiles", "Notizen": "rows"}
    assert b"columns" not in raw and b"all_view" not in raw and "display" not in manifest
    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"))
        assert done["state"] == "done", done
        views = {row["name"]: row["default_view"] for row in ben.get("/api/lists").json()["own"]}
        assert _display(ben)["all_view"] == "rows"
    assert {name: views[name] for name in ("Rezepte", "Werkzeug", "Notizen")} == \
        {"Rezepte": "masonry", "Werkzeug": "tiles", "Notizen": "rows"}


def test_ec6_an_unknown_default_view_from_a_strange_zip_becomes_rows(client, account):
    """MARK-33 EC-6: ``columns``, a number or nothing as a list's view in a ZIP: the list comes as rows."""
    _made_list(client, "Eins", "masonry")
    _made_list(client, "Zwei", "tiles")
    _made_list(client, "Drei", "tiles")
    data = _file(client, _made(client, format="zip"))

    def strange(manifest: dict[str, Any]) -> None:
        for each in manifest["lists"]:
            if each["name"] == "Eins":
                each["default_view"] = "columns"
            elif each["name"] == "Zwei":
                each["default_view"] = 3
            else:
                each.pop("default_view")

    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", _rewritten(data, strange), "nexmark.zip"))
        assert done["state"] == "done", done
        views = {row["name"]: row["default_view"] for row in ben.get("/api/lists").json()["own"]}
    assert {name: views[name] for name in ("Eins", "Zwei", "Drei")} == {"Eins": "rows", "Zwei": "rows", "Drei": "rows"}


def test_ac13_a_backup_brings_back_the_settings_of_the_account(client, operator, monkeypatch: pytest.MonkeyPatch,
                                                                tmp_path: Path):
    """MARK-33 AC-13: columns, fields and the view of "Alle Einträge" are the account's settings and come back with a
    backup."""
    assert _put(client, all_view="masonry", columns={"tiles": {"tablet": 3}}, fields={"date": True}).status_code == 200
    backup = backups.create(kind=backups.MANUAL)
    assert _put(client, all_view="rows").status_code == 200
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
        [(raw,)] = connection.execute("SELECT preferences FROM accounts WHERE id = ?", (operator.id,)).fetchall()
    kept = json.loads(raw)["display"]
    assert kept == {"all_view": "masonry", "columns": {"tiles": {"tablet": 3}}, "fields": {"date": True}}
