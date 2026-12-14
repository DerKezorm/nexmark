/**
 * Docks the link for guests of one entry (MARK-31) onto nexmark: "Link für Gäste …" in the menu "…" of a row, a tile
 * and an entry's page, for the owner of its list only (EC-1), and the dialog in the shell.
 */
import i18next from 'i18next'

import type { Entry } from '../entries/api'
import { ENTRY_SLOTS } from '../entries/slots'
import { SHELL_PARTS } from '../extensions'
import { openEntryGuest } from './api'
import { EntryGuestDialog } from './EntryGuestDialog'

let done = false

const mine = (entry: Entry) => entry.level === 'owner'
const open = (entry: Entry) => openEntryGuest({ id: entry.id, title: entry.title })

function registerEntryGuest(): void {
  if (done) return
  done = true
  ENTRY_SLOTS.rowMenu.push({ key: 'guest', label: () => i18next.t('entryGuest.open'), shown: mine, run: open })
  ENTRY_SLOTS.menu.push({ key: 'guest', label: () => i18next.t('entryGuest.open'), shown: mine, run: open })
  SHELL_PARTS.push({ key: 'entry-guest', render: () => <EntryGuestDialog /> })
}

registerEntryGuest()
