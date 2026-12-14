"""MARK-9 Suche: one search over every list an account sees, in title, address, note, tags, comments and the text of
every version kept; places with excerpts, filters, pages, the index of the page text with its catching up, tidying,
backup and restore, and the writer of a note."""

from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import clock
from app.db import SessionLocal
from app.db import engine as db_engine
from app.models_archive import Version
from app.models_entries import Entry
from app.models_lists import ListShare
from app.models_search import SearchRow
from app.services import archive, backup_hooks, cleanup, search
from app.services import entries as entries_service

from .conftest import make_account, new_client
from .test_mark3 import _list, _save, _share


def _version(entry_id: int, body: str, *, at: datetime | None = None, hook: bool = True) -> int:
    """A version of the entry with this text, as the archive writes it (``hook``) or as a copy or an older nexmark
    left it (the index learns it by catching up)."""
    with SessionLocal() as db:
        version = Version(entry_id=entry_id, created_at=at or clock.now(), reason="change", kind="page",
                          folder=f"v{time.monotonic_ns()}", text=body)
        db.add(version)
        db.flush()
        if hook:
            for one in archive.ON_VERSION:
                if one is search.index_version:
                    one(db, db.get(Entry, entry_id), version)
        db.commit()
        return version.id


def _find(client, q: str = "", **params) -> dict:
    answer = client.get("/api/search", params={"q": q, **params})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _ids(found: dict) -> list[int]:
    return [item["entry"]["id"] for item in found["items"]]


def _set(entry_id: int, **values) -> None:
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        for name, value in values.items():
            setattr(entry, name, value)
        db.commit()


@pytest.fixture
def comments():
    """A stand-in for MARK-11's comments, through the door ``search.COMMENTS``."""
    stored: list[search.Found] = []

    def hook(db, query, among):
        allowed = set(db.scalars(among))
        return [one for one in stored if one.entry_id in allowed and query.matches(one.text)]

    search.COMMENTS.append(hook)
    yield stored
    search.COMMENTS.remove(hook)


# --- Finding --------------------------------------------------------------------------------------------------------


def test_ac1_finds_title_address_note_tags_comment_and_page_text_in_own_and_shared_lists(client, account, comments):
    """MARK-9 AC-1: the word in title, address, note, tag, comment or page text finds the entry, in own and shared
    lists; the answer says "N Treffer in M Listen"."""
    own = _list(client, "Urlaub")
    a = _save(client, "https://example.com/a", own["id"], title="Fass-Sauna kaufen").json()
    b = _save(client, "https://sauna.example.com/b", own["id"]).json()
    c = _save(client, "https://example.com/c", own["id"], note="Die Sauna im Keller").json()
    d = _save(client, "https://example.com/d", own["id"], tags=["Sauna"]).json()
    e = _save(client, "https://example.com/e", own["id"]).json()
    _version(e["id"], "Ein Ofen für die Sauna mit 9 kW")
    nothing = _save(client, "https://example.com/n", own["id"], title="Kamin").json()
    anna = make_account("anna")
    with new_client(anna) as second:
        theirs = _list(second, "Annas")
        f = _save(second, "https://example.com/f", theirs["id"]).json()
        hidden = _save(second, "https://example.com/g", second.post("/api/lists", json={"name": "Privat"})
                       .json()["id"], title="Sauna privat").json()
    _share(theirs["id"], account.id, "read")
    comments.append(search.Found(entry_id=f["id"], text="Wir brauchen eine Sauna", person_id=anna.id))
    found = _find(client, "sauna")
    assert set(_ids(found)) == {a["id"], b["id"], c["id"], d["id"], e["id"], f["id"]}
    assert nothing["id"] not in _ids(found) and hidden["id"] not in _ids(found)
    assert found["total"] == 6 and found["lists"] == 2 and found["searched"] is True


def test_ac2_places_name_where_and_who_with_an_excerpt_and_more_places(client, account, comments):
    """MARK-9 AC-2: a hit names its list, its host, the place ("Im Titel", "In der Notiz von", "Im Kommentar von",
    "Im Seitentext, Fassung von") with the word marked; further places come with "N weitere Treffer zeigen"."""
    made = _list(client, "Haus")
    entry = _save(client, "https://shop.example.com/ofen", made["id"], title="Saunaofen 9 kW",
                  note="Passt in die kleine Sauna").json()
    older = _version(entry["id"], "Alter Text über die Sauna", at=clock.now() - timedelta(days=3))
    newer = _version(entry["id"], "Neuer Text: Sauna im Angebot")
    anna = make_account("anna")
    comments.append(search.Found(entry_id=entry["id"], text="Die Sauna ist super", person_id=anna.id,
                                 at=clock.now(), ref=7))
    found = _find(client, "sauna")
    item = found["items"][0]
    assert item["entry"]["list"]["name"] == "Haus" and item["entry"]["list"]["color"] == "blue"
    assert item["entry"]["host"] == "shop.example.com"
    assert item["hit"] == {"place": "title", "before": "", "match": "Sauna", "after": "ofen 9 kW"}
    assert item["total_hits"] == 5
    places = client.get("/api/search/places", params={"entry_id": entry["id"], "q": "sauna"}).json()["places"]
    assert [one["place"] for one in places] == ["title", "note", "comment", "text", "text"]
    assert places[1]["person"]["name"] == "Tester" and places[1]["match"] == "Sauna"
    assert places[2]["person"]["name"] == "Anna" and places[2]["ref"] == 7
    assert [one["version_id"] for one in places[3:]] == [newer, older]
    assert places[3]["before"] == "Neuer Text: " and places[3]["after"] == " im Angebot"


def test_ac3_a_tag_alone_finds_its_entries_in_every_list_the_account_sees(client, account):
    """MARK-9 AC-3: searching by a tag finds the entries with it from all lists the account sees, however it is
    written; together with a word both count."""
    one = _list(client, "Eins")
    two = _list(client, "Zwei")
    a = _save(client, "https://example.com/a", one["id"], tags=["Juli"], title="Hotel").json()
    b = _save(client, "https://example.com/b", two["id"], tags=["juli"]).json()
    _save(client, "https://example.com/c", two["id"], tags=["August"])
    found = _find(client, tag="JULI")
    assert set(_ids(found)) == {a["id"], b["id"]} and found["searched"] and found["tag"] == "JULI"
    assert all(item["hit"] is None for item in found["items"])
    assert _ids(_find(client, "hotel", tag="Juli")) == [a["id"]]


def test_ac4_one_list_only_and_the_list_search_takes_the_page_text(client, account):
    """MARK-9 AC-4: the filter "Liste" and "In der Liste suchen" search only that list; the list's search is this
    search, the page text included."""
    one = _list(client, "Eins")
    two = _list(client, "Zwei")
    a = _save(client, "https://example.com/a", one["id"]).json()
    b = _save(client, "https://example.com/b", two["id"]).json()
    _version(a["id"], "Kaminofen aus Gusseisen")
    _version(b["id"], "Kaminofen aus Stahl")
    assert _ids(_find(client, "kaminofen", list_id=one["id"])) == [a["id"]]
    listed = client.get("/api/entries", params={"list_id": two["id"], "q": "kaminofen"}).json()
    assert [row["id"] for row in listed["items"]] == [b["id"]]
    other = make_account("anna")
    with new_client(other) as second:
        theirs = _list(second, "Fremd")
    assert client.get("/api/search", params={"q": "x", "list_id": theirs["id"]}).status_code == 404


def test_ac5_every_kept_version_and_the_archive_of_a_dead_page(client, account):
    """MARK-9 AC-5: the text of older versions is searched too and names its date; a dead page's archive is searched
    and says so."""
    made = _list(client)
    entry = _save(client, "https://example.com/weg", made["id"]).json()
    old = _version(entry["id"], "Gästezimmer mit Balkon", at=clock.now() - timedelta(days=9))
    _version(entry["id"], "Heute nur noch Ferienwohnungen")
    _set(entry["id"], dead=True)
    found = _find(client, "balkon")
    item = found["items"][0]
    assert item["entry"]["dead"] is True
    assert item["hit"]["place"] == "text" and item["hit"]["version_id"] == old and item["hit"]["dead"] is True
    assert item["hit"]["at_local"] == (clock.now() - timedelta(days=9)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M")


def test_ac6_filters_found_in_state_and_tag_work_together(client, account, comments, monkeypatch):
    """MARK-9 AC-6: "Gefunden in" (a word only in a comment is found with "Überall" and "Kommentar", not with
    "Titel, Notiz und Seitentext" or "Nur Titel und Notiz"), the state, and all of them with the tag."""
    made = _list(client)
    in_title = _save(client, "https://example.com/1", made["id"], title="Pergola", tags=["Garten"],
                     watchers=[]).json()
    in_text = _save(client, "https://example.com/2", made["id"], tags=["Garten"]).json()
    _version(in_text["id"], "Eine Pergola aus Holz")
    in_comment = _save(client, "https://example.com/3", made["id"], watchers=[{"kind": "any"}]).json()
    comments.append(search.Found(entry_id=in_comment["id"], text="Pergola wäre schön", person_id=None))

    def ids(**params) -> set[int]:
        return set(_ids(_find(client, "pergola", **params)))

    assert ids() == {in_title["id"], in_text["id"], in_comment["id"]}
    assert ids(found_in="text") == {in_title["id"], in_text["id"]}
    assert ids(found_in="title") == {in_title["id"]}
    assert ids(found_in="comment") == {in_comment["id"]}
    comment_hit = _find(client, "pergola", found_in="comment")["items"][0]["hit"]
    assert comment_hit["place"] == "comment" and comment_hit["person"] is None
    _set(in_text["id"], dead=True)
    assert ids(state="dead") == {in_text["id"]}
    assert ids(state="unwatched") == {in_title["id"], in_text["id"]}
    monkeypatch.setattr(entries_service, "CHANGED", [lambda db, account_id: select(Entry.id).where(
        Entry.id == in_comment["id"])])
    assert ids(state="changed") == {in_comment["id"]}
    assert ids(tag="Garten", state="dead") == {in_text["id"]}
    assert ids(tag="Garten", found_in="title") == {in_title["id"]}
    assert client.get("/api/search", params={"q": "x", "found_in": "anywhere"}).status_code == 422
    assert client.get("/api/search", params={"q": "x", "state": "odd"}).status_code == 422


def test_ac7_the_places_in_one_version(client, account):
    """MARK-9 AC-7: a hit in the page text opens that version; it tells where the word stands in it."""
    made = _list(client)
    entry = _save(client, "https://example.com/a", made["id"]).json()
    version = _version(entry["id"], "Sauna hier, Sauna da, und noch eine SAUNA.")
    answer = client.get("/api/search/version", params={"entry_id": entry["id"], "version_id": version, "q": "sauna"})
    assert answer.status_code == 200
    found = answer.json()
    assert found["total"] == 3 and [one["match"] for one in found["places"]] == ["Sauna", "Sauna", "SAUNA"]
    other = _save(client, "https://example.com/b", made["id"]).json()
    assert client.get("/api/search/version", params={"entry_id": other["id"], "version_id": version,
                                                     "q": "sauna"}).status_code == 404


def test_ac7_ec6_a_long_page_with_a_common_word_opens_at_once(client, account):
    """MARK-9 AC-7, EC-6: the places in one version are found in one pass: 50 KB with "und" 2,000 times and 200 KB
    with "e" answer in well under a second each; at most ``VERSION_PLACES_MOST`` are shown, the count goes up to
    ``VERSION_COUNT_MOST`` and then says "more"."""
    made = _list(client)
    entry = _save(client, "https://example.com/a", made["id"]).json()
    common = _version(entry["id"], "Haus und Hof, Größe " * 2_500)
    started = time.perf_counter()
    found = client.get("/api/search/version", params={"entry_id": entry["id"], "version_id": common, "q": "und"})
    took = time.perf_counter() - started
    assert found.status_code == 200 and took < 1.5, took
    body = found.json()
    assert body["total"] == 2_500 and body["more"] is False and len(body["places"]) == search.VERSION_PLACES_MOST
    letters = _version(entry["id"], "e" * 100_000 + " Größe " + "e " * 50_000)
    started = time.perf_counter()
    many = client.get("/api/search/version", params={"entry_id": entry["id"], "version_id": letters, "q": "e"})
    took = time.perf_counter() - started
    assert many.status_code == 200 and took < 1.5, took
    assert many.json()["total"] == search.VERSION_COUNT_MOST and many.json()["more"] is True


# --- Edge cases -----------------------------------------------------------------------------------------------------


def test_ec1_nothing_found_and_an_empty_word_does_not_search(client, account):
    """MARK-9 EC-1, EC-4: no hit answers an empty page with the word; an empty word (blanks only) does not search."""
    made = _list(client)
    _save(client, "https://example.com/a", made["id"], title="Hotel")
    found = _find(client, "zeppelin")
    assert found["searched"] and found["total"] == 0 and found["items"] == [] and found["query"] == "zeppelin"
    empty = _find(client, "   ")
    assert empty["searched"] is False and empty["items"] == []


def test_ec2_umlauts_and_case_do_not_count_in_both_directions(client, account):
    """MARK-9 EC-2: "Grosse" finds "Größe", "ae" finds "ä", "oe" "ö", "ue" "ü", "ss" "ß", and the other way round,
    in fields and in the page text."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"], title="Größe 42").json()
    b = _save(client, "https://example.com/b", made["id"]).json()
    _version(b["id"], "Viel Ärger mit der Tür in der Straße")
    c = _save(client, "https://example.com/c", made["id"]).json()
    _version(c["id"], "Aerger und Groesse ausgeschrieben")
    assert _ids(_find(client, "GROSSE")) == [a["id"]]
    assert set(_ids(_find(client, "größe"))) == {a["id"], c["id"]}
    assert set(_ids(_find(client, "aerger"))) == {b["id"], c["id"]}
    assert set(_ids(_find(client, "ärger"))) == {b["id"], c["id"]}
    assert _ids(_find(client, "tuer")) == [b["id"]] and _ids(_find(client, "strasse")) == [b["id"]]
    hit = _find(client, "aerger")["items"]
    assert {item["hit"]["match"] for item in hit} == {"Ärger", "Aerger"}


def test_ec2_groesse_with_umlaut_finds_grosse_and_every_spelling_finds_every_other(client, account):
    """MARK-9 EC-2 "und umgekehrt": "Größe" finds "Grosse" (title and page text) as well as "Groesse" and "Größe";
    "Grosse" and "Groesse" find "Größe"; "Straße" finds "Strasse". The places in a version mark every spelling."""
    made = _list(client)
    bare = _save(client, "https://example.com/a", made["id"], title="Grosse Auswahl").json()
    in_text = _save(client, "https://example.com/b", made["id"]).json()
    version = _version(in_text["id"], "Die Grosse Auswahl, die Größe passt, in Groesse 42, an der Strasse")
    umlaut = _save(client, "https://example.com/c", made["id"], title="Größe 40").json()
    written = _save(client, "https://example.com/d", made["id"], note="Groesse 38").json()
    page_only = _save(client, "https://example.com/e", made["id"]).json()
    _version(page_only["id"], "Nur im Seitentext: die Grosse Auswahl")
    every = {bare["id"], in_text["id"], umlaut["id"], written["id"], page_only["id"]}
    assert set(_ids(_find(client, "Größe"))) == every
    assert {umlaut["id"], in_text["id"]} <= set(_ids(_find(client, "Grosse")))
    assert {umlaut["id"], in_text["id"], written["id"]} <= set(_ids(_find(client, "Groesse")))
    assert _ids(_find(client, "Straße")) == [in_text["id"]]
    places = client.get("/api/search/version", params={"entry_id": in_text["id"], "version_id": version,
                                                       "q": "Größe"}).json()
    assert [one["match"] for one in places["places"]] == ["Grosse", "Größe", "Groesse"] and places["total"] == 3
    matching = client.get("/api/entries", params={"list_id": made["id"], "q": "größe"})
    assert matching.status_code == 200
    assert {row["id"] for row in matching.json()["items"]} == every


def test_ec3_a_share_taken_back_or_left_hides_entries(client, account):
    """MARK-9 EC-3: a list no longer shared hides its entries and their text at once."""
    anna = make_account("anna")
    with new_client(anna) as second:
        theirs = _list(second, "Annas")
        entry = _save(second, "https://example.com/a", theirs["id"], note="Geheimtipp Rügen").json()
    _version(entry["id"], "Strandkorb an der Ostsee")
    _share(theirs["id"], account.id, "edit")
    assert _ids(_find(client, "strandkorb")) == [entry["id"]]
    with SessionLocal() as db:
        db.execute(ListShare.__table__.delete())
        db.commit()
    assert _find(client, "strandkorb")["total"] == 0 and _find(client, "ruegen")["total"] == 0


def test_ec4_special_characters_are_text(client, account):
    """MARK-9 EC-4: quotes, %, *, emoji and blanks at the ends are searched as text, without an error."""
    made = _list(client)
    words = 'Er sagte "Rabatt" von 100% auf alles* 🎉 heute'
    a = _save(client, "https://example.com/a", made["id"]).json()
    _version(a["id"], words)
    b = _save(client, "https://example.com/b", made["id"], note=words).json()
    for word in ['"rabatt"', "100%", "alles*", "🎉 heute", "  von 100%  ", 'sagte "']:
        assert set(_ids(_find(client, word))) == {a["id"], b["id"]}, word
    # Shorter than three letters: the page text is left out (B129), the fields still count.
    for word in ["%", "*", "🎉"]:
        assert _ids(_find(client, word)) == [b["id"]], word
    # A lone quotation mark opens a word group (MARK-29 EC-5): with nothing after it, nothing is searched.
    assert _find(client, '"')["searched"] is False
    for word in ['" OR "', "NEAR(a b)", "a AND b", "col:x", "^abc", "))(("]:
        assert client.get("/api/search", params={"q": word}).status_code == 200


def test_ec5_html_in_texts_stays_text(client, account):
    """MARK-9 EC-5: HTML or a script in a page text, note or comment comes back as the text it is."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"], note="<b>fett</b> markiert").json()
    _version(a["id"], "<script>alert('Tresor')</script>")
    places = client.get("/api/search/places", params={"entry_id": a["id"], "q": "tresor"}).json()["places"]
    assert places[0]["before"] == "<script>alert('" and places[0]["after"] == "')</script>"
    note = _find(client, "fett")["items"][0]["hit"]
    assert note["before"] == "<b>" and note["after"] == "</b> markiert"


def test_ec7_the_trash_hides_and_a_restore_brings_back(client, account):
    """MARK-9 EC-7: an entry in the trash is not found; brought back, it is again."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"], title="Liegestuhl").json()
    _version(a["id"], "Ein Strandliegestuhl")
    assert client.delete(f"/api/entries/{a['id']}").status_code == 204
    assert _find(client, "liegestuhl")["total"] == 0
    assert client.post(f"/api/entries/{a['id']}/restore").status_code == 200
    assert _ids(_find(client, "strandliege")) == [a["id"]]


def test_ec8_versions_the_keeping_removed_are_not_found_and_their_rows_go(client, account):
    """MARK-9 EC-8: text of versions removed by the keeping (MARK-4) or dropped by the server (MARK-18) is no longer
    found; the tidying takes their rows."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    gone = _version(a["id"], "Wort Alpakawolle", at=clock.now() - timedelta(days=5))
    dropped = _version(a["id"], "Wort Kaschmirwolle", at=clock.now() - timedelta(days=4))
    _version(a["id"], "Wort Baumwolle")
    with SessionLocal() as db:
        db.delete(db.get(Version, gone))
        version = db.get(Version, dropped)
        version.text, version.text_dropped = "", True
        db.commit()
    assert _find(client, "alpaka")["total"] == 0 and _find(client, "kaschmir")["total"] == 0
    assert _ids(_find(client, "baumwolle")) == [a["id"]]
    with SessionLocal() as db:
        assert search.tidy(db) >= 2
        assert set(db.scalars(select(SearchRow.version_id))) == set(db.scalars(select(Version.id).where(
            Version.text_dropped.is_(False))))


def test_ec9_one_entry_once_with_its_other_places_behind_more(client, account):
    """MARK-9 EC-9: a word in many versions of one entry shows the entry once; the others count as more places."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    for day in range(12):
        _version(a["id"], f"Tag {day}: Preis für Holzpellets", at=clock.now() - timedelta(days=day))
    found = _find(client, "holzpellets")
    assert _ids(found) == [a["id"]] and found["total"] == 1 and found["items"][0]["total_hits"] == 12
    places = client.get("/api/search/places", params={"entry_id": a["id"], "q": "holzpellets"}).json()
    assert places["total"] == 12 and places["places"][0]["before"] == "Tag 0: Preis für "
    for day in range(12, 60):
        _version(a["id"], f"Tag {day}: Holzpellets", at=clock.now() - timedelta(days=day))
    assert _find(client, "holzpellets")["items"][0]["total_hits"] == search.PLACES_MOST


def test_ec11_dates_in_the_account_zone(client, account):
    """MARK-9 EC-11: the date and time of a version are in the account's zone."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    berlin = datetime(2026, 12, 3, 23, 30, tzinfo=UTC) - timedelta(hours=1)
    _version(a["id"], "Wintergarten", at=berlin)
    assert client.put("/api/me/zone", json={"zone": "America/New_York"}).status_code == 204
    hit = _find(client, "wintergarten")["items"][0]["hit"]
    assert hit["at_local"] == "2026-12-03T17:30"
    assert client.put("/api/me/zone", json={"zone": "Europe/Berlin"}).status_code == 204
    assert _find(client, "wintergarten")["items"][0]["hit"]["at_local"] == "2026-12-03T23:30"


def test_order_fields_first_then_comments_then_page_text_newest_first_in_pages(client, account, comments):
    """MARK-9 AC-1, EC-6: hits in entry fields come first, then comments, then page text, each newest first; 20 per
    page with a next page."""
    made = _list(client)
    only_text = _save(client, "https://example.com/t", made["id"]).json()
    _version(only_text["id"], "Gartenhaus aus Holz")
    comment = _save(client, "https://example.com/c", made["id"]).json()
    comments.append(search.Found(entry_id=comment["id"], text="Gartenhaus!", person_id=account.id))
    field = _save(client, "https://example.com/f", made["id"], title="Gartenhaus").json()
    assert _ids(_find(client, "gartenhaus")) == [field["id"], comment["id"], only_text["id"]]
    for number in range(25):
        _save(client, f"https://example.com/n{number}", made["id"], title=f"Gartenhaus {number}")
    first = _find(client, "gartenhaus")
    assert len(first["items"]) == 20 and first["next"] == "20" and first["total"] == 28
    second = _find(client, "gartenhaus", cursor=first["next"])
    assert len(second["items"]) == 8 and second["next"] is None
    assert _ids(second)[-2:] == [comment["id"], only_text["id"]]


# --- The index ------------------------------------------------------------------------------------------------------


def test_versions_of_an_older_nexmark_are_indexed_in_the_background(client, account):
    """MARK-9 migration: versions written before the search existed (or by a copy) come into the index; while some
    wait the search says it is still being built."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    for number in range(search.CATCH_UP_SEARCH + 30):
        _version(a["id"], f"Fassung {number} mit Bergsee", hook=False)
    found = _find(client, "bergsee")
    assert found["building"] is True and _ids(found) == [a["id"]]
    cleanup.run_once()
    found = _find(client, "bergsee")
    assert found["building"] is False and found["items"][0]["total_hits"] == search.PLACES_MOST
    with SessionLocal() as db:
        assert db.scalar(select(text("count(*)")).select_from(SearchRow)) == search.CATCH_UP_SEARCH + 30


def test_copy_carries_the_newest_version_into_the_search(client, account):
    """MARK-9 with MARK-3 AC-14: the copy's first version (made without the hook) is found after catching up."""
    one = _list(client, "Eins")
    two = _list(client, "Zwei")
    a = _save(client, "https://example.com/a", one["id"]).json()
    with SessionLocal() as db:
        archive.version_dir(db.get(Version, _version(a["id"], "Hängematte mit Gestell"))).mkdir(parents=True)
    copied = client.post(f"/api/entries/{a['id']}/copy", json={"list_id": two["id"]})
    assert copied.status_code == 201, copied.text
    assert set(_ids(_find(client, "haengematte"))) == {a["id"], copied.json()["id"]}


def test_purged_entries_take_their_rows(client, account):
    """MARK-9 with MARK-3 EC-12: an entry that goes for good takes its rows out of the index."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    _version(a["id"], "Feuerschale")
    client.delete(f"/api/entries/{a['id']}")
    with SessionLocal() as db:
        entry = db.get(Entry, a["id"])
        entry.deleted_at = clock.now() - timedelta(days=31)
        db.commit()
        entries_service.purge_due(db)
        assert db.scalar(select(SearchRow.id).where(SearchRow.entry_id == a["id"])) is None


def test_backup_leaves_the_index_out_and_a_restore_builds_it_again(client, account, tmp_path):
    """MARK-9 with MARK-1 AC-4/5: the index is not in a backup's copy; after a restore it is dropped and built again
    from the versions."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    _version(a["id"], "Pizzaofen aus Stein")
    copy = tmp_path / "copy.db"
    source = sqlite3.connect(db_engine.url.database)
    target = sqlite3.connect(copy)
    source.backup(target)
    source.close()
    for step in backup_hooks.KEEP_OUT:
        step(target)
    target.commit()
    names = {name for (name,) in target.execute("SELECT name FROM sqlite_master")}
    assert "search_index" not in names and target.execute("SELECT count(*) FROM search_rows").fetchone()[0] == 0
    target.close()
    # A restore: the steps run on the restored database, the index goes and comes back.
    live = sqlite3.connect(db_engine.url.database)
    for step in backup_hooks.AFTER_RESTORE:
        if step is search._after_restore:
            step(live, tmp_path)
    live.commit()
    live.close()
    found = _find(client, "pizzaofen")
    assert _ids(found) == [a["id"]]


def test_comment_door_gets_only_entries_that_may_be_searched(client, account, comments):
    """MARK-9 with MARK-11: the door ``search.COMMENTS`` only ever sees entries the account may search."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"]).json()
    anna = make_account("anna")
    with new_client(anna) as second:
        hidden = _save(second, "https://example.com/h").json()
    comments.append(search.Found(entry_id=hidden["id"], text="Geheimnis", person_id=anna.id))
    comments.append(search.Found(entry_id=a["id"], text="Kein Geheimnis", person_id=anna.id))
    assert _ids(_find(client, "geheimnis")) == [a["id"]]


def test_note_writer_is_who_changed_the_note_last(client, account):
    """MARK-9 AC-2: "In der Notiz von <Person>" names who wrote the note last; older notes belong to who saved the
    entry."""
    made = _list(client)
    entry = _save(client, "https://example.com/a", made["id"], note="Erste Notiz Wombat").json()
    anna = make_account("anna")
    _share(made["id"], anna.id, "edit")
    with new_client(anna) as second:
        assert second.patch(f"/api/entries/{entry['id']}", json={"note": "Annas Notiz Wombat"}).status_code == 200
    hit = _find(client, "wombat")["items"][0]["hit"]
    assert hit["place"] == "note" and hit["person"]["name"] == "Anna"
    with SessionLocal() as db:
        db.execute(text("UPDATE entries SET note_by = NULL"))
        db.commit()
    with db_engine.begin() as connection:
        search._note_by_for_older_entries(connection)
    with SessionLocal() as db:
        assert db.get(Entry, entry["id"]).note_by == account.id


@pytest.mark.timing
# Building the index of 200,000 versions takes minutes on a slow machine; the limits that count are the 3 s below.
@pytest.mark.timeout(900)
def test_ec6_ten_thousand_entries_with_twenty_versions_each(client, account):
    """MARK-9 EC-6: 10,000 entries with 20 versions each: the search answers quickly and pages through."""
    made = _list(client)
    now = clock.now()
    with SessionLocal() as db:
        db.add_all([Entry(list_id=made["id"], url=f"https://example.com/{n}", url_key=f"https://example.com/{n}",
                          host="example.com", search_text=f"https://example.com/{n}", title_sort=f"{n:05d}",
                          created_at=now - timedelta(seconds=n), added_by=account.id) for n in range(10_000)])
        db.commit()
        ids = list(db.scalars(select(Entry.id).where(Entry.list_id == made["id"])))
        words = ["Wanderweg", "Ferienhaus", "Kaminofen", "Seeblick", "Fahrradtour"]
        db.add_all([Version(entry_id=entry_id, created_at=now - timedelta(days=day), folder=f"f{entry_id}-{day}",
                            text=f"Seite {entry_id} Tag {day}: {words[(entry_id + day) % 5]} und mehr Text "
                                 "über Urlaub, Preise und Bewertungen")
                    for entry_id in ids for day in range(20)])
        db.commit()
        search.catch_up(db)
    started = time.perf_counter()
    first = _find(client, "kaminofen")
    took = time.perf_counter() - started
    assert first["total"] == 10_000 and len(first["items"]) == search.PAGE and first["next"] == "20"
    assert took < 3.0, took
    started = time.perf_counter()
    later = _find(client, "kaminofen", cursor="9980")
    assert len(later["items"]) == 20 and later["next"] is None
    assert time.perf_counter() - started < 3.0
    # Words in this order are a word group in quotation marks since MARK-29 (AC-2).
    assert _ids(_find(client, f'"seite {ids[123]} tag 7:"')) == [ids[123]]
