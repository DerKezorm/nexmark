"""MARK-28 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
With "Eigene Reihenfolge" an entry dragged with the mouse lands where it was let go, one dragged onto a list in the
sidebar moves there, and on a touch screen a long press lifts an entry and puts it elsewhere. Runs only with
``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os
import time

import pytest

from app.security import SESSION_COOKIE

from .test_mark4 import _list
from .test_mark26_browser import _session, served  # noqa: F401 - the fixture
from .test_mark28 import _custom, _save

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")


def _filled(client) -> tuple[int, int, dict[str, int]]:
    lst = _list(client, "Reise")["id"]
    later = _list(client, "Später")["id"]
    return lst, later, {name: _save(client, lst, name) for name in "abcd"}


def _box(page, selector: str) -> dict:
    return page.eval_on_selector(selector, "node => { const r = node.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height} }")


def _open_custom(page, served: str, lst: int) -> None:  # noqa: F811
    page.goto(f"{served}/lists/{lst}")
    page.wait_for_selector('[data-testid="entry-order"]')
    page.select_option('[data-testid="entries-sort"]', "custom")
    page.wait_for_selector('[data-testid="entry-grip"]', state="attached")


def test_ac5_ac1_the_mouse_reorders_and_moves_onto_a_list(client, account, served):  # noqa: F811
    """MARK-28 AC-5, AC-1 in Chromium: drag "a" above "d" with the mouse, then "b" onto "Später" in the sidebar."""
    from playwright.sync_api import sync_playwright

    lst, later, ids = _filled(client)
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1280, "height": 900}, locale="de-DE")
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            _open_custom(page, served, lst)
            before = page.eval_on_selector_all('[data-testid="entry-order"]', "rows => rows.map(r => Number(r.dataset.orderId))")
            top = _box(page, f'[data-order-id="{ids["d"]}"]')
            page.drag_and_drop(f'[data-order-id="{ids["a"]}"]', f'[data-order-id="{ids["d"]}"]',
                               source_position={"x": 6, "y": 20}, target_position={"x": top["w"] / 2, "y": 4})
            page.wait_for_function(f"document.querySelector('[data-testid=\"entry-order\"]').dataset.orderId === '{ids['a']}'")
            time.sleep(0.3)
            after_drag = _custom(client, lst)
            page.drag_and_drop(f'[data-order-id="{ids["b"]}"]', f'[data-testid="sidebar-list"][data-list="{later}"]',
                               source_position={"x": 6, "y": 20})
            page.wait_for_selector('[data-testid="entries-order-notice"]')
            notice = page.inner_text('[data-testid="entries-order-notice"]')
            moved = _custom(client, later)
        finally:
            chromium.close()
    assert problems == []
    assert before == [ids[name] for name in "dcba"]
    assert after_drag == [ids[name] for name in "adcb"]
    assert "Verschoben nach Später" in notice
    assert moved == [ids["b"]]


def test_ac7_a_long_press_lifts_and_moves_an_entry(client, account, served):  # noqa: F811
    """MARK-28 AC-7 in Chromium with touch: a finger resting half a second on "a" lifts it, moved below "c" and let go
    it stays there; a quick swipe scrolls and moves nothing."""
    from playwright.sync_api import sync_playwright

    lst, _later, ids = _filled(client)
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1100, "height": 900}, locale="de-DE", has_touch=True)
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            _open_custom(page, served, lst)
            touch = context.new_cdp_session(page)

            def finger(kind: str, x: float, y: float) -> None:
                points = [] if kind == "touchEnd" else [{"x": x, "y": y}]
                touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

            start = _box(page, f'[data-order-id="{ids["a"]}"]')
            goal = _box(page, f'[data-order-id="{ids["c"]}"]')
            x, y = start["x"] + start["w"] - 40, start["y"] + start["h"] / 2
            # A quick swipe: no lift, no order.
            finger("touchStart", x, y)
            finger("touchMove", x, y + 30)
            finger("touchEnd", x, y + 30)
            time.sleep(0.7)
            swiped = page.query_selector('[data-testid="entries-order-ghost"]') is None
            calls_before = _custom(client, lst)
            finger("touchStart", x, y)
            time.sleep(0.7)
            lifted = page.query_selector('[data-testid="entries-order-ghost"]') is not None
            target_y = goal["y"] + goal["h"] * 0.8
            for step in range(1, 6):
                finger("touchMove", x, y + (target_y - y) * step / 5)
                time.sleep(0.05)
            finger("touchEnd", x, target_y)
            page.wait_for_function(f"[...document.querySelectorAll('[data-testid=\"entry-order\"]')].map(r => r.dataset.orderId).indexOf('{ids['a']}') === 2")
            time.sleep(0.3)
            after = _custom(client, lst)
            where = page.url
        finally:
            chromium.close()
    assert problems == []
    assert swiped is True
    assert calls_before == [ids[name] for name in "dcba"]
    assert lifted is True
    assert after == [ids[name] for name in "dcab"]
    assert where.endswith(f"/lists/{lst}")
