/**
 * The words of a dead page (MARK-6): "Antwortet seit 2 Tagen mit 404 · Archiv vom 3.12." (AC-1, AC-2), "Nach 5 Tagen
 * Ausfall antwortet die Seite wieder. Inhalt unverändert." (AC-3), a redirect (EC-3) and a refusing website (EC-4).
 */
import type { TFunction } from 'i18next'

import type { Alive, Entry } from '../entries/api'
import { formatDay } from '../vendor/nexui'

const DAY = 24 * 3600 * 1000

/** "Antwortet seit 2 Tagen mit 404", "Antwortet seit heute nicht". */
export function sinceText(alive: Alive, t: TFunction, now: Date = new Date()): string {
  const days = alive.dead_since ? Math.max(0, Math.floor((now.getTime() - new Date(alive.dead_since).getTime()) / DAY)) : 0
  const status = /^http_(\d+)$/.exec(alive.dead_reason)?.[1]
  const kind = status ? 'status' : 'silent'
  return days === 0 ? t(`alive.since.${kind}Today`, { status }) : t(`alive.since.${kind}`, { count: days, status })
}

export function archivedText(alive: Alive, t: TFunction, language: string): string {
  return alive.archived_at ? t('alive.archived', { day: formatDay(alive.archived_at, language) }) : ''
}

/** "Nach 5 Tagen Ausfall antwortet die Seite wieder. Inhalt unverändert." */
export function backText(alive: Alive, t: TFunction): string {
  const days = alive.back_after !== null ? Math.round(alive.back_after / 86400) : 0
  const first = days >= 1 ? t('alive.back.after', { count: days }) : t('alive.back.short')
  const content = alive.back_changed === null ? '' : alive.back_changed ? t('alive.back.changed') : t('alive.back.same')
  return [first, content].filter(Boolean).join(' ')
}

export type AliveState = 'dead' | 'browser_only' | 'back' | 'blocked'

/** What a card says first about the page itself; null: the watchers speak (MARK-5). "Nur aus dem Browser erreichbar"
 * (MARK-32 AC-9) stands instead of dead or refused. */
export function aliveState(entry: Pick<Entry, 'dead' | 'alive' | 'watch_states'> & { browser_only?: boolean }): AliveState | null {
  if (entry.dead) return 'dead'
  if (entry.browser_only || entry.alive?.browser_only) return 'browser_only'
  if (entry.alive?.back_at) return 'back'
  if (entry.alive?.blocked && !(entry.watch_states ?? []).some((row) => !row.paused)) return 'blocked'
  return null
}

export function aliveLine(entry: Entry, t: TFunction, language: string): { text: string; tone: 'accent' | 'warn' | 'quiet' } | null {
  const state = aliveState(entry)
  const alive = entry.alive
  if (state === 'browser_only') return { text: t('alive.browserOnly.title'), tone: 'warn' }
  if (!state || !alive) return state === 'dead' ? { text: t('entries.row.dead'), tone: 'warn' } : null
  if (state === 'dead') return { text: [sinceText(alive, t), archivedText(alive, t, language)].filter(Boolean).join(' · '), tone: 'warn' }
  if (state === 'back') return { text: backText(alive, t), tone: 'accent' }
  return { text: t('alive.blocked', { status: alive.blocked }), tone: 'warn' }
}
