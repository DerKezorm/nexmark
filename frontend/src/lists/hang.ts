/**
 * Hanging an own list elsewhere in the tree (MARK-22 AC-3, AC-4): by dragging in the sidebar, Alt and the arrow keys,
 * or "Verschieben nach …". What the server said against the last one (a loop, too deep) is shown under the lists
 * until the next one.
 */
import { useSyncExternalStore } from 'react'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { listsApi } from './api'
import { refreshLists } from './store'
import { setListOpen } from './tree'

let problem = ''
const listeners = new Set<() => void>()

function say(text: string): void {
  problem = text
  for (const listener of [...listeners]) listener()
}

export function useHangProblem(): string {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => problem,
  )
}

/** Hangs the list below `parent` (null: on top) before `before` (null: last) and asks the sidebar again; false when
 *  the server refused, `fallback` when it could not be reached. */
export async function hangList(id: number, place: { parent: number | null; before: number | null }, fallback: string): Promise<boolean> {
  say('')
  try {
    await listsApi.setParent(id, place.parent, place.before)
    if (place.parent !== null) setListOpen(place.parent, true)
    return true
  } catch (error) {
    say(error instanceof ApiError ? errorText(error.code, error.values) : fallback)
    return false
  } finally {
    await refreshLists()
  }
}
