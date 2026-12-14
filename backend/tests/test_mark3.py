"""MARK-3 Einträge: saving links with title, note and tags, doubles, the slim page fetch behind the home-network wall,
changing per field, moving, copying, the trash, and the list of entries with filters, sorting, search and pages."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.models_entries import Entry, EntryWatcher, Tag
from app.models_lists import ListShare
from app.services import entries as entries_service
from app.services import netguard, page_meta, settings_service, urls
from app.services.folding import fold
from tests.conftest import make_account, new_client


def _share(list_id: int, account_id: int, level: str) -> None:
    with SessionLocal() as db:
        db.add(ListShare(list_id=list_id, account_id=account_id, level=level))
        db.commit()


def _list(client, name: str = "Urlaub 2027", **extra) -> dict:
    answer = client.post("/api/lists", json={"name": name, "color": "blue", "symbol": "plane", **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _save(client, url: str, list_id: int | None = None, **extra):
    return client.post("/api/entries", json={"url": url, "list_id": list_id, **extra})


def _code(answer) -> str:
    return answer.json()["detail"]["code"]


def _page(title: str = "Hotel Bergblick", state: str = "ok", description: str = "Am See"):
    def fetch(url: str, *, allow_home: bool) -> page_meta.Meta:
        return page_meta.Meta(state, title=title if state == "ok" else "", description=description if state == "ok"
                              else "", image_url="https://example.com/a.jpg" if state == "ok" else "", final_url=url)
    return fetch


# --- Saving --------------------------------------------------------------------------------------------------------


def test_ac1_save_a_link_with_title_note_tags_page_title_comes_from_the_page(client, account):
    """MARK-3 AC-1: saving puts the entry into the list; title and description come from the page unless one is
    given; the saved entry has everything the row shows."""
    entries_service.FETCH[0] = _page()
    made = _list(client)
    answer = _save(client, "https://example.com/hotel", made["id"], note="Mit Seeblick", tags=["Juli", "See"])
    assert answer.status_code == 201, answer.text
    entry = answer.json()
    # The page was fetched after saving (in the background): the detail now has the page's title.
    entry = client.get(f"/api/entries/{entry['id']}").json()
    assert entry["title"] == "Hotel Bergblick" and entry["own_title"] is None
    assert entry["description"] == "Am See" and entry["fetch_state"] == "ok"
    assert entry["note"] == "Mit Seeblick" and entry["tags"] == ["Juli", "See"]
    assert entry["host"] == "example.com" and entry["added_by"]["name"] == "Tester"
    assert entry["list"]["id"] == made["id"] and entry["level"] == "owner"
    listed = client.get("/api/entries", params={"list_id": made["id"]}).json()
    assert [row["id"] for row in listed["items"]] == [entry["id"]]
    # An own title wins over the page's.
    own = _save(client, "https://example.com/other", made["id"], title="Mein Titel").json()
    assert client.get(f"/api/entries/{own['id']}").json()["title"] == "Mein Titel"


def test_ac1_preview_shows_what_the_page_says_and_saving_uses_it(client, account):
    """MARK-3 AC-1: the dialog's preview names the page's title; saving afterwards takes it without a second fetch."""
    calls: list[str] = []

    def fetch(url: str, *, allow_home: bool) -> page_meta.Meta:
        calls.append(url)
        return page_meta.Meta("ok", title="Ferienhaus am See", final_url=url)

    entries_service.FETCH[0] = fetch
    made = _list(client)
    shown = client.post("/api/entries/preview", json={"url": " https://example.com/haus ", "list_id": made["id"]})
    assert shown.status_code == 200
    assert shown.json()["title"] == "Ferienhaus am See" and shown.json()["state"] == "ok"
    assert shown.json()["duplicate"] is None
    entry = _save(client, "https://example.com/haus", made["id"]).json()
    assert entry["title"] == "Ferienhaus am See"
    assert calls == ["https://example.com/haus"]


def test_ac13_save_without_a_list_goes_into_the_inbox(client, account):
    """MARK-2 AC-13 with MARK-3: what is saved without choosing a list lands in the inbox."""
    entry = _save(client, "https://example.com/").json()
    inbox = client.get("/api/lists").json()["own"][0]
    assert inbox["inbox"] and entry["list"]["id"] == inbox["id"]
    assert client.get("/api/lists").json()["all_entries"] == 1


@pytest.mark.parametrize("bad", ["hallo", "javascript:alert(1)", "file:///etc/passwd", "ftp://example.com/x",
                                 "https://", "http://exa mple.com", ""])
def test_ec1_only_web_addresses(client, account, bad):
    """MARK-3 EC-1: only http and https with a host; the answer has the sentence's code."""
    for answer in (_save(client, bad), client.post("/api/entries/preview", json={"url": bad})):
        assert answer.status_code == 422 and _code(answer) == "not_web_address"


def test_ec9_blanks_around_the_address_go(client, account):
    """MARK-3 EC-9: blanks at the start and end of the pasted address are passed over."""
    entry = _save(client, "  https://example.com/x \n").json()
    assert entry["url"] == "https://example.com/x"


def test_ec2_ec3_the_same_page_twice_in_a_list_names_the_first(client, account):
    """MARK-3 EC-2, EC-3: the same address again (also with utm_… or another case of the host) makes no second entry;
    the answer names the entry, its list, who saved it and when."""
    made = _list(client)
    first = _save(client, "https://Example.com/hotel?id=3#oben", made["id"], title="Hotel Bergblick").json()
    for again in ("https://example.com/hotel?id=3", "https://example.com:443/hotel?utm_source=x&id=3",
                  "https://EXAMPLE.com/hotel?id=3&UTM_medium=mail"):
        answer = _save(client, again, made["id"])
        assert answer.status_code == 409 and _code(answer) == "duplicate"
        named = answer.json()["detail"]["entry"]
        assert named["id"] == first["id"] and named["title"] == "Hotel Bergblick"
        assert named["list_name"] == "Urlaub 2027" and named["added_by"]["name"] == "Tester" and named["created_at"]
        shown = client.post("/api/entries/preview", json={"url": again, "list_id": made["id"]}).json()
        assert shown["duplicate"]["id"] == first["id"]
    # Another query or path is another page.
    assert _save(client, "https://example.com/hotel?id=4", made["id"]).status_code == 201
    assert len(client.get("/api/entries", params={"list_id": made["id"]}).json()["items"]) == 2


def test_url_key_rules():
    """MARK-3 EC-3: the form doubles are compared in."""
    assert urls.key("HTTPS://Www.Example.COM") == "https://www.example.com/"
    assert urls.key("http://example.com:80/a?utm_x=1&b=2#c") == "http://example.com/a?b=2"
    assert urls.key("https://example.com:8443/a") == "https://example.com:8443/a"


def test_ec10_double_click_saves_once(client, account):
    """MARK-3 EC-10: the same key twice gives the same entry."""
    first = _save(client, "https://example.com/a", key="k1").json()
    second = _save(client, "https://example.com/a", key="k1")
    assert second.status_code == 201 and second.json()["id"] == first["id"]


def test_ec4_page_not_answering_saves_with_the_address_and_fetches_later(client, account):
    """MARK-3 EC-4: the page does not answer: the entry is made with its address as title; title and picture come
    by themselves once it answers."""
    preview = client.post("/api/entries/preview", json={"url": "https://example.com/slow"}).json()
    assert preview["state"] == "failed"
    entry = _save(client, "https://example.com/slow").json()
    assert entry["title"] == "https://example.com/slow" and entry["fetch_state"] == "failed"
    entries_service.FETCH[0] = _page("Langsame Seite")
    # Not before its time.
    entries_service._fetch_job()
    assert client.get(f"/api/entries/{entry['id']}").json()["fetch_state"] == "failed"
    clock.shift(timedelta(minutes=6))
    entries_service._fetch_job()
    after = client.get(f"/api/entries/{entry['id']}").json()
    assert after["title"] == "Langsame Seite" and after["fetch_state"] == "ok"


def test_ec5_texts_stay_text(client, account):
    """MARK-3 EC-5: HTML in title, note, tags or a page's title is kept as text, never changed into markup."""
    entries_service.FETCH[0] = _page("<img src=x onerror=alert(1)>")
    entry = _save(client, "https://example.com/x", note="<script>x</script>", tags=["<b>t</b>"]).json()
    entry = client.get(f"/api/entries/{entry['id']}").json()
    assert entry["title"] == "<img src=x onerror=alert(1)>"
    assert entry["note"] == "<script>x</script>" and entry["tags"] == ["<b>t</b>"]


# --- The home network and the slim fetch ---------------------------------------------------------------------------


def test_d8_home_network_is_blocked_unless_the_operator_allows_it(client, account):
    """MARK-3 with D8 (MARK-4, MARK-18): an address in the home network is never fetched by default; it stays a
    bookmark with the state "local"."""
    with SessionLocal() as db:
        assert settings_service.get(db, "home_network") is False
    for host in ("localhost", "router.fritz.box.local", "printer", "127.0.0.1", "10.1.2.3", "192.168.0.1", "[::1]",
                 "169.254.169.254", "[fd00::1]", "[::ffff:10.0.0.1]", "100.64.1.1"):
        with pytest.raises(netguard.Blocked):
            netguard.check(host, 80, allow_home=False)
    netguard.RESOLVE[0] = lambda host, port: ["192.168.1.10"]
    with pytest.raises(netguard.Blocked):
        netguard.check("nas.example.com", 443, allow_home=False)
    assert netguard.check("nas.example.com", 443, allow_home=True) == "192.168.1.10"
    netguard.RESOLVE[0] = lambda host, port: ["93.184.215.14", "10.0.0.1"]
    with pytest.raises(netguard.Blocked):
        netguard.check("mixed.example.com", 443, allow_home=False)
    netguard.RESOLVE[0] = lambda host, port: ["93.184.215.14"]
    assert netguard.check("example.com", 443, allow_home=False) == "93.184.215.14"
    entries_service.FETCH[0] = page_meta.fetch
    page_meta.TRANSPORT[0] = httpx.MockTransport(lambda request: pytest.fail("must not connect"))
    entry = _save(client, "http://192.168.0.1/admin").json()
    assert client.get(f"/api/entries/{entry['id']}").json()["fetch_state"] == "local"


def _transport(pages: dict[str, httpx.Response], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return pages[request.headers["host"] + request.url.raw_path.decode()]
    return httpx.MockTransport(handler)


def test_slim_fetch_reads_title_description_picture_pinned_to_the_checked_address():
    """MARK-3 AC-1: the fetch connects to the address the wall checked, with the host in the Host header, and reads
    Open Graph or the title."""
    netguard.RESOLVE[0] = lambda host, port: ["93.184.215.14"]
    seen: list[httpx.Request] = []
    html = ('<html><head><title>Fallback</title><meta property="og:title" content="Hotel &amp; Spa">'
            '<meta name="description" content="Am  See"><meta property="og:image" content="/bild.jpg"></head></html>')
    page_meta.TRANSPORT[0] = _transport({"example.com/hotel": httpx.Response(
        200, headers={"content-type": "text/html; charset=utf-8"}, text=html)}, seen)
    meta = page_meta.fetch("https://example.com/hotel", allow_home=False)
    assert (meta.state, meta.title, meta.description, meta.image_url) == (
        "ok", "Hotel & Spa", "Am See", "https://example.com/bild.jpg")
    assert seen[0].url.host == "93.184.215.14" and seen[0].headers["host"] == "example.com"
    assert seen[0].extensions.get("sni_hostname") == "example.com"


def test_slim_fetch_checks_every_redirect():
    """MARK-3 with D8: a redirect into the home network is not followed."""
    def resolve(host: str, port: int) -> list[str]:
        return {"example.com": ["93.184.215.14"], "inside.example.com": ["10.0.0.5"]}[host]

    netguard.RESOLVE[0] = resolve
    seen: list[httpx.Request] = []
    page_meta.TRANSPORT[0] = _transport({"example.com/go": httpx.Response(
        302, headers={"location": "https://inside.example.com/secret"})}, seen)
    meta = page_meta.fetch("https://example.com/go", allow_home=False)
    assert meta.state == "local" and len(seen) == 1


def test_slim_fetch_failures_and_non_html():
    """MARK-3 EC-4: an error status or no answer is "failed"; a file that is no page is fetched without a title."""
    netguard.RESOLVE[0] = lambda host, port: ["93.184.215.14"]
    seen: list[httpx.Request] = []
    page_meta.TRANSPORT[0] = _transport({
        "example.com/gone": httpx.Response(404, text="no"),
        "example.com/file.pdf": httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"),
    }, seen)
    assert page_meta.fetch("https://example.com/gone", allow_home=False).state == "failed"
    pdf = page_meta.fetch("https://example.com/file.pdf", allow_home=False)
    assert pdf.state == "ok" and pdf.title == ""

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow")

    page_meta.TRANSPORT[0] = httpx.MockTransport(broken)
    assert page_meta.fetch("https://example.com/x", allow_home=False).state == "failed"
    netguard.RESOLVE[0] = lambda host, port: (_ for _ in ()).throw(OSError("no name"))
    assert page_meta.fetch("https://nowhere.example/", allow_home=False).state == "failed"


# --- Changing, tags ------------------------------------------------------------------------------------------------


def test_ac2_changes_seen_by_everyone_tags_belong_to_the_entry(client, account):
    """MARK-3 AC-2: title, note and tags changed by one are saved and seen by everyone with access."""
    other = make_account("anna")
    made = _list(client)
    _share(made["id"], other.id, "edit")
    entry = _save(client, "https://example.com/a", made["id"]).json()
    with new_client(other) as second:
        answer = second.patch(f"/api/entries/{entry['id']}", json={"title": "Neu", "note": "Notiz", "tags": ["Juli"]})
        assert answer.status_code == 200
    seen = client.get(f"/api/entries/{entry['id']}").json()
    assert (seen["title"], seen["note"], seen["tags"]) == ("Neu", "Notiz", ["Juli"])
    # An empty title follows the page again.
    assert client.patch(f"/api/entries/{entry['id']}", json={"title": ""}).json()["title"] == "https://example.com/a"


def test_ac15_tags_without_case_shown_as_first_written(client, account):
    """MARK-3 AC-15: "Juli" and later "juli" are one tag, shown as "Juli" in the entry, the suggestions and the
    filter."""
    first = _save(client, "https://example.com/a", tags=["Juli"]).json()
    second = _save(client, "https://example.com/b", tags=["juli", "JULI", "See"]).json()
    assert second["tags"] == ["Juli", "See"]
    with SessionLocal() as db:
        assert len(db.scalars(select(Tag).where(Tag.fold == fold("juli"))).all()) == 1
    assert client.get("/api/tags", params={"q": "ju"}).json() == ["Juli"]
    tagged = client.get("/api/entries", params={"tag": "JULI"}).json()["items"]
    assert {row["id"] for row in tagged} == {first["id"], second["id"]}


def test_ac10_suggestions_only_from_entries_the_account_sees(client, account):
    """MARK-3 AC-10: tag suggestions come from entries the account may see."""
    stranger = make_account("fremd")
    _save(client, "https://example.com/a", tags=["Sichtbar"])
    with new_client(stranger) as other:
        _save(other, "https://example.com/b", tags=["Geheim"])
        assert other.get("/api/tags").json() == ["Geheim"]
    assert client.get("/api/tags").json() == ["Sichtbar"]


def test_ec14_last_change_wins_per_field(client, account):
    """MARK-3 EC-14: A changes title and note, B then note and watchers: title from A, note and watchers from B."""
    other = make_account("anna")
    made = _list(client)
    _share(made["id"], other.id, "edit")
    entry = _save(client, "https://example.com/a", made["id"], tags=["Alt"]).json()
    client.patch(f"/api/entries/{entry['id']}", json={"title": "Titel von A", "note": "Notiz von A"})
    with new_client(other) as second:
        second.patch(f"/api/entries/{entry['id']}", json={"note": "Notiz von B",
                                                          "watchers": [{"kind": "any", "every": "1d"}]})
    seen = client.get(f"/api/entries/{entry['id']}").json()
    assert seen["title"] == "Titel von A" and seen["note"] == "Notiz von B" and seen["tags"] == ["Alt"]
    assert seen["follows_default"] is False and seen["watchers"] == [{"kind": "any", "every": "1d"}]


def test_ec6_read_may_not_save_change_move_or_delete(client, account):
    """MARK-3 EC-6: with "Lesen" saving, changing, moving and deleting are refused; copying into an own list works."""
    reader = make_account("anna")
    made = _list(client)
    _share(made["id"], reader.id, "read")
    entry = _save(client, "https://example.com/a", made["id"]).json()
    with new_client(reader) as other:
        assert _code(_save(other, "https://example.com/b", made["id"])) == "read_only"
        assert _code(other.patch(f"/api/entries/{entry['id']}", json={"note": "x"})) == "read_only"
        assert _code(other.delete(f"/api/entries/{entry['id']}")) == "read_only"
        own = _list(other, "Meins")
        assert other.post(f"/api/entries/{entry['id']}/move", json={"list_id": own["id"]}).status_code == 403
        assert other.post(f"/api/entries/{entry['id']}/copy", json={"list_id": own["id"]}).status_code == 201


# --- Moving and copying --------------------------------------------------------------------------------------------


def test_ac3_move_keeps_own_watchers_default_follows_the_new_list(client, account):
    """MARK-3 AC-3: the owner moves into another list it may edit; own watchers stay, an entry with the default gets
    the new list's."""
    first = _list(client, "A", watch_defaults=[{"kind": "price", "every": "6h"}])
    second = _list(client, "B", watch_defaults=[{"kind": "any", "every": "1d"}])
    following = _save(client, "https://example.com/a", first["id"]).json()
    own = _save(client, "https://example.com/b", first["id"], watchers=[{"kind": "word_gone", "words": ["x"]}]).json()
    assert following["watchers"][0]["kind"] == "price"
    for entry in (following, own):
        answer = client.post(f"/api/entries/{entry['id']}/move", json={"list_id": second["id"]})
        assert answer.status_code == 200 and answer.json()["list"]["id"] == second["id"]
    assert client.get(f"/api/entries/{following['id']}").json()["watchers"] == [{"kind": "any", "every": "1d"}]
    assert client.get(f"/api/entries/{own['id']}").json()["watchers"][0]["kind"] == "word_gone"
    with SessionLocal() as db:
        assert len(db.scalars(select(EntryWatcher).where(EntryWatcher.entry_id == own["id"])).all()) == 1


def test_ac3_move_only_out_of_an_own_list_into_an_editable_one(client, account):
    """MARK-3 AC-3 with D1: out of somebody else's list nobody moves (copy instead); into a read list neither."""
    other = make_account("anna")
    with new_client(other) as second:
        theirs = _list(second, "Fremd")
        readonly = _list(second, "Nur lesen")
        entry = _save(second, "https://example.com/a", theirs["id"]).json()
    _share(theirs["id"], account.id, "edit")
    _share(readonly["id"], account.id, "read")
    mine = _list(client, "Meins")
    refused = client.post(f"/api/entries/{entry['id']}/move", json={"list_id": mine["id"]})
    assert refused.status_code == 403 and _code(refused) == "owner_only"
    own_entry = _save(client, "https://example.com/b", mine["id"]).json()
    refused = client.post(f"/api/entries/{own_entry['id']}/move", json={"list_id": readonly["id"]})
    assert refused.status_code == 403 and _code(refused) == "read_only"


def test_ac14_a_copy_goes_into_an_own_list_only_not_into_a_shared_one(client, account):
    """MARK-3 AC-14: the copy goes "in eine eigene Liste": a list shared with the account to edit is no target, also
    not through the API (403 not_own_list); the own inbox is."""
    other = make_account("anna")
    with new_client(other) as second:
        theirs = _list(second, "Annas Liste")
    _share(theirs["id"], account.id, "edit")
    entry = _save(client, "https://example.com/a", _list(client, "Meins")["id"]).json()
    refused = client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": theirs["id"]})
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "not_own_list"
    with new_client(other) as second:
        assert second.get("/api/entries", params={"list_id": theirs["id"]}).json()["items"] == []
    inbox_id = next(row["id"] for row in client.get("/api/lists").json()["own"] if row["inbox"])
    assert client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": inbox_id}).status_code == 201


def test_ac14_copy_from_a_foreign_list(client, account):
    """MARK-3 AC-14: the copy is a separate entry with title, note and tags, the target's watcher defaults, no own
    watchers; the original stays."""
    other = make_account("anna")
    copied: list[tuple[int, int]] = []
    entries_service.ON_COPY.append(lambda db, source, made: copied.append((source.id, made.id)))
    try:
        with new_client(other) as second:
            theirs = _list(second, "Fremd")
            entry = _save(second, "https://example.com/a", theirs["id"], title="Titel", note="Notiz", tags=["T"],
                          watchers=[{"kind": "any", "every": "1h"}]).json()
        _share(theirs["id"], account.id, "read")
        mine = _list(client, "Meins", watch_defaults=[{"kind": "price", "every": "1d"}])
        answer = client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": mine["id"]})
        assert answer.status_code == 201
        made = answer.json()
    finally:
        entries_service.ON_COPY.pop()
    assert made["id"] != entry["id"] and made["list"]["id"] == mine["id"]
    assert (made["title"], made["note"], made["tags"]) == ("Titel", "Notiz", ["T"])
    assert made["follows_default"] is True and made["watchers"][0]["kind"] == "price"
    assert made["added_by"]["name"] == "Tester"
    assert copied == [(entry["id"], made["id"])]
    with new_client(other) as second:
        assert second.get(f"/api/entries/{entry['id']}").json()["list"]["id"] == theirs["id"]
    # A second copy into the same list is a double.
    again = client.post(f"/api/entries/{entry['id']}/copy", json={"list_id": mine["id"]})
    assert again.status_code == 409 and _code(again) == "duplicate"


def test_ac11_also_in_names_the_other_lists_the_account_sees(client, account):
    """MARK-3 AC-11: the same address as its own entry in another list: two entries, "steht auch in X"."""
    first, second = _list(client, "Urlaub"), _list(client, "Wunschliste")
    a = _save(client, "https://example.com/haus", first["id"]).json()
    b = _save(client, "https://example.com/haus?utm_source=y", second["id"]).json()
    assert a["id"] != b["id"]
    shown = client.get(f"/api/entries/{a['id']}").json()["also_in"]
    assert [(row["entry_id"], row["list"]["name"]) for row in shown] == [(b["id"], "Wunschliste")]
    stranger = make_account("fremd")
    with new_client(stranger) as other:
        own = _save(other, "https://example.com/haus").json()
        assert other.get(f"/api/entries/{own['id']}").json()["also_in"] == []


# --- The trash -----------------------------------------------------------------------------------------------------


def test_ac4_ec13_trash_restore_by_owner_and_edit_not_read(client, account):
    """MARK-3 AC-4, EC-13: a deleted entry leaves the list; owner and "Bearbeiten" see and restore it whoever deleted
    it; "Lesen" sees nothing and is refused."""
    editor, reader = make_account("anna"), make_account("bert")
    made = _list(client)
    _share(made["id"], editor.id, "edit")
    _share(made["id"], reader.id, "read")
    entry = _save(client, "https://example.com/a", made["id"], watchers=[{"kind": "any"}]).json()
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
    assert client.get("/api/entries", params={"list_id": made["id"]}).json()["items"] == []
    assert client.get("/api/lists").json()["own"][1]["entries"] == 0
    trash = client.get("/api/entries/trash").json()
    assert [row["id"] for row in trash] == [entry["id"]] and trash[0]["deleted_by"]["name"] == "Tester"
    with new_client(reader) as other:
        assert other.get("/api/entries/trash").json() == []
        assert other.post(f"/api/entries/{entry['id']}/restore").status_code == 404
    with new_client(editor) as other:
        assert [row["id"] for row in other.get("/api/entries/trash").json()] == [entry["id"]]
        back = other.post(f"/api/entries/{entry['id']}/restore")
        assert back.status_code == 200 and back.json()["watchers"] == [{"kind": "any", "every": "6h"}]
    assert len(client.get("/api/entries", params={"list_id": made["id"]}).json()["items"]) == 1


def test_ac4_gone_for_good_after_30_days(client, account):
    """MARK-3 AC-4: after 30 days in the trash the entry is gone for good (by the server's clock)."""
    entry = _save(client, "https://example.com/a", tags=["Weg"]).json()
    client.delete(f"/api/entries/{entry['id']}")
    clock.shift(timedelta(days=29))
    with SessionLocal() as db:
        assert entries_service.purge_due(db) == 0
    clock.shift(timedelta(days=1, minutes=1))
    gone: list[list[int]] = []
    entries_service.BEFORE_PURGE.append(lambda db, ids: gone.append(ids))
    try:
        with SessionLocal() as db:
            assert entries_service.purge_due(db) == 1
    finally:
        entries_service.BEFORE_PURGE.pop()
    assert gone == [[entry["id"]]]
    with SessionLocal() as db:
        assert db.get(Entry, entry["id"]) is None
        assert db.scalars(select(Tag)).all() == []


def test_ec12_working_on_an_entry_another_person_deleted(client, account):
    """MARK-3 EC-12: the next step on an entry deleted meanwhile gets a clear answer and changes nothing."""
    other = make_account("anna")
    made = _list(client)
    _share(made["id"], other.id, "edit")
    entry = _save(client, "https://example.com/a", made["id"]).json()
    client.delete(f"/api/entries/{entry['id']}")
    with new_client(other) as second:
        for answer in (second.patch(f"/api/entries/{entry['id']}", json={"note": "x"}),
                       second.get(f"/api/entries/{entry['id']}"), second.delete(f"/api/entries/{entry['id']}")):
            assert answer.status_code == 404 and _code(answer) == "entry_gone"
    # Moved into a list the other person does not see: gone for it.
    hidden = _list(client, "Privat")
    client.post(f"/api/entries/{entry['id']}/restore")
    client.post(f"/api/entries/{entry['id']}/move", json={"list_id": hidden["id"]})
    with new_client(other) as second:
        assert second.patch(f"/api/entries/{entry['id']}", json={"note": "x"}).status_code == 404
    assert client.get(f"/api/entries/{entry['id']}").json()["note"] == ""


# --- The list of entries -------------------------------------------------------------------------------------------


def _entry_row(entry_id: int, **values) -> None:
    with SessionLocal() as db:
        row = db.get(Entry, entry_id)
        for name, value in values.items():
            setattr(row, name, value)
        db.commit()


def test_ac7_filters_with_numbers(client, account):
    """MARK-3 AC-7: "Alle", "Geändert" (MARK-7), "Mit Wächter", "Seite tot", each with its number."""
    made = _list(client)
    plain = _save(client, "https://example.com/a", made["id"]).json()
    watched = _save(client, "https://example.com/b", made["id"], watchers=[{"kind": "any"}]).json()
    dead = _save(client, "https://example.com/c", made["id"]).json()
    _entry_row(dead["id"], dead=True)
    entries_service.CHANGED.append(lambda db, account_id: select(Entry.id).where(Entry.id == plain["id"]))
    try:
        answer = client.get("/api/entries", params={"list_id": made["id"]}).json()
        assert answer["counts"] == {"all": 3, "changed": 1, "watched": 1, "dead": 1, "unvoted": 0, "pinned": 0}
        for name, expected in (("changed", plain), ("watched", watched), ("dead", dead)):
            items = client.get("/api/entries", params={"list_id": made["id"], "filter": name}).json()["items"]
            assert [row["id"] for row in items] == [expected["id"]]
        assert [row["changed"] for row in answer["items"] if row["id"] == plain["id"]] == [True]
    finally:
        entries_service.CHANGED.pop()
    # A list default applied to the existing entries makes every following entry watched (MARK-5 AC-14).
    client.put(f"/api/lists/{made['id']}/watch-defaults", json={"watch_defaults": [{"kind": "price"}], "apply": True})
    assert client.get("/api/entries", params={"list_id": made["id"]}).json()["counts"]["watched"] == 3


def test_ac8_sorting_with_empty_prices_and_votes_last(client, account):
    """MARK-3 AC-8: newest first by default; last changed, title, price and votes; no price or no votes last."""
    made = _list(client)
    ids = [_save(client, f"https://example.com/{name}", made["id"], title=name).json()["id"]
           for name in ("Banane", "apfel", "Zitrone", "Datteln")]
    for entry_id, offset in zip(ids, range(4), strict=True):
        _entry_row(entry_id, created_at=clock.now() - timedelta(days=4 - offset))
    _entry_row(ids[0], price=12.5, votes=1, last_change_at=clock.now())
    _entry_row(ids[2], price=3.0, votes=5)
    _share(made["id"], make_account("anna").id, "read")  # votes count in shared lists (MARK-11)

    def order(sort: str, direction: str = "") -> list[int]:
        return [row["id"] for row in client.get("/api/entries", params={"list_id": made["id"], "sort": sort,
                                                                          "direction": direction}).json()["items"]]

    assert order("newest") == [ids[3], ids[2], ids[1], ids[0]]
    assert order("changed") == [ids[0], ids[3], ids[2], ids[1]]
    assert order("title") == [ids[1], ids[0], ids[3], ids[2]]
    assert order("price") == [ids[2], ids[0], ids[1], ids[3]]
    assert order("votes") == [ids[2], ids[0], ids[1], ids[3]]
    # The other way round, entries without price or votes still last.
    assert order("price", "desc") == [ids[0], ids[2], ids[1], ids[3]]
    assert order("votes", "asc") == [ids[0], ids[2], ids[1], ids[3]]
    assert client.get("/api/entries", params={"sort": "random"}).status_code == 422


def test_ac9_search_in_the_list_folds_umlauts_and_takes_text_literally(client, account):
    """MARK-3 AC-9 with MARK-9 EC-2, EC-4: the search finds title, address, note and tags; case and umlauts do not
    count; % and * are text."""
    made = _list(client)
    a = _save(client, "https://example.com/a", made["id"], title="Größe 42").json()
    b = _save(client, "https://shop.example.com/b", made["id"], note="Ärger mit 100% Rabatt*").json()
    c = _save(client, "https://example.com/c", made["id"], tags=["Strasse"]).json()
    other_list = _list(client, "Andere")
    _save(client, "https://example.com/d", other_list["id"], title="Grosse Sache")

    def found(term: str) -> set[int]:
        return {row["id"] for row in client.get("/api/entries", params={"list_id": made["id"], "q": term})
                .json()["items"]}

    assert found("grosse") == {a["id"]}
    assert found("  AERGER ") == {b["id"]}
    assert found("straße") == {c["id"]}
    assert found("100%") == {b["id"]} and found("%") == {b["id"]} and found("*") == {b["id"]}
    assert found("shop.example") == {b["id"]}
    assert found("") == {a["id"], b["id"], c["id"]}


def test_ec7_ten_thousand_entries_in_pages(client, account):
    """MARK-3 EC-7: a list of 10,000 entries answers page by page."""
    made = _list(client)
    with SessionLocal() as db:
        now = clock.now()
        db.add_all([Entry(list_id=made["id"], url=f"https://example.com/{n}", url_key=f"https://example.com/{n}",
                          host="example.com", title_sort=f"{n:05d}", search_text=f"https://example.com/{n}",
                          created_at=now - timedelta(seconds=n), added_by=account.id) for n in range(10_000)])
        db.commit()
    first = client.get("/api/entries", params={"list_id": made["id"]}).json()
    assert len(first["items"]) == 50 and first["counts"]["all"] == 10_000 and first["next"] == "50"
    second = client.get("/api/entries", params={"list_id": made["id"], "cursor": first["next"], "limit": 200}).json()
    assert len(second["items"]) == 200 and second["items"][0]["url"] == "https://example.com/50"
    searched = client.get("/api/entries", params={"list_id": made["id"], "q": "/9999", "sort": "title"}).json()
    assert [row["url"] for row in searched["items"]] == ["https://example.com/9999"]


def test_ac11_all_entries_across_own_and_shared_lists(client, account):
    """MARK-2 AC-11 with MARK-3: "Alle Einträge" holds the entries of own and shared lists."""
    other = make_account("anna")
    with new_client(other) as second:
        theirs = _list(second, "Fremd")
        shared_entry = _save(second, "https://example.com/x", theirs["id"]).json()
        _save(second, "https://example.com/private").json()
    _share(theirs["id"], account.id, "read")
    own = _save(client, "https://example.com/mine").json()
    found = client.get("/api/entries").json()
    assert {row["id"] for row in found["items"]} == {own["id"], shared_entry["id"]}
    assert client.get("/api/lists").json()["all_entries"] == 2


def test_account_impact_counts_entries_and_watchers(client, account):
    """MARK-1 account deletion with MARK-3: the question names the entries and watchers of the account's lists."""
    other = make_account("anna")
    with new_client(other) as second:
        made = _list(second, "A", watch_defaults=[{"kind": "any"}, {"kind": "price"}])
        _save(second, "https://example.com/a", made["id"])
        _save(second, "https://example.com/b", made["id"], watchers=[{"kind": "any"}])
    impact = client.get(f"/api/accounts/{other.id}/impact").json()
    assert impact["entries"] == 2 and impact["watchers"] == 3
