/**
 * The words of "Letzte Änderungen" and the history (MARK-7): a day ("Heute, Sa 12.12.", "Gestern, Fr 11.12.",
 * "Donnerstag, 10.12."), the sentence of any event (a change, a dead page, one back, an area gone or chosen), the
 * hint under it and the kind of watcher.
 */
import type { TFunction } from 'i18next'

import type { Sentence } from '../archive/api'
import { formatDay } from '../vendor/nexui'
import { money, sentenceText } from '../watchers/sentence'
import type { EventKind } from './api'

const LOCALE: Record<string, string> = { de: 'de-DE', en: 'en-GB', fr: 'fr-FR', it: 'it-IT' }
const DAY = 24 * 3600 * 1000

function locale(language: string): string {
  return LOCALE[language.slice(0, 2)] ?? 'en-GB'
}

function dateOf(day: string): Date {
  return new Date(`${day}T12:00:00Z`)
}

/** "Heute, Sa 12.12.", "Gestern, Fr 11.12.", else "Donnerstag, 10.12."; within a year without the year. */
export function dayLabel(day: string, today: string, t: TFunction, language: string): string {
  const date = dateOf(day)
  const code = locale(language)
  const short = date.toLocaleDateString(code, { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'numeric' }).replace(/,/g, '')
  const apart = Math.round((dateOf(today).getTime() - date.getTime()) / DAY)
  if (apart === 0) return t('changes.day.today', { day: short })
  if (apart === 1) return t('changes.day.yesterday', { day: short })
  const long = date.toLocaleDateString(code, { timeZone: 'UTC', weekday: 'long' })
  const numeric = date.toLocaleDateString(code, { timeZone: 'UTC', day: 'numeric', month: 'numeric', ...(apart > 300 ? { year: 'numeric' } : {}) })
  return t('changes.day.other', { weekday: long, day: numeric })
}

function value(sentence: Sentence | null, key: string): unknown {
  return sentence?.values?.[key]
}

/** What happened, in a sentence: the watcher's (MARK-5) or the page's own (MARK-6, the area). */
export function eventText(kind: EventKind, sentence: Sentence | null, t: TFunction, language: string, at?: string): string {
  if (kind === 'dead') {
    const reason = String(value(sentence, 'reason') ?? '')
    const since = value(sentence, 'since')
    const status = /^http_(\d+)$/.exec(reason)?.[1]
    const days = typeof since === 'string' && at ? Math.max(0, Math.floor((new Date(at).getTime() - new Date(since).getTime()) / DAY)) : 0
    const form = status ? 'status' : 'silent'
    return days === 0 ? t(`changes.dead.${form}Today`, { status }) : t(`changes.dead.${form}`, { count: days, status })
  }
  if (kind === 'back') {
    const seconds = Number(value(sentence, 'seconds') ?? 0)
    const days = Math.round(seconds / 86400)
    const first = days >= 1 ? t('alive.back.after', { count: days }) : t('alive.back.short')
    const changed = value(sentence, 'changed')
    const content = changed === true ? t('alive.back.changed') : changed === false ? t('alive.back.same') : ''
    return [first, content].filter(Boolean).join(' ')
  }
  if (kind === 'area_missing') return t('changes.areaMissing')
  if (kind === 'area_set') {
    const area = String(value(sentence, 'area') ?? '')
    return area ? t('changes.areaSet', { area }) : t('changes.areaWhole')
  }
  return sentenceText(sentence, t, language)
}

/** The short diff of a price ("− 1.240 € + 1.090 € · −12 %"), else null. */
export function priceDiff(sentence: Sentence | null | undefined, language: string): { old: string; now: string; percent: string } | null {
  if (!sentence || (sentence.key !== 'price_down' && sentence.key !== 'price_up' && sentence.key !== 'price_below')) return null
  const values = sentence.values ?? {}
  const currency = typeof values.currency === 'string' && values.currency ? values.currency : '€'
  const old = Number(values.old ?? values.target)
  const now = Number(values.new)
  if (!Number.isFinite(old) || !Number.isFinite(now)) return null
  const share = typeof values.percent === 'number' ? values.percent : old ? Math.round(((now - old) / old) * 100) : 0
  return { old: money(old, currency, language), now: money(now, currency, language), percent: `${share < 0 ? '−' : '+'}${Math.abs(share)} %` }
}

/** "Wächter: Preis", "Wächter: Preis mit Ziel", "Wächter: Wort taucht auf". */
export function watchKindText(kind: string, t: TFunction): string {
  if (!kind) return ''
  const name = kind === 'price_target' ? t('changes.priceTarget') : t(`watchers.kind.${kind}`, { defaultValue: '' })
  return name ? t('changes.watcher', { kind: name }) : ''
}

export function archiveHint(day: string | null, t: TFunction, language: string): string {
  return day ? t('changes.archiveKept', { day: formatDay(day, language).replace(/\d{4}$/, '') }) : ''
}
