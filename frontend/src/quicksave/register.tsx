/**
 * Docks saving without the extension (MARK-14) into nexmark, once, before the first render (imported in `main.tsx`):
 * the pages `/save` (the bookmarklet's window) and `/share` (the share target of the installed web app) outside the
 * shell, the card "Lesezeichen-Skript" in "Erweiterung und Lesezeichen", the phone's bar and the lists' overview.
 */
import { addSettingsCard, FEATURE_ROUTES, PHONE_BAR, PLAIN_ROUTES } from '../extensions'
import { BookmarkletCard } from './BookmarkletCard'
import { ListsOverview, PhoneBar } from './PhoneBar'
import { QuickSavePage } from './QuickSave'

let done = false

function registerQuickSave(): void {
  if (done) return
  done = true
  PLAIN_ROUTES.push({ path: 'save', element: <QuickSavePage /> }, { path: 'share', element: <QuickSavePage share /> })
  FEATURE_ROUTES.push({ path: 'lists', element: <ListsOverview /> })
  addSettingsCard('extension', { key: 'bookmarklet', render: () => <BookmarkletCard /> })
  PHONE_BAR.render = () => <PhoneBar />
}

registerQuickSave()
