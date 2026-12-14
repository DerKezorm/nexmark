"""MARK-6 Seite tot: every saved link is checked daily, with or without a watcher; 404 and 410 are dead at once, other
failures after "Als tot melden nach" over at least two days; a short outage, the own line down, a redirect, a refusing
website, a home-network bookmark and a stopped container never make a page dead; a dead page that answers again is
"Wieder erreichbar". No test reaches the internet: the pages come from the stand-in transport of ``test_mark4``."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models_entries import Entry
from app.models_watch import WatchEvent
from app.services import alive, browser, fetcher, scheduler, settings_service, watchers
from tests.test_mark4 import Engine, Site, _html, _list, _save, make_site

LONG = " ".join(["Ein ruhiges Ferienhaus direkt am See mit Steg, Garten und Blick auf die Berge."] * 5)


class Flaky(Site):
    """The stand-in websites, of which some do not answer at all."""

    def __init__(self) -> None:
        super().__init__()
        self.silent: set[str] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"].split(":")[0]
        if host in self.silent:
            self.hits.append((host, request.url.path))
            raise httpx.ConnectError("no route", request=request)
        return super().handler(request)


@pytest.fixture
def site() -> Flaky:
    made = make_site()
    flaky = Flaky()
    flaky.pages, flaky.hits = made.pages, made.hits
    fetcher.TRANSPORT[0] = httpx.MockTransport(flaky.handler)
    from app.services import page_meta
    page_meta.TRANSPORT[0] = httpx.MockTransport(flaky.handler)
    return flaky


@pytest.fixture(autouse=True)
def engine() -> Engine:
    made = Engine()
    browser.ENGINE[0] = made
    return made


def _later(hours: float) -> None:
    clock.shift(timedelta(hours=hours))


def _round() -> list[scheduler.Job]:
    done: list[scheduler.Job] = []
    for _ in range(30):
        jobs = scheduler.run_pending()
        if not jobs:
            break
        done.extend(jobs)
    return done


def _settle() -> None:
    """Past the wait of a "no answer" (EC-2), then the next round counts it."""
    _later(0.2)
    _round()


def _entry(entry_id: int) -> Entry:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        assert found is not None
        db.expunge(found)
        return found


def _row(client, entry_id: int) -> dict:
    answer = client.get(f"/api/entries/{entry_id}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _events(entry_id: int) -> list[WatchEvent]:
    with SessionLocal() as db:
        return list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry_id).order_by(WatchEvent.id)))


def _saved(client, site: Flaky, url: str, name: str = "Urlaub 2027", **extra) -> dict:
    site.add(url, _html())
    entry = _save(client, url, _list(client, name)["id"], **extra)
    _round()
    return entry


def _break(site: Flaky, url: str, status: int) -> None:
    site.add(url, b"kaputt", status=status)


def test_ac1_404_and_410_are_dead_at_once_with_the_sentence(client, account, site):
    """MARK-6 AC-1: "nicht gefunden" and "entfernt" make a link dead at the next check, with since when and why."""
    for code, host in ((404, "weg.example.com"), (410, "entfernt.example.com")):
        url = f"https://{host}/haus"
        entry = _saved(client, site, url, name=host)
        _break(site, url, code)
        _later(24.1)
        _round()
        found = _entry(entry["id"])
        assert found.dead is True and found.dead_reason == f"http_{code}" and found.dead_since is not None
        row = _row(client, entry["id"])
        assert row["dead"] is True and row["alive"]["dead_reason"] == f"http_{code}" and row["alive"]["dead_since"]
        events = _events(entry["id"])
        assert [event.kind for event in events] == ["dead"] and events[0].notify is True
        assert events[0].sentence == {"key": "dead", "values": {"reason": f"http_{code}",
                                                                 "since": found.dead_since.isoformat()}}


def test_ac1_ec1_other_failures_need_three_over_two_days(client, account, site):
    """MARK-6 AC-1, EC-1: a server error is a failure; dead only after three of them spanning at least two days."""
    url = "https://wackel.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, 500)
    for _ in range(2):
        _later(24.1)
        _round()
        assert _entry(entry["id"]).dead is False
    found = _entry(entry["id"])
    assert found.fail_count == 2 and found.fail_reason == "http_500"
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.dead is True and found.fail_count == 3 and found.dead_reason == "http_500"
    # Three failures within hours are a short outage, not a dead page (EC-1).
    other = _saved(client, site, "https://kurz.example.com/", name="Kurz")
    _break(site, "https://kurz.example.com/", 503)
    for _ in range(4):
        _later(6)
        with SessionLocal() as db:
            db.get(Entry, other["id"]).alive_due_at = clock.now()
            db.commit()
        _round()
    found = _entry(other["id"])
    assert found.fail_count == 4 and found.dead is False


def test_ec1_an_answer_in_between_starts_counting_anew(client, account, site):
    """MARK-6 EC-1: a page that answers again between two failures is not on its way to dead any more."""
    url = "https://wackel.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, 500)
    _later(24.1)
    _round()
    site.add(url, _html())
    _later(24.1)
    _round()
    assert _entry(entry["id"]).fail_count == 0
    _break(site, url, 500)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).fail_count == 1


def test_ec1_no_answer_and_unknown_names_count_as_failures(client, account, site):
    """MARK-6 AC-1: no answer counts too, once its short wait for the line is over (EC-2)."""
    entry = _saved(client, site, "https://still.example.com/")
    _saved(client, site, "https://lebt.example.com/", name="Lebt")
    site.silent.add("still.example.com")
    _later(24.1)
    _round()
    assert _entry(entry["id"]).fail_count == 0
    _settle()
    found = _entry(entry["id"])
    assert found.fail_count == 1 and found.fail_reason == "no_answer"
    assert alive.sort(fetcher.Page("failed", "no_answer")) == (alive.FAILED, "no_answer")


def test_ec2_the_own_line_down_counts_nothing(client, account, site):
    """MARK-6 EC-2: many websites fail at once and none answers: the line was down, none of it counts."""
    hosts = ["eins.example.com", "zwei.example.com", "drei.example.com", "vier.example.com"]
    made = [_saved(client, site, f"https://{host}/", name=host) for host in hosts]
    site.silent.update(hosts)
    for _ in range(3):
        _later(24.1)
        _round()
        _settle()
    for entry in made:
        found = _entry(entry["id"])
        assert found.fail_count == 0 and found.dead is False


def test_ec3_a_redirect_elsewhere_is_a_hint_not_dead(client, account, site):
    """MARK-6 EC-3: the product now leads to the shop's start page: alive, with a hint at the entry."""
    url = "https://shop.example.com/produkt/123"
    entry = _saved(client, site, url)
    site.add(url, b"", status=301, location="https://shop.example.com/")
    site.add("https://shop.example.com/", _html("Shop"))
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.dead is False and found.redirect_to == "https://shop.example.com/"
    assert _row(client, entry["id"])["alive"]["redirect_to"] == "https://shop.example.com/"
    assert alive.elsewhere("http://shop.example.com/a/", "https://www.shop.example.com/a") is False
    assert alive.elsewhere("https://shop.example.com/a", "https://shop.example.com/b") is True
    assert alive.elsewhere("https://shop.example.com/a", "https://other.example.com/a") is True


@pytest.mark.parametrize("code", [403, 429])
def test_ec4_a_refusing_website_is_blocked_not_dead(client, account, site, code):
    """MARK-6 EC-4: 403 and 429 never count; the entry shows "Gesperrt"."""
    url = f"https://sperre{code}.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, code)
    for _ in range(4):
        _later(24.1 * 2)
        _round()
    found = _entry(entry["id"])
    assert found.dead is False and found.fail_count == 0 and found.alive_blocked == code
    assert _row(client, entry["id"])["alive"]["blocked"] == code


def test_ec5_a_home_network_bookmark_is_never_fetched_never_dead(client, account, site):
    """MARK-6 EC-5: a bookmark into the home network is left out of the daily check."""
    entry = _save(client, "https://nas.intern.example/", _list(client)["id"])
    for _ in range(4):
        _later(24.1)
        _round()
    assert site.count("nas.intern.example") == 0
    found = _entry(entry["id"])
    assert found.dead is False and found.archive_state == "local"


def test_ec6_the_operators_number_counts_at_the_next_check(client, account, site):
    """MARK-6 EC-6: "Als tot melden nach" from 3 to 5: three failures over two days are not dead yet."""
    with SessionLocal() as db:
        settings_service.save(db, {"dead_after": "5"})
    url = "https://wackel.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, 500)
    for _ in range(4):
        _later(24.1)
        _round()
    assert _entry(entry["id"]).dead is False and _entry(entry["id"]).fail_count == 4
    _later(24.1)
    _round()
    assert _entry(entry["id"]).dead is True


def test_ec7_days_without_checks_are_no_failures(client, account, site):
    """MARK-6 EC-7: nexmark was off for days: the failure before and the ones after are not one row."""
    url = "https://wackel.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, 500)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).fail_count == 1
    _later(24 * 4)  # off: no round
    _round()
    found = _entry(entry["id"])
    assert found.fail_count == 1 and found.dead is False
    _later(24.1)
    _round()
    assert _entry(entry["id"]).fail_count == 2 and _entry(entry["id"]).dead is False


def test_ac3_back_again_with_the_outage_and_whether_the_content_changed(client, account, site):
    """MARK-6 AC-3: a dead page answers again: "Wieder erreichbar" with how long it was gone and whether the content
    changed, an event "back"; opening the entry sees it."""
    url = "https://zurueck.example.com/"
    entry = _saved(client, site, url)
    _break(site, url, 404)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).dead is True
    for _ in range(4):
        _later(24.1)
        _round()
    site.add(url, _html())
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.dead is False and found.back_at is not None and found.back_changed is False
    assert found.back_after is not None and found.back_after >= 5 * 24 * 3600
    assert [event.kind for event in _events(entry["id"])] == ["dead", "back"]
    back = _events(entry["id"])[1]
    assert back.sentence["key"] == "back" and back.sentence["values"]["changed"] is False and back.notify is True
    listing = client.get("/api/entries", params={"list_id": entry["list"]["id"]}).json()["items"][0]
    assert listing["alive"]["back_at"] and listing["alive"]["back_changed"] is False and listing["dead"] is False
    _row(client, entry["id"])
    assert _entry(entry["id"]).back_at is not None, "a refresh of the page sees nothing"
    client.get(f"/api/entries/{entry['id']}", params={"opened": True})
    assert _entry(entry["id"]).back_at is None
    # Back with another content: "Inhalt geändert".
    _break(site, url, 410)
    _later(24.1)
    _round()
    site.add(url, _html(body="Ganz neuer Text. " + LONG))
    _later(24.1)
    _round()
    assert _entry(entry["id"]).back_changed is True


def test_ac3_the_events_reach_the_hooks_of_mark7_and_mark8(client, account, site):
    """MARK-6 AC-3: "Seite tot" and "wieder erreichbar" go through the events MARK-7 and MARK-8 dock on."""
    heard: list[str] = []
    watchers.ON_EVENT.append(lambda db, event: heard.append(event.kind))
    try:
        url = "https://hook.example.com/"
        _saved(client, site, url)
        _break(site, url, 404)
        _later(24.1)
        _round()
        site.add(url, _html())
        _later(24.1)
        _round()
    finally:
        watchers.ON_EVENT.pop()
    assert heard == ["dead", "back"]


def test_ac2_ac4_dead_entries_keep_their_archive_and_the_filter_counts_them(client, account, site):
    """MARK-6 AC-2, AC-4: the row carries the date of the newest version, the versions stay; "Seite tot" filters."""
    made = _list(client, "Camping")
    for host in ("nordsee.example.com", "ostsee.example.com", "harz.example.com"):
        site.add(f"https://{host}/", _html())
        _save(client, f"https://{host}/", made["id"])
    _round()
    for host in ("nordsee.example.com", "ostsee.example.com"):
        _break(site, f"https://{host}/", 404)
    _later(24.1)
    _round()
    answer = client.get("/api/entries", params={"list_id": made["id"], "filter": "dead"}).json()
    assert answer["counts"]["dead"] == 2 and len(answer["items"]) == 2
    row = answer["items"][0]
    assert row["dead"] is True and row["alive"]["archived_at"]
    versions = client.get(f"/api/entries/{row['id']}/versions").json()
    assert versions["total"] >= 1


def test_ac5_every_link_is_checked_daily_without_a_watcher_paused_or_only_dead(client, account, site):
    """MARK-6 AC-5: no watcher, a paused one, "Nur Seite tot": at least one check a day."""
    plain = _saved(client, site, "https://ohne.example.com/", name="Ohne")
    paused = _saved(client, site, "https://pause.example.com/", name="Pause", watchers=[{"kind": "any", "every": "7d"}])
    row = client.get(f"/api/entries/{paused['id']}/watchers").json()["watchers"][0]
    client.post(f"/api/entries/{paused['id']}/watchers/{row['id']}/pause")
    only = _saved(client, site, "https://nurtot.example.com/", name="Nur tot", watchers=[])
    before = {host: site.count(host) for host in ("ohne.example.com", "pause.example.com", "nurtot.example.com")}
    for day in range(1, 4):
        _later(24.1)
        _round()
        for host, count in before.items():
            assert site.count(host) >= count + day, host
    for entry in (plain, paused, only):
        assert _entry(entry["id"]).alive_checked_at is not None


def test_ac6_there_is_no_switch_for_dead_pages(client, account, site):
    """MARK-6 AC-6: neither entry nor list nor watcher can switch the check off."""
    entry = _saved(client, site, "https://immer.example.com/")
    answer = client.patch(f"/api/entries/{entry['id']}", json={"dead_check": False, "alive": False})
    assert answer.status_code in (200, 422)
    _break(site, "https://immer.example.com/", 404)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).dead is True


def test_an_older_database_gets_the_columns_of_round_three(client, account):
    """MARK-5, MARK-6: an update from a database before the watchers and dead pages adds their columns with defaults
    (a required column without a fixed default stopped the start)."""
    from sqlalchemy import inspect, text

    from app import db as db_module

    added = {
        "entry_watchers": ["state", "base_set", "base_text", "base_price", "base_words", "base_digest", "found_price",
                           "last_check_at", "last_result", "last_ok", "asked", "blocks", "blocked_status",
                           "paused_at", "last_event_at", "last_notified_at", "last_sentence", "created_at"],
        "entries": ["last_sentence", "alive_checked_at", "fail_count", "fail_first_at", "fail_last_at", "fail_reason",
                    "dead_since", "dead_reason", "back_at", "back_after", "back_changed", "redirect_to",
                    "alive_blocked"],
    }
    with db_module.engine.begin() as connection:
        for table, columns in added.items():
            for column in columns:
                connection.execute(text(f'ALTER TABLE "{table}" DROP COLUMN "{column}"'))
    back = db_module._add_missing_columns()
    assert sorted(back) == sorted(f"{table}.{column}" for table, columns in added.items() for column in columns)
    present = {table: {column["name"] for column in inspect(db_module.engine).get_columns(table)} for table in added}
    for table, columns in added.items():
        assert set(columns) <= present[table]
