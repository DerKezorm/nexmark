/**
 * Small rules of the guest page (MARK-12).
 */
import type { GuestEntry } from './api'

/** Only http and https addresses open; anything else stays text (EC-7). */
export function openable(url: string): boolean {
  return /^https?:\/\//i.test(url)
}

/** Whether an entry matches the search, in what the guest sees (AC-9): title, site, the note only when shown. */
export function matches(entry: GuestEntry, words: string): boolean {
  const wanted = words.trim().toLocaleLowerCase()
  if (!wanted) return true
  return [entry.title, entry.host, entry.note].some((part) => part.toLocaleLowerCase().includes(wanted))
}
