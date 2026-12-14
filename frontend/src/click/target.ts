/**
 * What a click on an entry opens (MARK-34): the account's choice (`store.ts`) and the targets the entry brought along
 * (`Entry.click`, from the server with every row, EC-8). One rule for every view of entries (rows, tiles, later the
 * masonry of MARK-33), so they never differ:
 *
 * - `original`: the entry's address in a new tab, a file entry its file (AC-3).
 * - `detail`: the entry's page in this tab (AC-4).
 * - `reader`: the reading view of the newest version with text to read, in this tab (AC-5).
 * - `copy`: the best copy of the newest version with one, in a new tab (AC-6).
 *
 * A missing target falls back (AC-7): reading view and copy to the original page (or the file), an entry without an
 * address and without a file to its page. The hint says beforehand where the click leads.
 */
import type { Entry } from '../entries/api'

export const CLICK_CHOICES = ['original', 'detail', 'reader', 'copy'] as const
export type ClickChoice = (typeof CLICK_CHOICES)[number]

export function isClickChoice(value: unknown): value is ClickChoice {
  return typeof value === 'string' && (CLICK_CHOICES as readonly string[]).includes(value)
}

export type ClickTarget = {
  /** Where the click really leads (the choice, or its fallback). */
  to: ClickChoice
  href: string
  /** A page of nexmark (this tab, the router), else a new tab. */
  inApp: boolean
  /** The key of the hint at the title and the picture (`click.hint.*`, `click.fallback.*`). */
  hint: string
}

/** The entry's page in nexmark. */
export function detailOf(entry: Entry): string {
  return `/entries/${entry.id}`
}

/** The reading view of the newest version with text to read; null without one. */
export function readerOf(entry: Entry): string | null {
  return entry.click?.reader ? `/entries/${entry.id}/read/${entry.click.reader}` : null
}

/** The best copy of the newest version with one; null without one. */
export function copyOf(entry: Entry): string | null {
  return entry.click?.copy?.open ?? null
}

/** The original: its file for an entry without an address, else its address; null when it has neither. */
export function originalOf(entry: Entry): string | null {
  return entry.file?.open ?? (entry.url || null)
}

function plain(entry: Entry): ClickTarget {
  const original = originalOf(entry)
  if (original === null) return { to: 'detail', href: detailOf(entry), inApp: true, hint: 'detail' }
  return { to: 'original', href: original, inApp: false, hint: entry.file ? 'file' : 'original' }
}

/** Where a click on the entry's title or picture leads with the account's choice (AC-2, AC-7). */
export function targetOf(entry: Entry, choice: ClickChoice): ClickTarget {
  if (choice === 'detail') return { to: 'detail', href: detailOf(entry), inApp: true, hint: 'detail' }
  if (choice === 'reader') {
    const reader = readerOf(entry)
    if (reader) return { to: 'reader', href: reader, inApp: true, hint: 'reader' }
  }
  if (choice === 'copy') {
    const copy = copyOf(entry)
    if (copy) return { to: 'copy', href: copy, inApp: false, hint: 'copy' }
  }
  const fallback = plain(entry)
  if (choice === 'original') {
    return fallback.to === 'detail' ? { ...fallback, hint: 'fallback.original.detail' } : fallback
  }
  // The reading view or the copy is missing: say so and where it leads instead (AC-7).
  return { ...fallback, hint: `fallback.${choice}.${fallback.hint}` }
}
