/**
 * The state of an entry's symbol and colour (MARK-35) apart from its parts in `look.tsx`: how the dialog starts, who
 * may change it, and the event that opens the dialog in the shell.
 */
import { colorKey } from '../lists/palette'
import { isSymbol, type SymbolColor } from '../vendor/nexui'
import type { Entry } from './api'

/** What the dialog's look shows for "Ohne Symbol": a circle, like the dot of a colour alone. */
export const NO_SYMBOL_LOOK = 'circle'

export type EntryLook = { color?: string; symbol?: string }

/** The look as the dialog starts from it: the colour as the palette names it, a symbol the catalogue lacks as none. */
export function lookOf(entry: EntryLook): SymbolColor {
  return { color: colorKey(entry.color ?? ''), symbol: isSymbol(entry.symbol) ? entry.symbol : '' }
}

/** Whether a role may change an entry's mark: the owner and "Bearbeiten" (EC-1). */
export function mayLook(level: Entry['level']): boolean {
  return level === 'owner' || level === 'edit'
}

export type LookTarget = { id: number; title: string; color?: string; symbol?: string }

export const ENTRY_LOOK_OPEN = 'nexmark:entry-look'

/** Opens the dialog for one entry (the menu "…" of a row, a tile and the entry's page). */
export function openEntryLook(entry: LookTarget): void {
  window.dispatchEvent(new CustomEvent<LookTarget>(ENTRY_LOOK_OPEN, { detail: { id: entry.id, title: entry.title, color: entry.color, symbol: entry.symbol } }))
}

