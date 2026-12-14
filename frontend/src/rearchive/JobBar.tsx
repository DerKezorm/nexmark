/**
 * The bar of a job over every page, for the person who started it (MARK-36 AC-7): "Archivkopien werden neu angelegt:
 * 120 von 400 · Abbrechen", refreshed every 10 seconds while a job runs; "Angehalten: Speicher voll" while the data
 * folder is full (EC-4); at the end the result with "Fehlgeschlagene erneut versuchen" and "Schließen" (AC-12), or
 * "Abgebrochen: n neu" (AC-6). On a phone one short line with "Abbrechen" (AC-13).
 */
import { Archive, CircleStop, RotateCcw, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { newKey } from '../entries/bus'
import { Button } from '../vendor/nexui'
import { REARCHIVE_CHANGED, jobsOf, rearchiveApi, rearchiveChanged, type Job } from './api'
import { failText, resultText } from './words'

/** While a job runs (AC-7: at least every 10 seconds). */
export const RUNNING_MS = 10_000
/** While none runs: a job started in another tab shows within a minute. */
export const IDLE_MS = 60_000

function JobLine({ job, onChanged }: { job: Job; onChanged: () => void }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const act = async (call: () => Promise<unknown>) => {
    setBusy(true)
    setProblem('')
    try {
      await call()
      rearchiveChanged()
      onChanged()
    } catch (failure) {
      setProblem(failText(failure, t))
    } finally {
      setBusy(false)
    }
  }
  const running = job.state === 'running'
  const share = job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0
  return (
    <div className="flex flex-col gap-1" data-testid="rearchive-job" data-id={job.id} data-state={job.state}>
      <div className="flex min-w-0 items-center gap-2">
        <Archive className="h-4 w-4 shrink-0 text-accent-500" aria-hidden />
        <p className="m-0 min-w-0 flex-1 truncate text-sm" data-testid="rearchive-job-text">
          {running && !job.paused ? (
            <>
              <span className="max-md:hidden">{resultText(job, t)}</span>
              <span className="md:hidden">{t('rearchive.bar.short', { done: job.done, total: job.total })}</span>
            </>
          ) : (
            resultText(job, t)
          )}
        </p>
        {running ? (
          <Button kind="secondary" size="sm" icon={CircleStop} busy={busy} onClick={() => void act(() => rearchiveApi.cancel(job.id))} testId="rearchive-job-cancel">
            {t('rearchive.bar.cancel')}
          </Button>
        ) : (
          <>
            {job.failed > 0 && (
              <Button kind="secondary" size="sm" icon={RotateCcw} busy={busy} onClick={() => void act(() => rearchiveApi.retry(job.id, newKey()))} testId="rearchive-job-retry">
                <span className="max-md:hidden">{t('rearchive.bar.retry')}</span>
                <span className="md:hidden">{t('rearchive.bar.retryShort')}</span>
              </Button>
            )}
            <Button kind="secondary" size="sm" icon={X} busy={busy} onClick={() => void act(() => rearchiveApi.close(job.id))} testId="rearchive-job-close">
              {t('rearchive.bar.close')}
            </Button>
          </>
        )}
      </div>
      {running && (
        <div role="progressbar" aria-label={t('rearchive.bar.label')} aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done} className="h-1 overflow-hidden rounded-full bg-ink-700">
          <div className="h-full bg-accent-500" style={{ width: `${share}%` }} />
        </div>
      )}
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500" data-testid="rearchive-job-problem">
          {problem}
        </p>
      )}
    </div>
  )
}

export function JobBar() {
  const { t } = useTranslation()
  const [jobs, setJobs] = useState<Job[]>([])

  const load = useCallback(() => {
    rearchiveApi
      .mine()
      .then((found) => setJobs(jobsOf(found)))
      .catch(() => undefined)
  }, [])

  const running = jobs.some((job) => job.state === 'running')
  useEffect(() => {
    load()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load()
    }, running ? RUNNING_MS : IDLE_MS)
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
  }, [load, running])

  if (jobs.length === 0) return null
  return (
    <section aria-label={t('rearchive.bar.label')} className="flex flex-col gap-2 border-b border-ink-700 bg-ink-900 px-4 py-2" data-testid="rearchive-bar">
      {jobs.map((job) => (
        <JobLine key={job.id} job={job} onChanged={load} />
      ))}
    </section>
  )
}
