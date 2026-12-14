/**
 * Docks the browser extension (MARK-13) into nexmark, once, before the first render (imported in `main.tsx`): the card
 * of Mein Konto › "Erweiterung und Lesezeichen", the connect pages, "Bereich auf dieser Seite wählen" in the watcher
 * dialog, and a fresh look at the entries when the extension added a watcher from there.
 */
import { entriesChanged } from '../entries/bus'
import { addSettingsCard, FEATURE_ROUTES } from '../extensions'
import { WATCHER_DIALOG_PARTS } from '../watchers/slots'
import { EXTENSION_SOURCE } from './api'
import { ConnectedPage, ConnectPage } from './ConnectPage'
import { CaptureCard } from './CaptureCard'
import { ExtensionCard } from './ExtensionCard'
import { PickOnPage } from './PickOnPage'

let done = false

function registerAddon(): void {
  if (done) return
  done = true
  addSettingsCard('extension', { key: 'extension', render: () => <ExtensionCard /> })
  addSettingsCard('extension', { key: 'extension-capture', render: () => <CaptureCard /> })
  FEATURE_ROUTES.push({ path: 'extension/connect', element: <ConnectPage /> })
  FEATURE_ROUTES.push({ path: 'extension/connected', element: <ConnectedPage /> })
  WATCHER_DIALOG_PARTS.push(PickOnPage)
  window.addEventListener('message', (event: MessageEvent) => {
    if (event.source !== window || event.origin !== window.location.origin) return
    const data = event.data as { source?: string; type?: string } | null
    if (data?.source === EXTENSION_SOURCE && data.type === 'watched') entriesChanged()
  })
}

registerAddon()
