/**
 * Settings › "Import und Export" › "Export" (MARK-16, drawing I-Export): "Format" (bookmark file, everything as a ZIP
 * with JSON, table), "Was mitkommt" (all own lists or one, the lists shared with the account on request, screenshots
 * and archived copies only for the ZIP with their size), "Export erstellen", and "Fertige Exporte" with format, made,
 * size, "Abholbar bis …" and "Herunterladen", or "abgelaufen". The export is made in the background; the page asks for
 * its state while one waits.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { bytes, day, dayTime } from '../lib/format'
import { Button, CheckboxRow, Notice, SelectField } from '../vendor/nexui'
import { exportApi, FORMATS, type ExportFormat, type ExportJob, type ExportView } from './api'

const POLL_MS = 1500

function Heading({ children }: { children: ReactNode }) {
  return <h3 className="m-0 text-[15px] font-semibold text-mist-100">{children}</h3>
}

function freshKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
}

export function ExportPanel() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const [view, setView] = useState<ExportView | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [format, setFormat] = useState<ExportFormat>('zip')
  const [which, setWhich] = useState<string>('own')
  const [shared, setShared] = useState(false)
  const [shots, setShots] = useState(false)
  const [copies, setCopies] = useState(false)
  const [key, setKey] = useState(freshKey)
  // A second click before the first is answered sends nothing (EC-12; the server holds the key as well).
  const sending = useRef(false)

  const fail = (error: unknown) =>
    setProblem(error instanceof ApiError ? errorText(error.code, error.values) : errorText('internal_error'))

  const load = useCallback(async () => {
    try {
      setView(await exportApi.view())
    } catch (error) {
      fail(error)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const waiting = view?.exports.some((job) => job.state === 'waiting' || job.state === 'running') ?? false
  const marks = view?.exports.map((job) => job.state).join(',')
  useEffect(() => {
    if (!waiting) return
    const timer = window.setTimeout(() => void load(), POLL_MS)
    return () => window.clearTimeout(timer)
  }, [waiting, load, marks])

  const chosen = useMemo(() => {
    if (!view) return []
    const own = which === 'own' ? view.own : view.own.filter((row) => String(row.id) === which)
    return shared ? [...own, ...view.shared] : own
  }, [view, which, shared])
  const shotBytes = chosen.reduce((sum, row) => sum + row.shots, 0)
  const copyBytes = chosen.reduce((sum, row) => sum + row.copies, 0)
  const zip = format === 'zip'

  async function create() {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    setProblem(null)
    try {
      await exportApi.ask({ format, lists: which === 'own' ? 'own' : Number(which), shared, shots: zip && shots, copies: zip && copies, key })
      setKey(freshKey())
      await load()
    } catch (error) {
      fail(error)
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  if (!view) return problem ? <Notice tone="danger">{problem}</Notice> : null

  const listName = (row: { name: string; inbox?: boolean; path?: string[] }) => (row.inbox ? t('lists.inbox') : [...(row.path ?? []), row.name].join(' › '))
  const sharedNames = view.shared.map((row) => t('transfer.export.sharedOf', { name: row.name, owner: row.owner })).join(', ')

  return (
    <div className="flex flex-col gap-6" data-testid="export-panel">
      {problem && (
        <Notice tone="danger">
          <span data-testid="export-problem">{problem}</span>
        </Notice>
      )}
      <section className="flex flex-col gap-3">
        <Heading>{t('transfer.export.formatTitle')}</Heading>
        <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label={t('transfer.export.formatTitle')}>
          {FORMATS.map((each) => (
            <label
              key={each}
              className={
                'flex cursor-pointer items-start gap-2.5 rounded-[10px] border px-3 py-2.5 ' +
                (format === each ? 'border-accent-500 bg-accent-wash' : 'border-ink-700')
              }
            >
              <input
                type="radio"
                name="export-format"
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent-500)]"
                checked={format === each}
                onChange={() => setFormat(each)}
                data-testid={`export-format-${each}`}
              />
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-medium text-mist-100">{t(`transfer.export.format.${each}`)}</span>
                <span className="text-[13px] leading-[1.45] text-mist-500">{t(`transfer.export.formatHint.${each}`)}</span>
              </span>
            </label>
          ))}
        </div>
      </section>
      <section className="flex flex-col gap-3">
        <Heading>{t('transfer.export.alongTitle')}</Heading>
        <SelectField
          label={t('transfer.export.lists')}
          hints={[t('transfer.export.listsHint')]}
          value={which}
          onChange={(event) => setWhich(event.target.value)}
          options={[
            { value: 'own', label: t('transfer.export.allOwn', { count: view.own.length }) },
            ...view.own.map((row) => ({ value: String(row.id), label: t('transfer.export.only', { name: listName(row) }) })),
          ]}
          data-testid="export-lists"
        />
        {view.shared.length > 0 && (
          <CheckboxRow
            label={t('transfer.export.shared')}
            hint={t('transfer.export.sharedHint', { names: sharedNames })}
            checked={shared}
            onChange={setShared}
            testId="export-shared"
          />
        )}
        <CheckboxRow
          label={t('transfer.export.shots')}
          hint={zip ? t('transfer.export.about', { size: bytes(shotBytes, lang) }) : t('transfer.export.onlyZip')}
          checked={zip && shots}
          disabled={!zip}
          onChange={setShots}
          testId="export-shots"
        />
        <CheckboxRow
          label={t('transfer.export.copies')}
          hint={zip ? t('transfer.export.about', { size: bytes(copyBytes, lang) }) : t('transfer.export.onlyZip')}
          checked={zip && copies}
          disabled={!zip}
          onChange={setCopies}
          testId="export-copies"
        />
        <div className="flex justify-end">
          <Button kind="primary" icon="Download" busy={busy} onClick={() => void create()} testId="export-create">
            {t('transfer.export.create')}
          </Button>
        </div>
      </section>
      <section className="flex flex-col gap-3" data-testid="export-done">
        <Heading>{t('transfer.export.doneTitle')}</Heading>
        {view.exports.length === 0 ? (
          <p className="m-0 text-[13px] text-mist-500" data-testid="export-none">
            {t('transfer.export.none')}
          </p>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-0 rounded-[12px] border border-ink-700 p-0">
            {view.exports.map((job) => (
              <ExportRow key={job.id} job={job} />
            ))}
          </ul>
        )}
        <p className="m-0 text-[13px] leading-[1.5] text-mist-500">{t('transfer.export.foot')}</p>
      </section>
    </div>
  )
}

function ExportRow({ job }: { job: ExportJob }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const muted = job.state !== 'done'
  let state: ReactNode
  if (job.state === 'done' && job.expires_at) state = t('transfer.export.until', { day: day(job.expires_at, lang) })
  else if (job.state === 'expired') state = t('transfer.export.expired')
  else if (job.state === 'failed') state = t(`transfer.export.failed.${job.error === 'no_space' || job.error === 'interrupted' ? job.error : 'other'}`)
  else state = t('transfer.export.making')
  return (
    <li
      className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-ink-800 px-3 py-2.5 text-[13px] last:border-b-0"
      data-testid={`export-row-${job.id}`}
      data-state={job.state}
    >
      <span className={`min-w-[9rem] font-medium ${muted ? 'text-mist-500' : 'text-mist-100'}`}>{t(`transfer.export.kind.${job.format}`)}</span>
      <span className="text-mist-500">{dayTime(job.created_at, lang)}</span>
      {job.state === 'done' && <span className="text-mist-500">{bytes(job.size, lang)}</span>}
      {job.state === 'done' && (job.left_out ?? 0) > 0 && (
        <span className="text-mist-500" data-testid={`export-left-out-${job.id}`}>
          {t('transfer.export.leftOut', { count: job.left_out })}
        </span>
      )}
      <span className="text-mist-500" data-testid={`export-state-${job.id}`}>
        {state}
      </span>
      <span className="ml-auto">
        {job.state === 'done' ? (
          <Button kind="secondary" size="sm" icon="Download" href={exportApi.fileUrl(job.id)} testId={`export-download-${job.id}`}>
            {t('transfer.export.download')}
          </Button>
        ) : (
          <span className="text-mist-500" aria-hidden>
            –
          </span>
        )}
      </span>
    </li>
  )
}
