/**
 * The hits of a search (drawing S-Suche, MARK-9 AC-1, AC-2, AC-5, AC-7, EC-1, EC-5, EC-9, EC-10): "N Treffer in M
 * Listen", one card per entry with its picture or letter, the title, the list with its colour, "Seite tot", the
 * excerpt with the word marked (only text, never HTML), "Fundstelle · Seite" and "N weitere Treffer zeigen"; "Mehr
 * laden" for the next page. Used by the page "Suche" and by "In der Liste suchen" (B136).
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { EntryMark } from '../entries/look'
import { Thumb } from '../entries/parts'
import { Pickable, SelectBar, SelectButton } from '../entries/select'
import { useSelection } from '../entries/selection'
import { useEntriesBeat } from '../entries/bus'
import { colorOf } from '../lists/palette'
import { searchApi, type FoundIn, type Hit, type Place, type SearchPage, type SearchQuery } from './api'
import { placeTarget, placeWords } from './words'

function Excerpt({ place, testId }: { place: Place; testId: string }) {
  if (place.match === undefined) return null
  return (
    <p className="m-0 line-clamp-3 break-words text-[13px] leading-5 text-mist-300 [overflow-wrap:anywhere]" data-testid={testId}>
      {place.before}
      <mark className="rounded-[3px] bg-accent-wash px-0.5 font-semibold text-accent-400">{place.match}</mark>
      {place.after}
    </p>
  )
}

function HitCard({ hit, query, foundIn, today, yesterday }: { hit: Hit; query: string; foundIn: FoundIn; today: string; yesterday: string }) {
  const { t, i18n } = useTranslation()
  const [places, setPlaces] = useState<Place[] | null>(null)
  const [failed, setFailed] = useState(false)
  const { entry } = hit
  const listName = entry.list.inbox ? t('lists.inbox') : entry.list.name
  const where = hit.hit ? placeWords(hit.hit, t, i18n.language, today, yesterday) : ''
  const showMore = async () => {
    setFailed(false)
    try {
      setPlaces((await searchApi.places(entry.id, query, foundIn)).places)
    } catch {
      setFailed(true)
    }
  }
  return (
    <div className="flex min-w-0 items-start gap-3.5 border-b border-ink-700 px-4 py-3.5 last:border-b-0" data-testid="search-hit" data-id={entry.id}>
      <Link to={placeTarget(entry.id, hit.hit, query)} tabIndex={-1} aria-hidden className="max-sm:hidden">
        <Thumb entry={entry} />
      </Link>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="flex min-w-0 max-w-full items-center gap-1.5">
            <EntryMark entry={entry} className="text-mist-100" />
            <Link
              to={placeTarget(entry.id, hit.hit, query)}
              className="min-w-0 max-w-full truncate text-[15px] font-semibold text-mist-100 hover:underline"
              data-testid="search-hit-title"
            >
              {entry.title}
            </Link>
          </span>
          {entry.dead && (
            <span className="shrink-0 rounded-full bg-warn-500/10 px-2 py-0.5 text-[11px] font-semibold text-warn-500" data-testid="search-hit-dead">
              {t('entries.row.dead')}
            </span>
          )}
        </div>
        <p className="m-0 flex min-w-0 items-center gap-1.5 text-xs text-mist-500" data-testid="search-hit-list">
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: colorOf(entry.list.color, entry.list.inbox) }} aria-hidden />
          <span className="truncate">{listName}</span>
        </p>
        {hit.hit && <Excerpt place={hit.hit} testId="search-hit-excerpt" />}
        <p className="m-0 truncate text-xs text-mist-500" data-testid="search-hit-where">
          {where ? `${where} · ${entry.host}` : entry.host}
        </p>
        {places &&
          places.slice(1).map((place, index) => (
            <Link
              key={index}
              to={placeTarget(entry.id, place, query)}
              className="mt-1 flex min-w-0 flex-col gap-0.5 rounded-[8px] border-l-2 border-ink-700 py-0.5 pl-2.5 hover:border-accent-500"
              data-testid="search-place"
            >
              <Excerpt place={place} testId="search-place-excerpt" />
              <span className="truncate text-xs text-mist-500" data-testid="search-place-where">
                {placeWords(place, t, i18n.language, today, yesterday)}
              </span>
            </Link>
          ))}
        {hit.total_hits > 1 && !places && (
          <button type="button" className="self-start text-xs font-medium text-accent-400 hover:underline" onClick={() => void showMore()} data-testid="search-hit-more">
            {t('search.more', { count: hit.total_hits - 1 })}
          </button>
        )}
        {failed && <p className="m-0 text-xs text-mist-500">{t('errors.network')}</p>}
      </div>
    </div>
  )
}

/** The hits for a query; a new query starts over, an older answer that comes late is dropped. */
export function Hits({ query, summary = true, nothing }: { query: SearchQuery; summary?: boolean; nothing?: (page: SearchPage) => ReactNode }) {
  const { t } = useTranslation()
  const beat = useEntriesBeat()
  const [page, setPage] = useState<SearchPage | null>(null)
  const [failed, setFailed] = useState(false)
  const [more, setMore] = useState(false)
  const asked = useRef(0)
  const { q, tag, list_id, found_in, state } = query
  // Several at once (MARK-19); another search ends the selection (AC-9).
  const selection = useSelection(`${q}|${tag}|${list_id}|${found_in}|${state}`)

  const load = useCallback(() => {
    const mine = ++asked.current
    if (!q?.trim() && !tag) {
      setPage(null)
      return
    }
    searchApi
      .find({ q, tag, list_id, found_in, state })
      .then((found) => {
        if (mine !== asked.current) return
        setPage(found)
        setFailed(false)
      })
      .catch(() => {
        if (mine === asked.current) setFailed(true)
      })
  }, [q, tag, list_id, found_in, state])
  useEffect(load, [load, beat])

  const loadMore = async () => {
    if (!page?.next || more) return
    setMore(true)
    const mine = asked.current
    try {
      const found = await searchApi.find({
        q,
        tag,
        list_id,
        found_in,
        state,
        cursor: page.next,
      })
      if (mine === asked.current) setPage({ ...found, items: [...page.items, ...found.items] })
    } catch {
      setFailed(true)
    } finally {
      setMore(false)
    }
  }

  if (failed && !page)
    return (
      <p className="m-0 text-sm text-mist-500" data-testid="search-failed">
        {t('errors.network')}
      </p>
    )
  if (!page) return null
  return (
    <div className="flex flex-col gap-3" data-testid="search-hits">
      {(summary || page.items.length > 0) && page.total > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {summary && (
            <p className="m-0 text-[13px] text-mist-400" data-testid="search-count">
              {t('search.summary', {
                hits: t('search.hits', { count: page.total }),
                lists: t('search.lists', { count: page.lists }),
              })}
            </p>
          )}
          <div className="flex-1" />
          <SelectButton selection={selection} />
        </div>
      )}
      {page.building && (
        <p className="m-0 text-[13px] text-mist-500" role="status" data-testid="search-building">
          {t('search.building')}
        </p>
      )}
      {page.items.length === 0 &&
        (nothing?.(page) ?? (
          <p className="m-0 text-sm text-mist-500" data-testid="search-nothing">
            {t('search.nothing')}
          </p>
        ))}
      {page.items.length > 0 && (
        <div className="nn-card overflow-hidden p-0">
          {page.items.map((hit) => (
            <Pickable key={hit.entry.id} selection={selection} id={hit.entry.id} order={page.items.map((each) => each.entry.id)}>
              <HitCard hit={hit} query={page.query} foundIn={found_in ?? 'all'} today={page.today} yesterday={page.yesterday} />
            </Pickable>
          ))}
        </div>
      )}
      {page.next && (
        <div className="flex justify-center">
          <button type="button" className="nn-btn nn-btn-quiet" disabled={more} onClick={() => void loadMore()} data-testid="search-more">
            {t('entries.more')}
          </button>
        </div>
      )}
      <SelectBar selection={selection} entries={page.items.map((hit) => hit.entry)} allIds={() => searchApi.ids({ q, tag, list_id, found_in, state })} />
    </div>
  )
}
