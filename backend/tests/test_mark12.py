"""MARK-12 Öffentlicher Link: the page of a list's link for guests (``/api/g/<token>``), without an account; the link
itself is the module teilen's (``/api/sharing/list/<id>/guest-link``)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Account, utcnow
from app.models_entries import Entry, EntryWatcher
from app.models_lists import BookmarkList
from app.routers.guest import MARK_COOKIE
from app.services import archive
from app.vendor.nexteilen import guest as module_guest
from tests.conftest import PASSWORD, TAB, make_account, new_client


def _make(client, name: str = "Wunschliste") -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int) -> dict:
    answer = client.post("/api/entries", json={"url": url, "list_id": list_id})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _link(client, list_id: int, **body) -> str:
    answer = client.put(f"/api/sharing/list/{list_id}/guest-link", json={"expires_on": None, **body})
    assert answer.status_code == 200, answer.text
    return urlsplit(answer.json()["guest"]["link"]["url"]).path.removeprefix("/g/")


def _guest() -> TestClient:
    return TestClient(app, base_url="http://testserver", headers=TAB)


def _open(token: str, guest: TestClient | None = None):
    return (guest or _guest()).get(f"/api/g/{token}")


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


@pytest.fixture
def clock() -> Iterator[list[timedelta]]:
    real = module_guest._now
    shift = [timedelta()]
    module_guest.forget_attempts()
    module_guest._now = lambda: real() + shift[0]
    try:
        yield shift
    finally:
        module_guest._now = real
        module_guest.forget_attempts()


def _shape(db, entry_id: int, **values) -> None:
    row = db.get(Entry, entry_id)
    for key, value in values.items():
        setattr(row, key, value)


def test_ac2_ac3_the_guest_sees_the_list_and_nothing_of_the_watching(client, account):
    """MARK-12 AC-2, AC-3: the list's name with its owner, the number and the last change; per entry title, site,
    preview, the current price only with a price watcher, "no longer answers"; never the old price, watchers,
    versions, changes, votes, comments or names of other accounts."""
    clara = make_account("clara")
    lst = _make(client)
    priced = _save(client, "https://shop.example.com/lamp", lst["id"])
    plain = _save(client, "https://example.com/book", lst["id"])
    client.put(f"/api/sharing/list/{lst['id']}/people/{clara.id}", json={"level": "edit"})
    with new_client(clara) as other:
        by_clara = _save(other, "https://example.org/added", lst["id"])
        other.put(f"/api/entries/{priced['id']}/vote", json={"value": 1})
        other.post(f"/api/entries/{priced['id']}/comments", json={"text": "Gefällt mir", "key": "k1"})
    with SessionLocal() as db:
        _shape(db, priced["id"], price=49.9, price_text="49,90 €", own_title="Lampe", note="Geschenk für Ben")
        _shape(db, plain["id"], price=12.0, price_text="12,00 €", dead=True)
        db.add(EntryWatcher(entry_id=priced["id"], position=0, spec={"kind": "price", "every": "1d"},
                            base_price=59.9, base_set=True, state="changed"))
        db.add(EntryWatcher(entry_id=plain["id"], position=0, spec={"kind": "any", "every": "1d"}))
        db.commit()
    token = _link(client, lst["id"])
    answer = _open(token)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["state"] == "open"
    assert body["list"]["name"] == "Wunschliste" and body["list"]["owner"] == "Tester"
    assert body["list"]["count"] == 3 and body["list"]["changed_at"]
    rows = {row["id"]: row for row in body["entries"]}
    assert set(rows) == {priced["id"], plain["id"], by_clara["id"]}
    assert rows[priced["id"]]["title"] == "Lampe" and rows[priced["id"]]["host"] == "shop.example.com"
    assert rows[priced["id"]]["price_text"] == "49,90 €"
    assert rows[plain["id"]]["price"] is None and rows[plain["id"]]["price_text"] == "", "no price watcher, no price"
    assert rows[plain["id"]]["dead"] is True and rows[priced["id"]]["dead"] is False
    for row in rows.values():
        # MARK-35 AC-7: the entry's mark comes along.
        assert set(row) == {"id", "title", "host", "url", "preview", "price", "price_text", "dead", "note", "color",
                            "symbol"}
        assert row["note"] == ""
    text = answer.text
    for hidden in ("59.9", "Clara", "clara", "Gefällt mir", "Geschenk", "watch", "talk", "vote", '"changed"', "version"):
        assert hidden not in text, hidden


def test_ac6_notes_only_with_show_notes_and_off_from_the_start(client, account):
    """MARK-12 AC-6, AC-9: "Notizen zeigen" is off when the link is made; on, the note stands under the entry."""
    lst = _make(client)
    entry = _save(client, "https://example.com/a", lst["id"])
    client.patch(f"/api/entries/{entry['id']}", json={"note": "Größe M"})
    token = _link(client, lst["id"])
    body = _open(token).json()
    assert body["list"]["show_notes"] is False and body["entries"][0]["note"] == ""
    _link(client, lst["id"], options={"show_notes": True})
    body = _open(token).json()
    assert body["list"]["show_notes"] is True and body["entries"][0]["note"] == "Größe M"


def test_ac4_ec6_ec12_revoked_unknown_and_switched_off_all_answer_alike(client, account):
    """MARK-12 AC-4, AC-12, EC-6, EC-12, EC-5: revoked, made up, links switched off by the operator: the same 404,
    nothing tells whether the list exists; on again it is a new address, the old one stays dead."""
    lst = _make(client)
    token = _link(client, lst["id"])
    assert _open(token).status_code == 200
    made_up = _open("x" * 32)
    assert made_up.status_code == 404 and _code(made_up) == "guest_link_gone"
    client.put("/api/settings", json={"guest_links": False})
    off = _open(token)
    assert off.status_code == 404 and off.json() == made_up.json()
    assert client.get(f"/api/sharing/list/{lst['id']}").json()["guest"]["allowed"] is False
    client.put("/api/settings", json={"guest_links": True})
    assert _open(token).status_code == 200
    assert client.delete(f"/api/sharing/list/{lst['id']}/guest-link").status_code in (200, 204)
    revoked = _open(token)
    assert revoked.status_code == 404 and revoked.json() == made_up.json()
    again = _link(client, lst["id"])
    assert again != token and _open(again).status_code == 200 and _open(token).status_code == 404


def test_ac7_the_last_day_ends_the_link(client, account, clock):
    """MARK-12 AC-7: with a last day the link ends after it; without one it holds."""
    lst = _make(client)
    tomorrow = (utcnow() + timedelta(days=1)).date().isoformat()
    token = _link(client, lst["id"], expires_on=tomorrow)
    assert _open(token).status_code == 200
    with SessionLocal() as db:
        from app.models_lists import ListGuestLink

        link = db.query(ListGuestLink).filter_by(list_id=lst["id"]).one()
        link.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert _open(token).status_code == 404


def test_ac7_the_last_day_ends_at_midnight_on_the_owners_clock(client, account, clock):
    """MARK-12 AC-7: the last day counts on the owner's clock: an owner in Kiritimati (UTC+14) chooses today; the link
    holds until midnight there and ends right after, though in UTC it is still the morning of that day."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("Pacific/Kiritimati")
    assert client.put("/api/me/zone", json={"zone": "Pacific/Kiritimati"}).status_code == 204
    lst = _make(client)
    today = module_guest._now().astimezone(zone).date()
    token = _link(client, lst["id"], expires_on=today.isoformat())
    midnight = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=zone)
    left = midnight - module_guest._now()
    clock[0] = left - timedelta(minutes=1)
    assert _open(token).status_code == 200
    clock[0] = left + timedelta(minutes=1)
    assert module_guest._now().astimezone(ZoneInfo("UTC")).date() == today
    assert _open(token).status_code == 404


def test_ec3_ec13_the_trash_ends_the_link_and_back_it_stays_dead(client, account):
    """MARK-12 EC-3, EC-13: the list into the trash: the link is gone; back from the trash the old one stays dead."""
    lst = _make(client)
    token = _link(client, lst["id"])
    assert client.delete(f"/api/lists/{lst['id']}").status_code == 204
    assert _open(token).status_code == 404
    assert client.post(f"/api/lists/trash/{lst['id']}/restore").status_code == 200
    assert _open(token).status_code == 404
    assert _open(_link(client, lst["id"])).status_code == 200


def test_ec4_an_empty_list(client, account):
    """MARK-12 EC-4: an empty list answers its name and no entries."""
    lst = _make(client, "Leer")
    body = _open(_link(client, lst["id"])).json()
    assert body["list"]["name"] == "Leer" and body["list"]["count"] == 0 and body["entries"] == []


def test_ac10_a_change_shows_at_the_next_load(client, account):
    """MARK-12 AC-10: the owner changes the list: the guest sees the current state at the next load."""
    lst = _make(client)
    token = _link(client, lst["id"])
    assert _open(token).json()["entries"] == []
    _save(client, "https://example.com/new", lst["id"])
    assert len(_open(token).json()["entries"]) == 1


def test_ac5_ec1_ec14_password_lock_and_the_mark_of_the_browser(client, account, clock):
    """MARK-12 AC-5, EC-1, EC-14: a password asks first and names the owner; wrong 401; the fifth wrong one locks for
    10 minutes, also for the right one; a right one holds 30 days in the browser; a new password asks again."""
    lst = _make(client, "Geheim")
    token = _link(client, lst["id"], password="Plum tree 7")
    guest = _guest()
    asked = _open(token, guest).json()
    assert asked == {"state": "password", "list": {"name": "Geheim", "owner": "Tester"}}
    wrong = guest.post(f"/api/g/{token}/password", json={"password": "plum tree 7"})
    assert wrong.status_code == 401 and _code(wrong) == "guest_password_wrong"
    for _ in range(3):
        guest.post(f"/api/g/{token}/password", json={"password": "nope"})
    locked = guest.post(f"/api/g/{token}/password", json={"password": "nope"})
    assert locked.status_code == 429 and _code(locked) == "guest_locked" and locked.json()["detail"]["until"]
    assert guest.post(f"/api/g/{token}/password", json={"password": "Plum tree 7"}).status_code == 429
    assert _open(token, guest).json()["state"] == "locked"
    clock[0] = timedelta(minutes=10, seconds=1)
    right = guest.post(f"/api/g/{token}/password", json={"password": "Plum tree 7"})
    assert right.status_code == 200 and right.cookies.get(MARK_COOKIE)
    assert _open(token, guest).json()["state"] == "open"
    assert _open(token).json()["state"] == "password", "another browser asks again"
    clock[0] = timedelta(days=29)
    assert _open(token, guest).json()["state"] == "open"
    clock[0] = timedelta(days=31)
    assert _open(token, guest).json()["state"] == "password", "after 30 days the browser is asked again"
    assert guest.post(f"/api/g/{token}/password", json={"password": "Plum tree 7"}).status_code == 200
    assert _open(token, guest).json()["state"] == "open"
    _link(client, lst["id"], password="Another one")
    assert _open(token, guest).json()["state"] == "password", "a new password ends the old mark"


def test_ec15_a_blocked_owner_rests_the_link_and_a_handover_names_the_new_owner(client, account):
    """MARK-12 EC-15: blocked, the link rests and holds again when unblocked; handed over it holds and names the new
    owner; deleted without handover it is gone."""
    olga, clara = make_account("olga"), make_account("clara")
    with new_client(olga) as owner:
        kept = _make(owner, "Wünsche")
        dropped = _make(owner, "Urlaub")
        owner.put(f"/api/sharing/list/{kept['id']}/people/{clara.id}", json={"level": "edit"})
        owner.put(f"/api/sharing/list/{dropped['id']}/people/{clara.id}", json={"level": "read"})
        kept_token, dropped_token = _link(owner, kept["id"]), _link(owner, dropped["id"])
    with SessionLocal() as db:
        db.get(Account, olga.id).blocked_at = utcnow()
        db.commit()
    assert _open(kept_token).status_code == 404
    with SessionLocal() as db:
        db.get(Account, olga.id).blocked_at = None
        db.commit()
    assert _open(kept_token).json()["list"]["owner"] == "Olga"
    done = client.request("DELETE", f"/api/accounts/{olga.id}",
                          json={"current_password": PASSWORD,
                                "handover": {f"list:{kept['id']}": str(clara.id), f"list:{dropped['id']}": ""}})
    assert done.status_code == 204, done.text
    assert _open(kept_token).json()["list"]["owner"] == "Clara"
    assert _open(dropped_token).status_code == 404


def test_the_preview_goes_only_through_an_open_link(client, account):
    """MARK-12 AC-2: an entry's own preview through the link; not for another list's entry, not before the
    password."""
    lst = _make(client)
    other = _make(client, "Andere")
    entry = _save(client, "https://example.com/p", lst["id"])
    foreign = _save(client, "https://example.com/q", other["id"])
    for entry_id in (entry["id"], foreign["id"]):
        folder = archive.entry_dir(entry_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / archive.PREVIEW).write_bytes(b"\xff\xd8\xff\xd9")
        with SessionLocal() as db:
            _shape(db, entry_id, preview_at=utcnow())
            db.commit()
    token = _link(client, lst["id"])
    shown = _open(token).json()["entries"][0]["preview"]
    assert shown == f"/api/g/{token}/entries/{entry['id']}/preview"
    guest = _guest()
    assert guest.get(shown).status_code == 200
    assert guest.get(f"/api/g/{token}/entries/{foreign['id']}/preview").status_code == 404
    _link(client, lst["id"], password="secret one")
    assert _guest().get(shown).status_code == 404


def test_ac11_the_globe_is_the_owners_and_follows_the_link(client, account):
    """MARK-12 AC-11: the list carries ``guest_link`` while its link holds; a person it is shared with never sees it."""
    clara = make_account("clara")
    lst = _make(client)
    client.put(f"/api/sharing/list/{lst['id']}/people/{clara.id}", json={"level": "read"})

    def mark() -> bool:
        return next(row for row in client.get("/api/lists").json()["own"] if row["id"] == lst["id"])["guest_link"]

    assert mark() is False
    _link(client, lst["id"])
    assert mark() is True
    with new_client(clara) as other:
        assert next(row for row in other.get("/api/lists").json()["shared"])["guest_link"] is False
    client.delete(f"/api/sharing/list/{lst['id']}/guest-link")
    assert mark() is False


def test_ec5_ec2_the_operator_switches_links_and_sets_the_address_for_guests(client, operator):
    """MARK-12 EC-5, EC-2: Server › General: the switch for links for guests and the address they start with; a
    path or another scheme is refused; the address goes into the link."""
    seen = client.get("/api/settings").json()
    assert seen["guest_links"] is True and seen["guest_url"] == ""
    bad = client.put("/api/settings", json={"guest_url": "ftp://gast.example.com/x"})
    assert bad.status_code == 422 and _code(bad) == "invalid_url"
    saved = client.put("/api/settings", json={"guest_url": "https://gast.example.com/"}).json()
    assert saved["guest_url"] == "https://gast.example.com"
    lst = _make(client)
    url = client.put(f"/api/sharing/list/{lst['id']}/guest-link", json={"expires_on": None}).json()["guest"]["link"]["url"]
    assert url.startswith("https://gast.example.com/g/")
    with new_client(make_account("ben")) as member:
        assert member.put("/api/settings", json={"guest_links": False}).status_code == 403


def test_ec2_the_address_for_guests_answers_only_the_guest_pages(client, operator):
    """MARK-12 EC-2: a request to the host of the address for guests reaches the guest API, not the app."""
    client.put("/api/settings", json={"guest_url": "https://gast.example.com", "public_url": "https://app.example.com"})
    lst = _make(client)
    token = _link(client, lst["id"])
    from app import guest_host

    guest_host.forget()
    outside = TestClient(app, base_url="https://gast.example.com")
    assert outside.get(f"/api/g/{token}").status_code == 200
    assert outside.get("/api/lists").status_code == 404
    assert outside.get("/api/auth/me").status_code == 404
    guest_host.forget()


def test_ec7_text_comes_back_as_it_was_written(client, account):
    """MARK-12 EC-7: HTML in names and titles is data; the page shows it as text (the API hands it on unchanged)."""
    lst = _make(client, "<b>Liste</b>")
    entry = _save(client, "https://example.com/x", lst["id"])
    with SessionLocal() as db:
        _shape(db, entry["id"], own_title="<img src=x onerror=alert(1)>")
        db.get(BookmarkList, lst["id"]).name = "<script>x</script>"
        db.commit()
    body = _open(_link(client, lst["id"])).json()
    assert body["list"]["name"] == "<script>x</script>"
    assert body["entries"][0]["title"] == "<img src=x onerror=alert(1)>"
