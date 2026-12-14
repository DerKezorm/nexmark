"""Loads the built extension into a real Chromium and runs the demo, without any nexmark (MARK-13), by hand:

    backend/.venv/bin/python extension/test/demo_chromium.py <folder for pictures>

A small page with a price block is served from 127.0.0.1 for the test. What it checks: "Try demo" in the popup's first
start, the hint on top, the example lists, saving that page, saving all tabs of the window into a list, the area picker on it with "Watch", "End demo" back to the
first start, the screenshot and the page in the demo (MARK-32), and that the extension sent no request at all: every request the browser makes is recorded, and only the
test page's own are allowed.

Chromium asks for the optional right to read the tabs only inside a click on the popup, and gives the extension the
page only after a click on its symbol (activeTab); a script can do neither, so the copy loaded here has both in its
manifest instead (the right to the test page alone). Everything else is the built extension as it is.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Requests of the extension's service worker show up only with this.
os.environ.setdefault("PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS", "1")

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
BUILT = HERE.parent / "dist" / "chromium"
PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Kaffeemaschine Barista 3</title>
<link rel="icon" href="data:,">
<link rel="alternate" type="application/rss+xml" title="Kaffee-Blog" href="/feed.xml"></head><body style="font: 16px sans-serif; padding: 40px">
<h1>Kaffeemaschine Barista 3</h1><div id="price" style="font-size: 28px"><b>349,00 €</b></div><p>Auf Lager</p>
</body></html>"""


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        return


def wait_for(page, check, what: str, seconds: float = 10.0):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            return found
        page.wait_for_timeout(200)
    raise SystemExit(f"FAILED: {what}")


def main() -> None:
    pictures = Path(sys.argv[1])
    pictures.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="nexmark-demo-"))
    site = work / "site"
    site.mkdir()
    (site / "index.html").write_text(PAGE, encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    local = f"http://127.0.0.1:{server.server_port}"
    copy = work / "extension"
    shutil.copytree(BUILT, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["permissions"].append("tabs")
    # In the browser a click on the symbol gives the extension the page and its screenshot (activeTab); a script
    # cannot click it, and a host right for the page alone does not allow the screenshot.
    manifest["host_permissions"] = ["<all_urls>"]
    (copy / "manifest.json").write_text(json.dumps(manifest, indent=2))

    requests: list[str] = []
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(work / "profile"),
            channel="chromium",
            headless=True,
            locale="de-DE",
            args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}", "--lang=de-DE"],
        )
        context.on("request", lambda request: requests.append(request.url))
        try:
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
            extension_id = worker.url.split("/")[2]
            print("loaded:", extension_id)

            shop = context.new_page()
            shop.goto(local + "/index.html")
            popup_url = f"chrome-extension://{extension_id}/popup.html"
            popup = context.new_page()
            popup.set_viewport_size({"width": 380, "height": 640})
            popup.goto(popup_url)
            popup.wait_for_selector('[data-view="setup"]')
            assert popup.locator('[data-testid="try-demo"]').inner_text() == "Demo ausprobieren"
            popup.screenshot(path=str(pictures / "demo-1-erster-start.png"))
            print("first start: Demo ausprobieren")

            popup.click('[data-testid="try-demo"]')
            popup.wait_for_selector('[data-testid="demo-banner"]')
            banner = popup.locator('[data-testid="demo-banner"]').inner_text()
            assert "Demo ohne Server" in banner and "Demo beenden" in banner, banner
            lists = popup.locator('[data-testid="demo-lists"] li').all_inner_texts()
            assert len(lists) == 4 and lists[2].startswith("Wunschliste"), lists
            assert popup.locator('[data-testid="disconnect"]').count() == 0
            popup.screenshot(path=str(pictures / "demo-2-verbunden.png"))
            print("demo: hint, example lists", lists)

            tab_id = popup.evaluate("async (url) => (await chrome.tabs.query({ url }))[0].id", local + "/index.html")
            saved = popup.evaluate(
                "(t) => chrome.runtime.sendMessage("
                "{ type: 'save', target: { url: t.url, title: 'Barista 3', tabId: t.id }, listId: null })",
                {"url": local + "/index.html", "id": tab_id},
            )
            assert saved["ok"] and saved["value"]["view"] == "saved", saved
            entry = saved["value"]["answer"]["entry"]
            assert entry["list"]["name"] == "Wunschliste", entry
            print("saved into", entry["list"]["name"])

            # MARK-32 AC-12: "Bildschirmfoto und Seite mitschicken" in the demo takes both in the browser and keeps
            # only their sizes and a small picture; nothing leaves the browser.
            shop.bring_to_front()
            sent = popup.evaluate(
                "(m) => chrome.runtime.sendMessage(m)", {"type": "capture", "entryId": entry["id"], "tabId": tab_id}
            )
            assert sent["ok"] and sent["value"]["demo"] and sent["value"]["problems"] == [], sent
            assert sent["value"]["sent"]["shot"] > 0 and sent["value"]["sent"]["html"] > 0, sent
            kept = popup.evaluate("async () => (await chrome.storage.local.get('demo')).demo.captures")
            assert len(kept) == 1 and kept[0]["thumb"].startswith("data:image/jpeg"), kept
            assert len(kept[0]["thumb"]) < 70_000, len(kept[0]["thumb"])
            stored = popup.evaluate("async () => JSON.stringify(await chrome.storage.local.get(null))")
            assert "Auf Lager" not in stored, "the page itself was kept"
            print("demo capture: screenshot", sent["value"]["sent"]["shot"], "page", sent["value"]["sent"]["html"])

            # The popup over the page, as after a click on the symbol: its question for the active tab gets the page.
            over = context.new_page()
            over.set_viewport_size({"width": 380, "height": 640})
            over.add_init_script(
                "const ask = chrome.tabs.query.bind(chrome.tabs);"
                f"chrome.tabs.query = async (info) => info.active ? [await chrome.tabs.get({tab_id})] : ask(info);"
            )
            over.goto(popup_url)
            over.wait_for_selector('[data-view="saved"]')
            assert over.locator('[data-testid="open-entry"]').count() == 0
            assert over.locator('[data-testid="demo-banner"]').count() == 1
            over.screenshot(path=str(pictures / "demo-3-gespeichert.png"))
            # MARK-30 AC-7: the page names a feed; the demo checks and subscribes it without fetching anything.
            over.wait_for_selector('[data-testid="feed-offer"]')
            over.click('[data-testid="feed-offer"]')
            over.wait_for_selector('[data-view="feed"]')
            wait_for(over, lambda: "Artikeln" in over.locator('[data-testid="feed-found"]').inner_text(), "the checked feed")
            assert over.locator('[data-testid="feed-name"]').input_value() == "Kaffee-Blog"
            over.screenshot(path=str(pictures / "demo-4b-feed.png"))
            over.click('[data-testid="feed-subscribe"]')
            over.wait_for_selector('[data-view="feed-done"]')
            done = over.locator('[data-testid="feed-done"]').inner_text()
            assert "Kaffee-Blog" in done, done
            assert not any(each.endswith("/feed.xml") for each in requests), requests
            over.close()
            print("popup over the page: saved, hint on top, nothing to open in nexmark; feed:", done)

            # MARK-25: "Alle Tabs speichern …" with the web pages of the window, into the list of the page saved above.
            second = context.new_page()
            second.goto(local + "/index.html?seite=2")
            # The popup opens over the newest page and saves it first; the link is there in either view.
            popup.goto(popup_url)
            popup.wait_for_selector('[data-testid="all-tabs"]')
            popup.click('[data-testid="all-tabs"]')
            popup.wait_for_selector('[data-view="tabs"]')
            count = popup.locator('[data-testid="tabs-count"]').inner_text()
            assert count == "2 Tabs in diesem Fenster", count
            popup.click('[data-testid="tabs-choice"] >> text=Wunschliste')
            popup.screenshot(path=str(pictures / "demo-5-alle-tabs.png"))
            popup.click('[data-testid="tabs-save"]')
            popup.wait_for_selector('[data-view="tabs-done"]')
            result = popup.locator('[data-testid="tabs-result"]').inner_text()
            assert result in ("1 gespeichert, 1 schon in der Liste", "0 gespeichert, 2 schon in der Liste"), result
            popup.screenshot(path=str(pictures / "demo-6-alle-tabs-gespeichert.png"))
            second.close()
            print("all tabs:", count, "->", result)

            # "Wächter einrichten" in the demo: the picker on the page.
            watch = {"type": "openWatch", "entryId": entry["id"], "tabId": tab_id}
            popup.evaluate("(m) => chrome.runtime.sendMessage(m)", watch)
            shop.bring_to_front()
            wait_for(shop, lambda: shop.locator("nexmark-area-picker").count() > 0, "picker on the page")
            shop.click("#price b")
            # The bar is a page of the extension in a frame: the page's own script sees no list and cannot reach in.
            wait_for(shop, lambda: any("/area.html#" in each.url for each in shop.frames), "the bar's frame")
            bar = next(each for each in shop.frames if "/area.html#" in each.url)
            bar.wait_for_selector('[data-testid="area-bar"]')
            picked = bar.locator('[data-testid="area-picked"]').inner_text()
            assert "Preisblock" in picked and "Wunschliste" in picked, picked
            seen = shop.evaluate(
                "() => { const host = document.querySelector('nexmark-area-picker');"
                " let inside = 'readable'; try { inside = window.frames[0].document.body.innerText } catch (e) { inside = 'blocked' }"
                " return { root: host && host.shadowRoot === null, text: document.documentElement.innerText, inside } }"
            )
            assert seen["root"] is True, seen
            assert "Wunschliste" not in seen["text"] and "Küche" not in seen["text"], seen
            assert seen["inside"] == "blocked", seen
            shop.screenshot(path=str(pictures / "demo-4-bereich.png"))
            # With the keyboard, as EC-18 asks: the automated mouse of this test does not reach into a frame of an
            # extension on a page (the page gets the click); a real click is checked by hand.
            bar.focus('[data-testid="area-watch"]')
            shop.keyboard.press("Enter")
            bar.wait_for_selector('[data-testid="area-done"]')
            print("the page sees no list of the bar:", seen["inside"])
            kept = popup.evaluate("async () => (await chrome.storage.local.get('demo')).demo")
            watched = next(each for each in kept["entries"] if each["id"] == entry["id"])
            assert any(spec.get("area", {}).get("name") == "Preisblock" for spec in watched["watchers"]), watched
            print("area watched:", picked)

            popup.goto(popup_url)
            popup.wait_for_selector('[data-testid="end-demo"]')
            popup.click('[data-testid="end-demo"]')
            popup.wait_for_selector('[data-view="setup"]')
            assert popup.locator('[data-testid="demo-banner"]').count() == 0
            left = popup.evaluate("async () => Object.keys(await chrome.storage.local.get(null))")
            assert not {"demo", "token", "server", "saved"} & set(left), left
            print("ended: first start again, nothing kept", left)
        finally:
            context.close()
            server.shutdown()

    outside = [url for url in requests if not url.startswith((local + "/", "chrome-extension://", "data:"))]
    if outside:
        raise SystemExit(f"FAILED: requests outside the test page: {outside}")
    print(f"requests: {len(requests)}, none outside the test page")
    shutil.rmtree(work, ignore_errors=True)
    print("OK")


if __name__ == "__main__":
    main()
