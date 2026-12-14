/**
 * A beat the entry views listen to: whatever changes entries (saving, deleting, moving, restoring) calls `entriesChanged`,
 * and every open list of entries loads again. The sidebar's numbers come along through `refreshLists`.
 */
import { useSyncExternalStore } from 'react'

import { refreshLists } from '../lists/store'

let beat = 0
const listeners = new Set<() => void>()

export function entriesChanged(): void {
  beat += 1
  for (const listener of listeners) listener()
  void refreshLists()
}

export function useEntriesBeat(): number {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => beat,
  )
}

/** A key per dialog, so a request sent twice gives the same entry (EC-10). */
export function newKey(): string {
  const bytes = new Uint8Array(12)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}
