/**
 * The colours and symbols of a list, as nexnotes has them for its folders (`folders/palette.ts` there): the twelve
 * colours of the palette, an own colour (`#rrggbb`) or none, and any symbol of the ui kit's catalogue (`vendor/nexui`,
 * lucide names). The server knows the same keys (`PALETTE` in `backend/app/models_lists.py`); a test there reads this
 * file and compares.
 *
 * Lists stored before keep the keys of the eight colours they had then: six of them are keys of the palette still,
 * `amber` reads as honey and `grey` as gray; the inbox's `grey` was its "no colour" and stays that.
 */
import type { TFunction } from 'i18next'

import { hexOf, readableColor } from '../lib/color'
import type { ColorChoice } from '../vendor/nexui'
import type { ListRow } from './api'

export type ListColor = { key: string; hex: string }

export const LIST_COLORS: ListColor[] = [
  { key: 'honey', hex: '#f2c14e' },
  { key: 'orange', hex: '#fb923c' },
  { key: 'red', hex: '#fb7185' },
  { key: 'berry', hex: '#e36fd8' },
  { key: 'violet', hex: '#a78bfa' },
  { key: 'blue', hex: '#60a5fa' },
  { key: 'sky', hex: '#38bdf8' },
  { key: 'teal', hex: '#2dd4bf' },
  { key: 'green', hex: '#4ade80' },
  { key: 'lime', hex: '#a3e635' },
  { key: 'gray', hex: '#9a9aa8' },
  { key: 'silver', hex: '#d4d4d8' },
]

/** The keys of the eight colours from before that the palette names otherwise. */
const OLD_COLORS: Record<string, string> = { amber: 'honey', grey: 'gray' }

/** What a new list carries unless its owner picks otherwise: no colour, the bookmark. */
export const DEFAULT_SYMBOL = 'bookmark'
export const INBOX_SYMBOL = 'inbox'

const HEX = new Map(LIST_COLORS.map((color) => [color.key, color.hex]))

/** The colour as the palette names it: an old key as its new one, the inbox's old grey as none. */
export function colorKey(key: string, inbox = false): string {
  if (inbox && key === 'grey') return ''
  return OLD_COLORS[key] ?? key
}

/** The colour of a list as CSS; a list without one in the dimmed text colour, an own one readable on both looks. */
export function colorOf(key: string, inbox = false): string {
  const shown = colorKey(key, inbox)
  const own = shown.startsWith('#') ? hexOf(shown) : null
  if (own) return readableColor(own)
  return HEX.get(shown) ?? 'var(--color-mist-500)'
}

/** The colour as a fill (`#rrggbb`), for a surface with letters on it: an own colour as it is, none as gray. */
export function fillOf(key: string, inbox = false): string {
  const shown = colorKey(key, inbox)
  return (shown.startsWith('#') ? hexOf(shown) : null) ?? HEX.get(shown) ?? '#9a9aa8'
}

/** The twelve as the fixed colours of the kit's `ColorField` and `SymbolColorDialog`, named in the page's language. */
export function colorChoices(t: TFunction): ColorChoice[] {
  return LIST_COLORS.map((color) => ({ value: color.key, fill: color.hex, label: t(`lists.colors.${color.key}`) }))
}

/** Where this browser keeps the own colours used last, per account (0 before the account is known, as in nexnotes). */
export function recentColorsKey(account: number | null): string {
  return `nexmark.list.colors.${account ?? 0}`
}

/** What stands in for a symbol the catalogue does not hold: the inbox's own, else the bookmark. */
export function fallbackOf(list: Pick<ListRow, 'inbox'>): string {
  return list.inbox ? INBOX_SYMBOL : DEFAULT_SYMBOL
}

/** A list's symbol and colour as the dialog starts from them (the colour as the palette names it). */
export function lookOf(list: Pick<ListRow, 'symbol' | 'color' | 'inbox'>): { symbol: string; color: string } {
  return { symbol: list.symbol || fallbackOf(list), color: colorKey(list.color, list.inbox) }
}
