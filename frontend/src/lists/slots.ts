/**
 * Where the later features dock onto the lists (MARK-2): the page of a list, "Alle Einträge", the trash and the tabs
 * of "Liste bearbeiten". Each feature sets its part once from its own `register.ts`.
 *
 * - `body`: what stands under the head of a list, in the view the person chose (the entries, MARK-3).
 * - `headActions`: buttons in the head beside "Teilen" ("+ Link speichern", MARK-3).
 * - `notify`: the own notification beat in the head (MARK-8, AC-10).
 * - `share`: the button "Teilen" in the head (MARK-10); none until then.
 * - `allEntries`: the page "Alle Einträge" (MARK-3, AC-11).
 * - `start`: the home page at `/` once the account has something (MARK-21); else "Alle Einträge" stands there.
 * - `trashEntries`: deleted entries in the trash (MARK-3).
 * - `editTabs`: the tabs "Wächter" (MARK-5 replaces MARK-2's simple one), "Meine Meldungen" (MARK-8), "Teilen"
 *   (MARK-10) of "Liste bearbeiten"; a tab without its feature says honestly that it comes later.
 * - `menu`: more entries of the menu "…" of a list.
 * - `moreDefaults`: more watchers beside the first in "Neue Liste" (MARK-5 AC-7).
 */
import type { ReactNode } from 'react'

import type { Every, ListRow, View, WatchSpec } from './api'

export type EditTab = 'general' | 'watchers' | 'notify' | 'share'
export type MenuEntry = { key: string; label: (list: ListRow) => string; shown?: (list: ListRow) => boolean; run: (list: ListRow) => void }

export type ListSlots = {
  body?: (list: ListRow, view: View) => ReactNode
  headActions?: (list: ListRow) => ReactNode
  notify?: (list: ListRow) => ReactNode
  share?: (list: ListRow) => ReactNode
  allEntries?: () => ReactNode
  start?: () => ReactNode
  trashEntries?: () => ReactNode
  editTabs: Partial<Record<Exclude<EditTab, 'general'>, (list: ListRow) => ReactNode>>
  menu: MenuEntry[]
  moreDefaults?: (props: { value: WatchSpec[]; onChange: (value: WatchSpec[]) => void; allowed: readonly Every[] }) => ReactNode
}

export const LIST_SLOTS: ListSlots = { editTabs: {}, menu: [] }
