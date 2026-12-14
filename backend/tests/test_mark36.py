"""MARK-36 Archiv verwalten: archiving a list, a selection or (the operator) every entry again as a job, throttled in
the scheduler behind everything else, with progress, stopping, the queue of archive copies and "Erneut versuchen".
The pages come from the stand-in transport and browser of ``test_mark4``; the clock is moved, never waited for."""

from __future__ import annotations

import sqlite3
import time
from datetime import timedelta

import pytest
from sqlalchemy import insert, select

from app import db as db_module
from app.db import SessionLocal
from app.models import TOKEN_DEVICE, Account, utcnow
from app.models_archive import MANUAL, Version
from app.models_entries import Entry, EntryWatcher
from app.models_lists import BookmarkList, ListShare
from app.models_rearchive import RearchiveItem, RearchiveJob
from app.models_watch import WatchEvent
from app.services import apitokens, check_keep, rearchive, scheduler, settings_service
from tests.conftest import PASSWORD, make_account, new_client
from tests.test_mark4 import Engine, Site, _html, _later, _list, _save, make_site


@pytest.fixture
def site() -> Site:
    return make_site()


@pytest.fixture
def engine() -> Engine:
    from app.services import browser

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


def _settle(rounds: int = 30) -> None:
    """Rounds of the scheduler with time between them until nothing is left to do."""
    for _ in range(rounds):
        jobs = scheduler.run_pending()
        _later(60)
        if not jobs and not scheduler.run_pending():
            return


def _parallel(number: int) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"fetch_parallel": number})
        db.commit()


def _pages(site: Site, client, count: int, list_id: int | None = None, prefix: str = "seite") -> list[int]:
    """``count`` entries on websites of their own, each with its first version."""
    made = []
    for number in range(count):
        url = f"https://{prefix}{number}.example.com/"
        site.add(url, _html(f"Seite {number}"))
        made.append(_save(client, url, list_id)["id"])
    _settle()
    return made


def _start(client, **body):
    return client.post("/api/rearchive", json=body)


def _job(answer) -> dict:
    assert answer.status_code == 201, answer.text
    return answer.json()["job"]


def _items(job_id: int) -> dict[int, tuple[str, str]]:
    with SessionLocal() as db:
        return {row.entry_id: (row.state, row.reason) for row in db.scalars(
            select(RearchiveItem).where(RearchiveItem.job_id == job_id))}


def _mine(client) -> list[dict]:
    return client.get("/api/rearchive/mine").json()["jobs"]


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


# --- Starting (AC-1 to AC-4) -----------------------------------------------------------------------------------------


def test_ac1_a_list_with_its_sublists_gets_a_new_version_for_each_entry(client, account, site, engine):
    """MARK-36 AC-1, EC-11: "Archivkopien neu anlegen" of a list makes a job over its entries (with the box also of
    its sublists); each gets a new version like "Jetzt archivieren", even with the page unchanged."""
    top = _list(client, "Reisen")
    below = _list(client, "Italien", parent_id=top["id"])
    a, b = _pages(site, client, 2, top["id"])
    (c,) = _pages(site, client, 1, below["id"], prefix="unten")
    plan = client.post("/api/rearchive/plan", json={"list_id": top["id"]}).json()
    assert plan["count"] == 2 and plan["has_sublists"] is True
    assert client.post("/api/rearchive/plan", json={"list_id": below["id"]}).json()["has_sublists"] is False
    job = _job(_start(client, list_id=top["id"], sublists=True))
    assert job["total"] == 3 and job["state"] == "running" and job["done"] == 0
    _settle()
    for entry_id in (a, b, c):
        versions = _versions(entry_id)
        assert [version.reason for version in versions] == ["first", MANUAL], entry_id
        # EC-11: nothing changed on the page, still a new version.
        assert versions[0].digest == versions[1].digest
    (done,) = _mine(client)
    assert done["state"] == "done" and done["made"] == 3 and done["done"] == 3


def test_ac1_ec1_edit_may_and_read_may_not(client, account, site, engine):
    """MARK-36 AC-1, EC-1: "Bearbeiten" on a shared list may start a job; "Lesen" is refused (403), and neither a
    stranger nor a key reaches it."""
    ben = make_account("ben")
    with new_client(ben) as other:
        shared = _list(other, "Geteilt")
        read = _list(other, "Nur lesen")
        _pages(site, other, 1, shared["id"], prefix="geteilt")
        _pages(site, other, 1, read["id"], prefix="lesen")
    _share(shared["id"], account.id, "edit")
    _share(read["id"], account.id, "read")
    assert _start(client, list_id=shared["id"]).status_code == 201
    refused = _start(client, list_id=read["id"])
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "read_only"
    assert client.post("/api/rearchive/plan", json={"list_id": read["id"]}).status_code == 403
    with SessionLocal() as db:
        _row, device = apitokens.make(db, db.get(Account, account.id), "Telefon", kind=TOKEN_DEVICE)
        db.commit()
    for path in ("/api/rearchive", "/api/rearchive/plan"):
        keyed = client.post(path, json={"list_id": shared["id"]}, headers={"Authorization": f"Bearer {device}"})
        assert keyed.status_code == 403 and keyed.json()["detail"]["code"] == "browser_only", keyed.text
    stranger = make_account("cleo")
    with new_client(stranger) as cleo:
        assert _start(cleo, list_id=shared["id"]).status_code == 404


def test_ac2_the_selection_becomes_a_job_and_names_what_it_skipped(client, account, site, engine):
    """MARK-36 AC-2: "Neu archivieren" of the selection (MARK-19) is a job; entries without a right are skipped like
    in MARK-19, more than 1,000 are refused."""
    mine = _pages(site, client, 2, _list(client)["id"])
    ben = make_account("ben")
    with new_client(ben) as other:
        read = _list(other, "Nur lesen")
        (theirs,) = _pages(site, other, 1, read["id"], prefix="fremd")
    _share(read["id"], account.id, "read")
    found = client.post("/api/entries/bulk", json={"action": "archive", "ids": [*mine, theirs, 999_999]}).json()
    assert found["ids"] == mine and found["skipped"] == {"read_only": [theirs], "gone": [999_999]}
    assert found["job"] is not None
    assert {entry_id: state for entry_id, (state, _reason) in _items(found["job"]).items()} == \
        {mine[0]: "waiting", mine[1]: "waiting"}
    # The archive's own duty is not asked: the job is.
    assert all(_entry(entry_id).archive_due_at is None for entry_id in mine)
    too_many = _start(client, ids=list(range(1, 1002)))
    assert too_many.status_code == 422 and too_many.json()["detail"]["code"] == "too_many"
    _settle()
    assert all(len(_versions(entry_id)) == 2 for entry_id in mine) and len(_versions(theirs)) == 1


def test_ac3_ec1_the_operator_archives_everything_outside_the_trash(client, operator, site, engine):
    """MARK-36 AC-3, EC-1: "Alle Einträge neu archivieren" takes every entry of every account outside the trash; a
    member may neither see nor start it."""
    mine = _pages(site, client, 1, _list(client)["id"], prefix="betreiber")
    ben = make_account("ben")
    with new_client(ben) as other:
        theirs = _pages(site, other, 2, _list(other)["id"], prefix="ben")
        trashed = theirs.pop()
        assert other.delete(f"/api/entries/{trashed}").status_code in (200, 204)
        assert other.post("/api/rearchive/all/plan").status_code == 403
        assert other.post("/api/rearchive/all", json={}).status_code == 403
        assert other.get("/api/rearchive/queue").status_code == 403
        assert other.get("/api/rearchive/jobs").status_code == 403
    plan = client.post("/api/rearchive/all/plan").json()
    assert plan["count"] == 2
    job = _job(client.post("/api/rearchive/all", json={}))
    assert job["wide"] is True and job["total"] == 2
    _settle()
    assert len(_versions(mine[0])) == 2 and len(_versions(theirs[0])) == 2 and len(_versions(trashed)) == 1


def test_ac4_ec5_the_dialog_names_what_it_leaves_out_and_the_room(client, account, site, engine):
    """MARK-36 AC-4, EC-5: the plan counts the entries, those left out by reason (no address, home network, only from
    the browser, waiting already) and the room: the number times the mean size of a version."""
    made = _list(client)
    _a, b, c, d, e, f = _pages(site, client, 6, made["id"])
    with SessionLocal() as db:
        db.get(Entry, b).url = ""
        db.get(Entry, c).archive_state = "local"
        db.get(Entry, e).archive_due_at = utcnow()
        db.commit()
    rearchive.ONLY_BROWSER.append(lambda _db, ids: {d} & set(ids))
    try:
        plan = client.post("/api/rearchive/plan", json={"list_id": made["id"]}).json()
        _job(_start(client, ids=[f]))
        again = client.post("/api/rearchive/plan", json={"list_id": made["id"]}).json()
    finally:
        rearchive.ONLY_BROWSER.clear()
    assert plan["count"] == 2
    assert plan["skipped"] == {"no_address": 1, "home_network": 1, "browser_only": 1, "waiting": 1}
    with SessionLocal() as db:
        mean = rearchive.mean_size(db)
    assert mean > 0 and plan["bytes"] == 2 * mean
    # EC-5: waiting in another job counts as waiting, not a second time.
    assert again["count"] == 1 and again["skipped"]["waiting"] == 2


# --- Throttling (AC-5, EC-7, EC-10) ----------------------------------------------------------------------------------


def _release_all() -> None:
    with scheduler._lock:
        scheduler._running.clear()
        scheduler._running_low.clear()
        scheduler._busy_hosts.clear()


def test_ac5_half_of_the_fetches_at_most_and_everything_else_first(client, account, site, engine):
    """MARK-36 AC-5: a job takes at most half of "Abrufe gleichzeitig" (at least one); first versions, "Jetzt
    archivieren" and watchers go first."""
    made = _list(client)
    ids = _pages(site, client, 6, made["id"])
    _job(_start(client, list_id=made["id"]))
    _parallel(4)
    chosen = scheduler.pick()
    assert len(chosen) == 2 and set(chosen) <= set(ids)
    _release_all()
    _parallel(1)
    assert len(scheduler.pick()) == 1
    _release_all()
    # A new entry's first version and a watcher due come before the job.
    _parallel(2)
    site.add("https://neu.example.com/", _html("Neu"))
    new = _save(client, "https://neu.example.com/", made["id"])["id"]
    with SessionLocal() as db:
        db.add(EntryWatcher(entry_id=ids[5], spec={"kind": "any", "every": "1d"}, next_check_at=utcnow()))
        db.commit()
    first = scheduler.pick()
    assert first[:2] == [new, ids[5]] or first[:2] == [ids[5], new]
    assert len(first) == 2
    _release_all()


def test_ec10_jobs_take_turns_the_older_first(client, account, site, engine):
    """MARK-36 EC-10 (review B5): two jobs share the job's fetches in turn, the older first, never beyond the limit;
    a newer small job does not wait for the older one to end."""
    one = _list(client, "Eins")
    two = _list(client, "Zwei")
    first_ids = _pages(site, client, 2, one["id"], prefix="eins")
    second_ids = _pages(site, client, 3, two["id"], prefix="zwei")
    older = _job(_start(client, list_id=two["id"]))
    _job(_start(client, list_id=one["id"]))
    _parallel(2)
    (first,) = scheduler.pick()
    assert first in second_ids
    _release_all()
    _parallel(4)
    chosen = scheduler.pick()
    assert len(chosen) == 2 and len(set(chosen) & set(second_ids)) == 1 and len(set(chosen) & set(first_ids)) == 1
    _release_all()
    _settle()
    assert {row["state"] for row in _mine(client)} == {"done"} and _items(older["id"])


def test_ec7_a_watcher_is_not_later_with_a_big_job(client, account, site, engine):
    """MARK-36 EC-7: with a job over many entries a watcher due now is fetched in the same round."""
    made = _list(client)
    ids = _pages(site, client, 1, made["id"])
    with SessionLocal() as db:
        list_id = made["id"]
        rows = [{"list_id": list_id, "url": f"https://viele{n}.example.com/", "url_key": f"viele{n}.example.com/",
                 "host": f"viele{n}.example.com", "archive_state": "ok", "created_at": utcnow(),
                 "updated_at": utcnow(), "added_by": account.id, "alive_due_at": utcnow() + timedelta(days=1)}
                for n in range(400)]
        db.execute(insert(Entry), rows)
        db.commit()
    _job(_start(client, list_id=made["id"]))
    with SessionLocal() as db:
        db.add(EntryWatcher(entry_id=ids[0], spec={"kind": "any", "every": "1d"}, next_check_at=utcnow()))
        db.commit()
    _parallel(2)
    chosen = scheduler.pick()
    assert chosen[0] == ids[0] and len(chosen) == 2
    _release_all()


@pytest.mark.timing
def test_ec7_starting_a_job_over_ten_thousand_entries_answers_within_three_seconds(client, account):
    """MARK-36 EC-7: the plan and the start of a job over 10,000 entries answer in under 3 seconds each."""
    made = _list(client)
    with SessionLocal() as db:
        rows = [{"list_id": made["id"], "url": f"https://site{n % 300}.example.com/{n}",
                 "url_key": f"site{n % 300}.example.com/{n}", "host": f"site{n % 300}.example.com",
                 "archive_state": "ok", "created_at": utcnow(), "updated_at": utcnow(), "added_by": account.id,
                 "alive_due_at": utcnow() + timedelta(days=1)} for n in range(10_000)]
        db.execute(insert(Entry), rows)
        db.commit()
    begun = time.monotonic()
    plan = client.post("/api/rearchive/plan", json={"list_id": made["id"]})
    assert plan.status_code == 200 and plan.json()["count"] == 10_000
    assert time.monotonic() - begun < 3
    begun = time.monotonic()
    job = _job(_start(client, list_id=made["id"]))
    assert time.monotonic() - begun < 3 and job["total"] == 10_000
    begun = time.monotonic()
    assert len(scheduler.pick()) == 1
    assert time.monotonic() - begun < 3
    _release_all()


# --- Stopping, progress, retrying (AC-6, AC-7, AC-12) ----------------------------------------------------------------


def test_ac6_ac7_stopping_keeps_what_was_made_and_the_bar_says_so(client, account, operator, site, engine):
    """MARK-36 AC-6, AC-7: the bar shows "n von m"; "Abbrechen" leaves the waiting entries without a version, the
    versions made stay; the operator may stop another's job, another member may not."""
    _parallel(2)
    made = _list(client)
    ids = _pages(site, client, 4, made["id"])
    job = _job(_start(client, list_id=made["id"]))
    scheduler.run_pending()
    (bar,) = _mine(client)
    assert bar["total"] == 4 and bar["done"] == 1 and bar["state"] == "running"
    stopped = client.post(f"/api/rearchive/{job['id']}/cancel")
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["state"] == "ended" and stopped.json()["end_reason"] == "cancelled"
    assert stopped.json()["made"] == 1
    _settle()
    assert sorted(len(_versions(entry_id)) for entry_id in ids) == [1, 1, 1, 2]
    assert sorted(state for state, _reason in _items(job["id"]).values()) == ["cancelled"] * 3 + ["made"]
    # The bar of a finished job stays until it is closed.
    assert _mine(client)[0]["state"] == "ended"
    assert client.post(f"/api/rearchive/{job['id']}/close").status_code == 200
    assert _mine(client) == []
    ben = make_account("ben")
    with new_client(ben) as other:
        (theirs,) = _pages(site, other, 1, _list(other)["id"], prefix="ben")
        their_job = _job(_start(other, ids=[theirs]))
    with new_client(make_account("cleo")) as cleo:
        assert cleo.post(f"/api/rearchive/{their_job['id']}/cancel").status_code == 404
    with new_client(operator) as admin:
        assert admin.post(f"/api/rearchive/{their_job['id']}/cancel").json()["state"] == "ended"


def test_ac12_the_failed_ones_again_only_where_one_may_still_edit(client, account, site, engine):
    """MARK-36 AC-12, EC-6: a failed fetch is not repeated in the job; "Fehlgeschlagene erneut versuchen" makes a new
    job of the failed entries the person may still edit."""
    made = _list(client)
    ok, broken, gone = _pages(site, client, 3, made["id"])
    site.add("https://seite1.example.com/", b"weg", status=500)
    site.add("https://seite2.example.com/", b"weg", status=500)
    job = _job(_start(client, list_id=made["id"]))
    _settle()
    items = _items(job["id"])
    assert items[ok][0] == "made" and items[broken][0] == "failed" and items[gone][0] == "failed"
    assert items[broken][1]
    assert site.count("seite1.example.com", "/") == 2  # first version and one try in the job, not again
    (bar,) = _mine(client)
    assert bar["state"] == "done" and bar["made"] == 1 and bar["failed"] == 2
    assert client.delete(f"/api/entries/{gone}").status_code in (200, 204)
    site.add("https://seite1.example.com/", _html("Wieder da"))
    again = client.post(f"/api/rearchive/{job['id']}/retry", json={})
    assert again.status_code == 201, again.text
    new = again.json()["job"]
    assert new["total"] == 1 and new["scope"] == "retry"
    assert list(_items(new["id"])) == [broken]
    _settle()
    assert len(_versions(broken)) == 2
    assert [row["id"] for row in _mine(client)] == [new["id"]]


# --- What the fetch does (AC-8, EC-6) --------------------------------------------------------------------------------


def test_ac8_the_watchers_judge_the_jobs_fetch(client, account, site, engine):
    """MARK-36 AC-8: the job's version is judged by the entry's watchers like any other fetch; a change makes an event
    that points to the new version."""
    made = _list(client)
    site.add("https://shop.example.com/", _html("Shop", body="Alt " * 80))
    entry = _save(client, "https://shop.example.com/", made["id"], watchers=[{"kind": "any", "every": "1d"}])["id"]
    _settle()
    site.add("https://shop.example.com/", _html("Shop", body="Ganz neu " * 80))
    engine.text = "Ganz neu " * 80
    job = _job(_start(client, ids=[entry]))
    _settle(3)
    assert _items(job["id"])[entry][0] == "made"
    versions = _versions(entry)
    with SessionLocal() as db:
        events = list(db.scalars(select(WatchEvent).where(WatchEvent.entry_id == entry)))
    assert events and events[-1].version_after == versions[-1].id


def test_ac8_the_copies_follow_the_settings_of_now(client, account, site, engine, monkeypatch):
    """MARK-36 AC-8: the job's fetch asks for the copies the operator wants now (MARK-24)."""
    made = _list(client)
    (entry,) = _pages(site, client, 1, made["id"])
    asked: list[tuple[str, ...]] = []
    real = scheduler._version

    def spy(job, browser_on, copies=()):
        asked.append(tuple(copies))
        return real(job, browser_on, copies)

    monkeypatch.setattr(scheduler, "_version", spy)
    with SessionLocal() as db:
        settings_service.save(db, {"page_pdf": True, "page_html": False})
        db.commit()
    _job(_start(client, ids=[entry]))
    _settle(3)
    assert asked == [("pdf",)]


def test_ac8_the_new_versions_count_for_the_lists_keeping_and_highlights_stay(client, account, site, engine):
    """MARK-36 AC-8: the job's version counts for the list's "Fassungen aufbewahren": the oldest go (the first stays),
    a version with highlights (MARK-26) stays."""
    from datetime import timedelta as later_by

    from app.models_reading import Highlight

    made = _list(client)
    (entry,) = _pages(site, client, 1, made["id"])
    with SessionLocal() as db:
        first = db.scalar(select(Version).where(Version.entry_id == entry))
        older = [Version(entry_id=entry, created_at=first.created_at + later_by(minutes=n), reason=MANUAL,
                         folder=f"alt{n}", text="alt") for n in range(1, 11)]
        db.add_all(older)
        db.flush()
        marked = older[0].id
        db.add(Highlight(entry_id=entry, version_id=marked, start=0, end=3, quote="alt"))
        db.commit()
    assert client.put(f"/api/lists/{made['id']}/keep", json={"keep_default": "10"}).status_code == 200
    # Eleven stay: the first, the marked one beyond the limit, and the newest eight.
    assert len(_versions(entry)) == 11
    _job(_start(client, list_id=made["id"]))
    _settle(3)
    kept = [version.id for version in _versions(entry)]
    assert len(kept) == 11 and kept[0] == first.id and marked in kept
    assert older[1].id not in kept and _versions(entry)[-1].reason == MANUAL


def test_ec6_a_refusing_website_is_slowed_and_the_failure_has_its_reason(client, account, site, engine):
    """MARK-36 EC-6: a 429 is a failure of the job with its reason, counts for the website's slowing and shows under
    "Fehlgeschlagen"."""
    made = _list(client)
    (entry,) = _pages(site, client, 1, made["id"])
    site.add("https://seite0.example.com/", b"slow down", status=429)
    job = _job(_start(client, ids=[entry]))
    _settle(3)
    assert _items(job["id"])[entry] == ("failed", "http_429")
    assert scheduler.blocks("seite0.example.com") == 1
    assert _entry(entry).archive_state == "failed"


# --- The queue (AC-9, AC-10, EC-2) -----------------------------------------------------------------------------------


def test_ac9_ec2_the_queue_shows_others_by_website_only(client, operator, site, engine):
    """MARK-36 AC-9, EC-2: the sections with their numbers; another account's entry shows its website, its kind and
    its reason, never title, address or list; the operator's own with title."""
    own = _pages(site, client, 1, _list(client)["id"], prefix="eigen")
    ben = make_account("ben")
    with new_client(ben) as other:
        theirs = _pages(site, other, 3, _list(other, "Geheim")["id"], prefix="geheim")
        _job(_start(other, ids=theirs[:2]))
    with SessionLocal() as db:
        db.get(Entry, own[0]).archive_due_at = utcnow()
        failed = db.get(Entry, theirs[2])
        failed.archive_state, failed.archive_error = "failed", "http_500"
        db.commit()
    found = client.get("/api/rearchive/queue").json()
    assert found["waiting"]["count"] == 3 and found["running"]["count"] == 0 and found["failed"]["count"] == 1
    rows = found["waiting"]["rows"]
    assert rows[0]["entry_id"] == own[0] and rows[0]["kind"] == "manual" and rows[0]["title"]
    foreign = [row for row in rows if row["entry_id"] in theirs]
    assert {row["kind"] for row in foreign} == {"job"}
    for row in [*foreign, *found["failed"]["rows"]]:
        assert "title" not in row and "url" not in row and "list_id" not in row
        assert row["host"].startswith("geheim")
    assert found["failed"]["rows"][0]["reason"] == "http_500"
    assert found["checks"] == 0
    # "Mehr": the first rows only, unless more are asked for.
    assert len(client.get("/api/rearchive/queue", params={"waiting": 1}).json()["waiting"]["rows"]) == 1


def test_ac10_try_again_one_and_all(client, operator, site, engine):
    """MARK-36 AC-10: "Erneut versuchen" puts a failed entry under "Wartend" at once; "Alle erneut versuchen" makes a
    job of all failed ones, throttled like the others."""
    made = _list(client)
    a, b, c = _pages(site, client, 3, made["id"])
    with SessionLocal() as db:
        for entry_id in (a, b):
            row = db.get(Entry, entry_id)
            row.archive_state, row.archive_error = "failed", "no_answer"
        db.commit()
    assert client.post(f"/api/rearchive/queue/{a}/retry").status_code == 200
    found = client.get("/api/rearchive/queue").json()
    assert [row["entry_id"] for row in found["waiting"]["rows"]] == [a]
    assert [row["entry_id"] for row in found["failed"]["rows"]] == [b]
    assert client.post(f"/api/rearchive/queue/{c}/retry").status_code == 404
    job = _job(client.post("/api/rearchive/queue/retry", json={}))
    assert job["total"] == 1 and job["wide"] is True and list(_items(job["id"])) == [b]
    _settle()
    assert len(_versions(a)) == 2 and len(_versions(b)) == 2 and len(_versions(c)) == 1


# --- Restart, trash, full disk, accounts, backup (AC-11, EC-3, EC-4, EC-8, EC-9) -------------------------------------


def test_ac11_a_restart_goes_on_without_doubles(client, account, site, engine):
    """MARK-36 AC-11: after a restart the job goes on where it stood; what was made is not fetched again, a version cut
    short while writing is fetched again."""
    _parallel(2)
    made = _list(client)
    ids = _pages(site, client, 3, made["id"])
    job = _job(_start(client, list_id=made["id"]))
    scheduler.run_pending()
    with SessionLocal() as db:
        cut = db.scalar(select(RearchiveItem).where(RearchiveItem.job_id == job["id"],
                                                    RearchiveItem.state == "waiting"))
        cut.state = "saving"
        cut_entry = cut.entry_id
        # Written, but the restart came before the item said so: it must not be fetched again.
        written = db.scalar(select(RearchiveItem).where(RearchiveItem.job_id == job["id"],
                                                        RearchiveItem.state == "made"))
        written.state = "saving"
        written_entry = written.entry_id
        db.commit()
    scheduler.forget()  # the memory of the running process is gone
    rearchive.resume()
    assert _items(job["id"])[written_entry][0] == "made"
    _settle()
    counts = [len(_versions(entry_id)) for entry_id in ids]
    assert counts == [2, 2, 2]
    assert _items(job["id"])[cut_entry][0] == "made"


def test_ec3_an_entry_in_the_trash_or_without_right_is_skipped(client, account, site, engine):
    """MARK-36 EC-3: an entry trashed during the job, moved into a list without right or whose list was taken away,
    is skipped and counts as skipped, not as failed."""
    made = _list(client)
    a, b = _pages(site, client, 2, made["id"])
    ben = make_account("ben")
    with new_client(ben) as other:
        shared = _list(other, "Geteilt")
        (theirs,) = _pages(site, other, 1, shared["id"], prefix="ben")
    _share(shared["id"], account.id, "edit")
    job = _job(_start(client, ids=[a, b, theirs]))
    assert client.delete(f"/api/entries/{a}").status_code in (200, 204)
    with SessionLocal() as db:
        db.query(ListShare).filter(ListShare.list_id == shared["id"]).delete()
        db.commit()
    _settle()
    items = _items(job["id"])
    assert items[a] == ("skipped", "gone") and items[theirs] == ("skipped", "no_right") and items[b][0] == "made"
    (bar,) = _mine(client)
    assert bar["skipped"] == 2 and bar["failed"] == 0 and bar["made"] == 1


def test_ec4_a_full_disk_holds_the_job_and_it_goes_on_by_itself(client, account, site, engine, monkeypatch):
    """MARK-36 EC-4: with the data folder full the job waits ("Angehalten: Speicher voll"), stopping works, and with
    room again it goes on by itself."""
    made = _list(client)
    ids = _pages(site, client, 2, made["id"])
    job = _job(_start(client, list_id=made["id"]))
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: True)
    _settle(3)
    (bar,) = _mine(client)
    assert bar["paused"] is True and bar["done"] == 0
    assert all(len(_versions(entry_id)) == 1 for entry_id in ids)
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: False)
    _settle()
    assert _mine(client)[0]["made"] == 2
    second = _job(_start(client, list_id=made["id"]))
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: True)
    assert client.post(f"/api/rearchive/{second['id']}/cancel").json()["state"] == "ended"
    assert job["id"] != second["id"]


def test_ec4_a_disk_full_while_writing_puts_the_entry_back(client, account, site, engine, monkeypatch):
    """MARK-36 EC-4: the disk runs full while the version is written: the entry waits again, it does not fail."""
    made = _list(client)
    (entry,) = _pages(site, client, 1, made["id"])
    job = _job(_start(client, ids=[entry]))
    from app.services import archive

    def full(*_args, **_kwargs):
        raise archive.Full

    monkeypatch.setattr(archive, "write", full)
    scheduler.run_pending()
    assert _items(job["id"])[entry][0] == "waiting"


def test_ec8_a_blocked_starter_ends_the_job_and_the_operators_job_skips_blocked_accounts(client, operator, site,
                                                                                          engine):
    """MARK-36 EC-8: blocking the account that started a job ends it like "Abbrechen"; the operator's job over all
    entries goes on and skips the blocked account's entries."""
    mine = _pages(site, client, 1, _list(client)["id"], prefix="betreiber")
    ben = make_account("ben")
    with new_client(ben) as other:
        theirs = _pages(site, other, 2, _list(other)["id"], prefix="ben")
        their_job = _job(_start(other, ids=theirs[:1]))
    wide = _job(client.post("/api/rearchive/all", json={}))
    answer = client.post(f"/api/accounts/{ben.id}/block", json={"current_password": PASSWORD})
    assert answer.status_code == 204, answer.text
    with SessionLocal() as db:
        ended = db.get(RearchiveJob, their_job["id"])
        assert ended.state == "ended" and ended.end_reason == "account"
    _settle()
    items = _items(wide["id"])
    assert items[mine[0]][0] == "made"
    assert theirs[0] not in items  # waiting in the account's own job at the start (EC-5)
    assert items[theirs[1]] == ("skipped", "no_right")


def test_ec9_a_restored_backup_ends_its_running_jobs(client, account, site, engine):
    """MARK-36 EC-9: after restoring a backup its running jobs count as ended ("unterbrochen durch Wiederherstellen")
    and fetch nothing."""
    made = _list(client)
    ids = _pages(site, client, 2, made["id"])
    job = _job(_start(client, list_id=made["id"]))
    connection = sqlite3.connect(db_module.engine.url.database)
    try:
        rearchive._after_restore(connection, None)
        connection.commit()
    finally:
        connection.close()
    (bar,) = _mine(client)
    assert bar["state"] == "ended" and bar["end_reason"] == "restored"
    _settle()
    assert all(len(_versions(entry_id)) == 1 for entry_id in ids)
    assert {state for state, _reason in _items(job["id"]).values()} == {"cancelled"}


def test_ec8_purging_an_account_takes_its_jobs(client, account, site, engine):
    """MARK-36 EC-8: an account removed for good takes its jobs with it."""
    from app.services import account_cleanup

    made = _list(client)
    ids = _pages(site, client, 1, made["id"])
    _job(_start(client, ids=ids))
    with SessionLocal() as db:
        account_cleanup.account_purged(db, account.id)
        db.commit()
        assert db.scalar(select(RearchiveJob)) is None


def test_the_jobs_card_names_the_starter(client, operator, site, engine):
    """MARK-36 screens: the operator's card lists every running job with its starter and its list only when he sees
    it."""
    ben = make_account("ben")
    with new_client(ben) as other:
        secret = _list(other, "Geheim")
        _pages(site, other, 1, secret["id"], prefix="ben")
        _job(_start(other, list_id=secret["id"]))
    (row,) = client.get("/api/rearchive/jobs").json()["jobs"]
    assert row["starter"]["id"] == ben.id and row["list"] is None and row["mine"] is False
    with SessionLocal() as db:
        assert db.get(Account, ben.id) is not None and db.get(BookmarkList, secret["id"]) is not None


# --- After the review ------------------------------------------------------------------------------------------------


def _watch(entry_id: int, seconds: int) -> None:
    with SessionLocal() as db:
        db.add(EntryWatcher(entry_id=entry_id, spec={"kind": "any", "every": "1d"},
                            next_check_at=utcnow() + timedelta(seconds=seconds)))
        db.commit()


def _same_site(site: Site, client, list_id: int, host: str, paths: tuple[str, ...]) -> list[int]:
    made = []
    for path in paths:
        url = f"https://{host}/{path}"
        site.add(url, _html(path))
        made.append(_save(client, url, list_id)["id"])
    _settle()
    return made


def test_review_b1_ec7_no_jobs_fetch_on_a_website_whose_watcher_falls_due_within_the_gap(client, account, site,
                                                                                        engine):
    """MARK-36 EC-7 (review B1): a job's fetch keeps clear of a website where a watcher falls due within "Abstand je
    Website" (30 s), so the watcher is not held up by the website's gap after the job's fetch."""
    made = _list(client)
    a, b = _same_site(site, client, made["id"], "gleich.example.com", ("a", "b"))
    (other,) = _pages(site, client, 1, made["id"], prefix="anders")
    _job(_start(client, ids=[a, other]))
    _watch(b, 20)
    _parallel(4)
    assert scheduler.pick() == [other]
    _release_all()
    _later(60)
    # The watcher had its turn; now the job's fetch on that website may come.
    assert b in scheduler.pick()
    _release_all()


def test_review_b1_ec7_a_running_jobs_fetch_and_the_last_free_place(client, account, site, engine):
    """MARK-36 EC-7 (review B1): with a job's fetch running a watcher due waits at most for that fetch (the only place
    with "Abrufe gleichzeitig" 1); a job's fetch never takes the last free place while a watcher falls due soon."""
    made = _list(client)
    ids = _pages(site, client, 4, made["id"])
    (watched,) = _pages(site, client, 1, made["id"], prefix="wacht")
    _job(_start(client, ids=ids))
    _parallel(1)
    (running,) = scheduler.pick()
    assert running in ids
    _watch(watched, 0)
    assert scheduler.pick() == []  # the job's fetch still runs: the watcher waits for it, no longer
    _release_all()
    assert scheduler.pick() == [watched]
    _release_all()
    # "Abrufe gleichzeitig" 4: a job's fetch and two others run; one place is left, a watcher falls due in 20 s.
    with SessionLocal() as db:
        for row in db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == watched)):
            row.next_check_at = utcnow() + timedelta(seconds=20)
        db.commit()
    _parallel(4)
    with scheduler._lock:
        scheduler._running.update({running, 9001, 9002})
        scheduler._running_low.add(running)
    assert scheduler.pick() == []
    _release_all()
    # Without a watcher coming the job may take that place.
    with SessionLocal() as db:
        db.query(EntryWatcher).filter(EntryWatcher.entry_id == watched).delete()
        db.commit()
    with scheduler._lock:
        scheduler._running.update({running, 9001, 9002})
        scheduler._running_low.add(running)
    assert len(scheduler.pick()) == 1
    _release_all()


def test_review_b6_ec6_a_refusing_website_ends_the_jobs_other_entries_of_it(client, account, site, engine):
    """MARK-36 EC-6 (review B6): after a 403 or 429 the job's other entries of that website fail at once with
    "blocked" instead of waiting out the website's growing pause; other websites go on."""
    made = _list(client)
    a, b, c = _same_site(site, client, made["id"], "sperrt.example.com", ("a", "b", "c"))
    (other,) = _pages(site, client, 1, made["id"], prefix="frei")
    site.add("https://sperrt.example.com/a", b"slow down", status=429)
    job = _job(_start(client, ids=[a, b, c, other]))
    _settle(3)
    items = _items(job["id"])
    assert items == {a: ("failed", "http_429"), b: ("failed", "blocked"), c: ("failed", "blocked"),
                     other: ("made", "")}
    assert site.count("sperrt.example.com", "/b") == 1  # its first version only
    assert (_entry(b).archive_state, _entry(b).archive_error) == ("failed", "blocked")
    (bar,) = _mine(client)
    assert bar["state"] == "done" and bar["failed"] == 3 and bar["made"] == 1


def test_review_b3_ac10_failed_shows_no_entry_of_a_blocked_account(client, operator, site, engine):
    """MARK-36 AC-10 (review B3): "Fehlgeschlagen" leaves out the entries of a blocked account; "Erneut versuchen"
    on one answers 404 instead of fetching it."""
    ben = make_account("ben")
    with new_client(ben) as other:
        (theirs,) = _pages(site, other, 1, _list(other, "Ben")["id"], prefix="ben")
    with SessionLocal() as db:
        row = db.get(Entry, theirs)
        row.archive_state, row.archive_error = "failed", "http_500"
        db.commit()
    assert client.get("/api/rearchive/queue").json()["failed"]["count"] == 1
    with SessionLocal() as db:
        db.get(Account, ben.id).blocked_at = utcnow()
        db.commit()
    found = client.get("/api/rearchive/queue").json()
    assert found["failed"]["count"] == 0 and found["failed"]["rows"] == []
    assert client.post(f"/api/rearchive/queue/{theirs}/retry").status_code == 404
    assert _entry(theirs).archive_due_at is None


def test_review_b4_ec1_a_reader_of_the_list_gets_403_a_stranger_404(client, account, site, engine):
    """MARK-36 EC-1 (review B4): someone with "Lesen" on the job's list may not stop it (403); a stranger learns
    nothing of it (404)."""
    made = _list(client)
    _pages(site, client, 1, made["id"])
    job = _job(_start(client, list_id=made["id"]))
    ben = make_account("ben")
    _share(made["id"], ben.id, "read")
    with new_client(ben) as reader:
        refused = reader.post(f"/api/rearchive/{job['id']}/cancel")
        assert refused.status_code == 403 and refused.json()["detail"]["code"] == "not_starter"
    with new_client(make_account("cleo")) as stranger:
        assert stranger.post(f"/api/rearchive/{job['id']}/cancel").status_code == 404
    assert _mine(client)[0]["state"] == "running"


def test_review_b2_ac12_retry_only_while_the_share_still_allows_editing(client, account, site, engine):
    """MARK-36 AC-12 (review B2): "Fehlgeschlagene erneut versuchen" after the share was taken back makes no job; the
    entry counts as without right."""
    ben = make_account("ben")
    with new_client(ben) as other:
        shared = _list(other, "Geteilt")
        (theirs,) = _pages(site, other, 1, shared["id"], prefix="geteilt")
    _share(shared["id"], account.id, "edit")
    site.add("https://geteilt0.example.com/", b"weg", status=500)
    job = _job(_start(client, list_id=shared["id"]))
    _settle()
    assert _items(job["id"])[theirs][0] == "failed"
    with SessionLocal() as db:
        db.query(ListShare).filter(ListShare.list_id == shared["id"]).delete()
        db.commit()
    again = client.post(f"/api/rearchive/{job['id']}/retry", json={})
    assert again.status_code == 201 and again.json()["job"] is None
    with SessionLocal() as db:
        assert db.scalar(select(RearchiveJob.id).where(RearchiveJob.source_id == job["id"])) is None


def test_review_b2_ac1_a_sublist_without_a_share_of_its_own_stays_out(client, account, site, engine):
    """MARK-36 AC-1 (review B2): a shared list's sublist the account may not edit stays out of the job."""
    ben = make_account("ben")
    with new_client(ben) as other:
        top = _list(other, "Oben")
        below = _list(other, "Unten", parent_id=top["id"])
        _pages(site, other, 1, top["id"], prefix="oben")
        _pages(site, other, 1, below["id"], prefix="unten")
    _share(top["id"], account.id, "edit")
    plan = client.post("/api/rearchive/plan", json={"list_id": top["id"], "sublists": True}).json()
    assert plan["count"] == 1 and plan["has_sublists"] is False
    assert _job(_start(client, list_id=top["id"], sublists=True))["total"] == 1


def test_review_b2_ac6_stopping_while_a_fetch_runs_lets_it_end_normally(client, account, site, engine, monkeypatch):
    """MARK-36 AC-6 (review B2): "Abbrechen" while an entry is being fetched: that fetch ends normally with its
    version, the waiting ones are cancelled."""
    from app.services import fetcher

    _parallel(1)
    made = _list(client)
    ids = _pages(site, client, 3, made["id"])
    job = _job(_start(client, ids=ids))
    real = fetcher.fetch
    stopped: list[int] = []

    def fetch(*args, **kwargs):
        if not stopped:
            stopped.append(client.post(f"/api/rearchive/{job['id']}/cancel").status_code)
        return real(*args, **kwargs)

    monkeypatch.setattr(fetcher, "fetch", fetch)
    _settle()
    assert stopped == [200]
    states = sorted(state for state, _reason in _items(job["id"]).values())
    assert states == ["cancelled", "cancelled", "made"]
    assert sorted(len(_versions(entry_id)) for entry_id in ids) == [1, 1, 2]


def test_review_b2_ec4_a_full_disk_asks_for_no_fetch_at_all(client, account, site, engine, monkeypatch):
    """MARK-36 EC-4 (review B2): with the data folder full the job's duty names nothing due, so no place of a round
    goes to a fetch that would be refused."""
    made = _list(client)
    _pages(site, client, 2, made["id"])
    _job(_start(client, list_id=made["id"]))
    duty = next(each for each in scheduler.DUTIES if each.name == "rearchive")
    with SessionLocal() as db:
        assert len(duty.due(db, utcnow())) == 2
    monkeypatch.setattr(check_keep, "archiving_paused", lambda: True)
    with SessionLocal() as db:
        assert duty.due(db, utcnow()) == []


def test_review_b7_ac9_a_later_retry_of_the_first_copy_is_not_running_now(client, operator, site, engine):
    """MARK-36 AC-9 (review B7): an entry fetched for a watcher while its first copy is tried again only in hours
    does not stand under "Läuft"."""
    (entry,) = _pages(site, client, 1, _list(client)["id"])
    with SessionLocal() as db:
        row = db.get(Entry, entry)
        row.archive_due_at = utcnow() + timedelta(hours=3)
        row.running_since = utcnow()
        db.commit()
    assert client.get("/api/rearchive/queue").json()["running"]["count"] == 0
    with SessionLocal() as db:
        db.get(Entry, entry).archive_due_at = utcnow()
        db.commit()
    assert client.get("/api/rearchive/queue").json()["running"]["count"] == 1
