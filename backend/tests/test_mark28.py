"""MARK-28 Ziehen und eigene Reihenfolge, the server's side: the list's own order for everybody, moving one or several
entries, new ones on top from every way in, reading only, two at once, a long list, the trash, and the order in the
guest page, the export, the import and the MCP. Dragging itself is ``frontend/src/mark28.test.tsx`` and
``tests/test_mark28_browser.py``."""

from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import func, insert, select

from app.db import SessionLocal
from app.models_entries import Entry
from app.models_lists import BookmarkList

from .conftest import make_account, new_client
from .test_mark4 import _list, make_site
from .test_mark12 import _link, _open
from .test_mark15 import _read, _run
from .test_mark16 import _file, _made
from .test_mark17 import _key, _ok, _switch
from .test_mark26 import _share
from .test_mark27 import _made_entry


@pytest.fixture
def site():
    return make_site()


def _save(client, list_id: int, name: str) -> int:
    answer = client.post("/api/entries", json={"url": f"https://{name}.example/", "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def _custom(client, list_id: int, **extra) -> list[int]:
    answer = client.get("/api/entries", params={"list_id": list_id, "sort": "custom", "limit": 200, **extra})
    assert answer.status_code == 200, answer.text
    return [row["id"] for row in answer.json()["items"]]


def _place(client, list_id: int, ids: list[int], after: int | None):
    return client.post("/api/entries/order", json={"list_id": list_id, "ids": ids, "after": after})


def _filled(client, site, names: str = "a b c d e") -> tuple[int, dict[str, int]]:
    lst = _list(client, "Reise")["id"]
    return lst, {name: _save(client, lst, name) for name in names.split()}


def test_ac4_ac5_ac8_new_ones_on_top_and_a_move_stays_for_everybody(client, account, site):
    """MARK-28 AC-4, AC-5, AC-8: newest on top at first; moved, an entry stands there for the owner and for a person
    with "Lesen", after reloading too; the others keep their order."""
    lst, ids = _filled(client, site)
    assert _custom(client, lst) == [ids[name] for name in "edcba"]
    answer = _place(client, lst, [ids["a"]], ids["d"])
    assert answer.status_code == 200, answer.text
    assert _custom(client, lst) == [ids[name] for name in "edacb"]
    assert _place(client, lst, [ids["c"]], None).status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "cedab"]
    assert _place(client, lst, [ids["e"]], "end").status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "cdabe"]
    assert _place(client, lst, [ids["e"]], ids["c"]).status_code == 200
    reader = make_account("ben")
    _share(client, lst, reader.id, "read")
    with new_client(reader) as ben:
        assert _custom(ben, lst) == [ids[name] for name in "cedab"]
        refused = _place(ben, lst, [ids["a"]], None)
        assert refused.status_code == 403 and refused.json()["detail"]["code"] == "read_only"
    fresh = _save(client, lst, "f")
    assert _custom(client, lst) == [fresh] + [ids[name] for name in "cedab"]


def test_ac5_ec2_the_selection_moves_together_and_a_filter_keeps_the_hidden_in_place(client, account, site):
    """MARK-28 AC-5, EC-2: several entries move below one, in their order; ordering with a search keeps the others."""
    lst, ids = _filled(client, site)
    assert _place(client, lst, [ids["a"], ids["e"]], ids["c"]).status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "dceab"]
    assert _custom(client, lst, q="example") == [ids[name] for name in "dceab"]
    assert _place(client, lst, [ids["b"]], ids["d"]).status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "dbcea"]


def test_ec1_wrong_input_is_refused(client, account, site):
    """MARK-28 EC-1: nothing of the list, ``after`` among the moved ones, another's list, all sorts without a list."""
    lst, ids = _filled(client, site, "a b")
    other = _list(client, "Andere")["id"]
    elsewhere = _save(client, other, "x")
    assert _place(client, lst, [elsewhere], None).status_code == 404
    assert _place(client, lst, [ids["a"]], ids["a"]).status_code == 422
    assert _place(client, lst, [ids["a"]], elsewhere).status_code == 422
    assert _place(client, lst, ["a"], None).status_code == 422
    assert _place(client, lst, [ids["a"]], "top").status_code == 422
    assert _place(client, lst, [], None).status_code == 422
    assert client.get("/api/entries", params={"sort": "custom"}).status_code == 422
    stranger = make_account("eve")
    with new_client(stranger) as eve:
        assert _place(eve, lst, [ids["a"]], None).status_code == 404


def test_ac8_every_way_into_a_list_puts_the_entry_on_top(client, account, site):
    """MARK-28 AC-8: moving in, copying in, uploading and the bulk move put the entry on top."""
    lst, ids = _filled(client, site, "a b c")
    other = _list(client, "Andere")["id"]
    moved = _save(client, other, "m")
    assert client.post(f"/api/entries/{moved}/move", json={"list_id": lst}).status_code == 200
    assert _custom(client, lst)[0] == moved
    copied = _save(client, other, "k")
    made = client.post(f"/api/entries/{copied}/copy", json={"list_id": lst}).json()["id"]
    assert _custom(client, lst)[0] == made
    upload = _made_entry(client, list_id=str(lst))["id"]
    assert _custom(client, lst)[0] == upload
    many = [_save(client, other, "p"), _save(client, other, "q")]
    answer = client.post("/api/entries/bulk", json={"action": "move", "ids": many, "target": lst})
    assert answer.status_code == 200, answer.text
    assert set(_custom(client, lst)[:2]) == set(many)
    assert _custom(client, lst)[2:] == [upload, made, moved, ids["c"], ids["b"], ids["a"]]


def test_ec7_back_from_the_trash_at_its_old_place_or_on_top(client, account, site):
    """MARK-28 EC-7: back at the old place while both neighbours are there; with a neighbour gone, on top."""
    lst, ids = _filled(client, site)
    assert client.delete(f"/api/entries/{ids['c']}").status_code == 204
    assert client.post(f"/api/entries/{ids['c']}/restore").status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "edcba"]
    assert client.delete(f"/api/entries/{ids['c']}").status_code == 204
    assert client.delete(f"/api/entries/{ids['b']}").status_code == 204
    assert client.post(f"/api/entries/{ids['c']}/restore").status_code == 200
    assert _custom(client, lst) == [ids[name] for name in "ceda"]


def test_ec7_several_trashed_together_come_back_at_their_places_in_any_order(client, account, site):
    """MARK-28 EC-7 (finding 2): entries trashed in one go (the selection) and brought back, also one after the
    other in either order, stand where they stood."""
    lst, ids = _filled(client, site, "a b c d e f")
    before = _custom(client, lst)
    together = [ids["c"], ids["d"], ids["b"]]
    for order in (together, list(reversed(together))):
        answer = client.post("/api/entries/bulk", json={"action": "trash", "ids": together, "key": f"t{order[0]}"})
        assert answer.status_code == 200 and answer.json()["done"] == 3, answer.text
        for entry_id in order:
            assert client.post(f"/api/entries/{entry_id}/restore").status_code == 200
        assert _custom(client, lst) == before
    answer = client.post("/api/entries/bulk", json={"action": "trash", "ids": together, "key": "t-all"})
    assert answer.json()["done"] == 3
    back = client.post("/api/entries/bulk", json={"action": "restore", "ids": together, "key": "r-all"})
    assert back.json()["done"] == 3
    assert _custom(client, lst) == before


def test_ec3_two_at_once_lose_and_double_nothing(client, account, site):
    """MARK-28 EC-3: many moves at the same time: the list keeps every entry once."""
    lst, ids = _filled(client, site, "a b c d e f g h")
    order = list(ids.values())
    errors: list[str] = []

    def mover(step: int) -> None:
        with new_client(account) as mine:
            for index in range(10):
                moving = order[(index * step) % len(order)]
                after = order[(index * step + 3) % len(order)]
                answer = _place(mine, lst, [moving], after if after != moving else None)
                if answer.status_code != 200:
                    errors.append(answer.text)

    threads = [threading.Thread(target=mover, args=(step,)) for step in (1, 3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(_custom(client, lst)) == sorted(order)


def test_ec6_a_move_in_2000_entries_is_quick_and_writes_little(client, account, site):
    """MARK-28 EC-6: in a list of 2,000 entries a move takes under a second and gives one entry a new place."""
    lst = _list(client, "Viele")["id"]
    with SessionLocal() as db:
        db.execute(insert(Entry), [{"list_id": lst, "url": f"https://viele.example/{n}", "url_key": f"k{n}",
                                    "host": "viele.example", "position": float(n)} for n in range(2000)])
        db.commit()
        ids = list(db.scalars(select(Entry.id).where(Entry.list_id == lst).order_by(Entry.position)))
        before = dict(db.execute(select(Entry.id, Entry.position).where(Entry.list_id == lst)).all())
    started = time.monotonic()
    assert _place(client, lst, [ids[1500]], ids[10]).status_code == 200
    assert time.monotonic() - started < 1.0
    with SessionLocal() as db:
        after = dict(db.execute(select(Entry.id, Entry.position).where(Entry.list_id == lst)).all())
    assert [entry_id for entry_id in ids if before[entry_id] != after[entry_id]] == [ids[1500]]
    assert _custom(client, lst, limit=50)[:13] == ids[:11] + [ids[1500]] + [ids[11]]


def test_ec6_places_too_close_are_numbered_anew_once(client, account, site):
    """MARK-28 EC-6: entries saved in the same moment share a place; a move between them numbers the list anew."""
    lst = _list(client, "Gleich")["id"]
    with SessionLocal() as db:
        db.execute(insert(Entry), [{"list_id": lst, "url": f"https://g.example/{n}", "url_key": f"g{n}",
                                    "host": "g.example", "position": 5.0} for n in range(4)])
        db.commit()
    shown = _custom(client, lst)
    assert _place(client, lst, [shown[3]], shown[0]).status_code == 200
    assert _custom(client, lst) == [shown[0], shown[3], shown[1], shown[2]]
    for _round in range(60):
        now = _custom(client, lst)
        assert _place(client, lst, [now[2]], now[0]).status_code == 200
    assert len(set(_custom(client, lst))) == 4


def test_ac9_guest_mcp_export_and_import_keep_the_order(client, account, site):
    """MARK-28 AC-9: the guest page gets the order, MCP ``list_entries`` sorts by it, the ZIP carries the places and
    the import makes the same order again."""
    lst, ids = _filled(client, site, "a b c")
    assert _place(client, lst, [ids["a"]], None).status_code == 200
    wanted = [ids[name] for name in "acb"]
    token = _link(client, lst)
    page = _open(token).json()
    assert page["order"] == wanted
    _switch(client)
    secret = _key(client, right="read")["secret"]
    listed = _ok(secret, "list_entries", list_id=lst, sort="custom")
    assert [row["id"] for row in listed["entries"]] == wanted
    data = _file(client, _made(client, format="zip"))
    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"), watchers="none")
        assert done["state"] == "done", done
        with SessionLocal() as db:
            target = db.scalar(select(Entry.list_id).join(BookmarkList, BookmarkList.id == Entry.list_id)
                               .where(Entry.url == "https://a.example/", BookmarkList.owner_id == other.id))
            shown = _custom(ben, target)
            addresses = [db.get(Entry, entry_id).url for entry_id in shown]
    assert addresses == ["https://a.example/", "https://c.example/", "https://b.example/"]


def test_older_entries_get_places_in_the_order_newest_shows(client, account, site):
    """MARK-28: the step for a database of an older version numbers every list as "Neueste" shows it."""
    from app.db import engine
    from app.services import order

    lst, ids = _filled(client, site, "a b c")
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE entries SET position = 0")
        order._positions_for_older_entries(connection)
    assert _custom(client, lst) == [ids[name] for name in "cba"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entry).where(Entry.position == 0)) == 0
