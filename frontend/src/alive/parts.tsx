/**
 * A dead page on the cards and on the entry's page (MARK-6): "täglich geprüft" and "Archiv öffnen" on a dead card,
 * "Wieder erreichbar" (AC-2, AC-3), and at the entry the box with the sentence, a redirect (EC-3) and a refusing
 * website (EC-4). There is no switch to turn the check off (AC-6).
 */
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'

import type { Entry, EntryDetail } from '../entries/api'
import { aliveState, archivedText, backText, sinceText } from './lines'

export function AliveRowState({ entry }: { entry: Entry }) {
  const { t } = useTranslation()
  const state = aliveState(entry)
  if (state === 'dead')
    return (
      <span className="inline-flex flex-wrap items-center justify-end gap-1.5 text-[11px]" data-testid="row-state" data-state="dead">
        <span className="text-mist-500">{t('alive.daily')}</span>
        <Link to={`/entries/${entry.id}#archive`} className="text-accent-400 hover:underline" data-testid="row-state-archive">
          {t('alive.open')}
        </Link>
      </span>
    )
  const word = state === 'back' ? t('alive.state.back') : state === 'browser_only' ? t('alive.browserOnly.title') : t('watchers.state.blocked')
  return (
    <span className="inline-flex flex-wrap items-center justify-end gap-1.5 text-[11px]" data-testid="row-state" data-state={state}>
      <span className={'rounded-[6px] px-1.5 py-0.5 font-medium ' + (state === 'back' ? 'bg-accent-wash text-accent-400' : 'bg-warn-500/10 text-warn-500')}>{word}</span>
      <Link to={`/entries/${entry.id}`} className="text-accent-400 hover:underline" data-testid="row-state-view">
        {state === 'back' ? t('watchers.actions.view') : t('watchers.actions.details')}
      </Link>
    </span>
  )
}

export function AliveBox({ entry }: { entry: EntryDetail }) {
  const { t, i18n } = useTranslation()
  const location = useLocation()
  useEffect(() => {
    if (location.hash === '#archive') document.getElementById('archive')?.scrollIntoView?.({ block: 'start' })
  }, [location.hash])
  const alive = entry.alive
  if (!alive) return null
  const parts: { key: string; title: string; text: string; tone: string }[] = []
  if (entry.browser_only || alive.browser_only) {
    // MARK-32 AC-9: instead of dead or refused.
    parts.push({ key: 'browser-only', title: t('alive.browserOnly.title'), text: t('alive.browserOnly.text'), tone: 'warn' })
  } else if (entry.dead) {
    const archived = archivedText(alive, t, i18n.language)
    parts.push({ key: 'dead', title: t('entries.row.dead'), text: archived ? t('alive.deadKeeps', { since: sinceText(alive, t), archived }) : `${sinceText(alive, t)}.`, tone: 'warn' })
  } else if (alive.back_at) parts.push({ key: 'back', title: t('alive.state.back'), text: backText(alive, t), tone: 'accent' })
  if (alive.redirect_to) parts.push({ key: 'redirect', title: t('alive.redirectTitle'), text: t('alive.redirect', { url: alive.redirect_to }), tone: 'quiet' })
  if (alive.blocked && !entry.dead && !(entry.browser_only || alive.browser_only)) parts.push({ key: 'blocked', title: t('watchers.state.blocked'), text: t('alive.blocked', { status: alive.blocked }), tone: 'warn' })
  if (parts.length === 0) return null
  return (
    <section className="nn-card flex flex-col gap-2.5 p-3.5" data-testid="alive-box">
      {parts.map((part) => (
        <div key={part.key} className="space-y-1" data-testid={`alive-${part.key}`}>
          <h2 className={'m-0 text-sm font-semibold ' + (part.tone === 'warn' ? 'text-warn-500' : part.tone === 'accent' ? 'text-accent-400' : 'text-mist-100')}>{part.title}</h2>
          <p className="m-0 break-words text-[13px] text-mist-300">{part.text}</p>
          {part.key === 'dead' && <p className="m-0 text-[12px] text-mist-500">{t('alive.daily')}</p>}
        </div>
      ))}
    </section>
  )
}
