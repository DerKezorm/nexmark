/**
 * The watchers on the pages (MARK-5): the state of a card in a list, always with a word (drawing W-Zustaende, AC-13,
 * EC-1, EC-4), the box "Wächter" on an entry's page (drawing S-Eintrag, AC-9, AC-10, AC-12), the area dashed in the
 * screenshot (AC-8), "Anpassen" and "Preis erkannt" in "Link speichern" (drawing S-Speichern, AC-7, AC-16) and the tab
 * "Wächter" of "Liste bearbeiten" (drawing W-Liste-Vorgaben, AC-7, AC-14).
 */
import { Bell } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import type { TFunction } from 'i18next'

import { ApiError } from '../api/client'
import { ListKeep } from '../archive/parts'
import type { Version } from '../archive/api'
import { Check } from '../components/Check'
import { Dialog } from '../components/Dialog'
import type { Entry, EntryDetail } from '../entries/api'
import { entriesChanged, useEntriesBeat } from '../entries/bus'
import { errorText } from '../lib/errors'
import type { Every, ListRow, WatchSpec } from '../lists/api'
import { keepList, useLists } from '../lists/store'
import { listsApi } from '../lists/api'
import { formatMoment } from '../vendor/nexui'
import { watchersApi, type Box, type ListWatchers, type Watcher } from './api'
import { boxStyle } from './boxes'
import { draftOf, plainSpec, ready, type Draft } from './drafts'
import { SpecCards, SpecEditor } from './editor'
import { priceText, sentenceText } from './sentence'
import { blockedLine, cardState, pausedLine } from './state'
import { WatcherDialog } from './WatcherDialog'

// --- The state of a card (AC-13) -------------------------------------------------------------------------------------

/** The word of the state and its button (never only a colour, AC-13). */
/** The states that warn: a watcher that cannot do its work (they stay with the field "Wächter-Status" off). */
const WARNINGS: ReadonlySet<string> = new Set(['area_missing', 'blocked', 'no_price'])

export function RowState({ entry, warnOnly = false }: { entry: Entry; warnOnly?: boolean }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const found = cardState(entry)
  // "Neu geändert" stands once, beside the title (drawing Main, MARK-7); the state here says nothing more.
  if (!found || found.state === 'changed') return null
  if (warnOnly && !WARNINGS.has(found.state)) return null
  const { state, watcher } = found
  const editable = entry.level === 'owner' || entry.level === 'edit'
  const tone = state === 'target' ? 'bg-accent-wash text-accent-400' : state === 'area_missing' || state === 'blocked' || state === 'no_price' ? 'bg-warn-500/10 text-warn-500' : 'bg-ink-800 text-mist-400'
  let action: ReactNode = null
  if (state === 'target')
    action = (
      <Link to={`/entries/${entry.id}`} className="text-accent-400 hover:underline" data-testid="row-state-view">
        {t('watchers.actions.view')}
      </Link>
    )
  else if (state === 'paused' && editable)
    action = (
      <button
        type="button"
        className="text-accent-400 hover:underline"
        onClick={() => {
          void Promise.all((entry.watch_states ?? []).filter((row) => row.paused).map((row) => watchersApi.resume(entry.id, row.id))).then(() => entriesChanged())
        }}
        data-testid="row-state-resume"
      >
        {t('watchers.actions.resume')}
      </button>
    )
  else if (state === 'area_missing' && editable && watcher)
    action = (
      <button type="button" className="text-accent-400 hover:underline" onClick={() => navigate(`/entries/${entry.id}?area=${watcher.id}`)} data-testid="row-state-rechoose">
        {t('watchers.actions.rechoose')}
      </button>
    )
  // "Preis nicht gefunden" leads straight to choosing the area in the entry's watcher dialog.
  else if (state === 'no_price' && editable && watcher)
    action = (
      <button type="button" className="text-accent-400 hover:underline" onClick={() => navigate(`/entries/${entry.id}?area=${watcher.id}`)} data-testid="row-state-choose-area">
        {watcher.spec.area ? t('watchers.area.change') : t('watchers.area.choose')}
      </button>
    )
  else if (state === 'blocked' || state === 'no_price')
    action = (
      <Link to={`/entries/${entry.id}`} className="text-accent-400 hover:underline" data-testid="row-state-details">
        {t('watchers.actions.details')}
      </Link>
    )
  return (
    <span className="inline-flex flex-wrap items-center justify-end gap-1.5 text-[11px]" data-testid="row-state" data-state={state}>
      <span className={'rounded-[6px] px-1.5 py-0.5 font-medium ' + tone}>{t(`watchers.state.${state}`)}</span>
      {action}
    </span>
  )
}

// --- The box on an entry's page (AC-9, AC-10, AC-12) -----------------------------------------------------------------

function kindText(spec: Watcher['spec'], t: TFunction): string {
  const kind = t(`watchers.kind.${spec.kind}`)
  return spec.area ? t('watchers.box.inArea', { kind, area: spec.area.name }) : kind
}

function resultText(watcher: Watcher, t: TFunction, language: string): string {
  if (!watcher.last_check_at) return t('watchers.box.never')
  const when = formatMoment(watcher.last_check_at, language)
  let what: string
  if (watcher.state === 'blocked') what = blockedLine(watcher, t)
  // MARK-32 AC-10: no error, the page is only the browser's.
  else if (watcher.state === 'browser_only') what = t('alive.browserOnly.title')
  else if (watcher.state === 'area_missing') what = t('watchers.line.areaMissing', { area: watcher.spec.area?.name ?? '' })
  else if (watcher.last_result?.key === 'failed') what = t('watchers.line.failed')
  else if (watcher.last_sentence && (watcher.state === 'changed' || watcher.state === 'target')) what = sentenceText(watcher.last_sentence, t, language)
  else if (watcher.state === 'no_price') what = watcher.spec.area ? t('watchers.line.noPriceArea', { area: watcher.spec.area.name }) : t('watchers.line.noPrice')
  else if (watcher.found_price) what = t(watcher.last_result && !['unchanged_price', 'learnt_price'].includes(watcher.last_result.key) ? 'watchers.box.priceNow' : 'watchers.box.price', { price: priceText(watcher.found_price, language) })
  else what = t('watchers.box.nothingNew')
  return `${when} · ${what}`
}

export function WatchBox({ entry }: { entry: EntryDetail }) {
  const { t, i18n } = useTranslation()
  const [params, setParams] = useSearchParams()
  const areaFor = params.get('area')
  // "Wächter einrichten" in the browser extension's popup opens the dialog at once (MARK-13 AC-20).
  const fromExtension = params.get('watch') === '1'
  const [open, setOpen] = useState<{ area?: number } | null>(areaFor ? { area: Number(areaFor) } : fromExtension && (entry.level === 'owner' || entry.level === 'edit') ? {} : null)
  const [problem, setProblem] = useState('')
  const [asked, setAsked] = useState<number | null>(null)
  const editable = entry.level === 'owner' || entry.level === 'edit'
  const rows = entry.watch_states ?? []

  const run = async (call: () => Promise<unknown>) => {
    setProblem('')
    try {
      await call()
      entriesChanged()
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
    }
  }
  const close = () => {
    setOpen(null)
    if (areaFor || fromExtension) {
      for (const name of ['area', 'watch', 'from', 'tab']) params.delete(name)
      setParams(params, { replace: true })
    }
  }

  // A home-network bookmark has no watcher (MARK-4 AC-12).
  if (entry.archive_state === 'local' || entry.fetch_state === 'local') return null
  // An entry without an address (a file, MARK-27 AC-7): nothing to watch, and the card says why.
  if (!entry.url)
    return (
      <section className="nn-card flex flex-col gap-1.5 p-3.5" data-testid="watch-box-file">
        <h2 className="m-0 flex items-center gap-1.5 text-sm font-semibold text-mist-100">
          <Bell className="h-4 w-4 text-mist-600" aria-hidden />
          {t('watchers.box.title')}
        </h2>
        <p className="m-0 text-[13px] text-mist-500">{t('errors.no_address')}</p>
      </section>
    )
  return (
    <section className="nn-card flex flex-col gap-3 p-3.5" data-testid="watch-box">
      <div className="flex items-center justify-between gap-2">
        <h2 className="m-0 flex items-center gap-1.5 text-sm font-semibold text-mist-100">
          <Bell className="h-4 w-4 text-accent-500" aria-hidden />
          {t('watchers.box.title')}
        </h2>
        {rows.length > 0 && (
          <span className="rounded-[6px] bg-ink-800 px-1.5 py-0.5 text-[11px] text-mist-400" data-testid="watch-box-mark">
            {entry.follows_default ? t('watchers.mark.default') : t('watchers.mark.own')}
          </span>
        )}
      </div>
      {rows.length === 0 && (
        <div className="space-y-1">
          <p className="m-0 text-sm text-mist-300" data-testid="watch-box-none">
            {t('watchers.none')}
          </p>
          <p className="m-0 text-[13px] text-mist-500">{t('watchers.noneHint')}</p>
        </div>
      )}
      {rows.map((row) => (
        <div key={row.id} className="space-y-1.5 border-t border-ink-700 pt-2.5 first-of-type:border-t-0 first-of-type:pt-0" data-testid="watch-box-row" data-state={row.state}>
          <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[13px]">
            <dt className="text-mist-500">{t('watchers.box.kind')}</dt>
            <dd className="m-0 min-w-0 break-words text-mist-100" data-testid="watch-box-kind">
              {kindText(row.spec, t)}
            </dd>
            <dt className="text-mist-500">{t('watchers.box.every')}</dt>
            <dd className="m-0 text-mist-100" data-testid="watch-box-every">
              {row.daily ? t('watchers.box.daily') : t(`watch.every.${row.spec.every}`)}
              {entry.follows_default ? ` ${t('watchers.box.ofList')}` : ''}
            </dd>
            <dt className="text-mist-500">{t('watchers.box.last')}</dt>
            <dd className="m-0 min-w-0 break-words text-mist-100" data-testid="watch-box-last">
              {resultText(row, t, i18n.language)}
            </dd>
            <dt className="text-mist-500">{t('watchers.box.next')}</dt>
            <dd className="m-0 text-mist-100" data-testid="watch-box-next">
              {row.paused ? pausedLine(row, t, i18n.language) : row.next_check_at ? formatMoment(row.next_check_at, i18n.language) : t('watchers.box.never')}
            </dd>
          </dl>
          {editable && (
            <div className="flex flex-wrap gap-1.5">
              <button type="button" className="nn-btn nn-btn-quiet" onClick={() => setOpen({})} data-testid="watch-box-edit">
                {t('watchers.actions.edit')}
              </button>
              <button
                type="button"
                className="nn-btn nn-btn-quiet"
                disabled={entry.running || asked === row.id || row.paused}
                onClick={() =>
                  void run(async () => {
                    setAsked(row.id)
                    await watchersApi.check(entry.id, row.id)
                  })
                }
                data-testid="watch-box-check"
              >
                {entry.running || asked === row.id ? t('watchers.actions.checking') : t('watchers.actions.check')}
              </button>
              {row.paused ? (
                <button type="button" className="nn-btn nn-btn-quiet" onClick={() => void run(() => watchersApi.resume(entry.id, row.id))} data-testid="watch-box-resume">
                  {t('watchers.actions.resume')}
                </button>
              ) : (
                <button type="button" className="nn-btn nn-btn-quiet" onClick={() => void run(() => watchersApi.pause(entry.id, row.id))} data-testid="watch-box-pause">
                  {t('watchers.actions.pause')}
                </button>
              )}
            </div>
          )}
        </div>
      ))}
      <p className="m-0 border-t border-ink-700 pt-2.5 text-[13px] text-mist-400" data-testid="watch-box-keep">
        {t('watchers.box.keep')}: {entry.keep ? t(`archive.keep.${entry.keep}`) : t('watchers.box.keepList')}
      </p>
      {editable && rows.length === 0 && (
        <button type="button" className="nn-btn nn-btn-quiet self-start" onClick={() => setOpen({})} data-testid="watch-box-set">
          {t('watchers.actions.set')}
        </button>
      )}
      {editable && !entry.follows_default && entry.list_watch_defaults.length > 0 && (
        <button type="button" className="nn-btn nn-btn-ghost self-start" onClick={() => void run(() => watchersApi.follow(entry.id))} data-testid="watch-box-follow">
          {t('watchers.actions.follow')}
        </button>
      )}
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500">
          {problem}
        </p>
      )}
      {open && <WatcherDialog entryId={entry.id} entry={entry} startArea={open.area} onClose={close} />}
    </section>
  )
}

// --- The area in the screenshot (AC-8) ---------------------------------------------------------------------------------

export function ShotOverlay({ entry, version }: { entry: EntryDetail; version: Version }) {
  const areas = (entry.watch_states ?? []).map((row) => row.spec.area).filter((area): area is NonNullable<typeof area> => !!area)
  const [found, setFound] = useState<{ box: Box; name: string }[]>([])
  const [size, setSize] = useState<[number, number]>([version.shot_width || 1280, version.shot_height || 900])
  const wanted = areas.map((area) => area.selector).join('\n')
  useEffect(() => {
    if (!wanted) return
    let live = true
    watchersApi
      .boxes(entry.id, version.id)
      .then((answer) => {
        if (!live) return
        if (answer.size?.[0]) setSize(answer.size)
        const out: { box: Box; name: string }[] = []
        for (const area of areas) {
          const box = answer.boxes.find((each) => each[4] === area.selector)
          if (box) out.push({ box, name: area.name })
        }
        setFound(out)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
    // The areas are read through `wanted`, their selectors.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entry.id, version.id, wanted])
  if (!wanted) return null
  return (
    <>
      {found.map(({ box, name }) => (
        <span key={box[4]} className="pointer-events-none absolute border-2 border-dashed border-accent-500" style={boxStyle(box, size)} data-testid="shot-area">
          <span className="absolute -top-5 left-0 rounded-[4px] bg-accent-500 px-1 text-[11px] text-white">{name}</span>
        </span>
      ))}
    </>
  )
}

// --- "Link speichern" (AC-7, AC-16) --------------------------------------------------------------------------------------

/** "Anpassen": the entry's own watchers before it is saved, or back to the list's. */
export function AdjustWatchers({ defaults, value, onChange }: { defaults: WatchSpec[]; value: WatchSpec[] | null; onChange: (value: WatchSpec[] | null) => void }) {
  const { t } = useTranslation()
  const { listing } = useLists()
  const allowed: readonly Every[] = listing?.allowed_every ?? ['15m', '1h', '6h', '1d', '7d']
  const [open, setOpen] = useState(false)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [tried, setTried] = useState(false)
  return (
    <>
      <button
        type="button"
        className="nn-btn nn-btn-quiet shrink-0"
        onClick={() => {
          setDrafts((value ?? defaults).map((spec) => draftOf(spec)))
          setTried(false)
          setOpen(true)
        }}
        data-testid="save-adjust"
      >
        {t('watchers.adjust.button')}
      </button>
      {open && (
        <Dialog title={t('watchers.adjust.title')} onClose={() => setOpen(false)} medium>
          <div className="space-y-4" data-testid="adjust-dialog">
            {drafts.length === 0 && <p className="m-0 text-[13px] text-mist-500">{t('watchers.noneHint')}</p>}
            <SpecCards
              drafts={drafts}
              onChange={setDrafts}
              allowed={allowed}
              defaultEvery={(draft) => defaults.find((spec) => spec.kind === draft.kind)?.every}
              showProblems={tried}
              render={(draft, index, put) => (
                <SpecEditor
                  draft={draft}
                  onChange={put}
                  allowed={allowed}
                  defaultEvery={defaults.find((spec) => spec.kind === draft.kind)?.every}
                  withDead={false}
                  showProblems={tried}
                  areaLater
                  index={index}
                />
              )}
            />
            <div className="flex flex-wrap justify-end gap-2">
              {value && (
                <button
                  type="button"
                  className="nn-btn nn-btn-ghost"
                  onClick={() => {
                    onChange(null)
                    setOpen(false)
                  }}
                  data-testid="adjust-default"
                >
                  {t('watchers.adjust.default')}
                </button>
              )}
              <button type="button" className="nn-btn nn-btn-quiet" onClick={() => setOpen(false)} data-testid="adjust-cancel">
                {t('common.cancel')}
              </button>
              <button
                type="button"
                className="nn-btn nn-btn-accent"
                onClick={() => {
                  setTried(true)
                  if (!ready(drafts)) return
                  onChange(drafts.map(plainSpec).filter((spec): spec is WatchSpec => spec !== null))
                  setOpen(false)
                }}
                data-testid="adjust-take"
              >
                {t('watchers.adjust.take')}
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  )
}

// --- "Liste bearbeiten › Wächter" (AC-7, AC-14) -----------------------------------------------------------------------

export function ListWatchersTab({ list, allowed }: { list: ListRow; allowed: readonly Every[] }) {
  const { t } = useTranslation()
  const readOnly = list.level === 'read'
  const [drafts, setDrafts] = useState<Draft[]>(() => list.watch_defaults.map((spec) => draftOf(spec)))
  const [apply, setApply] = useState(false)
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [entries, setEntries] = useState<ListWatchers | null>(null)
  const beat = useEntriesBeat()

  useEffect(() => {
    let live = true
    watchersApi
      .ofList(list.id)
      .then((answer) => live && setEntries(answer))
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [list.id, list.updated_at, beat])

  const specs = drafts.map(plainSpec).filter((spec): spec is WatchSpec => spec !== null)
  const dirty = JSON.stringify(specs) !== JSON.stringify(list.watch_defaults) || apply
  const save = async () => {
    setTried(true)
    if (!ready(drafts) || busy) return
    setBusy(true)
    setProblem('')
    try {
      await watchersApi.setDefaults(list.id, specs, apply)
      keepList(await listsApi.get(list.id))
      setApply(false)
      entriesChanged()
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
    } finally {
      setBusy(false)
    }
  }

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
      {drafts.length === 0 && <p className="m-0 text-[13px] text-mist-400" data-testid="list-no-defaults">{t('watchers.list.none')}</p>}
      <SpecCards drafts={drafts} onChange={setDrafts} allowed={allowed} showProblems={tried} readOnly={readOnly} />
      <p className="m-0 text-[13px] text-mist-500">{t('lists.dialog.dead')}</p>
      {!readOnly && (
        <label className="flex items-start gap-2.5 text-sm text-mist-100">
          <Check checked={apply} onChange={setApply} data-testid="list-apply" />
          <span className="flex flex-col">
            <span>{t('watchers.list.apply')}</span>
            {entries && entries.total > 0 && (
              <span className="text-[13px] text-mist-500" data-testid="list-apply-count">
                {t('watchers.list.following', { count: entries.following, total: entries.total })}
                {entries.own > 0 ? ` ${t('watchers.list.own', { count: entries.own })}` : ''}
              </span>
            )}
          </span>
        </label>
      )}
      <ListKeep list={list} />
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500" data-testid="edit-problem">
          {problem}
        </p>
      )}
      {!readOnly && (
        <div className="flex justify-end gap-2 border-t border-ink-700 pt-4">
          <button
            type="button"
            className="nn-btn nn-btn-quiet"
            disabled={!dirty || busy}
            onClick={() => {
              setDrafts(list.watch_defaults.map((spec) => draftOf(spec)))
              setApply(false)
            }}
            data-testid="edit-discard"
          >
            {t('lists.edit.discard')}
          </button>
          <button type="button" className="nn-btn nn-btn-accent" disabled={!dirty || busy} onClick={() => void save()} data-testid="edit-save">
            {t('lists.edit.save')}
          </button>
        </div>
      )}
      {entries && entries.entries.length > 0 && (
        <section className="space-y-2" data-testid="list-entries-watchers">
          <h3 className="m-0 text-sm font-semibold text-mist-100">{t('watchers.list.entries')}</h3>
          <ul className="m-0 list-none divide-y divide-ink-700 rounded-[10px] border border-ink-700 p-0">
            {entries.entries.map((row) => (
              <li key={row.id} className="flex min-w-0 items-center gap-3 px-3 py-2 text-[13px]" data-testid="list-entry-watcher">
                <Link to={`/entries/${row.id}`} className="min-w-0 flex-1 truncate text-mist-100 hover:underline">
                  {row.title}
                </Link>
                <span className="hidden min-w-0 truncate text-mist-500 sm:inline">{row.watchers.length ? row.watchers.map((spec) => t(`watchers.kind.${spec.kind}`)).join(', ') : t('entries.row.noWatcher')}</span>
                <span className="shrink-0 rounded-[6px] bg-ink-800 px-1.5 py-0.5 text-[11px] text-mist-400" data-testid="list-entry-mark">
                  {row.follows_default ? t('watchers.mark.default') : t('watchers.mark.own')}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

/** "Neue Liste": more watchers beside the first one (AC-7). */
export function MoreDefaults({ value, onChange, allowed }: { value: WatchSpec[]; onChange: (value: WatchSpec[]) => void; allowed: readonly Every[] }) {
  const [drafts, setDrafts] = useState<Draft[]>(() => value.map((spec) => draftOf(spec)))
  return (
    <SpecCards
      drafts={drafts}
      onChange={(next) => {
        setDrafts(next)
        onChange(next.map(plainSpec).filter((spec): spec is WatchSpec => spec !== null))
      }}
      allowed={allowed}
      showProblems
    />
  )
}

/** The tab "Wächter" of "Liste bearbeiten", with the beats the server allows. */
export function WatchersTab({ list }: { list: ListRow }) {
  const { listing } = useLists()
  return <ListWatchersTab key={list.updated_at} list={list} allowed={listing?.allowed_every ?? ['15m', '1h', '6h', '1d', '7d']} />
}
