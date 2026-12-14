/**
 * The small pieces of the search on other pages (MARK-9): the place "Suche" at the top of the sidebar, Ctrl/⌘+K from
 * any page (B134), "In der Liste suchen" as this search (B136), and the box at the top of an entry's page that says
 * where the word stands in the version a hit opened (AC-7).
 */
import { Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, useLocation, useNavigate, useSearchParams } from 'react-router-dom'

import type { EntryDetail } from '../entries/api'
import { isSearchShortcut } from '../vendor/nexui'
import { searchApi, type VersionPlaces } from './api'
import { Hits } from './Hits'
import { localMoment, shortDay } from './words'

const ENTRY = 'group flex min-w-0 items-center gap-2.5 rounded-[9px] px-2.5 py-2 text-sm transition-colors '
const look = ({ isActive }: { isActive: boolean }) => ENTRY + (isActive ? 'nn-chosen' : 'text-mist-300 hover:bg-ink-800 hover:text-mist-100')

export function SearchPlace() {
  const { t } = useTranslation()
  return (
    <NavLink to="/search" className={look} data-testid="sidebar-search">
      <Search className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden />
      <span className="min-w-0 flex-1 truncate">{t('search.title')}</span>
      <kbd className="hidden shrink-0 text-[11px] text-mist-600 md:inline">{t('search.shortcut')}</kbd>
    </NavLink>
  )
}

/** Ctrl/⌘+K on any page opens the search; on the search page its field takes the keys itself. */
export function SearchShortcut() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  useEffect(() => {
    if (pathname === '/search') return
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || !isSearchShortcut(event)) return
      if (document.querySelector('[role="dialog"]')) return
      event.preventDefault()
      navigate('/search')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [pathname, navigate])
  return null
}

/** "In der Liste suchen": the hits of this list with their places instead of the rows. */
export function ListSearch({ listId, query }: { listId?: number; query: string }) {
  return (
    <div data-testid="list-search">
      <Hits query={{ q: query, list_id: listId }} />
    </div>
  )
}

/** "Gefunden in der Fassung von …" over an entry's page opened from a hit in the page text (AC-7). */
export function FoundInVersion({ entry }: { entry: EntryDetail }) {
  const { t, i18n } = useTranslation()
  const [params, setParams] = useSearchParams()
  const version = Number(params.get('version') ?? '')
  const q = params.get('q') ?? ''
  const [found, setFound] = useState<VersionPlaces | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    setFound(null)
    setFailed(false)
    if (!version || !q.trim()) return
    let live = true
    searchApi
      .version(entry.id, version, q)
      .then((answer) => live && setFound(answer))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [entry.id, version, q])
  if (!version || !q.trim() || (!found && !failed)) return null
  const close = () => {
    const next = new URLSearchParams(params)
    next.delete('version')
    next.delete('q')
    setParams(next, { replace: true })
  }
  return (
    <section className="nn-card flex flex-col gap-2 border-accent-500/40 p-3.5" data-testid="found-in-version">
      <div className="flex items-start gap-2">
        <h2 className="m-0 min-w-0 flex-1 text-sm font-semibold text-mist-100" data-testid="found-in-version-title">
          {failed || !found
            ? t('errors.network')
            : found.dead
              ? t('search.version.dead', {
                  day: shortDay(found.at_local, i18n.language),
                })
              : t('search.version.title', {
                  when: localMoment(found.at_local, found.today, found.yesterday, t, i18n.language),
                })}
        </h2>
        <button
          type="button"
          className="nn-btn nn-btn-ghost h-7 w-7 shrink-0 px-0"
          aria-label={t('search.version.close')}
          title={t('search.version.close')}
          onClick={close}
          data-testid="found-in-version-close"
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      </div>
      {found && found.text_dropped && <p className="m-0 text-[13px] text-mist-400">{t('search.version.dropped')}</p>}
      {found && !found.text_dropped && found.total === 0 && <p className="m-0 text-[13px] text-mist-400">{t('search.version.none', { query: q })}</p>}
      {found && found.places.length > 0 && (
        <>
          <p className="m-0 text-xs text-mist-500" data-testid="found-in-version-count">
            {found.more ? t('search.version.countMore', { count: found.total.toLocaleString(i18n.language), query: q }) : t('search.version.count', { count: found.total, query: q })}
          </p>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {found.places.map((place, index) => (
              <li
                key={index}
                className="break-words border-l-2 border-ink-700 pl-2.5 text-[13px] leading-5 text-mist-300 [overflow-wrap:anywhere]"
                data-testid="found-in-version-place"
              >
                {place.before}
                <mark className="rounded-[3px] bg-accent-wash px-0.5 font-semibold text-accent-400">{place.match}</mark>
                {place.after}
              </li>
            ))}
          </ul>
        </>
      )}
      {found?.shot && (
        <a
          href={`/api/entries/${entry.id}/versions/${found.version_id}/shot`}
          target="_blank"
          rel="noopener noreferrer"
          className="self-start text-xs font-medium text-accent-400 hover:underline"
          data-testid="found-in-version-shot"
        >
          {t('search.version.shot')}
        </a>
      )}
    </section>
  )
}
