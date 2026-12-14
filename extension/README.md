# nexmark browser extension

One code for Chrome, Edge (and other Chromium browsers) and Firefox, Manifest V3. It needs a nexmark server of your
own; it talks to nothing else.

## Build

```sh
cd frontend && npm ci        # esbuild comes with the frontend's tools
cd .. && node extension/build.mjs
```

This writes `extension/dist/chromium/` and `extension/dist/firefox/` (unpacked) and one ZIP per browser,
`extension/dist/nexmark-chromium-<version>.zip` and `extension/dist/nexmark-firefox-<version>.zip`. The texts come
from nexmark's own `frontend/src/i18n/{de,en}.json` (section `extension`) and become the browser's `_locales`.
The toolbar symbols and store images come from `scripts/icons.sh` (needs `rsvg-convert`).

## Load it by hand

- Chrome, Edge, Brave: `chrome://extensions` (or `edge://extensions`), switch on developer mode, "Load unpacked",
  choose `extension/dist/chromium`.
- Firefox: `about:debugging#/runtime/this-firefox`, "Load Temporary Add-on…", choose
  `extension/dist/firefox/manifest.json`. It stays until Firefox closes.

Then click the symbol, enter your nexmark's address and confirm in the tab that opens.

No server at hand? "Try demo" under connecting runs the extension against example lists kept only in the browser:
saving, the list choice, the menu on links, the symbol, watching an area and a pretended server outage all work, and
nothing goes to the network. "End demo" removes it all and returns to connecting.

## How it works

- `src/core.ts` does the work (saving, the queue, the symbol, connecting, the menu on links, watching an area);
  `src/background.ts` wires it to the browser's events, `src/messages.ts` is what the popup and the page scripts ask.
- Connecting: the extension opens `<server>/extension/connect` with a PKCE challenge; the account allows it there;
  the code in the address of the next page becomes a key of its own (`nmk_…`), which the account can end in nexmark
  under Settings › Extension and bookmarks.
- The symbol shows whether a page is saved by comparing the tab's address with the saved addresses the extension
  keeps (`GET /api/extension/saved`). The pages you visit are never sent.
- Pages saved while the server does not answer wait in the browser and go once it answers.
- Watching an area: `src/picker.ts` on the page draws only the hint and the frame around the block (closed shadow
  root); the bar with the lists is `src/area.html` (`area.ts`), a page of the extension in a frame there. The page
  gets nothing but the number of the run, so it can neither read the account's lists nor click the bar.
- The server's side: `backend/app/routers/extension.py`.
- The demo: `src/demo.ts` answers the same calls from `storage.local` (key `demo`); `core` sends every call there while
  the demo runs. Pages that waited for a server before the demo are set aside and come back when it ends.

## Tests

- `frontend/src/mark13.extension.test.ts` runs the extension against stand-ins for the browser and for nexmark
  (vitest, with the frontend's tests).
- `extension/test/load_chromium.py` loads the built extension into a real Chromium against a running nexmark
  (see its first lines).
- `extension/test/demo_chromium.py` loads the built extension into a real Chromium and runs the demo, without any
  nexmark; it fails on any request outside its own test page.
- `extension/test/url-keys.json` holds addresses with the keys the server makes of them, so both sides agree.

## Stores

Texts, permission reasons and images for the stores are in `store/`. Nothing is submitted.

## Privacy

What the extension sends, keeps and never reads: [PRIVACY.md](PRIVACY.md).
