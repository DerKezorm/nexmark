"""MARK-30 RSS in both directions: subscribing to RSS 2.0, RSS 1.0 and Atom feeds into a list (check, first 20, only
new ones, no doubles, the origin, states, pausing, the beat with a moved clock, the home network, limits, redirects,
the extension's key, export and import), and the RSS and Atom feeds of a list's link for guests. The page's side is
``mark30.test.tsx``."""

from __future__ import annotations

import html
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from xml.etree import ElementTree

import pytest
from sqlalchemy import select

from app import clock, guest_host
from app.db import SessionLocal
from app.models import Account
from app.models_entries import Entry
from app.models_feeds import Feed
from app.services import feeds

from .conftest import make_account, new_client
from .test_mark4 import Site, _list, _save, make_site
from .test_mark12 import _guest, _link, _open
from .test_mark13 import _connect, _ext
from .test_mark15 import _read, _run
from .test_mark16 import _file, _made, _manifest
from .test_mark26 import _share

RSS = "application/rss+xml"
ATOM = "application/atom+xml"


def _rss(items: list[tuple[str, str]], title: str = "Bastelblog", extra: str = "") -> bytes:
    """Newest first, each with a date one hour older than the one before."""
    newest = datetime(2026, 12, 13, 23, tzinfo=UTC)
    rows = "".join(
        f"<item><title>{name}</title><link>{link}</link>"
        f"<pubDate>{format_datetime(newest - timedelta(hours=number))}</pubDate></item>"
        for number, (name, link) in enumerate(items))
    return (f'<?xml version="1.0"?><rss version="2.0"><channel><title>{title}</title>{extra}{rows}'
            f"</channel></rss>").encode()


def _articles(count: int, start: int = 0) -> list[tuple[str, str]]:
    return [(f"Artikel {number}", f"https://blog.example.com/a/{number}") for number in range(start + count, start, -1)]


@pytest.fixture
def site() -> Site:
    return make_site()


def _check(client, url: str):
    return client.post("/api/feeds/check", json={"url": url})


def _subscribe(client, url: str, list_id: int, every: int = 6, name: str = "Bastelblog") -> dict:
    answer = client.post("/api/feeds", json={"url": url, "list_id": list_id, "every": every, "name": name})
    assert answer.status_code == 201, answer.text
    return answer.json()


def _in(list_id: int, trash: bool = False) -> list[Entry]:
    with SessionLocal() as db:
        query = select(Entry).where(Entry.list_id == list_id).order_by(Entry.id)
        if not trash:
            query = query.where(Entry.deleted_at.is_(None))
        rows = list(db.scalars(query))
        for row in rows:
            db.expunge(row)
        return rows


def _feed(feed_id: int) -> Feed:
    with SessionLocal() as db:
        row = db.get(Feed, feed_id)
        assert row is not None
        db.expunge(row)
        return row


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


# --- Subscribing (AC-1 to AC-6) -------------------------------------------------------------------------------------


def test_ac1_the_address_of_a_feed_or_a_page_naming_one_shows_title_and_count(client, account, site):
    """MARK-30 AC-1: a feed's address, or a page with a feed in its head, answers the feed's title and number of
    articles; another page, a missing page, a broken feed refuse with their reason."""
    site.add("https://blog.example.com/feed.xml", _rss(_articles(7)), kind=RSS)
    site.add("https://blog.example.com/", b'<html><head><title>Blog</title><link rel="alternate" '
             b'type="application/rss+xml" title="Alles" href="/feed.xml"></head><body>Hallo</body></html>')
    site.add("https://plain.example.com/", b"<html><head><title>Nichts</title></head><body>x</body></html>")
    direct = _check(client, "https://blog.example.com/feed.xml")
    assert direct.status_code == 200, direct.text
    assert direct.json() == {"url": "https://blog.example.com/feed.xml", "title": "Bastelblog", "count": 7}
    via_page = _check(client, "https://blog.example.com/").json()
    assert via_page["url"] == "https://blog.example.com/feed.xml" and via_page["count"] == 7
    assert _code(_check(client, "https://plain.example.com/")) == "feed_not_feed"
    assert _code(_check(client, "https://blog.example.com/fehlt.xml")) == "feed_no_answer"
    assert _code(_check(client, "javascript:alert(1)")) == "not_web_address"


def test_ac2_ac3_the_first_pull_takes_the_newest_20_as_entries_from_the_feed(client, account, site):
    """MARK-30 AC-2, AC-3: subscribing pulls at once: the newest 20 articles become entries with title and address,
    the list's default watchers and the origin "Aus dem Feed <Name>"; they are found by the search; later pulls take
    only articles that were not there, never the older ones."""
    lst = _list(client, "Lesen", watch_defaults=[{"kind": "any", "every": "1d"}])
    site.add("https://blog.example.com/feed.xml", _rss(_articles(30)), kind=RSS)
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"])
    assert feed["state"] == "ok" and feed["new_last"] == 20 and feed["list"]["id"] == lst["id"]
    made = _in(lst["id"])
    assert len(made) == 20
    assert {row.url for row in made} == {f"https://blog.example.com/a/{number}" for number in range(11, 31)}
    one = next(row for row in made if row.url.endswith("/a/30"))
    assert one.own_title == "Artikel 30"
    assert one.added_via["feed"] == "Bastelblog"
    detail = client.get(f"/api/entries/{one.id}").json()
    assert detail["added_via"]["feed"] == "Bastelblog"
    assert [watcher["kind"] for watcher in detail["watchers"]] == ["any"]
    found = client.get("/api/search", params={"q": '"Artikel 30"'}).json()
    assert [item["entry"]["id"] for item in found["items"]] == [one.id]
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2, 30) + _articles(30)), kind=RSS)
    clock.shift(timedelta(hours=7))
    assert feeds.run_due() == 2
    assert len(_in(lst["id"])) == 22


def test_ac2_the_first_pull_that_gets_through_takes_20_also_after_failed_ones(client, account, site):
    """MARK-30 AC-2 (finding B1): a feed whose first pulls fail still takes only the newest 20 when it answers."""
    from app.models_feeds import Feed

    lst = _list(client, "Lesen")
    site.add("https://later.example.com/feed.xml", b"", status=503)
    with SessionLocal() as db:
        row = Feed(account_id=account.id, list_id=lst["id"], url="https://later.example.com/feed.xml", name="Später")
        db.add(row)
        db.commit()
        feed_id = row.id
    assert feeds.pull(feed_id) == 0
    with SessionLocal() as db:
        assert db.get(Feed, feed_id).checked_at is not None
    site.add("https://later.example.com/feed.xml", _rss(_articles(60)), kind=RSS)
    assert feeds.pull(feed_id) == 20
    assert len(_in(lst["id"])) == 20


def test_ac4_no_second_entry_for_an_address_in_the_list_or_its_trash_and_a_deleted_one_never_comes_back(
        client, account, site):
    """MARK-30 AC-4: an article whose address is in the list already, also in the trash, makes no entry; one the
    feed made and that was deleted, even emptied from the trash, does not come back."""
    lst = _list(client, "Lesen")
    kept = _save(client, "https://blog.example.com/a/3?utm_source=rss", lst["id"])
    binned = _save(client, "https://blog.example.com/a/2", lst["id"])
    assert client.delete(f"/api/entries/{binned['id']}").status_code in (200, 204)
    site.add("https://blog.example.com/feed.xml", _rss(_articles(3)), kind=RSS)
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"])
    assert feed["new_last"] == 1
    rows = _in(lst["id"], trash=True)
    assert sorted(row.url for row in rows) == sorted([kept["url"], binned["url"], "https://blog.example.com/a/1"])
    made = next(row for row in rows if row.url.endswith("/a/1"))
    assert client.delete(f"/api/entries/{made.id}").status_code in (200, 204)
    with SessionLocal() as db:
        db.delete(db.get(Entry, made.id))
        db.commit()
    assert client.post(f"/api/feeds/{feed['id']}/pull").json()["new_last"] == 0
    assert not any(row.url.endswith("/a/1") for row in _in(lst["id"], trash=True))


def test_ac5_ac6_the_card_shows_each_state_and_a_feed_is_changed_paused_and_dropped(client, account, site):
    """MARK-30 AC-5, AC-6: the list of feeds names list, beat, state, last check and new ones; name, list and beat
    change; a paused feed is not pulled, going on pulls it; unsubscribing leaves its entries."""
    lst, other = _list(client, "Lesen"), _list(client, "Später")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(3)), kind=RSS)
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"], every=1)
    shown = client.get("/api/feeds").json()["items"]
    assert [(row["name"], row["list"]["name"], row["every"], row["state"], row["new_last"]) for row in shown] \
        == [("Bastelblog", "Lesen", 1, "ok", 3)]
    assert shown[0]["checked_at"] is not None
    changed = client.patch(f"/api/feeds/{feed['id']}", json={"name": "Blog", "list_id": other["id"], "every": 24})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["name"], changed.json()["list"]["id"], changed.json()["every"]) == ("Blog", other["id"], 24)
    assert _code(client.patch(f"/api/feeds/{feed['id']}", json={"every": 2})) == "invalid_input"
    assert client.patch(f"/api/feeds/{feed['id']}", json={"paused": True}).json()["paused"] is True
    site.add("https://blog.example.com/feed.xml", _rss(_articles(1, 3) + _articles(3)), kind=RSS)
    clock.shift(timedelta(days=2))
    assert feeds.run_due() == 0
    assert client.patch(f"/api/feeds/{feed['id']}", json={"paused": False}).json()["paused"] is False
    assert feeds.run_due() == 1 and len(_in(other["id"])) == 1
    assert client.delete(f"/api/feeds/{feed['id']}").status_code == 204
    assert client.get("/api/feeds").json()["items"] == []
    assert len(_in(lst["id"])) == 3 and len(_in(other["id"])) == 1
    assert client.post("/api/feeds", json={"url": "https://blog.example.com/feed.xml", "list_id": lst["id"],
                                           "every": 6}).status_code == 201
    assert _code(client.post("/api/feeds", json={"url": "https://blog.example.com/feed.xml", "list_id": lst["id"],
                                                 "every": 6})) == "feed_exists"


def test_ac1_only_a_list_one_may_add_to(client, account, site):
    """MARK-30 AC-1: a list shared for reading is no target; another account's feeds are not reachable."""
    anna = make_account("anna")
    with new_client(anna) as anna_client:
        hers = _list(anna_client, "Annas")
        _share(anna_client, hers["id"], account.id, "read")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    assert _code(client.post("/api/feeds", json={"url": "https://blog.example.com/feed.xml", "list_id": hers["id"],
                                                 "every": 6})) == "read_only"
    mine = _subscribe(client, "https://blog.example.com/feed.xml", _list(client, "Lesen")["id"])
    with new_client(anna) as anna_client:
        assert anna_client.patch(f"/api/feeds/{mine['id']}", json={"paused": True}).status_code == 404
        assert anna_client.get("/api/feeds").json()["items"] == []


def test_formats_rss1_and_atom_and_ec4_addresses(client, account, site):
    """MARK-30 AC-1, EC-4: RSS 1.0 and Atom read like RSS 2.0; an article without an address or with one that is no
    web address stays out, a relative one is resolved at the address of the feed."""
    atom = (b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Atomblog</title>'
            b'<entry><title>Relativ</title><link href="../posts/1"/><updated>2026-12-13T10:00:00Z</updated></entry>'
            b'<entry><title>Skript</title><link href="javascript:alert(1)"/><updated>2026-12-13T09:00:00Z</updated>'
            b'</entry><entry><title>Mail</title><link href="mailto:a@example.com"/></entry>'
            b"<entry><title>Ohne</title></entry></feed>")
    rdf = (b'<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
           b'xmlns="http://purl.org/rss/1.0/"><channel rdf:about="x"><title>Alt</title></channel>'
           b'<item rdf:about="https://old.example.com/1"><title>Eins</title><link>https://old.example.com/1</link>'
           b"</item></rdf:RDF>")
    site.add("https://atom.example.com/feeds/all.atom", atom, kind=ATOM)
    site.add("https://old.example.com/index.rdf", rdf, kind="application/rdf+xml")
    assert _check(client, "https://atom.example.com/feeds/all.atom").json()["count"] == 1
    assert _check(client, "https://old.example.com/index.rdf").json() == {
        "url": "https://old.example.com/index.rdf", "title": "Alt", "count": 1}
    lst = _list(client, "Lesen")
    _subscribe(client, "https://atom.example.com/feeds/all.atom", lst["id"])
    assert [(row.url, row.own_title) for row in _in(lst["id"])] == [("https://atom.example.com/posts/1", "Relativ")]


# --- Edge cases -----------------------------------------------------------------------------------------------------


def test_ec1_a_feed_in_the_home_network_is_refused_also_after_a_redirect(client, account, site):
    """MARK-30 EC-1: with home addresses not allowed, a feed in the home network, or one redirecting there, is refused
    with "Seite im Heimnetz", when subscribing and when pulled."""
    site.add("https://nas.intern.example/feed.xml", _rss(_articles(2)), kind=RSS)
    site.add("https://blog.example.com/feed.xml", b"", 302, location="https://nas.intern.example/feed.xml")
    assert _code(_check(client, "https://nas.intern.example/feed.xml")) == "feed_home"
    assert _code(_check(client, "https://blog.example.com/feed.xml")) == "feed_home"
    lst = _list(client, "Lesen")
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"])
    assert (feed["state"], feed["error"]) == ("error", "home") and _in(lst["id"]) == []


def test_ec2_too_big_entities_and_broken_xml_make_nothing_and_five_failures_slow_it_to_daily(client, account, site):
    """MARK-30 EC-2: over 5 MB "Feed zu groß", a declared entity or broken XML "Kein gültiger Feed", nothing made;
    after 5 failures in a row the feed is pulled daily, and an answer brings the beat back."""
    bomb = (b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]>'
            b"<rss><channel><title>&b;</title><item><title>x</title><link>https://e.example.com/1</link></item>"
            b"</channel></rss>")
    site.add("https://bomb.example.com/feed.xml", bomb, kind=RSS)
    site.add("https://broken.example.com/feed.xml", b"<rss><channel><title>x</channel>", kind=RSS)
    site.add("https://big.example.com/feed.xml", b"<rss>" + b" " * (feeds.FEED_MOST + 10) + b"</rss>", kind=RSS)
    assert _code(_check(client, "https://bomb.example.com/feed.xml")) == "feed_not_feed"
    assert _code(_check(client, "https://broken.example.com/feed.xml")) == "feed_not_feed"
    assert _code(_check(client, "https://big.example.com/feed.xml")) == "feed_too_big"
    lst = _list(client, "Lesen")
    feed = _subscribe(client, "https://bomb.example.com/feed.xml", lst["id"], every=1)
    assert feed["error"] == "not_feed" and _in(lst["id"]) == []
    for _round in range(4):
        clock.shift(timedelta(hours=1, minutes=1))
        feeds.run_due()
    row = _feed(feed["id"])
    assert row.failures == 5 and row.next_at - row.checked_at == timedelta(hours=24)
    site.add("https://bomb.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    clock.shift(timedelta(hours=2))
    assert feeds.run_due() == 0
    clock.shift(timedelta(hours=23))
    assert feeds.run_due() == 2
    row = _feed(feed["id"])
    assert (row.failures, row.state) == (0, "ok") and row.next_at - row.checked_at == timedelta(hours=1)


def test_ec3_a_list_in_the_trash_or_out_of_reach_makes_nothing_and_it_runs_on_once_back(client, account, site):
    """MARK-30 EC-3: the list in the trash: nothing made, "Liste gibt es nicht mehr"; back from the trash it runs on.
    A shared list whose "Bearbeiten" was taken: "Kein Recht mehr auf die Liste"."""
    lst = _list(client, "Lesen")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    _subscribe(client, "https://blog.example.com/feed.xml", lst["id"], every=1)
    assert client.delete(f"/api/lists/{lst['id']}").status_code in (200, 204)
    site.add("https://blog.example.com/feed.xml", _rss(_articles(1, 2) + _articles(2)), kind=RSS)
    clock.shift(timedelta(hours=2))
    feeds.run_due()
    shown = client.get("/api/feeds").json()["items"][0]
    assert (shown["state"], shown["error"]) == ("error", "list_gone")
    assert client.post(f"/api/lists/trash/{lst['id']}/restore").status_code == 200
    clock.shift(timedelta(hours=2))
    assert feeds.run_due() == 1
    anna = make_account("anna")
    with new_client(anna) as anna_client:
        hers = _list(anna_client, "Annas")
        _share(anna_client, hers["id"], account.id, "edit")
        theirs = _subscribe(client, "https://blog.example.com/feed.xml?x=1", hers["id"], every=1)
        _share(anna_client, hers["id"], account.id, "read")
    clock.shift(timedelta(hours=2))
    feeds.run_due()
    assert _feed(theirs["id"]).error == "no_right"


def test_ec5_a_later_pull_takes_at_most_the_newest_100_and_the_rest_never_follows(client, account, site):
    """MARK-30 EC-5: 1,000 new articles at once: one pull makes the newest 100, the others are not fetched later."""
    lst = _list(client, "Lesen")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(1)), kind=RSS)
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"], every=1)
    site.add("https://blog.example.com/feed.xml", _rss(_articles(1000, 1) + _articles(1)), kind=RSS)
    clock.shift(timedelta(hours=1, minutes=1))
    assert feeds.run_due() == 100
    urls = {row.url for row in _in(lst["id"])}
    assert "https://blog.example.com/a/1001" in urls and "https://blog.example.com/a/902" in urls
    assert "https://blog.example.com/a/901" not in urls
    clock.shift(timedelta(hours=1, minutes=1))
    assert feeds.run_due() == 0
    assert _feed(feed["id"]).new_last == 0


def test_ec6_after_the_server_was_off_each_feed_pulls_once(client, account, site):
    """MARK-30 EC-6: a week off: the feed pulls once, not once for each beat it missed, and is due an hour later."""
    lst = _list(client, "Lesen")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    feed = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"], every=1)
    clock.shift(timedelta(days=7))
    assert feeds.due() == [feed["id"]]
    feeds.run_due()
    assert feeds.due() == []
    row = _feed(feed["id"])
    assert row.next_at - row.checked_at == timedelta(hours=1)


def test_ec7_a_blocked_account_rests_and_a_deleted_one_takes_its_feeds(client, account, site):
    """MARK-30 EC-7: the feeds of a blocked account are not pulled; when the account goes for good, so do they."""
    anna = make_account("anna")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    with new_client(anna) as anna_client:
        feed = _subscribe(anna_client, "https://blog.example.com/feed.xml", _list(anna_client, "Lesen")["id"],
                          every=1)
    with SessionLocal() as db:
        db.get(Account, anna.id).blocked_at = clock.now()
        db.commit()
    clock.shift(timedelta(hours=2))
    assert feeds.due() == []
    assert feeds.pull(feed["id"]) == 0
    with SessionLocal() as db:
        db.delete(db.get(Account, anna.id))
        db.commit()
        assert db.get(Feed, feed["id"]) is None


def test_ec8_the_key_of_the_extension_subscribes_but_never_sees_the_feeds(client, account, site):
    """MARK-30 EC-8, AC-7: the extension's key checks and subscribes the page's feed; listing, changing, pulling and
    unsubscribing stay closed to it."""
    lst = _list(client, "Lesen")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    token, _info = _connect(client)
    ext = _ext(token)
    assert ext.post("/api/feeds/check", json={"url": "https://blog.example.com/feed.xml"}).status_code == 200
    made = ext.post("/api/feeds", json={"url": "https://blog.example.com/feed.xml", "list_id": lst["id"],
                                        "every": 24, "name": "Bastelblog"})
    assert made.status_code == 201, made.text
    for method, path in (("GET", "/api/feeds"), ("PATCH", f"/api/feeds/{made.json()['id']}"),
                         ("POST", f"/api/feeds/{made.json()['id']}/pull"),
                         ("DELETE", f"/api/feeds/{made.json()['id']}")):
        answer = ext.request(method, path, json={} if method == "PATCH" else None)
        assert answer.status_code == 403 and _code(answer) == "extension_scope", (method, path)


def test_ec11_a_permanent_redirect_moves_the_address_a_passing_one_does_not(client, account, site):
    """MARK-30 EC-11: 301 or 308: the feed keeps the new address; 302: it stays."""
    site.add("https://blog.example.com/feed.xml", b"", 301, location="https://neu.example.com/feed.xml")
    site.add("https://neu.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    site.add("https://kurz.example.com/feed.xml", b"", 302, location="https://neu.example.com/feed.xml")
    lst = _list(client, "Lesen")
    moved = _subscribe(client, "https://blog.example.com/feed.xml", lst["id"])
    passing = _subscribe(client, "https://kurz.example.com/feed.xml", _list(client, "Später")["id"])
    assert moved["url"] == "https://neu.example.com/feed.xml"
    assert passing["url"] == "https://kurz.example.com/feed.xml"


# --- The feeds of a link for guests (AC-8, AC-9, EC-9, EC-10) -------------------------------------------------------


def test_ac8_ec10_rss_and_atom_of_a_guest_link_are_valid_xml_with_the_newest_50(client, account):
    """MARK-30 AC-8, EC-10: the guest link's list as RSS 2.0 and Atom: its name, the newest 50 entries with title,
    address and date; the note only with "Notizen zeigen"; "<", "&" and control characters make valid XML; the
    guest page names both addresses."""
    lst = _list(client, "Tipps <&> \x07")
    for number in range(52):
        _save(client, f"https://example.com/{number}", lst["id"], title=f"Tipp {number} <b>&amp;</b> \x01",
              note="Größe <M> & mehr")
    token = _link(client, lst["id"])
    guest = _guest()
    rss = guest.get(f"/g/{token}/rss")
    assert rss.status_code == 200 and rss.headers["content-type"].startswith("application/rss+xml")
    tree = ElementTree.fromstring(rss.content)
    channel = tree.find("channel")
    # EC-10: readers take an RSS title as HTML, so it stands there escaped once more: no markup ever comes of it.
    assert channel.findtext("title") == "Tipps &lt;&amp;&gt; "
    items = channel.findall("item")
    assert len(items) == 50
    assert items[0].findtext("title") == "Tipp 51 &lt;b&gt;&amp;amp;&lt;/b&gt; "
    assert html.unescape(items[0].findtext("title")) == "Tipp 51 <b>&amp;</b> " and items[0].findtext("link") == "https://example.com/51"
    assert items[0].findtext("pubDate") and items[0].find("description") is None
    atom = guest.get(f"/g/{token}/atom")
    assert atom.headers["content-type"].startswith("application/atom+xml")
    namespace = "{http://www.w3.org/2005/Atom}"
    feed = ElementTree.fromstring(atom.content)
    assert len(feed.findall(f"{namespace}entry")) == 50 and feed.findtext(f"{namespace}title") == "Tipps <&> "
    # RFC 4287 4.1.1: an author at the feed covers every entry.
    assert feed.find(f"{namespace}author").findtext(f"{namespace}name") == (account.display_name or account.name)
    _link(client, lst["id"], options={"show_notes": True})
    noted = ElementTree.fromstring(guest.get(f"/g/{token}/rss").content).find("channel").find("item")
    assert noted.findtext("description") == "Größe &lt;M&gt; &amp; mehr"
    assert _open(token).json()["feeds"] == {"rss": f"/g/{token}/rss", "atom": f"/g/{token}/atom"}


def test_ac9_ec9_an_ended_link_and_a_link_with_a_password_answer_404(client, account):
    """MARK-30 AC-9, EC-9: with a password the feeds answer 404 and the page names none; revoked, the list in the
    trash: 404 like the page."""
    lst = _list(client, "Geheim")
    _save(client, "https://example.com/1", lst["id"])
    token = _link(client, lst["id"], password="plum tree 7")
    guest = _guest()
    assert guest.get(f"/g/{token}/rss").status_code == 404
    assert guest.get(f"/g/{token}/atom").status_code == 404
    assert "feeds" not in _open(token).json()
    other = _list(client, "Offen")
    open_token = _link(client, other["id"])
    assert guest.get(f"/g/{open_token}/rss").status_code == 200
    assert client.delete(f"/api/lists/{other['id']}").status_code in (200, 204)
    assert guest.get(f"/g/{open_token}/rss").status_code == 404
    assert client.post(f"/api/lists/trash/{other['id']}/restore").status_code == 200
    assert client.delete(f"/api/sharing/list/{other['id']}/guest-link").status_code in (200, 204)
    assert guest.get(f"/g/{open_token}/atom").status_code == 404
    assert guest.get("/g/erfunden123/rss").status_code == 404


def test_ac8_the_address_for_guests_reaches_the_feeds():
    """MARK-30 AC-8: the wall of the address for guests lets the two feeds through, nothing more below a link."""
    assert guest_host.GUEST_PATHS.match("/g/Abc_123-x/rss") and guest_host.GUEST_PATHS.match("/g/Abc_123-x/atom")
    assert not guest_host.GUEST_PATHS.match("/g/Abc_123-x/other")


# --- Export and import (AC-10) --------------------------------------------------------------------------------------


def test_ac10_the_zip_takes_the_feeds_along_and_the_import_makes_them_again_paused(client, account, site):
    """MARK-30 AC-10: the ZIP holds the account's feeds with their lists; another account's import makes them again,
    paused, in the lists their lists became."""
    lst = _list(client, "Lesen")
    site.add("https://blog.example.com/feed.xml", _rss(_articles(2)), kind=RSS)
    _subscribe(client, "https://blog.example.com/feed.xml", lst["id"], every=24)
    manifest, _names, _zip = _manifest(data := _file(client, _made(client, format="zip")))
    assert [(each["name"], each["url"], each["every"]) for each in manifest["feeds"]] == [
        ("Bastelblog", "https://blog.example.com/feed.xml", 24)]
    other = make_account("ben")
    with new_client(other) as ben:
        done = _run(ben, _read(ben, "nexmark", data, "nexmark.zip"))
        assert done["state"] == "done" and done["result"]["feeds"] == 1
        shown = ben.get("/api/feeds").json()["items"]
        assert [(row["name"], row["paused"], row["every"], row["list"]["name"]) for row in shown] == [
            ("Bastelblog", True, 24, "Lesen")]
    assert feeds.due() == []
