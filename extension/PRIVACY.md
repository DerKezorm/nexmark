# Privacy policy of the nexmark browser extension

The nexmark extension for Chrome, Edge (and other Chromium browsers) and Firefox works with a nexmark server of your
own. nexmark is self-hosted: the server belongs to you or to whoever runs it for you, never to the developer of the
extension.

## What the extension sends, and where

- The address and title of the pages you save, and what you type in the extension's window (list, title, note, tags,
  a watcher). With "Save all tabs …", the addresses and titles of the web pages open in that window, only after the
  click. When you save a page, the extension can also send the copy your own browser shows: a screenshot and the
  page's HTML.
- Only to the nexmark server you connected. No other host is ever asked.
- Nothing goes to the developer, to analytics or to any third party. There is no tracking and no advertising.

## What stays in the browser

- The address of your server and the extension's own key.
- The list of addresses saved in your account, so that the symbol can show whether the page you are on is saved. The
  address of the tab is compared in the browser; the pages you visit are never sent.
- Pages waiting to be sent while your server does not answer.
- In the demo ("Try demo"): the example lists and what you save there, until "End demo". The demo makes no network
  requests at all.

## What the extension never reads

Bookmarks, history, downloads, cookies and web requests. Bookmarks come into nexmark only through nexmark's own
import, when you start it.

## Ending it

The extension's key can be ended at any time in nexmark under Settings › Extension and bookmarks. Removing the
extension deletes everything it kept in the browser. What you saved stays on your server, under your control.

## Questions

Open an issue at https://github.com/DerKezorm/nexmark/issues. For a security problem, see
[SECURITY.md](../SECURITY.md).
