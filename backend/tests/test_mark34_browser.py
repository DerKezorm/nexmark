"""MARK-34 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
With "Detailseite in nexmark" a click on an entry far down a long list opens its page in the same tab, and both the
link back and the browser's "Back" return to the same place of the list; with "Lesemodus" the middle button and
Ctrl+click open exactly the reading view in a new tab, a plain click in the same tab. Runs only with
``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os

import pytest

from app.security import SESSION_COOKIE

from .test_mark3 import _list
from .test_mark26_browser import _session, served  # noqa: F401 - the fixture
from .test_mark34 import LONG, _saved, _version

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

SCROLLED = "() => document.querySelector('main').scrollTop"


def _row_title(entry_id: int) -> str:
    return f'[data-testid="entry-row"][data-id="{entry_id}"] [data-testid="entry-title"]'


def test_ac4_back_from_the_details_returns_to_the_same_place_of_the_list(client, account, served):  # noqa: F811
    """MARK-34 AC-4 in Chromium: 60 entries ("Mehr laden" once), scrolled to the 45th, its page opens in the same tab;
    "‹ list" and the browser's "Back" each return with all 60 rows at the same scroll position."""
    from playwright.sync_api import sync_playwright

    made = _list(client)
    saved = [_saved(client, f"https://example.com/{n}", made["id"]) for n in range(60)]
    assert client.put("/api/me/click", json={"target": "detail"}).status_code == 200
    deep = saved[15]  # newest first: the 45th row
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1200, "height": 800}, locale="de-DE")
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{made['id']}")
            page.wait_for_selector('[data-testid="entries-more"]')
            page.click('[data-testid="entries-more"]')
            page.wait_for_function("() => document.querySelectorAll('[data-testid=\"entry-row\"]').length === 60")
            page.locator(_row_title(deep["id"])).scroll_into_view_if_needed()
            before = page.evaluate(SCROLLED)
            page.click(_row_title(deep["id"]))
            page.wait_for_selector('[data-testid="entry-page"]')
            same_tab = page.url
            page.click('[data-testid="entry-back"]')
            page.wait_for_function("() => document.querySelectorAll('[data-testid=\"entry-row\"]').length === 60")
            page.wait_for_timeout(300)
            by_link = page.evaluate(SCROLLED)
            rows_by_link = page.locator('[data-testid="entry-row"]').count()
            page.click(_row_title(deep["id"]))
            page.wait_for_selector('[data-testid="entry-page"]')
            page.go_back()
            page.wait_for_function("() => document.querySelectorAll('[data-testid=\"entry-row\"]').length === 60")
            page.wait_for_timeout(300)
            by_back = page.evaluate(SCROLLED)
            visible = page.locator(_row_title(deep["id"])).is_visible()
            pages = len(context.pages)
        finally:
            chromium.close()
    assert before > 1000
    assert same_tab.endswith(f"/entries/{deep['id']}")
    assert rows_by_link == 60
    assert abs(by_link - before) <= 2, (by_link, before)
    assert abs(by_back - before) <= 2, (by_back, before)
    assert visible is True
    assert pages == 1
    assert problems == []


def test_ac9_middle_button_and_ctrl_open_the_reading_view_in_a_new_tab(client, account, served):  # noqa: F811
    """MARK-34 AC-9 in Chromium: with "Lesemodus" title and picture are links to the reading view; the middle button and
    Ctrl+click each open exactly it in a new tab (the list stays), a plain click opens it in the same tab."""
    from playwright.sync_api import sync_playwright

    made = _list(client)
    entry = _saved(client, "https://example.com/article", made["id"])
    version = _version(entry["id"], text=LONG)
    assert client.put("/api/me/click", json={"target": "reader"}).status_code == 200
    wanted = f"/entries/{entry['id']}/read/{version}"
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1200, "height": 800}, locale="de-DE")
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{made['id']}")
            page.wait_for_selector(_row_title(entry["id"]))
            hint = page.get_attribute(_row_title(entry["id"]), "title")
            with context.expect_page() as middle:
                page.click(_row_title(entry["id"]), button="middle")
            middle_page = middle.value
            middle_page.wait_for_selector('[data-testid="reader-text"]')
            middle_url = middle_page.url
            with context.expect_page() as ctrl:
                page.click(f'[data-testid="entry-row"][data-id="{entry["id"]}"] [data-testid="entry-picture"]',
                           modifiers=["Control"])
            ctrl_page = ctrl.value
            ctrl_page.wait_for_load_state()
            ctrl_url = ctrl_page.url
            list_url = page.url
            page.click(_row_title(entry["id"]))
            page.wait_for_selector('[data-testid="reader-text"]')
            plain_url = page.url
        finally:
            chromium.close()
    assert hint == "Öffnet den Lesemodus"
    assert middle_url.endswith(wanted)
    assert ctrl_url.endswith(wanted)
    assert list_url.endswith(f"/lists/{made['id']}")
    assert plain_url.endswith(wanted)
    assert problems == []
