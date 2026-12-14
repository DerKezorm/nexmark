/**
 * The entries of a list, or of every list the account sees (drawing Main, MARK-3 AC-5, AC-7, AC-8, AC-9, AC-12, EC-7):
 * the filters with their numbers, "Sortieren", "In der Liste suchen", the rows or tiles, a page at a time with
 * "Mehr laden" (the server never sends all). A click on a tag opens the search with it over every list (AC-15 with
 * MARK-9 AC-3, B135); words in "In der Liste suchen" show the search's hits with their places (MARK-9 AC-4, B136).
 * A list also sorts by "Eigene Reihenfolge" (MARK-28), kept per list in this browser; dragging is `order.tsx`.
 * "Back" from an entry's page or its reading view returns to the same place (MARK-34 AC-4): what the list showed, with
 * its filter and how far it was scrolled, is kept per place in the history and drawn again at once, then refreshed.
 * Besides rows and tiles the masonry (MARK-33), with the account's columns and fields (`views.tsx`, `display.ts`).
 */
import { ArrowDown, ArrowUp } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate, useNavigationType, useSearchParams } from 'react-router-dom'

import type { View } from '../lists/api'
import { SearchField } from '../vendor/nexui'
import { entriesApi, type Direction, type Entry, type Filter, type Sort } from './api'
import { useEntriesBeat } from './bus'
import { onAccountChange } from '../state/account'
import { useAccountId } from '../state/auth'
import { OrderItem } from './order'
import { useOrdering } from './ordering'
import { useDisplay } from './display'
import { EntryRow, EntryTile } from './parts'
import { Pickable, SelectBar, SelectButton } from './select'
import { useSelection } from './selection'
import { ENTRY_SLOTS } from './slots'
import { CardGrid, Masonry } from './views'

/** "Angeheftet" right after "Alle" (MARK-21 AC-3, B406). */
const FILTERS: readonly Filter[] = ['all', 'pinned', 'changed', 'watched', 'dead']
/** In a shared list also "Noch nicht bewertet" (MARK-11 AC-7). */
const SHARED_FILTERS: readonly Filter[] = [...FILTERS, 'unvoted']
const SORTS: readonly Sort[] = ['newest', 'changed', 'title', 'price', 'votes']
/** A list has its own order besides (MARK-28 AC-4; not "Alle Einträge"). */
const LIST_SORTS: readonly Sort[] = [...SORTS, 'custom']
const PAGE = 50

type Loaded = {
  items: Entry[]
  counts: Partial<Record<Filter, number>>
  next: string | null
}

/** What a list showed at a place of the history, for "Back" (MARK-34 AC-4); forgotten with the account. */
type Kept = { filter: Filter; sort: Sort; direction: Direction; query: string; loaded: Loaded; scroll: number }
const KEPT = new Map<string, Kept>()
const KEPT_MOST = 20
/** The most entries the server gives at once: a list drawn again loads as many as it showed, up to this. */
const PAGE_MOST = 200
onAccountChange(() => KEPT.clear())

function keep(key: string, value: Kept): void {
  KEPT.delete(key)
  KEPT.set(key, value)
  while (KEPT.size > KEPT_MOST) KEPT.delete(KEPT.keys().next().value!)
}

export function EntryList({ listId, view, searchable, showList = false, empty, shared }: { listId?: number; view: View; searchable: boolean; showList?: boolean; empty: string; shared?: boolean }) {
  const { t } = useTranslation()
  const beat = useEntriesBeat()
  // The fields the account ticked, in every view (MARK-33 AC-9).
  const { fields } = useDisplay()
  // Back at a place of the history the list showed before: the same again (MARK-34 AC-4).
  const location = useLocation()
  const keepKey = `${location.key}|${listId ?? 'all'}`
  const navigation = useNavigationType()
  const [kept] = useState(() => (navigation === 'POP' ? KEPT.get(keepKey) : undefined))
  const restoring = useRef(kept?.loaded.items.length ?? 0)
  const root = useRef<HTMLDivElement>(null)
  // `?filter=pinned` from "Alle ansehen" on the home page (MARK-21 AC-5).
  const [params] = useSearchParams()
  const [filter, setFilter] = useState<Filter>(() => {
    if (kept) return kept.filter
    const asked = params.get('filter') as Filter | null
    return asked && (shared ? SHARED_FILTERS : FILTERS).includes(asked) ? asked : 'all'
  })
  const account = useAccountId() ?? 0
  const sortKey = listId !== undefined ? `nexmark.sort.${account}.${listId}` : ''
  const sorts = listId !== undefined ? LIST_SORTS : SORTS
  const [sort, setSortNow] = useState<Sort>(() => {
    if (kept) return kept.sort
    const stored = sortKey ? (localStorage.getItem(sortKey) as Sort | null) : null
    return stored && sorts.includes(stored) ? stored : 'newest'
  })
  const setSort = (value: Sort) => {
    setSortNow(value)
    if (sortKey) localStorage.setItem(sortKey, value)
  }
  const [direction, setDirection] = useState<Direction>(kept?.direction ?? '')
  const navigate = useNavigate()
  const [query, setQuery] = useState(kept?.query ?? '')
  const searching = query.trim() !== '' && ENTRY_SLOTS.listSearch !== undefined
  const onTag = (tag: string) => navigate(`/search?tag=${encodeURIComponent(tag)}`)
  const [loaded, setLoaded] = useState<Loaded | null>(kept?.loaded ?? null)
  const [failed, setFailed] = useState(false)
  const [more, setMore] = useState(false)
  const asked = useRef(0)
  // Several at once (MARK-19); another list ends the selection (AC-9).
  const selection = useSelection(listId)
  const order = loaded?.items.map((entry) => entry.id) ?? []

  const load = useCallback(() => {
    const mine = ++asked.current
    if (searching) return
    // Drawn again from the history: as many as it showed, so the place stays (AC-4).
    const limit = Math.min(PAGE_MOST, Math.max(PAGE, restoring.current))
    restoring.current = 0
    entriesApi
      .page({
        list_id: listId,
        filter,
        sort,
        direction,
        q: query.trim(),
        limit,
      })
      .then((page) => {
        if (mine !== asked.current) return
        setLoaded(page)
        setFailed(false)
      })
      .catch(() => {
        if (mine === asked.current) setFailed(true)
      })
  }, [listId, filter, sort, direction, query, searching])

  useEffect(load, [load, beat])

  // Keep what the list shows and how far it is scrolled for this place of the history (AC-4).
  useEffect(() => {
    if (!loaded) return
    keep(keepKey, { filter, sort, direction, query, loaded, scroll: KEPT.get(keepKey)?.scroll ?? 0 })
  }, [keepKey, loaded, filter, sort, direction, query])
  useLayoutEffect(() => {
    const main = root.current?.closest('main')
    if (!main) return
    if (kept) main.scrollTop = kept.scroll
    const note = () => {
      const stored = KEPT.get(keepKey)
      if (stored) stored.scroll = main.scrollTop
    }
    main.addEventListener('scroll', note, { passive: true })
    return () => main.removeEventListener('scroll', note)
  }, [keepKey, kept])

  const loadMore = async () => {
    if (!loaded?.next || more) return
    setMore(true)
    const mine = asked.current
    try {
      const page = await entriesApi.page({
        list_id: listId,
        filter,
        sort,
        direction,
        q: query.trim(),
        cursor: loaded.next,
        limit: PAGE,
      })
      // An entry moved below the loaded ones (Alt+End) comes with the next page: never twice.
      const known = new Set(loaded.items.map((entry) => entry.id))
      if (mine === asked.current) setLoaded({ ...page, items: [...loaded.items, ...page.items.filter((entry) => !known.has(entry.id))] })
    } catch {
      setFailed(true)
    } finally {
      setMore(false)
    }
  }

  const ordering = useOrdering({
    listId,
    items: loaded?.items ?? [],
    setItems: (items) => setLoaded((before) => (before ? { ...before, items } : before)),
    custom: sort === 'custom',
    total: loaded?.counts[filter] ?? loaded?.items.length ?? 0,
    hasMore: !!loaded?.next,
    selection,
    reload: load,
  })

  const turnable = sort === 'price' || sort === 'votes'
  // Price goes cheapest first, votes most first; turned, the other way (no price or votes stay last).
  const ascending = sort === 'price' ? direction !== 'desc' : direction === 'asc'

  return (
    <div ref={root} className="flex flex-col gap-3 px-4 py-3 md:px-6" data-testid="entries">
      <div className="flex flex-wrap items-center gap-2">
        {!searching && (
          <>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('entries.filter.label')}>
              {(shared ? SHARED_FILTERS : FILTERS).map((name) => (
                <button
                  key={name}
                  type="button"
                  aria-pressed={filter === name}
                  className={
                    'rounded-full border px-3 py-1 text-xs ' +
                    (filter === name ? 'border-accent-500 bg-accent-wash font-semibold text-accent-400' : 'border-ink-700 text-mist-500 hover:text-mist-100')
                  }
                  onClick={() => setFilter(name)}
                  data-testid={`entries-filter-${name}`}
                >
                  {t(`entries.filter.${name}`)} <span data-testid="entries-filter-count">{loaded?.counts[name] ?? ''}</span>
                </button>
              ))}
            </div>
            <div className="flex-1" />
            <label className="inline-flex items-center gap-2 text-xs text-mist-500">
              {t('entries.sort.label')}
              <select
                className="nn-field h-8 py-0 text-[13px]"
                value={sort}
                onChange={(event) => {
                  setSort(event.target.value as Sort)
                  setDirection('')
                }}
                data-testid="entries-sort"
              >
                {sorts.map((name) => (
                  <option key={name} value={name}>
                    {t(`entries.sort.${name}`)}
                  </option>
                ))}
              </select>
            </label>
            {turnable && (
              <button
                type="button"
                className="nn-btn nn-btn-ghost h-8 w-8 px-0"
                aria-label={ascending ? t('entries.sort.ascending') : t('entries.sort.descending')}
                title={ascending ? t('entries.sort.ascending') : t('entries.sort.descending')}
                onClick={() => setDirection(ascending ? 'desc' : 'asc')}
                data-testid="entries-direction"
              >
                {ascending ? <ArrowUp className="h-4 w-4" aria-hidden /> : <ArrowDown className="h-4 w-4" aria-hidden />}
              </button>
            )}
          </>
        )}
        {!searching && loaded && loaded.items.length > 0 && <SelectButton selection={selection} />}
        {searching && <div className="flex-1" />}
        {searchable && (
          <div className="w-full sm:w-72">
            {ENTRY_SLOTS.listSearchField ? (
              ENTRY_SLOTS.listSearchField({ value: query, onValue: setQuery, label: t('entries.search') })
            ) : (
              <SearchField value={query} onValue={setQuery} label={t('entries.search')} size="sm" maxLength={500} testId="entries-search" />
            )}
          </div>
        )}
      </div>
      {!searching && ordering.parts}
      {searching && ENTRY_SLOTS.listSearch?.({ listId, query: query.trim() })}
      {!searching && failed && !loaded && <p className="m-0 text-sm text-mist-500">{t('errors.network')}</p>}
      {!searching && loaded && loaded.items.length === 0 && (
        <p className="m-0 text-sm text-mist-500" data-testid="entries-empty">
          {loaded.counts.all === 0 && !query.trim() ? empty : t('entries.noneFound')}
        </p>
      )}
      {!searching && loaded && loaded.items.length > 0 && view === 'rows' && (
        <div className="nn-card overflow-hidden p-0" data-testid="entries-rows">
          {loaded.items.map((entry) => (
            <OrderItem key={entry.id} ordering={ordering} entry={entry}>
              <Pickable selection={selection} id={entry.id} order={order}>
                <EntryRow entry={entry} showList={showList} onTag={onTag} fields={fields} />
              </Pickable>
            </OrderItem>
          ))}
        </div>
      )}
      {!searching && loaded && loaded.items.length > 0 && view === 'tiles' && (
        <CardGrid testId="entries-tiles">
          {loaded.items.map((entry) => (
            <OrderItem key={entry.id} ordering={ordering} entry={entry} tile>
              <Pickable selection={selection} id={entry.id} order={order} tile>
                <EntryTile entry={entry} onTag={onTag} fields={fields} showList={showList} />
              </Pickable>
            </OrderItem>
          ))}
        </CardGrid>
      )}
      {!searching && loaded && loaded.items.length > 0 && view === 'masonry' && (
        <Masonry
          testId="entries-masonry"
          items={loaded.items.map((entry) => ({
            key: entry.id,
            node: (
              <OrderItem ordering={ordering} entry={entry} tile>
                <Pickable selection={selection} id={entry.id} order={order} tile>
                  <EntryTile entry={entry} onTag={onTag} fields={fields} showList={showList} masonry />
                </Pickable>
              </OrderItem>
            ),
          }))}
        />
      )}
      {!searching && loaded?.next && (
        <div className="flex justify-center">
          <button type="button" className="nn-btn nn-btn-quiet" disabled={more} onClick={() => void loadMore()} data-testid="entries-more">
            {t('entries.more')}
          </button>
        </div>
      )}
      {!searching && (
        <SelectBar
          selection={selection}
          entries={loaded?.items ?? []}
          allIds={() => entriesApi.ids({ list_id: listId, filter, sort, direction, q: query.trim() })}
        />
      )}
    </div>
  )
}
