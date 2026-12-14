/**
 * Server › "Prüfen und Aufbewahren" (MARK-36, the operator only): the card "Archiv verwalten" with "Alle Einträge neu
 * archivieren …" (AC-3) and the running jobs with progress, starter, scope and "Abbrechen"; the card "Warteschlange"
 * with "Läuft", "Wartend" and "Fehlgeschlagen" (the first 100 rows each, then "Mehr"), refreshed every 5 seconds while
 * it is open (AC-9), "Erneut versuchen" and "Alle erneut versuchen" (AC-10), and the number of checks beside them.
 * Entries of other accounts show their website only (EC-2).
 */
import { Archive, CircleStop, ListOrdered, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { errorReason } from '../archive/slots'
import { newKey } from '../entries/bus'
import { Button, Card, formatMoment } from '../vendor/nexui'
import { REARCHIVE_CHANGED, jobsOf, openRearchive, rearchiveApi, rearchiveChanged, type Job, type Queue, type QueueRow, type SectionKey } from './api'
import { failText, scopeText } from './words'

/** The queue while its card is open (AC-9). */
export const QUEUE_MS = 5_000
/** The jobs of the card "Archiv verwalten". */
export const JOBS_MS = 10_000
const STEP = 100

/** Calls `load` now, every `every` ms while the page is visible, when one comes back to it and on `REARCHIVE_CHANGED`. */
function useBeat(load: () => void, every: number): void {
  useEffect(() => {
    load()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load()
    }, every)
    const back = () => {
      if (document.visibilityState === 'visible') load()
    }
    document.addEventListener('visibilitychange', back)
    window.addEventListener(REARCHIVE_CHANGED, load)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', back)
      window.removeEventListener(REARCHIVE_CHANGED, load)
    }
  }, [load, every])
}

export function ManageCard() {
  const { t } = useTranslation()
  const [jobs, setJobs] = useState<Job[]>([])
  const [problem, setProblem] = useState('')
  const load = useCallback(() => {
    rearchiveApi
      .jobs()
      .then((found) => setJobs(jobsOf(found)))
      .catch(() => undefined)
  }, [])
  useBeat(load, JOBS_MS)

  const cancel = async (id: number) => {
    setProblem('')
    try {
      await rearchiveApi.cancel(id)
      rearchiveChanged()
    } catch (failure) {
      setProblem(failText(failure, t))
    }
  }

  return (
    <Card id="rearchive-manage" icon={Archive} title={t('rearchive.manage.title')} subtitle={t('rearchive.manage.subtitle')} testId="rearchive-manage">
      <div className="flex flex-col gap-4">
        <div>
          <Button kind="secondary" icon={Archive} onClick={() => openRearchive({ kind: 'all' })} testId="rearchive-all">
            {t('rearchive.manage.all')}
          </Button>
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="m-0 text-sm font-semibold text-mist-100">{t('rearchive.manage.jobs')}</h3>
          {jobs.length === 0 ? (
            <p className="m-0 text-sm text-mist-500" data-testid="rearchive-jobs-none">
              {t('rearchive.manage.none')}
            </p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-3 p-0">
              {jobs.map((job) => (
                <li key={job.id} className="flex flex-col gap-1.5" data-testid="rearchive-jobs-row" data-id={job.id}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="font-medium text-mist-100">{scopeText(job, t)}</span>
                      <span className="text-mist-500">
                        {' · '}
                        {t('rearchive.manage.by', { name: job.starter?.name ?? t('rearchive.manage.formerAccount') })}
                        {' · '}
                        {job.paused ? t('rearchive.manage.paused') : t('rearchive.manage.progress', { done: job.done, total: job.total })}
                      </span>
                    </span>
                    <Button kind="secondary" size="sm" icon={CircleStop} onClick={() => void cancel(job.id)} testId="rearchive-jobs-cancel">
                      {t('rearchive.bar.cancel')}
                    </Button>
                  </div>
                  <div role="progressbar" aria-label={scopeText(job, t)} aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done} className="h-1.5 overflow-hidden rounded-full bg-ink-700">
                    <div className="h-full bg-accent-500" style={{ width: `${job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
          {problem && (
            <p role="alert" className="m-0 text-[13px] text-bad-500">
              {problem}
            </p>
          )}
        </div>
      </div>
    </Card>
  )
}

function QueueLine({ row, section, action }: { row: QueueRow; section: SectionKey; action?: ReactNode }) {
  const { t, i18n } = useTranslation()
  const when = row.at ? formatMoment(row.at, i18n.language) : ''
  let detail = ''
  if (section === 'failed') detail = t('rearchive.queue.reason', { reason: errorReason(row.reason, t) })
  else if (row.reason) detail = t('rearchive.queue.retrying', { reason: errorReason(row.reason, t), time: when })
  else if (when) detail = t('rearchive.queue.since', { time: when })
  return (
    <li className="flex items-center gap-3 py-2" data-testid={`rearchive-queue-row-${section}`} data-id={row.entry_id}>
      <div className="min-w-0 flex-1">
        <p className={'m-0 truncate text-sm ' + (row.title !== undefined ? 'text-mist-100' : 'italic text-mist-500')} data-testid="rearchive-queue-title">
          {row.title !== undefined ? row.title || row.url : t('rearchive.queue.foreign')}
        </p>
        <p className="m-0 truncate text-xs text-mist-500">
          {[row.host, t(`rearchive.queue.kind.${row.kind}`), detail].filter(Boolean).join(' · ')}
        </p>
      </div>
      {action}
    </li>
  )
}

export function QueueCard() {
  const { t } = useTranslation()
  const [queue, setQueue] = useState<Queue | null>(null)
  const [limits, setLimits] = useState<Record<SectionKey, number>>({ running: STEP, waiting: STEP, failed: STEP })
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => {
    rearchiveApi
      .queue(limits)
      .then((found) => setQueue(found && (found as Queue).running ? found : null))
      .catch(() => undefined)
  }, [limits])
  useBeat(load, QUEUE_MS)

  const act = async (call: () => Promise<unknown>) => {
    setBusy(true)
    setProblem('')
    try {
      await call()
      rearchiveChanged()
    } catch (failure) {
      setProblem(failText(failure, t))
    } finally {
      setBusy(false)
    }
  }

  const sections: SectionKey[] = ['running', 'waiting', 'failed']
  return (
    <Card id="rearchive-queue" icon={ListOrdered} title={t('rearchive.queue.title')} subtitle={t('rearchive.queue.subtitle')} testId="rearchive-queue">
      {queue && (
        <div className="flex flex-col gap-4">
          {sections.map((key) => {
            const section = queue[key]
            return (
              <section key={key} aria-label={t(`rearchive.queue.${key}`, { count: section.count })} data-testid={`rearchive-queue-${key}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="m-0 flex-1 text-sm font-semibold text-mist-100" data-testid={`rearchive-queue-head-${key}`}>
                    {t(`rearchive.queue.${key}`, { count: section.count })}
                  </h3>
                  {key === 'failed' && section.count > 0 && (
                    <Button kind="secondary" size="sm" icon={RotateCcw} busy={busy} onClick={() => void act(() => rearchiveApi.retryAll(newKey()))} testId="rearchive-queue-retry-all">
                      {t('rearchive.queue.retryAll')}
                    </Button>
                  )}
                </div>
                {section.rows.length === 0 ? (
                  <p className="m-0 mt-1 text-sm text-mist-500">{t('rearchive.queue.empty')}</p>
                ) : (
                  <ul className="m-0 flex list-none flex-col divide-y divide-ink-700 p-0">
                    {section.rows.map((row) => (
                      <QueueLine
                        key={`${key}-${row.entry_id}`}
                        row={row}
                        section={key}
                        action={
                          key === 'failed' ? (
                            <Button kind="secondary" size="sm" icon={RotateCcw} busy={busy} onClick={() => void act(() => rearchiveApi.retryEntry(row.entry_id))} testId="rearchive-queue-retry">
                              {t('rearchive.queue.retry')}
                            </Button>
                          ) : undefined
                        }
                      />
                    ))}
                  </ul>
                )}
                {section.count > section.rows.length && (
                  <button type="button" className="nn-btn nn-btn-ghost mt-1 h-8 px-2.5 text-[13px]" onClick={() => setLimits((now) => ({ ...now, [key]: now[key] + STEP }))} data-testid={`rearchive-queue-more-${key}`}>
                    {t('rearchive.queue.more')}
                  </button>
                )}
              </section>
            )
          })}
          <p className="m-0 text-xs text-mist-500" data-testid="rearchive-queue-checks">
            {t('rearchive.queue.checks', { count: queue.checks })}
          </p>
          {problem && (
            <p role="alert" className="m-0 text-[13px] text-bad-500">
              {problem}
            </p>
          )}
        </div>
      )}
    </Card>
  )
}
