/**
 * The watchers of an entry and the defaults of a list (MARK-5), as `routers/watchers.py` answers them.
 */
import { api } from '../api/client'
import type { Sentence } from '../archive/api'
import type { Level, Person, WatchSpec } from '../lists/api'

export type Part = { selector: string; name: string }
export type FoundPrice = { value: number; currency: string; unit: string; text: string }
export type WatchState = 'watching' | 'changed' | 'target' | 'no_price' | 'area_missing' | 'blocked' | 'browser_only'

/** The full form of a watcher at an entry: the spec of the lists plus area, exclusions and threshold. */
export type FullSpec = WatchSpec & { area?: Part; exclusions?: Part[]; threshold?: number }

export type Watcher = {
  id: number
  spec: FullSpec
  state: WatchState
  found_price: FoundPrice | null
  last_check_at: string | null
  last_result: Sentence | null
  last_ok: boolean
  next_check_at: string | null
  blocks: number
  blocked_status: number | null
  daily: boolean
  paused: boolean
  paused_at: string | null
  paused_by: Person | null
  last_event_at: string | null
  last_sentence: Sentence | null
}

export type Overview = {
  entry_id: number
  level: Level
  follows_default: boolean
  list: { id: number; name: string; inbox: boolean }
  list_defaults: WatchSpec[]
  allowed_every: WatchSpec['every'][]
  file_only: boolean
  watchers: Watcher[]
}

export type ListWatchers = {
  defaults: WatchSpec[]
  total: number
  following: number
  own: number
  entries: { id: number; title: string; host: string; follows_default: boolean; watchers: WatchSpec[] }[]
}

export type Box = [number, number, number, number, string, string]

export const watchersApi = {
  get: (id: number) => api<Overview>(`/api/entries/${id}/watchers`),
  add: (id: number, spec: FullSpec) => api<Overview>(`/api/entries/${id}/watchers`, { method: 'POST', body: spec }),
  change: (id: number, watcher: number, fields: Partial<Record<keyof FullSpec, unknown>>) =>
    api<Overview>(`/api/entries/${id}/watchers/${watcher}`, { method: 'PATCH', body: fields }),
  remove: (id: number, watcher: number) => api<Overview>(`/api/entries/${id}/watchers/${watcher}`, { method: 'DELETE' }),
  check: (id: number, watcher: number) => api<Overview & { asked: boolean }>(`/api/entries/${id}/watchers/${watcher}/check`, { method: 'POST' }),
  pause: (id: number, watcher: number) => api<Overview>(`/api/entries/${id}/watchers/${watcher}/pause`, { method: 'POST' }),
  resume: (id: number, watcher: number) => api<Overview>(`/api/entries/${id}/watchers/${watcher}/resume`, { method: 'POST' }),
  follow: (id: number) => api<Overview>(`/api/entries/${id}/watchers/default`, { method: 'POST' }),
  /** The one price of the newest version, or with `selector` the price in that area of it (`known` false: the version
   * does not know the area, MARK-5 AC-20). */
  pagePrice: (id: number, selector?: string) => api<{ price: FoundPrice | null; known?: boolean }>(`/api/entries/${id}/price`, selector ? { query: { selector } } : {}),
  textPrice: (text: string) => api<{ price: FoundPrice | null }>('/api/watch/price', { method: 'POST', body: { text } }),
  boxes: (id: number, version: number) => api<{ size: [number, number]; boxes: Box[] }>(`/api/entries/${id}/versions/${version}/boxes`),
  ofList: (id: number) => api<ListWatchers>(`/api/lists/${id}/watchers`),
  setDefaults: (id: number, watch_defaults: WatchSpec[], apply: boolean) =>
    api<unknown>(`/api/lists/${id}/watch-defaults`, { method: 'PUT', body: { watch_defaults, apply } }),
}
