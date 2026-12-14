# Store listing (Chrome Web Store, Microsoft Edge Add-ons, Firefox Add-ons)

The same text for all three stores. Nothing here is submitted yet.

## Name

nexmark

## Summary (at most 132 characters)

Save pages to lists and know when they change. Requires your own nexmark server (self-hosted). Works without AI.

## Category

Productivity (Chrome, Edge) / Bookmarks (Firefox)

## Description

Requires your own nexmark server. nexmark is self-hosted.

nexmark keeps the pages you want to come back to in lists, archives each page with its text and a screenshot, and
tells you when a page, a price or a word on it changes, or when the page is gone. This extension is the quick way in
from your browser:

- One click on the symbol saves the page into your default list. The small window that opens lets you pick another
  list, change the title, add a note and tags.
- Ctrl+Shift+S chooses the list with the keyboard. Search, arrow keys, Enter.
- Right-click a link to save it without opening it.
- "Save all tabs …" saves every web page open in the window into one list, up to 100 at once.
- Ctrl+Shift+B picks an area of the page to watch, such as a price block. nexmark checks it on its schedule and tells
  you when it changes.
- The symbol shows whether the page you are on is saved, and whether it changed since your last visit.
- If your server does not answer (you are away from home, no VPN), pages wait in the browser and are sent once it
  answers again.

Works without AI. Every check is a plain comparison of the page; nothing is sent to an AI service.

Private by design: the extension sends only what you save, to your own server. Which pages you visit stays in your
browser. It compares the address of a tab with the list of saved addresses it keeps itself.

Connecting: enter the address of your nexmark server, confirm in the tab that opens, done. The extension gets its own
key, which you can end at any time in nexmark under Settings › Extension and bookmarks.

No server yet? nexmark is self-hosted. To test without a server, choose "Try demo" in the extension's window: it works
with example lists that stay in your browser, sends nothing anywhere, and "End demo" removes them again.

## Links

- Homepage / website: https://github.com/DerKezorm/nexmark
- Support: https://github.com/DerKezorm/nexmark/issues
- Privacy policy: https://github.com/DerKezorm/nexmark/blob/main/extension/PRIVACY.md

## Notes for the reviewers

The same note for the Chrome Web Store, Microsoft Edge Add-ons and Firefox Add-ons (field "Notes for reviewers" /
"Notes to reviewer" / "Notes for Reviewers"):

> nexmark is self-hosted. To test without a server, choose "Try demo" in the extension's window. No account or server
> is needed. The demo works with example lists kept only in the browser and makes no network requests at all.
>
> What to try: open any web page (for example https://example.org/, already saved in the demo) and click the toolbar
> symbol to save it; change the list, title, note or tags in the window. Press Ctrl+Shift+S to choose a list (search,
> arrow keys, Enter, or create a new list). Right-click a link › "Save to nexmark". Press Ctrl+Shift+B, click a block
> on the page (a price, for example) and choose "Watch". https://example.com/ shows the symbol for a saved page that
> changed. In the window without a page to save (a new tab), tick "Pretend the server is down" and save a page to see
> how pages wait and are sent later. In that window, "Save all tabs …" asks for the right to read the tabs and saves
> the web pages of the window into the list you choose. Below the saved page, "Subscribe to this page's feed …" shows
> the feed a page names in its head (in the demo, on a page without one, an example feed); subscribing it in the demo
> puts three example articles into the chosen list, still without any network request. "End demo" at the top removes
> everything and returns to connecting.

## Images

- Store icon: `icon-128.png`
- Small promo tile (440x280): `promo-small.png` (from `promo-small.svg`)
- Marquee (1400x560): `promo-marquee.png` (from `promo-marquee.svg`)
- Screenshots (1280x800): to be taken from a running nexmark before submitting.

## Privacy

- Single purpose: save web pages to the user's own nexmark server and show whether the current page is saved there.
- Data sent: the address and title of pages the user saves (with "Save all tabs …", of the web pages open in that
  window, only after the click), and what the user types in the popup (list, title, note,
  tags, watcher). When saving, also the copy of the page the user's own browser shows (a screenshot and the page's
  HTML). Only to the server the user connected. No analytics, no third parties.
- Data kept in the browser: the server address, the extension's key, the list of the account's saved addresses, pages
  waiting to be sent. In the demo: the example lists and what the user saves there, until "End demo".
- Firefox `data_collection_permissions`: none (nothing goes to the developer; the user's own server is the user's).

## Firefox

The extension is bundled with esbuild. Firefox Add-ons asks for the source code of bundled extensions: submit the
`extension/` folder together with `frontend/src/i18n/{de,en}.json` and the build steps from `extension/README.md`.
