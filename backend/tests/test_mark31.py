"""MARK-31 Eintrag öffentlich teilen: the link for guests of one entry (the module teilen's, kind ``entry``), its page
``/api/g/<token>`` as the entry alone, with the note and the highlights only with "Notiz zeigen" and the newest version
only with "Archivkopie zeigen". The page itself is ``mark31.test.tsx``."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Account, utcnow
from app.models_lists import EntryGuestLink
from app.services import archive, browser, entry_guest, scheduler, settings_service
from app.vendor.nexteilen import guest as module_guest

from .conftest import PASSWORD, make_account, new_client
from .test_mark4 import _html, _list, _save, _versions, make_site
from .test_mark12 import _code, _guest, _link, _open, _shape
from .test_mark26 import ReadEngine, _marked
from .test_mark27 import _made_entry


def _entry_link(client, entry_id: int, **body) -> str:
    answer = client.put(f"/api/sharing/entry/{entry_id}/guest-link", json={"expires_on": None, **body})
    assert answer.status_code == 200, answer.text
    return urlsplit(answer.json()["guest"]["link"]["url"]).path.removeprefix("/g/")


def _options(client, entry_id: int, **options) -> None:
    answer = client.put(f"/api/sharing/entry/{entry_id}/guest-link", json={"expires_on": None, "options": options})
    assert answer.status_code == 200, answer.text


def _saved(client, site, url: str = "https://ferienhaus.example.com/", list_id: int | None = None) -> dict:
    site.add(url, _html())
    entry = _save(client, url, list_id if list_id is not None else _list(client)["id"])
    scheduler.run_pending()
    return entry


@pytest.fixture
def site():
    return make_site()


@pytest.fixture
def engine() -> ReadEngine:
    made = ReadEngine()
    browser.ENGINE[0] = made
    return made


@pytest.fixture(autouse=True)
def _fresh_attempts():
    module_guest.forget_attempts()
    yield
    module_guest.forget_attempts()


def test_ac1_ac2_the_owner_makes_a_link_and_the_guest_sees_the_entry_alone(client, account, site, engine):
    """MARK-31 AC-1, AC-2: a link of its own for this entry; the guest sees title, site, price only from a price watcher,
    dead or not, the address to open, nothing of the list, its owner or another entry; off from the start: no note, no
    archive."""
    lst = _list(client, "Geheime Liste")
    entry = _saved(client, site, list_id=lst["id"])
    _saved(client, site, "https://anderes.example.com/", lst["id"])
    with SessionLocal() as db:
        _shape(db, entry["id"], note="Nur für mich", price=12.5, price_text="12,50 €", dead=True)
        db.commit()
    token = _entry_link(client, entry["id"])
    answer = _open(token)
    assert answer.status_code == 200, answer.text
    shown = answer.json()
    assert shown["state"] == "open" and shown["kind"] == "entry"
    assert shown["entry"]["url"] == "https://ferienhaus.example.com/"
    assert shown["entry"]["host"] == "ferienhaus.example.com"
    assert shown["entry"]["dead"] is True
    assert shown["entry"]["price"] is None, "no price watcher, no price"
    words = answer.text
    for hidden in ("Geheime Liste", "anderes.example.com", "Nur für mich", "Anna", account.name):
        assert hidden not in words
    assert "note" not in shown["entry"] and "highlights" not in shown["entry"]
    assert "archive" not in shown and shown["show_archive"] is False and shown["show_notes"] is False
    # The link of the entry is no link of its list.
    assert _open(token).json().get("list") is None


def test_ac3_note_and_highlights_only_with_show_notes(client, account, site, engine):
    """MARK-31 AC-3: "Notiz zeigen" shows the note and the highlights with their notes, without names; off, neither."""
    entry = _saved(client, site)
    version = _versions(entry["id"])[-1]
    _marked(client, entry["id"], version.id, "eigenen Steg", color="green", note="Schön")
    with SessionLocal() as db:
        _shape(db, entry["id"], note="Mit Boot")
        db.commit()
    token = _entry_link(client, entry["id"])
    assert "highlights" not in _open(token).json()["entry"]
    _options(client, entry["id"], show_notes=True)
    shown = _open(token).json()
    assert shown["entry"]["note"] == "Mit Boot"
    assert shown["entry"]["highlights"] == [{"text": "eigenen Steg", "color": "green", "note": "Schön"}]
    assert account.name not in _open(token).text


def test_ac4_ec4_ec5_the_archive_copy_only_with_its_tick_and_only_of_this_entry(client, account, site, engine):
    """MARK-31 AC-4, EC-4, EC-5: with "Archivkopie zeigen" the newest version's date, screenshot, HTML copy in the
    sandbox and "Lesen" without marking; without the tick all of it 404; nothing of another entry."""
    entry = _saved(client, site)
    other = _saved(client, site, "https://anderes.example.com/")
    version = _versions(entry["id"])[-1]
    _marked(client, entry["id"], version.id, "eigenen Steg", note="Schön")
    token = _entry_link(client, entry["id"])
    guest = _guest()
    for way in ("shot", "copy", "read"):
        assert guest.get(f"/api/g/{token}/{way}").status_code == 404, way
    _options(client, entry["id"], show_archive=True)
    shown = _open(token).json()
    part = shown["archive"]
    assert part["at"] == version.created_at.isoformat()
    assert part["shot"] == f"/api/g/{token}/shot" and part["copy"] == f"/api/g/{token}/copy"
    assert part["file"] is None and part["read"] is True
    picture = guest.get(part["shot"])
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"
    copy = guest.get(part["copy"])
    assert copy.status_code == 200
    policy = copy.headers["content-security-policy"]
    assert policy.startswith("sandbox;") and "default-src 'none'" in policy and "script-src" not in policy
    assert copy.headers["referrer-policy"] == "no-referrer"
    read = guest.get(f"/api/g/{token}/read").json()
    assert read["may_mark"] is False and read["blocks"]
    assert read["highlights"] == [], "the highlights belong to the note"
    _options(client, entry["id"], show_archive=True, show_notes=True)
    assert [mark["note"] for mark in guest.get(f"/api/g/{token}/read").json()["highlights"]] == ["Schön"]
    # Numbers of another entry lead nowhere (EC-4).
    for path in (f"entries/{other['id']}/preview", f"versions/{_versions(other['id'])[-1].id}/shot",
                 f"shot?entry={other['id']}"):
        found = guest.get(f"/api/g/{token}/{path}")
        assert found.status_code in (404, 405) or found.content == picture.content, path


def test_ec6_no_version_yet_and_a_file_without_an_address(client, account):
    """MARK-31 EC-6: no version: "archive" null, no error; an entry without an address: no "url", the file instead."""
    entry = _save(client, "https://leer.example.com/", _list(client)["id"])
    token = _entry_link(client, entry["id"], options={"show_archive": True})
    shown = _open(token).json()
    assert shown["archive"] is None
    made = _made_entry(client)
    token = _entry_link(client, made["id"], options={"show_archive": True})
    shown = _open(token).json()
    assert shown["entry"]["url"] in ("", None)
    assert shown["archive"]["file"] == f"/api/g/{token}/file" and shown["archive"]["copy"] is None
    pdf = _guest().get(shown["archive"]["file"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert pdf.headers["referrer-policy"] == "no-referrer"


def test_ac5_ac6_password_last_day_revoke_and_a_new_address(client, account):
    """MARK-31 AC-5, AC-6: the password asks with the title only and opens with it; revoked or renewed, the old address
    is gone like a list's."""
    entry = _save(client, "https://passwort.example.com/", _list(client)["id"])
    token = _entry_link(client, entry["id"], password="geheim eins")
    asked = _open(token).json()
    assert asked["state"] == "password" and asked["kind"] == "entry"
    assert set(asked["entry"]) == {"title"}
    guest = _guest()
    assert guest.post(f"/api/g/{token}/password", json={"password": "falsch"}).status_code == 401
    assert guest.post(f"/api/g/{token}/password", json={"password": "geheim eins"}).status_code == 200
    assert _open(token, guest).json()["state"] == "open"
    renewed = client.post(f"/api/sharing/entry/{entry['id']}/guest-link/renew")
    assert renewed.status_code == 200, renewed.text
    assert _code(_open(token)) == "guest_link_gone"
    fresh = urlsplit(renewed.json()["guest"]["link"]["url"]).path.removeprefix("/g/")
    assert client.delete(f"/api/sharing/entry/{entry['id']}/guest-link").status_code in (200, 204)
    assert _code(_open(fresh)) == "guest_link_gone"
    # The last day (AC-5): run out, the link no longer holds.
    tomorrow = (utcnow() + timedelta(days=1)).date().isoformat()
    last = _entry_link(client, entry["id"], expires_on=tomorrow)
    assert _open(last).status_code == 200
    with SessionLocal() as db:
        db.scalars(select(EntryGuestLink)).one().expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert _code(_open(last)) == "guest_link_gone"
    assert client.get(f"/api/entries/{entry['id']}").json()["guest"] is False


def test_ac7_ac8_the_globe_the_count_and_the_operators_switch(client, operator):
    """MARK-31 AC-7, AC-8: whoever sees the entry sees ``guest`` while its link holds; Server › General counts lists
    and entries; links off, the entry's link is off too and the globe goes."""
    clara = make_account("clara")
    lst = _list(client)
    client.put(f"/api/sharing/list/{lst['id']}/people/{clara.id}", json={"level": "read"})
    entry = _save(client, "https://globus.example.com/", lst["id"])
    assert client.get(f"/api/entries/{entry['id']}").json()["guest"] is False
    token = _entry_link(client, entry["id"])
    assert client.get(f"/api/entries/{entry['id']}").json()["guest"] is True
    with new_client(clara) as reader:
        assert reader.get(f"/api/entries/{entry['id']}").json()["guest"] is True
    held = client.get("/api/settings").json()["guest_held"]
    assert held == {"lists": 0, "entries": 1}
    _link(client, lst["id"])
    assert client.get("/api/settings").json()["guest_held"] == {"lists": 1, "entries": 1}
    with SessionLocal() as db:
        settings_service.save(db, {"guest_links": False})
    assert _open(token).status_code == 404
    assert client.get(f"/api/entries/{entry['id']}").json()["guest"] is False
    with SessionLocal() as db:
        settings_service.save(db, {"guest_links": True})
    assert _open(token).status_code == 200


def test_ec1_only_the_owner_of_the_list_handles_the_link(client, account):
    """MARK-31 EC-1: "Bearbeiten" and "Lesen" get 403, a stranger 404, a guest 401; nobody shares an entry with
    accounts."""
    olga, ben, eve = make_account("olga"), make_account("ben"), make_account("eve")
    lst = _list(client)
    client.put(f"/api/sharing/list/{lst['id']}/people/{olga.id}", json={"level": "edit"})
    client.put(f"/api/sharing/list/{lst['id']}/people/{ben.id}", json={"level": "read"})
    entry = _save(client, "https://rechte.example.com/", lst["id"])
    base = f"/api/sharing/entry/{entry['id']}"
    for person in (olga, ben):
        with new_client(person) as other:
            assert other.put(f"{base}/guest-link", json={"expires_on": None}).status_code == 403
            assert other.delete(f"{base}/guest-link").status_code == 403
            assert other.post(f"{base}/guest-link/renew").status_code == 403
    with new_client(eve) as stranger:
        assert stranger.put(f"{base}/guest-link", json={"expires_on": None}).status_code == 404
    assert _guest().put(f"{base}/guest-link", json={"expires_on": None}).status_code == 401
    shared = client.put(f"{base}/people/{olga.id}", json={"level": "read"})
    assert shared.status_code in (403, 409, 422), shared.text
    assert client.get(base).json()["guest"]["offered"] is True


def test_ec2_trash_and_a_blocked_owner_rest_the_link_and_it_comes_back(client, account):
    """MARK-31 EC-2: the entry or its list in the trash, the owner blocked: gone; back again: it holds again."""
    olga = make_account("olga")
    with new_client(olga) as owner:
        lst = _list(owner)
        entry = _save(owner, "https://papierkorb.example.com/", lst["id"])
        token = _entry_link(owner, entry["id"])
        assert owner.delete(f"/api/entries/{entry['id']}").status_code in (200, 204)
        assert _code(_open(token)) == "guest_link_gone"
        assert owner.post(f"/api/entries/{entry['id']}/restore").status_code == 200
        assert _open(token).status_code == 200
        assert owner.delete(f"/api/lists/{lst['id']}").status_code in (200, 204)
        assert _code(_open(token)) == "guest_link_gone"
        assert owner.post(f"/api/lists/trash/{lst['id']}/restore").status_code in (200, 204)
        assert _open(token).status_code == 200
    with SessionLocal() as db:
        db.get(Account, olga.id).blocked_at = utcnow()
        db.commit()
    assert _code(_open(token)) == "guest_link_gone"
    with SessionLocal() as db:
        db.get(Account, olga.id).blocked_at = None
        db.commit()
    assert _open(token).status_code == 200
    done = client.request("DELETE", f"/api/accounts/{olga.id}", json={"current_password": PASSWORD})
    assert done.status_code == 204, done.text
    assert _code(_open(token)) == "guest_link_gone"


def test_ec3_another_own_list_keeps_the_link_another_owner_ends_it(client, account):
    """MARK-31 EC-3: moved into another own list it holds; moved into a list of another account it ends for good,
    also when it comes back."""
    clara = make_account("clara")
    first, second = _list(client, "Erste"), _list(client, "Zweite")
    entry = _save(client, "https://umzug.example.com/", first["id"])
    token = _entry_link(client, entry["id"])
    assert client.post(f"/api/entries/{entry['id']}/move", json={"list_id": second["id"]}).status_code == 200
    assert _open(token).status_code == 200
    with new_client(clara) as owner:
        foreign = _list(owner, "Claras")
        owner.put(f"/api/sharing/list/{foreign['id']}/people/{account.id}", json={"level": "edit"})
    moved = client.post(f"/api/entries/{entry['id']}/move", json={"list_id": foreign["id"]})
    assert moved.status_code == 200, moved.text
    assert _code(_open(token)) == "guest_link_gone"
    with SessionLocal() as db:
        assert db.scalars(select(EntryGuestLink)).all() == []
    with new_client(clara) as owner:
        back = owner.post(f"/api/entries/{entry['id']}/move", json={"list_id": second["id"]})
    assert back.status_code in (200, 403, 404)
    assert _code(_open(token)) == "guest_link_gone"


def test_ec3_the_job_takes_away_a_link_of_another_owner(client, account):
    """MARK-31 EC-3: a link whose list changed its owner some other way counts as none and the job removes it."""
    lst = _list(client)
    entry = _save(client, "https://uebergabe.example.com/", lst["id"])
    token = _entry_link(client, entry["id"])
    clara = make_account("clara")
    with SessionLocal() as db:
        from app.models_lists import BookmarkList

        db.get(BookmarkList, lst["id"]).owner_id = clara.id
        db.commit()
    assert _code(_open(token)) == "guest_link_gone"
    with new_client(clara) as owner:
        assert owner.get(f"/api/sharing/entry/{entry['id']}").json()["guest"]["link"] is None
        assert owner.get(f"/api/entries/{entry['id']}").json()["guest"] is False
    with SessionLocal() as db:
        assert entry_guest.held_counts(db)["entries"] == 0
    entry_guest._ended_job()
    with SessionLocal() as db:
        assert db.scalars(select(EntryGuestLink)).all() == []


def test_ec7_the_links_of_list_and_entry_are_apart(client, account):
    """MARK-31 EC-7: revoking one of the two leaves the other."""
    lst = _list(client)
    entry = _save(client, "https://zwei.example.com/", lst["id"])
    list_token, entry_token = _link(client, lst["id"]), _entry_link(client, entry["id"])
    assert client.delete(f"/api/sharing/list/{lst['id']}/guest-link").status_code in (200, 204)
    assert _open(entry_token).status_code == 200
    list_token = _link(client, lst["id"])
    assert client.delete(f"/api/sharing/entry/{entry['id']}/guest-link").status_code in (200, 204)
    assert _open(list_token).status_code == 200
    # The list's feeds are no ways of an entry's link.
    entry_token = _entry_link(client, entry["id"])
    assert _guest().get(f"/g/{entry_token}/rss").status_code == 404


def test_ec8_the_guest_page_of_an_entry_says_noindex(client, account):
    """MARK-31 EC-8: the answer of an entry's link carries ``noindex``; the page opens the address with ``no-referrer``
    (``mark31.test.tsx``)."""
    entry = _save(client, "https://suche.example.com/", _list(client)["id"])
    answer = _open(_entry_link(client, entry["id"]))
    assert "noindex" in answer.headers["x-robots-tag"]


def test_the_deletion_of_an_account_counts_its_entry_links(client, account):
    """The question before deleting an account names its links for guests, of entries too."""
    olga = make_account("olga")
    with new_client(olga) as owner:
        entry = _save(owner, "https://zaehlen.example.com/", _list(owner)["id"])
        _entry_link(owner, entry["id"])
    with SessionLocal() as db:
        from app.services import account_cleanup

        assert account_cleanup.counts(db, olga.id).public_links == 1


def test_the_preview_of_an_entry_link_is_that_entrys(client, account):
    """MARK-31 EC-4: the preview of the shared entry, never another's."""
    lst = _list(client)
    entry = _save(client, "https://bild.example.com/", lst["id"])
    other = _save(client, "https://bild2.example.com/", lst["id"])
    for entry_id in (entry["id"], other["id"]):
        folder = archive.entry_dir(entry_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / archive.PREVIEW).write_bytes(b"\xff\xd8\xff\xd9")
        with SessionLocal() as db:
            _shape(db, entry_id, preview_at=utcnow())
            db.commit()
    token = _entry_link(client, entry["id"])
    shown = _open(token).json()["entry"]["preview"]
    assert shown == f"/api/g/{token}/entries/{entry['id']}/preview"
    assert _guest().get(shown).status_code == 200
    assert _guest().get(f"/api/g/{token}/entries/{other['id']}/preview").status_code == 404


def test_ac5_ec4_with_a_password_the_archive_and_the_preview_open_only_after_it(client, account, site, engine):
    """MARK-31 AC-5, EC-4: screenshot, HTML copy, reading view and preview of a link with a password answer 404 until
    the guest gave it; the mark of another link opens none of them."""
    entry = _saved(client, site)
    folder = archive.entry_dir(entry["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / archive.PREVIEW).write_bytes(b"\xff\xd8\xff\xd9")
    with SessionLocal() as db:
        _shape(db, entry["id"], preview_at=utcnow())
        db.commit()
    token = _entry_link(client, entry["id"], password="geheim zwei", options={"show_archive": True})
    other = _saved(client, site, "https://anderes.example.com/")
    other_token = _entry_link(client, other["id"], password="geheim drei", options={"show_archive": True})
    ways = ("shot", "copy", "read", f"entries/{entry['id']}/preview")
    guest = _guest()
    assert guest.post(f"/api/g/{other_token}/password", json={"password": "geheim drei"}).status_code == 200
    for way in ways:
        assert guest.get(f"/api/g/{token}/{way}").status_code == 404, way
    assert guest.post(f"/api/g/{token}/password", json={"password": "geheim zwei"}).status_code == 200
    for way in ways:
        assert guest.get(f"/api/g/{token}/{way}").status_code == 200, way


def test_ac7_no_globe_and_no_count_while_the_owner_is_blocked(client, account):
    """MARK-31 AC-7, EC-2: a blocked owner rests the links: a reader sees no globe, Server › General counts none."""
    olga = make_account("olga")
    with new_client(olga) as owner:
        lst = _list(owner)
        owner.put(f"/api/sharing/list/{lst['id']}/people/{account.id}", json={"level": "read"})
        entry = _save(owner, "https://gesperrt.example.com/", lst["id"])
        _entry_link(owner, entry["id"])
        _link(owner, lst["id"])
    assert client.get(f"/api/entries/{entry['id']}").json()["guest"] is True
    with SessionLocal() as db:
        assert entry_guest.held_counts(db) == {"lists": 1, "entries": 1}
        db.get(Account, olga.id).blocked_at = utcnow()
        db.commit()
    with SessionLocal() as db:
        assert entry_guest.held_counts(db) == {"lists": 0, "entries": 0}
        assert entry_guest.held_entry_ids(db, [entry["id"]]) == set()
