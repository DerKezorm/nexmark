"""MARK-4 Seitenabruf und Archiv: the first version when saving, the browser for pages built by JavaScript, keeping
versions, "Jetzt archivieren", politeness per website, the home-network wall, nonsense answers, PDF and picture, a full
data folder and a restart halfway. No test reaches the internet: the pages come from a stand-in transport
(``fetcher.TRANSPORT``) or a server in a thread on 127.0.0.1, the browser from a stand-in engine (``browser.ENGINE``);
the real Chromium is in ``test_mark4_browser.py``."""

from __future__ import annotations

import io
import re
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from app import clock
from app.config import get_settings
from app.db import SessionLocal
from app.models_archive import Version
from app.models_entries import Entry, EntryWatcher
from app.services import (
    archive,
    browser,
    check_keep,
    entries,
    fetcher,
    netguard,
    page_meta,
    scheduler,
    settings_service,
)
from app.services.backup_hooks import ARCHIVE_NAME

PUBLIC = "93.184.216.34"
LONG = " ".join(["Ein ruhiges Ferienhaus direkt am See mit Steg, Garten und Blick auf die Berge."] * 5)


def _list(client, name: str = "Urlaub 2027", **extra) -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane", **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int | None = None, **extra) -> dict:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id, **extra})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _image(kind: str = "PNG", size: tuple[int, int] = (40, 30)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (35, 70, 200)).save(out, kind)
    return out.getvalue()


def _html(title: str = "Ferienhaus am See", body: str = LONG, head: str = "") -> bytes:
    return (f"<html><head><title>{title}</title><meta name='description' content='Am See'>"
            f"<meta property='og:image' content='/bild.png'>{head}</head><body>"
            f"<div id='cookie-banner'>Wir nutzen Cookies. Alle akzeptieren</div><main><h1>Ferienhaus</h1>"
            f"<p>{body}</p></main></body></html>").encode()


class Site:
    """Pages per host and path behind the stand-in transport; counts every request."""

    def __init__(self) -> None:
        self.pages: dict[tuple[str, str], tuple[int, dict[str, str], bytes]] = {}
        self.hits: list[tuple[str, str]] = []

    def add(self, url: str, body: bytes = b"", status: int = 200, kind: str = "text/html; charset=utf-8",
            **headers: str) -> None:
        parts = httpx.URL(url)
        extra = {name.replace("_", "-"): value for name, value in headers.items()}
        self.pages[(parts.host, parts.path)] = (status, {"content-type": kind, **extra}, body)

    def count(self, host: str, path: str | None = None) -> int:
        return sum(1 for hit in self.hits if hit[0] == host and (path is None or hit[1] == path))

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"].split(":")[0]
        self.hits.append((host, request.url.path))
        found = self.pages.get((host, request.url.path))
        if found is None:
            return httpx.Response(404, text="not here")
        status, headers, body = found
        return httpx.Response(status, headers=headers, content=body)


class Engine:
    """The stand-in browser: a screenshot and the text it is given, or an error."""

    def __init__(self, text: str = "Text aus dem Browser. " + LONG, error: str = "", cut: bool = False) -> None:
        self.text, self.error, self.cut = text, error, cut
        self.visits: list[browser.Visit] = []
        self.seen_running: list[bool] = []

    def __call__(self, visit: browser.Visit) -> browser.Rendered:
        self.visits.append(visit)
        with SessionLocal() as db:
            self.seen_running.extend(row.running_browser for row in db.scalars(
                select(Entry).where(Entry.running_since.is_not(None))))
        if self.error:
            return browser.Rendered(error=self.error, final_url=visit.url)
        height = archive_shot_most() if self.cut else 2700
        return browser.Rendered(final_url=visit.url, status=200, text=self.text, title="",
                                shot=_image("JPEG", (64, 48)), shot_cut=self.cut, shot_size=(1280, height),
                                boxes=[[0, 0, 1280, 200, "body > main:nth-of-type(1)", "Ferienhaus"]],
                                areas={area: "1.090 €" for area in visit.areas})


def archive_shot_most() -> int:
    from app.models_archive import SHOT_MOST

    return SHOT_MOST


def make_site() -> Site:
    """The stand-in transport for the page fetch and the quick look, and names that resolve (``*.intern.example``
    into the home network)."""
    found = Site()
    fetcher.TRANSPORT[0] = httpx.MockTransport(found.handler)
    page_meta.TRANSPORT[0] = httpx.MockTransport(found.handler)

    def resolve(host: str, port: int) -> list[str]:
        if host.endswith(".intern.example"):
            return ["192.168.1.1"]
        return [PUBLIC]

    netguard.RESOLVE[0] = resolve
    return found


@pytest.fixture
def site() -> Site:
    return make_site()


@pytest.fixture
def engine() -> Engine:
    made = Engine()
    browser.ENGINE[0] = made
    return made


def _versions(entry_id: int) -> list[Version]:
    with SessionLocal() as db:
        return list(db.scalars(select(Version).where(Version.entry_id == entry_id).order_by(Version.id)))


def _entry(entry_id: int) -> Entry:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        assert found is not None
        db.expunge(found)
        return found


def _later(seconds: int = 3600) -> None:
    clock.shift(timedelta(seconds=seconds))


def _now(client, entry_id: int):
    return client.post(f"/api/entries/{entry_id}/archive")


# --- The first version (AC-1) ----------------------------------------------------------------------------------------


def test_ac1_saving_makes_the_first_version_with_text_screenshot_title_and_preview(client, account, site, engine):
    """MARK-4 AC-1: saving fetches the page and makes the first version ("Erste Fassung beim Speichern") with text and
    screenshot, and title, description and preview picture."""
    site.add("https://ferienhaus.example.com/", _html())
    site.add("https://ferienhaus.example.com/bild.png", _image(), kind="image/png")
    made = _list(client)
    entry = _save(client, "https://ferienhaus.example.com/", made["id"])
    assert entry["archive_state"] == "pending"
    jobs = scheduler.run_pending()
    assert [job.entry_id for job in jobs] == [entry["id"]]
    versions = _versions(entry["id"])
    assert len(versions) == 1 and versions[0].reason == "first" and versions[0].kind == "page"
    assert "Ein ruhiges Ferienhaus" in versions[0].text
    assert "Cookies" not in versions[0].text  # the cookie question is left out of the text (AC-9)
    shot = archive.version_dir(versions[0]) / archive.SHOT
    assert shot.is_file() and versions[0].shot_bytes == shot.stat().st_size
    detail = client.get(f"/api/entries/{entry['id']}").json()
    assert detail["title"] == "Ferienhaus am See" and detail["description"] == "Am See"
    assert detail["archive_state"] == "ok" and detail["versions"] == 1 and detail["running"] is False
    assert detail["preview"].startswith(f"/api/entries/{entry['id']}/preview")
    picture = client.get(detail["preview"])
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"
    listing = client.get(f"/api/entries/{entry['id']}/versions").json()
    assert listing["total"] == 1 and listing["versions"][0]["reason"] == "first"
    assert listing["versions"][0]["shot"] is True
    got = client.get(f"/api/entries/{entry['id']}/versions/{versions[0].id}/shot")
    assert got.status_code == 200 and got.content == shot.read_bytes()
    boxes = client.get(f"/api/entries/{entry['id']}/versions/{versions[0].id}/boxes").json()
    assert boxes["boxes"][0][4] == "body > main:nth-of-type(1)"
    # Nothing more is archived: a day later only the check whether the page is still there fetches (MARK-6 AC-5).
    _later(86400)
    later = scheduler.run_pending()
    assert [list(job.wants) for job in later] == [["alive"]] and later[0].versions == []
    assert len(_versions(entry["id"])) == 1


def test_ac1_the_preview_falls_back_to_the_top_of_the_screenshot(client, account, site, engine):
    """MARK-4 AC-1: a page without a picture of its own gets its preview from the screenshot."""
    site.add("https://ohnebild.example.com/", _html().replace(b"og:image", b"og:nothing"))
    entry = _save(client, "https://ohnebild.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert _entry(entry["id"]).preview_at is not None
    assert (archive.entry_dir(entry["id"]) / archive.PREVIEW).is_file()


def test_ac1_a_versions_reading_needs_the_list_and_a_stranger_sees_nothing(client, account, site, engine):
    """MARK-4 AC-1: the versions, screenshots and the preview follow the rights of the list (MARK-3)."""
    from tests.conftest import make_account, new_client

    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    with new_client(make_account("fremd")) as other:
        assert other.get(f"/api/entries/{entry['id']}/versions").status_code == 404
        assert other.get(f"/api/entries/{entry['id']}/versions/{version.id}/shot").status_code == 404
        assert other.post(f"/api/entries/{entry['id']}/archive").status_code == 404


# --- The browser (AC-2, AC-3, EC-10) ---------------------------------------------------------------------------------


def test_ac2_a_page_that_stays_empty_is_loaded_in_the_browser_and_remembered(client, account, site, engine):
    """MARK-4 AC-2: a page whose content JavaScript makes stays empty loaded simply; the server loads it in the
    browser on its own, the entry remembers it, and the next fetch shows "im Browser" while it runs."""
    site.add("https://app.example.com/", b"<html><body><div id='root'></div><script src='/a.js'></script></body></html>")
    entry = _save(client, "https://app.example.com/", _list(client)["id"])
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    assert version.via_browser is True and version.text.startswith("Text aus dem Browser")
    detail = client.get(f"/api/entries/{entry['id']}").json()
    assert detail["load_mode"] == "browser"
    assert _now(client, entry["id"]).status_code == 200
    _later(60)
    scheduler.run_pending()
    # The second time the entry is marked "Seite wird im Browser geöffnet …" while the browser has it.
    assert engine.seen_running[-1] is True
    assert len(_versions(entry["id"])) == 2


def test_ac3_always_in_the_browser(client, account, site, engine):
    """MARK-4 AC-3: "Immer im Browser laden" loads a simple page in the browser every time."""
    site.add("https://einfach.example.com/", _html())
    entry = _save(client, "https://einfach.example.com/", _list(client)["id"])
    answer = client.patch(f"/api/entries/{entry['id']}/archive", json={"always_browser": True})
    assert answer.status_code == 200 and answer.json()["always_browser"] is True
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    assert version.via_browser is True and version.text.startswith("Text aus dem Browser")


def test_ec10_without_the_browser_simple_pages_keep_their_text_and_others_say_why(client, account, site):
    """MARK-4 EC-10: the browser missing, a simple page still gets its version (text, no screenshot, with the reason);
    a page that needs the browser gets no version and a clear error at the entry."""
    browser.ENGINE[0] = Engine(error="browser_missing")
    site.add("https://einfach.example.com/", _html())
    site.add("https://app.example.com/", b"<html><body><div id='root'></div><script>x()</script></body></html>")
    made = _list(client)
    simple = _save(client, "https://einfach.example.com/", made["id"])
    needy = _save(client, "https://app.example.com/", made["id"])
    scheduler.run_pending()
    version = _versions(simple["id"])[0]
    assert version.shot_bytes == 0 and version.shot_missing == "browser_missing" and "Ferienhaus" in version.text
    assert _versions(needy["id"]) == []
    detail = client.get(f"/api/entries/{needy['id']}").json()
    assert detail["archive_state"] == "failed" and detail["archive_error"] == "browser_missing"


def test_ec10_the_operator_switched_the_browser_off(client, account, operator, site, engine):
    """MARK-4 EC-10: with "Seiten-Browser" off (MARK-18) nothing opens a browser; the reason is named."""
    with SessionLocal() as db:
        settings_service.save(db, {"page_browser": False})
    site.add("https://einfach.example.com/", _html())
    entry = _save(client, "https://einfach.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert engine.visits == []
    assert _versions(entry["id"])[0].shot_missing == "browser_off"


def test_mark18_ec11_always_in_the_browser_with_the_browser_off_loads_simply_and_says_so(client, account, operator,
                                                                                        site, engine):
    """MARK-18 EC-11: "Seiten mit JavaScript im Seiten-Browser laden" off and "Immer im Browser laden" at the entry:
    the page is loaded simply (a version with its text, no browser opened), and the entry says that the operator
    switched the page browser off. A page that needs the browser still fails with the reason (EC-10)."""
    with SessionLocal() as db:
        settings_service.save(db, {"page_browser": False})
    site.add("https://einfach.example.com/", _html())
    entry = _save(client, "https://einfach.example.com/", _list(client)["id"])
    assert client.patch(f"/api/entries/{entry['id']}/archive", json={"always_browser": True}).status_code == 200
    scheduler.run_pending()
    assert engine.visits == []
    versions = _versions(entry["id"])
    assert len(versions) == 1 and "Ferienhaus" in versions[0].text and versions[0].via_browser is False
    assert versions[0].shot_missing == "browser_off"
    detail = client.get(f"/api/entries/{entry['id']}").json()
    assert detail["archive_state"] == "ok" and detail["always_browser"] is True and detail["browser_off"] is True
    with SessionLocal() as db:
        settings_service.save(db, {"page_browser": True})
    assert client.get(f"/api/entries/{entry['id']}").json()["browser_off"] is False


def test_ec4_a_redirect_only_the_browser_sees_keeps_the_simple_text_without_a_screenshot(client, account, site,
                                                                                         engine):
    """MARK-4 EC-4: when only the browser is led into the home network (the gate refuses, ``local``), nothing of the
    inside is kept: the version has the public page's text and names the reason instead of a screenshot."""
    engine.error = "local"
    site.add("https://einfach.example.com/", _html())
    entry = _save(client, "https://einfach.example.com/", _list(client)["id"])
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    assert version.shot_bytes == 0 and version.shot_missing == "local" and "Ferienhaus" in version.text


def test_ec10_the_numbers_of_mark18_name_the_browser(client, operator):
    """MARK-4 EC-10: "Prüfen und Aufbewahren" shows the state of the page browser from this feature."""
    browser.ENGINE[0] = browser._chromium_render
    state = client.get("/api/server/check-keep").json()["metrics"]["browser"]
    assert state in ("running", "none", "stopped")


# --- Keeping versions (AC-5, AC-6, EC-6) -----------------------------------------------------------------------------


def _fill(client, entry_id: int, count: int) -> None:
    for _ in range(count):
        assert _now(client, entry_id).status_code == 200
        _later(60)
        scheduler.run_pending()


def test_ac5_the_entry_inherits_the_lists_choice(client, account, site, engine):
    """MARK-4 AC-5: a list with "die letzten 10" keeps ten versions of each entry; the first one stays and counts."""
    site.add("https://ferienhaus.example.com/", _html())
    made = _list(client)
    assert client.put(f"/api/lists/{made['id']}/keep", json={"keep_default": "10"}).json()["keep_default"] == "10"
    entry = _save(client, "https://ferienhaus.example.com/", made["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 11)
    versions = _versions(entry["id"])
    assert len(versions) == 10 and versions[0].reason == "first"
    # The files of the deleted versions are gone as well.
    folders = {child.name for child in archive.entry_dir(entry["id"]).iterdir() if child.is_dir()}
    assert folders == {version.folder for version in versions}


def test_ac6_the_servers_limit_counts_when_it_is_smaller(client, account, operator, site, engine):
    """MARK-4 AC-6: an entry with "alle" under a server limit of 20 keeps 20 (MARK-18)."""
    with SessionLocal() as db:
        settings_service.save(db, {"keep_versions": "20"})
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert client.patch(f"/api/entries/{entry['id']}/archive", json={"keep": "all"}).status_code == 200
    _fill(client, entry["id"], 22)
    assert len(_versions(entry["id"])) == 20
    listing = client.get(f"/api/entries/{entry['id']}/versions", params={"limit": 3}).json()
    assert listing["total"] == 20 and len(listing["versions"]) == 3 and listing["keep_server"] == "20"


def test_ec6_lowering_asks_first_then_deletes_the_oldest_and_keeps_the_first(client, account, site, engine):
    """MARK-4 EC-6 / AC-5: one choice per entry (not per watcher); lowering it answers 409 with the number until
    confirmed, then the oldest go and the first stays."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 12)
    assert len(_versions(entry["id"])) == 13
    asked = client.patch(f"/api/entries/{entry['id']}/archive", json={"keep": "10"})
    assert asked.status_code == 409 and _code(asked) == "keep_less" and asked.json()["detail"]["versions"] == 3
    assert len(_versions(entry["id"])) == 13
    before = _versions(entry["id"])
    done = client.patch(f"/api/entries/{entry['id']}/archive", json={"keep": "10", "confirm": True})
    assert done.status_code == 200 and done.json()["keep"] == "10"
    after = _versions(entry["id"])
    assert len(after) == 10 and after[0].id == before[0].id and after[-1].id == before[-1].id
    assert {version.id for version in before[1:4]}.isdisjoint({version.id for version in after})
    # The list's choice asks the same way for the entries following it.
    other = _save(client, "https://ferienhaus.example.com/b", _list(client, "Zweite")["id"])
    del other
    assert client.patch(f"/api/entries/{entry['id']}/archive", json={"keep": "bogus"}).status_code == 422


def test_ec6_the_lists_choice_asks_for_its_entries(client, account, site, engine):
    """MARK-4 EC-6: a list lowering its choice asks when entries following it lose versions; own choices stay."""
    site.add("https://ferienhaus.example.com/", _html())
    made = _list(client)
    entry = _save(client, "https://ferienhaus.example.com/", made["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 11)
    asked = client.put(f"/api/lists/{made['id']}/keep", json={"keep_default": "10"})
    assert asked.status_code == 409 and asked.json()["detail"]["versions"] == 2
    assert client.put(f"/api/lists/{made['id']}/keep", json={"keep_default": "10", "confirm": True}).status_code == 200
    assert len(_versions(entry["id"])) == 10


def test_ec6_reading_may_not_change_the_keeping(client, account, site, engine):
    """MARK-4 AC-5: changing the keeping and "Jetzt archivieren" need "Bearbeiten" (MARK-3, MARK-5)."""
    from app.models_lists import ListShare
    from tests.conftest import make_account, new_client

    site.add("https://ferienhaus.example.com/", _html())
    made = _list(client)
    entry = _save(client, "https://ferienhaus.example.com/", made["id"])
    reader = make_account("anna")
    with SessionLocal() as db:
        db.add(ListShare(list_id=made["id"], account_id=reader.id, level="read"))
        db.commit()
    with new_client(reader) as other:
        assert other.get(f"/api/entries/{entry['id']}/versions").status_code == 200
        assert other.post(f"/api/entries/{entry['id']}/archive").status_code == 403
        assert other.patch(f"/api/entries/{entry['id']}/archive", json={"keep": "10"}).status_code == 403
        assert other.put(f"/api/lists/{made['id']}/keep", json={"keep_default": "10"}).status_code == 403


# --- Gone pages and "Jetzt archivieren" (AC-7, AC-8) -----------------------------------------------------------------


def test_ac7_versions_stay_when_the_page_is_gone(client, account, site, engine):
    """MARK-4 AC-7: the page gone, every version is still there with its screenshot."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    site.pages.clear()
    _now(client, entry["id"])
    _later(60)
    scheduler.run_pending()
    detail = client.get(f"/api/entries/{entry['id']}").json()
    assert detail["archive_state"] == "failed" and detail["archive_error"] == "http_404"
    assert [row["id"] for row in client.get(f"/api/entries/{entry['id']}/versions").json()["versions"]] == [version.id]
    assert client.get(f"/api/entries/{entry['id']}/versions/{version.id}/shot").status_code == 200


def test_ac8_without_a_watcher_it_stays_at_the_first_version_until_archive_now(client, account, site, engine):
    """MARK-4 AC-8: time passes, nothing new is archived; "Jetzt archivieren" makes a version at once."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    for _ in range(5):
        _later(86400)
        scheduler.run_pending()
    assert len(_versions(entry["id"])) == 1
    _later(60)
    answer = _now(client, entry["id"])
    assert answer.status_code == 200
    scheduler.run_pending()
    versions = _versions(entry["id"])
    assert [version.reason for version in versions] == ["first", "manual"]
    assert versions[1].shot_bytes > 0 and versions[1].text


# --- Politeness (AC-10, EC-7) ----------------------------------------------------------------------------------------


def test_ac10_one_website_is_asked_one_after_the_other_with_its_gap_and_no_robots(client, account, site, engine):
    """MARK-4 AC-10: entries of one website are fetched one after the other with the operator's gap (MARK-18);
    robots.txt is never asked, even with "Disallow"."""
    site.add("https://shop.example.com/robots.txt", b"User-agent: *\nDisallow: /", kind="text/plain")
    for name in ("a", "b", "c"):
        site.add(f"https://shop.example.com/{name}", _html(title=name))
    site.add("https://andere.example.com/", _html())
    made = _list(client)
    for name in ("a", "b", "c"):
        _save(client, f"https://shop.example.com/{name}", made["id"])
    _save(client, "https://andere.example.com/", made["id"])
    first = scheduler.run_pending()
    assert len(first) == 2  # one of the shop, the other website at the same time
    shop = sum(site.count("shop.example.com", f"/{name}") for name in ("a", "b", "c"))
    assert shop == 1 and site.count("andere.example.com", "/") == 1
    _later(10)
    assert scheduler.run_pending() == []  # the gap of 30 seconds is not over
    _later(25)
    assert len(scheduler.run_pending()) == 1
    _later(31)
    assert len(scheduler.run_pending()) == 1
    assert sum(site.count("shop.example.com", f"/{name}") for name in ("a", "b", "c")) == 3
    assert site.count("shop.example.com", "/robots.txt") == 0


def test_ec7_a_website_that_refuses_is_asked_ever_more_slowly(client, account, site, engine):
    """MARK-4 EC-7: answers 429 and 403 make the website wait longer each time; it answers again, the gap is back."""
    site.add("https://streng.example.com/", b"slow down", status=429)
    entry = _save(client, "https://streng.example.com/", _list(client)["id"])
    for _ in range(3):
        scheduler.run_pending()
        _later(int(scheduler.gap_of("streng.example.com", 30).total_seconds()))
        with SessionLocal() as db:
            row = db.get(Entry, entry["id"])
            row.archive_due_at = clock.now()
            db.commit()
    assert scheduler.blocks("streng.example.com") == 3
    assert scheduler.gap_of("streng.example.com", 30) == timedelta(minutes=30)
    assert _entry(entry["id"]).archive_error == "http_429"
    site.add("https://streng.example.com/", _html())
    scheduler.run_pending()
    assert scheduler.blocks("streng.example.com") == 0 and len(_versions(entry["id"])) == 1


# --- Home network (AC-12, EC-4) --------------------------------------------------------------------------------------


@pytest.mark.parametrize("url", ["http://192.168.1.1/", "http://localhost/", "http://127.0.0.1:8080/",
                                 "http://10.0.0.1/", "http://[::1]/", "https://drucker.intern.example/"])
def test_ac12_ec4_home_addresses_stay_bookmarks(client, account, site, engine, url):
    """MARK-4 AC-12, EC-4: a home-network address is saved as a bookmark: no fetch reaches it, no version, no
    preview, the address as the title, "Heimnetz, wird nicht abgerufen"."""
    entry = _save(client, url, _list(client)["id"])
    scheduler.run_pending()
    detail = client.get(f"/api/entries/{entry['id']}").json()
    assert detail["archive_state"] == "local" and detail["preview"] is None
    assert _versions(entry["id"]) == [] and site.hits == [] and engine.visits == []
    assert _now(client, entry["id"]).status_code == 409
    _later(86400 * 3)
    assert scheduler.run_pending() == []


def test_mark18_ac6_fetches_at_once_count_the_ones_still_running(client, account, site, engine):
    """MARK-18 AC-6 "Abrufe gleichzeitig" 3: a round starts at most three fetches, and fetches of an earlier round
    still running count against it (two running: one more)."""
    made = _list(client)
    for number in range(6):
        _save(client, f"https://seite{number}.example.com/", made["id"])
    with SessionLocal() as db:
        settings_service.save(db, {"fetch_parallel": 3})
        db.commit()
    with scheduler._lock:
        scheduler._running.update({999_998, 999_999})
    try:
        assert len(scheduler.pick()) == 1
    finally:
        with scheduler._lock:
            scheduler._running.clear()
            scheduler._busy_hosts.clear()
    assert len(scheduler.pick()) == 3


def test_ac12_a_home_bookmark_gets_no_watcher_not_even_from_the_lists_defaults(client, account, site, engine):
    """MARK-4 AC-12: ``http://192.168.1.1/`` in a list with a price default: no watcher (not from the default, not
    given with it, not added, not after applying new defaults); the list counts none as watched."""
    made = _list(client, "Mit Vorgabe", watch_defaults=[{"kind": "price"}])
    entry = _save(client, "http://192.168.1.1/", made["id"])
    given = _save(client, "http://192.168.1.2/", made["id"], watchers=[{"kind": "any"}])
    scheduler.run_pending()
    for each in (entry, given):
        assert client.get(f"/api/entries/{each['id']}/watchers").json()["watchers"] == []
    added = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any"})
    assert added.status_code == 409 and _code(added) == "home_network"
    applied = client.put(f"/api/lists/{made['id']}/watch-defaults",
                         json={"watch_defaults": [{"kind": "any"}], "apply": True})
    assert applied.status_code == 200
    assert client.get(f"/api/entries/{entry['id']}/watchers").json()["watchers"] == []
    rows = {row["id"]: row["watchers"] for row in client.get(f"/api/lists/{made['id']}/watchers").json()["entries"]}
    assert rows[entry["id"]] == [] and rows[given["id"]] == []
    public = _save(client, "https://ferienhaus.example.com/", made["id"])
    assert [spec["kind"] for spec in public["watchers"]] == ["any"]


def test_ac12_the_quick_look_finding_the_home_network_drops_the_defaults_watchers(client, account, site, engine):
    """MARK-4 AC-12 through the quick look after saving (``page_meta``): the address turns out to be in the home
    network, and the watchers of the list's default go at once."""
    entries.FETCH[0] = page_meta.fetch
    made = _list(client, "Mit Vorgabe", watch_defaults=[{"kind": "price"}])
    entry = _save(client, "http://192.168.1.1/", made["id"])
    assert _entry(entry["id"]).fetch_state == "local"
    assert client.get(f"/api/entries/{entry['id']}/watchers").json()["watchers"] == []


def test_ec4_a_redirect_into_the_home_network_is_refused_and_allowed_after_the_operator_says_so(client, account,
                                                                                                site, engine):
    """MARK-4 EC-4: a public address redirecting to 192.168.1.1 is not followed and the reason is named; with
    home-network addresses allowed (MARK-18) it is fetched."""
    site.add("https://kurz.example.com/x", b"", status=302, location="http://192.168.1.1/admin")
    site.add("http://192.168.1.1/admin", _html(title="Router"))
    entry = _save(client, "https://kurz.example.com/x", _list(client)["id"])
    scheduler.run_pending()
    assert _entry(entry["id"]).archive_state == "local"
    assert site.count("192.168.1.1") == 0 and _versions(entry["id"]) == []
    with SessionLocal() as db:
        settings_service.save(db, {"home_network": True})
    other = _save(client, "https://kurz.example.com/x?again=1", _list(client, "Zweite")["id"])
    _later(60)
    scheduler.run_pending()
    assert site.count("192.168.1.1", "/admin") == 1 and len(_versions(other["id"])) == 1


def test_ec4_a_page_that_leads_inside_later_is_refused_that_time_and_stays_watched(client, account, site, engine):
    """MARK-4 EC-4 with a page that was public: when it leads into the home network later, that fetch is refused
    ("Heimnetz, wird nicht abgerufen" at the entry), the entry stays an archived page: its watcher goes on, and once
    the page is public again "Jetzt archivieren" makes a version."""
    site.add("https://wandel.example.com/", _html())
    entry = _save(client, "https://wandel.example.com/", _list(client)["id"], watchers=[{"kind": "any", "every": "1h"}])
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 1
    site.add("https://wandel.example.com/", b"", status=302, location="http://192.168.1.1/admin")
    _later(60)
    assert _now(client, entry["id"]).status_code == 200
    scheduler.run_pending()
    found = _entry(entry["id"])
    assert (found.archive_state, found.archive_error) == ("failed", "local")
    assert site.count("192.168.1.1") == 0 and len(_versions(entry["id"])) == 1
    _later(3700)
    scheduler.run_pending()
    with SessionLocal() as db:
        rows = list(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == entry["id"])))
    assert rows and all(row.next_check_at is not None for row in rows)
    site.add("https://wandel.example.com/", _html(title="Wieder da"))
    _later(60)
    assert _now(client, entry["id"]).status_code == 200
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 2


# --- Nonsense and failures (EC-1, EC-11) -----------------------------------------------------------------------------


@pytest.mark.parametrize(("setup", "error"), [
    (lambda site: site.add("https://kaputt.example.com/", b"oops", status=500), "http_500"),
    (lambda site: site.add("https://kaputt.example.com/", b"x", content_length=str(100 * 1024 * 1024)), "too_big"),
    (lambda site: site.add("https://kaputt.example.com/", b"", status=302, location="/"), "redirects"),
    (lambda site: site.add("https://kaputt.example.com/", b"<html><body>   </body></html>"), "no_text"),
    (lambda site: site.add("https://kaputt.example.com/", b"\x00\x01", kind="application/zip"), "unsupported"),
    (lambda site: None, "http_404"),
])
def test_ec1_ec11_nonsense_and_errors_make_no_version_and_stand_at_the_entry(client, account, site, engine, setup,
                                                                            error):
    """MARK-4 EC-1, EC-11: an error, a huge answer, endless redirects or no text: the fetch stops, no version, the
    error at the entry, and the first version is tried again later."""
    setup(site)
    entry = _save(client, "https://kaputt.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert _versions(entry["id"]) == []
    row = _entry(entry["id"])
    assert row.archive_state == "failed" and row.archive_error == error
    assert row.archive_due_at is not None and row.archive_due_at > clock.now()


def test_ec1_no_answer_at_all(client, account, site, engine):
    """MARK-4 EC-1: a name without address answers "no_answer"."""

    def nowhere(host: str, port: int) -> list[str]:
        raise OSError("no such name")

    netguard.RESOLVE[0] = nowhere
    entry = _save(client, "https://weg.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert _entry(entry["id"]).archive_error == "no_answer"


class _Slow(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/slow":
            time.sleep(1.5)
        if self.path == "/endless":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            try:
                for _ in range(100_000):
                    self.wfile.write(b"x" * 65536)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        body = _html()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def real_site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_ec11_a_slow_page_and_an_endless_answer_are_cut_off(client, account, engine, real_site, monkeypatch):
    """MARK-4 EC-1, EC-11: a page that answers too slowly or sends without end is stopped, not waited for (a real
    server in a thread; the home network allowed for 127.0.0.1)."""
    monkeypatch.setattr(fetcher, "STEP_SECONDS", 0.5)
    netguard.RESOLVE[0] = netguard._resolve
    with SessionLocal() as db:
        settings_service.save(db, {"home_network": True})
    made = _list(client)
    slow = _save(client, f"{real_site}/slow", made["id"])
    scheduler.run_pending()
    assert _entry(slow["id"]).archive_error == "no_answer"
    endless = _save(client, f"{real_site}/endless", made["id"])
    _later(60)
    started = time.monotonic()
    scheduler.run_pending()
    assert time.monotonic() - started < 20
    assert _entry(endless["id"]).archive_error == "too_big"
    fine = _save(client, f"{real_site}/", made["id"])
    _later(60)
    scheduler.run_pending()
    assert len(_versions(fine["id"])) == 1


# --- PDF and picture (EC-5) ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("path", "body", "kind", "made_kind"), [
    ("/plan.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf", "pdf"),
    ("/bild.png", None, "image/png", "image"),
])
def test_ec5_a_pdf_or_picture_is_archived_as_the_file(client, account, site, engine, path, body, kind, made_kind):
    """MARK-4 EC-5: behind the address lies a PDF or a picture: the file itself is the version."""
    content = body if body is not None else _image()
    site.add(f"https://dateien.example.com{path}", content, kind=kind)
    entry = _save(client, f"https://dateien.example.com{path}", _list(client)["id"])
    scheduler.run_pending()
    version = _versions(entry["id"])[0]
    assert version.kind == made_kind and version.file_bytes == len(content) and engine.visits == []
    got = client.get(f"/api/entries/{entry['id']}/versions/{version.id}/file")
    assert got.status_code == 200 and got.content == content and got.headers["content-type"].startswith(kind)
    assert "sandbox" in got.headers["content-security-policy"]


# --- Storage full and restarts (EC-8, EC-9) --------------------------------------------------------------------------


def test_ec8_a_full_data_folder_makes_no_half_version_and_archives_again_with_room(client, account, site, engine,
                                                                                  monkeypatch):
    """MARK-4 EC-8: the data folder full, no version and no folder is left, the entry says "Speicher voll"; with room
    again the next fetch archives."""
    site.add("https://ferienhaus.example.com/", _html())
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: True)
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    assert _versions(entry["id"]) == []
    assert client.get(f"/api/entries/{entry['id']}").json()["archive_state"] == "full"
    folder = archive.entry_dir(entry["id"])
    assert not folder.exists() or not [child for child in folder.iterdir() if child.is_dir()]
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: False)
    _later(int(scheduler.FULL_RETRY.total_seconds()) + 1)
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 1 and _entry(entry["id"]).archive_state == "ok"


def test_ec8_the_disk_running_full_while_writing_leaves_nothing_half(client, account, site, engine, monkeypatch):
    """MARK-4 EC-8: ENOSPC while the files are written: the folder goes again, no row, "Speicher voll"."""
    import errno

    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])

    def full(path, data) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(archive, "_write", full)
    scheduler.run_pending()
    assert _versions(entry["id"]) == [] and _entry(entry["id"]).archive_state == "full"
    folder = archive.entry_dir(entry["id"])
    assert not folder.exists() or not [child for child in folder.iterdir() if child.is_dir()]


def test_ec9_a_restart_halfway_leaves_no_half_version_and_the_fetch_comes_again(client, account, site, engine):
    """MARK-4 EC-9: a folder without its version and an entry still marked running (the container stopped halfway):
    the start removes the folder and the mark, the fetch is still due and runs."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    half = archive.entry_dir(entry["id"]) / "20261212-120000-deadbeef"
    half.mkdir(parents=True)
    (half / archive.SHOT).write_bytes(b"half")
    with SessionLocal() as db:
        row = db.get(Entry, entry["id"])
        row.running_since = clock.now()
        db.commit()
    assert archive.sweep() == 1
    assert not half.exists() and _entry(entry["id"]).running_since is None
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 1


# --- Copies, the end of an entry, backup, MARK-18 --------------------------------------------------------------------


def test_copy_takes_the_newest_version_and_purging_removes_the_files(client, account, site, engine):
    """MARK-3 AC-14 with MARK-4: a copy starts its archive with the newest version; an entry going for good takes its
    files along."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    copy = client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": _list(client, "Zweite")["id"]}).json()
    copied = _versions(copy["id"])
    assert [version.reason for version in copied] == ["copy"]
    assert (archive.version_dir(copied[0]) / archive.SHOT).is_file()
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    _later(86400 * 31)
    with SessionLocal() as db:
        entries.purge_due(db)
    assert _versions(entry["id"]) == [] and not archive.entry_dir(entry["id"]).exists()
    assert _versions(copy["id"])


def test_backup_every_archive_file_keeps_to_the_backup_names(client, account, site, engine):
    """MARK-1 AC-4 with MARK-4: every file under ``archive/`` has a name the backup takes (B8)."""
    site.add("https://ferienhaus.example.com/", _html())
    site.add("https://ferienhaus.example.com/bild.png", _image(), kind="image/png")
    site.add("https://dateien.example.com/plan.pdf", b"%PDF-1.4\n%%EOF", kind="application/pdf")
    made = _list(client)
    _save(client, "https://ferienhaus.example.com/", made["id"])
    _save(client, "https://dateien.example.com/plan.pdf", made["id"])
    scheduler.run_pending()
    root = get_settings().archive_dir
    names = [str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()]
    assert len(names) >= 4
    assert all(re.fullmatch(ARCHIVE_NAME, name) for name in names), names


def test_mark18_hooks_count_checks_and_delete_by_the_servers_limits(client, account, operator, site, engine):
    """MARK-18 AC-5 and EC-1 with MARK-4: today's checks and errors count; a lower server limit names what it
    deletes and deletes it after the question, the first version stays."""
    # The day counts in the server's zone: start at ten in the morning, so the 25 minutes below never cross midnight.
    here = clock.now().astimezone()
    clock.shift((here + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0) - here)
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    _save(client, "https://weg.example.com/", _list(client, "Zweite")["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 24)
    metrics = client.get("/api/server/check-keep").json()["metrics"]
    assert metrics["checks_today"] >= 26 and metrics["errors_today"] >= 1
    values = client.get("/api/server/check-keep").json()["values"]
    asked = client.put("/api/server/check-keep", json={"values": {**values, "keep_versions": "20"}})
    assert asked.status_code == 409 and asked.json()["detail"]["versions"] == 5
    done = client.put("/api/server/check-keep", json={"values": {**values, "keep_versions": "20"}, "confirm": True})
    assert done.status_code == 200
    versions = _versions(entry["id"])
    assert len(versions) == 20 and versions[0].reason == "first"


def test_mark18_old_screenshots_go_after_their_time_the_first_stays(client, account, operator, site, engine):
    """MARK-18 AC-11 with MARK-4: screenshots older than the server keeps them go, the first version's stays."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 3)
    with SessionLocal() as db:
        for version in db.scalars(select(Version).where(Version.entry_id == entry["id"]).order_by(Version.id))\
                .all()[:3]:
            version.created_at = clock.now() - timedelta(days=40)
        db.commit()
    with SessionLocal() as db:
        settings_service.save(db, {"keep_shots": "30d"})
        archive.apply_ages(db)
    versions = _versions(entry["id"])
    assert [version.shot_dropped for version in versions] == [False, True, True, False]
    assert all((archive.version_dir(version) / archive.SHOT).is_file() != version.shot_dropped for version in versions)


def _age_all(entry_id: int, days: int) -> None:
    with SessionLocal() as db:
        for version in db.scalars(select(Version).where(Version.entry_id == entry_id)):
            version.created_at = clock.now() - timedelta(days=days)
        db.commit()


def _folder_bytes(entry_id: int) -> int:
    return sum(path.stat().st_size for path in archive.entry_dir(entry_id).rglob("*") if path.is_file())


def test_mark18_ac14_ec1_old_versions_go_whole_with_their_screenshot_first_and_newest_stay(client, account, operator,
                                                                                          site, engine):
    """MARK-18 AC-14 and EC-1 with MARK-4: past the text age the older versions go with their screenshot and folder
    (the room comes free, the question names them); the first and the newest stay with text and screenshot, even when
    they are older than the age themselves."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 4)
    _age_all(entry["id"], 40)
    before = _versions(entry["id"])
    middle = before[1:-1]
    assert len(before) == 5
    room = _folder_bytes(entry["id"])
    values = client.get("/api/server/check-keep").json()["values"]
    asked = client.put("/api/server/check-keep", json={"values": {**values, "keep_text": "30d"}})
    assert asked.status_code == 409 and asked.json()["detail"]["versions"] == 3
    assert asked.json()["detail"]["bytes"] >= sum(version.shot_bytes for version in middle) > 0
    done = client.put("/api/server/check-keep", json={"values": {**values, "keep_text": "30d"}, "confirm": True})
    assert done.status_code == 200
    after = _versions(entry["id"])
    assert [version.id for version in after] == [before[0].id, before[-1].id]
    assert all(version.text and not version.text_dropped and not version.shot_dropped for version in after)
    assert all((archive.version_dir(version) / archive.SHOT).is_file() for version in after)
    assert not any(archive.version_dir(version).exists() for version in middle)
    assert _folder_bytes(entry["id"]) < room
    # The newest keeps feeding search, comparison and copies.
    assert archive.latest(SessionLocal(), entry["id"]).id == before[-1].id


def test_mark18_ac12_a_dead_pages_newest_screenshot_stays_while_the_box_is_on(client, account, operator, site, engine):
    """MARK-18 AC-12 with AC-11: a dead page keeps its newest version with its screenshot past the screenshot age
    while "Archivkopie toter Seiten immer behalten" is on; the older screenshots still go. Off, it goes too."""
    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    scheduler.run_pending()
    _fill(client, entry["id"], 2)
    _age_all(entry["id"], 40)
    with SessionLocal() as db:
        db.get(Entry, entry["id"]).dead = True
        db.commit()
    with SessionLocal() as db:
        settings_service.save(db, {"keep_shots": "30d", "keep_dead": True})
        archive.apply_ages(db)
    assert [version.shot_dropped for version in _versions(entry["id"])] == [False, True, False]
    with SessionLocal() as db:
        settings_service.save(db, {"keep_dead": False})
        archive.apply_ages(db)
    assert [version.shot_dropped for version in _versions(entry["id"])] == [False, True, True]


def test_older_entries_get_their_first_version_after_the_update(client, account, site, engine):
    """MARK-4 AC-1 for entries saved before the archive: the update makes them due once (home ones stay bookmarks)."""
    from sqlalchemy import text

    site.add("https://ferienhaus.example.com/", _html())
    entry = _save(client, "https://ferienhaus.example.com/", _list(client)["id"])
    local = _save(client, "http://192.168.1.1/", _list(client, "Zweite")["id"])
    with SessionLocal() as db:
        db.execute(text("UPDATE entries SET archive_due_at = NULL, archive_state = 'pending'"))
        db.execute(text("UPDATE entries SET fetch_state = 'local' WHERE id = :id"), {"id": local["id"]})
        db.commit()
    with SessionLocal() as db:
        archive._first_versions_for_older_entries(db.connection())
        db.commit()
    assert _entry(local["id"]).archive_state == "local"
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 1
