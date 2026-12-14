"""MARK-5 Wächter: kinds and sentences, noise, prices, words, beats, defaults of a list, areas, "Jetzt prüfen",
pausing, several watchers, rights, refusals, failures, a restart and changes by two people. The pages come from the
stand-in transport and browser of ``test_mark4``; the clock moves instead of waiting."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app import clock
from app.db import SessionLocal
from app.db import engine as db_engine
from app.models_archive import Version
from app.models_entries import Entry, EntryWatcher
from app.models_watch import WatchEvent
from app.services import browser, entries, noise, page_meta, prices, scheduler, settings_service, watchers

from .conftest import make_account, new_client
from .test_mark3 import _share
from .test_mark4 import Engine, Site, _image, _list, _save, make_site

HOST = "https://shop.example.com/"


def _page(*paragraphs: str, title: str = "Ferienhaus") -> bytes:
    body = "".join(f"<p>{line}</p>" for line in paragraphs)
    return f"<html><head><title>{title}</title></head><body><main>{body}</main></body></html>".encode()


BASE = ("Ein ruhiges Ferienhaus direkt am See mit Steg und Garten.", "Drei Schlafzimmer, zwei Bäder, große Terrasse.",
        "Anreise samstags, Abreise samstags, Haustiere erlaubt.", "Stand: 12.12.2026, 14:02 Uhr, 1.234 Aufrufe")


@pytest.fixture
def site() -> Site:
    return make_site()


@pytest.fixture
def engine() -> Engine:
    return make_engine()


def make_engine() -> Engine:
    """The stand-in browser of these tests: the areas it finds are set per test (``areas_found``)."""
    made = Engine()
    made.areas_found: dict[str, str | None] = {}
    made.boxes = [[0, 0, 1280, 200, "#preis", "1.090 €"]]
    made.facts = None

    def render(visit: browser.Visit) -> browser.Rendered:
        made.visits.append(visit)
        return browser.Rendered(final_url=visit.url, status=200, text=made.text, title="", shot=_image("JPEG"),
                                shot_size=(1280, 900), boxes=made.boxes,
                                areas={area: made.areas_found.get(area) for area in visit.areas}, facts=made.facts)

    browser.ENGINE[0] = render
    return made


def _later(hours: float = 6.01) -> None:
    clock.shift(timedelta(hours=hours))


def _round() -> list[scheduler.Job]:
    """Rounds until nothing is due any more (a round takes at most "Abrufe gleichzeitig")."""
    done: list[scheduler.Job] = []
    for _ in range(20):
        jobs = scheduler.run_pending()
        if not jobs:
            break
        done.extend(jobs)
    return done


def _watched(client, site, *paragraphs: str, url: str = HOST, **spec) -> dict:
    """An entry with one watcher, its first look done (the page learnt)."""
    site.add(url, _page(*paragraphs))
    made = _list(client, f"Liste {len(site.pages)}")
    entry = _save(client, url, made["id"], watchers=[spec])
    _round()
    return entry


def _watchers(client, entry_id: int) -> dict:
    answer = client.get(f"/api/entries/{entry_id}/watchers")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _events(entry_id: int) -> list[WatchEvent]:
    with SessionLocal() as db:
        found = list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry_id).order_by(WatchEvent.id)))
        for event in found:
            db.expunge(event)
        return found


def _change(client, site, entry_id: int, *paragraphs: str, url: str = HOST, hours: float = 6.01) -> dict:
    site.add(url, _page(*paragraphs))
    _later(hours)
    _round()
    return _watchers(client, entry_id)["watchers"][0]


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


# --- Kinds, several watchers (AC-1, AC-11) ---------------------------------------------------------------------------


def test_ac1_ac11_kinds_add_each_own_beat_and_remove(client, account, site, engine):
    """MARK-5 AC-1, AC-11: the four kinds can be set; "Wächter hinzufügen" gives a second watcher with its own kind
    and beat; "Wächter entfernen" removes one; a PDF allows only every change."""
    entry = _watched(client, site, *BASE, kind="price", every="15m")
    answer = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "word_appears", "words": ["buchbar"],
                                                                     "every": "1d"})
    assert answer.status_code == 200, answer.text
    seen = answer.json()
    assert seen["follows_default"] is False
    assert [(row["spec"]["kind"], row["spec"]["every"]) for row in seen["watchers"]] == [("price", "15m"),
                                                                                           ("word_appears", "1d")]
    for kind in ("any", "word_gone"):
        extra = {"words": ["ausverkauft"]} if kind == "word_gone" else {}
        assert client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": kind, **extra}).status_code == 200
    first = seen["watchers"][0]["id"]
    left = client.delete(f"/api/entries/{entry['id']}/watchers/{first}").json()["watchers"]
    assert [row["spec"]["kind"] for row in left] == ["word_appears", "any", "word_gone"]
    # A PDF: only every change ("Nur Seite tot" is no watcher at all).
    site.add("https://pdf.example.com/prospekt.pdf", b"%PDF-1.4 Prospekt", kind="application/pdf")
    pdf = _save(client, "https://pdf.example.com/prospekt.pdf", entry["list"]["id"])
    _later(0.1)
    _round()
    assert _watchers(client, pdf["id"])["file_only"] is True
    refused = client.post(f"/api/entries/{pdf['id']}/watchers", json={"kind": "price"})
    assert refused.status_code == 422 and _code(refused) == "file_only"
    assert client.post(f"/api/entries/{pdf['id']}/watchers", json={"kind": "any"}).status_code == 200


def test_ec5_mark4_a_file_change_is_seen_by_its_checksum(client, account, site, engine):
    """MARK-4 EC-5 with MARK-5: a PDF changes: "Datei geändert"."""
    site.add("https://shop.example.com/a.pdf", b"%PDF-1.4 eins", kind="application/pdf")
    made = _list(client)
    entry = _save(client, "https://shop.example.com/a.pdf", made["id"], watchers=[{"kind": "any"}])
    _round()
    site.add("https://shop.example.com/a.pdf", b"%PDF-1.4 zwei", kind="application/pdf")
    _later()
    _round()
    assert [event.sentence["key"] for event in _events(entry["id"])] == ["file_changed"]


# --- Every change, noise (AC-2, AC-3) ------------------------------------------------------------------------------


def test_ac2_a_changed_paragraph_counts_with_its_sentence_and_makes_a_version(client, account, site, engine):
    """MARK-5 AC-2 (and MARK-4 AC-4): a changed and a new paragraph: "1 Absatz geändert, 1 neu", a version with the
    reason "change", the sentence at the entry and an event with the versions before and after."""
    entry = _watched(client, site, *BASE, kind="any")
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["last_result"]["key"] == "learnt" and row["state"] == "watching"
    row = _change(client, site, entry["id"], BASE[0], "Vier Schlafzimmer, zwei Bäder, große Terrasse.", *BASE[2:],
                  "Neu: Sauna im Garten.")
    assert row["state"] == "changed"
    assert row["last_sentence"] == {"key": "paragraphs", "values": {"changed": 1, "added": 1, "removed": 0}}
    detail = client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]
    assert detail["last_sentence"]["key"] == "paragraphs" and detail["last_change_at"]
    events = _events(entry["id"])
    assert len(events) == 1 and events[0].kind == "change" and events[0].notify is True
    with SessionLocal() as db:
        versions = list(db.scalars(select(Version).where(Version.entry_id == entry["id"]).order_by(Version.id)))
    assert [version.reason for version in versions] == ["first", "change"]
    assert events[0].version_before == versions[0].id and events[0].version_after == versions[1].id
    assert versions[1].sentence["key"] == "paragraphs" and versions[1].watcher_id == row["id"]


def test_ac3_noise_never_counts_own_exclusions_and_a_threshold(client, account, site, engine):
    """MARK-5 AC-3: only the time and the counter changed: nothing; an excluded part changes: nothing; a small change
    under the threshold of 20 %: nothing, a bigger one counts."""
    assert noise.normalize("Stand: 12.12.2026, 14:02 Uhr") == noise.normalize("Stand: 13.12.2026, 09:15 Uhr")
    assert noise.normalize("1.234 Aufrufe") == noise.normalize("1.299 Aufrufe")
    assert noise.normalize("Preis 1.090 €") != noise.normalize("Preis 1.190 €")
    more = BASE + ("Der Garten hat Obstbäume, einen Grill und eine Hängematte.",
                   "Bis zum Bäcker sind es zehn Minuten zu Fuß, zum Bahnhof zwanzig.",
                   "Bettwäsche und Handtücher liegen bereit, die Küche ist voll ausgestattet.",
                   "Im Winter heizt ein Kaminofen das Wohnzimmer.")
    entry = _watched(client, site, *more, kind="any", threshold=20)
    row = _change(client, site, entry["id"], *more[:3], "Stand: 13.12.2026, 09:15 Uhr, 1.299 Aufrufe", *more[4:])
    assert row["state"] == "watching" and row["last_result"]["key"] == "unchanged"
    row = _change(client, site, entry["id"], more[0] + "!", *more[1:])
    assert row["last_result"]["key"] == "below_threshold" and row["state"] == "watching"
    row = _change(client, site, entry["id"], "Ganz anders.", "Alles neu.", "Wirklich alles.", *more[3:5])
    assert row["state"] == "changed"
    # An exclusion: its text is left out (the browser reads it).
    engine.areas_found = {"#werbung": "Heute im Angebot: Liegestuhl"}
    other = _watched(client, site, BASE[0], "Heute im Angebot: Liegestuhl", url="https://werbung.example.com/",
                     kind="any", exclusions=[{"selector": "#werbung", "name": "Werbung"}])
    engine.areas_found = {"#werbung": "Heute im Angebot: Sonnenschirm"}
    row = _change(client, site, other["id"], BASE[0], "Heute im Angebot: Sonnenschirm",
                  url="https://werbung.example.com/")
    assert row["last_result"]["key"] == "unchanged"
    assert engine.visits[-1].areas == ("#werbung",)


# --- Prices (AC-4, AC-16, EC-2, EC-3) ----------------------------------------------------------------------------------


def test_ec3_prices_in_other_currencies_and_spellings():
    """MARK-5 EC-3: "1.299,00 €", "$1,299.00", "1 299,00 €", "349,-", "EUR 12.50", "CHF 1'290.–" are understood."""
    cases = {"1.299,00 €": (1299.0, "€"), "$1,299.00": (1299.0, "$"), "1 299,00 €": (1299.0, "€"),
             "349,-": (349.0, "€"), "EUR 12.50": (12.5, "€"), "CHF 1'290.–": (1290.0, "CHF"), "£5": (5.0, "£"),
             "ab 1.090 € pro Woche": (1090.0, "€")}
    for written, (value, currency) in cases.items():
        found = prices.find(written)
        assert [(price.value, price.currency) for price in found] == [(value, currency)], written
    assert prices.find("ab 1.090 € pro Woche")[0].unit == "pro Woche"
    assert prices.find("1,5 kg Mehl, Zimmer 12") == []


def test_ac4_price_changes_falls_and_below_target_with_sentences(client, account, site, engine):
    """MARK-5 AC-4: "fällt" counts only a fall, "sich ändert" both ways, "unter Zielpreis" only crossing the target;
    sentences with the old and new price and per cent."""
    falls = _watched(client, site, "Preis: 349 €", kind="price")
    row = _change(client, site, falls["id"], "Preis: 379 €")
    assert row["state"] == "watching" and row["last_result"]["key"] == "price_up"
    row = _change(client, site, falls["id"], "Preis: 299 €")
    assert row["last_sentence"] == {"key": "price_down", "values": {"new": 299.0, "currency": "€", "unit": "",
                                                                     "old": 379.0, "percent": -21}}
    changes = _watched(client, site, "Preis: 1.190 €", url="https://b.example.com/", kind="price",
                       price_when="changes")
    row = _change(client, site, changes["id"], "Preis: 1.290 €", url="https://b.example.com/")
    assert row["last_sentence"]["key"] == "price_up" and row["last_sentence"]["values"]["percent"] == 8
    below = _watched(client, site, "Preis: 1.240 €", url="https://c.example.com/", kind="price",
                     price_when="below", target=1100)
    row = _change(client, site, below["id"], "Preis: 1.150 €", url="https://c.example.com/")
    assert row["state"] == "watching" and _events(below["id"]) == []
    row = _change(client, site, below["id"], "Preis: 1.090 €", url="https://c.example.com/")
    assert row["state"] == "target" and row["last_sentence"]["key"] == "price_below"
    assert _events(below["id"])[0].kind == "target"
    assert client.get(f"/api/entries/{below['id']}").json()["price"] == 1090.0


def test_ac16_ec2_the_one_main_price_is_found_none_or_two_need_an_area(client, account, site, engine, monkeypatch):
    """MARK-5 AC-16, EC-2: one price on the page is found when saving ("Preis erkannt") and by the watcher; two
    different prices or none: "Bereich wählen"."""
    entries.FETCH[0] = page_meta.fetch
    site.add("https://haus.example.com/", _page("Ferienhaus am See", "1.240 € pro Woche"))
    made = _list(client)
    seen = client.post("/api/entries/preview", json={"url": "https://haus.example.com/", "list_id": made["id"]})
    assert seen.status_code == 200, seen.text
    assert seen.json()["price"]["text"] == "1.240 € pro Woche"
    entry = _save(client, "https://haus.example.com/", made["id"], watchers=[{"kind": "price"}])
    _round()
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["found_price"]["value"] == 1240.0 and row["found_price"]["unit"] == "pro Woche"
    assert client.get(f"/api/entries/{entry['id']}/price").json()["price"]["value"] == 1240.0
    two = _watched(client, site, "Hauptsaison 1.240 €, Nebensaison 1.090 €", url="https://zwei.example.com/", kind="price")
    row = _watchers(client, two["id"])["watchers"][0]
    assert row["state"] == "no_price" and row["found_price"] is None
    assert client.post("/api/watch/price", json={"text": "Gefunden: 1.090 € pro Woche"}).json()["price"]["value"] \
        == 1090.0


# --- Words (AC-5, EC-7) ----------------------------------------------------------------------------------------------


def test_ac5_ec7_words_appear_or_go_whatever_the_spelling(client, account, site, engine):
    """MARK-5 AC-5, EC-7: "buchbar oder lieferbar": one appears, with the area in the sentence; "ausverkauft oder
    vergriffen": one goes; "BUCHBAR", "verfuegbar" for "verfügbar", "Strasse" for "Straße" count."""
    appears = _watched(client, site, "Termine Juli: leider belegt", kind="word_appears", words=["buchbar", "lieferbar"])
    row = _change(client, site, appears["id"], "Termine Juli: jetzt BUCHBAR")
    assert row["state"] == "target"
    assert row["last_sentence"] == {"key": "word_appears", "values": {"word": "buchbar", "words": ["buchbar"]}}
    gone = _watched(client, site, "Leider ausverkauft und vergriffen", url="https://g.example.com/",
                    kind="word_gone", words=["ausverkauft", "vergriffen"])
    row = _change(client, site, gone["id"], "Leider vergriffen", url="https://g.example.com/")
    assert row["state"] == "target" and row["last_sentence"]["values"]["word"] == "ausverkauft"
    assert watchers._present("Wieder verfuegbar in der Strasse", ["verfügbar", "Straße"]) == ["verfügbar", "Straße"]
    assert watchers._present("Unverfügbar", ["verfügbar"]) == []
    # In an area, the sentence names it.
    engine.areas_found = {"#termine": "Juli: belegt"}
    area = _watched(client, site, "Seite", url="https://t.example.com/", kind="word_appears", words=["buchbar"],
                    area={"selector": "#termine", "name": "Termine Juli"})
    engine.areas_found = {"#termine": "Juli: buchbar"}
    row = _change(client, site, area["id"], "Seite", url="https://t.example.com/")
    assert row["last_sentence"]["values"] == {"word": "buchbar", "words": ["buchbar"], "area": "Termine Juli"}


def test_ec8_a_target_that_is_no_number_and_an_empty_word_are_refused(client, account, site, engine):
    """MARK-5 EC-8: target "abc", an empty word: refused naming the field; blanks around a word go."""
    entry = _watched(client, site, *BASE, kind="any")
    answer = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "price", "price_when": "below",
                                                                     "target": "abc"})
    assert answer.status_code == 422 and answer.json()["detail"]["field"] == "target"
    answer = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "word_appears", "words": ["  "]})
    assert answer.status_code == 422 and answer.json()["detail"]["field"] == "words"
    made = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "word_appears", "words": [" buchbar "]})
    assert made.json()["watchers"][-1]["spec"]["words"] == ["buchbar"]


# --- Beats (AC-6, EC-6) -----------------------------------------------------------------------------------------------


def test_ac6_ec6_five_beats_default_six_hours_and_the_servers_shortest(client, account, site, engine):
    """MARK-5 AC-6, EC-6: five beats, 6 hours by default; the operator raises the shortest to 1 hour: shorter ones
    can't be chosen, the existing ones run hourly."""
    entry = _watched(client, site, *BASE, kind="any")
    seen = _watchers(client, entry["id"])
    assert seen["allowed_every"] == ["15m", "1h", "6h", "1d", "7d"] and seen["watchers"][0]["spec"]["every"] == "6h"
    fast = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "price", "every": "15m"}).json()
    fast_id = fast["watchers"][-1]["id"]
    _later(0.3)
    _round()
    with SessionLocal() as db:
        settings_service.save(db, {"shortest_interval": "1h"})
    seen = _watchers(client, entry["id"])
    assert seen["allowed_every"] == ["1h", "6h", "1d", "7d"]
    assert [row["spec"]["every"] for row in seen["watchers"] if row["id"] == fast_id] == ["1h"]
    refused = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any", "every": "15m"})
    assert refused.status_code == 422 and refused.json()["detail"]["field"] == "every_too_short"
    with SessionLocal() as db:
        checked = db.get(EntryWatcher, fast_id).last_check_at
    _later(0.3)  # 15 minutes are over, the hour is not: no check
    _round()
    with SessionLocal() as db:
        assert db.get(EntryWatcher, fast_id).last_check_at == checked
    _later(0.75)
    _round()
    with SessionLocal() as db:
        assert db.get(EntryWatcher, fast_id).last_check_at > checked


# --- Defaults of a list (AC-7, AC-14, AC-17, AC-18) -----------------------------------------------------------------


def test_ac7_ac17_new_entries_get_the_lists_defaults_and_become_own_when_changed(client, account, site, engine):
    """MARK-5 AC-7, AC-17: a list with two default watchers: a new entry has both and is "Vorgabe"; changing one
    makes it "Eigene"; a list without defaults: no watcher ("kein Wächter")."""
    site.add(HOST, _page(*BASE))
    made = _list(client, "Mit Vorgabe", watch_defaults=[{"kind": "price"}, {"kind": "word_appears",
                                                                             "words": ["buchbar"]}])
    entry = _save(client, HOST, made["id"])
    seen = _watchers(client, entry["id"])
    assert seen["follows_default"] is True and [row["spec"]["kind"] for row in seen["watchers"]] == ["price",
                                                                                                    "word_appears"]
    row = seen["watchers"][0]
    changed = client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"every": "1d"}).json()
    assert changed["follows_default"] is False
    back = client.post(f"/api/entries/{entry['id']}/watchers/default").json()
    assert back["follows_default"] is True and back["watchers"][0]["spec"]["every"] == "6h"
    empty = _list(client, "Ohne Vorgabe")
    plain = _save(client, "https://leer.example.com/", empty["id"])
    assert plain["watchers"] == [] and _watchers(client, plain["id"])["watchers"] == []
    listed = client.get("/api/entries", params={"list_id": empty["id"]}).json()
    assert listed["counts"]["watched"] == 0


def test_ac14_new_defaults_apply_to_following_entries_only_when_asked(client, account, site, engine):
    """MARK-5 AC-14: new defaults are for new entries; with "auf bestehende anwenden" also for the entries with
    "Vorgabe" ("3 von 6"); "Eigene" stay; "Bearbeiten" may do it."""
    made = _list(client, "Urlaub", watch_defaults=[{"kind": "any"}])
    ids = [_save(client, f"https://h{number}.example.com/", made["id"])["id"] for number in range(6)]
    for entry_id in ids[3:]:
        assert client.patch(f"/api/entries/{entry_id}", json={"watchers": [{"kind": "price"}]}).status_code == 200
    seen = client.get(f"/api/lists/{made['id']}/watchers").json()
    assert (seen["total"], seen["following"], seen["own"]) == (6, 3, 3)
    assert [row["follows_default"] for row in seen["entries"]].count(True) == 3
    editor = make_account("anna")
    _share(made["id"], editor.id, "edit")
    with new_client(editor) as other:
        answer = other.put(f"/api/lists/{made['id']}/watch-defaults",
                           json={"watch_defaults": [{"kind": "word_appears", "words": ["frei"]}]})
        assert answer.status_code == 200
    kinds = {row["id"]: [spec["kind"] for spec in row["watchers"]]
             for row in client.get(f"/api/lists/{made['id']}/watchers").json()["entries"]}
    assert all(kinds[entry_id] == ["any"] for entry_id in ids[:3])  # not applied: they keep the old ones
    with new_client(editor) as other:
        other.put(f"/api/lists/{made['id']}/watch-defaults",
                  json={"watch_defaults": [{"kind": "word_appears", "words": ["frei"]}, {"kind": "any"}],
                        "apply": True})
    kinds = {row["id"]: [spec["kind"] for spec in row["watchers"]]
             for row in client.get(f"/api/lists/{made['id']}/watchers").json()["entries"]}
    assert all(kinds[entry_id] == ["word_appears", "any"] for entry_id in ids[:3])
    assert all(kinds[entry_id] == ["price"] for entry_id in ids[3:])
    newest = _save(client, "https://neu.example.com/", made["id"])
    assert [spec["kind"] for spec in newest["watchers"]] == ["word_appears", "any"]


def test_ac18_a_following_entry_moved_follows_the_new_list_an_own_one_keeps(client, account, site, engine):
    """MARK-5 AC-18: "Vorgabe" moved: the new list's defaults (none there: no watcher); "Eigene" keeps its own."""
    first = _list(client, "A", watch_defaults=[{"kind": "price"}])
    second = _list(client, "B", watch_defaults=[{"kind": "any", "every": "1d"}])
    third = _list(client, "C")
    following = _save(client, "https://f.example.com/", first["id"])
    own = _save(client, "https://o.example.com/", first["id"], watchers=[{"kind": "word_gone", "words": ["weg"]}])
    for entry, target in ((following, second), (own, second)):
        assert client.post(f"/api/entries/{entry['id']}/move", json={"list_id": target["id"]}).status_code == 200
    assert [row["spec"]["kind"] for row in _watchers(client, following["id"])["watchers"]] == ["any"]
    assert [row["spec"]["kind"] for row in _watchers(client, own["id"])["watchers"]] == ["word_gone"]
    client.post(f"/api/entries/{following['id']}/move", json={"list_id": third["id"]})
    assert _watchers(client, following["id"])["watchers"] == []


# --- Areas (AC-8, EC-1) ---------------------------------------------------------------------------------------------


def test_ac8_ec1_only_the_area_counts_and_a_missing_area_says_so(client, account, site, engine):
    """MARK-5 AC-8, EC-1: with an area only its text counts (the browser reads it); "Ganze Seite" removes it; an
    area gone: "Bereich fehlt", no change."""
    engine.areas_found = {"#preis": "1.090 €"}
    entry = _watched(client, site, *BASE, kind="any", area={"selector": "#preis", "name": "Preis"})
    row = _change(client, site, entry["id"], "Alles anders auf der Seite", "Wirklich alles")
    assert row["last_result"]["key"] == "unchanged" and engine.visits[-1].areas == ("#preis",)
    engine.areas_found = {"#preis": "1.190 €"}
    row = _change(client, site, entry["id"], "Alles anders auf der Seite", "Wirklich alles")
    assert row["state"] == "changed" and row["last_sentence"]["values"]["area"] == "Preis"
    engine.areas_found = {}
    row = _change(client, site, entry["id"], "Umgebaut")
    assert row["state"] == "area_missing"
    assert row["last_result"] == {"key": "area_missing", "values": {"area": "Preis"}}
    assert [event.kind for event in _events(entry["id"])] == ["change", "area_missing"]
    # A name is needed; "Ganze Seite" removes the area and learns the page anew.
    answer = client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}",
                          json={"area": {"selector": "#preis", "name": " "}})
    assert answer.status_code == 422 and answer.json()["detail"]["field"] == "area_name"
    whole = client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"area": None}).json()
    assert "area" not in whole["watchers"][0]["spec"] and whole["watchers"][0]["state"] == "watching"


# --- Jetzt prüfen, pausing (AC-9, AC-10, EC-9) ---------------------------------------------------------------------


def test_ac9_ec9_check_now_at_once_and_only_one_check_for_a_double_click(client, account, site, engine):
    """MARK-5 AC-9, EC-9: "Jetzt prüfen" checks at once; twice in a row, one check; while one runs, none more."""
    entry = _watched(client, site, *BASE, kind="any")
    row = _watchers(client, entry["id"])["watchers"][0]
    before = site.count("shop.example.com", "/")
    _later(0.2)
    for _ in range(2):
        assert client.post(f"/api/entries/{entry['id']}/watchers/{row['id']}/check").json()["asked"] is True
    _round()
    _round()
    assert site.count("shop.example.com", "/") == before + 1
    with SessionLocal() as db:
        db.get(Entry, entry["id"]).running_since = clock.now()
        db.commit()
    assert client.post(f"/api/entries/{entry['id']}/watchers/{row['id']}/check").json()["asked"] is False


def test_ac10_pausing_names_who_and_when_and_stops_the_checks(client, account, site, engine):
    """MARK-5 AC-10: paused: no checks, the card names who and when; "Fortsetzen" checks again."""
    entry = _watched(client, site, *BASE, kind="any")
    row = _watchers(client, entry["id"])["watchers"][0]
    paused = client.post(f"/api/entries/{entry['id']}/watchers/{row['id']}/pause").json()["watchers"][0]
    assert paused["paused"] is True and paused["paused_by"]["id"] == account.id and paused["next_check_at"] is None
    before = site.count("shop.example.com", "/")
    _later(30)
    _round()
    # Only the daily check whether the page is still there (MARK-6 AC-5) fetches it; the watcher does not look.
    assert site.count("shop.example.com", "/") == before + 1
    assert _watchers(client, entry["id"])["watchers"][0]["last_check_at"] == row["last_check_at"]
    resumed = client.post(f"/api/entries/{entry['id']}/watchers/{row['id']}/resume").json()["watchers"][0]
    assert resumed["paused"] is False
    _later(0.01)
    _round()
    assert site.count("shop.example.com", "/") == before + 2
    assert _watchers(client, entry["id"])["watchers"][0]["last_check_at"] != row["last_check_at"]


# --- Several watchers, notifications (AC-11) -------------------------------------------------------------------------


def test_ac11_each_watcher_its_own_sentence_and_at_most_one_notification_an_hour(client, account, site, engine):
    """MARK-5 AC-11: price and "Auf Lager" at once, each with its own event; two changes of one watcher within an
    hour: one to tell; the other watcher tells anyway."""
    site.add(HOST, _page("Preis: 349 €", "Leider ausverkauft"))
    made = _list(client)
    entry = _save(client, HOST, made["id"], watchers=[{"kind": "price", "every": "15m", "price_when": "changes"},
                                                      {"kind": "word_appears", "words": ["Auf Lager"],
                                                       "every": "15m"}])
    _round()
    _change(client, site, entry["id"], "Preis: 299 €", "Jetzt Auf Lager", hours=0.3)
    _change(client, site, entry["id"], "Preis: 279 €", "Jetzt Auf Lager", hours=0.3)
    events = _events(entry["id"])
    assert [(event.sentence["key"], event.notify) for event in events] == [("price_down", True),
                                                                          ("word_appears", True),
                                                                          ("price_down", False)]
    assert events[0].watcher_id != events[1].watcher_id
    _change(client, site, entry["id"], "Preis: 259 €", "Jetzt Auf Lager", hours=1)
    assert _events(entry["id"])[-1].notify is True


def test_ac15_edit_may_change_watchers_read_only_sees_them(client, account, site, engine):
    """MARK-5 AC-15: "Bearbeiten" adds, changes, pauses and removes like the owner; "Lesen" sees, the server
    refuses."""
    entry = _watched(client, site, *BASE, kind="any")
    editor, reader = make_account("anna"), make_account("bert")
    _share(entry["list"]["id"], editor.id, "edit")
    _share(entry["list"]["id"], reader.id, "read")
    with new_client(editor) as other:
        made = other.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "price"}).json()
        new_id = made["watchers"][-1]["id"]
        assert other.patch(f"/api/entries/{entry['id']}/watchers/{new_id}", json={"every": "1d"}).status_code == 200
        assert other.post(f"/api/entries/{entry['id']}/watchers/{new_id}/pause").json()["watchers"][-1]["paused"]
        assert other.delete(f"/api/entries/{entry['id']}/watchers/{new_id}").status_code == 200
    with new_client(reader) as other:
        assert len(other.get(f"/api/entries/{entry['id']}/watchers").json()["watchers"]) == 1
        watcher_id = _watchers(client, entry["id"])["watchers"][0]["id"]
        for answer in (other.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "price"}),
                       other.patch(f"/api/entries/{entry['id']}/watchers/{watcher_id}", json={"every": "1d"}),
                       other.post(f"/api/entries/{entry['id']}/watchers/{watcher_id}/pause"),
                       other.delete(f"/api/entries/{entry['id']}/watchers/{watcher_id}")):
            assert answer.status_code == 403 and _code(answer) == "read_only"


# --- Refusals, failures, restart, two people (EC-4, EC-5, EC-10, EC-11) ---------------------------------------------


def test_ec4_three_refusals_daily_and_the_beat_returns(client, account, site, engine):
    """MARK-5 EC-4: 403 three times: "Gesperrt", no change, daily; then 200: the beat it had."""
    entry = _watched(client, site, *BASE, kind="any")
    site.add(HOST, b"no", status=403)
    for tries in range(1, 4):
        _later(6.01 if tries == 1 else 24)
        _round()
        row = _watchers(client, entry["id"])["watchers"][0]
        assert row["state"] == "blocked" and row["blocks"] == tries
    assert row["daily"] is True and row["last_result"]["values"] == {"status": 403, "tries": 3, "daily": True}
    assert row["blocked_status"] == 403 and _events(entry["id"]) == []
    with SessionLocal() as db:
        found = db.get(EntryWatcher, row["id"])
        assert found.next_check_at - found.last_check_at == timedelta(days=1)
    site.add(HOST, _page(*BASE))
    _later(24.1)
    _round()
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["state"] == "watching" and row["blocks"] == 0 and row["daily"] is False
    with SessionLocal() as db:
        found = db.get(EntryWatcher, row["id"])
        assert found.next_check_at - found.last_check_at == timedelta(hours=6)


def test_ec5_after_a_failure_the_last_successful_check_counts(client, account, site, engine):
    """MARK-5 EC-5: a failed check between two good ones; the comparison is with the last good one."""
    entry = _watched(client, site, *BASE, kind="any")
    site.add(HOST, b"kaputt", status=500)
    _later()
    _round()
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["last_ok"] is False and row["last_result"]["key"] == "failed" and row["state"] == "watching"
    row = _change(client, site, entry["id"], *BASE)
    assert row["last_result"]["key"] == "unchanged" and _events(entry["id"]) == []


def test_ec10_after_a_restart_due_checks_run_once_nothing_twice(client, account, site, engine):
    """MARK-5 EC-10: the server stood still for hours at a 15-minute beat: one check per watcher, one event."""
    entry = _watched(client, site, "Preis: 349 €", kind="price", every="15m")
    site.add(HOST, _page("Preis: 299 €"))
    before = site.count("shop.example.com", "/")
    _later(5)
    scheduler.forget()  # a restart forgets what was in memory; the due times lie in the database
    _round()
    _round()
    assert site.count("shop.example.com", "/") == before + 1
    assert len(_events(entry["id"])) == 1


def test_ec11_two_people_change_one_watcher_the_last_wins_per_field(client, account, site, engine):
    """MARK-5 EC-11: A changes the beat, B then the words: both stay; both change the beat: the later counts."""
    entry = _watched(client, site, *BASE, kind="word_appears", words=["buchbar"])
    editor = make_account("anna")
    _share(entry["list"]["id"], editor.id, "edit")
    row = _watchers(client, entry["id"])["watchers"][0]
    client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"every": "1d"})
    with new_client(editor) as other:
        other.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"words": ["frei"]})
    spec = _watchers(client, entry["id"])["watchers"][0]["spec"]
    assert spec["every"] == "1d" and spec["words"] == ["frei"]
    with new_client(editor) as other:
        other.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"every": "1h"})
    client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}", json={"every": "7d"})
    assert _watchers(client, entry["id"])["watchers"][0]["spec"]["every"] == "7d"


# --- The cards (AC-12, AC-13) ----------------------------------------------------------------------------------------


def test_ac12_ac13_rows_carry_each_watchers_state_and_opening_sees_a_change(client, account, site, engine):
    """MARK-5 AC-12, AC-13: every row carries the state of each watcher (last check, next, result); "Neu geändert"
    stays until somebody opens the entry."""
    entry = _watched(client, site, "Preis: 312 €", kind="price", price_when="changes")
    row = client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]
    state = row["watch_states"][0]
    assert state["state"] == "watching" and state["found_price"]["value"] == 312.0
    assert state["last_check_at"] and state["next_check_at"] and state["last_ok"] is True
    _change(client, site, entry["id"], "Preis: 299 €")
    row = client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]
    assert row["watch_states"][0]["state"] == "changed" and row["changed"] is True
    assert row["last_sentence"]["key"] == "price_down" and row["last_change"] == ""
    changed = client.get("/api/entries", params={"list_id": entry["list"]["id"], "filter": "changed"}).json()
    assert [each["id"] for each in changed["items"]] == [entry["id"]]
    # A refresh of the open page sees nothing; opening it does.
    client.get(f"/api/entries/{entry['id']}")
    assert client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]["changed"] is True
    client.get(f"/api/entries/{entry['id']}", params={"opened": True})
    row = client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]
    assert row["watch_states"][0]["state"] == "watching" and row["changed"] is False
    changed = client.get("/api/entries", params={"list_id": entry["list"]["id"], "filter": "changed"}).json()
    assert changed["items"] == []
    assert client.get(f"/api/entries/{entry['id']}/events").json()["events"][0]["sentence"]["key"] == "price_down"


def test_mark5_entries_following_defaults_get_their_rows_once_at_the_update(client, account):
    """Entries saved before MARK-5 that followed their list's defaults get them as rows once."""
    made = _list(client, "Alt", watch_defaults=[{"kind": "price"}])
    entry = _save(client, "https://alt.example.com/", made["id"])
    with db_engine.begin() as connection:
        connection.execute(text("DELETE FROM entry_watchers"))
        watchers._rows_for_entries_following_defaults(connection)
    with SessionLocal() as db:
        found = list(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry["id"])))
    assert [row.spec for row in found] == [{"kind": "price", "every": "6h", "price_when": "falls"}]
    assert found[0].state == "watching" and found[0].next_check_at is not None
    assert json.dumps(found[0].spec)


# --- Test findings, round 1: T1 and T8 (AC-19, AC-20, EC-12, EC-13, EC-14) --------------------------------------------


def _shop(*, ld: dict | None = None, head: str = "", body: str = "") -> bytes:
    """A shortened product page of a shop, made up for these tests: the shop's data in JSON-LD and the price written
    in pieces, the recommended price struck through beside it."""
    script = f'<script type="application/ld+json">{json.dumps(ld)}</script>' if ld else ""
    return (f"<html><head><title>Fernseher</title>{script}{head}</head><body><main><h1>Fernseher 55 Zoll</h1>"
            f"{body}<p>Zubehör: Wandhalter 39,99 €</p><p>Versand 4,95 €</p></main></body></html>").encode()


OFFER = {"@context": "https://schema.org/", "@type": "BuyAction", "object": {
    "@type": "Product", "name": "Fernseher 55 Zoll",
    "offers": [{"@type": "Offer", "price": 749, "priceCurrency": "EUR", "itemCondition": "https://schema.org/NewCondition",
                "priceSpecification": {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/StrikethroughPrice",
                                       "price": 999, "priceCurrency": "EUR"}}],
    "hasVariant": [{"@type": "Product", "name": "65 Zoll", "offers": {"@type": "Offer", "price": 1199, "priceCurrency": "EUR"}}]}}
PIECES = '<div class="price"><span class="uvp">UVP 999,– €</span><span>749,</span><span>-</span><span>€</span></div>'


def test_ac19_the_shops_own_data_comes_first(client, account, site, engine):
    """MARK-5 AC-19 (Testbefund T8): without an area the shop's own data counts first: the offer of the product in
    JSON-LD (not its variant, not the strike-through price), else microdata ``itemprop="price"``, else
    ``product:price:amount``; when the browser built the page, its reading counts too."""
    site.add("https://markt.example.com/tv", _shop(ld=OFFER, body=PIECES))
    made = _list(client)
    entries.FETCH[0] = page_meta.fetch
    seen = client.post("/api/entries/preview", json={"url": "https://markt.example.com/tv", "list_id": made["id"]})
    assert seen.json()["price"]["value"] == 749.0 and seen.json()["price"]["currency"] == "€"
    entry = _save(client, "https://markt.example.com/tv", made["id"], watchers=[{"kind": "price"}])
    _round()
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["state"] == "watching" and row["found_price"]["value"] == 749.0
    assert client.get(f"/api/entries/{entry['id']}/price").json()["price"]["value"] == 749.0
    # Microdata, then the product meta tags; several different offers of one source are no price of it.
    micro = _shop(body='<p><span itemprop="price" content="749.00">749,- €</span><meta itemprop="priceCurrency" '
                       'content="EUR"> statt 999 €</p>')
    assert prices.main("", facts=prices.facts_of_html(micro.decode())).value == 749.0
    meta = _shop(head='<meta property="product:price:amount" content="749.00">'
                      '<meta property="product:price:currency" content="EUR">')
    found = prices.facts_of_html(meta.decode()).offer
    assert (found.value, found.currency) == (749.0, "€")
    two = {"@type": "Product", "offers": [{"@type": "Offer", "price": 749, "priceCurrency": "EUR"},
                                           {"@type": "Offer", "price": 699, "priceCurrency": "EUR"}]}
    assert prices.facts_of_html(_shop(ld=two).decode()).offer is None
    # A page whose data only the browser sees.
    engine.facts = {"ld": [json.dumps(OFFER)], "metas": [], "props": [], "struck": []}
    site.add("https://js.example.com/tv", _shop(body="<div id='app'></div>"))
    later = _save(client, "https://js.example.com/tv", made["id"], watchers=[{"kind": "price"}])
    _round()
    assert _watchers(client, later["id"])["watchers"][0]["found_price"]["value"] == 749.0


def test_ec12_a_bare_number_in_an_area_is_the_price_in_the_pages_currency(client, account, site, engine):
    """MARK-5 EC-12 (Testbefund T8): the click hit only "749," of a price written in pieces: in the area that bare
    number is the price, in the page's currency; a share or a code is no price."""
    engine.areas_found = {"#preis": "749,"}
    entry = _watched(client, site, "Fernseher 55 Zoll", "Versand 4,95 €", kind="price",
                     area={"selector": "#preis", "name": "Preis"})
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["state"] == "watching"
    assert row["found_price"] == {"value": 749.0, "currency": "€", "unit": "", "text": "749,"}
    engine.areas_found = {"#preis": "699,"}
    row = _change(client, site, entry["id"], "Fernseher 55 Zoll", "Versand 4,95 €")
    assert row["state"] == "changed" and row["last_sentence"]["values"]["new"] == 699.0
    assert prices.main("-40% 128GB", area=True) is None
    # The browser extension's bar: the currency comes with the text (MARK-13).
    answer = client.post("/api/watch/price", json={"text": "749,", "currency": "EUR"}).json()["price"]
    assert (answer["value"], answer["currency"]) == (749.0, "€")


def test_ec13_struck_prices_are_passed_over(client, account, site, engine):
    """MARK-5 EC-13 (Testbefund T8): a price after "UVP", "statt", "vorher", "RRP", "was" or shown struck through
    (``del``, ``s``, ``line-through``, the browser's reading) is not the price, in an area as on the whole page."""
    engine.areas_found = {"#preis": "-25 % UVP 999,– € 749,- €"}
    entry = _watched(client, site, "Fernseher", kind="price", area={"selector": "#preis", "name": "Preis"})
    assert _watchers(client, entry["id"])["watchers"][0]["found_price"]["value"] == 749.0
    for written in ("statt 999 € jetzt 749 €", "vorher 999,00 € 749,00 €", "RRP £999 £749", "Was: $999 Now $749",
                    "UVP¹ 999,– € 749,- €"):
        assert prices.main(written).value == 749.0, written
        assert prices.main(written, area=True).value == 749.0, written
    assert prices.main("UVP 999,– €", area=True) is None
    page = "<p><del>999,– €</del> 749,- €</p><p><s>899 €</s></p><p style='text-decoration: line-through'>949 €</p>"
    facts = prices.facts_of_html(page, "999,– € 749,- € 899 € 949 €")
    assert prices.main("999,– € 749,- € 899 € 949 €", facts=facts).value == 749.0
    assert prices.main("999,– € 749,- €", area=True, facts=facts).value == 749.0
    seen = prices.facts_of_parts({"struck": ["999,– €"]}, "999,– € 749,- €")
    assert prices.main("999,– € 749,- €", area=True, facts=seen).value == 749.0
    # The struck texts the browser extension's picker read beside the block (MARK-13).
    answer = client.post("/api/watch/price", json={"text": "999,– € 749,- €", "struck": ["999,– €"]}).json()
    assert answer["price"]["value"] == 749.0


def test_ac20_ec14_a_chosen_area_is_read_on_the_newest_version_at_once(client, account, site, engine):
    """MARK-5 AC-20, EC-14 (Testbefunde T1, T8): choosing an area reads it on the newest version at once, before the
    next check; an area without a price says so with its name ("Im gewählten Bereich steht kein Preis")."""
    engine.boxes = [[0, 0, 1280, 200, "#preis", "UVP 999,– € 749,- €"], [0, 200, 1280, 60, "#titel", "Fernseher"]]
    entry = _watched(client, site, "Hauptsaison 1.240 €, Nebensaison 1.090 €", kind="price")
    row = _watchers(client, entry["id"])["watchers"][0]
    assert row["state"] == "no_price"
    hits = len(site.hits)
    answer = client.get(f"/api/entries/{entry['id']}/price", params={"selector": "#preis"}).json()
    assert answer["known"] is True and answer["price"]["value"] == 749.0
    assert client.get(f"/api/entries/{entry['id']}/price", params={"selector": "#weg"}).json() == \
        {"price": None, "known": False}
    chosen = client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}",
                          json={"area": {"selector": "#preis", "name": "Preis"}}).json()["watchers"][0]
    assert len(site.hits) == hits
    assert chosen["state"] == "watching" and chosen["found_price"]["value"] == 749.0
    with SessionLocal() as db:
        assert db.get(Entry, entry["id"]).price == 749.0
    wrong = client.patch(f"/api/entries/{entry['id']}/watchers/{row['id']}",
                         json={"area": {"selector": "#titel", "name": "Titel"}}).json()["watchers"][0]
    assert wrong["state"] == "no_price" and wrong["found_price"] is None
    assert wrong["last_result"] == {"key": "no_price", "values": {"area": "Titel"}}
