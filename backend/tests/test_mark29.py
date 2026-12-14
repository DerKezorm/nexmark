"""MARK-29: search operators."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app import clock
from app.db import SessionLocal
from app.db import engine as db_engine
from app.models_entries import Entry, EntryWatcher
from app.models_reading import Highlight
from app.services import mcp_tools, search_ops

from .conftest import make_account, new_client
from .test_mark3 import _list, _save, _share
from .test_mark9 import _find, _ids, _set, _version

VECTORS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "search" / "operators.vectors.json"

#: Lines the page's parser must take apart exactly like this one (``operators.vectors.json``).
LINES = [
    "",
    "ferienhaus",
    "Ferienhaus  am See",
    '"zwei Wörter" rest',
    '-wort -"zwei wörter" -tag:alt',
    "tag:reise liste:Reise list:Trip site:example.com",
    'liste:"Reise 2027" tag:"zu lesen"',
    "ist:tot is:dead ist:angeheftet is:pinned ist:ungelesen is:unread ist:beobachtet is:watched",
    "ist:geändert ist:geaendert is:changed ist:datei is:file",
    "hat:preis has:price hat:notiz has:note hat:markierung has:highlight hat:tag has:tag",
    "vor:2026-12-13 nach:13.12.2026 before:2026-12 after:2026 nach:1.2.2026",
    "nach:2026-02-30 vor:morgen nach:13/12/2026 vor:2026-13",
    "ist:blau hat:farbe tag: liste: site:",
    "https://example.com uhr:zeit 10:30 :x",
    'unendlich "offen bis zum Ende',
    'liste:"Reise ohne Ende',
    "- - x -",
    "TAG:Reise IST:TOT Liste:Haus",
    "-ist:tot -site:shop.example.com",
    "ä-ö ü:ß tag:Größe",
    'a"b c',
    " ".join(f"tag:t{n}" for n in range(25)),
    " ".join(f"w{n}" for n in range(25)),
    "x" * 600,
    "tag:" + "y" * 600,
]


def _vectors() -> list[dict]:
    return [{"line": line, "tokens": [token.plain() for token in search_ops.parse(line)]} for line in LINES]


def test_the_page_parses_like_the_server():
    """MARK-29 AC-1 to AC-6, EC-1, EC-2, EC-5, EC-8: the server's parser answers the vector file the page's parser is
    tested with (``operators.test.ts``). Write it anew with ``NEXMARK_WRITE_VECTORS=1``."""
    wanted = json.dumps(_vectors(), ensure_ascii=False, indent=1) + "\n"
    import os

    if os.environ.get("NEXMARK_WRITE_VECTORS"):
        VECTORS.write_text(wanted, encoding="utf-8")
    assert VECTORS.read_text(encoding="utf-8") == wanted


def test_ac1_to_ac6_ec1_ec2_ec5_ec8_the_line_comes_apart():
    """MARK-29: words, word groups, negation, every operator German and English, dates, values in quotation marks,
    words with a colon, wrong values, an open quotation mark, the limits."""
    parse = search_ops.parse
    assert [(t.kind, t.value) for t in parse('Ferienhaus "am See" x')] == [
        ("word", "Ferienhaus"), ("phrase", "am See"), ("word", "x")]
    negs = parse('-wort -"zwei wörter" -tag:alt')
    assert [(t.kind, t.neg, t.value) for t in negs] == [("word", True, "wort"), ("phrase", True, "zwei wörter"),
                                                      ("op", True, "alt")]
    german = parse("tag:a liste:b site:c ist:tot hat:preis vor:2026 nach:2026")
    english = parse("tag:a list:b site:c is:dead has:price before:2026 after:2026")
    assert [(t.key, t.norm) for t in german] == [(t.key, t.norm) for t in english] == [
        ("tag", ""), ("list", ""), ("site", ""), ("is", "dead"), ("has", "price"), ("before", "2026-01-01"),
        ("after", "2026-01-01")]
    for value, meant in [("tot", "dead"), ("angeheftet", "pinned"), ("ungelesen", "unread"), ("beobachtet", "watched"),
                         ("geändert", "changed"), ("datei", "file")]:
        assert parse(f"ist:{value}")[0].norm == meant
    for value, meant in [("preis", "price"), ("notiz", "note"), ("markierung", "highlight"), ("tag", "tag")]:
        assert parse(f"hat:{value}")[0].norm == meant
    assert [t.norm for t in parse("vor:2026-12-13 vor:13.12.2026 vor:2026-12 vor:2026")] == [
        "2026-12-13", "2026-12-13", "2026-12-01", "2026-01-01"]
    assert [(t.value, t.neg) for t in parse('liste:"Reise 2027" -tag:"zu lesen"')] == [("Reise 2027", False),
                                                                                       ("zu lesen", True)]
    assert [t.kind for t in parse("https://example.com uhr:zeit 10:30")] == ["word"] * 3
    assert [t.problem for t in parse("ist:blau nach:morgen tag: nach:2026-02-30")] == ["value", "date", "value",
                                                                                      "date"]
    assert [(t.kind, t.value) for t in parse('a "offen bis zum Ende')] == [("word", "a"), ("phrase", "offen bis zum Ende")]
    many = parse(" ".join(f"tag:t{n}" for n in range(30)))
    assert len(many) == search_ops.OPERATORS_MOST
    long = parse("wort " + "x" * 600)
    assert long[1].end == search_ops.LINE_MOST


def _two(client, made):
    a = _save(client, "https://example.com/a", made["id"], title="Ferienhaus am See").json()
    b = _save(client, "https://shop.example.org/b", made["id"], title="Ferienhaus in den Bergen", note="Mit Kamin",
              tags=["reise"]).json()
    return a, b


def test_ac1_ac2_ac3_words_groups_and_negation(client, account):
    """MARK-29 AC-1 to AC-3: every word holds at once, a word group in its order, a minus leaves out; only negations
    show all the rest; a short word next to longer ones looks in the page text of what they found."""
    made = _list(client)
    a, b = _two(client, made)
    c = _save(client, "https://example.com/c", made["id"], title="Stadtwohnung").json()
    _version(c["id"], "Die Wohnung liegt am See mitten in der Stadt")
    assert set(_ids(_find(client, "ferienhaus see"))) == {a["id"]}
    assert set(_ids(_find(client, "ferienhaus"))) == {a["id"], b["id"]}
    assert set(_ids(_find(client, '"am see"'))) == {a["id"], c["id"]}
    assert _ids(_find(client, '"see am"')) == []
    assert set(_ids(_find(client, "ferienhaus -bergen"))) == {a["id"]}
    assert set(_ids(_find(client, '-"am see"'))) == {b["id"]}
    assert set(_ids(_find(client, "-kamin"))) == {a["id"], c["id"]}
    # A short word counts too (finding B2): next to "wohnung" it looks in the page text of what that found.
    assert _ids(_find(client, "wohnung am")) == [c["id"]]
    d = _save(client, "https://example.com/d", made["id"], title="Landwohnung").json()
    _version(d["id"], "Die Wohnung liegt auf dem Land, Haus Nummer xq 7")
    assert _ids(_find(client, "wohnung xq")) == [d["id"]]
    assert _ids(_find(client, "xq wohnung")) == [d["id"]]
    assert _ids(_find(client, "wohnung zz")) == []
    assert set(_ids(_find(client, "wohnung"))) == {c["id"], d["id"]}
    # Folding as in MARK-9: case, accents, umlauts.
    assert client.patch(f"/api/entries/{a['id']}", json={"note": "Größe passt"}).status_code == 200
    assert _ids(_find(client, '"GROESSE PASST"')) == [a["id"]]


def test_ac3_a_negated_word_leaves_an_entry_out_wherever_it_stands(client, account):
    """MARK-29 AC-3 (decided 2026-12-13): a word with a minus leaves an entry out as soon as the word
    stands anywhere in it (title, description, address, note, highlights, page text, tags), whatever "Gefunden in"
    says; the same in the search, in "In der Liste suchen" and over MCP."""
    from app.services.folding import searchable

    made = _list(client)
    keep = _save(client, "https://example.com/keep", made["id"], title="Kamin rein").json()
    places = {
        "title": _save(client, "https://example.com/t", made["id"], title="Kamin mit Holz").json(),
        "description": _save(client, "https://example.com/d", made["id"], title="Kamin zwei").json(),
        "address": _save(client, "https://holzofen.example.com/u", made["id"], title="Kamin drei").json(),
        "note": _save(client, "https://example.com/n", made["id"], title="Kamin vier", note="Brennt mit HOLZ").json(),
        "tag": _save(client, "https://example.com/g", made["id"], title="Kamin fünf", tags=["holz"]).json(),
        "highlight": _save(client, "https://example.com/h", made["id"], title="Kamin sechs").json(),
        "text": _save(client, "https://example.com/x", made["id"], title="Kamin sieben").json(),
        "short": _save(client, "https://example.com/s", made["id"], title="Kamin acht").json(),
    }
    _set(places["description"]["id"], description="Ein Ofen für Hölzer und Holz")
    marked = _version(places["highlight"]["id"], "Ein Text zum Markieren")
    with SessionLocal() as db:
        db.add(Highlight(entry_id=places["highlight"]["id"], version_id=marked, start=0, end=3, quote="Ein",
                         note="trockenes Holz", search_text=searchable("Ein\ntrockenes Holz")))
        db.commit()
    _version(places["text"]["id"], "Hier liegt nur Buchenholz im Keller")
    _version(places["short"]["id"], "Haus Nummer xq 7")
    _version(keep["id"], "Ein Kamin ohne das Wort")
    everyone = {keep["id"], *(one["id"] for one in places.values())}
    assert set(_ids(_find(client, "kamin"))) == everyone
    for found_in in ("all", "title", "text"):
        assert set(_ids(_find(client, "kamin -holz -xq", found_in=found_in))) == {keep["id"]}, found_in
    assert set(_ids(_find(client, "kamin -holz -xq"))) == {keep["id"]}
    assert set(_ids(_find(client, "kamin -xq"))) == everyone - {places["short"]["id"]}
    assert set(_ids(_find(client, "-holz -xq"))) == {keep["id"]}
    listed = client.get("/api/entries", params={"list_id": made["id"], "q": "kamin -holz -xq"}).json()
    assert {row["id"] for row in listed["items"]} == {keep["id"]}
    from .test_mark17 import _key, _ok, _switch

    _switch(client)
    secret = _key(client)["secret"]
    found = _ok(secret, "search", query="kamin -holz -xq")
    assert {item["entry"]["id"] for item in found["results"]} == {keep["id"]}


def test_ac4_tag_list_site_and_the_states(client, account):
    """MARK-29 AC-4: tag (exact, folded), list by name with its sublists, website with subdomains, is: and has:."""
    travel = _list(client, "Reisen")
    italy = _list(client, "Italien", parent_id=travel["id"])
    other = _list(client, "Haus")
    a = _save(client, "https://www.example.com/a", travel["id"], tags=["Größe"]).json()
    b = _save(client, "https://shop.example.com/b", italy["id"], tags=["reise"]).json()
    c = _save(client, "https://example.org/c", other["id"], note="Notiz da").json()
    assert _ids(_find(client, "tag:grösse")) == [a["id"]]
    assert _ids(_find(client, "tag:reis")) == []
    assert set(_ids(_find(client, "liste:reisen"))) == {a["id"], b["id"]}
    assert _ids(_find(client, "list:Italien")) == [b["id"]]
    assert set(_ids(_find(client, "site:example.com"))) == {a["id"], b["id"]}
    assert _ids(_find(client, "site:www.example.org")) == [c["id"]]
    assert _ids(_find(client, "site:https://shop.example.com/x")) == [b["id"]]
    assert _ids(_find(client, "site:ample.com")) == []
    _set(b["id"], dead=True, price=19.9)
    assert _ids(_find(client, "ist:tot")) == [b["id"]] == _ids(_find(client, "is:dead"))
    assert _ids(_find(client, "hat:preis")) == [b["id"]]
    assert _ids(_find(client, "hat:notiz")) == [c["id"]]
    assert set(_ids(_find(client, "hat:tag"))) == {a["id"], b["id"]}
    assert client.put(f"/api/entries/{c['id']}/pin").status_code == 200
    assert _ids(_find(client, "ist:angeheftet")) == [c["id"]]
    with SessionLocal() as db:
        db.add(EntryWatcher(entry_id=a["id"], spec={"kind": "any", "every": "1d"}))
        db.commit()
    assert _ids(_find(client, "ist:beobachtet")) == [a["id"]]
    version = _version(a["id"], "Ein Text zum Markieren")
    with SessionLocal() as db:
        db.add(Highlight(entry_id=a["id"], version_id=version, start=0, end=3, quote="Ein"))
        db.commit()
    assert _ids(_find(client, "hat:markierung")) == [a["id"]]
    assert set(_ids(_find(client, "-ist:tot -hat:tag"))) == {c["id"]}
    upload = client.post("/api/entries/upload", data={"list_id": str(other["id"])},
                         files={"file": ("plan.png", _png(), "image/png")})
    assert upload.status_code == 201, upload.text
    assert _ids(_find(client, "ist:datei")) == [upload.json()["id"]]
    assert upload.json()["id"] not in _ids(_find(client, "site:plan.png"))


def _png() -> bytes:
    from .test_mark4 import _image

    return _image("PNG")


def test_ac4_ec2_changed_and_unknown_values(client, account):
    """MARK-29 AC-4 ``ist:geändert``, EC-2: an unknown or empty value has no effect, the rest runs."""
    made = _list(client)
    a, b = _two(client, made)
    with SessionLocal() as db:
        from app.services import entries as entries_service

        changed = entries_service._changed_ids(db, account.id)
    assert changed is not None
    assert _find(client, "ist:blau")["searched"] is False
    assert set(_ids(_find(client, "ist:blau ferienhaus"))) == {a["id"], b["id"]}
    assert set(_ids(_find(client, "nach:morgen tag: ferienhaus"))) == {a["id"], b["id"]}
    assert _ids(_find(client, "ist:geändert")) == []


def test_ac5_dates_in_the_accounts_zone(client, account):
    """MARK-29 AC-5: day, German day, month and year, in the account's time zone; vor: before the first day, nach: from
    the first day."""
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    made = _list(client)
    a, b = _two(client, made)
    late = _save(client, "https://example.com/late", made["id"]).json()
    _set(a["id"], created_at=datetime(2026, 11, 30, 12, tzinfo=UTC))
    _set(b["id"], created_at=datetime(2026, 12, 12, 12, tzinfo=UTC))
    # 23:30 in UTC is half past midnight on the 13th in Berlin.
    _set(late["id"], created_at=datetime(2026, 12, 12, 23, 30, tzinfo=UTC))
    assert _ids(_find(client, "nach:2026-12-13")) == [late["id"]]
    assert _ids(_find(client, "nach:13.12.2026")) == [late["id"]]
    assert set(_ids(_find(client, "vor:13.12.2026"))) == {a["id"], b["id"]}
    assert _ids(_find(client, "vor:2026-12")) == [a["id"]]
    assert set(_ids(_find(client, "after:2026-12"))) == {b["id"], late["id"]}
    assert _ids(_find(client, "before:2026")) == []
    assert len(_ids(_find(client, "nach:2026"))) == 3


def test_ac6_ec3_ec4_lists_by_name_shared_and_hidden(client, account):
    """MARK-29 AC-6, EC-3, EC-4: a name with blanks in quotation marks; every list of that name the account sees, also
    shared; a name no visible list carries finds nothing; a tag only on foreign entries finds nothing."""
    mine = _list(client, "Reise 2027")
    mine_entry = _save(client, "https://example.com/mine", mine["id"]).json()
    ben = make_account("ben")
    with new_client(ben) as ben_client:
        shared = _list(ben_client, "Reise 2027")
        shared_entry = _save(ben_client, "https://example.com/shared", shared["id"]).json()
        hidden = _list(ben_client, "Geheim")
        _save(ben_client, "https://example.com/hidden", hidden["id"], tags=["nurben"])
    _share(shared["id"], account.id, "read")
    assert set(_ids(_find(client, 'liste:"reise 2027"'))) == {mine_entry["id"], shared_entry["id"]}
    assert _ids(_find(client, "liste:Geheim")) == []
    assert _ids(_find(client, "tag:nurben")) == []
    assert _ids(_find(client, "liste:Nirgends")) == []


def test_ac9_the_api_entries_and_mcp_answer_the_same(client, account):
    """MARK-29 AC-9: ``GET /api/entries?q=`` and the MCP search give the hits of the page; the tool names the
    operators."""
    made = _list(client)
    a, b = _two(client, made)
    page = set(_ids(_find(client, "ferienhaus -tag:reise")))
    listed = client.get("/api/entries", params={"q": "ferienhaus -tag:reise"}).json()
    assert {row["id"] for row in listed["items"]} == page == {a["id"]}
    assert {row["id"] for row in client.get("/api/entries", params={"q": "tag:reise"}).json()["items"]} == {b["id"]}
    [tool] = [one for one in mcp_tools.TOOLS if one.name == "search"]
    for word in ("tag:", "list:", "site:", "is:dead", "has:price", "before:", "after:", "minus"):
        assert word in tool.description
    from .test_mark17 import _key, _ok, _switch

    _switch(client)
    key = _key(client)["secret"]
    found = _ok(key, "search", query="ferienhaus -tag:reise")
    assert {item["entry"]["id"] for item in found["results"]} == {a["id"]}


def test_ac10_in_the_list_with_sublists_only_by_list(client, account):
    """MARK-29 AC-10: in "In der Liste suchen" the operators hold inside the open list; its sublists only with
    ``liste:``."""
    travel = _list(client, "Reisen")
    italy = _list(client, "Italien", parent_id=travel["id"])
    a = _save(client, "https://example.com/a", travel["id"], tags=["reise"]).json()
    b = _save(client, "https://example.com/b", italy["id"], tags=["reise"]).json()
    assert _ids(_find(client, "tag:reise", list_id=travel["id"])) == [a["id"]]
    assert _ids(_find(client, "tag:reise liste:italien", list_id=travel["id"])) == [b["id"]]
    listed = client.get("/api/entries", params={"list_id": travel["id"], "q": "tag:reise liste:italien"}).json()
    assert [row["id"] for row in listed["items"]] == [b["id"]]
    listed = client.get("/api/entries", params={"list_id": travel["id"], "q": "tag:reise"}).json()
    assert [row["id"] for row in listed["items"]] == [a["id"]]


def test_ec6_operators_only_newest_first_without_places(client, account):
    """MARK-29 EC-6: only operators: every entry that matches, newest first, no places in the text."""
    made = _list(client)
    a, b = _two(client, made)
    _set(a["id"], created_at=clock.now() - timedelta(days=1))
    found = _find(client, f'liste:"{made["name"]}"')
    assert _ids(found) == [b["id"], a["id"]]
    assert all(item["hit"] is None for item in found["items"])
    places = client.get("/api/search/places", params={"entry_id": a["id"], "q": "tag:x ferienhaus"}).json()
    assert places["total"] >= 1


def test_ec8_a_long_line_and_many_operators_are_cut(client, account):
    """MARK-29 EC-8: over 500 characters and over 20 operators: cut, no error; the API takes the long line."""
    made = _list(client)
    a, b = _two(client, made)
    # The 21st operator on (tag:reise, which would keep "a" out) and the word after 500 characters are cut away.
    line = "ferienhaus " + " ".join(f"-tag:x{n}" for n in range(20)) + " tag:reise" + " " * 500 + "nirgendwo"
    found = _find(client, line)
    assert set(_ids(found)) == {a["id"], b["id"]} and len(found["query"]) <= search_ops.LINE_MOST
    assert client.get("/api/entries", params={"q": line}).status_code == 200


def test_ec9_unread_until_opened_old_entries_read(client, account):
    """MARK-29 EC-9: a new entry is unread for each account until it opens the entry's page, its reading view or its
    link from nexmark; entries from before this change count as read."""
    made = _list(client)
    a, b = _two(client, made)
    c = _save(client, "https://example.com/c", made["id"]).json()
    with SessionLocal() as db:
        db.execute(text("UPDATE entries SET tracks_reads = 0 WHERE id = :id"), {"id": c["id"]})
        db.commit()
    assert set(_ids(_find(client, "ist:ungelesen"))) == {a["id"], b["id"]}
    assert client.get(f"/api/entries/{a['id']}", params={"opened": "true"}).status_code == 200
    assert _ids(_find(client, "is:unread")) == [b["id"]]
    assert client.post(f"/api/entries/{b['id']}/read").status_code == 204
    assert _ids(_find(client, "ist:ungelesen")) == []
    assert set(_ids(_find(client, "-ist:ungelesen"))) == {a["id"], b["id"], c["id"]}
    # Another account with access still has them unread; a refresh of the page is no opening.
    ben = make_account("ben")
    _share(made["id"], ben.id, "read")
    with new_client(ben) as ben_client:
        assert ben_client.get(f"/api/entries/{a['id']}").status_code == 200
        assert set(_ids(_find(ben_client, "ist:ungelesen"))) == {a["id"], b["id"]}
        assert ben_client.post("/api/entries/999999/read").status_code == 404
    # The reading view counts too.
    d = _save(client, "https://example.com/d", made["id"]).json()
    version = _version(d["id"], "Ein Artikel zum Lesen")
    assert client.get(f"/api/entries/{d['id']}/versions/{version}/reader").status_code == 200
    assert d["id"] not in _ids(_find(client, "ist:ungelesen"))


def test_ec9_older_entries_count_as_read_after_the_update(client, account):
    """MARK-29 EC-9 (finding B1): an update from a database before this change adds the column; the entries there
    count as read, a new one is unread."""
    from app import db as db_module

    made = _list(client)
    old = _save(client, "https://example.com/old", made["id"]).json()
    with db_engine.begin() as connection:
        connection.execute(text('ALTER TABLE "entries" DROP COLUMN "tracks_reads"'))
    db_module.init_db()
    columns = {row[1]: row for row in db_engine.connect().execute(text("PRAGMA table_info(entries)")).all()}
    assert "tracks_reads" in columns
    assert Entry.__table__.c.tracks_reads.default.arg is True
    fresh = _save(client, "https://example.com/fresh", made["id"]).json()
    assert _ids(_find(client, "ist:ungelesen")) == [fresh["id"]]
    assert old["id"] in _ids(_find(client, "-ist:ungelesen"))


@pytest.mark.timing
def test_ec7_ten_thousand_entries_three_operators_and_a_negation(client, account):
    """MARK-29 EC-7: 10,000 entries: three operators and a negation answer in under 3 seconds, on both ways."""
    made = _list(client, "Reisen")
    now = clock.now()
    with SessionLocal() as db:
        db.add_all([Entry(list_id=made["id"], url=f"https://s{n % 50}.example.com/{n}",
                          url_key=f"https://s{n % 50}.example.com/{n}", host=f"s{n % 50}.example.com",
                          search_text=f"eintrag {n}", title_sort=f"{n:05d}", note="x" if n % 3 else "",
                          created_at=now - timedelta(hours=n), added_by=account.id, dead=n % 7 == 0)
                    for n in range(10_000)])
        db.commit()
    line = "site:example.com liste:reisen hat:notiz -ist:tot"
    started = time.perf_counter()
    found = _find(client, line)
    assert time.perf_counter() - started < 3.0
    assert found["total"] > 4000
    started = time.perf_counter()
    assert client.get("/api/entries", params={"q": line}).status_code == 200
    assert time.perf_counter() - started < 3.0


def test_suggest_sites_of_visible_entries(client, account):
    """MARK-29 AC-7: ``GET /api/search/sites`` names the websites of the entries the account sees, at most 8."""
    made = _list(client)
    for n in range(10):
        _save(client, f"https://s{n}.example.com/", made["id"])
    _save(client, "https://www.beispiel.de/", made["id"])
    ben = make_account("ben")
    with new_client(ben) as ben_client:
        _save(ben_client, "https://geheim.example.net/", _list(ben_client)["id"])
    assert client.get("/api/search/sites", params={"q": "beis"}).json() == ["beispiel.de"]
    assert len(client.get("/api/search/sites", params={"q": "example"}).json()) == 8
    assert client.get("/api/search/sites", params={"q": "geheim"}).json() == []

