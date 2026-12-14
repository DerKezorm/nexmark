/**
 * The state a card of a list shows, always with a word (MARK-5 AC-13, EC-1, EC-4), and the line under its title: what
 * was found, or why the watcher waits.
 */
import type { TFunction } from 'i18next'

import type { Entry, Preview } from '../entries/api'
import { formatDay } from '../vendor/nexui'
import type { Watcher } from './api'
import { priceText, quietLine, sentenceText } from './sentence'

export type CardState = 'running' | 'area_missing' | 'blocked' | 'changed' | 'target' | 'no_price' | 'paused' | 'watching'

// "changed" is the person's own (MARK-7: `entry.changed`), not the watcher's shared state.
const ORDER: readonly CardState[] = ['area_missing', 'blocked', 'target', 'no_price', 'watching']

/** The state a card shows, and the watcher it speaks of: a running check first, then what needs a look. */
export function cardState(entry: Pick<Entry, 'running' | 'changed'> & { watch_states?: Watcher[] }): { state: CardState; watcher: Watcher | null } | null {
  const rows = entry.watch_states ?? []
  if (rows.length === 0) return null
  if (entry.running) return { state: 'running', watcher: rows[0] }
  const active = rows.filter((row) => !row.paused)
  if (active.length === 0) return { state: 'paused', watcher: rows[0] }
  if (entry.changed) return { state: 'changed', watcher: active.find((row) => row.state === 'changed') ?? active[0] }
  for (const state of ORDER) {
    const found = active.find((row) => row.state === state)
    if (found) return { state, watcher: found }
  }
  return { state: 'watching', watcher: active[0] }
}

/** The line under the title: what was found, or why the watcher is waiting. */
export function stateLine(entry: Entry, t: TFunction, language: string): { text: string; tone: 'accent' | 'warn' | 'quiet'; to?: string } | null {
  const found = cardState(entry)
  if (!found) {
    if (entry.last_sentence) return { text: sentenceText(entry.last_sentence, t, language), tone: entry.changed ? 'accent' : 'quiet' }
    return entry.last_change ? { text: entry.last_change, tone: entry.changed ? 'accent' : 'quiet' } : null
  }
  const { state, watcher } = found
  if (!watcher) return null
  switch (state) {
    case 'changed':
    case 'target':
      return { text: sentenceText(watcher.last_sentence ?? entry.last_sentence, t, language), tone: 'accent' }
    case 'area_missing':
      return { text: t('watchers.line.areaMissing', { area: watcher.spec.area?.name ?? '' }), tone: 'warn' }
    case 'blocked':
      return { text: blockedLine(watcher, t), tone: 'warn' }
    case 'no_price': {
      // The warning leads straight to choosing the area in the entry's watcher dialog.
      const editable = entry.level === 'owner' || entry.level === 'edit'
      const text = watcher.spec.area ? t('watchers.line.noPriceArea', { area: watcher.spec.area.name }) : t('watchers.line.noPrice')
      return { text, tone: 'warn', to: editable ? `/entries/${entry.id}?area=${watcher.id}` : undefined }
    }
    case 'paused':
      return { text: pausedLine(watcher, t, language), tone: 'quiet' }
    case 'running':
      return { text: t('watchers.line.running'), tone: 'quiet' }
    default:
      return { text: quietLine(watcher, t, language), tone: 'quiet' }
  }
}

export function blockedLine(watcher: Watcher, t: TFunction): string {
  const status = watcher.blocked_status ?? 403
  return watcher.daily ? t('watchers.line.blocked', { status }) : t('watchers.line.blockedSome', { status, count: watcher.blocks })
}

export function pausedLine(watcher: Watcher, t: TFunction, language: string): string {
  const day = watcher.paused_at ? formatDay(watcher.paused_at, language) : ''
  return watcher.paused_by ? t('watchers.line.paused', { name: watcher.paused_by.name, day }) : t('watchers.line.pausedNobody', { day })
}

export function foundPrice(preview: Preview, t: TFunction, language: string): string | null {
  const price = (preview as Preview & { price?: { value: number; currency: string; unit: string; text: string } | null }).price
  return price ? t('watchers.pricePage.found', { price: priceText(price, language) }) : null
}
