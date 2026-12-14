"""MARK-32 in a real Chromium: the built extension (``node extension/build.mjs``) and the built page
(``frontend/dist``, ``npm run build``) against this test's server. A page on 127.0.0.1 shows its content only with a
cookie of the browser; the extension saves it, takes the screenshot of the visible part and the page's HTML in the
browser and sends both; the server keeps them as a version "aus dem Browser", without what was typed into the form,
and nexmark's page marks it. Runs only with ``NEXMARK_TEST_BROWSER=1``.

Chromium gives the extension the page and its screenshot only after a click on its symbol (activeTab), which a script
cannot give, and a host right for the page alone does not allow the screenshot; the copy loaded here has all pages as
host rights instead, the rest is the built extension as it is."""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image
from sqlalchemy import select

from app.config import PROJECT_DIR
from app.db import SessionLocal
from app.models_archive import BROWSER, Version
from app.security import SESSION_COOKIE
from app.services import archive

from .test_mark13 import _connect
from .test_mark26_browser import _session, served  # noqa: F401  (the fixture)

pytestmark = pytest.mark.skipif(not os.environ.get("NEXMARK_TEST_BROWSER"), reason="needs Chromium")

BUILT = PROJECT_DIR / "extension" / "dist" / "chromium"
SIGNED_IN = """<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Bestellung 4711</title>
<link rel="icon" href="data:,"><style>.paid { color: rgb(0, 128, 0) }</style></head>
<body style="font: 16px sans-serif; padding: 40px; background: #fff">
<h1>Bestellung 4711</h1><p class="paid">Bezahlt am 12.12.2026</p>
<form><input id="who" name="who" value="vorgabe"><input type="password" id="secret"><input type="hidden" value="sitzung-abc"></form>
<script>window.stolen = 1</script></body></html>"""


class Shop(BaseHTTPRequestHandler):
    """The order page shows itself only to the browser with the cookie; everybody else gets 401."""

    def do_GET(self) -> None:
        signed_in = "konto=ja" in (self.headers.get("Cookie") or "")
        body = SIGNED_IN.encode() if signed_in else b"Bitte anmelden"
        self.send_response(200 if signed_in else 401)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        return


def _wait(page, check, what: str, seconds: float = 20.0):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            return found
        page.wait_for_timeout(200)
    raise AssertionError(f"waited in vain for {what}")


def test_ac1_ac2_ec2_the_extension_sends_screenshot_and_page_of_a_signed_in_page(client, account, served, tmp_path):  # noqa: F811
    """MARK-32 AC-1, AC-2, AC-5, EC-2: in Chromium, saving with the box sends the visible part as a JPEG and the page's
    HTML; the typed value, the password, the hidden field and the script stay in the browser; the page marks the
    version "aus dem Browser"."""
    from playwright.sync_api import sync_playwright

    if not (BUILT / "manifest.json").is_file():
        pytest.skip("extension/dist is missing: node extension/build.mjs")
    shop = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    local = f"http://127.0.0.1:{shop.server_port}"
    order = local + "/konto/bestellung/4711"
    pictures = tmp_path / "pictures"
    pictures.mkdir()
    work = tempfile.mkdtemp(prefix="nexmark-mark32-")
    copy = os.path.join(work, "extension")
    shutil.copytree(BUILT, copy)
    with open(os.path.join(copy, "manifest.json"), encoding="utf-8") as file:
        manifest = json.load(file)
    manifest["permissions"].append("tabs")
    # The click on the symbol (activeTab) lets the browser take the screenshot; a script cannot click, and a host right
    # alone is not enough for it, so this copy has all pages instead.
    manifest["host_permissions"] = ["<all_urls>"]
    with open(os.path.join(copy, "manifest.json"), "w", encoding="utf-8") as file:
        json.dump(manifest, file)
    token, _ = _connect(client)
    got: dict = {}
    try:
        with sync_playwright() as driver:
            context = driver.chromium.launch_persistent_context(
                os.path.join(work, "profile"), channel="chromium", headless=True, locale="de-DE",
                viewport={"width": 1000, "height": 700},
                args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}", "--lang=de-DE"],
            )
            try:
                worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
                extension_id = worker.url.split("/")[2]
                context.add_cookies([{"name": "konto", "value": "ja", "url": local},
                                     {"name": SESSION_COOKIE, "value": _session(account.id), "url": served}])
                popup = context.new_page()
                popup.goto(f"chrome-extension://{extension_id}/popup.html")
                popup.evaluate(
                    "(k) => chrome.storage.local.set({ server: k.server, token: k.token, lastServer: '127.0.0.1',"
                    " account: { id: k.account, name: 'probe', display_name: 'Probe' } })",
                    {"server": served, "token": token, "account": account.id},
                )
                popup.reload()
                _wait(popup, lambda: popup.evaluate("async () => !!(await chrome.storage.local.get('state')).state?.capture"),
                      "the server's state with the page from the browser")
                page = context.new_page()
                page.goto(order)
                page.fill("#who", "getippt-name")
                page.fill("#secret", "geheim-passwort")
                page.bring_to_front()
                tab_id = popup.evaluate("async (url) => (await chrome.tabs.query({ url }))[0].id", order)
                saved = popup.evaluate(
                    "(t) => chrome.runtime.sendMessage({ type: 'save', target: { url: t.url, title: 'Bestellung 4711',"
                    " tabId: t.id }, listId: null, capture: true })",
                    {"url": order, "id": tab_id},
                )
                got["saved"] = saved
                entry_id = saved["value"]["answer"]["entry"]["id"]
                result = _wait(popup, lambda: popup.evaluate(
                    "(id) => chrome.runtime.sendMessage({ type: 'captured', entryId: id }).then((a) => a.value)", entry_id),
                    "the result of the sending")
                got["result"] = result
                with SessionLocal() as db:
                    version = db.scalars(select(Version).where(Version.entry_id == entry_id)).first()
                    got["reason"] = version.reason if version else None
                    folder = archive.version_dir(version) if version else None
                    got["shot"] = (folder / archive.SHOT).read_bytes() if folder and (folder / archive.SHOT).is_file() else b""
                    got["html"] = ((folder / archive.HTML_FILE).read_text(encoding="utf-8")
                                   if folder and (folder / archive.HTML_FILE).is_file() else "")
                    got["text"] = version.text if version else ""
                    got["final_url"] = version.final_url if version else ""
                shown = context.new_page()
                shown.set_viewport_size({"width": 1280, "height": 1000})
                shown.goto(f"{served}/entries/{entry_id}")
                shown.wait_for_selector('[data-testid="archive-from-browser"]')
                got["mark"] = shown.locator('[data-testid="archive-from-browser"]').inner_text()
                got["visible"] = shown.locator('[data-testid="archive-newest"]').inner_text()
                shown.screenshot(path=str(pictures / "mark32-fassung.png"), full_page=True)
                keep = os.environ.get("NEXMARK_TEST_PICTURES")
                if keep:
                    shutil.copy(pictures / "mark32-fassung.png", keep)
            finally:
                context.close()
    finally:
        shop.shutdown()
        shutil.rmtree(work, ignore_errors=True)

    assert got["saved"]["ok"], got["saved"]
    result = got["result"]
    assert result["problems"] == [], result
    assert result["sent"]["shot"] > 0 and result["sent"]["html"] > 0, result
    assert got["reason"] == BROWSER
    picture = Image.open(io.BytesIO(got["shot"]))
    assert picture.format == "JPEG"
    assert picture.size[0] >= 900, picture.size
    html = got["html"]
    assert "Bezahlt am 12.12.2026" in html
    # The page's style went along, read in the browser.
    assert "rgb(0, 128, 0)" in html or "color: green" in html
    for secret in ("getippt-name", "vorgabe", "geheim-passwort", "sitzung-abc", "window.stolen", "<script"):
        assert secret not in html, secret
    assert "Bezahlt am 12.12.2026" in got["text"]
    assert got["final_url"] == order
    assert got["mark"] == "aus dem Browser"
    assert "nur sichtbarer Teil" in got["visible"]
