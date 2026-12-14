/**
 * The phone's bar at the bottom (MARK-14 AC-5): Listen (with the number the lists show, the changes not seen yet in
 * all of them), Änderungen, Suche, Ich. Only at phone width (the frame shows it below `md`), and the lists' overview it
 * leads to: like the sidebar "+ Neuer Link" on top and "+" for a new list beside "MEINE LISTEN" (MARK-1 AC-8, MARK-2
 * AC-17).
 */
import { Bell, CircleUser, List, Plus, Search, type LucideIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { NavLink } from 'react-router-dom'

import { useUnseenTotal } from '../changes/total'
import { ACTIONS } from '../extensions'
import { AllEntriesPlace, OwnLists, SharedLists } from '../lists/SidebarLists'
import { TagsPlace } from '../tags/TagsPage'
import { useLists } from '../lists/store'

function Target({ to, icon: Icon, label, count, testId }: { to: string; icon: LucideIcon; label: string; count?: number; testId: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) => 'flex min-w-0 flex-1 flex-col items-center gap-0.5 py-1.5 text-[11px] ' + (isActive ? 'text-accent-500' : 'text-mist-400')}
      data-testid={testId}
    >
      <span className="relative">
        <Icon className="h-5 w-5" strokeWidth={1.8} aria-hidden />
        {count ? (
          <span
            className="absolute -right-2.5 -top-1.5 min-w-[18px] rounded-full bg-accent-500 px-1 text-center text-[10px] font-semibold leading-[18px] text-ink-950"
            data-testid="phone-bar-count"
          >
            {count > 99 ? '99+' : count}
          </span>
        ) : null}
      </span>
      <span className="max-w-full truncate">{label}</span>
    </NavLink>
  )
}

export function PhoneBar() {
  const { t } = useTranslation()
  const unseen = useUnseenTotal()
  return (
    <nav aria-label={t('quicksave.bar.label')} className="flex border-t border-ink-700 bg-ink-900 pb-[env(safe-area-inset-bottom)]">
      <Target to="/lists" icon={List} label={t('quicksave.bar.lists')} count={unseen} testId="phone-bar-lists" />
      <Target to="/changes" icon={Bell} label={t('quicksave.bar.changes')} testId="phone-bar-changes" />
      <Target to="/search" icon={Search} label={t('quicksave.bar.search')} testId="phone-bar-search" />
      <Target to="/settings" icon={CircleUser} label={t('quicksave.bar.me')} testId="phone-bar-me" />
    </nav>
  )
}

/** "Listen" on a phone: the places and lists of the sidebar as one page (`/lists`). */
export function ListsOverview() {
  const { t } = useTranslation()
  const { listing } = useLists()
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 px-4 py-5" data-testid="lists-overview">
      <div className="flex items-center justify-between gap-3">
        <h1 className="m-0 text-lg font-semibold">{t('quicksave.bar.lists')}</h1>
        {ACTIONS.newLink && (
          <button type="button" className="nn-btn nn-btn-ghost" onClick={() => ACTIONS.newLink?.(null)} data-testid="lists-overview-link">
            <Plus className="h-4 w-4" strokeWidth={2.2} aria-hidden />
            {t('lists.newLink')}
          </button>
        )}
      </div>
      <AllEntriesPlace />
      <TagsPlace />
      <section className="flex flex-col gap-1">
        <div className="flex items-center justify-between pr-1">
          <h2 className="m-0 px-2.5 text-[11px] font-semibold uppercase tracking-wide text-mist-500">{t('lists.own')}</h2>
          {ACTIONS.newList && (
            <button type="button" className="rounded-md p-2 text-mist-500 hover:bg-ink-800 hover:text-mist-100" aria-label={t('lists.new')} title={t('lists.new')} onClick={() => ACTIONS.newList?.()} data-testid="lists-overview-new">
              <Plus className="h-4 w-4" strokeWidth={2.2} aria-hidden />
            </button>
          )}
        </div>
        <OwnLists />
      </section>
      {listing && listing.shared.length > 0 && (
        <section className="flex flex-col gap-1">
          <h2 className="m-0 px-2.5 text-[11px] font-semibold uppercase tracking-wide text-mist-500">{t('lists.shared')}</h2>
          <SharedLists />
        </section>
      )}
    </div>
  )
}
