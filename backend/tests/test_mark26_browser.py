"""MARK-26 in a real Chromium: the built page (``frontend/dist``, ``npm run build`` first) against this test's server.
Choosing words with the mouse shows the bar, a colour makes the highlight, it stands at the same place after reloading,
a note goes onto it and stays, the size of the text stays, and a link to the highlight shows it. Runs only with
``NEXMARK_TEST_BROWSER=1``."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.config import PROJECT_DIR
from app.db import SessionLocal
from app.main import app
from app.models import Account
from app.security import SESSION_COOKIE, start_session
from app.services import browser

from .test_mark4 import _versions, make_site
from .test_mark26 import ReadEngine, _saved

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

DIST = PROJECT_DIR / "frontend" / "dist"


@pytest.fixture
def site():
    return make_site()


@pytest.fixture
def engine() -> ReadEngine:
    made = ReadEngine()
    browser.ENGINE[0] = made
    return made


def _page_app(dist: Path):
    """The server's API, its assets and ``index.html`` for every other path (as ``main._mount_frontend`` does), without
    mounting the page into the app the other tests use."""
    from starlette.responses import FileResponse
    from starlette.staticfiles import StaticFiles

    assets = StaticFiles(directory=dist)
    index = dist / "index.html"

    async def serve(scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or path.startswith("/api/"):
            await app(scope, receive, send)
        elif path.startswith("/assets/") or (dist / path.lstrip("/")).is_file():
            await assets(scope, receive, send)
        else:
            await FileResponse(index)(scope, receive, send)

    return serve


@pytest.fixture
def served() -> Iterator[str]:
    import uvicorn

    if not (DIST / "index.html").is_file():
        pytest.skip("frontend/dist is missing: npm run build")
    server = uvicorn.Server(uvicorn.Config(_page_app(DIST), host="127.0.0.1", port=0, lifespan="off", log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def _session(account_id: int) -> str:
    with SessionLocal() as db:
        return start_session(db, db.get(Account, account_id), "127.0.0.1", "chromium")


def _drag_over(page, words: str) -> None:
    """Selects ``words`` in the reading text with the mouse, from the first letter to the last."""
    box = page.evaluate(
        """(words) => {
            const root = document.querySelector('[data-testid="reader-text"]')
            const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
            while (walker.nextNode()) {
              const node = walker.currentNode
              const at = node.data.indexOf(words)
              if (at < 0) continue
              const first = document.createRange(); first.setStart(node, at); first.setEnd(node, at + 1)
              const last = document.createRange(); last.setStart(node, at + words.length - 1); last.setEnd(node, at + words.length)
              const a = first.getBoundingClientRect(), b = last.getBoundingClientRect()
              return [a.left + 1, a.top + a.height / 2, b.right - 1, b.top + b.height / 2]
            }
            return null
        }""",
        words,
    )
    assert box is not None, words
    page.mouse.move(box[0], box[1])
    page.mouse.down()
    page.mouse.move((box[0] + box[2]) / 2, box[1], steps=5)
    page.mouse.move(box[2], box[3], steps=5)
    page.mouse.up()


def test_ac3_ac4_ac5_highlight_with_the_mouse_reload_note_and_jump(client, account, site, engine, served):
    """MARK-26 AC-3, AC-4, AC-5, AC-6 in Chromium: words chosen with the mouse, "Grün", the highlight after reloading,
    its note after reloading, the larger text after reloading, and the link ``?h=`` at the highlight."""
    from playwright.sync_api import sync_playwright

    entry = _saved(client, site)
    [version] = _versions(entry["id"])
    address = f"{served}/entries/{entry['id']}/read/{version.id}"
    problems: list[str] = []
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        try:
            context = chromium.new_context(viewport={"width": 1200, "height": 900}, locale="de-DE")
            context.add_cookies([{"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
            page = context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(address)
            page.wait_for_selector('[data-testid="reader-text"]')
            title = page.inner_text('[data-testid="reader-title"]')
            _drag_over(page, "eigenen Steg")
            page.wait_for_selector('[data-testid="reader-bar"]')
            page.click('[data-testid="reader-color-green"]')
            page.wait_for_selector('[data-testid="reader-mark"]')
            made = page.eval_on_selector_all('[data-testid="reader-mark"]', "marks => marks.map(m => [m.textContent, m.dataset.color])")
            page.click('[data-testid="reader-larger"]')
            page.reload()
            page.wait_for_selector('[data-testid="reader-mark"]')
            after = page.eval_on_selector_all('[data-testid="reader-mark"]', "marks => marks.map(m => [m.textContent, m.dataset.color])")
            size = page.eval_on_selector('[data-testid="reader-text"]', "node => node.style.fontSize")
            page.click('[data-testid="reader-mark"]')
            page.wait_for_selector('[data-testid="reader-remove"]')
            page.click('[data-testid="reader-note"]')
            page.fill('[data-testid="reader-note-text"]', "Für das Kanu")
            page.click('[data-testid="reader-note-save"]')
            page.wait_for_selector('[data-testid="reader-note-dialog"]', state="detached")
            page.reload()
            page.wait_for_selector('[data-testid="reader-mark"]')
            note = page.get_attribute('[data-testid="reader-mark"]', "title")
            mark_id = page.get_attribute('[data-testid="reader-mark"]', "data-hid")
            page.goto(f"{address}?h={mark_id}")
            page.wait_for_selector('[data-testid="reader-mark"].outline')
            jumped = page.eval_on_selector('[data-testid="reader-mark"]', "node => node.className.includes('outline')")
            page.goto(f"{served}/entries/{entry['id']}")
            page.wait_for_selector('[data-testid="highlights-box"]')
            box = page.inner_text('[data-testid="highlights-box"]')
        finally:
            chromium.close()
    assert title
    assert made == [["eigenen Steg", "green"]]
    assert after == made
    assert size == "19px"
    assert note == "Für das Kanu"
    assert jumped is True
    assert "Markierungen (1)" in box and "eigenen Steg" in box and "Für das Kanu" in box
    assert problems == []
