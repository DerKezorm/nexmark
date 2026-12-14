"""MARK-33 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
The masonry keeps every card in its place while the pictures load late (AC-5) and while more are loaded (EC-5), shows
its columns per width of the window and changes them without a reload (AC-8, EC-2, AC-6), and a card dragged with the
mouse lands where it was let go (AC-11). Runs only with ``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os
import time
from itertools import pairwise

import pytest

from app.security import SESSION_COOKIE

from .test_mark4 import _list
from .test_mark26_browser import _session, served  # noqa: F401 - the fixture
from .test_mark28 import _custom, _save
from .test_mark33 import _preview

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

SHAPES = [(640, 320), (300, 450), (640, 640), (300, 900), (640, 400), (400, 300), (300, 600), (640, 200)]

#: Every card's place inside the masonry (wherever the page is scrolled) and its size.
CELLS = """() => [...document.querySelectorAll('[data-testid="masonry-cell"]')].map(cell => {
    const box = cell.getBoundingClientRect()
    return {id: Number(cell.dataset.key), x: cell.offsetLeft, y: cell.offsetTop, w: Math.round(box.width),
            h: cell.offsetHeight}
})"""


def _filled(client, count: int) -> tuple[int, list[int]]:
    lst = _list(client, "Rezepte")["id"]
    ids = []
    for at in range(count):
        entry = _save(client, lst, f"r{at}")
        width, height = SHAPES[at % len(SHAPES)]
        _preview(entry, width, height)
        ids.append(entry)
    assert client.put(f"/api/lists/{lst}/view", json={"view": "masonry"}).status_code == 200
    return lst, ids


def _context(chromium, served: str, account_id: int, width: int, **extra):  # noqa: F811
    context = chromium.new_context(viewport={"width": width, "height": 900}, locale="de-DE", **extra)
    context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account_id), "url": served}])
    return context


def _columns(page) -> tuple[int, int]:
    """What the masonry says and how many different columns its cards stand in."""
    shown = int(page.get_attribute('[data-testid="entries-masonry"]', "data-columns"))
    return shown, len({cell["x"] for cell in page.evaluate(CELLS)})


def test_ac5_ec5_no_card_moves_while_pictures_load_late_or_more_cards_come(client, account, served):  # noqa: F811
    """MARK-33 AC-5, EC-5 in Chromium: with every picture held back the cards already stand where they stand once the
    pictures are there; "Mehr laden" adds cards below without moving one shown before; cards of a column touch."""
    from playwright.sync_api import sync_playwright

    lst, ids = _filled(client, 56)
    problems: list[str] = []
    held: list = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = _context(chromium, served, account.id, 1280)
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            holding = [True]

            def hold(route) -> None:
                if holding[0]:
                    held.append(route)
                else:
                    route.continue_()

            page.route("**/api/entries/*/preview*", hold)
            page.goto(f"{served}/lists/{lst}")
            page.wait_for_selector('[data-testid="masonry-cell"]')
            time.sleep(0.5)
            before = page.evaluate(CELLS)
            loaded_before = page.evaluate("[...document.querySelectorAll('[data-testid=\"entry-masonry-picture\"] img')]"
                                          ".filter(img => img.complete && img.naturalWidth > 0).length")
            holding[0] = False
            for route in held:
                route.continue_()
            # Scroll down so the lazy pictures further below load as well.
            for step in range(1, 9):
                page.evaluate(f"document.querySelector('main').scrollTop = document.querySelector('main').scrollHeight * {step} / 8")
                time.sleep(0.15)
            page.wait_for_function("[...document.querySelectorAll('[data-testid=\"entry-masonry-picture\"] img')]"
                                   ".filter(img => img.complete && img.naturalWidth > 0).length >= 50", timeout=15000)
            page.evaluate("document.querySelector('main').scrollTop = 0")
            time.sleep(0.3)
            after = page.evaluate(CELLS)
            page.click('[data-testid="entries-more"]')
            page.wait_for_function("document.querySelectorAll('[data-testid=\"masonry-cell\"]').length === 56")
            time.sleep(0.3)
            more = page.evaluate(CELLS)
        finally:
            chromium.close()
    assert problems == []
    assert held, "the pictures were asked for"
    assert loaded_before == 0
    assert len(before) == 50
    assert before == after
    assert more[:50] == after
    assert [cell["id"] for cell in more] == list(reversed(ids))
    # Each column without gaps: a card starts 12 px below the one above it in its column.
    by_column: dict[int, list[dict]] = {}
    for cell in more:
        by_column.setdefault(cell["x"], []).append(cell)
    assert len(by_column) == 4
    for cells in by_column.values():
        for above, below in pairwise(cells):
            assert abs(below["y"] - (above["y"] + above["h"] + 12)) <= 1, (above, below)


def test_ac8_ec2_ac6_columns_follow_the_width_of_the_window_without_a_reload(client, account, served):  # noqa: F811
    """MARK-33 AC-8, EC-2, AC-6 in Chromium: automatic gives 2 columns on a phone, 3 on a tablet, 4 on a computer and
    changes as the window does; 6 chosen for the computer shows 6 there and leaves the tablet at its 3."""
    from playwright.sync_api import sync_playwright

    lst, _ids = _filled(client, 12)
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = _context(chromium, served, account.id, 390)
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{lst}")
            page.wait_for_selector('[data-testid="masonry-cell"]')
            phone = _columns(page)
            phone_width = page.evaluate(CELLS)[0]["w"]
            page.set_viewport_size({"width": 800, "height": 900})
            time.sleep(0.4)
            tablet = _columns(page)
            page.set_viewport_size({"width": 1400, "height": 900})
            time.sleep(0.4)
            desktop = _columns(page)
            page.click('[data-testid="display-button"]')
            page.click('[data-testid="display-columns-6"]')
            time.sleep(0.5)
            chosen = _columns(page)
            narrowest = min(cell["w"] for cell in page.evaluate(CELLS))
            page.set_viewport_size({"width": 800, "height": 900})
            time.sleep(0.4)
            back = _columns(page)
        finally:
            chromium.close()
    assert problems == []
    assert phone == (2, 2)
    assert phone_width >= 150
    assert tablet == (3, 3)
    assert desktop == (4, 4)
    assert chosen == (6, 6)
    assert narrowest >= 150
    assert back == (3, 3)
    stored = client.get("/api/me/display").json()["columns"]["masonry"]
    assert stored == {"phone": "auto", "tablet": "auto", "desktop": 6}


def test_ac11_a_card_dragged_with_the_mouse_lands_where_it_was_let_go(client, account, served):  # noqa: F811
    """MARK-33 AC-11 in Chromium: with "Eigene Reihenfolge" the first card dragged onto the left half of the fourth
    lands right before it, as in tiles."""
    from playwright.sync_api import sync_playwright

    lst, ids = _filled(client, 6)
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = _context(chromium, served, account.id, 1280)
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{served}/lists/{lst}")
            page.wait_for_selector('[data-testid="masonry-cell"]')
            page.select_option('[data-testid="entries-sort"]', "custom")
            page.wait_for_selector('[data-testid="entry-grip"]', state="attached")
            before = [cell["id"] for cell in page.evaluate(CELLS)]
            first, fourth = before[0], before[3]
            target = page.eval_on_selector(f'[data-order-id="{fourth}"]',
                                           "node => { const r = node.getBoundingClientRect(); return {w: r.width, h: r.height} }")
            page.drag_and_drop(f'[data-order-id="{first}"]', f'[data-order-id="{fourth}"]',
                               source_position={"x": 20, "y": 20}, target_position={"x": 6, "y": target["h"] / 2})
            page.wait_for_function(f"document.querySelector('[data-testid=\"masonry-cell\"]').dataset.key !== '{first}'")
            time.sleep(0.4)
            shown = [cell["id"] for cell in page.evaluate(CELLS)]
        finally:
            chromium.close()
    assert problems == []
    assert before == list(reversed(ids))
    expected = [before[1], before[2], first, fourth, before[4], before[5]]
    assert shown == expected
    assert _custom(client, lst) == expected
