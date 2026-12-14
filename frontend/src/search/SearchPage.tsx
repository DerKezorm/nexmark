/**
 * The page "Suche" (drawing S-Suche, MARK-9 AC-1 to AC-6, EC-1, EC-4, EC-10): the big field, the filters "Liste",
 * "Gefunden in" and "Zustand", the tag as "Tag: Juli ×", the sentence about the archive of dead pages, the hits. The
 * address keeps word and filters (`/search?q=…&tag=…&list=…&found_in=…&state=…`), so going back to the search after
 * opening a hit finds it as it was, and a tag anywhere links here (AC-3). One column, on a phone too. The field
 * understands operators, with suggestions, help and marks (MARK-29, `OperatorField`).
 */
import { X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { useTitle } from '../lib/title'
import { listPathName } from '../lists/looks'
import { useLists } from '../lists/store'
import { FOUND_IN, STATES, type FoundIn, type SearchPage as Page, type SearchState } from './api'
import { Hits } from './Hits'
import { OperatorField } from './OperatorField'

const SELECT = 'nn-field h-9 min-w-0 py-0 text-[13px]'

export function SearchPage() {
  const { t } = useTranslation()
  useTitle(t('search.title'))
  const [params, setParams] = useSearchParams()
  const { listing } = useLists()
  const q = params.get('q') ?? ''
  const tag = params.get('tag') ?? ''
  const listParam = Number(params.get('list') ?? '')
  const listId = Number.isInteger(listParam) && listParam > 0 ? listParam : undefined
  const foundIn = (FOUND_IN as readonly string[]).includes(params.get('found_in') ?? '') ? (params.get('found_in') as FoundIn) : 'all'
  const state = (STATES as readonly string[]).includes(params.get('state') ?? '') ? (params.get('state') as SearchState) : 'any'
  const lists = [...(listing?.own ?? []), ...(listing?.shared ?? [])]

  const set = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    setParams(next, { replace: true })
  }
  const listName = (id: number) => {
    const found = lists.find((row) => row.id === id)
    return found ? listPathName(found, t) : ''
  }

  const filters = [
    listId ? `${t('search.filter.list')}: ${listName(listId)}` : '',
    foundIn !== 'all' ? `${t('search.filter.foundIn')}: ${t(`search.foundIn.${foundIn}`)}` : '',
    state !== 'any' ? `${t('search.filter.state')}: ${t(`search.state.${state}`)}` : '',
    tag ? t('search.tag', { tag }) : '',
  ].filter(Boolean)

  const nothing = (page: Page) => (
    <div className="nn-card flex flex-col gap-1 p-4" data-testid="search-nothing">
      <p className="m-0 text-sm font-semibold text-mist-100">{t('search.nothing')}</p>
      {page.query && (
        <p className="m-0 break-words text-[13px] text-mist-400" data-testid="search-nothing-query">
          {t('search.nothingFor', { query: page.query })}
        </p>
      )}
      {filters.length > 0 && (
        <p className="m-0 break-words text-[13px] text-mist-400" data-testid="search-nothing-filters">
          {t('search.filtersSet', { filters: filters.join(' · ') })}
        </p>
      )}
    </div>
  )

  return (
    <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 py-5 md:px-8" data-testid="search-page">
      <h1 className="m-0 text-lg font-semibold text-mist-100">{t('search.title')}</h1>
      <OperatorField value={q} onValue={(value) => set('q', value)} label={t('search.field')} shortcut autoFocus testId="search-field" />
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <label className="flex min-w-0 flex-col gap-1 text-xs text-mist-500">
          {t('search.filter.list')}
          <select className={SELECT} value={listId ?? ''} onChange={(event) => set('list', event.target.value)} data-testid="search-list">
            <option value="">{t('search.allLists')}</option>
            {lists.map((row) => (
              <option key={row.id} value={row.id}>
                {listPathName(row, t)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-xs text-mist-500">
          {t('search.filter.foundIn')}
          <select className={SELECT} value={foundIn} onChange={(event) => set('found_in', event.target.value === 'all' ? '' : event.target.value)} data-testid="search-found-in">
            {FOUND_IN.map((name) => (
              <option key={name} value={name}>
                {t(`search.foundIn.${name}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-xs text-mist-500">
          {t('search.filter.state')}
          <select className={SELECT} value={state} onChange={(event) => set('state', event.target.value === 'any' ? '' : event.target.value)} data-testid="search-state">
            {STATES.map((name) => (
              <option key={name} value={name}>
                {t(`search.state.${name}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {tag && (
        <div>
          <button
            type="button"
            className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-0.5 text-xs text-mist-100"
            onClick={() => set('tag', '')}
            aria-label={t('search.tagClear', { tag })}
            data-testid="search-tag"
          >
            <span className="truncate">{t('search.tag', { tag })}</span>
            <X className="h-3 w-3 shrink-0" aria-hidden />
          </button>
        </div>
      )}
      {q.trim() || tag ? (
        <>
          <p className="m-0 text-xs text-mist-500" data-testid="search-archive-hint">
            {t('search.archiveHint')}
          </p>
          <Hits query={{ q, tag, list_id: listId, found_in: foundIn, state }} nothing={nothing} />
        </>
      ) : (
        <p className="m-0 text-sm text-mist-500" data-testid="search-start">
          {t('search.start')}
        </p>
      )}
    </div>
  )
}
