# nexmark

Collect links in lists and keep an eye on them. nexmark keeps a copy of each page you save, with its text and a
screenshot, and tells you when a page, a price or a word on it changes, or when the page is gone. Self-hosted, for a
family or a small group, and without AI: every check is a plain comparison of the page.

> **Early days.** Everything below is built and tested; there is no release yet, so keep a backup and open an issue
> when something is wrong.

![An entry: the screenshot of a tent in a shop, the price dropped from $349 to $279, the versions below, the watcher, note and tags on the right](docs/screenshots/entry.png)

*An entry. The newest copy of the page with its screenshot, PDF and HTML, every version below it, and on the right the
watcher that found the lower price, the note and the tags.*

## Screenshots

![Recent changes: a price drop, a changed paragraph, a new version number on a page, tickets that are no longer sold out](docs/screenshots/changes.png)

*Recent changes from all lists, in plain sentences: a price that dropped, a paragraph that changed, a word that
appeared or disappeared.*

![Two versions of a page compared: the removed paragraph in red, the new one in green](docs/screenshots/history.png)

*What changed, as text or as a picture, between any two versions of a page.*

![A list in masonry view: three cards with page screenshots, titles and tags](docs/screenshots/reading.png)

*Lists in rows, tiles or masonry, nested lists in the sidebar, colors and symbols for lists and entries.*

<p>
  <img src="docs/screenshots/phone.png" alt="Recent changes on a phone, with a bar for lists, changes, search and the account at the bottom" width="30%">
</p>

*On a phone nexmark installs from the browser as an app and takes links from the share menu.*

## What is there

- **Lists and entries.** Lists with colors and symbols, nested as deep as you like, shared lists in their own section.
  Entries with a title, a note, tags, a pin, a symbol and a color of their own; files (PDF, picture, HTML) as entries
  too. Rows, tiles or masonry with the columns and fields you choose, your own order by dragging, several entries at
  once (move, tag, trash, archive again), a trash that keeps things for 30 days.
- **A copy of every page.** Each page is fetched simply or, when it needs it, in a headless Chromium that runs only
  when asked; each version keeps the text, a full-page screenshot, a PDF and a single HTML file. A reading view with
  highlights and notes. How many versions to keep is set per list and for the server; copies can be made again for a
  selection, a list or everything, slowly and politely.
- **Watchers.** Any change (with a threshold and noise filter), a price that falls or rises, a word that appears or
  disappears, all on the whole page or on one area you click in the screenshot. From every 15 minutes to once a week,
  inherited from the list or set per entry. Pages that are gone are noticed after a few failures, never because your
  own connection was down.
- **Seeing what changed.** Recent changes from all lists, "Just changed" on entries, the history of every page with a
  text and a picture comparison.
- **Notices** in the app, by mail, through [ntfy](https://ntfy.sh) or [nexsift](https://github.com/DerKezorm/nexsift):
  at once, daily or weekly, per list and person, with quiet hours and a one-click unsubscribe.
- **Search** across titles, notes, tags, comments and the text of every archived version, with operators such as
  `tag:`, `list:`, `site:`, `is:`, `has:`, `before:`/`after:`, `-word` and `"a phrase"`.
- **Browser extension** for Chrome, Edge and Firefox: save the page or a link, choose the list with the keyboard,
  save all tabs of a window, pick an area to watch, see in the symbol whether a page is saved or changed, send the page
  as your browser shows it (for pages behind a sign-in), and pages wait in the browser while your server is out of
  reach. It sends nothing but what you save, to your own server; see [its privacy policy](extension/PRIVACY.md).
- **Without the extension:** a bookmarklet for any browser, and the share menu of the installed web app on a phone.
- **Together.** Share lists with other accounts to read or to edit; votes and comments in shared lists; a link for
  guests to a list or a single entry, with a password if you like, and RSS and Atom feeds of a list.
- **Feeds.** Subscribe to an RSS or Atom feed into a list.
- **Moving in and out.** Import browser bookmarks (HTML), Linkwarden, Pocket (CSV), Wallabag (JSON), Omnivore (ZIP)
  and nexmark's own ZIP; export as bookmarks HTML or a complete ZIP with every version.
- **For programs.** An MCP server for AI assistants, each key with its own rights and lists: read lists, save links,
  ask what changed. Changes made by a program are marked as such, and the riskier ones wait for your yes.
- **Accounts and operation.** Invitations, roles, a second factor (TOTP), passkeys, sign-in through OpenID Connect
  providers such as authentik, Pocket ID or Microsoft Entra ID, backups every night with a check before restoring, a
  log with four levels, system mail, a check for new versions that only the operator sees.
- German and English, light and dark, installable as a web app.

## Start

```yaml
services:
  nexmark:
    image: ghcr.io/derkezorm/nexmark:latest
    container_name: nexmark
    restart: unless-stopped
    ports:
      - "8720:8000"
    volumes:
      - ./data:/data
    environment:
      PUID: 1000
      PGID: 1000
      TZ: Europe/Berlin
```

Then `docker compose up -d`. Images for `linux/amd64` and `linux/arm64` go to the GitHub Container Registry and to
Docker Hub (`derkezorm/nexmark`) with every release, one tag per release and `latest`. There is no release yet: until
there is one, build the image from this repository (`build: .` instead of `image:`). The
[docker-compose.yml](docker-compose.yml) in this repository has the same service with every option explained.

Open `http://<your-host>:8720` and create the first account: it becomes the operator and needs the setup code from the
log (`docker logs nexmark`), or the one set in `NEXMARK_SETUP_TOKEN` (16 characters at least). Further accounts come
by invitation. nexmark runs at the root of its address, never under a subpath.

The image carries a headless Chromium for pages that need a browser to show their content; it starts only when asked
and reaches only public addresses. Addresses in your home network are saved but never fetched, unless the operator
allows it under Settings › Checks and keeping.

Locked out as the operator? A link to set a new password comes from inside the container:

```
docker exec -u nexmark nexmark python -m app.emergency reset-link <username or email>
```

## Browser extension

The extension is not in the stores yet. Build it from this repository (`extension/README.md` says how) and load it
unpacked; then click its symbol, enter the address of your nexmark and confirm in the tab that opens. "Try demo" shows
what it does without a server.

## Backups

A backup holds everything: accounts, lists, entries, watchers, every archived version of a page with its text and its
screenshot, votes, comments and all settings. Restored on a new server, the watchers go on from where the backup
stood. A backup of an older version comes up to date at the next start.

## Settings

| Variable | Meaning |
|---|---|
| `NEXMARK_DATA_DIR` | Database, the page archive (screenshots), backups, logs, added languages. In the container `/data`. A local disk, never a network share. |
| `NEXMARK_SETUP_TOKEN` | The code the first account needs, at least 16 characters. Without it nexmark makes one at every start until it is set up and writes it to the log. |
| `NEXMARK_SECOND_FACTOR_OFF` | Emergency only: `true` asks nobody for a second factor until it is removed. The log warns while it is set. |
| `NEXMARK_PUBLIC_URL` | The address people reach nexmark under (invitation links, the providers' redirect). Can also be set in the interface, which wins. |
| `NEXMARK_TRUSTED_PROXIES` | Addresses or networks of reverse proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` count. |
| `NEXMARK_OPERATOR_NETWORKS` | Networks the operator's settings may be changed from. Empty: from anywhere. |
| `NEXMARK_SECRET_KEY` | The key for the server's own secrets. Empty: a random one in the data folder. |
| `NEXMARK_SESSION_DAYS` | How long a sign-in in the browser lasts, in days (30). |
| `NEXMARK_COOKIE_SECURE` | `auto`, `true` or `false`: whether the sign-in cookie needs https. |
| `NEXMARK_LOG_LEVEL` | Overrides the log level set in the interface: `quiet`, `normal`, `detailed`, `trace`. |
| `NEXMARK_COOKIE_SUFFIX` | Keeps the sign-ins of two instances on one host apart. |
| `NEXMARK_API_DOCS` | `true` serves `/api/docs` and `/api/openapi.json`. |
| `TZ` | The server's time zone; backups run in it. |
| `PUID`, `PGID` | Who owns the files in the data folder. |

A variable with a wrong value stops the start with a line in the log that names it and the values it takes. So does a
data folder that is missing or that nexmark cannot write to.

## Development

```sh
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
NEXMARK_DATA_DIR=../data-dev .venv/bin/uvicorn app.main:app --port 8722
cd frontend && npm ci && npm run dev    # http://127.0.0.1:5720
```

Checks: `pytest -q -n 4` and `ruff check .` in `backend`, `npx vitest run`, `npm run lint` and `npm run build` in
`frontend`.

## License

AGPL-3.0, see `LICENSE`. What nexmark ships or depends on, with its license, is listed in
[THIRD-PARTY.md](THIRD-PARTY.md).
