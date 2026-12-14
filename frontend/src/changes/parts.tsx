/**
 * The small pieces of MARK-7 on other pages: "Letzte Änderungen" at the top of the sidebar with the number of changes
 * not seen (AC-8, EC-5), the time zone the page tells the server (EC-16), the short diff of a price on a phone (AC-1),
 * "Vergleichen" beside a version and "Ganzen Verlauf zeigen (N)" (AC-14, EC-1), "Verlauf ansehen" on a phone.
 */
import { History } from 'lucide-react'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, NavLink } from 'react-router-dom'

import type { Version } from '../archive/api'
import type { Entry, EntryDetail } from '../entries/api'
import { changesApi } from './api'
import { useUnseenTotal } from './total'
import { priceDiff } from './words'

const ENTRY = 'group flex min-w-0 items-center gap-2.5 rounded-[9px] px-2.5 py-2 text-sm transition-colors '
const look = ({ isActive }: { isActive: boolean }) => ENTRY + (isActive ? 'nn-chosen' : 'text-mist-300 hover:bg-ink-800 hover:text-mist-100')

export function RecentPlace({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation()
  const total = useUnseenTotal()
  return (
    <NavLink to="/changes" className={look} onClick={onNavigate} data-testid="sidebar-changes">
      <History className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden />
      <span className="min-w-0 flex-1 truncate">{t('changes.title')}</span>
      {total > 0 && (
        <span className="shrink-0 rounded-full bg-accent-wash px-1.5 text-xs font-semibold tabular-nums text-accent-400" data-testid="sidebar-changes-count">
          {total}
        </span>
      )}
    </NavLink>
  )
}

let zoneSent = false

/** Once per page load the browser's time zone goes to the server, for the days of "Letzte Änderungen" (EC-16). */
export function ZoneReporter() {
  useEffect(() => {
    if (zoneSent) return
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
    if (!zone) return
    zoneSent = true
    changesApi.zone(zone).catch(() => {
      zoneSent = false
    })
  }, [])
  return null
}

/** "− 1.240 € + 1.090 € · −12 %" (AC-1): on a phone, for a price change not seen yet. */
export function ShortDiff({ entry, always = false }: { entry: Entry; always?: boolean }) {
  const { t, i18n } = useTranslation()
  const found = entry.changed || always ? priceDiff(entry.last_sentence, i18n.language) : null
  if (!found) return null
  return (
    <p className={'m-0 flex flex-wrap items-baseline gap-x-2 text-[13px] tabular-nums' + (always ? '' : ' sm:hidden')} data-testid="short-diff">
      <span className="text-bad-500 line-through" aria-label={t('changes.oldPrice', { price: found.old })}>
        − {found.old}
      </span>{' '}
      <span className="font-semibold text-ok-500" aria-label={t('changes.newPrice', { price: found.now })}>
        + {found.now}
      </span>{' '}
      <span className="text-mist-500">· {found.percent}</span>
    </p>
  )
}

/** "Vergleichen" beside a version: this one against the one before (AC-14); the very first has none (EC-1). */
export function CompareLink({ entry, version, versions }: { entry: EntryDetail; version: Version; versions: Version[] }) {
  const { t } = useTranslation()
  const last = versions[versions.length - 1]
  if (version.reason === 'first' || (version.id === last?.id && (entry.versions ?? versions.length) <= versions.length)) return null
  return (
    <Link to={`/entries/${entry.id}/history?b=${version.id}`} className="text-[13px] text-accent-400 hover:underline" data-testid="archive-compare">
      {t('changes.compare.action')}
    </Link>
  )
}

/** "Ganzen Verlauf zeigen (N)" under the box "Fassungen" (AC-14). */
export function HistoryLink({ entry, total }: { entry: EntryDetail; total: number }) {
  const { t } = useTranslation()
  if (total < 1) return null
  return (
    <Link to={`/entries/${entry.id}/history`} className="self-start text-[13px] text-accent-400 hover:underline" data-testid="archive-history">
      {t('archive.showAll', { count: total })}
    </Link>
  )
}

/** On a phone the newest change with its short diff and "Verlauf ansehen ›" (drawing H-Eintrag, AC-14). */
export function PhoneHistory({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation()
  if (!entry.versions) return null
  return (
    <div className="nn-card flex flex-col gap-1.5 p-3.5 sm:hidden" data-testid="phone-history">
      <ShortDiff entry={entry} always />
      <Link to={`/entries/${entry.id}/history`} className="text-[13px] font-medium text-accent-400" data-testid="phone-history-link">
        {t('changes.history.view')}
      </Link>
    </div>
  )
}
