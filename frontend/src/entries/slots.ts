/**
 * Where the later features dock onto the entries (MARK-3). Each sets its part once from its own `register.tsx`.
 *
 * - `detailMain`: the big column of an entry's page: the newest version, screenshot, versions (MARK-4, MARK-7).
 * - `detailSide`: boxes above the note, the watcher box (MARK-5) and votes and comments (MARK-11).
 * - `rowExtra`: more in a row beside the watcher in short (MARK-11 votes stand there already as a number).
 * - `adjustWatchers`: "Anpassen" in the dialog "Link speichern" (MARK-5): gets the list's defaults and gives back the
 *   entry's own watchers, or null to follow the defaults.
 * - `foundPrice`: "Preis erkannt: …" under the fetched title in the dialog (MARK-5).
 * - `menu`: more entries of the menu "…" of an entry.
 * - `rowState`: the state of the watchers on a row or tile, with its word and button (MARK-5 AC-13); with `warnOnly`
 *   (the field "Wächter-Status" off, MARK-33 EC-7) only a warning: a dead or refused page, a watcher that cannot work.
 * - `changeLine`: the line under the title of a row: what the watchers found or why they wait (MARK-5); with `to`
 *   the line leads there (a missing price to choosing the area).
 * - `listSearch`: "In der Liste suchen" with words: the hits of the search instead of the rows (MARK-9, B136).
 * - `detailTop`: at the top of an entry's page, e.g. where a searched word stands in a version (MARK-9 AC-7).
 * - `rowMenu`: more entries of the menu "…" of a row and a tile, after "Details" (MARK-21: "Anheften").
 * - `detailAfter`: boxes under the note, e.g. "Markierungen (n)" (MARK-26 AC-6).
 */
import type { TFunction } from 'i18next'
import type { ReactNode } from 'react'

import type { WatchSpec } from '../lists/api'
import type { Entry, EntryDetail, Preview } from './api'

export type RowStateOptions = { warnOnly?: boolean }

export type EntryMenuEntry = { key: string; label: (entry: EntryDetail) => string; shown?: (entry: EntryDetail) => boolean; run: (entry: EntryDetail) => void }

export type RowMenuEntry = { key: string; label: (entry: Entry) => string; shown?: (entry: Entry) => boolean; run: (entry: Entry) => void }

export type EntrySlots = {
  detailMain?: (entry: EntryDetail) => ReactNode
  detailSide?: (entry: EntryDetail) => ReactNode
  detailAfter?: (entry: EntryDetail) => ReactNode
  adjustWatchers?: (props: { defaults: WatchSpec[]; value: WatchSpec[] | null; onChange: (value: WatchSpec[] | null) => void }) => ReactNode
  foundPrice?: (preview: Preview, t: TFunction, language: string) => string | null
  rowState?: (entry: Entry, options?: RowStateOptions) => ReactNode
  /** Beside the watcher on a row and a tile: the thumbs and comments of a shared list (MARK-11). */
  rowExtra?: (entry: Entry) => ReactNode
  /** Under the change line on a phone: the short diff of a price (MARK-7 AC-1). */
  shortDiff?: (entry: Entry) => ReactNode
  changeLine?: (entry: Entry, t: TFunction, language: string) => { text: string; tone: 'accent' | 'warn' | 'quiet'; to?: string } | null
  listSearch?: (props: { listId?: number; query: string }) => ReactNode
  /** The field of "In der Liste suchen" with operators, suggestions and marks (MARK-29). */
  listSearchField?: (props: { value: string; onValue: (value: string) => void; label: string }) => ReactNode
  detailTop?: (entry: EntryDetail) => ReactNode
  menu: EntryMenuEntry[]
  rowMenu: RowMenuEntry[]
}

export const ENTRY_SLOTS: EntrySlots = { menu: [], rowMenu: [] }
