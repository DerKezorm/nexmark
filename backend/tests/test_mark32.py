"""MARK-32 Seite aus dem Browser, the server's side: the extension's way of sending the visible part and the HTML of a
page as a version (reason ``browser``), its limits, rights and doubles, the cleaning and the sandbox, the text for
search and reading, the preview, no own first version, "Nur aus dem Browser erreichbar" instead of dead, refused or a
watcher's error, the account's settings, the ZIP there and back, the backup, the MCP and the guest page. The extension
is tested in ``frontend/src/mark32.extension.test.ts``, the pages in ``frontend/src/mark32.test.tsx``."""

from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import select

from app import clock, config
from app.db import SessionLocal
from app.models_archive import BROWSER, Version
from app.models_entries import Entry
from app.models_lists import EDIT, READ
from app.models_watch import WatchEvent
from app.services import archive, backups, from_browser, rearchive, scheduler, watchers

from .conftest import make_account, new_client
from .test_mark4 import Engine, _html, _list, _save, _versions, make_site
from .test_mark12 import _link, _open
from .test_mark13 import _connect, _ext
from .test_mark15 import _entries, _read, _run
from .test_mark16 import _file, _made, _manifest
from .test_mark17 import _key, _ok, _switch
from .test_mark26 import _share

PAGE = (b"<html><head><title>Meine Bestellung 4711</title><style>h1 { color: red }</style>"
        b"<script>steal()</script></head><body><h1>Bestellung 4711</h1>"
        b"<p>Geliefert am Montag an die Packstation, Sendungsnummer 00340434.</p>"
        b"<form><input name='user' value='geheim-name'><input type='password' value='geheim-passwort'>"
        b"<input type='hidden' name='csrf' value='geheim-token'><input type='checkbox' checked>"
        b"<textarea name='msg'>geheim-text</textarea>"
        b"<select><option value='a' selected>Erste</option></select></form>"
        b"<img src='https://shop.example/bild.png' onerror='steal()'><iframe src='https://evil.example/'></iframe>"
        b"</body></html>")


def _jpeg(size: tuple[int, int] = (64, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 60, 20)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def site():
    return make_site()


@pytest.fixture(autouse=True)
def engine() -> Engine:
    from app.services import browser

    made = Engine()
    browser.ENGINE[0] = made
    return made


def _send(ext, entry_id: int, *, shot: bytes | None = None, html: bytes | None = PAGE, key: str = "",
          url: str = "", title: str = "Meine Bestellung"):
    files = {}
    if shot is not None:
        files["shot"] = ("shot.jpg", shot, "image/jpeg")
    if html is not None:
        files["html"] = ("page.html", html, "text/html")
    data = {"key": key, "url": url, "title": title}
    return ext.post(f"/api/extension/entries/{entry_id}/capture", data=data, files=files)


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _entry(entry_id: int) -> Entry:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        assert found is not None
        db.expunge(found)
        return found


def _set(entry_id: int, **values) -> None:
    with SessionLocal() as db:
        entry = db.get(Entry, entry_id)
        for name, value in values.items():
            setattr(entry, name, value)
        db.commit()


def _events(entry_id: int) -> list[WatchEvent]:
    with SessionLocal() as db:
        return list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry_id)))


def _round() -> None:
    for _ in range(30):
        if not scheduler.run_pending():
            break


def _later(hours: float) -> None:
    clock.shift(timedelta(hours=hours))


def _ext_save(ext, url: str, list_id: int, **extra) -> dict:
    answer = ext.post("/api/extension/save", json={"url": url, "list_id": list_id, **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()["entry"]


def _captured(client, site, url: str = "https://shop.example/bestellung/4711", *, status: int = 401,
              list_id: int | None = None) -> tuple[dict, str]:
    """A page behind a sign-in: the server gets ``status``, the browser sends the page along."""
    site.add(url, b"Bitte anmelden", status=status)
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, list_id if list_id is not None else _list(client)["id"], capture=True)
        sent = _send(ext, entry["id"], shot=_jpeg(), url=url)
        assert sent.status_code == 200, sent.text
    return entry, token


# --- The version (AC-1, AC-4, AC-5, AC-6, AC-7, AC-11, EC-2, EC-5) ---------------------------------------------------


def test_ac1_ac5_the_sent_page_becomes_a_version_from_the_browser_with_its_sizes(client, account, site):
    """MARK-32 AC-1, AC-5: the entry is saved as before, then the screenshot (JPEG) and the HTML become a version with
    reason ``browser``, kind ``page``; the answer names the sizes, the API the reason."""
    entry, _token = _captured(client, site)
    [version] = _versions(entry["id"])
    assert version.reason == BROWSER and version.kind == "page" and version.via_browser is False
    assert version.shot_bytes and version.html_bytes and version.shot_width == 64
    first = client.get(f"/api/entries/{entry['id']}/versions").json()["versions"][0]
    assert first["reason"] == "browser" and first["final_url"] == "https://shop.example/bestellung/4711"
    shot = client.get(f"/api/entries/{entry['id']}/versions/{version.id}/shot")
    assert shot.status_code == 200 and shot.content[:3] == b"\xff\xd8\xff"
    # The title came from the browser: no "Die Seite antwortet gerade nicht", no more quick looks.
    shown = client.get(f"/api/entries/{entry['id']}").json()
    assert shown["fetch_state"] == "ok" and shown["title"]


def test_ac1_the_answer_names_both_sizes(client, account, site):
    """MARK-32 AC-1: the popup names the sizes from the answer."""
    url = "https://shop.example/a"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        sent = _send(ext, entry["id"], shot=_jpeg())
    body = sent.json()
    assert body["version"]["shot_bytes"] > 0 and body["version"]["html_bytes"] > 0
    assert body["entry"]["id"] == entry["id"]


def test_ac6_ec2_the_html_is_cleaned_without_any_typed_value_and_served_in_the_sandbox(client, account, site):
    """MARK-32 AC-6, EC-2: nothing that runs or loads, no value of an input, box, choice or text area (also hidden
    and password ones) stays; the copy comes with the sandbox headers of MARK-24, "Herunterladen" gives that file."""
    entry, _token = _captured(client, site)
    [version] = _versions(entry["id"])
    base = f"/api/entries/{entry['id']}/versions/{version.id}"
    page = client.get(f"{base}/html")
    assert page.status_code == 200
    text = page.content.decode("utf-8")
    for secret in ("geheim-name", "geheim-passwort", "geheim-token", "geheim-text", "steal", "evil.example",
                   "<script", "<iframe", "shop.example/bild.png", "checked", "selected"):
        assert secret not in text, secret
    assert "Bestellung 4711" in text and "color: red" in text and '<option value="a">Erste</option>' in text
    policy = page.headers["content-security-policy"]
    assert policy.startswith("sandbox;") and "default-src 'none'" in policy and "script" not in policy
    down = client.get(f"{base}/html?download=1")
    assert down.headers["content-disposition"].startswith("attachment") and down.content == page.content


def test_ac7_the_text_feeds_search_reading_and_the_preview(client, account, site):
    """MARK-32 AC-7: the version's text is found by the search and read by the reading view; the screenshot becomes
    the preview of an entry without one."""
    entry, _token = _captured(client, site)
    found = client.get("/api/search", params={"q": "Packstation"}).json()
    assert entry["id"] in [item["entry"]["id"] for item in found["items"]]
    [version] = _versions(entry["id"])
    assert "geheim" not in version.text and "Packstation" in version.text
    view = client.get(f"/api/entries/{entry['id']}/versions/{version.id}/reader")
    assert view.status_code == 200 and "Packstation" in view.text
    assert _entry(entry["id"]).preview_at is not None
    assert client.get(f"/api/entries/{entry['id']}/preview").status_code == 200


def test_ac11_the_browser_version_is_the_first_the_server_makes_none(client, account, site):
    """MARK-32 AC-11: saved with a capture, the server waits for it and then makes no first version of its own;
    "Jetzt archivieren" stays possible."""
    entry, _token = _captured(client, site, status=200)
    _later(1)
    _round()
    assert [version.reason for version in _versions(entry["id"])] == [BROWSER]
    assert _entry(entry["id"]).archive_due_at is None
    site.add("https://shop.example/bestellung/4711", _html())
    made = client.post(f"/api/entries/{entry['id']}/archive")
    assert made.status_code in (200, 202), made.text
    _later(1)
    _round()
    assert [version.reason for version in _versions(entry["id"])] == [BROWSER, archive.MANUAL]


def test_ac11_a_capture_that_is_announced_holds_the_servers_first_version_back(client, account, site):
    """MARK-32 AC-11: ``capture: true`` on saving moves the server's first version back, so the browser's comes
    first; a fetch already running when it comes makes none."""
    url = "https://shop.example/wartet"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"], capture=True)
    _round()
    assert _versions(entry["id"]) == []
    found = _entry(entry["id"])
    assert found.archive_due_at is not None and found.archive_due_at > clock.now() + timedelta(minutes=1)


def test_ac11_a_fetch_running_when_the_browser_version_comes_makes_none(client, account, site):
    """MARK-32 AC-11: the server's first fetch runs; while it does, the browser's version comes. The fetch then makes
    no version of its own."""
    import httpx

    from app.services import fetcher

    url = "https://shop.example/gleichzeitig"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        sent: list[int] = []

        def meanwhile(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/gleichzeitig" and not sent:
                sent.append(_send(ext, entry["id"], shot=_jpeg(), url=url).status_code)
            return site.handler(request)

        fetcher.TRANSPORT[0] = httpx.MockTransport(meanwhile)
        _round()
    assert sent == [200]
    assert [version.reason for version in _versions(entry["id"])] == [BROWSER]


def test_ac4_a_saved_entry_gets_one_more_version_from_the_browser(client, account, site):
    """MARK-32 AC-4: "Neue Fassung aus dem Browser" on a saved page adds a version to the entry there."""
    url = "https://shop.example/schon"
    site.add(url, _html())
    entry = _save(client, url, _list(client)["id"])
    _round()
    assert len(_versions(entry["id"])) == 1
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert _send(ext, entry["id"], shot=_jpeg()).status_code == 200
        assert _send(ext, entry["id"], shot=None).status_code == 200
    assert [version.reason for version in _versions(entry["id"])] == [archive.FIRST, BROWSER, BROWSER]


def test_ec5_another_address_stays_with_the_entry_and_is_named(client, account, site):
    """MARK-32 EC-5: taken on the page after the sign-in, the version belongs to the entry and names that address."""
    url = "https://shop.example/login?next=/konto"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        sent = _send(ext, entry["id"], url="https://shop.example/konto/bestellungen")
    assert sent.status_code == 200 and sent.json()["version"]["final_url"] == "https://shop.example/konto/bestellungen"
    [version] = [one for one in _versions(entry["id"]) if one.reason == BROWSER]
    assert version.entry_id == entry["id"] and version.final_url == "https://shop.example/konto/bestellungen"
    with _ext(token) as ext:
        odd = _send(ext, entry["id"], url="javascript:alert(1)")
    assert odd.json()["version"]["final_url"] == url


# --- Limits, rights, doubles (AC-8, EC-1, EC-4, EC-9) ---------------------------------------------------------------


def test_ac8_html_over_15_mb_and_a_screenshot_over_10_mb_are_refused(client, account, site, monkeypatch):
    """MARK-32 AC-8: the limits are 15 MB HTML and 10 MB screenshot; a bigger part is refused with its own code, the
    entry stays; only a JPEG is a screenshot."""
    assert from_browser.HTML_MOST == 15 * 1024 * 1024 and from_browser.SHOT_MOST == 10 * 1024 * 1024
    monkeypatch.setattr(from_browser, "HTML_MOST", 2000)
    monkeypatch.setattr(from_browser, "SHOT_MOST", 2000)
    url = "https://shop.example/gross"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        big_page = _send(ext, entry["id"], html=b"<p>" + b"x" * 3000 + b"</p>")
        big_shot = _send(ext, entry["id"], html=None, shot=_jpeg((400, 400)) + b"\0" * 3000)
        png = _send(ext, entry["id"], html=None, shot=b"\x89PNG\r\n\x1a\n" + b"0" * 50)
        nothing = _send(ext, entry["id"], html=None)
    assert big_page.status_code == 413 and _code(big_page) == "html_too_big"
    assert big_shot.status_code == 413 and _code(big_shot) == "shot_too_big"
    assert png.status_code == 415 and nothing.status_code == 422
    assert client.get(f"/api/entries/{entry['id']}").status_code == 200
    assert [one for one in _versions(entry["id"]) if one.reason == BROWSER] == []


def test_ac8_the_body_limit_of_the_way_is_25_mb_and_the_form(client, account):
    """MARK-32 AC-8: the guard in front of the routes lets 25 MB and the form through on this way only."""
    from app.middleware import MAX_BODY, body_limit

    assert body_limit("/api/extension/entries/7/capture") == 26 * 1024 * 1024
    assert body_limit("/api/extension/save") == MAX_BODY


def test_ec1_read_only_is_403_another_accounts_entry_404_owner_and_edit_may(client, account, site):
    """MARK-32 EC-1: only the owner and "Bearbeiten" send; "Lesen" gets 403, an entry of a list the account does not
    have 404, before anything of the body is read."""
    owner_list = _list(client, "Geteilt")
    url = "https://shop.example/geteilt"
    site.add(url, _html())
    entry = _save(client, url, owner_list["id"])
    reader, editor, stranger = make_account("ute"), make_account("ben"), make_account("kai")
    _share(client, owner_list["id"], reader.id, READ)
    _share(client, owner_list["id"], editor.id, EDIT)
    answers = {}
    for who in (reader, editor, stranger):
        with new_client(who) as their:
            token, _ = _connect(their)
            with _ext(token) as ext:
                answers[who.name] = _send(ext, entry["id"])
    assert answers["ute"].status_code == 403 and _code(answers["ute"]) == "read_only"
    assert answers["kai"].status_code == 404
    assert answers["ben"].status_code == 200


def test_ec1_read_only_is_refused_before_the_body_is_read(client, account, site):
    """MARK-32 EC-1: "Lesen" with a body over the way's own limit gets 403, not 413: the rights come before the
    body."""
    from app.services import uploads

    owner_list = _list(client, "Geteilt")
    url = "https://shop.example/vorher"
    site.add(url, _html())
    entry = _save(client, url, owner_list["id"])
    reader = make_account("ute")
    _share(client, owner_list["id"], reader.id, READ)
    with new_client(reader) as their:
        token, _ = _connect(their)
        with _ext(token) as ext:
            answer = ext.post(f"/api/extension/entries/{entry['id']}/capture", content=b"x",
                              headers={"Content-Type": "multipart/form-data; boundary=b",
                                       "Content-Length": str(from_browser.SHOT_MOST + from_browser.HTML_MOST
                                                             + uploads.FORM_EXTRA + 1)})
    assert answer.status_code == 403 and _code(answer) == "read_only"


def test_ec1_the_way_lies_inside_the_extensions_reach(client, account):
    """MARK-32 EC-1: the extension's key reaches the way of sending under ``/api/extension``."""
    from app.deps import extension_reaches

    assert extension_reaches("POST", "/api/extension/entries/12/capture")


def test_ec4_the_same_key_twice_makes_one_version_and_a_full_disk_says_so(client, account, site, monkeypatch):
    """MARK-32 EC-4: a double click or "Nochmal senden" with the same key makes at most one version; a full disk is
    507 ``no_room`` and the entry stays."""
    url = "https://shop.example/doppelt"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        first = _send(ext, entry["id"], key="doppelklick")
        again = _send(ext, entry["id"], key="doppelklick")
        assert first.json()["version"]["id"] == again.json()["version"]["id"]

        def full(*_args, **_kwargs):
            raise archive.Full()

        monkeypatch.setattr(archive, "write", full)
        stopped = _send(ext, entry["id"], key="k-other-key-1")
    assert stopped.status_code == 507 and _code(stopped) == "no_room"
    assert len([one for one in _versions(entry["id"]) if one.reason == BROWSER]) == 1
    assert client.get(f"/api/entries/{entry['id']}").status_code == 200


def test_ec9_more_than_60_in_an_hour_is_429_and_an_hour_later_it_goes_again(client, account, site, monkeypatch):
    """MARK-32 EC-9: the 61st version from the browser of an account within an hour is refused with 429; the entry
    stays, another account is not counted, an hour later it goes again."""
    url = "https://shop.example/viel"
    site.add(url, _html())
    token, _ = _connect(client)
    calls = []
    real = archive.write

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(archive, "write", counted)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        for number in range(from_browser.HOUR_MOST):
            assert _send(ext, entry["id"], html=b"<p>Teil %d</p>" % number).status_code == 200
        refused = _send(ext, entry["id"])
        assert refused.status_code == 429 and _code(refused) == "too_many_captures"
        _later(1.01)
        assert _send(ext, entry["id"]).status_code == 200
    assert from_browser.HOUR_MOST == 60


# --- "Nur aus dem Browser erreichbar" (AC-9, AC-10, EC-10, EC-12) ---------------------------------------------------


@pytest.mark.parametrize("status", [401, 403, 404, 410, 429, 500])
def test_ac9_a_page_the_server_does_not_reach_is_browser_only_not_dead(client, account, site, status):
    """MARK-32 AC-9: with a version from the browser, 401/403/404/410/429 or an error at the daily check is "Nur aus
    dem Browser erreichbar": no failure counted, no dead, no "Gesperrt", no event; the API names ``browser_only``."""
    entry, _token = _captured(client, site, status=status)
    for _ in range(4):
        _later(24.1)
        _round()
    found = _entry(entry["id"])
    assert found.browser_only is True and found.dead is False and found.fail_count == 0
    assert found.alive_blocked is None and _events(entry["id"]) == []
    row = client.get(f"/api/entries/{entry['id']}").json()
    assert row["browser_only"] is True and row["dead"] is False and row["alive"]["browser_only"] is True
    listed = client.get("/api/entries", params={"list_id": row["list"]["id"]}).json()["items"]
    assert listed[0]["browser_only"] is True


def test_ac9_no_answer_and_a_redirect_elsewhere_are_browser_only(client, account, site):
    """MARK-32 AC-9: no answer at all and a redirect to another page (the sign-in) count the same."""
    url = "https://forum.example/thread/9"
    site.add(url, b"", status=302, location="https://forum.example/login")
    site.add("https://forum.example/login", _html("Anmelden"))
    entry, _token = _captured(client, site, url=url, status=302)
    site.add(url, b"", status=302, location="https://forum.example/login")
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.browser_only is True and found.redirect_to == "" and _events(entry["id"]) == []


def test_ac9_without_a_browser_version_mark6_stays_as_it_was(client, account, site):
    """MARK-32 AC-9: an entry without a version from the browser is dead at 404 as before (MARK-6)."""
    url = "https://weg.example/seite"
    site.add(url, _html())
    entry = _save(client, url, _list(client)["id"])
    _round()
    site.add(url, b"weg", status=404)
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.dead is True and found.browser_only is False
    assert [event.kind for event in _events(entry["id"])] == ["dead"]


def test_ac10_a_watcher_makes_no_version_and_no_event_and_shows_the_state(client, account, site):
    """MARK-32 AC-10: a watcher due on a page only the browser reaches makes no version and no event and shows
    ``browser_only``; 2xx on the same page ends it silently and the watcher works as before."""
    url = "https://shop.example/bestellung/4711"
    entry, _token = _captured(client, site, url=url, status=403)
    added = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any", "every": "6h"})
    assert added.status_code in (200, 201), added.text
    for _ in range(3):
        _later(6.1)
        _round()
    assert [version.reason for version in _versions(entry["id"])] == [BROWSER]
    assert _events(entry["id"]) == []
    row = client.get(f"/api/entries/{entry['id']}").json()
    [watcher] = row["watch_states"]
    assert watcher["state"] == watchers.BROWSER_ONLY and watcher["last_result"]["key"] == "browser_only"
    site.add(url, _html())
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.browser_only is False and found.dead is False
    assert not [event for event in _events(entry["id"]) if event.kind in ("back", "dead")]
    row = client.get(f"/api/entries/{entry['id']}").json()
    assert row["watch_states"][0]["state"] != watchers.BROWSER_ONLY


def test_ec10_a_dead_entry_changes_silently_to_browser_only(client, account, site):
    """MARK-32 EC-10: a dead entry that gets a version from the browser is "Nur aus dem Browser erreichbar" at once,
    without an event ``back`` and without a message."""
    url = "https://alt.example/seite"
    site.add(url, _html())
    entry = _save(client, url, _list(client)["id"])
    _round()
    site.add(url, b"weg", status=404)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).dead is True
    before = len(_events(entry["id"]))
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert _send(ext, entry["id"], shot=_jpeg()).status_code == 200
    found = _entry(entry["id"])
    assert found.dead is False and found.browser_only is True and found.dead_since is None
    _later(24.1)
    _round()
    assert len(_events(entry["id"])) == before
    assert _entry(entry["id"]).browser_only is True


def test_ec12_a_sign_in_page_with_200_counts_as_reachable(client, account, site):
    """MARK-32 EC-12: a page that answers the server with 200 is reachable; the state ends (known limit)."""
    url = "https://intranet.example/seite"
    entry, _token = _captured(client, site, url=url, status=401)
    _later(24.1)
    _round()
    assert _entry(entry["id"]).browser_only is True
    site.add(url, _html("Anmelden"))
    _later(24.1)
    _round()
    assert _entry(entry["id"]).browser_only is False


def test_mark36_rearchiving_skips_browser_only_entries(client, account, site):
    """MARK-32 with MARK-36: "Archivkopien neu anlegen" leaves out an entry only the browser reaches."""
    entry, _token = _captured(client, site, status=401)
    _later(24.1)
    _round()
    with SessionLocal() as db:
        plan = rearchive.plan_selection(db, account.id, [entry["id"]])
    assert plan.ids == [] and plan.skipped.get(rearchive.BROWSER_ONLY) == [entry["id"]]


# --- Home network (EC-8) --------------------------------------------------------------------------------------------


def test_ec8_a_home_bookmark_takes_the_version_and_stays_one(client, account, site):
    """MARK-32 EC-8: a home-network bookmark takes a version from the browser and stays a bookmark the server never
    fetches."""
    url = "https://drucker.intern.example/status"
    entry = _save(client, url, _list(client)["id"])
    _round()
    assert _entry(entry["id"]).archive_state == "local"
    hits = len(site.hits)
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert _send(ext, entry["id"], shot=_jpeg()).status_code == 200
    _later(24.1)
    _round()
    found = _entry(entry["id"])
    assert found.archive_state == "local" and found.browser_only is False
    assert [version.reason for version in _versions(entry["id"])] == [BROWSER]
    assert len(site.hits) == hits


# --- Settings and state (AC-3, EC-7, EC-11) -------------------------------------------------------------------------


def test_ac3_ec7_ec11_the_state_says_the_server_can_and_which_lists_send_by_themselves(client, account, site):
    """MARK-32 AC-3, EC-7, EC-11: the state names the limits (the server can), nothing sends from the factory;
    "immer" holds for own lists without sharing or guest link, any list with its own check; the setting is the
    account's, the same in every browser."""
    own = _list(client, "Eigen")
    shared = _list(client, "Familie")
    linked = _list(client, "Öffentlich")
    _share(client, shared["id"], make_account("ute").id, READ)
    _link(client, linked["id"])
    token, _ = _connect(client)
    with _ext(token) as ext:
        state = ext.get("/api/extension/state").json()
        assert state["capture"] == {"html_most": from_browser.HTML_MOST, "shot_most": from_browser.SHOT_MOST,
                                    "capture_always": False, "capture_lists": []}
        by_name = {row["name"]: row for row in state["lists"]}
        assert not any(row["capture"] for row in state["lists"])
        assert by_name["Familie"]["shared"] is True and by_name["Öffentlich"]["shared"] is True
        assert by_name["Eigen"]["shared"] is False
        set_always = ext.put("/api/extension/prefs", json={"capture_always": True, "capture_lists": [linked["id"]]})
        assert set_always.status_code in (200, 403), set_always.text
    # The prefs are written from the signed-in page (browser only, MARK-13).
    answer = client.put("/api/extension/prefs", json={"capture_always": True, "capture_lists": [linked["id"]]})
    assert answer.status_code == 200, answer.text
    other_token, _ = _connect(client, "Firefox auf Linux")
    with _ext(other_token) as other:
        by_name = {row["name"]: row for row in other.get("/api/extension/state").json()["lists"]}
    assert by_name["Eigen"]["capture"] is True
    assert by_name["Familie"]["capture"] is False
    assert by_name["Öffentlich"]["capture"] is True
    assert own["id"] != shared["id"]


def test_ac3_capture_lists_take_only_lists_the_account_may_save_into(client, account):
    """MARK-32 AC-3: a list under "Außerdem in diesen Listen" must be one the account may save into."""
    theirs = make_account("ute")
    with new_client(theirs) as ute:
        foreign = _list(ute, "Fremd")
        readable = _list(ute, "Lesbar")
        _share(ute, readable["id"], account.id, READ)
    for wrong in ([foreign["id"]], [readable["id"]], ["x"], "kein"):
        answer = client.put("/api/extension/prefs", json={"capture_lists": wrong})
        assert answer.status_code in (403, 422), (wrong, answer.text)
    mine = _list(client, "Meine")
    assert client.put("/api/extension/prefs", json={"capture_lists": [mine["id"], mine["id"]]}).status_code == 200
    assert client.get("/api/extension/prefs").json()["capture_lists"] == [mine["id"]]


# --- ZIP, backup, MCP, guest (AC-5, AC-9, AC-13, EC-7) --------------------------------------------------------------


def test_ac13_the_zip_keeps_the_reason_and_the_import_cleans_again(client, account, site):
    """MARK-32 AC-13: the ZIP with copies holds the version with reason ``browser``, its screenshot and its cleaned
    HTML; the own ZIP comes back with the reason and its HTML is cleaned again (a value slipped into the file goes)."""
    entry, _token = _captured(client, site)
    data = _file(client, _made(client, format="zip", shots=True, copies=True))
    manifest, names, handle = _manifest(data)
    del manifest
    assert re.search(rb'"reason":\s*"browser"', handle.read("nexmark.json"))
    html_names = [name for name in names if name.endswith("/page.html")]
    assert html_names and any(name.endswith("/" + archive.SHOT) for name in names)
    # A value put into the file afterwards is cleaned out on the way in.
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename in html_names:
                content = content.replace(b"</body>", b"<input value='eingeschmuggelt'></body>")
            target.writestr(item, content)
    other = make_account("ben")
    with new_client(other) as ben:
        job = _read(ben, "nexmark", out.getvalue(), "nexmark.zip")
        done = _run(ben, job, skip_known=True, watchers="none")
        assert done["state"] == "done", done
        [made] = _entries(other.id)
        [version] = _versions(made.id)
        assert version.reason == BROWSER
        copied = (archive.version_dir(version) / archive.HTML_FILE).read_bytes()
        assert b"eingeschmuggelt" not in copied and b"Bestellung 4711" in copied
    assert entry["id"] != made.id


def test_ac13_the_backup_holds_the_files_of_the_version(client, account, site):
    """MARK-32 AC-13: the backup holds the files of a version from the browser like every version."""
    entry, _token = _captured(client, site)
    [version] = _versions(entry["id"])
    folder = archive.version_dir(version)
    made = backups.create(kind=backups.MANUAL)
    with zipfile.ZipFile(backups.folder() / made.name) as handle:
        names = set(handle.namelist())
    root = config.get_settings().archive_dir
    files = [file for file in folder.iterdir() if file.is_file()]
    assert {archive.SHOT, archive.HTML_FILE} <= {file.name for file in files}
    for file in files:
        assert f"archive/{file.relative_to(root).as_posix()}" in names, file.name


def test_ac9_the_mcp_names_browser_only(client, account, site):
    """MARK-32 AC-9: the AI access names the state ``browser_only``."""
    entry, _token = _captured(client, site, status=403)
    _later(24.1)
    _round()
    _switch(client)
    secret = _key(client, right="read")["secret"]
    read = _ok(secret, "read_entry", entry_id=entry["id"])
    assert read["browser_only"] is True and read["dead"] is False


def test_ac5_ec7_guests_see_the_version_from_the_browser_marked(client, account, site):
    """MARK-32 AC-5, EC-7: with "Archivkopie zeigen", guests of an entry link see the version, marked "aus dem
    Browser"."""
    from .test_mark31 import _entry_link

    entry, _token = _captured(client, site)
    token = _entry_link(client, entry["id"], options={"show_archive": True})
    shown = _open(token).json()
    assert shown["archive"]["from_browser"] is True and shown["archive"]["shot"]


def test_extension_save_still_works_without_capture(client, account, site):
    """MARK-32 EC-11: an older extension that sends no ``capture`` saves as before, the server fetches its first
    version."""
    url = "https://shop.example/alt"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
    _round()
    assert [version.reason for version in _versions(entry["id"])] == [archive.FIRST]
    assert isinstance(Version.reason, object)


# --- After the review ------------------------------------------------------------------------------------------------

#: The schema of the version before MARK-32 (``19d390e``), as ``init_db`` made it: the database an update starts on.
OLD_SCHEMA = Path(__file__).with_name("schema_19d390e.sql")
#: Tables made after that schema, with the columns they were made with that are required without a default the
#: start could write into a table of before: ``create_all`` makes them with the table, they are never added later.
#: A table new in a version adds its name and those columns here; a column added to a table later needs a
#: ``server_default`` instead.
BORN_WITH_TABLE: dict[str, set[str]] = {}


def _value_for(declared: str) -> Any:
    """A value SQLite takes for a column of ``declared`` type, for a row of before."""
    kind = declared.upper()
    if "INT" in kind or "BOOL" in kind:
        return 1
    if "FLOAT" in kind or "REAL" in kind or "NUMERIC" in kind:
        return 1.0
    if "DATE" in kind:
        return "2026-01-01 00:00:00.000000"
    if "BLOB" in kind or "BINARY" in kind:
        return b"x"
    if "JSON" in kind:
        return "[]"
    return "x"


def _old_database(path: Path) -> None:
    """A database file of ``19d390e``'s schema with one row in every table (number 1 everywhere, so every reference
    finds its row)."""
    connection = sqlite3.connect(path)
    connection.executescript(OLD_SCHEMA.read_text())
    tables = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
    for table in tables:
        columns = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        names = [column[1] for column in columns]
        values = [_value_for(column[2]) for column in columns]
        marks = ", ".join("?" for _ in names)
        connection.execute(f'INSERT INTO "{table}" ({", ".join(names)}) VALUES ({marks})', values)  # noqa: S608
    connection.commit()
    connection.close()


def _born(path: Path) -> dict[str, set[str]]:
    """Per table of the old schema: its columns required there without a default."""
    connection = sqlite3.connect(path)
    born: dict[str, set[str]] = {}
    for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        born[table] = {column[1] for column in connection.execute(f'PRAGMA table_info("{table}")')
                       if column[3] and column[4] is None}
    connection.close()
    return born


def test_review_b1_every_column_of_every_model_can_be_added_to_a_table_with_rows(tmp_path, monkeypatch):
    """MARK-32 review B1 (and MARK-29 B1): any column a newer version brings is added at the start to a table of
    before that holds rows, and those rows get a value the model takes (a required column never stays empty). Every
    column of every model is tried at once: each table holds only its key and the columns it was made with, and one
    row; ``_add_missing_columns`` adds the rest."""
    from sqlalchemy import create_engine

    from app import db as db_module
    from app.models import Base

    _old_database(tmp_path / "schema.db")
    born = _born(tmp_path / "schema.db")
    stub = sqlite3.connect(tmp_path / "stub.db")
    kept: dict[str, list[str]] = {}
    for table in Base.metadata.sorted_tables:
        made_with = BORN_WITH_TABLE.get(table.name, born.get(table.name, set()))
        kept[table.name] = [column.name for column in table.columns
                            if column.primary_key or column.name in made_with]
        stub.execute(f'CREATE TABLE "{table.name}" ({", ".join(chr(34) + name + chr(34) for name in kept[table.name])})')
        stub.execute(f'INSERT INTO "{table.name}" DEFAULT VALUES')
    stub.commit()
    stub.close()
    monkeypatch.setattr(db_module, "engine", create_engine(f"sqlite:///{tmp_path / 'stub.db'}"))
    monkeypatch.setattr(backups, "create", lambda **_kwargs: None)
    added = db_module._add_missing_columns()
    connection = sqlite3.connect(tmp_path / "stub.db")
    empty = []
    for table in Base.metadata.sorted_tables:
        missing = [column for column in table.columns if column.name not in kept[table.name]]
        for column in missing:
            assert f"{table.name}.{column.name}" in added
            [value] = connection.execute(f'SELECT "{column.name}" FROM "{table.name}"').fetchone()  # noqa: S608
            if not column.nullable and value is None:
                empty.append(f"{table.name}.{column.name}")
    connection.close()
    assert empty == []
    assert "extension_prefs.capture_lists" in added and "entries.browser_only" in added


def test_review_b1_a_database_of_before_mark32_starts_and_the_new_columns_hold_their_defaults(tmp_path, monkeypatch):
    """MARK-32 review B1: ``init_db()`` on a database of ``19d390e`` (before MARK-32) starts; the account's setting
    sends nothing (``capture_always`` off, ``capture_lists`` an empty list) and no entry is "Nur aus dem Browser
    erreichbar"."""
    from sqlalchemy import create_engine

    from app import db as db_module
    from app.models_extension import ExtensionPrefs
    from app.services import extension

    _old_database(tmp_path / "old.db")
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    monkeypatch.setattr(db_module, "engine", old)
    monkeypatch.setattr(backups, "create", lambda **_kwargs: None)
    db_module.init_db()
    with old.connect() as connection:
        prefs = connection.exec_driver_sql("SELECT capture_always, capture_lists FROM extension_prefs").one()
        browser_only = connection.exec_driver_sql("SELECT browser_only FROM entries").scalar()
    assert (prefs[0], json.loads(prefs[1]), browser_only) == (0, [], 0)
    from sqlalchemy.orm import Session

    with Session(old) as db:
        stored = db.get(ExtensionPrefs, 1)
        assert stored is not None
        assert extension.capture_shown(stored, [])["capture_lists"] == []


@pytest.mark.parametrize("status", [404, 410, 403])
def test_review_b2_ac9_nothing_is_dead_or_refused_before_the_announced_capture_arrives(client, account, site, status):
    """MARK-32 review B2, AC-9: saved with ``capture: true`` on a page that turns the server away, a round of the
    planner before the capture arrives (the extension still takes the picture and uploads) neither checks the page
    nor lets a watcher look: no "dead", no "Gesperrt", no event, no notification. With the capture the entry is "Nur
    aus dem Browser erreichbar", and stays so without an event."""
    url = "https://code.example/privat/repo"
    site.add(url, b"Not Found", status=status)
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"], capture=True, watchers=[{"kind": "any", "every": "6h"}])
        _round()
        before = _entry(entry["id"])
        assert before.dead is False and before.alive_blocked is None and before.fail_count == 0
        assert _events(entry["id"]) == []
        _later(0.01)
        _round()
        assert _send(ext, entry["id"], shot=_jpeg(), url=url).status_code == 200
    for _ in range(2):
        _later(24.1)
        _round()
    found = _entry(entry["id"])
    assert found.browser_only is True and found.dead is False and found.alive_blocked is None
    assert _events(entry["id"]) == []


def test_review_b2_without_the_capture_the_checks_run_after_the_moment(client, account, site):
    """MARK-32 review B2: should the announced capture never come, the check for dead pages runs after
    ``FIRST_WAIT`` as for any new entry (a 404 makes it dead)."""
    url = "https://code.example/weg"
    site.add(url, b"Not Found", status=404)
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"], capture=True)
    _round()
    assert _entry(entry["id"]).dead is False
    clock.shift(from_browser.FIRST_WAIT + timedelta(seconds=5))
    _round()
    assert _entry(entry["id"]).dead is True


def test_review_b4_ac3_a_list_no_longer_writable_drops_out_and_the_card_still_changes(client, account):
    """MARK-32 review B4, AC-3: a list under "Außerdem in diesen Listen" whose share was taken back (or that went)
    shows no more, in the card and for the extension; switching another list still goes (no 403), and the list
    of before drops out of the stored setting. A list the account never had stays refused."""
    ben = make_account("ben")
    with new_client(ben) as other:
        bens = _list(other, "Bens")
        _share(other, bens["id"], account.id, EDIT)
    mine, gone = _list(client, "Meine"), _list(client, "Weg")
    answer = client.put("/api/extension/prefs", json={"capture_lists": [bens["id"], gone["id"]]})
    assert answer.status_code == 200, answer.text
    with new_client(ben) as other:
        assert other.delete(f"/api/sharing/list/{bens['id']}/people/{account.id}").status_code in (200, 204)
    assert client.delete(f"/api/lists/{gone['id']}").status_code in (200, 204)
    shown = client.get("/api/extension/prefs").json()
    assert shown["capture_lists"] == []
    token, _ = _connect(client)
    with _ext(token) as ext:
        assert ext.get("/api/extension/state").json()["capture"]["capture_lists"] == []
    switched = client.put("/api/extension/prefs", json={"capture_lists": [bens["id"], gone["id"], mine["id"]]})
    assert switched.status_code == 200, switched.text
    assert switched.json()["capture_lists"] == [mine["id"]]
    with SessionLocal() as db:
        from app.models_extension import ExtensionPrefs

        assert db.get(ExtensionPrefs, account.id).capture_lists == [mine["id"]]
    refused = client.put("/api/extension/prefs", json={"capture_lists": [bens["id"]]})
    assert refused.status_code == 403


def _huge_jpeg(width: int, height: int) -> bytes:
    """A small JPEG whose header claims ``width`` × ``height`` pixels (a picture built to fill the memory)."""
    data = bytearray(_jpeg((16, 16)))
    at = data.find(b"\xff\xc0")
    data[at + 5:at + 9] = height.to_bytes(2, "big") + width.to_bytes(2, "big")
    return bytes(data)


def test_review_b6_ac8_a_screenshot_with_too_many_pixels_is_refused(client, account, site):
    """MARK-32 review B6, AC-8: a JPEG of a few kilobytes with 60 million pixels is refused with 413 before anything
    decodes it; the preview decodes a JPEG at the smallest scale still as wide as the preview."""
    from PIL import JpegImagePlugin

    from app.services import browser

    url = "https://shop.example/bombe"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        refused = _send(ext, entry["id"], shot=_huge_jpeg(8000, 7500), html=None)
        assert refused.status_code == 413 and _code(refused) == "shot_too_big"
        assert _send(ext, entry["id"], shot=_huge_jpeg(6000, 4000), html=None).status_code != 413
    asked = []
    real = JpegImagePlugin.JpegImageFile.draft

    def draft(self, mode, size):
        asked.append((mode, size))
        return real(self, mode, size)

    JpegImagePlugin.JpegImageFile.draft = draft
    try:
        assert browser.thumbnail(_jpeg((1600, 1200))) is not None
    finally:
        JpegImagePlugin.JpegImageFile.draft = real
    assert asked == [("RGB", (640, 400))]


def test_review_b7_ec9_a_capture_over_the_limit_is_refused_before_it_is_cleaned(client, account, site, monkeypatch):
    """MARK-32 review B7, EC-9: the 61st capture within the hour is refused before its HTML is cleaned; a capture
    that fails (nothing sent) does not count."""
    from app.services import uploads

    url = "https://shop.example/zaehlen"
    site.add(url, _html())
    token, _ = _connect(client)
    cleaned = []
    real = uploads.clean_html

    def counted(*args, **kwargs):
        cleaned.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(uploads, "clean_html", counted)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        assert _send(ext, entry["id"], html=None).status_code == 422
        for number in range(from_browser.HOUR_MOST):
            assert _send(ext, entry["id"], html=b"<p>Teil %d</p>" % number).status_code == 200
        assert len(cleaned) == from_browser.HOUR_MOST
        refused = _send(ext, entry["id"])
        assert refused.status_code == 429
    assert len(cleaned) == from_browser.HOUR_MOST


def test_review_b8_ec2_text_areas_editable_parts_and_button_values_keep_nothing_typed(client, account, site):
    """MARK-32 review B8, EC-2: ``<textarea/>`` (read as open by browsers), anything ``contenteditable`` (a mail being
    written, a chat's input; not ``contenteditable="false"``) and a button's value keep nothing typed, neither in the
    HTML copy nor in the page text; the page around them stays."""
    page = (b"<html><body><p>Vorher sichtbar</p><textarea/>GEHEIM-EINS</textarea>"
            b"<div contenteditable='true'><p>GEHEIM-ZWEI <b>fett</b></p><br>GEHEIM-DREI</div>"
            b"<section contenteditable><span>GEHEIM-VIER</span></section>"
            b"<div contenteditable='false'>Bleibt stehen</div>"
            b"<button name='b' value='GEHEIM-FUENF'>Knopf</button><p>Nachher sichtbar</p></body></html>")
    url = "https://mail.example/entwurf"
    site.add(url, _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        entry = _ext_save(ext, url, _list(client)["id"])
        assert _send(ext, entry["id"], html=page).status_code == 200
    [version] = [one for one in _versions(entry["id"]) if one.reason == BROWSER]
    copy = client.get(f"/api/entries/{entry['id']}/versions/{version.id}/html").content
    for secret in (b"GEHEIM-EINS", b"GEHEIM-ZWEI", b"GEHEIM-DREI", b"GEHEIM-VIER", b"GEHEIM-FUENF"):
        assert secret not in copy and secret.decode() not in (version.text or ""), secret
    for kept in (b"Vorher sichtbar", b"Bleibt stehen", b"Knopf", b"Nachher sichtbar"):
        assert kept in copy and kept.decode() in version.text, kept


def test_review_b9_ec4_the_same_key_for_another_entry_makes_that_entrys_version(client, account, site):
    """MARK-32 review B9, EC-4: the key holds per entry; the same key sent for another entry makes a version of that
    entry instead of answering the first entry's."""
    site.add("https://shop.example/a", _html())
    site.add("https://shop.example/b", _html())
    token, _ = _connect(client)
    with _ext(token) as ext:
        first = _ext_save(ext, "https://shop.example/a", _list(client)["id"])
        second = _ext_save(ext, "https://shop.example/b", _list(client)["id"])
        one = _send(ext, first["id"], key="gleich")
        other = _send(ext, second["id"], key="gleich")
    assert one.status_code == other.status_code == 200
    assert one.json()["version"]["id"] != other.json()["version"]["id"]
    assert [version.reason for version in _versions(second["id"])].count(BROWSER) == 1
