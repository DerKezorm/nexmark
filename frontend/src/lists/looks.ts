/**
 * How the page names a list and its watchers' defaults (MARK-2). Its colour and symbol: `palette.ts`.
 */
import type { TFunction } from 'i18next'

import type { Every, ListRow, WatchSpec } from './api'

/** The name a list shows: its own, or "Eingang" / "Inbox" for the inbox (AC-13). */
export function listName(list: Pick<ListRow, 'name' | 'inbox'>, t: TFunction): string {
  return list.inbox ? t('lists.inbox') : list.name
}

/** The name with the names of the own lists above it, "Reisen › Italien", for every place that picks a list
 *  (MARK-22 AC-6): lists of the same name stay apart. */
export function listPathName(list: Pick<ListRow, 'name' | 'inbox' | 'path'>, t: TFunction): string {
  return list.inbox ? t('lists.inbox') : [...(list.path ?? []), list.name].join(' › ')
}

export const EVERY: readonly Every[] = ['15m', '1h', '6h', '1d', '7d']

/** "Preis · alle 6 Std.": what a watcher looks for and how often, short (the head of a list, AC-10). */
export function watchShort(spec: WatchSpec, t: TFunction): string {
  return `${t(`watch.kind.${spec.kind}`)} · ${t(`watch.head.${spec.every}`)}`
}

/** The head's line of the watchers' defaults: the first one, "+ n" for more; "keine" without. */
export function watchLine(specs: WatchSpec[], t: TFunction): string {
  if (specs.length === 0) return t('lists.head.watchNone')
  const first = watchShort(specs[0], t)
  return t('lists.head.watchDefault', { what: specs.length > 1 ? `${first} +${specs.length - 1}` : first })
}

/** Whether every watcher of a set can be stored: a word watcher needs a word. */
export function watchersReady(specs: WatchSpec[]): boolean {
  return specs.every((spec) => {
    if (spec.kind === 'word_appears' || spec.kind === 'word_gone') return (spec.words ?? []).length > 0
    if (spec.kind === 'price' && spec.price_when === 'below') return typeof spec.target === 'number' && Number.isFinite(spec.target)
    return true
  })
}
