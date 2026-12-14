/**
 * How a place reads (MARK-9 AC-2, AC-5, EC-11): "Im Titel", "In der Notiz von Anna", "Im Seitentext, Fassung von
 * heute 09:12", "Im Archiv vom 3.12., die Seite antwortet nicht mehr". Times come from the server in the account's
 * zone (`at_local`), with that zone's today and yesterday, so the browser's own zone plays no part.
 */
import type { TFunction } from 'i18next'

import { formatDay } from '../vendor/nexui'
import type { Place } from './api'
import { firstText } from './operators'

function parts(local: string): { day: string; time: string; date: Date } {
  const [day = '', time = ''] = local.split('T')
  const [year, month, date] = day.split('-').map(Number)
  return {
    day,
    time: time.slice(0, 5),
    date: new Date(year ?? 1970, (month ?? 1) - 1, date ?? 1),
  }
}

/** "heute 09:12", "gestern 09:12", "03.12.2026 09:12". */
export function localMoment(local: string, today: string, yesterday: string, t: TFunction, language: string): string {
  const found = parts(local)
  if (found.day === today) return t('search.when.today', { time: found.time })
  if (found.day === yesterday) return t('search.when.yesterday', { time: found.time })
  return t('search.when.day', {
    day: formatDay(found.date, language),
    time: found.time,
  })
}

/** "3.12." (de), "3/12" (en): the short day of "Im Archiv vom …". */
export function shortDay(local: string, language: string): string {
  return parts(local).date.toLocaleDateString(language.startsWith('de') ? 'de-DE' : 'en-GB', { day: 'numeric', month: 'numeric' })
}

export function placeWords(place: Place, t: TFunction, language: string, today: string, yesterday: string): string {
  switch (place.place) {
    case 'title':
      return t('search.place.title')
    case 'url':
      return t('search.place.url')
    case 'tag':
      return t('search.place.tag', { tag: place.tag ?? place.match ?? '' })
    case 'note':
      return place.person ? t('search.place.note', { name: place.person.name }) : t('search.place.noteFormer')
    case 'comment':
      return place.person ? t('search.place.comment', { name: place.person.name }) : t('search.place.commentFormer')
    case 'highlight':
      return t('search.place.highlight')
    case 'text':
      if (place.dead)
        return t('search.place.dead', {
          day: shortDay(place.at_local ?? '', language),
        })
      return t('search.place.text', {
        when: localMoment(place.at_local ?? '', today, yesterday, t, language),
      })
  }
}

/** Where a hit opens (AC-7): the entry, a hit in the page text with its version and the word. */
export function placeTarget(entryId: number, place: Place | null, query: string): string {
  // MARK-26 AC-8: a hit in a highlight opens the reading view at it.
  if (place?.place === 'highlight' && place.ref && typeof place.ref === 'object') {
    const ref = place.ref as { highlight?: number; version_id?: number }
    if (ref.highlight && ref.version_id) return `/entries/${entryId}/read/${ref.version_id}?h=${ref.highlight}`
  }
  if (place?.place === 'text' && place.version_id) return `/entries/${entryId}?version=${place.version_id}&q=${encodeURIComponent(firstText(query))}`
  return `/entries/${entryId}`
}
