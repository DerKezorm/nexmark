"""MARK-26 Lesemodus und Markierungen: a version as plain reading text (from the HTML copy when there is one, else from
its text), highlights in four colours with a note on places of that text, read by everybody who sees the list and made
by owner and "Bearbeiten", kept against the age limits, found by the search, in the export and the ZIP import, in the
MCP's ``read_entry`` and on the guest page with "Notizen zeigen". The page itself is ``mark26.test.tsx``."""

from __future__ import annotations

import csv
import io
import json
import threading
import time
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models_archive import Version
from app.models_reading import Highlight
from app.services import archive, browser, highlights, reader, scheduler, settings_service

from .conftest import make_account, new_client
from .test_mark4 import Engine, _fill, _html, _list, _save, _versions, make_site
from .test_mark12 import _link, _open
from .test_mark15 import _entries, _read, _run
from .test_mark16 import _file, _made, _manifest
from .test_mark17 import _key, _ok, _switch

ARTICLE = ("<!DOCTYPE html><html><head><title>Ferienhaus</title></head><body>"
           "<nav><a href='/'>Start</a> <a href='/blog'>Blog</a> Menü Menü Menü</nav>"
           "<header class='site-header'>Ferien am See – das Magazin</header>"
           "<article><h1>Ferienhaus am See</h1>"
           "<p>Das Haus liegt direkt am Wasser und hat einen eigenen Steg für das Boot der Familie.</p>"
           "<h2>Lage und Umgebung</h2>"
           "<p>Zum Dorf sind es zehn Minuten zu Fuß, der <a href='https://bahn.example/fahrplan'>Bahnhof</a> liegt "
           "gleich daneben, und <a href='javascript:alert(1)'>hier</a> steht nichts.</p>"
           "<ul><li>Sauna im Keller</li><li>Kamin im Wohnzimmer</li></ul>"
           "<blockquote>Der schönste Blick auf die Berge, den wir je hatten.</blockquote>"
           "</article>"
           "<aside class='sidebar'>Werbung: Jetzt buchen!</aside>"
           "<footer>Impressum Datenschutz Kontakt</footer></body></html>").encode()

TEXT = "Erste Zeile des Textes über das Ferienhaus.\nZweite Zeile mit dem Steg am See.\n\nDritte Zeile."


class ReadEngine(Engine):
    """The stand-in browser with an HTML copy of an article, or none."""

    def __init__(self, html: bytes | None = ARTICLE, **extra) -> None:
        super().__init__(**extra)
        self.html = html

    def __call__(self, visit: browser.Visit) -> browser.Rendered:
        rendered = super().__call__(visit)
        if rendered.error:
            return rendered
        if "html" in visit.copies:
            rendered.html, rendered.html_missing = (self.html, "") if self.html else (None, "too_large")
        if "pdf" in visit.copies:
            rendered.pdf, rendered.pdf_missing = None, "too_large"
        return rendered


@pytest.fixture
def site():
    return make_site()


@pytest.fixture
def engine() -> ReadEngine:
    made = ReadEngine()
    browser.ENGINE[0] = made
    return made


def _saved(client, site, url: str = "https://ferienhaus.example.com/", list_id: int | None = None) -> dict:
    site.add(url, _html())
    entry = _save(client, url, list_id if list_id is not None else _list(client)["id"])
    scheduler.run_pending()
    return entry


def _reader(client, entry_id: int, version_id: int) -> dict:
    answer = client.get(f"/api/entries/{entry_id}/versions/{version_id}/reader")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _whole(view: dict) -> str:
    return "\n".join(block["x"] for block in view["blocks"])


def _place(view: dict, words: str) -> tuple[int, int]:
    start = _whole(view).index(words)
    return start, start + len(words)


def _mark(client, entry_id: int, version_id: int, start: int, end: int, **body):
    return client.post(f"/api/entries/{entry_id}/versions/{version_id}/highlights",
                       json={"start": start, "end": end, **body})


def _marked(client, entry_id: int, version_id: int, words: str, **body) -> dict:
    view = _reader(client, entry_id, version_id)
    answer = _mark(client, entry_id, version_id, *_place(view, words), **body)
    assert answer.status_code == 201, answer.text
    return answer.json()


def _share(client, list_id: int, account_id: int, level: str) -> None:
    answer = client.put(f"/api/sharing/list/{list_id}/people/{account_id}", json={"level": level})
    assert answer.status_code == 200, answer.text


# --- The reading view (AC-1, AC-2, EC-2) ------------------------------------------------------------------------------


def test_ac1_ac2_the_reading_view_comes_from_the_html_copy_without_menus_and_kept(client, account, site, engine):
    """MARK-26 AC-1, AC-2: the version's HTML copy becomes headings, paragraphs, list points and quotes; menu, header,
    side box and footer stay out; only web links stay; the blocks are kept beside the version for the next time."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    view = _reader(client, entry["id"], version.id)
    assert view["source"] == "html" and view["may_mark"] is True
    kinds = [(block["k"], block["x"]) for block in view["blocks"]]
    assert ("h2", "Lage und Umgebung") in kinds
    assert ("li", "Sauna im Keller") in kinds and ("li", "Kamin im Wohnzimmer") in kinds
    assert ("quote", "Der schönste Blick auf die Berge, den wir je hatten.") in kinds
    whole = _whole(view)
    assert "eigenen Steg" in whole
    for gone in ("Menü", "Magazin", "Werbung", "Impressum"):
        assert gone not in whole
    [paragraph] = [block for block in view["blocks"] if "Bahnhof" in block["x"]]
    links = paragraph["a"]
    assert [link[2] for link in links] == ["https://bahn.example/fahrplan"]
    start, end, _href = links[0]
    assert paragraph["x"][start:end] == "Bahnhof"
    assert (archive.version_dir(version) / reader.READER_FILE).is_file()
    assert view["title"] and view["version"]["id"] == version.id


def test_ac2_without_a_copy_the_text_is_the_reading_view_one_line_one_paragraph(client, account, site):
    """MARK-26 AC-2: a version without HTML copy reads its text, one line one paragraph, empty lines out."""
    browser.ENGINE[0] = ReadEngine(html=None, text=TEXT)
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    view = _reader(client, entry["id"], version.id)
    assert view["source"] == "text"
    assert [block["x"] for block in view["blocks"]] == [line.strip() for line in version.text.splitlines()
                                                       if line.strip()]
    assert {block["k"] for block in view["blocks"]} == {"p"}
    assert reader.from_text(TEXT) == [{"k": "p", "x": line} for line in (
        "Erste Zeile des Textes über das Ferienhaus.", "Zweite Zeile mit dem Steg am See.", "Dritte Zeile.")]


def test_ec2_a_version_without_text_has_nothing_to_read_and_nothing_to_mark(client, account, site, engine):
    """MARK-26 EC-2: no text and no copy: no blocks, no marking (the page says "Für diese Fassung gibt es keinen
    Text zum Lesen.")."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    with SessionLocal() as db:
        row = db.get(Version, version.id)
        row.text, row.html_bytes = "", 0
        db.commit()
    (archive.version_dir(version) / archive.HTML_FILE).unlink()
    view = _reader(client, entry["id"], version.id)
    assert view["blocks"] == [] and view["may_mark"] is False
    assert _mark(client, entry["id"], version.id, 0, 3).status_code == 422


def test_a_short_outline_gives_way_to_the_longer_text(client, account, site):
    """MARK-26 AC-2: an HTML copy that yields less than a few lines (a page built by scripts) reads the text."""
    browser.ENGINE[0] = ReadEngine(html=b"<html><body><div id='app'>Laden</div></body></html>")
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    view = _reader(client, entry["id"], version.id)
    assert view["source"] == "text" and _whole(view).replace("\n", " ").startswith(version.text.split()[0])


# --- Highlights (AC-3, AC-4, AC-5, EC-1, EC-3, EC-5) ----------------------------------------------------------------


def test_ac3_ac5_make_change_and_remove_a_highlight_the_quote_is_the_servers(client, account, site, engine):
    """MARK-26 AC-3, AC-5: a highlight on places of the text with colour and note; the quote comes from the server's
    blocks; colour and note change; it goes again."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    made = _marked(client, entry["id"], version.id, "eigenen Steg", color="green", note="Für das Kanu")
    assert made["quote"] == "eigenen Steg" and made["color"] == "green" and made["note"] == "Für das Kanu"
    assert made["by"]["name"]
    view = _reader(client, entry["id"], version.id)
    assert [(mark["id"], mark["quote"]) for mark in view["highlights"]] == [(made["id"], "eigenen Steg")]
    changed = client.patch(f"/api/highlights/{made['id']}", json={"color": "pink", "note": "  Kanu passt  "})
    assert changed.status_code == 200 and changed.json()["color"] == "pink" and changed.json()["note"] == "Kanu passt"
    assert client.patch(f"/api/highlights/{made['id']}", json={"color": "purple"}).status_code == 422
    assert client.patch(f"/api/highlights/{made['id']}", json={"note": "x" * 2001}).status_code == 422
    assert client.delete(f"/api/highlights/{made['id']}").status_code == 204
    assert _reader(client, entry["id"], version.id)["highlights"] == []
    assert client.delete(f"/api/highlights/{made['id']}").status_code == 404


def test_ac3_the_places_must_hold_text_and_a_known_colour(client, account, site, engine):
    """MARK-26 AC-3: outside the text, empty, only space or an unknown colour: refused, nothing written."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    view = _reader(client, entry["id"], version.id)
    length = len(_whole(view))
    for start, end in ((5, 5), (8, 3), (-1, 4), (length - 2, length + 5)):
        assert _mark(client, entry["id"], version.id, start, end).status_code == 422
    gap = _whole(view).index("\n")
    assert _mark(client, entry["id"], version.id, gap, gap + 1).status_code == 422
    assert _mark(client, entry["id"], version.id, 0, 4, color="purple").status_code == 422
    assert _mark(client, entry["id"], version.id, 0, 4, note="x" * 2001).status_code == 422
    with SessionLocal() as db:
        assert db.scalars(select(Highlight)).all() == []


def test_ec3_highlights_never_overlap_but_may_touch(client, account, site, engine):
    """MARK-26 EC-3: a highlight over a part of another is refused with 409 ("Markierungen dürfen sich nicht
    überschneiden."); one right after another is fine; over two blocks too."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    view = _reader(client, entry["id"], version.id)
    start, end = _place(view, "eigenen Steg")
    assert _mark(client, entry["id"], version.id, start, end).status_code == 201
    for other in ((start - 3, start + 2), (start + 1, end - 1), (end - 1, end + 4), (start - 2, end + 2)):
        answer = _mark(client, entry["id"], version.id, *other)
        assert answer.status_code == 409 and answer.json()["detail"]["code"] == "highlight_overlap"
    assert _mark(client, entry["id"], version.id, end, end + 4).status_code == 201
    over_start = _whole(view).index("Sauna")
    assert _mark(client, entry["id"], version.id, over_start, over_start + 30).status_code == 201


def test_ec5_two_people_marking_the_same_place_at_once_end_in_one(client, account, site, engine):
    """MARK-26 EC-5: two highlights over the same place at the same moment: one is written, the other refused."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    start, end = _place(_reader(client, entry["id"], version.id), "eigenen Steg")
    results: list[str] = []
    gate = threading.Barrier(2)

    def one() -> None:
        with SessionLocal() as db:
            gate.wait()
            try:
                highlights.create(db, account.id, entry["id"], version.id, {"start": start, "end": end})
                results.append("made")
            except HTTPException as refused:
                results.append(refused.detail["code"])

    threads = [threading.Thread(target=one) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["highlight_overlap", "made"]


def test_ec1_ec9_reading_needs_the_list_marking_needs_edit(client, account, site, engine):
    """MARK-26 AC-4, EC-1, EC-9: "Lesen" sees the highlights but makes none; "Bearbeiten" makes, changes and removes
    any; strangers get 404 as for the entry."""
    lst = _list(client)
    entry = _saved(client, site, list_id=lst["id"])
    [version] = _versions(entry["id"])
    mine = _marked(client, entry["id"], version.id, "eigenen Steg")
    reader_account, editor_account, stranger_account = make_account("lena"), make_account("emil"), make_account("ute")
    _share(client, lst["id"], reader_account.id, "read")
    _share(client, lst["id"], editor_account.id, "edit")
    with new_client(reader_account) as lena:
        view = _reader(lena, entry["id"], version.id)
        assert view["may_mark"] is False and [mark["id"] for mark in view["highlights"]] == [mine["id"]]
        assert _mark(lena, entry["id"], version.id, 0, 4).status_code == 403
        assert lena.patch(f"/api/highlights/{mine['id']}", json={"color": "blue"}).status_code == 403
        assert lena.delete(f"/api/highlights/{mine['id']}").status_code == 403
        assert lena.get(f"/api/entries/{entry['id']}/highlights").status_code == 200
    with new_client(editor_account) as emil:
        assert _reader(emil, entry["id"], version.id)["may_mark"] is True
        assert _marked(emil, entry["id"], version.id, "Bahnhof")["by"]["name"] != mine["by"]["name"]
        assert emil.patch(f"/api/highlights/{mine['id']}", json={"color": "blue"}).status_code == 200
    with new_client(stranger_account) as ute:
        assert ute.get(f"/api/entries/{entry['id']}/versions/{version.id}/reader").status_code == 404
        assert _mark(ute, entry["id"], version.id, 0, 4).status_code == 404
        assert ute.patch(f"/api/highlights/{mine['id']}", json={"color": "blue"}).status_code == 404
        assert ute.get(f"/api/entries/{entry['id']}/highlights").status_code == 404
    other = _saved(client, site, "https://anders.example.com/")
    assert client.get(f"/api/entries/{other['id']}/versions/{version.id}/reader").status_code == 404


def test_ac6_every_highlight_of_the_entry_newest_version_first(client, account, site, engine):
    """MARK-26 AC-6: the box "Markierungen (n)" lists all highlights of the entry, newest version first, in their order
    inside a version, with who and the version's date."""
    entry = _saved(client, site)
    _fill(client, entry["id"], 1)
    old, new = _versions(entry["id"])
    _marked(client, entry["id"], old.id, "Bahnhof")
    _marked(client, entry["id"], old.id, "eigenen Steg")
    _marked(client, entry["id"], new.id, "Sauna im Keller", note="warm")
    found = client.get(f"/api/entries/{entry['id']}/highlights").json()["highlights"]
    assert [mark["quote"] for mark in found] == ["Sauna im Keller", "eigenen Steg", "Bahnhof"]
    assert [mark["version_id"] for mark in found] == [new.id, old.id, old.id]
    assert all(mark["by"]["name"] and mark["version_at"] for mark in found)


# --- Keeping (EC-4) ---------------------------------------------------------------------------------------------------


def test_ec4_versions_with_highlights_stay_against_ages_and_limits(client, account, site, engine):
    """MARK-26 EC-4: past the text age and over a list's limit, a version with highlights stays with its text; its
    screenshot still follows its age, and the reading view stays the same without it."""
    lst = _list(client)
    entry = _saved(client, site, list_id=lst["id"])
    _fill(client, entry["id"], 3)
    versions = _versions(entry["id"])
    marked = versions[1]
    before = _reader(client, entry["id"], marked.id)
    _marked(client, entry["id"], marked.id, "eigenen Steg")
    with SessionLocal() as db:
        for version in db.scalars(select(Version).where(Version.entry_id == entry["id"])):
            version.created_at = clock.now() - timedelta(days=40)
        db.commit()
    with SessionLocal() as db:
        settings_service.save(db, {"keep_text": "30d", "keep_shots": "30d"})
        archive.apply_ages(db)
    left = _versions(entry["id"])
    assert [version.id for version in left] == [versions[0].id, marked.id, versions[-1].id]
    kept = next(version for version in left if version.id == marked.id)
    assert kept.text and not kept.text_dropped and kept.shot_dropped
    after = _reader(client, entry["id"], marked.id)
    assert after["blocks"] == before["blocks"] and len(after["highlights"]) == 1
    # Over a limit ("die letzten 10", the server's count): the surplus never holds it.
    with SessionLocal() as db:
        surplus = [version.id for version in archive._surplus(db, entry["id"], 1)]
    assert surplus == [versions[-1].id]


# --- Trash and accounts (EC-7, EC-8) ----------------------------------------------------------------------------------


def test_ec7_trash_and_back_keeps_them_gone_for_good_takes_them(client, account, site, engine):
    """MARK-26 EC-7: in the trash and back the highlights are there; purged, they go with the entry."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    _marked(client, entry["id"], version.id, "eigenen Steg")
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    assert client.get(f"/api/entries/{entry['id']}/highlights").status_code == 404
    assert client.post(f"/api/entries/{entry['id']}/restore").status_code == 200
    assert len(client.get(f"/api/entries/{entry['id']}/highlights").json()["highlights"]) == 1
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    with SessionLocal() as db:
        from app.models_entries import Entry
        from app.services import entries as entry_service

        db.get(Entry, entry["id"]).deleted_at = clock.now() - timedelta(days=60)
        db.commit()
        entry_service.purge_due(db)
        assert db.scalars(select(Highlight)).all() == []


def test_ec8_a_deleted_accounts_highlight_stays_without_a_name(client, account, site, engine):
    """MARK-26 EC-8: the operator deletes the account that set a highlight; it stays, "Ehemaliges Konto"."""
    from .conftest import PASSWORD

    lst = _list(client)
    entry = _saved(client, site, list_id=lst["id"])
    [version] = _versions(entry["id"])
    ben = make_account("ben")
    _share(client, lst["id"], ben.id, "edit")
    with new_client(ben) as other:
        _marked(other, entry["id"], version.id, "eigenen Steg", note="Von Ben")
    gone = client.request("DELETE", f"/api/accounts/{ben.id}", json={"current_password": PASSWORD})
    assert gone.status_code == 204, gone.text
    [mark] = client.get(f"/api/entries/{entry['id']}/highlights").json()["highlights"]
    assert mark["by"] is None and mark["note"] == "Von Ben"


# --- Search (AC-8) ----------------------------------------------------------------------------------------------------


def test_ac8_the_search_finds_quote_and_note_of_a_highlight(client, account, site, engine):
    """MARK-26 AC-8: the words of a highlight and of its note are found "In einer Markierung" with the version; not
    when searching only comments."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    made = _marked(client, entry["id"], version.id, "eigenen Steg", note="Kanuverleih fragen")
    found = client.get("/api/search", params={"q": "kanuverleih"}).json()
    assert [item["entry"]["id"] for item in found["items"]] == [entry["id"]]
    hit = found["items"][0]["hit"]
    assert hit["place"] == "highlight" and hit["ref"] == {"highlight": made["id"], "version_id": version.id}
    places = client.get("/api/search/places", params={"q": "eigenen steg", "entry": entry["id"]})
    if places.status_code == 200:
        assert "highlight" in [one["place"] for one in places.json()["places"]]
    assert client.get("/api/search", params={"q": "kanuverleih", "found_in": "comment"}).json()["items"] == []
    client.delete(f"/api/highlights/{made['id']}")
    assert client.get("/api/search", params={"q": "kanuverleih"}).json()["items"] == []


# --- Export and import (AC-9) -----------------------------------------------------------------------------------------


def test_ac9_the_export_has_the_highlights_and_the_zip_brings_them_back(client, account, site, engine):
    """MARK-26 AC-9: bookmarks HTML and CSV carry the quotes with their notes, the ZIP each version's highlights with
    their places; the ZIP import puts them back on the same places."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    _marked(client, entry["id"], version.id, "eigenen Steg", color="blue", note="Kanu")
    page = _file(client, _made(client, format="html")).decode()
    assert "„eigenen Steg“ – Kanu" in page
    table = list(csv.reader(io.StringIO(_file(client, _made(client, format="csv")).decode("utf-8-sig"))))
    assert table[0][-1] in ("Markierungen", "Highlights") and table[1][-1] == "„eigenen Steg“ – Kanu"
    data = _file(client, _made(client, format="zip", shots=True, copies=True))
    manifest, _names, _handle = _manifest(data)
    [shown] = manifest["entries"][0]["versions"][0]["highlights"]
    assert shown["quote"] == "eigenen Steg" and shown["color"] == "blue" and shown["note"] == "Kanu"
    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"), skip_known=True, watchers="none")
        assert done["state"] == "done"
        [made] = _entries(other.id)
        [copy] = _versions(made.id)
        view = _reader(ben, made.id, copy.id)
        assert view["blocks"], view
        [mark] = view["highlights"]
        assert (mark["start"], mark["end"], mark["quote"], mark["color"], mark["note"]) == (
            shown["start"], shown["end"], "eigenen Steg", "blue", "Kanu")


def test_ac9_the_import_finds_a_moved_quote_and_skips_a_lost_one(client, account, site, engine):
    """MARK-26 AC-9: a highlight whose places no longer hold its quote lands on the first place of the quote; one
    whose quote is gone or that would overlap is left out."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    with SessionLocal() as db:
        row = db.get(Version, version.id)
        assert highlights.restore(db, entry["id"], row, {"quote": "eigenen Steg", "start": 0}, None)
        assert not highlights.restore(db, entry["id"], row, {"quote": "Steg für", "start": 0}, None)
        assert not highlights.restore(db, entry["id"], row, {"quote": "gibt es nicht", "start": 0}, None)
        db.commit()
        [mark] = db.scalars(select(Highlight)).all()
        assert mark.color == "yellow"
    view = _reader(client, entry["id"], version.id)
    assert (view["highlights"][0]["start"], view["highlights"][0]["end"]) == _place(view, "eigenen Steg")


# --- MCP and guests (AC-10, AC-11) ------------------------------------------------------------------------------------


def test_ac10_read_entry_gives_the_highlights(client, account, site, engine):
    """MARK-26 AC-10: the MCP's read_entry has the highlights with text, colour, note and the version's date."""
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    _marked(client, entry["id"], version.id, "eigenen Steg", note="Kanu")
    _switch(client)
    secret = _key(client, right="read")["secret"]
    [mark] = _ok(secret, "read_entry", entry_id=entry["id"])["highlights"]
    assert mark["text"] == "eigenen Steg" and mark["color"] == "yellow" and mark["note"] == "Kanu"
    assert mark["version_at"]
    found = _ok(secret, "search", query="kanu")
    assert [(item["entry"]["id"], item["found_in"]) for item in found["results"]] == [(entry["id"], "highlight")]


def test_ac11_guests_see_highlights_only_with_show_notes(client, account, site, engine):
    """MARK-26 AC-11: the guest page shows the highlights (text, colour, note, no names) only with "Notizen
    zeigen"."""
    lst = _list(client)
    entry = _saved(client, site, list_id=lst["id"])
    [version] = _versions(entry["id"])
    _marked(client, entry["id"], version.id, "eigenen Steg", color="green", note="Kanu")
    token = _link(client, lst["id"])
    assert "highlights" not in _open(token).json()["entries"][0]
    _link(client, lst["id"], options={"show_notes": True})
    [mark] = _open(token).json()["entries"][0]["highlights"]
    assert mark == {"text": "eigenen Steg", "color": "green", "note": "Kanu"}


# --- Size (EC-10) -----------------------------------------------------------------------------------------------------


def test_ec10_a_long_page_with_many_links_reads_in_time_through_the_api(client, account, site, engine):
    """MARK-26 EC-10: a page of 12,000 links in one block, each on its own line, opens in the reading view in under
    3 seconds, through the API as the page asks for it."""
    links = "".join(f'<a href="https://example.com/{n}">Verweis {n}</a><br>' for n in range(12000))
    engine.html = f"<html><body><article><p>{links}</p></article></body></html>".encode()
    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    began = time.monotonic()
    view = _reader(client, entry["id"], version.id)
    assert time.monotonic() - began < 3
    assert sum(len(block.get("a", [])) for block in view["blocks"]) > 1000


def test_ec10_a_long_page_reads_in_time(client, account):
    """MARK-26 EC-10: half a million characters become blocks in under 3 seconds, from text and from HTML."""
    line = "Ein langer Absatz über das Ferienhaus am See mit Steg und Garten und Blick auf die Berge. " * 10
    text = "\n".join([line] * 550)
    page = "<html><body><article>" + "".join(f"<p>{line}</p>" for _ in range(550)) + "</article></body></html>"
    began = time.monotonic()
    from_text = reader.from_text(text)
    from_html = reader.from_html(page)
    assert time.monotonic() - began < 3
    assert sum(len(block["x"]) for block in from_text) <= reader.TEXT_MOST
    assert sum(len(block["x"]) for block in from_html) <= reader.TEXT_MOST
    assert json.dumps(from_html)
