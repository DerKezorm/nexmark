/**
 * The archive on an entry's page (MARK-4): what the fetch is doing, the newest version with its screenshot (or the
 * PDF or picture), the versions with "Jetzt archivieren", and the box "Archiv" with "Immer im Browser laden". A
 * version from the page browser offers its PDF and its HTML file with their sizes (MARK-24 AC-3, EC-2, EC-3).
 * "Fassungen aufbewahren" and the hint about the browser stand in the dialog "Wächter", once per entry (AC-2, AC-5,
 * `KeepPart`). `ListKeep` is the list's choice in "Liste bearbeiten" › "Wächter".
 */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { Check } from '../components/Check'
import { entriesChanged, useEntriesBeat } from '../entries/bus'
import type { EntryDetail, Keep } from '../entries/api'
import type { ListRow } from '../lists/api'
import { refreshLists } from '../lists/store'
import { problemText } from '../lib/errors'
import { bytes } from '../lib/format'
import { ConfirmDialog, formatMoment } from '../vendor/nexui'
import { SHOT_MOST, archiveApi, copyUrl, fileUrl, shotUrl, type Version, type Versions } from './api'
import { ARCHIVE_SLOTS, errorReason, reasonText } from './slots'

const SHOWN = 5
const POLL_MS = 3000

/** What the fetch of the entry is doing now, or why the last one made no version. */
export function ArchiveStatus({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation()
  if (entry.running) {
    return (
      <p className="m-0 text-[13px] text-accent-400" role="status" data-testid="archive-running">
        {t(entry.running_browser ? 'archive.runningBrowser' : 'archive.running')}
      </p>
    )
  }
  if (entry.archive_state === 'full') {
    return (
      <p className="m-0 text-[13px] text-warn-500" data-testid="archive-full">
        {t('archive.full')}
      </p>
    )
  }
  if (entry.archive_state === 'failed' && entry.archive_error) {
    return (
      <p className="m-0 text-[13px] text-warn-500" data-testid="archive-failed">
        {t('archive.failed', { reason: errorReason(entry.archive_error, t) })}
      </p>
    )
  }
  return null
}

const COPIES = ['pdf', 'html'] as const

/** "PDF · 1,2 MB" and "HTML · 340 KB" open in a new tab; with `full` also "Herunterladen" and why one is missing. */
function Copies({ entry, version, full }: { entry: EntryDetail; version: Version; full: boolean }) {
  const { t, i18n } = useTranslation()
  const parts = COPIES.map((kind) => {
    const size = version.shot_dropped ? 0 : (version[`${kind}_bytes`] ?? 0)
    const missing = version[`${kind}_missing`] ?? ''
    const name = t(`archive.copy.${kind}`)
    if (size > 0) {
      const shown = bytes(size, i18n.language)
      return (
        <span key={kind} className="inline-flex items-center gap-1.5" data-testid={`archive-copy-${kind}`}>
          <a
            href={copyUrl(entry.id, version, kind)}
            target="_blank"
            rel="noopener noreferrer"
            className={full ? 'nn-btn nn-btn-quiet' : 'text-xs text-accent-400 hover:underline'}
            aria-label={t('archive.copy.openLabel', { kind: name, size: shown })}
            data-testid={`archive-copy-${kind}-open`}
          >
            {t('archive.copy.open', { kind: name, size: shown })}
          </a>
          {full && (
            <a
              href={copyUrl(entry.id, version, kind, true)}
              download
              className="text-xs text-accent-400 hover:underline"
              aria-label={t('archive.copy.downloadLabel', { kind: name })}
              data-testid={`archive-copy-${kind}-download`}
            >
              {t('archive.copy.download')}
            </a>
          )}
        </span>
      )
    }
    if (full && missing && !version.shot_dropped) {
      return (
        <span key={kind} className="text-xs text-warn-500" data-testid={`archive-copy-${kind}-missing`}>
          {t(`archive.copy.missing.${missing}`, { kind: name, defaultValue: t('archive.copy.missing.failed', { kind: name }) })}
        </span>
      )
    }
    return null
  }).filter(Boolean)
  if (parts.length === 0) return null
  return (
    <div className={full ? 'flex flex-wrap items-center gap-3' : 'inline-flex flex-wrap items-center gap-2'} data-testid={full ? 'archive-copies' : 'archive-row-copies'}>
      {parts}
    </div>
  )
}

/** The mark of a version from the account's own browser (MARK-32 AC-5). */
export function FromBrowser() {
  const { t } = useTranslation()
  return (
    <span className="ml-2 inline-flex items-center rounded-full border border-accent-500/40 px-2 py-0.5 align-middle text-[11px] font-medium text-accent-400" data-testid="archive-from-browser">
      {t('archive.fromBrowser.mark')}
    </span>
  )
}

/** Where the browser took the page, when it was another address than the entry's (MARK-32 EC-5). */
function TakenOn({ entry, version }: { entry: EntryDetail; version: Version }) {
  const { t } = useTranslation()
  if (!version.final_url || version.final_url === entry.url) return null
  return (
    <p className="m-0 break-all text-xs text-mist-500" data-testid="archive-taken-on">
      {t('archive.fromBrowser.takenOn', { url: version.final_url })}
    </p>
  )
}

function Newest({ entry, version }: { entry: EntryDetail; version: Version }) {
  const { t, i18n } = useTranslation()
  const when = formatMoment(version.created_at, i18n.language)
  return (
    <section className="nn-card flex flex-col gap-2.5 p-3.5" data-testid="archive-newest">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="m-0 text-sm font-semibold text-mist-100">
          {t('archive.newest', { when })}
          {version.reason === 'browser' && <FromBrowser />}
        </h2>
        {version.shot && <span className="text-xs text-mist-500">{version.reason === 'browser' ? t('archive.fromBrowser.visible') : t('archive.shot')}</span>}
      </div>
      {version.reason === 'browser' && <TakenOn entry={entry} version={version} />}
      {version.kind === 'page' && <Copies entry={entry} version={version} full />}
      {version.kind !== 'page' ? (
        <div className="flex flex-col gap-2" data-testid="archive-file">
          <p className="m-0 text-[13px] text-mist-400">
            {version.upload_name ? t('archive.file.uploaded', { name: version.upload_name }) : t(version.kind === 'pdf' ? 'archive.file.pdf' : 'archive.file.image')}
          </p>
          {version.kind === 'image' && version.file && version.file_type !== 'image/svg+xml' && (
            <img src={fileUrl(entry.id, version)} alt={t('archive.shotAlt', { when })} className="max-h-[420px] w-full rounded-[8px] border border-ink-700 object-contain" />
          )}
          {version.file && (
            <span className="inline-flex flex-wrap items-center gap-3">
              <a href={fileUrl(entry.id, version)} target="_blank" rel="noopener noreferrer" className="nn-btn nn-btn-quiet" data-testid="archive-file-open">
                {t(version.kind === 'pdf' ? 'archive.file.openPdf' : 'archive.file.openImage')}
              </a>
              <a href={`${fileUrl(entry.id, version)}?download=1`} download className="text-xs text-accent-400 hover:underline" data-testid="archive-file-download">
                {t('archive.copy.download')}
              </a>
            </span>
          )}
        </div>
      ) : version.shot ? (
        <div className="max-h-[560px] overflow-auto rounded-[8px] border border-ink-700 bg-white" data-testid="archive-shot-box">
          <div className="relative">
            <img src={shotUrl(entry.id, version)} alt={t('archive.shotAlt', { when })} className="block w-full" data-testid="archive-shot" />
            {ARCHIVE_SLOTS.shotOverlay?.(entry, version)}
          </div>
        </div>
      ) : (
        <p className="m-0 text-[13px] text-mist-500" data-testid="archive-no-shot">
          {t(version.shot_dropped ? 'archive.noShot.dropped' : `archive.noShot.${version.shot_missing || 'browser_missing'}`, {
            defaultValue: t('archive.noShot.browser_missing'),
          })}
        </p>
      )}
      {version.shot && version.shot_cut && (
        <p className="m-0 text-[13px] text-warn-500" data-testid="archive-shot-cut">
          {t('archive.shotCut', { most: SHOT_MOST.toLocaleString(i18n.language) })}
        </p>
      )}
    </section>
  )
}

/** The big column of an entry's page: what the fetch does, the newest version, the versions (AC-1, AC-7, AC-8). */
export function ArchiveMain({ entry }: { entry: EntryDetail }) {
  const { t, i18n } = useTranslation()
  const beat = useEntriesBeat()
  const [found, setFound] = useState<Versions | null>(null)
  const [all, setAll] = useState(false)
  const [asked, setAsked] = useState(false)
  const [problem, setProblem] = useState('')
  const editable = entry.level === 'owner' || entry.level === 'edit'
  const local = entry.archive_state === 'local' || entry.fetch_state === 'local'
  const waiting = !local && (entry.running || entry.archive_state === 'pending' || asked)

  useEffect(() => {
    let live = true
    archiveApi
      .versions(entry.id, all ? undefined : SHOWN)
      .then((answer) => {
        if (live) setFound(answer)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [entry.id, entry.versions, entry.archive_state, entry.running, all, beat])

  // While a fetch is due or runs, the page looks again now and then (the server has no push for it).
  useEffect(() => {
    if (!waiting) return
    const timer = window.setTimeout(() => {
      if (!entry.running && entry.archive_state !== 'pending') setAsked(false)
      entriesChanged()
    }, POLL_MS)
    return () => window.clearTimeout(timer)
  }, [waiting, entry.running, entry.archive_state, beat])

  if (local) return null
  const versions = found?.versions ?? []
  const newest = versions[0]
  const now = async () => {
    setProblem('')
    setAsked(true)
    try {
      await archiveApi.now(entry.id)
      entriesChanged()
    } catch (error) {
      setAsked(false)
      setProblem(error instanceof ApiError && error.status > 0 ? problemText(error) : t('errors.network'))
    }
  }
  return (
    <>
      <ArchiveStatus entry={entry} />
      {newest && <Newest entry={entry} version={newest} />}
      <section id="archive" className="nn-card flex scroll-mt-4 flex-col gap-2 p-3.5" data-testid="archive-versions">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="m-0 text-sm font-semibold text-mist-100">{t('archive.versions')}</h2>
          {editable && !!entry.url && (
            // Without an address there is nothing to fetch (MARK-27 AC-7).
            <button type="button" className="nn-btn nn-btn-quiet" disabled={asked || entry.running} onClick={() => void now()} data-testid="archive-now">
              {asked ? t('archive.nowAsked') : t('archive.now')}
            </button>
          )}
        </div>
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500">
            {problem}
          </p>
        )}
        {found && versions.length === 0 && (
          <p className="m-0 text-[13px] text-mist-500" data-testid="archive-none">
            {entry.archive_state === 'pending' ? t('archive.pending') : t('archive.none')}
          </p>
        )}
        <ul className="m-0 flex list-none flex-col p-0">
          {versions.map((version) => (
            <li key={version.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-ink-800 py-2 first:border-t-0" data-testid="archive-version">
              <span className="w-[8.5rem] shrink-0 text-xs text-mist-500">{formatMoment(version.created_at, i18n.language)}</span>
              <span className="min-w-0 flex-1 break-words text-[13px] text-mist-200" data-testid="archive-version-text">
                {reasonText(version, t)}
                {version.via_browser ? <span className="text-mist-500">{` · ${t('archive.viaBrowser')}`}</span> : null}
                {version.reason === 'browser' && version.shot ? <span className="text-mist-500">{` · ${t('archive.fromBrowser.visible')}`}</span> : null}
                {version.shot_cut ? <span className="text-warn-500">{` · ${t('archive.cut')}`}</span> : null}
              </span>
              {version.kind === 'page' && <Copies entry={entry} version={version} full={false} />}
              {ARCHIVE_SLOTS.versionAction?.(entry, version, versions)}
            </li>
          ))}
        </ul>
        {found && ARCHIVE_SLOTS.historyLink && ARCHIVE_SLOTS.historyLink(entry, found.total)}
        {found && !ARCHIVE_SLOTS.historyLink && found.total > SHOWN && (
          <button type="button" className="self-start text-[13px] text-accent-400 hover:underline" onClick={() => setAll(!all)} data-testid="archive-all">
            {all ? t('archive.showLess') : t('archive.showAll', { count: found.total })}
          </button>
        )}
      </section>
    </>
  )
}

/** "Fassungen aufbewahren": all, the last 50, the last 10; for an entry also "as the list" (AC-5). */
export function KeepSelect({ value, listKeep, onChange, disabled, label, testId }: {
  value: Keep | null
  listKeep?: Keep
  onChange: (value: Keep | null) => void
  disabled?: boolean
  label?: string
  testId: string
}) {
  const { t } = useTranslation()
  const options: { value: string; label: string }[] = []
  if (listKeep) options.push({ value: '', label: t('archive.keep.fromList', { what: t(`archive.keep.${listKeep}`) }) })
  for (const each of ['all', '50', '10'] as const) options.push({ value: each, label: t(`archive.keep.${each}`) })
  return (
    <label className="block text-[13px]">
      <span className="font-semibold text-mist-100">{label ?? t('archive.keep.label')}</span>
      <select
        className="nn-field mt-1.5 w-full cursor-pointer px-2"
        value={value ?? ''}
        disabled={disabled}
        onChange={(event) => onChange((event.target.value || null) as Keep | null)}
        data-testid={testId}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function serverLimit(raw: string | undefined): number | null {
  return raw && /^\d+$/.test(raw) ? Number(raw) : null
}

/** The question before a lower choice deletes versions (EC-6). */
export function AskKeep({ count, busy, onYes, onNo }: { count: number; busy: boolean; onYes: () => void; onNo: () => void }) {
  const { t } = useTranslation()
  return (
    <ConfirmDialog
      title={t('archive.keep.confirmTitle')}
      text={t('archive.keep.confirmText', { count })}
      confirm={{ label: t('archive.keep.go'), kind: 'danger', icon: 'Trash2' }}
      cancel={t('common.cancel')}
      closeLabel={t('common.close')}
      busy={busy}
      onConfirm={onYes}
      onCancel={onNo}
      testId="archive-keep-confirm"
    />
  )
}

/**
 * "Fassungen aufbewahren" of the entry in the dialog "Wächter" (drawing W-Waechter, AC-5): once per entry, not per
 * watcher, with the list's choice to follow and the server's limit; and the hint when the page needs the browser
 * (AC-2). The dialog sends the choice when it saves (`archiveApi.change`, asking first with `AskKeep`).
 */
export function KeepPart({ entry, value, onChange, disabled }: { entry: EntryDetail; value: Keep | null; onChange: (value: Keep | null) => void; disabled?: boolean }) {
  const { t } = useTranslation()
  const [server, setServer] = useState<number | null>(null)
  const [listKeep, setListKeep] = useState<Keep>('all')

  useEffect(() => {
    let live = true
    archiveApi
      .versions(entry.id, 1)
      .then((answer) => {
        if (!live) return
        setServer(serverLimit(answer.keep_server))
        setListKeep(answer.keep_list)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [entry.id])

  if (entry.archive_state === 'local' || entry.fetch_state === 'local') return null
  return (
    <div className="flex flex-col gap-2 border-t border-ink-700 pt-3" data-testid="watcher-keep">
      <KeepSelect value={value} listKeep={listKeep} disabled={disabled} onChange={onChange} testId="archive-keep" />
      <p className="m-0 text-xs text-mist-500">
        {t('archive.keep.first')}
        {server !== null ? ` ${t('archive.keep.server', { most: server })}` : ''}
      </p>
      {entry.load_mode === 'browser' && (
        <p className="m-0 text-xs text-mist-400" data-testid="archive-browser-hint">
          {t('archive.browser.hint')}
        </p>
      )}
    </div>
  )
}

/** The box "Archiv" beside the note: whether the page always opens in the browser (AC-3, MARK-18 EC-11). */
export function ArchiveSide({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const editable = entry.level === 'owner' || entry.level === 'edit'

  if (entry.archive_state === 'local' || entry.fetch_state === 'local') return null
  const send = async (body: { always_browser: boolean }) => {
    setBusy(true)
    setProblem('')
    try {
      await archiveApi.change(entry.id, body)
      entriesChanged()
    } catch (error) {
      setProblem(error instanceof ApiError && error.status > 0 ? problemText(error) : t('errors.network'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="nn-card flex flex-col gap-3 p-3.5" data-testid="archive-side">
      <h2 className="m-0 text-sm font-semibold text-mist-100">{t('archive.box')}</h2>
      <label className="flex items-start gap-2.5 text-[13px] text-mist-200">
        <Check checked={entry.always_browser ?? false} disabled={!editable || busy} onChange={(value) => void send({ always_browser: value })} data-testid="archive-always-browser" />
        <span>
          {t('archive.browser.always')}
          <span className="block text-xs text-mist-500">{t('archive.browser.alwaysHint')}</span>
        </span>
      </label>
      {entry.always_browser && entry.browser_off && (
        <p className="m-0 text-xs text-warn-500" data-testid="archive-browser-off">
          {t('archive.browser.off')}
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500">
          {problem}
        </p>
      )}
    </section>
  )
}

/** "Fassungen je Eintrag aufbewahren" of a list (AC-5, EC-6). */
export function ListKeep({ list }: { list: ListRow }) {
  const { t } = useTranslation()
  const [asking, setAsking] = useState<{ keep: Keep; count: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const send = async (keep: Keep, confirm = false) => {
    setBusy(true)
    setProblem('')
    try {
      await archiveApi.listKeep(list.id, keep, confirm)
      setAsking(null)
      refreshLists()
    } catch (error) {
      if (error instanceof ApiError && error.code === 'keep_less') setAsking({ keep, count: Number(error.values.versions ?? 0) })
      else setProblem(error instanceof ApiError && error.status > 0 ? problemText(error) : t('errors.network'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-col gap-1.5" data-testid="list-keep">
      <KeepSelect
        value={list.keep_default ?? 'all'}
        label={t('archive.keep.listLabel')}
        disabled={list.level === 'read' || busy}
        onChange={(keep) => void send(keep ?? 'all')}
        testId="list-keep-select"
      />
      <p className="m-0 text-xs text-mist-500">{t('archive.keep.first')}</p>
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500">
          {problem}
        </p>
      )}
      {asking && <AskKeep count={asking.count} busy={busy} onYes={() => void send(asking.keep, true)} onNo={() => setAsking(null)} />}
    </div>
  )
}
