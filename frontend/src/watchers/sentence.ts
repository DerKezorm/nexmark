/**
 * The words of what a watcher found (MARK-5): the server sends a key with values (`services/watchers.py`), the page
 * says it in the person's language ("Preis von 349 € auf 299 € gefallen (−14 %)", "3 Absätze geändert, 1 neu").
 */
import type { TFunction } from 'i18next'

import type { Sentence } from '../archive/api'
import { formatMoment } from '../vendor/nexui'
import type { FoundPrice, Watcher } from './api'

const ISO: Record<string, string> = { '€': 'EUR', $: 'USD', '£': 'GBP', CHF: 'CHF' }

/** "349 €", "1.290 €", "$1,299.00": whole amounts without cents. */
export function money(value: number, currency: string, language: string): string {
  const iso = ISO[currency]
  const whole = Number.isInteger(value)
  if (!iso) return `${value.toLocaleString(language, { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 })} ${currency}`.trim()
  return new Intl.NumberFormat(language, { style: 'currency', currency: iso, minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 }).format(value)
}

export function priceText(price: FoundPrice, language: string): string {
  return [money(price.value, price.currency, language), price.unit].filter(Boolean).join(' ')
}

function percent(value: number, t: TFunction): string {
  return t('watchers.percent', { sign: value < 0 ? '−' : '+', value: Math.abs(value) })
}

function num(values: Record<string, unknown>, key: string): number {
  const value = values[key]
  return typeof value === 'number' ? value : Number(value ?? 0)
}

function str(values: Record<string, unknown>, key: string): string {
  const value = values[key]
  return typeof value === 'string' ? value : ''
}

/** The sentence of a change, an aim reached or a check, in words. */
export function sentenceText(sentence: Sentence | null | undefined, t: TFunction, language: string): string {
  if (!sentence) return ''
  const values = sentence.values ?? {}
  const area = str(values, 'area')
  const currency = str(values, 'currency') || '€'
  let text: string
  switch (sentence.key) {
    case 'paragraphs': {
      const parts = []
      if (num(values, 'changed')) parts.push(t('watchers.sentence.changed', { count: num(values, 'changed') }))
      if (num(values, 'added')) parts.push(t('watchers.sentence.added', { count: num(values, 'added') }))
      if (num(values, 'removed')) parts.push(t('watchers.sentence.removed', { count: num(values, 'removed') }))
      text = parts.join(', ')
      return area ? t('watchers.sentence.areaPrefix', { area, text }) : text
    }
    case 'price_down':
    case 'price_up':
      text = t(`watchers.sentence.${sentence.key}`, {
        old: money(num(values, 'old'), currency, language),
        new: money(num(values, 'new'), currency, language),
        percent: percent(num(values, 'percent'), t),
      })
      return area ? t('watchers.sentence.areaPrefix', { area, text }) : text
    case 'price_below':
      return t('watchers.sentence.price_below', {
        target: money(num(values, 'target'), currency, language),
        new: money(num(values, 'new'), currency, language),
      })
    case 'word_appears':
    case 'word_gone':
      text = t(`watchers.sentence.${sentence.key}`, { word: str(values, 'word') })
      return area ? t('watchers.sentence.inArea', { area, text }) : text
    default:
      return t(`watchers.sentence.${sentence.key}`, { ...values, defaultValue: '' })
  }
}

/** The line of a watcher's card when nothing new happened (AC-13): "Unverändert 312 €, zuletzt geprüft heute 12:00." */
export function quietLine(watcher: Watcher, t: TFunction, language: string): string {
  if (!watcher.last_check_at) return t('watchers.line.pending')
  const when = formatMoment(watcher.last_check_at, language)
  const same = !watcher.last_result || ['unchanged', 'unchanged_price', 'learnt', 'learnt_price', 'learnt_words', 'words_present', 'words_absent', 'below_threshold'].includes(watcher.last_result.key)
  if (watcher.found_price) return t(same ? 'watchers.line.unchangedPrice' : 'watchers.line.nowPrice', { price: priceText(watcher.found_price, language), when })
  return t(same ? 'watchers.line.unchanged' : 'watchers.line.checked', { when })
}
