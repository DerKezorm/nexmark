/**
 * Entries being dragged (MARK-28): the list of entries starts it, the sidebar's lists take it. One at a time in the
 * whole page. The sidebar marks the lists that take entries and dims the others (AC-3); a closed branch opens after a
 * short stay over it. Dropping on a list calls `ENTRY_DROP.onList`, which the open list of entries sets.
 */
import { useSyncExternalStore } from 'react'

import type { ListRow } from './api'
import { setListOpen } from './tree'

export type EntryDrag = {
  ids: number[]
  /** The lists the entries come from. */
  from: number[]
  /** All of them may go into another list (out of an own list, as "Verschieben", MARK-3). */
  toLists: boolean
}

/** How long the pointer stays over a closed list before it opens (AC-3). */
export const OPEN_AFTER = 700

type State = { drag: EntryDrag | null; over: number | null }

let state: State = { drag: null, over: null }
let opening: ReturnType<typeof setTimeout> | null = null
const listeners = new Set<() => void>()

function set(next: State): void {
  state = next
  for (const listener of [...listeners]) listener()
}

export const ENTRY_DROP: { onList?: (listId: number, drag: EntryDrag) => void } = {}

export function startEntryDrag(drag: EntryDrag): void {
  set({ drag, over: null })
}

export function endEntryDrag(): void {
  if (opening) clearTimeout(opening)
  opening = null
  if (state.drag || state.over !== null) set({ drag: null, over: null })
}

export function currentEntryDrag(): EntryDrag | null {
  return state.drag
}

/** The list under the pointer (null: none); a closed one opens after `OPEN_AFTER`. */
export function setDropOver(listId: number | null): void {
  if (state.over === listId) return
  if (opening) clearTimeout(opening)
  opening = listId === null ? null : setTimeout(() => setListOpen(listId, true), OPEN_AFTER)
  set({ ...state, over: listId })
}

export function useEntryDrag(): State {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => state,
  )
}

/** A list takes the dragged entries: one the account may put entries in, not the one they come from (AC-3). */
export function takesEntries(list: Pick<ListRow, 'id' | 'level'>, drag: EntryDrag | null): boolean {
  return !!drag && drag.toLists && list.level !== 'read' && !(drag.from.length === 1 && drag.from[0] === list.id)
}

/** Drops the dragged entries on a list; false when it does not take them. */
export function dropOnList(list: Pick<ListRow, 'id' | 'level'>): boolean {
  const drag = state.drag
  endEntryDrag()
  if (!drag || !takesEntries(list, drag)) return false
  ENTRY_DROP.onList?.(list.id, drag)
  return true
}
