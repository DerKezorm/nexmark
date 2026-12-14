"""MARK-27 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
Files chosen in the tab "Datei" become entries without an address, a file dropped on the open list opens the dialog with
it, the HTML file opens cleaned in the sandbox, and an own picture becomes the preview. Runs only with
``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import base64
import os

import pytest

from app.db import SessionLocal
from app.models_entries import Entry
from app.security import SESSION_COOKIE

from .test_mark4 import _image, _list
from .test_mark26_browser import _session, served  # noqa: F401 - the fixture
from .test_mark27 import PAGE, _entries, _pdf

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

DROP = """([name, data, type]) => {
    const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0))
    const moved = new DataTransfer()
    moved.items.add(new File([bytes], name, { type }))
    const target = document.querySelector('[data-testid="list-drop"] > *') || document.querySelector('[data-testid="list-drop"]')
    for (const kind of ['dragenter', 'dragover', 'drop']) {
      target.dispatchEvent(new DragEvent(kind, { bubbles: true, cancelable: true, dataTransfer: moved }))
    }
}"""


def test_ac1_ac4_ac6_files_into_a_list_by_choosing_and_dropping(client, account, served, tmp_path):  # noqa: F811
    """MARK-27 AC-1, AC-4, AC-6, AC-8 in Chromium: two files chosen in "Datei", one dropped on the list, the HTML file
    cleaned in the sandbox, an own picture as the preview."""
    from playwright.sync_api import sync_playwright

    lst = _list(client, "Haus")
    pdf = tmp_path / "rechnung.pdf"
    pdf.write_bytes(_pdf())
    html = tmp_path / "artikel.html"
    html.write_bytes(PAGE)
    picture = tmp_path / "eigen.png"
    picture.write_bytes(_image("PNG", (320, 200)))
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1200, "height": 900}, locale="de-DE")
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{lst['id']}")
            page.click('[data-testid="save-link"]')
            page.click('[data-testid="save-tab-file"]')
            page.set_input_files('[data-testid="save-file-input"]', [str(pdf), str(html)])
            chosen = page.eval_on_selector_all('[data-testid="save-file"] span:first-child', "rows => rows.map(r => r.textContent)")
            page.fill('[data-testid="save-note"]', "Für die Steuer")
            page.click('[data-testid="save-go"]')
            page.wait_for_selector('[data-testid="save-dialog"]', state="detached")
            page.wait_for_function("document.querySelectorAll('[data-testid=\"entry-row\"]').length === 2")
            page.evaluate(DROP, ["foto.png", base64.b64encode(_image()).decode(), "image/png"])
            page.wait_for_selector('[data-testid="save-files"]')
            dropped = page.eval_on_selector_all('[data-testid="save-file"] span:first-child', "rows => rows.map(r => r.textContent)")
            page.click('[data-testid="save-go"]')
            page.wait_for_function("document.querySelectorAll('[data-testid=\"entry-row\"]').length === 3")
            rows = page.eval_on_selector_all('[data-testid="entry-row"] [data-testid="entry-title"]', "links => links.map(a => [a.textContent, a.getAttribute('href')])")
            made = {entry.host: entry for entry in _entries(account.id)}
            page.goto(f"{served}{rows_href(rows, 'Der gespeicherte Artikel')}")
            scripts = page.evaluate("document.querySelectorAll('script').length")
            heading = page.inner_text("h1")
            page.goto(f"{served}/entries/{made['rechnung.pdf'].id}")
            page.wait_for_selector('[data-testid="entry-file"]')
            page.set_input_files('[data-testid="entry-picture-input"]', str(picture))
            page.wait_for_selector('[data-testid="entry-sending"]', state="detached")
            page.click('[data-testid="entry-more"]')
            offered = page.is_visible('[data-testid="entry-menu-page-picture"]')
        finally:
            chromium.close()
    assert chosen == ["rechnung.pdf", "artikel.html"]
    assert dropped == ["foto.png"]
    assert sorted(made) == ["artikel.html", "foto.png", "rechnung.pdf"]
    assert all(entry.url == "" and entry.note == ("" if entry.host == "foto.png" else "Für die Steuer")
               for entry in made.values())
    assert ["Rechnung Heizung", f"/api/entries/{made['rechnung.pdf'].id}/versions/"] == [
        rows_title(rows, "Rechnung Heizung"), rows_href(rows, "Rechnung Heizung").rsplit("/", 2)[0] + "/"]
    assert scripts == 0 and heading == "Hinter der Bezahlschranke"
    with SessionLocal() as db:
        assert db.get(Entry, made["rechnung.pdf"].id).preview_own is True
    assert offered is True
    assert problems == []


def rows_href(rows: list[list[str]], title: str) -> str:
    return next(href for text, href in rows if text == title)


def rows_title(rows: list[list[str]], title: str) -> str:
    return next(text for text, _href in rows if text == title)
