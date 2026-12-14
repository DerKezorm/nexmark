/** The calls of "Archiv verwalten" (MARK-36, `routers/rearchive.py`). */
import { api } from '../api/client'

export type Reason = 'no_address' | 'home_network' | 'browser_only' | 'waiting' | 'gone' | 'read_only' | 'no_right'
/** The order the dialog names the entries left out in (AC-4). */
export const REASONS: readonly Reason[] = ['no_address', 'home_network', 'browser_only', 'waiting', 'read_only', 'gone', 'no_right']

export type Plan = { count: number; skipped: Partial<Record<Reason, number>>; has_sublists: boolean; bytes: number }

export type Job = {
  id: number
  scope: 'selection' | 'list' | 'all' | 'retry'
  wide: boolean
  sublists: boolean
  total: number
  state: 'running' | 'done' | 'ended'
  end_reason: '' | 'cancelled' | 'restored' | 'account'
  made: number
  failed: number
  skipped: number
  done: number
  paused: boolean
  closed: boolean
  created_at: string
  ended_at: string | null
  mine: boolean
  list: { id: number; name: string } | null
  starter?: { id: number; name: string } | null
}

export type QueueRow = {
  entry_id: number
  host: string
  kind: 'first' | 'manual' | 'job'
  at: string | null
  reason: string
  /** Only for entries the operator has himself (EC-2). */
  title?: string
  url?: string
  list_id?: number
}
export type Section = { count: number; rows: QueueRow[] }
export type SectionKey = 'running' | 'waiting' | 'failed'
export type Queue = Record<SectionKey, Section> & { checks: number }

/** What a job is made of: a list (with or without its sublists), a selection, or (the operator) everything. */
export type Scope = { kind: 'list'; listId: number; sublists?: boolean } | { kind: 'selection'; ids: number[] } | { kind: 'all' }

function bodyOf(scope: Scope): Record<string, unknown> {
  if (scope.kind === 'list') return { list_id: scope.listId, sublists: Boolean(scope.sublists) }
  if (scope.kind === 'selection') return { ids: scope.ids }
  return {}
}

export const rearchiveApi = {
  plan: (scope: Scope) =>
    scope.kind === 'all'
      ? api<Plan>('/api/rearchive/all/plan', { method: 'POST' })
      : api<Plan>('/api/rearchive/plan', { method: 'POST', body: bodyOf(scope) }),
  start: (scope: Scope, key: string) =>
    api<{ job: Job | null; plan: Plan }>(scope.kind === 'all' ? '/api/rearchive/all' : '/api/rearchive', { method: 'POST', body: { ...bodyOf(scope), key } }),
  mine: () => api<{ jobs: Job[] }>('/api/rearchive/mine'),
  cancel: (id: number) => api<Job>(`/api/rearchive/${id}/cancel`, { method: 'POST' }),
  close: (id: number) => api<{ ok: boolean }>(`/api/rearchive/${id}/close`, { method: 'POST' }),
  retry: (id: number, key: string) => api<{ job: Job | null }>(`/api/rearchive/${id}/retry`, { method: 'POST', body: { key } }),
  jobs: () => api<{ jobs: Job[] }>('/api/rearchive/jobs'),
  queue: (limits: Record<SectionKey, number>) =>
    api<Queue>(`/api/rearchive/queue?running=${limits.running}&waiting=${limits.waiting}&failed=${limits.failed}`),
  retryEntry: (entryId: number) => api<{ ok: boolean }>(`/api/rearchive/queue/${entryId}/retry`, { method: 'POST' }),
  retryAll: (key: string) => api<{ job: Job | null }>('/api/rearchive/queue/retry', { method: 'POST', body: { key } }),
}

/** Said on `window` with a `Scope`: open the dialog "Archivkopien neu anlegen". */
export const REARCHIVE_OPEN = 'nexmark:rearchive-open'
/** Said on `window` when a job started, ended or was closed: the bar and the cards read anew. */
export const REARCHIVE_CHANGED = 'nexmark:rearchive-changed'

export function openRearchive(scope: Scope): void {
  window.dispatchEvent(new CustomEvent(REARCHIVE_OPEN, { detail: scope }))
}

export function rearchiveChanged(): void {
  window.dispatchEvent(new Event(REARCHIVE_CHANGED))
}

/** The answer of the bar's call; a stand-in without one gives none. */
export function jobsOf(found: unknown): Job[] {
  const jobs = (found as { jobs?: unknown } | null)?.jobs
  return Array.isArray(jobs) ? (jobs as Job[]) : []
}
