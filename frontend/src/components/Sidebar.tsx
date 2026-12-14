/**
 * The sidebar, after the drawings "Main" and "S-Leer" (MARK-1 AC-2, AC-8): the mark with the name at the top, then the
 * main action "+ Neuer Link" (`ACTIONS.newLink`, MARK-3's dialog "Link speichern", for the list open now), the places
 * (`SIDEBAR_PLACES`: "Letzte Änderungen" MARK-7, "Alle Einträge" MARK-3), the heading "MEINE LISTEN" with "+" for a new
 * list on its right (`ACTIONS.newList`, MARK-2, as "ORDNER +" in nexnotes) and the account's lists below
 * (`SIDEBAR_LISTS.own`, MARK-2: the fixed "Eingang" first), "MIT MIR GETEILT" once a feature fills it
 * (`SIDEBAR_LISTS.shared`, MARK-2/MARK-10; nothing from it, no heading), and the account with the gear to the settings
 * at the bottom, like nexnotes. Until MARK-2 "MEINE LISTEN" says "Noch keine eigenen Listen". Each button is locked
 * while nobody set its action.
 */
import { Plus, Settings } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, useMatch } from 'react-router-dom'

import { ACTIONS, SIDEBAR_LISTS, SIDEBAR_PLACES, SIDEBAR_SECTIONS } from '../extensions'
import { useAuth } from '../state/auth'
import { Avatar } from './Avatar'
import { Logo } from './Logo'

const ENTRY = 'flex items-center gap-2.5 rounded-[9px] px-2.5 py-2 text-sm transition-colors '
const entryLook = ({ isActive }: { isActive: boolean }) => ENTRY + (isActive ? 'nn-chosen' : 'text-mist-300 hover:bg-ink-800 hover:text-mist-100')
/** The heading of a list: 11 px, semibold, in capitals (design system "Schrift"). */
const HEADING = 'm-0 px-2 pt-3 pb-1 text-[11px] font-semibold tracking-[0.07em] uppercase text-mist-500'

export function Sidebar({ onNavigate, width = 248 }: { onNavigate?: () => void; width?: number }) {
  const { t } = useTranslation()
  const { me } = useAuth()
  const shown = me?.display_name || me?.name || ''
  const newList = ACTIONS.newList
  const newLink = ACTIONS.newLink
  // "+ Neuer Link" saves into the list open now (its page or one of its tabs), as "+ Link speichern" in its head.
  const openList = useMatch('/lists/:listId/*')?.params.listId
  // Called on every render while a feature fills it, so it may read the feature's store; nothing (null) keeps the
  // heading away, as in the drawing S-Leer.
  const shared = SIDEBAR_LISTS.shared?.()
  // A list dragged onto "MEINE LISTEN" goes on top (MARK-22 AC-3).
  const [onTop, setOnTop] = useState(false)
  return (
    <nav aria-label={t('app.mainMenu')} style={{ width }} className="flex h-full flex-col border-r border-ink-700 bg-ink-900">
      <div className="px-4 pt-4 pb-3">
        <NavLink to="/" onClick={onNavigate} aria-label={t('app.home')} className="inline-flex">
          <Logo size={28} withWordmark />
        </NavLink>
      </div>
      <div className="px-2.5 pb-2">
        {/* Outlined, as in the drawing: the one filled button of a page is its own main action. */}
        <button
          type="button"
          className="nn-btn nn-btn-ghost h-9 w-full"
          disabled={!newLink}
          onClick={() => {
            onNavigate?.()
            newLink?.(openList && /^\d+$/.test(openList) ? Number(openList) : null)
          }}
          data-testid="sidebar-new-link"
        >
          <Plus className="h-4 w-4" strokeWidth={2.2} aria-hidden />
          {t('lists.newLink')}
        </button>
      </div>
      <div className="nn-scroll min-h-0 flex-1 overflow-y-auto px-2" data-testid="sidebar-places">
        {SIDEBAR_PLACES.length > 0 && (
          <div className="flex flex-col gap-0.5 pb-1" data-testid="sidebar-place-list">
            {SIDEBAR_PLACES.map((place) => (
              <div key={place.key}>{place.render()}</div>
            ))}
          </div>
        )}
        <section aria-labelledby="sidebar-own" data-testid="sidebar-own">
          <div
            className={'flex items-center justify-between rounded-lg pr-1 ' + (onTop ? 'ring-2 ring-accent-500' : '')}
            onDragOver={(event) => {
              if (!SIDEBAR_LISTS.ownDrop?.accepts()) return
              event.preventDefault()
              setOnTop(true)
            }}
            onDragLeave={() => setOnTop(false)}
            onDrop={(event) => {
              event.preventDefault()
              setOnTop(false)
              if (SIDEBAR_LISTS.ownDrop?.accepts()) SIDEBAR_LISTS.ownDrop.drop()
            }}
            title={onTop ? t('lists.toTop') : undefined}
            data-testid="sidebar-own-heading"
          >
            <h2 id="sidebar-own" className={HEADING}>
              {t('lists.own')}
            </h2>
            <button
              type="button"
              className="mt-2 rounded-md p-1 text-mist-500 hover:bg-ink-800 hover:text-mist-100 disabled:opacity-40 disabled:hover:bg-transparent"
              disabled={!newList}
              aria-label={t('lists.new')}
              title={t('lists.new')}
              onClick={() => {
                onNavigate?.()
                newList?.()
              }}
              data-testid="sidebar-new-list"
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={2.2} aria-hidden />
            </button>
          </div>
          {SIDEBAR_LISTS.own ? (
            SIDEBAR_LISTS.own()
          ) : (
            <p className="m-0 px-2 py-1 text-[13px] leading-[1.45] text-mist-500" data-testid="sidebar-own-empty">
              {t('lists.noneYet')}
            </p>
          )}
        </section>
        {shared != null && shared !== false && (
          <section aria-labelledby="sidebar-shared" className="pt-1" data-testid="sidebar-shared">
            <h2 id="sidebar-shared" className={HEADING}>
              {t('lists.shared')}
            </h2>
            {shared}
          </section>
        )}
        {SIDEBAR_SECTIONS.map((section) => (
          <div key={section.key}>{section.render()}</div>
        ))}
      </div>
      <div className="border-t border-ink-700 p-2">
        <NavLink
          to="/settings"
          onClick={onNavigate}
          aria-label={`${shown} · ${t('nav.settings')}`}
          title={`${shown} · ${t('nav.settings')}`}
          className={entryLook}
          data-testid="sidebar-account"
        >
          <Avatar accountId={me?.id ?? 0} name={shown} stamp={me?.avatar} />
          {/* The gear says "settings"; the word stays only for screen readers and the tooltip. */}
          <span className="min-w-0 flex-1 truncate">{shown}</span>
          <Settings className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden data-testid="sidebar-gear" />
        </NavLink>
      </div>
    </nav>
  )
}
