/** Pinning and unpinning an entry for the account (MARK-21 AC-1, EC-5). */
import type { Entry } from '../entries/api'
import { entriesChanged } from '../entries/bus'
import { homeApi } from './api'

let busy = new Set<number>()

/** Pins or unpins; a second click while the first is under way does nothing (EC-5). */
export async function togglePin(entry: Pick<Entry, 'id' | 'pinned'>): Promise<void> {
  if (busy.has(entry.id)) return
  busy = new Set(busy).add(entry.id)
  try {
    await (entry.pinned ? homeApi.unpin(entry.id) : homeApi.pin(entry.id))
  } finally {
    busy.delete(entry.id)
    entriesChanged()
  }
}
