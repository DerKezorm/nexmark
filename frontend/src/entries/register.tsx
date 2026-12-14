/**
 * Docks the entries (MARK-3) onto the frame and the lists, once, before the first render (imported in `main.tsx`):
 * the body of a list, "+ Link speichern", "Alle Einträge", the trash's entries, the page of an entry and the dialog
 * "Link speichern", also behind the sidebar's "+ Neuer Link" (`ACTIONS.newLink`, MARK-1 AC-8), and "Symbol und Farbe …"
 * of an entry with its dialog (MARK-35).
 */
import i18next from 'i18next'

import { ACTIONS, FEATURE_ROUTES, SHELL_PARTS } from '../extensions'
import { LIST_SLOTS } from '../lists/slots'
import { allLists } from '../lists/store'
import type { Entry } from './api'
import { EntryPage } from './EntryPage'
import { EntryLookPart } from './look'
import { mayLook, openEntryLook } from './lookState'
import { AllEntries, ListEntries, SaveButton, TrashEntries } from './pages'
import { SavePart } from './SaveDialog'
import { ENTRY_SLOTS } from './slots'
import { openSaveDialog } from './saveState'

/** "+ Neuer Link": into the list open now when the person may add to it, else the dialog's own choice (the inbox). */
function newLink(listId: number | null): void {
  const open = listId === null ? undefined : allLists().find((list) => list.id === listId)
  openSaveDialog(open && open.level !== 'read' ? open.id : null)
}

let done = false

function registerEntries(): void {
  if (done) return
  done = true
  ACTIONS.newLink = newLink
  LIST_SLOTS.body = (list, view) => <ListEntries list={list} view={view} />
  LIST_SLOTS.headActions = (list) => <SaveButton list={list} />
  LIST_SLOTS.allEntries = () => <AllEntries />
  LIST_SLOTS.trashEntries = () => <TrashEntries />
  FEATURE_ROUTES.push({ path: 'entries/:entryId', element: <EntryPage /> })
  SHELL_PARTS.push({ key: 'save-link', render: () => <SavePart /> })
  // MARK-35: "Symbol und Farbe …" for the owner and "Bearbeiten" (EC-1), on a row, a tile and the entry's page.
  const look = { key: 'look', label: () => i18next.t('entries.look.menu'), shown: (entry: Entry) => mayLook(entry.level), run: (entry: Entry) => openEntryLook(entry) }
  ENTRY_SLOTS.rowMenu.push(look)
  ENTRY_SLOTS.menu.push(look)
  SHELL_PARTS.push({ key: 'entry-look', render: () => <EntryLookPart /> })
}

registerEntries()
