"""MARK-18 Server-Einstellungen: the operator's settings for checking and keeping (values, choices, factory values,
saving, the question before lower limits delete), the numbers of the page, the room on the disk and "storage full"."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app import clock
from app.db import SessionLocal
from app.models import OPERATOR, Setting
from app.models_accounts import MailOutbox
from app.models_entries import EntryWatcher
from app.services import check_keep, netguard, settings_service, storage, watch_spec
from tests.conftest import make_account, new_client

URL = "/api/server/check-keep"

FACTORY = {
    "shortest_interval": "15m",
    "dead_after": 3,
    "page_browser": True,
    "page_pdf": True,
    "page_html": True,
    "fetch_parallel": 2,
    "site_gap": 30,
    "home_network": False,
    "keep_versions": "all",
    "keep_text": "always",
    "keep_shots": "always",
    "keep_dead": True,
}


@pytest.fixture(autouse=True)
def own_hooks() -> Iterator[None]:
    """The hooks a test adds go again after it."""
    saved = [list(hooks) for hooks in (check_keep.RETENTION_IMPACT, check_keep.RETENTION_APPLY, check_keep.CHECKS,
                                       check_keep.BROWSER, check_keep.ARCHIVE_SIZES)]
    for hooks in (check_keep.RETENTION_IMPACT, check_keep.RETENTION_APPLY, check_keep.CHECKS, check_keep.BROWSER,
                  check_keep.ARCHIVE_SIZES):
        hooks.clear()
    yield
    for hooks, before in zip((check_keep.RETENTION_IMPACT, check_keep.RETENTION_APPLY, check_keep.CHECKS,
                              check_keep.BROWSER, check_keep.ARCHIVE_SIZES), saved, strict=True):
        hooks[:] = before


def _put(client, confirm: bool = False, **changes):
    return client.put(URL, json={"values": {**FACTORY, **changes}, "confirm": confirm})


def _disk(monkeypatch: pytest.MonkeyPatch, free: int, total: int = 100 * 1024**3) -> None:
    monkeypatch.setattr(storage, "usage", lambda _path: storage.Usage(total=total, used=total - free, free=free))


# --- Values, choices, factory (AC-1, AC-2, AC-6 to AC-14, EC-5, EC-8) ---------------------------------------------


def test_ac1_ac2_ac11_ac13_ac14_factory_values_keep_everything(client, operator):
    """MARK-18 AC-1, AC-2, AC-11, AC-14, AC-12, AC-8, AC-7, AC-10: from the factory the shortest beat is 15 minutes,
    all versions and all screenshots stay for ever, the copy of dead pages stays, the page browser is on, dead after 3,
    the home network is closed."""
    answer = client.get(URL)
    assert answer.status_code == 200, answer.text
    assert answer.json()["values"] == FACTORY
    with SessionLocal() as db:
        found = check_keep.current(db)
    assert found.keep_versions_count is None and found.keep_text_days is None and found.keep_shot_days is None


def test_ac1_ac2_ac11_ac14_the_choices_and_saving_counts_for_all_accounts(client, operator):
    """MARK-18 AC-1/AC-2/AC-11/AC-14/AC-13: the offered choices store, other values do not; a stored set counts for
    every account (one set for the server)."""
    for every in ("15m", "30m", "1h"):
        assert _put(client, shortest_interval=every).status_code == 200
    for every in ("5m", "6h", "10m"):
        answer = _put(client, shortest_interval=every)
        assert answer.status_code == 422 and answer.json()["detail"]["field"] == "shortest_interval"
    for keep in ("20", "50", "100", "all"):
        assert _put(client, keep_versions=keep).status_code == 200
    assert _put(client, keep_versions="10").status_code == 422
    for age in ("30d", "90d", "1y", "always"):
        assert _put(client, keep_text=age, keep_shots=age).status_code == 200
    assert _put(client, keep_shots="7d").status_code == 422
    stored = _put(client, shortest_interval="1h", keep_versions="50", keep_text="1y", keep_shots="90d",
                  keep_dead=False, page_browser=False, dead_after=5, fetch_parallel=4, site_gap=60, confirm=True)
    assert stored.status_code == 200, stored.text
    member = make_account("mia")
    with SessionLocal() as db:
        found = check_keep.current(db)
    assert (found.shortest_interval, found.keep_versions_count, found.keep_text_days, found.keep_shot_days) == (
        "1h", 50, 365, 90)
    assert (found.keep_dead, found.page_browser, found.dead_after, found.fetch_parallel, found.site_gap) == (
        False, False, 5, 4, 60)
    # A member's watchers obey the same beat: there are no limits per account.
    with SessionLocal() as db:
        assert watch_spec.allowed_every(db) == ["1h", "6h", "1d", "7d"]
    assert member.id


@pytest.mark.parametrize(("field", "value"), [
    ("fetch_parallel", 0), ("site_gap", -1), ("site_gap", None), ("site_gap", ""), ("dead_after", 0),
    ("fetch_parallel", "4"), ("fetch_parallel", True), ("page_browser", "yes"), ("keep_dead", None),
    ("fetch_parallel", 17), ("site_gap", 3601), ("dead_after", 21),
])
def test_ec5_invalid_values_are_refused_at_their_field(client, operator, field, value):
    """MARK-18 EC-5: 0 fetches, a negative or empty gap, 0 failures (and other values no field offers) are refused
    with the field named; nothing is stored."""
    answer = _put(client, **{field: value})
    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "invalid_setting" and answer.json()["detail"]["field"] == field
    assert client.get(URL).json()["values"] == FACTORY


def test_ec5_a_missing_value_is_refused_too(client, operator):
    """MARK-18 EC-5: the page sends the whole set; a value left out is refused, not taken as the factory's."""
    values = dict(FACTORY)
    values.pop("site_gap")
    answer = client.put(URL, json={"values": values})
    assert answer.status_code == 422 and answer.json()["detail"]["field"] == "site_gap"


def test_ec8_a_setting_an_update_brings_counts_from_the_factory_and_the_others_stay(client, operator):
    """MARK-18 EC-8: a value the database of the version before does not hold counts from the factory; the stored
    ones stay."""
    assert _put(client, shortest_interval="30m", site_gap=90).status_code == 200
    with SessionLocal() as db:
        db.execute(delete(Setting).where(Setting.key == "keep_dead"))
        db.execute(delete(Setting).where(Setting.key == "fetch_parallel"))
        db.commit()
    values = client.get(URL).json()["values"]
    assert values == {**FACTORY, "shortest_interval": "30m", "site_gap": 90}
    # A stored value no version offers any more counts as the factory's too.
    with SessionLocal() as db:
        settings_service.save(db, {"keep_versions": "7", "dead_after": 99})
    values = client.get(URL).json()["values"]
    assert values["keep_versions"] == "all" and values["dead_after"] == 3


# --- Only operators (AC-4) ------------------------------------------------------------------------------------------


def test_ac4_an_account_without_the_operator_right_is_turned_away(client, operator):
    """MARK-18 AC-4: reading and saving answer 403 to a member, directly called too."""
    member = make_account("mia")
    with new_client(member) as other:
        assert other.get(URL).status_code == 403
        assert other.put(URL, json={"values": FACTORY}).status_code == 403
    with new_client() as nobody:
        assert nobody.get(URL).status_code == 401


# --- Saving and the question before deleting (AC-13, EC-1, EC-10) ---------------------------------------------------


def test_ec1_lower_limits_ask_with_how_much_goes_and_delete_only_after_confirming(client, operator):
    """MARK-18 EC-1: lower limits say how many versions and how much room go before saving and delete only after the
    confirmation; nothing is stored or deleted without it."""
    asked: list[tuple[str, str, str]] = []
    applied: list[str] = []

    def impact(db, old, new):
        asked.append((new.keep_versions, new.keep_text, new.keep_shots))
        return 12, 3 * 1024**2

    check_keep.RETENTION_IMPACT.append(impact)
    check_keep.RETENTION_APPLY.append(lambda db, new: applied.append(new.keep_versions))
    answer = _put(client, keep_versions="20")
    assert answer.status_code == 409
    detail = answer.json()["detail"]
    assert (detail["code"], detail["versions"], detail["bytes"]) == ("keep_less", 12, 3 * 1024**2)
    assert client.get(URL).json()["values"]["keep_versions"] == "all" and applied == []
    confirmed = _put(client, keep_versions="20", confirm=True)
    assert confirmed.status_code == 200
    assert confirmed.json()["values"]["keep_versions"] == "20" and applied == ["20"]
    # Raising again asks nobody; neither does a set that deletes nothing.
    asked.clear()
    assert _put(client, keep_versions="all").status_code == 200 and asked == []


@pytest.mark.parametrize("changes", [
    {"keep_text": "90d"}, {"keep_shots": "30d"}, {"keep_dead": False}, {"keep_versions": "100"},
])
def test_ec1_ac12_ac14_every_lower_limit_asks(client, operator, changes):
    """MARK-18 EC-1 (with AC-11, AC-12, AC-14): a shorter age for texts or screenshots, the copy of dead pages no longer
    kept, fewer versions: each asks when it deletes something."""
    check_keep.RETENTION_IMPACT.append(lambda db, old, new: (1, 10))
    assert _put(client, **changes).status_code == 409


def test_ec1_without_an_archive_nothing_goes_and_nobody_is_asked(client, operator):
    """MARK-18 EC-1: as long as there is nothing to delete (no versions yet), lower limits save at once."""
    assert _put(client, keep_versions="20", keep_text="30d", keep_shots="30d", keep_dead=False).status_code == 200


def test_ec10_two_operators_save_one_after_the_other_the_last_counts(client, operator):
    """MARK-18 EC-10 and AC-13: the values saved last count; a lowering deletes only after the confirmation of the one
    who saved it."""
    second = make_account("chefin", OPERATOR)
    applied: list[str] = []
    check_keep.RETENTION_IMPACT.append(lambda db, old, new: (3, 100))
    check_keep.RETENTION_APPLY.append(lambda db, new: applied.append(new.keep_versions))
    assert _put(client, site_gap=45).status_code == 200
    with new_client(second) as other:
        assert other.put(URL, json={"values": {**FACTORY, "site_gap": 120}}).status_code == 200
        assert other.put(URL, json={"values": {**FACTORY, "site_gap": 120, "keep_versions": "50"}}).status_code == 409
    assert client.get(URL).json()["values"]["site_gap"] == 120 and applied == []
    assert _put(client, site_gap=120, keep_versions="50", confirm=True).status_code == 200
    assert applied == ["50"]


# --- Effects the other features read (EC-2, AC-10, EC-3) ------------------------------------------------------------


def test_ec2_raising_the_shortest_beat_moves_watchers_below_it_and_they_show_it(client, operator):
    """MARK-18 EC-2: a watcher of 15 minutes runs at the new shortest beat, and its setting shows it."""
    made = client.post("/api/lists", json={"name": "Preise", "color": "blue", "symbol": "star",
                                            "watch_defaults": [{"kind": "price", "every": "15m"}]})
    assert made.status_code == 200, made.text
    assert _put(client, shortest_interval="1h").status_code == 200
    listed = client.get(f"/api/lists/{made.json()['id']}").json()
    assert [spec["every"] for spec in listed["watch_defaults"]] == ["1h"]
    with SessionLocal() as db:
        assert watch_spec.effective_every(db, "15m") == "1h"
        assert watch_spec.effective_every(db, "6h") == "6h"


@pytest.mark.parametrize(("host", "addresses"), [
    ("localhost", ["127.0.0.1"]), ("127.0.0.1", []), ("192.168.1.1", []), ("::1", []),
    ("router.example.com", ["192.168.178.1"]), ("mixed.example.com", ["93.184.215.14", "10.0.0.5"]),
    ("fritz.box", ["192.168.178.1"]), ("::ffff:10.0.0.1", []),
])
def test_ac10_ec3_the_home_network_is_closed_until_the_operator_opens_it(client, operator, host, addresses):
    """MARK-18 AC-10 and EC-3: an address in the home network or on the server itself, also through a name or in
    IPv6 writing, is not fetched while the box is off; ticked, it is."""
    netguard.RESOLVE[0] = lambda name, port: list(addresses)
    with SessionLocal() as db:
        assert netguard.home_allowed(db) is False
        with pytest.raises(netguard.Blocked):
            netguard.check(host, 80, allow_home=netguard.home_allowed(db))
    assert _put(client, home_network=True).status_code == 200
    with SessionLocal() as db:
        assert netguard.home_allowed(db) is True
        assert netguard.check(host, 80, allow_home=netguard.home_allowed(db))


# --- Numbers and room (AC-3, AC-5, EC-6) ----------------------------------------------------------------------------


def test_ac5_the_numbers_count_active_watchers_and_their_accounts(client, operator):
    """MARK-18 AC-5: "Wächter aktiv" counts watched entries (own watchers or a list's defaults) not in the trash, and
    in how many accounts; checks, errors, the next check and the browser come from the features that do them."""
    watched = client.post("/api/lists", json={"name": "Preise", "color": "blue", "symbol": "star",
                                              "watch_defaults": [{"kind": "price", "every": "6h"}]}).json()
    plain = client.post("/api/lists", json={"name": "Lesen", "color": "green", "symbol": "star"}).json()
    first = client.post("/api/entries", json={"url": "https://example.com/a", "list_id": watched["id"]}).json()
    client.post("/api/entries", json={"url": "https://example.com/b", "list_id": watched["id"]})
    gone = client.post("/api/entries", json={"url": "https://example.com/c", "list_id": watched["id"]}).json()
    client.delete(f"/api/entries/{gone['id']}")
    unwatched = client.post("/api/entries", json={"url": "https://example.com/d", "list_id": plain["id"]}).json()
    own = client.post("/api/entries", json={"url": "https://example.com/e", "list_id": plain["id"]}).json()
    changed = client.patch(f"/api/entries/{own['id']}", json={"watchers": [{"kind": "any", "every": "1d"}]})
    assert changed.status_code == 200, changed.text
    member = make_account("mia")
    with new_client(member) as other:
        inbox_entry = other.post("/api/entries", json={"url": "https://example.com/f"}).json()
        assert other.patch(f"/api/entries/{inbox_entry['id']}",
                           json={"watchers": [{"kind": "price", "every": "1d"}]}).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(EntryWatcher.id).where(EntryWatcher.entry_id == unwatched["id"])) is None
    metrics = client.get(URL).json()["metrics"]
    assert (metrics["watchers"], metrics["accounts"]) == (4, 2)
    assert (metrics["checks_today"], metrics["errors_today"], metrics["next_check"], metrics["browser"]) == (
        0, 0, None, "none")
    assert first["id"]
    soon = clock.now() + timedelta(minutes=7)
    check_keep.CHECKS.append(lambda db, now: check_keep.Checks(today=184, errors=2, next_at=soon))
    check_keep.BROWSER.append(lambda: "running")
    metrics = client.get(URL).json()["metrics"]
    assert (metrics["checks_today"], metrics["errors_today"], metrics["browser"]) == (184, 2, "running")
    assert metrics["next_check"] == soon.isoformat()


def test_ec6_ac8_the_browser_state_says_stopped_and_off(client, operator):
    """MARK-18 EC-6 and AC-8: a browser that does not run shows so; with the box off the state says off."""
    state = ["stopped"]
    check_keep.BROWSER.append(lambda: state[0])
    assert client.get(URL).json()["metrics"]["browser"] == "stopped"
    state[0] = "running"
    assert _put(client, page_browser=False).status_code == 200
    assert client.get(URL).json()["metrics"]["browser"] == "off"


def test_ac3_room_shows_used_free_and_archives_screenshots_database(client, operator, monkeypatch, tmp_path):
    """MARK-18 AC-3: the room taken, the room free on the disk and its parts: archives, screenshots, database."""
    _disk(monkeypatch, free=35 * 1024**3)
    (tmp_path / "1").mkdir()
    (tmp_path / "1" / "page.html").write_bytes(b"x" * 300)
    (tmp_path / "1" / "shot.png").write_bytes(b"x" * 200)
    (tmp_path / "1" / "shot.webp").write_bytes(b"x" * 100)
    assert check_keep._archive_sizes(tmp_path) == (300, 300)
    check_keep.ARCHIVE_SIZES.append(lambda folder: (2900, 1100))
    space = client.get(URL).json()["space"]
    assert (space["archives"], space["screenshots"], space["free"], space["full"]) == (2900, 1100, 35 * 1024**3,
                                                                                       False)
    assert space["database"] > 0 and space["used"] == 2900 + 1100 + space["database"]


# --- Storage full (EC-7) --------------------------------------------------------------------------------------------


def _mail_on() -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"smtp_host": "smtp.example.com", "smtp_from": "mark@example.com",
                                   "public_url": "https://mark.example.com"})


def _letters() -> list[dict[str, object]]:
    with SessionLocal() as db:
        return [json.loads(row.letter) for row in db.scalars(select(MailOutbox).order_by(MailOutbox.id))]


def test_ec7_a_full_disk_pauses_archiving_mails_the_operators_once_and_goes_on_with_room(client, operator,
                                                                                        monkeypatch):
    """MARK-18 EC-7: below the threshold nexmark makes no new versions (checking goes on), every operator gets one
    mail, the page shows the state; with room again archiving goes on by itself."""
    _mail_on()
    second = make_account("chefin", OPERATOR)
    make_account("mia")
    _disk(monkeypatch, free=storage.FULL_BYTES + 1)
    with SessionLocal() as db:
        assert check_keep.watch_space(db) is False
    assert check_keep.archiving_paused() is False and _letters() == []
    _disk(monkeypatch, free=storage.FULL_BYTES - 1)
    with SessionLocal() as db:
        assert check_keep.watch_space(db) is True
        assert check_keep.watch_space(db) is True
    assert check_keep.archiving_paused() is True
    letters = _letters()
    assert sorted(letter["to"] for letter in letters) == sorted(["tester@example.com", second.email])
    assert all(letter["subject"] == "The storage of nexmark is full" for letter in letters)
    assert "https://mark.example.com/settings/check-keep" in str(letters[0]["text"])
    view = client.get(URL).json()
    assert view["space"]["full"] is True and view["full_since"]
    _disk(monkeypatch, free=10 * 1024**3)
    with SessionLocal() as db:
        assert check_keep.watch_space(db) is False
    assert check_keep.archiving_paused() is False and client.get(URL).json()["full_since"] == ""
    # Full again later: one new mail per operator.
    _disk(monkeypatch, free=0)
    clock.shift(timedelta(hours=2))
    with SessionLocal() as db:
        check_keep.watch_space(db)
    assert len(_letters()) == 4


def test_ec7_without_a_mail_server_the_state_still_shows(client, operator, monkeypatch):
    """MARK-18 EC-7: without a mail server nothing is sent; the page shows the state all the same."""
    _disk(monkeypatch, free=0)
    with SessionLocal() as db:
        assert check_keep.watch_space(db) is True
    assert _letters() == [] and client.get(URL).json()["space"]["full"] is True


def test_ec7_the_mail_words_exist_in_both_languages():
    """MARK-18 EC-7: the mail's words in German and English, with the same placeholders."""
    from app.services import texts

    for language in ("de", "en"):
        said = texts.words(language)["full"]
        assert set(said) == {"subject", "text", "hint", "action", "footer"}
        assert "{free}" in said["text"]
    assert texts.size(3 * 1024**3 // 2, "de") == "1,5 GB" and texts.size(3 * 1024**3 // 2, "en") == "1.5 GB"
