# Permission justifications

For the stores' review forms. The extension asks for as little as it can.

| Permission | Why |
|---|---|
| `storage` | Keeps the server address, the extension's key, the account's saved addresses (for the symbol) and pages waiting to be sent while the server does not answer. |
| `activeTab` | Reads the address and title of the current tab when the user clicks the symbol or presses a shortcut, to save that page. |
| `contextMenus` | "Save to nexmark" on links: saves a link without opening it. |
| `scripting` | Shows the area picker on the current page when the user asks for it (Ctrl+Shift+B), and adds a small bridge to the user's own nexmark pages so the watcher dialog there can start the picker. |
| `alarms` | Retries pages waiting to be sent every minute, and refreshes the list of saved addresses every few minutes. |
| `tabs` (optional, asked when connecting or starting the demo) | Reads the address of the tab the user is looking at, so the symbol can show whether that page is saved. The address is compared in the browser and never sent anywhere. |
| Host permission for the user's own server (optional, asked when connecting) | Talks to the nexmark server the user entered. No other host is ever asked for. |

Web accessible resources: `area.html` (with its script and style), the bar "Watch area" shown in a frame over the page
while the user picks an area. It keeps the user's lists out of the page's reach; loaded on its own it shows nothing.

Not requested: bookmarks, history, downloads, cookies, web requests. The extension never reads the browser's bookmarks
or history; bookmarks come into nexmark once through nexmark's import.

Demo ("Try demo"): asks only for `tabs`, no host. It works with example lists in `storage` and makes no network
requests.

Remote code: none. Everything runs from the files in the package.
