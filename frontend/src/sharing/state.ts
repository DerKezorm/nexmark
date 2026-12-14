/**
 * Small states of sharing, outside React's tree: the list whose "Liste verlassen" is being asked (AC-7), the list whose
 * dialog "Teilen" was opened from the menu or the tab, and the notice after a list that was open went away for this
 * person (EC-4: the share taken back).
 */
import type { ListRow } from '../lists/api'

type State = { leaving: ListRow | null; sharing: ListRow | null; lost: { id: number; name: string } | null }

let state: State = { leaving: null, sharing: null, lost: null }
const listeners = new Set<() => void>()

function set(next: Partial<State>): void {
  state = { ...state, ...next }
  for (const listener of [...listeners]) listener()
}

export function watchSharing(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export const sharingState = (): State => state

export const askLeave = (list: ListRow | null): void => set({ leaving: list })

/** Opens the dialog "Teilen" of the list over the page; null closes it. */
export const askShare = (list: ListRow | null): void => set({ sharing: list })

/** The list that went away, for the notice; null closes it. */
export const showLost = (lost: { id: number; name: string } | null): void => set({ lost })
