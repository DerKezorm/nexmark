"""MARK-22 Unterlisten: lists in lists, the tree in the sidebar, hanging lists elsewhere, and what sharing, the link
for guests, the trash, export, import and MCP make of it."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import timedelta

from app import clock
from app.db import SessionLocal
from app.models import Account
from app.models_lists import BookmarkList
from app.services import lists as lists_service
from app.services import transfer_worker
from tests.conftest import PASSWORD, make_account, new_client
from tests.test_mark17 import _key, _ok, _refused, _switch


def _make(client, name: str, parent: int | None = None) -> dict:
    body: dict = {"name": name}
    if parent is not None:
        body["parent_id"] = parent
    answer = client.post("/api/lists", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int) -> dict:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _own(client) -> list[dict]:
    return client.get("/api/lists").json()["own"]


def _hang(client, list_id: int, parent: int | None, before: int | None = None):
    body: dict = {"parent": parent}
    if before is not None:
        body["before"] = before
    return client.put(f"/api/lists/{list_id}/parent", json=body)


def test_ac1_a_new_list_below_an_own_list_with_its_path(client, account):
    """MARK-22 AC-1, AC-5: "Neue Unterliste" makes the list below the chosen one; the owner sees the path above it."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    rome = _make(client, "Rom", italy["id"])
    assert (italy["parent_id"], italy["path"], italy["depth"]) == (travel["id"], ["Reisen"], 2)
    assert (rome["parent_id"], rome["path"], rome["depth"]) == (italy["id"], ["Reisen", "Italien"], 3)
    assert client.get(f"/api/lists/{rome['id']}").json()["path"] == ["Reisen", "Italien"]


def test_ac2_the_sidebar_gets_the_tree_top_to_bottom(client, account):
    """MARK-22 AC-2: the own lists come in the order the tree reads (each list followed by those below it), the
    inbox first."""
    travel = _make(client, "Reisen")
    work = _make(client, "Arbeit")
    _make(client, "Japan", travel["id"])
    _make(client, "Italien", travel["id"])
    names = [(row["name"], row["depth"]) for row in _own(client)]
    assert names == [("", 1), ("Reisen", 1), ("Japan", 2), ("Italien", 2), ("Arbeit", 1)]
    assert work["parent_id"] is None


def test_ac3_ac4_hang_into_another_list_before_a_sibling_or_on_top(client, account):
    """MARK-22 AC-3, AC-4: hanging a list into another puts it last there; with ``before`` in front of that sibling;
    with no parent on top; the order of each level stays the account's."""
    travel = _make(client, "Reisen")
    japan = _make(client, "Japan")
    italy = _make(client, "Italien")
    assert _hang(client, japan["id"], travel["id"]).status_code == 200
    moved = _hang(client, italy["id"], travel["id"], before=japan["id"]).json()
    assert moved["parent_id"] == travel["id"]
    assert [row["name"] for row in _own(client)] == ["", "Reisen", "Italien", "Japan"]
    top = _hang(client, japan["id"], None).json()
    assert top["parent_id"] is None and top["path"] == []
    assert [row["name"] for row in _own(client)] == ["", "Reisen", "Italien", "Japan"]
    level = client.put("/api/lists/order", json={"section": "own", "parent": None, "ids": [japan["id"], travel["id"]]})
    assert level.status_code == 204
    assert [row["name"] for row in _own(client)] == ["", "Japan", "Reisen", "Italien"]


def test_ec1_never_into_itself_or_below_itself(client, account):
    """MARK-22 EC-1: a list cannot lie in itself or in a list below it."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    rome = _make(client, "Rom", italy["id"])
    for target in (travel["id"], italy["id"], rome["id"]):
        refused = _hang(client, travel["id"], target)
        assert refused.status_code == 409 and _code(refused) == "parent_loop"
    assert client.get(f"/api/lists/{travel['id']}").json()["parent_id"] is None


def test_ec2_at_most_five_levels(client, account):
    """MARK-22 EC-2: at most five levels, when making and when hanging a branch elsewhere."""
    one = _make(client, "1")
    two = _make(client, "2", one["id"])
    three = _make(client, "3", two["id"])
    four = _make(client, "4", three["id"])
    five = _make(client, "5", four["id"])
    deep = client.post("/api/lists", json={"name": "6", "parent_id": five["id"]})
    assert deep.status_code == 409 and _code(deep) == "too_deep"
    branch = _make(client, "A")
    _make(client, "B", branch["id"])
    refused = _hang(client, branch["id"], four["id"])
    assert refused.status_code == 409 and _code(refused) == "too_deep"
    assert _hang(client, branch["id"], three["id"]).status_code == 200


def test_ec3_the_inbox_neither_moves_nor_holds_lists(client, account):
    """MARK-22 EC-3: the inbox stays on top: it cannot be hung anywhere, nothing can be hung into it."""
    inbox = next(row for row in _own(client) if row["inbox"])
    travel = _make(client, "Reisen")
    assert _code(_hang(client, inbox["id"], travel["id"])) == "inbox_fixed"
    assert _code(_hang(client, travel["id"], inbox["id"])) == "inbox_fixed"
    assert _code(client.post("/api/lists", json={"name": "x", "parent_id": inbox["id"]})) == "inbox_fixed"


def test_ec4_only_the_owner_hangs_and_only_into_own_lists(client, account):
    """MARK-22 EC-4: a person with "Bearbeiten" or "Lesen" neither hangs a shared list nor makes a list below it;
    nobody hangs a list into a list of somebody else."""
    clara = make_account("clara")
    travel = _make(client, "Reisen")
    client.put(f"/api/sharing/list/{travel['id']}/people/{clara.id}", json={"level": "edit"})
    with new_client(clara) as other:
        mine = _make(other, "Meine")
        assert _code(_hang(other, travel["id"], mine["id"])) == "owner_only"
        assert _code(_hang(other, mine["id"], travel["id"])) == "not_found"
        made = other.post("/api/lists", json={"name": "x", "parent_id": travel["id"]})
        assert made.status_code == 404


def test_ac8_shared_lists_stand_flat_without_the_names_above(client, account):
    """MARK-22 AC-8: sharing is per list and not inherited; the other person sees a shared list below another flat,
    without the names above, and never the lists below it that were not shared with her."""
    clara = make_account("clara")
    secret = _make(client, "Geheim")
    italy = _make(client, "Italien", secret["id"])
    _make(client, "Rom", italy["id"])
    client.put(f"/api/sharing/list/{italy['id']}/people/{clara.id}", json={"level": "read"})
    with new_client(clara) as other:
        shared = other.get("/api/lists").json()["shared"]
        assert [row["name"] for row in shared] == ["Italien"]
        assert (shared[0]["parent_id"], shared[0]["path"], shared[0]["depth"]) == (None, [], 1)
        one = other.get(f"/api/lists/{italy['id']}").json()
        assert one["path"] == [] and "Geheim" not in str(one)


def test_ac7_the_trash_takes_the_branch_and_gives_it_back(client, account):
    """MARK-22 AC-7: a list goes into the trash with every list below it (the question names them and all entries);
    the trash shows the top one with the number of lists below; restoring brings all of them back."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    rome = _make(client, "Rom", italy["id"])
    _save(client, "https://example.com/a", travel["id"])
    _save(client, "https://example.com/b", rome["id"])
    assert client.get(f"/api/lists/{travel['id']}/trash-question").json() == {"sublists": 2, "entries": 2}
    assert client.delete(f"/api/lists/{travel['id']}").status_code == 204
    assert [row["name"] for row in _own(client)] == [""]
    trash = client.get("/api/lists/trash").json()
    assert [(row["name"], row["sublists"]) for row in trash] == [("Reisen", 2)]
    assert client.post(f"/api/lists/trash/{rome['id']}/restore").status_code == 404
    assert client.post(f"/api/lists/trash/{travel['id']}/restore").status_code == 200
    assert [(row["name"], row["depth"]) for row in _own(client)] == [("", 1), ("Reisen", 1), ("Italien", 2),
                                                                      ("Rom", 3)]


def test_ac7_after_30_days_the_branch_goes_for_good(client, account):
    """MARK-22 AC-7: after 30 days every list of the branch goes together."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    client.delete(f"/api/lists/{travel['id']}")
    clock.shift(timedelta(days=31))
    with SessionLocal() as db:
        assert lists_service.purge_due(db) == 2
        assert db.get(BookmarkList, italy["id"]) is None


def test_ec5_a_list_deleted_on_its_own_stays_and_comes_back_on_top(client, account):
    """MARK-22 EC-5: a list put into the trash on its own stays there when the list above goes and comes back;
    restored while the list above lies in the trash, it stands on top."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    japan = _make(client, "Japan", travel["id"])
    client.delete(f"/api/lists/{italy['id']}")
    client.delete(f"/api/lists/{travel['id']}")
    assert sorted(row["name"] for row in client.get("/api/lists/trash").json()) == ["Italien", "Reisen"]
    restored = client.post(f"/api/lists/trash/{italy['id']}/restore").json()
    assert restored["parent_id"] is None
    client.post(f"/api/lists/trash/{travel['id']}/restore")
    rows = {row["name"]: row for row in _own(client)}
    assert rows["Japan"]["parent_id"] == travel["id"] and rows["Italien"]["parent_id"] is None
    assert japan["id"] in {row["id"] for row in _own(client)}


def test_ec5_a_list_whose_list_above_went_for_good_stands_on_top(client, account):
    """MARK-22 EC-5: the list above goes for good while a list restored earlier stays: it stands on top."""
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    with SessionLocal() as db:
        lists_service._purge(db, [travel["id"]])
        db.commit()
    assert client.get(f"/api/lists/{italy['id']}").json()["parent_id"] is None


def test_ec6_a_list_handed_over_leaves_the_tree(client, account, operator):
    """MARK-22 EC-6: a list handed over on the deletion of its owner's account stands on top for its new owner; the
    lists below it that stay with the old owner stand on top of theirs."""
    olga, clara = make_account("olga"), make_account("clara")
    with new_client(olga) as owner:
        travel = _make(owner, "Reisen")
        italy = _make(owner, "Italien", travel["id"])
        rome = _make(owner, "Rom", italy["id"])
        owner.put(f"/api/sharing/list/{italy['id']}/people/{clara.id}", json={"level": "edit"})
    done = client.request("DELETE", f"/api/accounts/{olga.id}",
                          json={"current_password": PASSWORD, "handover": {f"list:{italy['id']}": str(clara.id)}})
    assert done.status_code == 204, done.text
    with SessionLocal() as db:
        assert db.get(BookmarkList, italy["id"]).parent_id is None
        assert db.get(BookmarkList, rome["id"]).parent_id is None
        assert db.get(BookmarkList, rome["id"]).owner_id == olga.id
        assert db.get(Account, olga.id).deleted_at is not None
    with new_client(clara) as other:
        mine = {row["id"]: row for row in other.get("/api/lists").json()["own"]}
        assert mine[italy["id"]]["parent_id"] is None and mine[italy["id"]]["path"] == []


def test_ec7_two_hangings_at_once_never_make_a_loop(client, account):
    """MARK-22 EC-7: the last one counts; whatever comes, a loop is refused."""
    first = _make(client, "A")
    second = _make(client, "B")
    assert _hang(client, first["id"], second["id"]).status_code == 200
    refused = _hang(client, second["id"], first["id"])
    assert refused.status_code == 409 and _code(refused) == "parent_loop"


def test_ec7_two_hangings_in_the_same_moment_never_make_a_loop(client, account, monkeypatch):
    """MARK-22 EC-7: "A into B" and "B into A" sent in the same moment (the check of each one waits until both have
    checked): one of them is refused, the tree has no loop, and both lists stay in the sidebar."""
    import threading
    import time

    first = _make(client, "A")
    second = _make(client, "B")
    checked = lists_service._check_parent

    def slow(*args, **kwargs):
        found = checked(*args, **kwargs)
        time.sleep(0.3)
        return found

    monkeypatch.setattr(lists_service, "_check_parent", slow)
    answers: dict[str, int] = {}

    def hang(name: str, list_id: int, parent: int) -> None:
        with new_client() as other:
            other.cookies.update(client.cookies)
            other.headers.update(client.headers)
            answers[name] = _hang(other, list_id, parent).status_code

    threads = [threading.Thread(target=hang, args=("a", first["id"], second["id"])),
               threading.Thread(target=hang, args=("b", second["id"], first["id"]))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers.values()) == [200, 409], answers
    with SessionLocal() as db:
        parents = {row.id: row.parent_id for row in db.query(BookmarkList).filter(BookmarkList.id.in_(
            [first["id"], second["id"]]))}
    assert None in parents.values(), parents
    assert {row["name"] for row in _own(client)} >= {"A", "B"}


def test_ec7_a_loop_from_outside_never_hides_its_lists(client, account):
    """MARK-22 EC-7: should a loop ever stand in the database (an old version, a write from outside), its lists still
    show in the sidebar instead of vanishing."""
    first = _make(client, "A")
    second = _make(client, "B")
    with SessionLocal() as db:
        db.get(BookmarkList, first["id"]).parent_id = second["id"]
        db.get(BookmarkList, second["id"]).parent_id = first["id"]
        db.commit()
    assert {row["name"] for row in _own(client)} >= {"A", "B"}


def test_ec10_lists_of_an_older_database_stand_on_top(client, account):
    """MARK-22 EC-10: lists without a parent (an older database, a new column) stand on top."""
    made = _make(client, "Alt")
    with SessionLocal() as db:
        assert db.get(BookmarkList, made["id"]).parent_id is None
        assert db.get(BookmarkList, made["id"]).trashed_with is None
    assert _own(client)[1]["depth"] == 1


# --- Export, import, MCP (AC-9 to AC-11, EC-9) ----------------------------------------------------------------------


def _export(client, kind: str, **body) -> bytes:
    asked = client.post("/api/transfer/exports", json={"format": kind, **body})
    assert asked.status_code == 200, asked.text
    transfer_worker.run_pending()
    answer = client.get(f"/api/transfer/exports/{asked.json()['id']}/file")
    assert answer.status_code == 200, answer.text
    return answer.content


def _import(client, source: str, data: bytes, name: str, skip: tuple[str, ...] = ()) -> dict:
    answer = client.post(f"/api/transfer/imports?source={source}&name={name}", content=data)
    assert answer.status_code == 200, answer.text
    transfer_worker.run_pending()
    job = client.get("/api/transfer/imports").json()["current"]
    assert job["state"] == "read", job
    targets = {key: ({"skip": True} if key in skip else target if target.get("new") != "" else {"new": "Ohne"})
               for key, target in job["summary"]["suggest"].items()}
    started = client.post(f"/api/transfer/imports/{job['id']}/start", json={"targets": targets})
    assert started.status_code == 200, started.text
    transfer_worker.run_pending()
    done = client.get("/api/transfer/imports").json()["current"]
    assert done["state"] == "done", done
    return job


def _tree(client) -> list[tuple[str, list[str]]]:
    return [(row["name"], row["path"]) for row in _own(client) if not row["inbox"]]


def _travel(client) -> tuple[dict, dict, dict]:
    travel = _make(client, "Reisen")
    italy = _make(client, "Italien", travel["id"])
    work = _make(client, "Arbeit")
    _save(client, "https://example.com/rom", italy["id"])
    _save(client, "https://example.com/plan", travel["id"])
    _save(client, "https://example.com/job", work["id"])
    return travel, italy, work


def test_ac10_the_bookmark_file_nests_the_lists_below(client, account):
    """MARK-22 AC-10: in the bookmark file a list below another is a folder inside that list's folder."""
    _travel(client)
    text = _export(client, "html").decode()
    assert '\n    <DT><H3 ADD_DATE="' in text
    reisen = text.index(">Reisen</H3>")
    italien = text.index(">Italien</H3>")
    arbeit = text.index(">Arbeit</H3>")
    assert reisen < italien < arbeit
    assert text[italien - 40:italien].count("        <DT><H3") == 1
    assert text.index("https://example.com/rom") < text.index("https://example.com/plan")


def test_ac10_a_list_exported_alone_stands_on_top(client, account):
    """MARK-22 AC-10: a list exported without the list above it stands on top of the file."""
    _top, italy, _work = _travel(client)
    text = _export(client, "html", lists=str(italy["id"])).decode()
    assert '\n    <DT><H3 ADD_DATE="' in text and ">Italien</H3>" in text and ">Reisen</H3>" not in text


def test_ac10_the_csv_names_the_path(client, account):
    """MARK-22 AC-10: the list column of the CSV holds the path, "Reisen / Italien"."""
    _travel(client)
    text = _export(client, "csv").decode("utf-8-sig")
    line = next(row for row in text.splitlines() if "example.com/rom" in row)
    assert line.startswith("Reisen / Italien")


def test_ac10_the_zip_gives_the_same_tree_back(client, account):
    """MARK-22 AC-10: each list of the ZIP names its list above; imported into another account, the tree is the
    same."""
    _travel(client)
    data = _export(client, "zip")
    with zipfile.ZipFile(io.BytesIO(data)) as handle:
        manifest = json.loads(handle.read("nexmark.json"))
    by_name = {row["name"]: row for row in manifest["lists"]}
    assert by_name["Italien"]["parent"] == by_name["Reisen"]["key"] and by_name["Reisen"]["parent"] is None
    with new_client(make_account("clara")) as other:
        _import(other, "nexmark", data, "nexmark.zip")
        assert _tree(other) == [("Reisen", []), ("Italien", ["Reisen"]), ("Arbeit", [])]


SEVEN = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<DL><p>
<DT><H3>A</H3><DL><p><DT><A HREF="https://example.com/a">a</A>
<DT><H3>B</H3><DL><p><DT><A HREF="https://example.com/b">b</A>
<DT><H3>C</H3><DL><p><DT><A HREF="https://example.com/c">c</A>
<DT><H3>D</H3><DL><p>
<DT><H3>E</H3><DL><p><DT><A HREF="https://example.com/e">e</A>
<DT><H3>F</H3><DL><p><DT><A HREF="https://example.com/f">f</A>
<DT><H3>G</H3><DL><p><DT><A HREF="https://example.com/g">g</A>
</DL><p></DL><p></DL><p></DL><p></DL><p></DL><p></DL><p>
</DL><p>
"""


def test_ac9_ec9_bookmark_folders_become_a_tree_of_at_most_five_levels(client, account):
    """MARK-22 AC-9, EC-9: folders seven deep become lists below the list of the folder above; a folder left out
    passes its lists to the next folder above it; below the fifth level the rest of the path goes into the name; a
    folder without a link of its own still holds the lists below it."""
    job = _import(client, "bookmarks", SEVEN.encode(), "bookmarks.html", skip=("A / B / C",))
    rows = {row["key"]: row for row in job["summary"]["collections"]}
    assert (rows["A / B / C / D"]["name"], rows["A / B / C / D"]["parent"]) == ("D", "A / B / C")
    assert _tree(client) == [("A", []), ("B", ["A"]), ("D", ["A", "B"]), ("E", ["A", "B", "D"]),
                             ("F", ["A", "B", "D", "E"]), ("F / G", ["A", "B", "D", "E"])]


def test_ac9_folders_into_an_existing_list_take_their_lists_below_it(client, account):
    """MARK-22 AC-9: a folder assigned to an existing own list puts the new lists of its folders below that list."""
    mine = _make(client, "A")
    _import(client, "bookmarks", SEVEN.encode(), "bookmarks.html")
    tree = _tree(client)
    assert tree[0] == ("A", []) and ("B", ["A"]) in tree
    assert sum(1 for name, _path in tree if name == "A") == 1
    assert client.get(f"/api/lists/{mine['id']}").json()["path"] == []


def test_ac11_mcp_reads_and_makes_lists_in_the_tree(client, account):
    """MARK-22 AC-11: ``list_lists`` names each own list's list above and its path; ``create_list`` puts a list
    below an own list, never below a list of somebody else."""
    _switch(client)
    secret = _key(client)["secret"]
    travel = _make(client, "Reisen")
    _make(client, "Italien", travel["id"])
    found = {row["name"]: row for row in _ok(secret, "list_lists")["lists"]}
    assert (found["Italien"]["parent_id"], found["Italien"]["path"]) == (travel["id"], ["Reisen"])
    assert (found["Reisen"]["parent_id"], found["Reisen"]["path"]) == (None, [])
    made = _ok(secret, "create_list", name="Japan", parent_id=travel["id"])["list"]
    assert (made["parent_id"], made["path"]) == (travel["id"], ["Reisen"])
    with new_client(make_account("clara")) as other:
        foreign = _make(other, "Fremd")
    assert _refused(secret, "create_list", name="x", parent_id=foreign["id"])
    assert "x" not in {row["name"] for row in _own(client)}


def test_ac6_the_extension_gets_each_list_with_its_path(client, account):
    """MARK-22 AC-6: the lists the extension offers come with the names above them; a shared list without them."""
    from tests.test_mark13 import _connect, _ext
    travel = _make(client, "Reisen")
    _make(client, "Italien", travel["id"])
    token, _answer = _connect(client)
    with _ext(token) as ext:
        rows = {row["name"]: row for row in ext.get("/api/extension/state").json()["lists"]}
    assert rows["Italien"]["path"] == ["Reisen"] and rows["Reisen"]["path"] == []
