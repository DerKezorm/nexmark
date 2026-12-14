/**
 * Sharing a list (MARK-10, drawings G-Teilen, G-Geteilt, Main, H-Liste): "Teilen" in the head for its owner, the
 * module's dialog as it is with nexmark's own parts put into it (the tick "Neuen Personen eine Mail schicken" under
 * "Hat Zugriff", AC-1; under each person "seit 1.12. · hat 3 Einträge hinzugefügt"), the sentence about "Lesen" (`hint`,
 * D10) and nexmark's own part "Link für Gäste" after the sentence about inviting (`GuestLink.tsx`, MARK-12 AC-1: the
 * box "Link für Gäste an" in place of the module's buttons); "Liste verlassen" for the people it is shared with, asked
 * with the module's words (AC-7); the notice after an open list went away (EC-4).
 */
import { Share2, X } from 'lucide-react'
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'

import { problemText } from '../lib/errors'
import type { ListRow } from '../lists/api'
import { allLists, forgetList, refreshList, refreshLists } from '../lists/store'
import { useAccountId } from '../state/auth'
import { ShareDialog, fillShare, useShareTexts } from '../vendor/nexteilen'
import { CheckboxRow, ConfirmDialog } from '../vendor/nexui'
import { KIND, dialogRequest, mailToNewPeople, setMailToNewPeople, sharingApi, watchMailToNewPeople, type SharingExtra } from './api'
import { GuestLinkSection } from './GuestLink'
import { askLeave, askShare, sharingState, showLost, watchSharing } from './state'

const DIALOG = '[data-testid="share-dialog"]'

/** A place of nexmark's own beside the module's sentence about inviting: right before it (under "Hat Zugriff") or
 * right after it (where the module's part for guests would stand). The module has no slots for parts of an app; the
 * place follows the dialog as it draws itself anew. */
function useInvitePlace(testId: string, after = false): HTMLElement | null {
  const [place, setPlace] = useState<HTMLElement | null>(null)
  useEffect(() => {
    const host = document.createElement('div')
    host.dataset.testid = testId
    const settle = () => {
      const invite = document.querySelector(`${DIALOG} [data-testid="share-invite"]`)
      if (!invite) {
        if (host.isConnected) host.remove()
        setPlace(null)
        return
      }
      if (after ? invite.nextSibling !== host : host.nextSibling !== invite) invite.parentElement?.insertBefore(host, after ? invite.nextSibling : invite)
      setPlace(host)
    }
    settle()
    const watcher = new MutationObserver(settle)
    watcher.observe(document.body, { childList: true, subtree: true })
    return () => {
      watcher.disconnect()
      host.remove()
    }
  }, [testId, after])
  return place
}

/** One place under the name of each row of "Hat Zugriff", in the order of the rows (the server's order of shares). */
function useRowPlaces(count: number): HTMLElement[] {
  const [places, setPlaces] = useState<HTMLElement[]>([])
  useEffect(() => {
    const hosts: HTMLElement[] = []
    const settle = () => {
      const rows = [...document.querySelectorAll(`${DIALOG} [data-testid="share-row"]`)]
      const found: HTMLElement[] = []
      rows.forEach((row, index) => {
        const name = row.children[1]
        if (!name) return
        let host = hosts[index]
        if (!host) {
          host = document.createElement('div')
          host.dataset.testid = 'share-row-since'
          hosts[index] = host
        }
        if (host.parentElement !== name) name.appendChild(host)
        found.push(host)
      })
      for (const host of hosts.slice(rows.length)) host.remove()
      setPlaces((before) => (before.length === found.length && before.every((host, index) => host === found[index]) ? before : found))
    }
    settle()
    const watcher = new MutationObserver(settle)
    watcher.observe(document.body, { childList: true, subtree: true })
    return () => {
      watcher.disconnect()
      for (const host of hosts) host.remove()
    }
  }, [count])
  return places
}

function MailTick() {
  const { t } = useTranslation()
  const on = useSyncExternalStore(watchMailToNewPeople, mailToNewPeople)
  return <CheckboxRow label={t('sharing.mailNew')} checked={on} onChange={setMailToNewPeople} testId="share-mail-new" />
}

function shortDay(value: string, language: string): string {
  return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'numeric' }).format(new Date(value))
}

/** The module's dialog for one list, with nexmark's parts in it. */
export function ShareFor({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const place = useInvitePlace('share-mail-new-host')
  const guestPlace = useInvitePlace('share-guest-host', true)
  const [extra, setExtra] = useState<SharingExtra[]>([])
  const rows = useRowPlaces(extra.length)
  const load = useCallback(() => {
    sharingApi.extra(list.id).then(
      (answer) => setExtra(answer.people),
      () => setExtra([]),
    )
  }, [list.id])
  useEffect(() => {
    setMailToNewPeople(true)
    load()
  }, [load])
  const changed = () => {
    load()
    void refreshList(list.id)
    void refreshLists()
  }
  return (
    <>
      <ShareDialog
        kind={KIND}
        id={list.id}
        name={list.name}
        // A list with lists below says that each of them is shared on its own (MARK-22 AC-8).
        hint={allLists().some((row) => row.level === 'owner' && row.parent_id === list.id) ? `${t('sharing.hint')} ${t('sharing.sublists')}` : t('sharing.hint')}
        request={dialogRequest}
        accountsHref="/settings/accounts"
        onClose={onClose}
        onChange={changed}
      />
      {place && createPortal(<MailTick />, place)}
      {guestPlace && createPortal(<GuestLinkSection thingId={list.id} text={t('sharing.guestText', { name: list.name })} onChange={changed} />, guestPlace)}
      {rows.map((host, index) =>
        extra[index]
          ? createPortal(
              <span className="block text-xs text-[var(--nexui-text-muted)]">
                {t('sharing.since', { day: shortDay(extra[index].since, i18n.language), count: extra[index].added })}
              </span>,
              host,
              String(extra[index].id),
            )
          : null,
      )}
    </>
  )
}

/** "Teilen" in the head, for the owner only and never for the inbox (AC-1, AC-9); on a phone the symbol alone. */
export function ShareButton({ list }: { list: ListRow }) {
  const texts = useShareTexts()
  if (list.level !== 'owner' || list.inbox) return null
  return (
    <button type="button" className="nn-btn nn-btn-ghost max-md:w-9 max-md:px-0" aria-label={texts.terms.share} onClick={() => askShare(list)} data-testid="list-share">
      <Share2 className="h-4 w-4" aria-hidden />
      <span className="max-md:hidden">{texts.terms.share}</span>
    </button>
  )
}

/** The tab "Teilen" of "Liste bearbeiten": for the owner who has access and the dialog; for the others who shared it,
 * their level and "Liste verlassen". */
export function ShareTab({ list }: { list: ListRow }) {
  const { t } = useTranslation()
  const texts = useShareTexts()
  if (list.inbox) return <p className="m-0 text-sm text-mist-400" data-testid="share-tab-inbox">{t('sharing.inbox')}</p>
  if (list.level !== 'owner') {
    return (
      <div className="space-y-3" data-testid="share-tab-shared">
        <p className="m-0 text-sm text-mist-100">{t('lists.head.fromOwner', { name: list.owner?.name ?? t('sharing.former'), level: t(`lists.level.${list.level}`) })}</p>
        <button type="button" className="nn-btn nn-btn-quiet" onClick={() => askLeave(list)} data-testid="share-tab-leave">
          {t('sharing.leaveMenu')}
        </button>
      </div>
    )
  }
  return (
    <div className="space-y-3" data-testid="share-tab">
      {list.shared_with.length === 0 ? (
        <p className="m-0 text-sm text-mist-400">{texts.onlyYou}</p>
      ) : (
        <ul className="m-0 list-none space-y-1 p-0 text-sm text-mist-100">
          {list.shared_with.map((person) => (
            <li key={person.id} data-testid="share-tab-person">
              {t('lists.head.sharedLine', { name: person.name, level: t(`lists.level.${person.level}`) })}
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="nn-btn nn-btn-accent" onClick={() => askShare(list)} data-testid="share-tab-open">
        <Share2 className="h-4 w-4" aria-hidden />
        {texts.terms.share}
      </button>
    </div>
  )
}

/** "„Urlaub“ verlassen?" with the module's words; afterwards the list is gone for this person, and the page goes to
 * "Alle Einträge" if it showed that list. */
export function LeaveDialog({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t } = useTranslation()
  const texts = useShareTexts()
  const me = useAccountId()
  const navigate = useNavigate()
  const location = useLocation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const go = async () => {
    if (me === null) return
    setBusy(true)
    try {
      await sharingApi.leave(list.id, me)
      forgetList(list.id)
      void refreshLists()
      onClose()
      if (location.pathname.startsWith(`/lists/${list.id}`)) navigate('/all')
    } catch (error) {
      setProblem(problemText(error))
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      title={fillShare(texts.leaveAsk, { name: list.name })}
      text={texts.leaveText}
      confirm={{ label: texts.leave, kind: 'danger', icon: 'LogOut' }}
      cancel={texts.cancel}
      closeLabel={t('common.close')}
      busy={busy}
      error={problem || undefined}
      onConfirm={() => void go()}
      onCancel={onClose}
      testId="leave-dialog"
    />
  )
}

/** The dialogs "Verlassen" and "Teilen" over every page, while one is asked. */
export function SharingHost() {
  const { leaving, sharing } = useSyncExternalStore(watchSharing, sharingState)
  return (
    <>
      {leaving && <LeaveDialog list={leaving} onClose={() => askLeave(null)} />}
      {sharing && <ShareFor key={sharing.id} list={sharing} onClose={() => askShare(null)} />}
    </>
  )
}

/** After an open list went away (EC-4): back to "Alle Einträge" if the page still shows it. */
export function LostGuide() {
  const { lost } = useSyncExternalStore(watchSharing, sharingState)
  const navigate = useNavigate()
  const location = useLocation()
  useEffect(() => {
    if (lost && location.pathname.startsWith(`/lists/${lost.id}`)) navigate('/all', { replace: true })
  }, [lost, location.pathname, navigate])
  return null
}

/** "Du hast keinen Zugriff mehr auf „…“." over every page after an open list went away (EC-4). */
export function LostNotice() {
  const { t } = useTranslation()
  const { lost } = useSyncExternalStore(watchSharing, sharingState)
  if (lost === null) return null
  return (
    <div role="status" className="flex items-center gap-3 border-b border-ink-700 bg-ink-850 px-4 py-2 text-sm text-mist-200" data-testid="list-lost">
      <p className="m-0 min-w-0 flex-1 break-words">{t('sharing.lost', { name: lost.name })}</p>
      <button type="button" className="nn-btn nn-btn-ghost w-8 px-0" aria-label={t('common.close')} onClick={() => showLost(null)} data-testid="list-lost-close">
        <X className="h-4 w-4" aria-hidden />
      </button>
    </div>
  )
}
