/**
 * "Liste bearbeiten" (drawing W-Liste-Vorgaben, MARK-2 AC-4, AC-9, AC-12, EC-3): "‹ Name der Liste" back, the tabs
 * "Allgemein", "Wächter", "Meine Meldungen" and "Teilen", "Verwerfen" and "Speichern" for the open tab.
 *
 * - "Allgemein": name, colour, symbol and the default view, the owner's alone (EC-3); the others see them without a
 *   way to change. The inbox keeps its name (AC-13).
 * - "Wächter": the defaults for new entries of the list; the owner and "Bearbeiten" change them, "Lesen" only sees
 *   them (AC-12). MARK-5 may put its own tab here (`LIST_SLOTS.editTabs.watchers`).
 * - "Meine Meldungen" (MARK-8) and "Teilen" (MARK-10) come from their features; until then they say so.
 */
import { ChevronLeft } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, NavLink, useParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { ListKeep } from '../archive/parts'
import { viewOf } from '../entries/display'
import { errorText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { Segment } from '../vendor/nexui'
import { listsApi, type ListChange, type ListRow, type View, type WatchSpec } from './api'
import { listName, watchersReady } from './looks'
import { lookOf } from './palette'
import { ListGone } from './ListPage'
import { ListMark, LookFields, WatchRows, type Look } from './parts'
import { LIST_SLOTS, type EditTab } from './slots'
import { keepList, markGone, useList, useLists } from './store'

const TABS: readonly EditTab[] = ['general', 'watchers', 'notify', 'share']
const NAME_MAX = 200

function Buttons({ dirty, busy, ready = true, onDiscard, onSave }: { dirty: boolean; busy: boolean; ready?: boolean; onDiscard: () => void; onSave: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="flex justify-end gap-2 border-t border-ink-700 pt-4">
      <button type="button" className="nn-btn nn-btn-quiet" disabled={!dirty || busy} onClick={onDiscard} data-testid="edit-discard">
        {t('lists.edit.discard')}
      </button>
      <button type="button" className="nn-btn nn-btn-accent" disabled={!dirty || busy || !ready} onClick={onSave} data-testid="edit-save">
        {t('lists.edit.save')}
      </button>
    </div>
  )
}

function Problem({ text }: { text: string }) {
  if (!text) return null
  return (
    <p role="alert" className="m-0 text-sm text-bad-500" data-testid="edit-problem">
      {text}
    </p>
  )
}

function useSaving(list: ListRow) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const run = async (call: () => Promise<ListRow>): Promise<boolean> => {
    setBusy(true)
    setProblem('')
    try {
      keepList(await call())
      return true
    } catch (error) {
      if (error instanceof ApiError && error.code === 'list_gone') markGone(list.id)
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      return false
    } finally {
      setBusy(false)
    }
  }
  return { busy, problem, run }
}

function GeneralTab({ list }: { list: ListRow }) {
  const { t } = useTranslation()
  const owner = list.level === 'owner'
  const [name, setName] = useState(list.name)
  // The colour as the palette names it, so that an old key changes nothing unless the owner picks anew (EC-15).
  const start = lookOf(list)
  const [look, setLook] = useState<Look>(start)
  const [view, setView] = useState<View>(viewOf(list.default_view))
  const { busy, problem, run } = useSaving(list)
  if (!owner) {
    return (
      <div className="space-y-3" data-testid="edit-general-read">
        <p className="m-0 text-sm text-mist-400">{t('lists.edit.ownerOnly')}</p>
        <div className="flex items-center gap-2 text-sm text-mist-100">
          <ListMark list={list} />
          <span className="min-w-0 truncate">{listName(list, t)}</span>
        </div>
        <p className="m-0 text-sm text-mist-400">
          {t('lists.edit.defaultView')}: {t(`lists.view.${viewOf(list.default_view)}`)}
        </p>
      </div>
    )
  }
  const change: ListChange = {}
  if (!list.inbox && name.trim() !== list.name) change.name = name.trim()
  if (look.color !== start.color) change.color = look.color
  if (look.symbol !== start.symbol) change.symbol = look.symbol
  if (view !== viewOf(list.default_view)) change.default_view = view
  const dirty = Object.keys(change).length > 0
  const discard = () => {
    setName(list.name)
    setLook(start)
    setView(viewOf(list.default_view))
  }
  return (
    <div className="space-y-4" data-testid="edit-general">
      <label className="block text-sm">
        <span className="font-medium text-mist-100">{t('lists.dialog.name')}</span>
        {/* The list as it will look beside its name, as nexnotes' "Neuer Ordner" has it. */}
        <span className="mt-1 flex items-center gap-2.5">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[9px] border border-ink-700" data-testid="edit-look-preview">
            <ListMark list={{ ...look, inbox: list.inbox }} size={20} />
          </span>
          <input className="nn-field w-full" value={list.inbox ? t('lists.inbox') : name} disabled={list.inbox} maxLength={NAME_MAX} onChange={(event) => setName(event.target.value)} data-testid="edit-name" />
        </span>
        {list.inbox && <span className="mt-1 block text-[13px] text-mist-500">{t('lists.edit.inboxFixed')}</span>}
      </label>
      <LookFields look={look} onChange={(change) => setLook({ ...look, ...change })} />
      <Segment
        label={t('lists.edit.defaultView')}
        hints={[t('lists.edit.defaultViewHint')]}
        value={view}
        onChange={setView}
        options={[
          { value: 'rows', label: t('lists.view.rows'), testId: 'edit-view-rows' },
          { value: 'tiles', label: t('lists.view.tiles'), testId: 'edit-view-tiles' },
          { value: 'masonry', label: t('lists.view.masonry'), testId: 'edit-view-masonry' },
        ]}
        testId="edit-default-view"
      />
      <Problem text={problem} />
      <Buttons dirty={dirty} busy={busy} ready={list.inbox || name.trim() !== ''} onDiscard={discard} onSave={() => void run(() => listsApi.change(list.id, change))} />
    </div>
  )
}

function WatchersTab({ list }: { list: ListRow }) {
  const { t } = useTranslation()
  const { listing } = useLists()
  const allowed = listing?.allowed_every ?? ['15m', '1h', '6h', '1d', '7d']
  const readOnly = list.level === 'read'
  const [specs, setSpecs] = useState<WatchSpec[]>(list.watch_defaults)
  const [round, setRound] = useState(0)
  const { busy, problem, run } = useSaving(list)
  const dirty = JSON.stringify(specs) !== JSON.stringify(list.watch_defaults)
  return (
    <div className="space-y-4" data-testid="edit-watchers">
      <div>
        <h2 className="m-0 text-sm font-semibold text-mist-100">{t('lists.edit.watchersTitle')}</h2>
        <p className="m-0 mt-1 text-[13px] text-mist-500">{t('lists.edit.watchersLead')}</p>
        {readOnly && (
          <p className="m-0 mt-1 text-[13px] text-mist-500" data-testid="edit-watchers-read">
            {t('lists.edit.readOnly')}
          </p>
        )}
      </div>
      <WatchRows key={round} value={specs} onChange={setSpecs} allowed={allowed} readOnly={readOnly} />
      <p className="m-0 text-[13px] text-mist-500">{t('lists.dialog.dead')}</p>
      <ListKeep list={list} />
      <Problem text={problem} />
      {!readOnly && (
        <Buttons
          dirty={dirty}
          busy={busy}
          ready={watchersReady(specs)}
          onDiscard={() => {
            setSpecs(list.watch_defaults)
            setRound((was) => was + 1)
          }}
          onSave={() => void run(() => listsApi.setDefaults(list.id, specs))}
        />
      )}
    </div>
  )
}

function Later() {
  const { t } = useTranslation()
  return (
    <div className="nn-card p-4 text-sm text-mist-400" data-testid="edit-later">
      {t('lists.edit.later')}
    </div>
  )
}

export function EditList() {
  const { t } = useTranslation()
  const params = useParams()
  const id = Number(params.listId)
  const tab: EditTab = TABS.includes(params.tab as EditTab) ? (params.tab as EditTab) : 'general'
  const { list, gone, missing } = useList(id)
  useTitle(list ? `${t('lists.edit.title')} · ${listName(list, t)}` : null)
  if (gone || missing) return <ListGone gone={gone} />
  if (!list) return null
  let body: ReactNode
  if (tab === 'general') body = <GeneralTab key={list.updated_at} list={list} />
  else if (tab === 'watchers') body = LIST_SLOTS.editTabs.watchers?.(list) ?? <WatchersTab key={list.updated_at} list={list} />
  else body = LIST_SLOTS.editTabs[tab]?.(list) ?? <Later />
  return (
    <div className="mx-auto w-full max-w-[760px] space-y-4 p-4 md:p-8" data-testid="edit-list">
      <Link to={`/lists/${list.id}`} className="inline-flex max-w-full items-center gap-1 text-sm text-mist-400 hover:text-mist-100" data-testid="edit-back">
        <ChevronLeft className="h-4 w-4 shrink-0" aria-hidden />
        <span className="min-w-0 truncate">{listName(list, t)}</span>
      </Link>
      <h1 className="m-0 flex items-center gap-2 text-lg font-semibold text-mist-100">
        <ListMark list={list} size={18} />
        {t('lists.edit.title')}
      </h1>
      <nav aria-label={t('lists.edit.title')} className="flex gap-1 overflow-x-auto border-b border-ink-700" data-testid="edit-tabs">
        {TABS.map((each) => (
          <NavLink
            key={each}
            to={`/lists/${list.id}/edit/${each}`}
            replace
            className={'shrink-0 border-b-2 px-3 py-2 text-sm ' + (each === tab ? 'border-accent-500 font-medium text-mist-100' : 'border-transparent text-mist-400 hover:text-mist-100')}
            aria-current={each === tab ? 'page' : undefined}
            data-testid={`edit-tab-${each}`}
          >
            {t(`lists.edit.tabs.${each}`)}
          </NavLink>
        ))}
      </nav>
      {body}
    </div>
  )
}
