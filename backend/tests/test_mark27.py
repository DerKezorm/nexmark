"""MARK-27 Datei als Eintrag: a PDF, a picture or an HTML file as an entry without an address or as one more version,
the type by the content, limits before the body is whole, rights, nothing fetched or watched for it, an own preview
picture, copies, export and import, the backup, the MCP and the guest page. The page itself is ``mark27.test.tsx``."""

from __future__ import annotations

import asyncio
import csv
import io
import zipfile

import pytest
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.main import app
from app.models_entries import Entry
from app.models_watch import WatchEvent
from app.services import archive, backups, check_keep, scheduler, uploads

from .conftest import make_account, new_client
from .test_mark4 import Engine, _html, _image, _list, _save, _versions, make_site
from .test_mark12 import _link, _open
from .test_mark13 import _connect, _ext
from .test_mark15 import _entries, _read, _run
from .test_mark16 import _file, _made, _manifest
from .test_mark17 import _key, _ok, _switch
from .test_mark26 import _share

URL = "/api/entries/upload"


def _pdf(text: str = "Rechnung Nummer 4711 vom Heizungsbauer", title: str = "Rechnung Heizung") -> bytes:
    """A small PDF with one line of text and a title, written by hand."""
    stream = f"BT /F1 18 Tf 72 712 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
         b"/Resources << /Font << /F1 5 0 R >> >> >>"),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Title ({title}) >>".encode(),
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    places = []
    for number, body in enumerate(objects, 1):
        places.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    table = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for place in places:
        out.write(f"{place:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{table}\n%%EOF\n"
              .encode())
    return out.getvalue()


PAGE = ("<!-- saved from url=(0040)https://zeitung.example/artikel -->\n<!DOCTYPE html><html><head>"
        "<title>Der gespeicherte Artikel</title><meta http-equiv='refresh' content='0;url=https://boese.example/'>"
        "<style>body { color: #123456; background: url(https://boese.example/bild.png) }</style>"
        "<script>alert(1)</script><link rel='stylesheet' href='https://boese.example/a.css'></head>"
        "<body onload='steal()'><h1>Hinter der Bezahlschranke</h1>"
        "<p onclick='steal()'>Der ganze Text des Artikels über den Deich am Fluss.</p>"
        "<a href='javascript:steal()'>klick</a> <a href='https://zeitung.example/mehr'>mehr</a>"
        "<img src='https://boese.example/pixel.gif'><iframe src='https://boese.example/'></iframe>"
        "<form action='https://boese.example/post'><input type='submit'></form></body></html>").encode()


def _up(client, name: str, data: bytes, kind: str = "application/octet-stream", **fields):
    return client.post(URL, files={"file": (name, data, kind)}, data=fields)


def _made_entry(client, name: str = "rechnung.pdf", data: bytes | None = None, **fields) -> dict:
    answer = _up(client, name, _pdf() if data is None else data, **fields)
    assert answer.status_code == 201, answer.text
    return answer.json()


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _entry(entry_id: int) -> Entry:
    with SessionLocal() as db:
        found = db.get(Entry, entry_id)
        assert found is not None
        db.expunge(found)
        return found


@pytest.fixture
def site():
    return make_site()


@pytest.fixture
def engine() -> Engine:
    from app.services import browser

    made = Engine()
    browser.ENGINE[0] = made
    return made


# --- Uploading (AC-1, AC-2, AC-3, AC-4, EC-5) ------------------------------------------------------------------------


def test_ac1_ac2_ac3_a_pdf_becomes_an_entry_without_address_named_and_searchable(client, account):
    """MARK-27 AC-1, AC-2, AC-3: a PDF into a list: an entry without an address, the PDF its first version ("Hoch-
    geladen"), named after the PDF's title, with note and tags; its text is found by the search; "Öffnen" and
    "Herunterladen" give the file with its own name."""
    lst = _list(client)
    entry = _made_entry(client, list_id=str(lst["id"]), note="Für die Steuer", tags='["Haus", "Steuer"]')
    assert entry["url"] == "" and entry["host"] == "rechnung.pdf" and entry["title"] == "Rechnung Heizung"
    assert entry["note"] == "Für die Steuer" and sorted(entry["tags"]) == ["Haus", "Steuer"]
    assert entry["list"]["id"] == lst["id"] and entry["watchers"] == []
    [version] = _versions(entry["id"])
    assert (version.reason, version.kind, version.upload_name, version.file_type) == (
        "upload", "pdf", "rechnung.pdf", "application/pdf")
    assert "4711" in version.text
    assert entry["file"] == {"kind": "pdf", "name": "rechnung.pdf", "version": version.id,
                             "open": f"/api/entries/{entry['id']}/versions/{version.id}/file"}
    opened = client.get(entry["file"]["open"])
    assert opened.status_code == 200 and opened.content == _pdf()
    assert opened.headers["content-type"] == "application/pdf" and "inline" in opened.headers["content-disposition"]
    down = client.get(entry["file"]["open"] + "?download=1")
    assert "attachment" in down.headers["content-disposition"] and "rechnung.pdf" in down.headers["content-disposition"]
    found = client.get("/api/search", params={"q": "4711"}).json()
    assert [hit["entry"]["id"] for hit in found["items"]] == [entry["id"]]
    reading = client.get(f"/api/entries/{entry['id']}/versions/{version.id}/reader").json()
    assert "4711" in " ".join(block["x"] for block in reading["blocks"])


def test_ac2_without_a_title_the_file_name_names_the_entry_and_a_picture_is_its_preview(client, account):
    """MARK-27 AC-2, AC-1: a picture without a title is named after the file without its ending, its preview is the
    picture; into the inbox without a list."""
    entry = _made_entry(client, "Bildschirmfoto 2026-12-13.png", _image())
    assert entry["title"] == "Bildschirmfoto 2026-12-13" and entry["list"]["inbox"] is True
    assert entry["preview"] and entry["preview_own"] is False
    assert entry["file"]["kind"] == "image"
    assert client.get(entry["preview"].split("?")[0]).status_code == 200
    titled = _made_entry(client, "x.png", _image("GIF"), title="Mein Bild")
    assert titled["title"] == "Mein Bild"


def test_ac4_ec5_an_html_file_is_cleaned_and_shown_only_in_the_sandbox(client, account):
    """MARK-27 AC-4, EC-5, AC-2: an HTML file is named after its <title>; script, on… attributes, javascript:, the
    form's target, <meta refresh>, frames and everything from outside are gone; its own styles stay; it comes only in
    the sandbox; its text is searchable and readable."""
    entry = _made_entry(client, "artikel.html", PAGE)
    assert entry["title"] == "Der gespeicherte Artikel" and entry["file"]["kind"] == "html"
    [version] = _versions(entry["id"])
    assert version.kind == "page" and version.html_bytes and not version.file_name
    assert entry["file"]["open"] == f"/api/entries/{entry['id']}/versions/{version.id}/html"
    shown = client.get(entry["file"]["open"])
    assert "sandbox" in shown.headers["content-security-policy"]
    page = shown.text.lower()
    for bad in ("<script", "alert(1)", "onload", "onclick", "javascript:", "boese.example", "<iframe", "refresh",
                "steal"):
        assert bad not in page, bad
    assert "#123456" in page and "https://zeitung.example/mehr" in page and "hinter der bezahlschranke" in page
    assert "Deich am Fluss" in version.text
    down = client.get(entry["file"]["open"] + "?download=1")
    assert "artikel.html" in down.headers["content-disposition"]


# --- The type by the content (EC-1, EC-7) ----------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "data"), [
    ("programm.pdf", b"MZ\x90\x00\x03\x00\x00\x00 this program cannot be run in DOS mode"),
    ("logo.svg", b"<?xml version='1.0'?>\n<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
    ("logo.html", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    ("liste.html", b"Nur ein Text ohne HTML."),
    ("tabelle.pdf", b"PK\x03\x04 a zip"),
    ("bild.png", b"BM\x00\x00 a bitmap"),
])
def test_ec1_the_content_decides_never_the_ending(client, account, name, data):
    """MARK-27 EC-1: a program with ``.pdf``, an SVG, text and other kinds are refused by their content."""
    answer = _up(client, name, data, "application/pdf")
    assert answer.status_code == 415 and _code(answer) == "file_kind"
    assert _entries(account.id) == []


def test_ec1_a_picture_named_html_is_taken_as_a_picture(client, account):
    """MARK-27 EC-1 (B469): the ending never decides; a PNG called ``.html`` is a picture, not HTML."""
    entry = _made_entry(client, "seite.html", _image())
    assert entry["file"]["kind"] == "image"


def test_ec7_a_broken_pdf_or_picture_becomes_an_entry_without_text_or_preview(client, account):
    """MARK-27 EC-7: a broken PDF keeps its file without text, a broken picture without a preview."""
    pdf = _made_entry(client, "kaputt.pdf", b"%PDF-1.7\nnothing here that pypdf can read")
    [version] = _versions(pdf["id"])
    assert version.text == "" and version.file_bytes and pdf["title"] == "kaputt"
    png = _made_entry(client, "kaputt.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50)
    assert png["preview"] is None and png["file"]["kind"] == "image"


# --- Limits, room, rights, a stop (EC-2, EC-3, EC-4, EC-8) -----------------------------------------------------------


def test_ec2_a_file_over_25_mb_and_a_preview_over_5_mb_are_refused(client, account):
    """MARK-27 EC-2: one byte over the limit: 413 with the limit in MB; nothing is made."""
    big = b"%PDF-1.4\n" + b"0" * uploads.FILE_MOST
    answer = _up(client, "gross.pdf", big)
    assert answer.status_code == 413 and answer.json()["detail"]["most"] == 25
    entry = _made_entry(client)
    picture = b"\x89PNG\r\n\x1a\n" + b"0" * uploads.PREVIEW_MOST
    answer = client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("p.png", picture, "image/png")})
    assert answer.status_code == 413 and answer.json()["detail"]["most"] == 5
    assert len(_entries(account.id)) == 1


def _asgi(client, path: str, messages) -> tuple[int, int]:
    """A POST straight into the app whose body comes as the messages give it (no length): the status and how many
    messages the app asked for."""
    boundary = "grenze"
    headers = [(b"content-type", f"multipart/form-data; boundary={boundary}".encode()), (b"host", b"testserver"),
               (b"x-nexmark-client", b"tab-tests000"),
               (b"cookie", "; ".join(f"{key}={value}" for key, value in client.cookies.items()).encode())]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "headers": headers,
             "client": ("127.0.0.1", 5000), "server": ("testserver", 80), "root_path": ""}
    pulled = [0]
    sent: list[dict] = []

    async def receive():
        pulled[0] += 1
        return next(messages, {"type": "http.disconnect"})

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return next(message["status"] for message in sent if message["type"] == "http.response.start"), pulled[0]


HEAD = (b"--grenze\r\nContent-Disposition: form-data; name=\"file\"; filename=\"r.pdf\"\r\n"
        b"Content-Type: application/pdf\r\n\r\n")


def test_ec2_the_body_is_cut_off_before_it_is_whole(client, account):
    """MARK-27 EC-2: without a length the server stops reading at the limit; it never asks for the rest."""
    total = 60

    def messages():
        yield {"type": "http.request", "body": HEAD + b"%PDF-1.4\n", "more_body": True}
        for _ in range(total):
            yield {"type": "http.request", "body": b"0" * (1024 * 1024), "more_body": True}
        yield {"type": "http.request", "body": b"\r\n--grenze--\r\n", "more_body": False}

    status, pulled = _asgi(client, URL, messages())
    assert status == 413
    assert pulled < 30
    assert _entries(account.id) == []


def test_ec3_a_full_data_folder_makes_nothing(client, account, monkeypatch):
    """MARK-27 EC-3: no room: 507 "no_room", no entry, no folder."""
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: True)
    answer = _up(client, "rechnung.pdf", _pdf())
    assert answer.status_code == 507 and _code(answer) == "no_room"
    assert _entries(account.id) == []
    assert not any(archive.root().iterdir()) if archive.root().is_dir() else True


def test_ec4_readers_guests_and_the_extension_may_not_upload(client, account):
    """MARK-27 EC-4: "Lesen", a guest without a session and the extension's key get no upload."""
    lst = _list(client)
    entry = _made_entry(client, list_id=str(lst["id"]))
    reader = make_account("ben")
    _share(client, lst["id"], reader.id, "read")
    with new_client(reader) as ben:
        assert _up(ben, "a.pdf", _pdf(), list_id=str(lst["id"])).status_code == 403
        assert ben.post(f"/api/entries/{entry['id']}/versions/upload",
                        files={"file": ("a.pdf", _pdf())}).status_code == 403
        assert ben.put(f"/api/entries/{entry['id']}/preview", files={"file": ("a.png", _image())}).status_code == 403
        assert ben.delete(f"/api/entries/{entry['id']}/preview").status_code == 403
        assert ben.get(entry["file"]["open"]).status_code == 200
    with new_client() as nobody:
        assert _up(nobody, "a.pdf", _pdf()).status_code == 401
    token, _info = _connect(client)
    with _ext(token) as extension:
        answer = _up(extension, "a.pdf", _pdf())
        assert answer.status_code == 403 and _code(answer) == "extension_scope"
    assert len(_entries(account.id)) == 1


def test_ec8_an_upload_that_stops_halfway_leaves_nothing(client, account):
    """MARK-27 EC-8: the connection goes in the middle of the file: no entry, no file."""
    entry = _made_entry(client)
    messages = iter([{"type": "http.request", "body": HEAD + _pdf()[:200], "more_body": True},
                     {"type": "http.disconnect"}])
    status, _pulled = _asgi(client, URL, messages)
    assert status == 400
    assert len(_entries(account.id)) == 1
    messages = iter([{"type": "http.request", "body": HEAD + _pdf()[:200], "more_body": True},
                     {"type": "http.disconnect"}])
    status, _pulled = _asgi(client, f"/api/entries/{entry['id']}/versions/upload", messages)
    assert status == 400
    assert len(_versions(entry["id"])) == 1
    assert sorted(path.name for path in archive.entry_dir(entry["id"]).iterdir()) == [_versions(entry["id"])[0].folder]


# --- A version of an entry, nothing fetched for a file (AC-5, AC-7) --------------------------------------------------


def test_ac5_a_file_as_the_newest_version_wakes_no_watcher(client, account, site, engine):
    """MARK-27 AC-5: "Datei als Fassung hinzufügen" makes the newest version with "Hochgeladen"; the watchers of the
    entry do not look at it and say nothing."""
    site.add("https://zeitung.example/artikel", _html())
    entry = _save(client, "https://zeitung.example/artikel", _list(client)["id"],
                  watchers=[{"kind": "any", "every": "1d"}])
    scheduler.run_pending()
    answer = client.post(f"/api/entries/{entry['id']}/versions/upload",
                         files={"file": ("artikel.html", PAGE, "text/html")})
    assert answer.status_code == 200, answer.text
    first, newest = _versions(entry["id"])
    assert newest.reason == "upload" and newest.upload_name == "artikel.html" and first.reason == "first"
    shown = client.get(f"/api/entries/{entry['id']}/versions").json()["versions"]
    assert shown[0]["reason"] == "upload"
    with SessionLocal() as db:
        assert db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry["id"])).all() == []
    detail = answer.json()
    assert detail["url"] == "https://zeitung.example/artikel" and detail["file"] is None
    assert detail["last_change"] == ""


def test_ac5_the_watchers_judge_the_fetched_version_never_the_uploaded_one(client, account, site, engine):
    """MARK-27 AC-5: after a PDF uploaded as a version, "Wort erscheint" can still be added to the web page, and the
    next change compares the page with the page before, never with the uploaded file."""
    url = "https://zeitung.example/artikel"
    site.add(url, _html(body="Der erste Stand des Artikels über das Ferienhaus am See. " * 20))
    entry = _save(client, url, _list(client)["id"], watchers=[{"kind": "any", "every": "1d"}])
    scheduler.run_pending()
    answer = client.post(f"/api/entries/{entry['id']}/versions/upload",
                         files={"file": ("scan.pdf", _pdf(), "application/pdf")})
    assert answer.status_code == 200, answer.text
    added = client.post(f"/api/entries/{entry['id']}/watchers",
                        json={"kind": "word_appears", "words": ["buchbar"], "every": "1d"})
    assert added.status_code in (200, 201), added.text
    site.add(url, _html(body="Ein ganz neuer Stand mit anderen Sätzen, jetzt buchbar für den Sommer. " * 20))
    clock.shift(__import__("datetime").timedelta(days=2))
    for _ in range(10):
        if not scheduler.run_pending():
            break
    with SessionLocal() as db:
        found = db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry["id"])).all()
        befores = [db.get(archive.Version, event.version_before) for event in found if event.version_before]
        reasons = sorted({version.reason for version in befores})
    assert found and reasons == ["first"]


def test_ac5_mark4_ac12_a_file_version_leaves_a_home_bookmark_one(client, account, site, engine):
    """MARK-27 AC-5 with MARK-4 AC-12: a file uploaded to a home-network bookmark keeps it "Heimnetz, wird nicht
    abgerufen": "Jetzt archivieren" still says no and the beat fetches nothing."""
    entry = _save(client, "http://192.168.1.1/", _list(client)["id"])
    scheduler.run_pending()
    answer = client.post(f"/api/entries/{entry['id']}/versions/upload",
                         files={"file": ("handbuch.pdf", _pdf(), "application/pdf")})
    assert answer.status_code == 200, answer.text
    assert client.get(f"/api/entries/{entry['id']}").json()["archive_state"] == "local"
    assert client.post(f"/api/entries/{entry['id']}/archive").status_code == 409
    clock.shift(__import__("datetime").timedelta(days=3))
    assert scheduler.run_pending() == [] and site.hits == [] and engine.visits == []


def test_ac7_nothing_is_fetched_watched_or_checked_for_an_entry_without_address(client, account, site, engine):
    """MARK-27 AC-7: the beat leaves an entry without an address out: no fetch, no watcher, no check whether it is
    there; a watcher cannot be added ("no_address"), "Jetzt archivieren" neither."""
    entry = _made_entry(client)
    added = client.post(f"/api/entries/{entry['id']}/watchers", json={"kind": "any", "every": "1d"})
    assert added.status_code == 409 and _code(added) == "no_address"
    now = client.post(f"/api/entries/{entry['id']}/archive")
    assert now.status_code == 409 and _code(now) == "no_address"
    changed = client.patch(f"/api/entries/{entry['id']}", json={"watchers": [{"kind": "any", "every": "1d"}]})
    assert changed.status_code == 200 and changed.json()["watchers"] == []
    with SessionLocal() as db:
        row = db.get(Entry, entry["id"])
        row.archive_due_at = clock.now()
        db.commit()
    clock.shift(__import__("datetime").timedelta(days=3))
    with SessionLocal() as db:
        row = db.get(Entry, entry["id"])
        for duty in scheduler.DUTIES:
            assert entry["id"] not in [found for found, _at in duty.due(db, clock.now())], duty.name
            assert duty.wants(db, row, clock.now()) is None, duty.name
        db.rollback()
    scheduler.run_pending()
    assert site.hits == [] and engine.visits == []
    assert len(_versions(entry["id"])) == 1
    bulk = client.post("/api/entries/bulk", json={"ids": [entry["id"]], "action": "archive"})
    assert bulk.status_code == 200 and bulk.json()["skipped"]["no_address"] == [entry["id"]]


def test_ec9_the_first_version_the_file_always_stays(client, account):
    """MARK-27 EC-9: with "die letzten 10" the uploaded first version stays when more versions come."""
    lst = _list(client)
    assert client.put(f"/api/lists/{lst['id']}/keep", json={"keep_default": "10", "confirm": True}).status_code == 200
    entry = _made_entry(client, "erste.pdf", list_id=str(lst["id"]))
    for number in range(11):
        answer = client.post(f"/api/entries/{entry['id']}/versions/upload",
                             files={"file": (f"neu{number}.pdf", _pdf(f"Fassung {number}"))})
        assert answer.status_code == 200
    found = _versions(entry["id"])
    assert len(found) == 10 and found[0].upload_name == "erste.pdf" and found[-1].upload_name == "neu10.pdf"
    assert answer.json()["host"] == "neu10.pdf" and answer.json()["file"]["name"] == "neu10.pdf"


# --- The own preview (AC-6) -----------------------------------------------------------------------------------------


def test_ac6_an_own_preview_stays_against_the_fetch_and_the_page_picture_comes_back(client, account, site, engine):
    """MARK-27 AC-6: an own picture is the preview everywhere; "Jetzt archivieren" does not replace it; "Bild der
    Seite nehmen" brings the page's picture back."""
    lst = _list(client)
    site.add("https://zeitung.example/artikel", _html())
    site.add("https://zeitung.example/bild.png", _image(), kind="image/png")
    entry = _save(client, "https://zeitung.example/artikel", lst["id"])
    scheduler.run_pending()
    folder = archive.entry_dir(entry["id"])
    page_picture = (folder / archive.PREVIEW).read_bytes()
    own = _image("PNG", (300, 200))
    answer = client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("eigen.png", own, "image/png")})
    assert answer.status_code == 200, answer.text
    assert answer.json()["preview_own"] is True and answer.json()["preview"]
    own_small = (folder / archive.PREVIEW).read_bytes()
    assert own_small != page_picture
    clock.shift(__import__("datetime").timedelta(minutes=5))
    assert client.post(f"/api/entries/{entry['id']}/archive").status_code == 200
    scheduler.run_pending()
    assert len(_versions(entry["id"])) == 2
    assert (folder / archive.PREVIEW).read_bytes() == own_small
    token = _link(client, lst["id"])
    guest_entry = _open(token).json()["entries"][0]
    assert guest_entry["preview"]
    back = client.delete(f"/api/entries/{entry['id']}/preview")
    assert back.status_code == 200 and back.json()["preview_own"] is False
    assert (folder / archive.PREVIEW).read_bytes() == page_picture
    refused = client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("x.pdf", _pdf(), "image/png")})
    assert refused.status_code == 415 and _code(refused) == "preview_kind"


def test_ac6_without_a_kept_page_picture_the_newest_screenshot_becomes_the_preview(client, account, site, engine):
    """MARK-27 AC-6: an entry whose page had no picture takes the top of its newest screenshot back."""
    site.add("https://zeitung.example/ohne", _html().replace(b"og:image", b"og:nothing"))
    entry = _save(client, "https://zeitung.example/ohne", _list(client)["id"])
    scheduler.run_pending()
    (archive.entry_dir(entry["id"]) / archive.PREVIEW).unlink()
    with SessionLocal() as db:
        db.get(Entry, entry["id"]).preview_at = None
        db.commit()
    client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("eigen.png", _image(), "image/png")})
    back = client.delete(f"/api/entries/{entry['id']}/preview").json()
    assert back["preview"] and back["preview_own"] is False


# --- Copies, export, import, backup (EC-6, AC-9, AC-10) --------------------------------------------------------------


def test_ec6_a_copy_takes_every_version_the_files_and_the_preview_and_has_no_doubles(client, account):
    """MARK-27 EC-6: copied, an entry without an address takes all its versions and its own preview; twice into the
    same list is fine (no doubles by address); moved, everything goes along."""
    first = _list(client, "Haus")
    second = _list(client, "Steuer")
    entry = _made_entry(client, list_id=str(first["id"]))
    client.post(f"/api/entries/{entry['id']}/versions/upload", files={"file": ("zweite.pdf", _pdf("Zwei"))})
    client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("e.png", _image(), "image/png")})
    copies = [client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": second["id"]}) for _ in range(2)]
    assert [answer.status_code for answer in copies] == [201, 201]
    made = copies[0].json()
    found = _versions(made["id"])
    assert [version.upload_name for version in found] == ["rechnung.pdf", "zweite.pdf"]
    assert all((archive.version_dir(version) / version.file_name).is_file() for version in found)
    detail = client.get(f"/api/entries/{made['id']}").json()
    assert detail["preview_own"] is True and detail["file"]["name"] == "zweite.pdf" and detail["host"] == "zweite.pdf"
    assert detail["also_in"] == []
    moved = client.post(f"/api/entries/{entry['id']}/move", json={"list_id": second["id"]})
    assert moved.status_code == 200, moved.text
    assert len(_versions(entry["id"])) == 2


def test_ac9_export_and_import_bring_files_back(client, account):
    """MARK-27 AC-9: the ZIP has the entry without an address with its files (with the copies) and its own preview,
    the CSV an empty address, the bookmark file leaves it out and says how many; the import brings everything back."""
    entry = _made_entry(client, note="Steuer 2026")
    client.post(f"/api/entries/{entry['id']}/versions/upload", files={"file": ("seite.html", PAGE, "text/html")})
    client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("e.png", _image(), "image/png")})
    html = _made(client, format="html")
    assert html["left_out"] == 1 and html["entries"] == 0 and "rechnung" not in _file(client, html).decode()
    table = list(csv.reader(io.StringIO(_file(client, _made(client, format="csv")).decode("utf-8-sig"))))
    assert table[1][1] == "Rechnung Heizung" and table[1][2] == ""
    data = _file(client, _made(client, format="zip", copies=True))
    manifest, names, handle = _manifest(data)
    [shown] = manifest["entries"]
    assert shown["url"] == "" and shown["preview_own"] is True and shown["preview"] in names
    assert [version["upload_name"] for version in shown["versions"]] == ["rechnung.pdf", "seite.html"]
    assert handle.read(shown["versions"][0]["file"]) == _pdf()
    other = make_account("ben")
    with new_client(other) as ben:
        job = _read(ben, "nexmark", data, "nexmark.zip")
        assert job["summary"]["links"] == 1
        done = _run(ben, job, watchers="none")
        assert done["state"] == "done", done
        [made] = _entries(other.id)
        assert made.url == "" and made.url_key == "" and made.host == "seite.html" and made.preview_own
        assert made.archive_due_at is None and made.note == "Steuer 2026"
        found = _versions(made.id)
        assert [(version.reason, version.upload_name) for version in found] == [
            ("upload", "rechnung.pdf"), ("upload", "seite.html")]
        assert (archive.version_dir(found[0]) / found[0].file_name).read_bytes() == _pdf()
        assert "<script" not in (archive.version_dir(found[1]) / archive.HTML_FILE).read_text()
        again = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"), watchers="none", skip_known=True)
        assert again["state"] == "done" and len(_entries(other.id)) == 2


def test_ac10_the_backup_holds_uploaded_files_and_own_previews(client, account):
    """MARK-27 AC-10: the backup's page archive has the uploaded file and the own preview."""
    entry = _made_entry(client)
    client.put(f"/api/entries/{entry['id']}/preview", files={"file": ("e.png", _image(), "image/png")})
    [version] = _versions(entry["id"])
    made = backups.create(kind=backups.MANUAL)
    with zipfile.ZipFile(backups.folder() / made.name) as handle:
        names = set(handle.namelist())
        assert handle.read(f"archive/{entry['id']}/{version.folder}/{version.file_name}") == _pdf()
    assert f"archive/{entry['id']}/preview.jpg" in names


# --- MCP and guests (AC-11) -----------------------------------------------------------------------------------------


def test_ac11_mcp_and_guests_see_title_kind_and_note_but_no_file(client, account):
    """MARK-27 AC-11: read_entry and the guest page show the entry with title, kind of file and note; the guest gets
    no file."""
    lst = _list(client)
    entry = _made_entry(client, list_id=str(lst["id"]), note="Für die Steuer")
    _switch(client)
    secret = _key(client, right="read")["secret"]
    read = _ok(secret, "read_entry", entry_id=entry["id"])
    assert read["title"] == "Rechnung Heizung" and read["note"] == "Für die Steuer" and read["url"] is None
    assert read["file"] == {"kind": "pdf", "name": "rechnung.pdf"}
    token = _link(client, lst["id"], options={"show_notes": True})
    [shown] = _open(token).json()["entries"]
    assert shown["file"] == "pdf" and shown["url"] == "" and shown["host"] == "rechnung.pdf"
    assert shown["note"] == "Für die Steuer"
    with new_client() as guest:
        assert guest.get(entry["file"]["open"]).status_code == 401


def test_row_extra_marks_only_entries_without_address(client, account, site, engine):
    """MARK-27 AC-8: a saved link has no ``file``; the list shows the file's kind and name for the upload."""
    lst = _list(client)
    site.add("https://zeitung.example/artikel", _html())
    _save(client, "https://zeitung.example/artikel", lst["id"])
    _made_entry(client, "foto.jpg", _image("JPEG"), list_id=str(lst["id"]))
    rows = client.get("/api/entries", params={"list_id": lst["id"]}).json()["items"]
    by_host = {row["host"]: row["file"] for row in rows}
    assert by_host["zeitung.example"] is None and by_host["foto.jpg"]["kind"] == "image"
    with SessionLocal() as db:
        assert all(row.url_key != "" or row.url == "" for row in db.scalars(select(Entry)))
