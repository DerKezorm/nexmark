/**
 * How entries are told: the watcher in short for a row ("Preis · 6 Std.", "kein Wächter"), who added it and when.
 */
import type { TFunction } from 'i18next'

import type { WatchSpec } from '../lists/api'
import { formatDay, formatMoment } from '../vendor/nexui'
import type { Entry, EntryDetail, Via } from './api'

/** "Preis · 6 Std.", "Wort · 1 Std.", "+1" for more, or "kein Wächter" (drawing Main). */
export function watchRow(specs: WatchSpec[], t: TFunction): string {
  if (specs.length === 0) return t('entries.row.noWatcher')
  const first = `${t(`watch.rowKind.${specs[0].kind}`)} · ${t(`watch.short.${specs[0].every}`)}`
  return specs.length > 1 ? `${first} +${specs.length - 1}` : first
}

/** "example.com · von Anna · heute, 14:02"; the own entries without a name, those of a deleted account "ehemaliges
 * Konto" (MARK-10 AC-4, EC-1). Without the field "Website" no address (MARK-33 AC-9); with the field "Datum" the day
 * as "Gespeichert am …" instead of the moment, so it never stands twice (B571). */
export function rowMeta(entry: Entry, t: TFunction, language: string, me: number | null = null, shown: { site?: boolean; date?: boolean } = {}): string {
  const parts = shown.site === false ? [] : [entry.host]
  if (!entry.added_by) parts.push(t('entries.row.byFormer'))
  else if (entry.added_by.id !== me) parts.push(t('entries.row.by', { name: entry.added_by.name }))
  parts.push(shown.date ? savedOn(entry, t, language) : formatMoment(entry.created_at, language))
  return parts.filter(Boolean).join(' · ')
}

/** "Gespeichert am 13.12.2026" (MARK-33, field "Datum"): the day it was saved, in the account's time. */
export function savedOn(entry: Entry, t: TFunction, language: string): string {
  return t('entries.row.savedOn', { day: formatDay(entry.created_at, language) })
}

/** The letter a row shows where a picture would stand (AC-5). */
export function initialOf(entry: Entry): string {
  const text = entry.title.replace(/^https?:\/\/(www\.)?/i, '')
  return (Array.from(text.trim())[0] ?? '?').toUpperCase()
}

/** "von Anna · heute, 14:02", the own "von dir · …", a deleted account's "ehemaliges Konto · …" (MARK-10 AC-4, EC-1). */
export function addedLine(entry: EntryDetail, t: TFunction, language: string, me: number | null): string {
  const when = formatMoment(entry.created_at, language)
  if (entry.added_via) return `${viaName(entry.added_via, t)} · ${when}`
  if (!entry.added_by) return t('entries.page.addedByFormer', { when })
  if (entry.added_by.id === me) return t('entries.page.addedByMe', { when })
  return t('entries.page.addedBy', { name: entry.added_by.name, when })
}

/** "Notebook (MCP)", after a request "Notebook (MCP), erlaubt von Anna" (MARK-17 AC-11). */
export function viaName(via: Via, t: TFunction): string {
  if (via.feed !== undefined) return t('feeds.via', { name: via.feed })
  return via.approved_by ? t('mcp.viaAllowed', { key: via.key, name: via.approved_by }) : t('mcp.via', { key: via.key })
}
