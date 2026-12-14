/**
 * Docks pinning and the home page (MARK-21) onto the frame, once, before the first render: the home page at `/` once
 * the account has something, "Anheften"/"Lösen" in the menu "…" of an entry's page, a row and a tile.
 */
import i18next from 'i18next'

import { ENTRY_SLOTS } from '../entries/slots'
import { LIST_SLOTS } from '../lists/slots'
import { togglePin } from './pin'
import { StartPage } from './StartPage'

let done = false

function registerHome(): void {
  if (done) return
  done = true
  LIST_SLOTS.start = () => <StartPage />
  ENTRY_SLOTS.rowMenu.push({ key: 'pin', label: (entry) => i18next.t(entry.pinned ? 'home.unpin' : 'home.pin'), run: (entry) => void togglePin(entry).catch(() => undefined) })
  ENTRY_SLOTS.menu.push({ key: 'pin', label: (entry) => i18next.t(entry.pinned ? 'home.unpin' : 'home.pin'), run: (entry) => void togglePin(entry).catch(() => undefined) })
}

registerHome()
