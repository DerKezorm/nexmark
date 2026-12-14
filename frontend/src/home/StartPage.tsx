/**
 * The home page at `/` (MARK-21 AC-4 to AC-8, EC-2, EC-3, EC-6): the account's sections in its order, each with its
 * number, up to 6 entries as rows and "Alle ansehen"; "Startseite anpassen" at the top right. On a phone the sections
 * stand one below the other (they always do; the rows wrap like the lists').
 */
import { Settings2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'

import { useEntriesBeat } from '../entries/bus'
import { EntryRow } from '../entries/parts'
import { ListMark } from '../lists/parts'
import { useTitle } from '../lib/title'
import { homeApi, listOf, type HomePage, type Section } from './api'
import { LayoutDialog } from './LayoutDialog'

/** Where "Alle ansehen" of a section leads (AC-5 to AC-8). */
function allOf(section: Section): string {
  if (section.key === 'pinned') return '/all?filter=pinned'
  if (section.key === 'changed') return '/changes'
  if (section.key === 'recent') return '/all'
  return `/lists/${listOf(section.key)}`
}

export function StartPage() {
  const { t } = useTranslation()
  useTitle(t('home.title'))
  const beat = useEntriesBeat()
  const [page, setPage] = useState<HomePage | null>(null)
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState(false)
  const load = useCallback(() => {
    homeApi.page().then(
      (found) => {
        setPage(found)
        setFailed(false)
      },
      () => setFailed(true),
    )
  }, [])
  useEffect(load, [load, beat])

  const adjust = (
    <button type="button" className="nn-btn nn-btn-quiet" onClick={() => setOpen(true)} disabled={!page} data-testid="home-adjust">
      <Settings2 className="h-4 w-4" aria-hidden />
      {t('home.adjust')}
    </button>
  )

  return (
    <div className="mx-auto flex w-full max-w-[1100px] flex-col gap-6 px-4 py-5 md:px-8" data-testid="home-page">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="m-0 text-lg font-semibold text-mist-100">{t('home.title')}</h1>
        {page && page.sections.length > 0 && adjust}
      </div>
      {failed && !page && <p className="m-0 text-sm text-mist-500">{t('errors.network')}</p>}
      {page && page.sections.length === 0 && (
        <div className="flex flex-col items-start gap-3" data-testid="home-none">
          <p className="m-0 text-sm text-mist-500">{t('home.none')}</p>
          {adjust}
        </div>
      )}
      {page?.sections.map((section) => <HomeSection key={section.key} section={section} />)}
      {open && page && (
        <LayoutDialog
          page={page}
          onClose={() => setOpen(false)}
          onSaved={(next) => {
            setPage(next)
            setOpen(false)
          }}
        />
      )}
    </div>
  )
}

function HomeSection({ section }: { section: Section }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const heading = section.list ? (section.list.inbox ? t('lists.inbox') : section.list.name) : t(`home.section.${section.key}`)
  const empty = section.key === 'pinned' ? t('home.empty.pinned') : section.key === 'changed' ? t('home.empty.changed') : t('home.empty.entries')
  return (
    <section className="flex flex-col gap-2" aria-label={heading} data-testid="home-section" data-key={section.key}>
      <div className="flex min-w-0 items-center gap-2">
        {section.list && <ListMark list={section.list} />}
        <h2 className="m-0 min-w-0 truncate text-[15px] font-semibold text-mist-100" data-testid="home-section-title">
          {heading}
        </h2>
        <span className="shrink-0 text-xs tabular-nums text-mist-500" data-testid="home-section-count">
          {section.total}
        </span>
        <div className="flex-1" />
        <Link to={allOf(section)} className="shrink-0 text-[13px] text-accent-400 hover:underline" data-testid="home-section-all">
          {t('home.all')}
        </Link>
      </div>
      {section.items.length === 0 ? (
        <p className="m-0 text-sm text-mist-500" data-testid="home-section-empty">
          {empty}
        </p>
      ) : (
        <div className="nn-card overflow-hidden p-0">
          {section.items.map((entry) => (
            <EntryRow key={entry.id} entry={entry} showList onTag={(tag) => navigate(`/search?tag=${encodeURIComponent(tag)}`)} />
          ))}
        </div>
      )}
    </section>
  )
}
