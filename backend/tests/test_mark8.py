"""MARK-8 Benachrichtigungen: the ways (mail, ntfy, nexsift) with tests and their trouble, beats per kind, list and
entry, quiet hours and the daily and weekly moments in the person's zone, bundles, the mail's words and its links to
unsubscribe, a way that fails and comes back, notices that are no longer due. ntfy and nexsift are small HTTP servers
on this machine (the home network allowed); mail is caught by the post module's ``catch_mail``; the clock moves."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models import Account
from app.models_entries import Entry
from app.models_lists import ListShare
from app.models_notify import NotifyItem, NotifySend
from app.models_watch import WatchEvent
from app.services import notify, settings_service, watchers
from app.vendor.nexpost import testing

from .conftest import make_account, new_client
from .test_mark3 import _share
from .test_mark4 import Engine, Site, _list, _save, make_site
from .test_mark5 import _page, make_engine

BERLIN = ZoneInfo("Europe/Berlin")
EVIL = "<img src=x onerror=alert(1)> Ferienhaus 🏡"


@pytest.fixture
def site() -> Site:
    return make_site()


@pytest.fixture
def engine() -> Engine:
    return make_engine()


class Hook:
    """A stand-in ntfy or nexsift: keeps every POST (path and JSON), answers ``status``."""

    def __init__(self, status: int = 200) -> None:
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.status = status
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers.get("content-length") or 0)
                outer.posts.append((self.path, json.loads(self.rfile.read(size) or b"{}")))
                self.send_response(outer.status)
                self.send_header("content-length", "0")
                self.end_headers()

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def ntfy():
    hook = Hook()
    yield hook
    hook.close()


@pytest.fixture
def sift():
    hook = Hook(status=202)
    yield hook
    hook.close()


def _home(allowed: bool = True) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"home_network": allowed})


def _mail_server() -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"smtp_host": "smtp.example.com", "smtp_from": "mark@example.com",
                                   "public_url": "https://mark.example.com"})


def _confirm(account_id: int, language: str = "de") -> None:
    with SessionLocal() as db:
        row = db.get(Account, account_id)
        row.email = row.email or f"{row.name}@example.com"
        row.email_confirmed = True
        row.language = language
        db.commit()


def _ways(client, **body) -> dict:
    answer = client.put("/api/notify", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _setup(client, ntfy: Hook | None = None, sift: Hook | None = None, zone: str = "Europe/Berlin", **more) -> dict:
    _home()
    with SessionLocal() as db:  # the words in German, unless a test says otherwise (EC-12)
        for row in db.scalars(select(Account).where(Account.language == "")):
            row.language = "de"
        db.commit()
    assert client.put("/api/me/zone", json={"zone": zone}).status_code == 204
    body: dict[str, Any] = dict(more)
    if ntfy is not None:
        body["ntfy"] = {"on": True, "server": ntfy.url, "topic": "nexmark-test"}
    if sift is not None:
        body["nexsift"] = {"on": True, "url": f"{sift.url}/api/v1/hook/abc123"}
    return _ways(client, **body)


def _at(moment: datetime) -> None:
    clock.shift(moment - clock.now())


def _to(hour: int, minute: int = 0, zone: ZoneInfo = BERLIN, weekday: int | None = None) -> None:
    """The clock on to the next time it shows ``hour:minute`` in the zone (forward only)."""
    _at(notify.next_moment(clock.now(), time(hour, minute), zone, weekday))


def _run() -> int:
    with SessionLocal() as db:
        return notify.run(db)


def _fire(entry_id: int, kind: str = "change", key: str = "price_down", values: dict | None = None, *,
          notify_: bool = True, watcher_id: int | None = None) -> int:
    """An event as a watcher (MARK-5) or the dead check (MARK-6) writes it, with every hook."""
    values = values if values is not None else {"old": 1240, "new": 1090, "percent": -12, "currency": "€"}
    with SessionLocal() as db:
        event = WatchEvent(entry_id=entry_id, watcher_id=watcher_id, kind=kind, sentence={"key": key, "values": values},
                           notify=notify_, created_at=clock.now())
        db.add(event)
        db.flush()
        for hook in watchers.ON_EVENT:
            hook(db, event)
        db.commit()
        return event.id


def _dead(entry_id: int) -> int:
    return _fire(entry_id, "dead", "dead", {"reason": "http_404", "since": clock.now().isoformat()})


def _entry(client, site, url: str = "https://ferienhaus.example.com/", list_id: int | None = None,
           name: str = "Urlaub 2027", title: str = "Ferienhaus am See") -> dict:
    site.add(url, _page("Preis: 1.240 €", title=title))
    made = list_id or _list(client, name)["id"]
    entry = _save(client, url, made)
    with SessionLocal() as db:
        db.get(Entry, entry["id"]).own_title = title
        db.commit()
    return entry


def _items(state: str | None = None) -> list[NotifyItem]:
    with SessionLocal() as db:
        query = select(NotifyItem).order_by(NotifyItem.id)
        if state:
            query = query.where(NotifyItem.state == state)
        found = list(db.scalars(query))
        for row in found:
            db.expunge(row)
        return found


def _sends() -> list[NotifySend]:
    with SessionLocal() as db:
        found = list(db.scalars(select(NotifySend).order_by(NotifySend.id)))
        for row in found:
            db.expunge(row)
        return found


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


# --- Ways, tests, wrong input (AC-1, AC-3, AC-5, AC-6, EC-2, EC-9, EC-10) ----------------------------------------------


def test_ac1_ac3_ac5_ac6_defaults_no_way_quiet_hours_and_moments(client, account):
    """MARK-8 AC-1, AC-3, AC-5, AC-6: a new account has no way ticked, quiet hours on 22:00 to 07:00, the daily
    summary at 18:00, the weekly letter on Sunday at 18:00, and the defaults price, word, dead at once, every change
    daily."""
    found = client.get("/api/notify").json()
    assert {way: found["ways"][way]["on"] for way in ("mail", "ntfy", "nexsift")} == {
        "mail": False, "ntfy": False, "nexsift": False}
    assert found["quiet"] == {"on": True, "from": "22:00", "to": "07:00"}
    assert found["daily"] == "18:00" and found["weekly"] == {"day": 6, "time": "18:00"}
    assert found["defaults"] == {"price": "now", "word": "now", "dead": "now", "any": "daily"}
    assert found["trouble"] == {}


def test_ec2_ec9_mail_needs_a_server_wrong_input_is_refused_and_trimmed(client, account):
    """MARK-8 EC-2, EC-9: without a mail server mail cannot be chosen; a server without http/https, an empty topic,
    one with spaces and nexsift without an address are refused with their field; spaces at the ends go."""
    found = client.get("/api/notify").json()["ways"]["mail"]
    assert found["ready"] is False and found["server"] is False
    answer = client.put("/api/notify", json={"mail": True})
    assert answer.status_code == 422 and _code(answer) == "mail_not_ready"
    for body, field in (
        ({"ntfy": {"on": True, "server": "ntfy.example.net", "topic": "a"}}, "ntfy.server"),
        ({"ntfy": {"on": True, "server": "https://ntfy.example.net", "topic": ""}}, "ntfy.topic"),
        ({"ntfy": {"on": True, "server": "https://ntfy.example.net", "topic": "mein thema"}}, "ntfy.topic"),
        ({"nexsift": {"on": True, "url": ""}}, "nexsift.url"),
        ({"nexsift": {"on": True, "url": "ftp://sift.example.net/hook"}}, "nexsift.url"),
        ({"quiet": {"from": "25:00"}}, "quiet.from"),
        ({"weekly": {"day": 7}}, "weekly.day"),
    ):
        answer = client.put("/api/notify", json=body)
        assert answer.status_code == 422, body
        assert answer.json()["detail"]["fields"] == [field], body
    saved = _ways(client, ntfy={"on": True, "server": "  https://ntfy.example.net/  ", "topic": "  nexmark-1  "},
                  nexsift={"on": True, "url": "  https://sift.example.net/api/v1/hook/xyz  "})
    assert saved["ways"]["ntfy"]["server"] == "https://ntfy.example.net"
    assert saved["ways"]["ntfy"]["topic"] == "nexmark-1"
    assert saved["ways"]["nexsift"]["url"] == "https://sift.example.net/api/v1/hook/xyz"
    _mail_server()
    _confirm(account.id)
    assert client.get("/api/notify").json()["ways"]["mail"]["ready"] is True
    assert _ways(client, mail=True)["ways"]["mail"]["on"] is True


def test_ac1_ec10_probe_on_each_way_once_on_a_double_click_and_its_failure(client, account, ntfy, sift):
    """MARK-8 AC-1, EC-10: "Probe senden" sends one test at once and keeps the result beside the way; a second click
    right after sends nothing more; a way that refuses gives its reason."""
    _confirm(account.id)
    _setup(client, ntfy, sift)
    first = client.post("/api/notify/probe", json={"way": "ntfy"}).json()
    again = client.post("/api/notify/probe", json={"way": "ntfy"}).json()
    assert first["ok"] is True and again == first and len(ntfy.posts) == 1
    path, body = ntfy.posts[0]
    assert path == "/" and body["topic"] == "nexmark-test" and body["title"] == "Probe von nexmark"
    assert client.post("/api/notify/probe", json={"way": "nexsift"}).json()["ok"] is True
    assert sift.posts[0][0] == "/api/v1/hook/abc123" and set(sift.posts[0][1]) == {"title", "message", "priority",
                                                                                     "url"}
    sift.status = 500
    clock.shift(timedelta(seconds=11))
    failed = client.post("/api/notify/probe", json={"way": "nexsift"}).json()
    assert failed["ok"] is False and failed["code"] == "status" and failed["detail"] == "500"
    assert client.get("/api/notify").json()["ways"]["nexsift"]["probe"]["ok"] is False
    _mail_server()
    _confirm(account.id)
    with testing.catch_mail() as caught:
        assert client.post("/api/notify/probe", json={"way": "mail"}).json()["ok"] is True
    assert [letter.subject for letter in caught.sent] == ["Probe von nexmark"]


def test_d8_a_way_into_the_home_network_needs_the_operators_leave(client, account, ntfy):
    """MARK-8 (D8): ntfy on this machine while the home network is not allowed: the test says so, nothing is sent."""
    _setup(client, ntfy)
    _home(False)
    result = client.post("/api/notify/probe", json={"way": "ntfy"}).json()
    assert result["ok"] is False and result["code"] == "home" and ntfy.posts == []


def test_round_ec4_without_a_way_everything_stays_in_the_app(client, account, site, engine):
    """MARK-8 (EC-4 of the round), EC-11: no way chosen: a change waits for nobody, nothing fails, the app has it."""
    entry = _entry(client, site)
    _to(12)
    _fire(entry["id"])
    assert _items() == [] and _run() == 0
    assert client.get("/api/changes").json()["items"][0]["entry_id"] == entry["id"]


# --- A single notice (AC-4, AC-13, EC-8, EC-12) --------------------------------------------------------------------------


def test_ac4_ec8_ec12_the_mail_at_once_with_subject_diff_buttons_reason_and_links(client, account, site, engine):
    """MARK-8 AC-4, EC-8, EC-12: the mail at once: subject "<Titel>: <Satz>", list, time, title, sentence, short diff,
    "Änderung ansehen" to the change, "Seite öffnen", the reason, the links to unsubscribe; a title with HTML and an
    emoji stays text; an English account gets it in English."""
    _mail_server()
    _confirm(account.id)
    _setup(client, mail=True)
    entry = _entry(client, site, title=EVIL)
    _to(12)
    event = _fire(entry["id"])
    with testing.catch_mail() as caught:
        assert _run() == 1
    letter = caught.sent[0]
    assert letter.subject == f"{EVIL}: Preis von 1.240 € auf 1.090 € gefallen (−12 %)"
    text, html = letter.text, letter.html
    assert "Liste „Urlaub 2027“ · " in text and "− 1.240 €" in text and "+ 1.090 €" in text
    assert f"Änderung ansehen: https://mark.example.com/entries/{entry['id']}/history?event={event}" in text
    assert "Seite öffnen: https://ferienhaus.example.com/" in text
    assert "Du bekommst diese Mail, weil „Urlaub 2027“ Preisänderungen sofort meldet." in text
    for words in ("Für diesen Eintrag abbestellen: https://mark.example.com/notify/stop?t=",
                  f"Meldungen der Liste ändern: https://mark.example.com/lists/{entry['list']['id']}/edit/notify",
                  "Alle Mails von nexmark aus: https://mark.example.com/notify/stop?t="):
        assert words in text
    assert "<img src=x" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html and "🏡" in html
    _confirm(account.id, "en")
    _fire(entry["id"], values={"old": 1090, "new": 990, "percent": -9, "currency": "€"})
    clock.shift(timedelta(minutes=1))
    with testing.catch_mail() as caught:
        _run()
    assert caught.sent[0].subject == f"{EVIL}: Price fell from €1,090 to €990 (−9 %)"
    assert "You get this mail because “Urlaub 2027” reports price changes at once." in caught.sent[0].text


def test_ac13_ec8_ntfy_and_nexsift_title_and_sentence_with_the_list(client, account, site, engine, ntfy, sift):
    """MARK-8 AC-13, EC-8: on ntfy and nexsift a single notice has the entry's title as heading and "<Satz> · <Liste>"
    as text, the change as link; HTML is only text."""
    _setup(client, ntfy, sift)
    entry = _entry(client, site, title=EVIL)
    _to(12)
    event = _fire(entry["id"])
    assert _run() == 2
    _path, body = ntfy.posts[0]
    assert body["title"] == EVIL and body["message"] == "Preis von 1.240 € auf 1.090 € gefallen (−12 %) · Urlaub 2027"
    assert body["click"] == "https://ferienhaus.example.com/" or body["click"].endswith(f"?event={event}")
    _path, body = sift.posts[0]
    assert body["title"] == EVIL and body["message"].endswith(" · Urlaub 2027") and body["priority"] == 3


# --- Quiet hours, moments, zones (AC-5, AC-6, EC-5) ------------------------------------------------------------------


def test_ac5_ec5_quiet_hours_gather_until_seven_in_each_persons_zone(client, account, site, engine, ntfy, sift):
    """MARK-8 AC-5, EC-5: at 23:00 in Berlin nothing goes out; at 07:00 the two changes come together ("über
    Nacht"); Anna in New York, who has the list too, gets them at once (it is 17:00 there)."""
    _setup(client, ntfy)
    anna = make_account("anna")
    entry = _entry(client, site)
    second = _entry(client, site, url="https://zweites.example.com/", list_id=entry["list"]["id"], title="Zweites")
    _share(entry["list"]["id"], anna.id, "read")
    with new_client(anna) as other:
        _setup(other, sift=sift, zone="America/New_York")
    _to(23)
    _fire(entry["id"])
    _fire(second["id"], values={"old": 50, "new": 40, "percent": -20, "currency": "€"})
    _run()
    assert ntfy.posts == [] and len(sift.posts) == 2
    _to(6, 59)
    _run()
    assert ntfy.posts == []
    _to(7)
    _run()
    assert len(ntfy.posts) == 1
    assert ntfy.posts[0][1]["title"] == "2 Änderungen über Nacht"
    assert ntfy.posts[0][1]["message"] == "Ferienhaus am See\nZweites"


def test_ac5_ac10_quiet_hours_off_or_moved_and_an_entry_through_them(client, account, site, engine, ntfy):
    """MARK-8 AC-5, AC-10: without quiet hours a change at night goes at once; with 23:00 to 06:00 one at 22:30 does
    too; an entry with its own beat "auch in den Ruhezeiten" goes through them."""
    _setup(client, ntfy, quiet={"on": False})
    entry = _entry(client, site)
    _to(23)
    _fire(entry["id"])
    _run()
    assert len(ntfy.posts) == 1
    _ways(client, quiet={"on": True, "from": "23:00", "to": "06:00"})
    _to(22, 30)
    _fire(entry["id"])
    _run()
    assert len(ntfy.posts) == 2
    assert client.put(f"/api/entries/{entry['id']}/notify", json={"beat": "now", "quiet_through": True}).status_code == 200
    _to(23, 30)
    _fire(entry["id"])
    _run()
    assert len(ntfy.posts) == 3


def test_ac6_ec5_daily_at_its_time_nothing_without_changes_and_moved_times(client, account, site, engine, ntfy):
    """MARK-8 AC-6, EC-5: "Jede Änderung" goes into the daily summary at 18:00 in the person's zone; without changes
    nothing goes; a moved time (20:00) moves what waits."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    _to(12)
    _run()
    _to(18, 1)
    assert _run() == 0 and ntfy.posts == []
    _to(12)
    _fire(entry["id"], key="paragraphs", values={"changed": 2, "added": 1, "removed": 0})
    _run()
    assert ntfy.posts == []
    _ways(client, daily="20:00")
    _to(18, 30)
    _run()
    assert ntfy.posts == []
    _to(20)
    _run()
    assert len(ntfy.posts) == 1
    body = ntfy.posts[0][1]
    assert body["title"] == "Dein Tag bei nexmark: 1 Änderung, 0 tote Seiten"
    assert "Urlaub 2027 (1)" in body["message"]


def test_ec5_moments_and_quiet_hours_across_summer_time_and_midnight():
    """MARK-8 EC-5: 18:00 in Berlin is 17:00 UTC in winter and 16:00 UTC on the day summer time begins; the quiet
    hours 22:00 to 07:00 run over midnight."""
    before = datetime(2027, 3, 27, 20, 0, tzinfo=UTC)
    assert notify.next_moment(before, time(18), BERLIN) == datetime(2027, 3, 28, 16, 0, tzinfo=UTC)
    assert notify.next_moment(datetime(2027, 3, 27, 10, 0, tzinfo=UTC), time(18), BERLIN) == datetime(
        2027, 3, 27, 17, 0, tzinfo=UTC)
    # Sunday 18:00 from a Wednesday.
    assert notify.next_moment(datetime(2026, 12, 16, 12, 0, tzinfo=UTC), time(18), BERLIN, 6) == datetime(
        2026, 12, 20, 17, 0, tzinfo=UTC)
    settings = notify.prefs(None)
    for hour, quiet in ((21, False), (22, True), (23, True), (0, True), (6, True), (7, False)):
        assert notify.in_quiet(datetime(2026, 12, 15, hour, 30, tzinfo=BERLIN), settings) is quiet, hour


# --- Bundles, once per watcher and hour (AC-9, AC-14, EC-3, EC-4) ----------------------------------------------------


def test_ac9_ec3_six_at_once_make_one_bundle_without_bundling_six(client, account, site, engine, ntfy):
    """MARK-8 AC-9, EC-3: six changes due at once come as one notice with the number and the titles, a dead page with
    "(Seite tot)"; with "Bündeln" off for the list each comes alone."""
    _setup(client, ntfy)
    first = _entry(client, site, title="Eintrag 0")
    list_id = first["list"]["id"]
    made = [first] + [_entry(client, site, url=f"https://e{n}.example.com/", list_id=list_id, title=f"Eintrag {n}")
                      for n in range(1, 6)]
    _to(12)
    for entry in made[:5]:
        _fire(entry["id"])
    _dead(made[5]["id"])
    _run()
    assert len(ntfy.posts) == 1
    body = ntfy.posts[0][1]
    assert body["title"] == "6 Änderungen"
    assert body["message"].split("\n") == [f"Eintrag {n}" for n in range(5)] + ["Eintrag 5 (Seite tot)"]
    assert client.put(f"/api/lists/{list_id}/notify", json={"bundle": False}).status_code == 200
    clock.shift(timedelta(hours=2))
    for entry in made:
        _fire(entry["id"])
    _run()
    assert len(ntfy.posts) == 7


def test_ac9_more_than_four_in_an_hour_wait_for_the_hour_and_come_together(client, account, site, engine, ntfy):
    """MARK-8 AC-9: four single notices within the hour; the fifth and sixth wait until the hour is over and come as
    one bundle."""
    _setup(client, ntfy)
    first = _entry(client, site, title="Eintrag 0")
    made = [first] + [_entry(client, site, url=f"https://e{n}.example.com/", list_id=first["list"]["id"],
                             title=f"Eintrag {n}") for n in range(1, 6)]
    _to(12)
    for entry in made:
        _fire(entry["id"])
        _run()
        clock.shift(timedelta(minutes=5))
    assert len(ntfy.posts) == 4
    clock.shift(timedelta(minutes=40))
    _run()
    assert len(ntfy.posts) == 5 and ntfy.posts[4][1]["title"] == "2 Änderungen"


def test_ac14_ec4_each_watcher_its_own_notice_once_an_hour(client, account, site, engine, ntfy):
    """MARK-8 AC-14, EC-4: a price and a word watcher on one entry both find something: two notices, each with its
    sentence; a watcher that jumps again within the hour (not marked to tell, MARK-5) adds nothing at once, but
    stays in the app."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    _to(12)
    _fire(entry["id"], watcher_id=None)
    _fire(entry["id"], key="word_appears", values={"word": "frei"})
    _fire(entry["id"], values={"old": 1090, "new": 1240, "percent": 14, "currency": "€"}, notify_=False)
    _run()
    assert [body["message"] for _path, body in ntfy.posts] == [
        "Preis von 1.240 € auf 1.090 € gefallen (−12 %) · Urlaub 2027", "„frei“ steht jetzt auf der Seite · Urlaub 2027"]
    assert len(client.get("/api/changes").json()["items"]) == 3


def test_ac16_ec11_dead_and_back_by_their_beat_off_is_silent(client, account, site, engine, ntfy):
    """MARK-8 AC-16, EC-11: a dead page and its return go by the beat "Seite tot"; "aus" keeps them silent; the app
    still shows them."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    _to(12)
    _dead(entry["id"])
    _run()
    assert ntfy.posts[0][1]["message"] == "Seite tot: antwortet mit 404 · Urlaub 2027"
    assert ntfy.posts[0][1]["priority"] == 4
    assert client.put(f"/api/lists/{entry['list']['id']}/notify",
                      json={"beats": {"dead": "off"}}).status_code == 200
    _fire(entry["id"], "back", "back", {"seconds": 3 * 86400})
    _run()
    assert len(ntfy.posts) == 1
    assert client.get("/api/changes").json()["items"][0]["kind"] == "back"


# --- Lists, shares, entries (AC-2, AC-7, AC-8, AC-10, AC-15) ---------------------------------------------------------


def test_ac2_ac7_ac8_ac15_beats_and_ways_per_list_and_person(client, account, site, engine, ntfy, sift):
    """MARK-8 AC-2, AC-7, AC-8, AC-15: a list's beats per kind for the owner; Anna who reads the shared list has the
    defaults until she changes them, only for her; ways of the account or chosen for this list; the settings page
    names every list, shared ones with their owner."""
    _setup(client, ntfy, sift)
    entry = _entry(client, site)
    list_id = entry["list"]["id"]
    found = client.get(f"/api/lists/{list_id}/notify").json()
    assert found["beats"] == {"price": "now", "word": "now", "dead": "now", "any": "daily"} and found["ways"] is None
    answer = client.put(f"/api/lists/{list_id}/notify", json={"beats": {"price": "sometimes"}})
    assert answer.status_code == 422
    anna = make_account("anna")
    _share(list_id, anna.id, "read")
    with new_client(anna) as other:
        mine = other.get(f"/api/lists/{list_id}/notify").json()
        assert mine["beats"]["any"] == "daily" and mine["others"] == ["Tester"]
        changed = other.put(f"/api/lists/{list_id}/notify", json={"beats": {"price": "weekly"}}).json()
        assert changed["beats"]["price"] == "weekly"
        rows = other.get("/api/notify").json()["lists"]
        shared = next(row for row in rows if row["id"] == list_id)
        assert shared["owner"]["name"] == "Tester" and shared["beats"]["price"] == "weekly"
    assert client.get(f"/api/lists/{list_id}/notify").json()["beats"]["price"] == "now"
    # Only nexsift for this list.
    client.put(f"/api/lists/{list_id}/notify", json={"ways": {"mail": False, "ntfy": False, "nexsift": True}})
    _to(12)
    _fire(entry["id"])
    _run()
    assert ntfy.posts == [] and len(sift.posts) == 1


def test_ac10_an_entrys_own_beat_off_and_named_in_the_lists_dialog(client, account, site, engine, ntfy):
    """MARK-8 AC-10: an entry with its own beat "aus" tells nothing, the other entry of the list does; the list's
    dialog names the entry that differs; the entry says its own beat or the list's."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    other = _entry(client, site, url="https://anderes.example.com/", list_id=entry["list"]["id"], title="Anderes")
    assert client.get(f"/api/entries/{entry['id']}/notify").json()["beat"] is None
    client.put(f"/api/entries/{entry['id']}/notify", json={"beat": "off"})
    found = client.get(f"/api/lists/{entry['list']['id']}/notify").json()
    assert [(row["title"], row["beat"]) for row in found["entries"]] == [("Ferienhaus am See", "off")]
    _to(12)
    _fire(entry["id"])
    _fire(other["id"])
    _run()
    assert [body["title"] for _path, body in ntfy.posts] == ["Anderes"]


# --- The weekly letter and the daily summary (AC-11) -------------------------------------------------------------------


def test_ac11_weekly_letter_counts_lists_days_new_entries_of_others_not_what_went_at_once(
        client, account, site, engine):
    """MARK-8 AC-11: the weekly letter: "Deine Woche bei nexmark: 2 Änderungen, 1 tote Seite", the changes by list
    with their number and weekday, Anna's new entry in the shared list, "Alle Änderungen in nexmark", the sentence
    that what went at once is not repeated; a change of a list that tells at once is not in it."""
    _mail_server()
    _confirm(account.id)
    _setup(client, mail=True)
    weekly = _entry(client, site, name="Ideen")
    list_id = weekly["list"]["id"]
    client.put(f"/api/lists/{list_id}/notify",
               json={"beats": {"price": "weekly", "word": "weekly", "dead": "weekly", "any": "weekly"}})
    fast = _entry(client, site, url="https://schnell.example.com/", name="Schnell", title="Schnell")
    anna = make_account("anna")
    _share(list_id, anna.id, "edit")
    _to(12, weekday=2)
    _fire(weekly["id"])
    _fire(weekly["id"], key="word_appears", values={"word": "frei"})
    _dead(weekly["id"])
    with testing.catch_mail() as caught:
        _fire(fast["id"])
        _run()
    assert [letter.subject.split(":")[0] for letter in caught.sent] == ["Schnell"]
    with new_client(anna) as other:
        site.add("https://anna.example.com/", _page("Neu"))
        assert other.post("/api/entries", json={"url": "https://anna.example.com/",
                                                "list_id": list_id}).status_code == 201
    with testing.catch_mail() as caught:
        _to(17, 59, weekday=6)
        _run()
        assert caught.sent == []
        _to(18, weekday=6)
        _run()
    letter = caught.sent[0]
    assert letter.subject == "Deine Woche bei nexmark: 2 Änderungen, 1 tote Seite"
    text = letter.text
    assert "2 Änderungen · 1 tote Seite · 1 neuer Eintrag" in text and "Ideen (3)" in text
    assert "- Ferienhaus am See · Preis von 1.240 € auf 1.090 € gefallen (−12 %) · Mittwoch" in text
    assert "- 1 neuer Eintrag von Anna" in text
    assert "Alle Änderungen in nexmark: https://mark.example.com/changes" in text
    assert "Was diese Woche schon sofort gemeldet wurde, steht hier nicht noch einmal." in text
    assert "Schnell" not in text
    assert "Wochenbrief abbestellen: https://mark.example.com/notify/stop?t=" in text


# --- Unsubscribing (AC-12) ---------------------------------------------------------------------------------------------


def _token(text: str, label: str) -> str:
    line = next(line for line in text.splitlines() if line.startswith(label))
    return line.split("?t=", 1)[1]


def test_ac12_unsubscribe_without_signing_in_only_mail_and_a_forged_link_does_nothing(
        client, account, site, engine, ntfy):
    """MARK-8 AC-12: "Für diesen Eintrag abbestellen" works with one click without signing in (also as the mail
    program's one click without nexmark's header) and only for mail: ntfy stays; "Alle Mails von nexmark aus" turns
    mail off; a changed signature does nothing; it can be taken back."""
    _mail_server()
    _confirm(account.id)
    _setup(client, ntfy, mail=True)
    entry = _entry(client, site)
    _to(12)
    _fire(entry["id"])
    with testing.catch_mail() as caught:
        _run()
    text = caught.sent[0].text
    entry_token = _token(text, "Für diesen Eintrag abbestellen")
    all_token = _token(text, "Alle Mails von nexmark aus")
    with new_client() as stranger:
        assert stranger.get("/api/notify/stop", params={"t": entry_token[:-2] + "00"}).status_code == 404
        info = stranger.get("/api/notify/stop", params={"t": entry_token}).json()
        assert info == {"scope": "entry", "title": "Ferienhaus am See", "stopped": False}
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app, base_url="http://testserver") as bare:
        answer = bare.post(f"/api/notify/stop?t={entry_token}", content=b"List-Unsubscribe=One-Click",
                           headers={"content-type": "application/x-www-form-urlencoded"})
        assert answer.status_code == 200 and answer.json()["stopped"] is True
    clock.shift(timedelta(hours=2))
    _fire(entry["id"])
    with testing.catch_mail() as caught:
        _run()
    assert caught.sent == [] and len(ntfy.posts) == 2
    with new_client() as stranger:
        assert stranger.post("/api/notify/stop/undo", params={"t": entry_token}).json()["stopped"] is False
        assert stranger.post("/api/notify/stop", params={"t": all_token}).json()["stopped"] is True
    assert client.get("/api/notify").json()["ways"]["mail"]["on"] is False
    assert client.get("/api/notify").json()["ways"]["ntfy"]["on"] is True


# --- A way that fails, notices no longer due, a restart (EC-1, EC-6, EC-7) ---------------------------------------------


def test_ec1_a_failing_way_waits_shows_its_trouble_and_sends_once_when_back(client, account, site, engine):
    """MARK-8 EC-1: ntfy does not answer: the notice stays in the app, the settings say since when and how many wait;
    every 15 minutes a new try; when ntfy is back the waiting notices go once."""
    down = Hook()
    port = down.port
    _setup(client, down)
    down.close()
    entry = _entry(client, site)
    _to(12)
    _fire(entry["id"])
    _run()
    trouble = client.get("/api/notify").json()["trouble"]["ntfy"]
    assert trouble["code"] == "unreachable" and trouble["host"] == "127.0.0.1" and trouble["waiting"] == 1
    assert client.get("/api/changes").json()["items"][0]["entry_id"] == entry["id"]
    back = None
    for _ in range(20):
        try:
            back = _hook_on(port)
            break
        except OSError:
            continue
    assert back is not None
    try:
        clock.shift(timedelta(minutes=10))
        _run()
        assert back.posts == []
        clock.shift(timedelta(minutes=6))
        _run()
        _run()
        assert len(back.posts) == 1
        assert client.get("/api/notify").json()["trouble"] == {}
    finally:
        back.close()


def _hook_on(port: int) -> Hook:
    hook = Hook.__new__(Hook)
    hook.posts, hook.status = [], 200
    outer = hook

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers.get("content-length") or 0)
            outer.posts.append((self.path, json.loads(self.rfile.read(size) or b"{}")))
            self.send_response(200)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    hook.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    hook.port = port
    hook.thread = threading.Thread(target=hook.server.serve_forever, daemon=True)
    hook.thread.start()
    return hook


def test_ec6_held_notices_go_to_nobody_who_lost_the_entry_or_the_list(client, account, site, engine, ntfy, sift):
    """MARK-8 EC-6: changes held over the quiet hours: the entry deleted meanwhile, and the share taken back from
    Anna: at 07:00 nothing goes out for them."""
    _setup(client, ntfy)
    anna = make_account("anna")
    entry = _entry(client, site)
    _share(entry["list"]["id"], anna.id, "read")
    with new_client(anna) as other:
        _setup(other, sift=sift)
    _to(23)
    _fire(entry["id"])
    _run()
    assert client.delete(f"/api/entries/{entry['id']}").status_code in (200, 204)
    with SessionLocal() as db:
        db.query(ListShare).filter_by(account_id=anna.id).delete()
        db.commit()
    _to(7)
    _run()
    assert ntfy.posts == [] and sift.posts == []
    assert {item.state for item in _items()} == {"dropped"}


def test_ec6_a_share_taken_back_alone_stops_the_held_notice_for_that_person_only(client, account, site, engine,
                                                                                 ntfy, sift):
    """MARK-8 EC-6: the entry stays, only Anna's share is taken back during the quiet hours: at 07:00 the owner gets
    the change, Anna nothing."""
    _setup(client, ntfy)
    anna = make_account("anna")
    entry = _entry(client, site)
    _share(entry["list"]["id"], anna.id, "read")
    with new_client(anna) as other:
        _setup(other, sift=sift)
    _to(23)
    _fire(entry["id"])
    _run()
    assert ntfy.posts == [] and sift.posts == []
    with SessionLocal() as db:
        db.query(ListShare).filter_by(account_id=anna.id).delete()
        db.commit()
    _to(7)
    _run()
    assert len(ntfy.posts) == 1 and sift.posts == []


def test_ec5_a_new_zone_from_the_browser_moves_what_waits(client, account, site, engine, ntfy):
    """MARK-8 EC-5: a change held over the quiet hours at 23:00 in Berlin; the browser then says the person is in
    New York, where it is 17:00: the notice goes at once instead of at 07:00 in Berlin."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    _to(23)
    _fire(entry["id"])
    _run()
    assert ntfy.posts == []
    assert client.put("/api/me/zone", json={"zone": "America/New_York"}).status_code == 204
    _run()
    assert len(ntfy.posts) == 1


def test_ec7_waiting_notices_survive_a_restart_and_go_once(client, account, site, engine, ntfy):
    """MARK-8 EC-7: what waits stands in the database: rounds of new sessions (a restart) send it once, never
    twice."""
    _setup(client, ntfy)
    entry = _entry(client, site)
    _to(23)
    _fire(entry["id"])
    assert [item.state for item in _items()] == ["waiting"]
    _to(7)
    for _ in range(3):
        _run()
    assert len(ntfy.posts) == 1 and [send.state for send in _sends()] == ["sent"]
