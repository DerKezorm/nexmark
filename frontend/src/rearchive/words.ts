/** The words of a job: its state for the bar (MARK-36 AC-6, AC-7, EC-4) and its scope for the operator's card. */
import { ApiError } from '../api/client'
import { problemText } from '../lib/errors'
import type { Job } from './api'

type T = (key: string, values?: Record<string, unknown>) => string

export function resultText(job: Job, t: T): string {
  if (job.state === 'running') {
    return job.paused ? t('rearchive.bar.paused', { done: job.done, total: job.total }) : t('rearchive.bar.running', { done: job.done, total: job.total })
  }
  if (job.state === 'ended') return t(`rearchive.bar.${job.end_reason || 'cancelled'}`, { made: job.made })
  const skipped = job.skipped ? t('rearchive.bar.skippedPart', { count: job.skipped }) : ''
  return t('rearchive.bar.done', { made: job.made, failed: job.failed }) + skipped
}

export function scopeText(job: Job, t: T): string {
  if (job.scope === 'list') {
    const base = job.list ? t('rearchive.manage.scope.list', { name: job.list.name || t('lists.inbox') }) : t('rearchive.manage.scope.listHidden')
    return job.sublists ? `${base} ${t('rearchive.manage.scope.sublists')}` : base
  }
  return t(`rearchive.manage.scope.${job.scope}`)
}

/** The server's refusal in words; without an answer, ``offline`` (default: the server cannot be reached). */
export function failText(failure: unknown, t: T, offline = 'errors.network'): string {
  return failure instanceof ApiError ? problemText(failure) : t(offline)
}
