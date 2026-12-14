"""Loads the built extension into a real Chromium and runs it against a running nexmark (MARK-13), by hand:

    backend/.venv/bin/python extension/test/load_chromium.py http://localhost:5721 <setup code> <folder for pictures>

A fresh nexmark gets the operator account "probe" with the setup code (later runs sign in as it); it must serve its
pages at that address (Vite in development). What it checks: the extension starts (service worker, messages of the
browser's language), the popup's first start, connecting with "Erlauben" on nexmark's page (code, PKCE, key), saving
a page, the saved addresses for the symbol, the popup when connected, and "Trennen" ending the key.

Chromium asks for the optional rights (tabs, the server) only inside a click on the popup, which a script cannot give;
the copy loaded here has them in its manifest instead. Everything else is the built extension as it is.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
BUILT = HERE.parent / "dist" / "chromium"
PUMP: list = []
KEPT_WITH_KEY = "async () => { const all = await chrome.storage.local.get(null); return all.token ? all : null }"
SAVE = "(url) => chrome.runtime.sendMessage({ type: 'save', target: { url, title: 'Probe-Seite' }, listId: null })"


def wait_for(check, what: str, seconds: float = 15.0, about=lambda: ""):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            return found
        # Playwright's own wait: a plain sleep would hold back its events (new tabs).
        PUMP[0].wait_for_timeout(200)
    raise SystemExit(f"FAILED: {what} {about()}")


def main() -> None:
    server, code, pictures = sys.argv[1].rstrip("/"), sys.argv[2], Path(sys.argv[3])
    pictures.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="nexmark-ext-"))
    copy = work / "extension"
    shutil.copytree(BUILT, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["permissions"].append("tabs")
    manifest["host_permissions"] = [server + "/*"]
    (copy / "manifest.json").write_text(json.dumps(manifest, indent=2))

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(work / "profile"),
            channel="chromium",
            headless=True,
            locale="de-DE",
            args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}", "--lang=de-DE"],
        )
        try:
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
            extension_id = worker.url.split("/")[2]
            print("loaded:", extension_id)

            # The operator account, signed in in this browser.
            answer = context.request.post(
                server + "/api/setup",
                data={"code": code, "display_name": "Probe", "name": "probe", "email": "",
                      "password": "probe-password-2026", "password_confirm": "probe-password-2026", "language": "de"},
                headers={"X-Nexmark-Client": "load-test-chromium"},
            )
            if not answer.ok:
                # Set up by an earlier run: sign in instead.
                answer = context.request.post(
                    server + "/api/auth/login", data={"name": "probe", "password": "probe-password-2026"},
                    headers={"X-Nexmark-Client": "load-test-chromium"},
                )
                if not answer.ok:
                    raise SystemExit(f"FAILED: sign-in {answer.status} {answer.text()}")

            popup = context.new_page()
            popup.set_viewport_size({"width": 380, "height": 560})
            PUMP.append(popup)
            popup.goto(f"chrome-extension://{extension_id}/popup.html")
            popup.wait_for_selector('[data-view="setup"]')
            title = popup.locator("h1").inner_text()
            if title != "Mit deinem nexmark verbinden":
                raise SystemExit(f"FAILED: popup title {title!r}")
            popup.screenshot(path=str(pictures / "1-setup.png"))
            print("popup first start:", title)

            # "Im Browser bestätigen", as the popup sends it after the rights.
            started = popup.evaluate("(server) => chrome.runtime.sendMessage({ type: 'connect', server })", server)
            if not (started.get("ok") and started["value"].get("ok")):
                raise SystemExit(f"FAILED: connect {started}")
            page = wait_for(
                lambda: next((tab for tab in context.pages if "/extension/connect?" in tab.url), None),
                "connect tab",
                about=lambda: [tab.url for tab in context.pages],
            )
            page.wait_for_selector('[data-testid="connect-allow"]')
            page.screenshot(path=str(pictures / "2-connect.png"))
            page.click('[data-testid="connect-allow"]')
            page.wait_for_selector('[data-testid="connect-done"]')
            kept = wait_for(
                lambda: popup.evaluate(KEPT_WITH_KEY),
                "key after Erlauben",
            )
            if not kept["token"].startswith("nmk_"):
                raise SystemExit("FAILED: no nmk_ key")
            print("connected as:", kept["account"]["display_name"], "connection:", kept["connection"]["name"])

            # Saving a page (the click on the symbol saves the active tab; here the popup's own message).
            saved = popup.evaluate(SAVE, "https://example.com/nexmark-load-test?utm_source=x")
            if not saved.get("ok") or saved["value"]["view"] != "saved":
                raise SystemExit(f"FAILED: save {saved}")
            entry = saved["value"]["answer"]["entry"]
            print("saved:", entry["title"], "in", entry["list"]["name"] or "Eingang")
            again = popup.evaluate(SAVE, "https://example.com/nexmark-load-test#top")
            print("same page again:", again["value"]["answer"]["state"])
            index = wait_for(
                lambda: (popup.evaluate("() => chrome.storage.local.get('saved')").get("saved") or {}).get("items"),
                "saved addresses",
            )
            print("saved addresses kept in the browser:", index)

            page.goto(server + "/settings/extension")
            page.wait_for_selector('[data-testid="connections"]')
            page.set_viewport_size({"width": 1280, "height": 1100})
            page.screenshot(path=str(pictures / "4-settings.png"), full_page=True)
            first = page.locator('[data-testid="connections"]').inner_text().splitlines()[0]
            print("settings, connected browsers:", first)

            popup.bring_to_front()
            popup.reload()
            popup.wait_for_selector('[data-view="connected"]')
            popup.screenshot(path=str(pictures / "3-connected.png"))
            print("popup on its own page:", popup.locator('[data-testid="blocked"] strong').inner_text())

            popup.click('[data-testid="disconnect"]')
            popup.wait_for_selector('[data-view="setup"]')
            request = urllib.request.Request(
                server + "/api/extension/state", headers={"Authorization": "Bearer " + kept["token"]}
            )
            try:
                urllib.request.urlopen(request, timeout=10)
                raise SystemExit("FAILED: key still works after Trennen")
            except urllib.error.HTTPError as error:
                print("after Trennen the key gets:", error.code)
            print("OK")
        finally:
            context.close()
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
