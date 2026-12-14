/** Whether the dialog "Neue Liste" is open: `ACTIONS.newList` opens it from anywhere (MARK-2 AC-1), "Neue Unterliste …"
 *  with the list it goes below (MARK-22 AC-1). */
import { useSyncExternalStore } from 'react'

export type NewListState = false | { parent: number | null }

let open: NewListState = false
const listeners = new Set<() => void>()

export function setNewListOpen(value: boolean, parent: number | null = null): void {
  open = value ? { parent } : false
  for (const listener of [...listeners]) listener()
}

export function useNewListOpen(): NewListState {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => open,
  )
}
