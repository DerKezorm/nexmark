/**
 * Settings › "Import und Export" › "Import" (MARK-15, drawing I-Import): "1 · Quelle" (browser bookmarks, Linkwarden
 * as export file or directly from the server with a key, nexmark's ZIP), the line of the file read with "Andere Datei",
 * "2 · Sammlungen zuordnen" (folders, lists of the ZIP), "3 · Was mitkommt", the watchers for the new entries, the sum
 * with "Abbrechen" and "<n> Links importieren"; then the progress (the import goes on in the background) and the result
 * with the reasons for what was skipped. A file larger than the server takes is refused here with the limit (EC-14).
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { importErrorText } from './words'
import { bytes } from '../lib/format'
import { Button, Buttons, CheckboxRow, Field, Notice, Segment, SelectField } from '../vendor/nexui'
import {
  importApi,
  REASONS,
  type Collection,
  type ImportJob,
  type ImportView,
  type Plan,
  type Source,
  type Target,
  type WatcherChoice,
  STATE_SOURCES,
} from './api'

type Picked = 'bookmarks' | 'linkwarden' | 'nexmark' | 'pocket' | 'wallabag' | 'omnivore'
const PICKS: readonly Picked[] = ['bookmarks', 'linkwarden', 'nexmark', 'pocket', 'wallabag', 'omnivore']
const ZIP_PICKS: readonly Picked[] = ['nexmark', 'omnivore']
const ACCEPT: Record<Picked, string> = {
  bookmarks: '.html,.htm,text/html',
  linkwarden: '.json,application/json',
  nexmark: '.zip,application/zip',
  pocket: '.csv,text/csv',
  wallabag: '.json,application/json',
  omnivore: '.zip,application/zip',
}
const POLL_MS = 1500

/** The words of a source: "Sammlung" for Linkwarden, "Ordner" for bookmarks, "Liste" for nexmark's ZIP, "Zeile"
 * (Ungelesen, Archiviert) for Pocket, Wallabag and Omnivore (MARK-23). */
function wordsOf(source: Source): 'collections' | 'folders' | 'lists' | 'states' {
  if (source === 'bookmarks') return 'folders'
  if (source === 'nexmark') return 'lists'
  if (STATE_SOURCES.includes(source)) return 'states'
  return 'collections'
}


function Heading({ children }: { children: ReactNode }) {
  return <h3 className="m-0 text-[15px] font-semibold text-mist-100">{children}</h3>
}

function Lead({ children, testId }: { children: ReactNode; testId?: string }) {
  return (
    <p className="m-0 text-[13px] leading-[1.55] text-mist-500" data-testid={testId}>
      {children}
    </p>
  )
}

export function ImportPanel() {
  const { t, i18n } = useTranslation()
  const [view, setView] = useState<ImportView | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [pick, setPick] = useState<Picked>('bookmarks')
  const [lwMode, setLwMode] = useState<'file' | 'server'>('file')
  const [lwUrl, setLwUrl] = useState('')
  const [lwKey, setLwKey] = useState('')
  const job = view?.current ?? null

  const load = useCallback(async () => {
    try {
      setView(await importApi.current())
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : errorText('internal_error'))
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const waiting = job?.state === 'reading' || job?.state === 'running'
  useEffect(() => {
    if (!waiting) return
    const timer = window.setTimeout(() => void load(), POLL_MS)
    return () => window.clearTimeout(timer)
  }, [waiting, load, job?.done, job?.state])

  const fail = (error: unknown) =>
    setProblem(error instanceof ApiError ? importErrorText(error.code, error.values) : errorText('internal_error'))

  async function act(work: () => Promise<unknown>) {
    if (busy) return
    setBusy(true)
    setProblem(null)
    try {
      await work()
    } catch (error) {
      fail(error)
    } finally {
      setBusy(false)
    }
  }

  async function chooseFile(file: File | undefined) {
    if (!file || !view) return
    const most = (ZIP_PICKS.includes(pick) ? view.limits.zip_mb : view.limits.file_mb) * 1024 * 1024
    if (file.size > most) {
      setProblem(importErrorText('too_large', { max_mb: most / (1024 * 1024) }))
      return
    }
    await act(async () => {
      const made = await importApi.upload(pick, file)
      setView({ ...view, current: made })
    })
  }

  async function readServer() {
    if (!view) return
    await act(async () => {
      const made = await importApi.server(lwUrl.trim(), lwKey.trim())
      setLwKey('')
      setView({ ...view, current: made })
    })
  }

  async function dismiss() {
    if (!job || !view) return
    await act(async () => {
      await importApi.dismiss(job.id)
      setView({ ...view, current: null })
    })
  }

  if (!view) return problem ? <Notice tone="danger">{problem}</Notice> : null

  const fileWanted = pick !== 'linkwarden' || lwMode === 'file'
  const accept = ACCEPT[pick]
  const showSources = !job || job.state === 'failed'

  return (
    <div className="flex flex-col gap-6" data-testid="import-panel">
      {problem && (
        <Notice tone="danger">
          <span data-testid="import-problem">{problem}</span>
        </Notice>
      )}
      {showSources && (
        <section className="flex flex-col gap-3">
          <Heading>{t('transfer.import.sourceTitle')}</Heading>
          {job?.state === 'failed' && (
            <Notice tone="danger">
              <span data-testid="import-error">{importErrorText(job.error, { max_mb: view.limits.file_mb })}</span>
            </Notice>
          )}
          <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label={t('transfer.import.sourceTitle')}>
            {PICKS.map((each) => (
              <label
                key={each}
                className={
                  'flex cursor-pointer items-start gap-2.5 rounded-[10px] border px-3 py-2.5 ' +
                  (pick === each ? 'border-accent-500 bg-accent-wash' : 'border-ink-700')
                }
              >
                <input
                  type="radio"
                  name="import-source"
                  className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent-500)]"
                  checked={pick === each}
                  onChange={() => setPick(each)}
                  data-testid={`import-source-${each}`}
                />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-sm font-medium text-mist-100">{t(`transfer.import.source.${each}`)}</span>
                  <span className="text-[13px] leading-[1.45] text-mist-500">{t(`transfer.import.sourceHint.${each}`)}</span>
                </span>
              </label>
            ))}
          </div>
          {pick === 'linkwarden' && (
            <Segment
              label={t('transfer.import.lwMode')}
              hideLabel
              value={lwMode}
              onChange={(value) => setLwMode(value)}
              options={[
                { value: 'file', label: t('transfer.import.lwFile') },
                { value: 'server', label: t('transfer.import.lwServer') },
              ]}
              testId="import-lw-mode"
            />
          )}
          {fileWanted ? (
            <div className="flex flex-wrap items-center gap-3">
              <Button kind="primary" icon="Upload" busy={busy} accept={accept} onFile={(file) => void chooseFile(file)} testId="import-choose">
                {t('transfer.import.chooseFile')}
              </Button>
              <span className="text-[13px] text-mist-500">
                {t('transfer.import.limit', { size: bytes((ZIP_PICKS.includes(pick) ? view.limits.zip_mb : view.limits.file_mb) * 1024 * 1024, i18n.language) })}
              </span>
            </div>
          ) : (
            <form
              className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
              onSubmit={(event) => {
                event.preventDefault()
                void readServer()
              }}
            >
              <Field label={t('transfer.import.lwUrl')} value={lwUrl} onChange={(event) => setLwUrl(event.target.value)} placeholder="https://linkwarden.example.net" data-testid="import-lw-url" />
              <Field label={t('transfer.import.lwKey')} type="password" autoComplete="off" value={lwKey} onChange={(event) => setLwKey(event.target.value)} data-testid="import-lw-key" />
              <Button kind="primary" icon="Link" type="submit" disabled={busy || !lwUrl.trim() || !lwKey.trim()} testId="import-lw-read">
                {t('transfer.import.lwRead')}
              </Button>
              <p className="m-0 text-[13px] text-mist-500 sm:col-span-3">{t('transfer.import.lwKeyHint')}</p>
            </form>
          )}
        </section>
      )}
      {job?.state === 'reading' && (
        <Lead testId="import-reading">{t(job.source === 'linkwarden_server' ? 'transfer.import.readingServer' : 'transfer.import.reading', { name: job.file_name })}</Lead>
      )}
      {job?.state === 'read' && <ReadJob key={job.id} job={job} busy={busy} onCancel={() => void dismiss()} onStart={(plan) => act(async () => setView({ ...view, current: await importApi.start(job.id, plan) }))} />}
      {job?.state === 'running' && <Running job={job} />}
      {job?.state === 'done' && <Result job={job} busy={busy} onDone={() => void dismiss()} />}
    </div>
  )
}

function newName(collection: Collection, source: Source, t: (key: string) => string): string {
  if (collection.inbox) return t('lists.inbox')
  if (collection.label) return t(`transfer.import.state.${collection.label}`)
  if (collection.key === '') return t(`transfer.import.without.${wordsOf(source)}`)
  return collection.name
}

function encode(target: Target | undefined): string {
  if (!target) return 'skip'
  if ('skip' in target) return 'skip'
  if ('list' in target) return `list:${target.list}`
  return 'new'
}

function ReadJob({ job, busy, onCancel, onStart }: { job: ImportJob; busy: boolean; onCancel: () => void; onStart: (plan: Plan) => void }) {
  const { t, i18n } = useTranslation()
  const words = wordsOf(job.source)
  const summary = job.summary
  const isLinkwarden = job.source === 'linkwarden' || job.source === 'linkwarden_server'
  const [targets, setTargets] = useState<Record<string, Target>>(() => {
    const found: Record<string, Target> = {}
    for (const each of summary.collections) {
      const suggested = summary.suggest?.[each.key]
      found[each.key] = suggested && 'new' in suggested ? { new: newName(each, job.source, t) } : (suggested ?? { new: newName(each, job.source, t) })
    }
    return found
  })
  const [tags, setTags] = useState(true)
  const [notes, setNotes] = useState(true)
  const [skipKnown, setSkipKnown] = useState(true)
  const [archive, setArchive] = useState(job.source === 'linkwarden_server' && (summary.archive ?? 0) > 0)
  const [watchers, setWatchers] = useState<WatcherChoice>(job.source === 'nexmark' ? 'file' : 'list')
  const withText = job.source === 'wallabag' || job.source === 'omnivore'
  const [text, setText] = useState(true)
  const [pins, setPins] = useState(true)
  // Notes only where the source has some (MARK-23 AC-5).
  const hasNotes = !STATE_SOURCES.includes(job.source) || (summary.notes ?? 0) > 0

  // Each folder below its folder, indented (MARK-22 AC-9).
  const depthOf = useMemo(() => {
    const byKey = new Map(summary.collections.map((each) => [each.key, each]))
    const found = new Map<string, number>()
    for (const each of summary.collections) {
      let depth = 0
      let at = each.parent
      const seen = new Set<string>()
      while (at != null && byKey.has(at) && !seen.has(at)) {
        seen.add(at)
        depth++
        at = byKey.get(at)?.parent
      }
      found.set(each.key, depth)
    }
    return found
  }, [summary.collections])

  const counts = useMemo(() => {
    let links = 0
    const lists = new Set<string>()
    const byKey = new Map(summary.collections.map((each) => [each.key, each]))
    for (const each of summary.collections) {
      const target = targets[each.key]
      if (!target || 'skip' in target) continue
      const taken = each.count - (skipKnown ? each.known : 0)
      if (taken <= 0) continue
      links += taken
      if ('list' in target) lists.add(`list:${target.list}`)
      else lists.add(`new:${each.key}`)
      // A new list above holds the new lists below even without links of its own.
      let at = each.parent
      while (at != null && byKey.has(at)) {
        const above = targets[at]
        if (above && 'new' in above) lists.add(`new:${at}`)
        else if (above && 'list' in above) break
        at = byKey.get(at)?.parent
      }
    }
    const fresh = [...lists].filter((key) => key.startsWith('new:')).length
    return { links, lists: lists.size, fresh }
  }, [summary.collections, targets, skipKnown])

  const watcherOptions: WatcherChoice[] = job.source === 'nexmark' ? ['file', 'list', 'none', 'any_daily'] : ['list', 'none', 'any_daily']
  const readLine = job.source === 'nexmark' ? 'transfer.import.readLists' : `transfer.import.read.${words}`

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-ink-700 px-3 py-2.5" data-testid="import-readbar">
        <span className="min-w-0 text-sm text-mist-100">
          <span className="font-medium">{job.file_name}</span>
          {' · '}
          {t(readLine, { links: t(job.source === 'nexmark' ? 'transfer.import.n.entries' : 'transfer.import.n.links', { count: summary.links }), groups: t(`transfer.import.n.${job.source === 'nexmark' ? 'lists' : words}`, { count: summary.collections.length }) })}
        </span>
        <Button kind="secondary" size="sm" icon="RefreshCw" disabled={busy} onClick={onCancel} testId="import-other-file">
          {t('transfer.import.otherFile')}
        </Button>
      </div>

      <section className="flex flex-col gap-3">
        <Heading>{t(`transfer.import.mapTitle.${words}`)}</Heading>
        <Lead>{t(`transfer.import.mapLead.${words}`)}</Lead>
        <div className="flex flex-col divide-y divide-ink-700 rounded-[10px] border border-ink-700">
          <div className="hidden grid-cols-[minmax(0,1fr)_4rem_1.5rem_minmax(0,16rem)] gap-3 px-3 py-2 text-[12px] font-medium text-mist-500 sm:grid">
            <span>{t(`transfer.import.column.${job.source === 'linkwarden_server' ? 'linkwarden' : job.source}`)}</span>
            <span className="text-right">{t('transfer.import.column.links')}</span>
            <span aria-hidden="true">→</span>
            <span>{t('transfer.import.column.target')}</span>
          </div>
          {summary.collections.map((each) => {
            const name = each.inbox ? t('lists.inbox') : each.label ? t(`transfer.import.state.${each.label}`) : each.key === '' ? t(`transfer.import.without.${words}`) : each.name
            const fresh = newName(each, job.source, t)
            return (
              <div key={each.key} className="grid gap-2 px-3 py-2.5 sm:grid-cols-[minmax(0,1fr)_4rem_1.5rem_minmax(0,16rem)] sm:items-center sm:gap-3" data-testid={`import-row-${each.key}`}>
                <span className="min-w-0 break-words text-sm text-mist-100" style={{ paddingLeft: Math.min(depthOf.get(each.key) ?? 0, 6) * 14 }} data-depth={depthOf.get(each.key) ?? 0}>
                  {name}
                </span>
                <span className="text-[13px] text-mist-500 sm:text-right" data-testid={`import-count-${each.key}`}>
                  <span className="sm:hidden">{t('transfer.import.linksCount', { count: each.count })}</span>
                  <span className="hidden sm:inline">{each.count}</span>
                </span>
                <span aria-hidden="true" className="hidden text-mist-500 sm:inline">→</span>
                <select
                  className="nn-field w-full"
                  aria-label={t('transfer.import.targetOf', { name })}
                  value={encode(targets[each.key])}
                  data-testid={`import-target-${each.key}`}
                  onChange={(event) => {
                    const value = event.target.value
                    const next: Target = value === 'skip' ? { skip: true } : value === 'new' ? { new: fresh } : { list: Number(value.slice(5)) }
                    setTargets((old) => ({ ...old, [each.key]: next }))
                  }}
                >
                  {job.lists.map((list) => (
                    <option key={list.id} value={`list:${list.id}`}>
                      {list.inbox ? t('lists.inbox') : [...(list.path ?? []), list.name].join(' › ')}
                    </option>
                  ))}
                  <option value="new">{t('transfer.import.newList', { name: fresh })}</option>
                  <option value="skip">{t('transfer.import.skip')}</option>
                </select>
              </div>
            )
          })}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <Heading>{t('transfer.import.alongTitle')}</Heading>
        <CheckboxRow label={t('transfer.import.tags')} hint={t('transfer.import.tagsHint', { count: summary.tags })} checked={tags} onChange={setTags} testId="import-opt-tags" />
        {hasNotes && <CheckboxRow label={t('transfer.import.notes')} checked={notes} onChange={setNotes} testId="import-opt-notes" />}
        <CheckboxRow
          label={t('transfer.import.skipKnown')}
          hint={t('transfer.import.skipKnownHint', { count: summary.known })}
          checked={skipKnown}
          onChange={setSkipKnown}
          testId="import-opt-known"
        />
        {isLinkwarden && (
          <CheckboxRow
            label={t('transfer.import.archive')}
            hint={
              job.source === 'linkwarden_server'
                ? t('transfer.import.archiveHint', { size: bytes(summary.archive_bytes ?? 0, i18n.language) })
                : t('transfer.import.archiveFileHint')
            }
            checked={archive}
            disabled={job.source !== 'linkwarden_server' || !summary.archive}
            onChange={setArchive}
            testId="import-opt-archive"
          />
        )}
        {withText && (
          <CheckboxRow label={t('transfer.import.text')} hint={t('transfer.import.textHint', { count: summary.texts ?? 0 })} checked={text} onChange={setText} testId="import-opt-text" />
        )}
        {job.source === 'wallabag' && (
          <CheckboxRow label={t('transfer.import.pins')} hint={t('transfer.import.pinsHint', { count: summary.starred ?? 0 })} checked={pins} onChange={setPins} testId="import-opt-pins" />
        )}
      </section>

      <section className="flex max-w-md flex-col gap-2">
        <SelectField
          label={t('transfer.import.watchers')}
          hints={[t('transfer.import.watchersHint')]}
          value={watchers}
          onChange={(event) => setWatchers(event.target.value as WatcherChoice)}
          options={watcherOptions.map((value) => ({ value, label: t(`transfer.import.watcher.${value}`) }))}
          data-testid="import-watchers"
        />
      </section>

      <div className="flex flex-col gap-3 border-t border-ink-700 pt-4">
        <Lead testId="import-sum">{t('transfer.import.sum', { links: t('transfer.import.n.links', { count: counts.links }), lists: t('transfer.import.n.lists', { count: counts.lists }), fresh: t('transfer.import.n.fresh', { count: counts.fresh }) })}</Lead>
        <Buttons>
          <Button kind="secondary" icon="X" disabled={busy} onClick={onCancel} testId="import-cancel">
            {t('common.cancel')}
          </Button>
          <Button
            kind="primary"
            icon="Download"
            disabled={busy || counts.links === 0}
            onClick={() => onStart({ targets, tags, notes: notes && hasNotes, skip_known: skipKnown, archive, watchers, ...(withText ? { text } : {}), ...(job.source === 'wallabag' ? { pins } : {}) })}
            testId="import-start"
          >
            {t('transfer.import.start', { count: counts.links })}
          </Button>
        </Buttons>
      </div>
    </>
  )
}

function Running({ job }: { job: ImportJob }) {
  const { t } = useTranslation()
  const part = job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0
  return (
    <section className="flex flex-col gap-3" data-testid="import-running">
      <Heading>{t('transfer.import.runningTitle')}</Heading>
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-ink-800"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={job.total}
        aria-valuenow={job.done}
        aria-label={t('transfer.import.runningTitle')}
      >
        <div className="h-full bg-accent-500 transition-[width]" style={{ width: `${part}%` }} />
      </div>
      <Lead testId="import-progress">{t('transfer.import.progress', { done: job.done, total: job.total })}</Lead>
      <Lead>{t('transfer.import.background')}</Lead>
    </section>
  )
}

function Result({ job, busy, onDone }: { job: ImportJob; busy: boolean; onDone: () => void }) {
  const { t } = useTranslation()
  const result = job.result
  if (!result) return null
  const lists = result.lists_new + result.lists_used
  const skipped = REASONS.filter((reason) => (result.skipped[reason] ?? 0) > 0)
  return (
    <section className="flex flex-col gap-3" data-testid="import-result">
      <Heading>{t('transfer.import.doneTitle')}</Heading>
      <p className="m-0 text-sm text-mist-100" data-testid="import-result-line">
        {t('transfer.import.doneLine', { entries: t('transfer.import.n.entries', { count: result.entries }), lists: t('transfer.import.n.lists', { count: lists }), fresh: t('transfer.import.n.fresh', { count: result.lists_new }) })}
      </p>
      {skipped.length === 0 ? (
        <Lead>{t('transfer.import.noneSkipped')}</Lead>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {skipped.map((reason) => (
            <li key={reason} className="flex flex-col gap-0.5" data-testid={`import-skipped-${reason}`}>
              <span className="text-sm text-mist-100">{t(`transfer.import.skipped.${reason}`, { count: result.skipped[reason] })}</span>
              {(result.examples[reason] ?? []).length > 0 && (
                <span className="break-all text-[13px] text-mist-500">
                  {(result.examples[reason] ?? []).map((example) => example.title || example.url || t('transfer.import.noAddress')).join(' · ')}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      <Buttons>
        <Button kind="primary" icon="Check" disabled={busy} onClick={onDone} testId="import-finish">
          {t('transfer.import.finish')}
        </Button>
      </Buttons>
    </section>
  )
}
