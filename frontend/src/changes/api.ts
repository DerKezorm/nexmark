/**
 * Seeing what changed (MARK-7), as `routers/changes.py` answers it: "Letzte Änderungen", seen, the history of an
 * entry, the comparison of two versions and the browser's time zone.
 */
import { api } from '../api/client'
import type { Sentence, Version } from '../archive/api'
import type { Level, Person } from '../lists/api'

export type Topic = 'price' | 'word' | 'any' | 'dead'
export type EventKind = 'change' | 'target' | 'area_missing' | 'dead' | 'back' | 'area_set'

export type ListBrief = { id: number; name: string; inbox: boolean; color: string }

export type ChangeItem = {
  id: number
  entry_id: number
  title: string
  url: string
  host: string
  list: ListBrief
  /** The list's owner when it is somebody else's. */
  owner: Person | null
  kind: EventKind
  topic: Topic
  sentence: Sentence | null
  watcher_id: number | null
  watch_kind: string
  created_at: string
  /** The day in the person's time zone (YYYY-MM-DD). */
  day: string
  new: boolean
  archived_at: string | null
  version_before: number | null
  version_after: number | null
}

export type Recent = {
  items: ChangeItem[]
  next: string | null
  new_total: number
  today: string
  zone: string
  others: { list: { id: number; name: string; inbox: boolean }; names: string[] } | null
}

export type HistoryEvent = {
  id: number
  kind: EventKind
  topic: Topic | ''
  sentence: Sentence | null
  watcher_id: number | null
  created_at: string
  new: boolean
  version_before: number | null
  version_after: number | null
}

export type HistoryVersion = Version & { item: 'version'; events: HistoryEvent[]; new: boolean }
export type HistoryLoose = HistoryEvent & { item: 'event' }
export type HistoryItem = HistoryVersion | HistoryLoose

export type Area = { selector: string; name: string }
export type HistoryWatcher = { id: number; kind: string; price_when: string | null; every: string; area: Area | null }

export type History = {
  entry: { id: number; title: string; url: string; host: string; level: Level; dead: boolean; list: ListBrief }
  items: HistoryItem[]
  total: number
  first_version: number | null
  next: string | null
  watchers: HistoryWatcher[]
  area_changes: { at: string; watcher_id: number | null; area: string; selector: string }[]
  keep: 'all' | '50' | '10' | null
  keep_list: 'all' | '50' | '10'
}

export type DiffRow = { t: 'same' | 'del' | 'add'; x: string } | { t: 'skip'; lines: string[] }

export type Brief = {
  id: number
  created_at: string
  kind: 'page' | 'pdf' | 'image'
  shot: boolean
  shot_cut: boolean
  shot_width: number
  shot_height: number
  file: boolean
  file_type: string
  text_dropped: boolean
  sentence: Sentence | null
  reason: string
}

export type Comparison = {
  before: Brief
  after: Brief
  scope: 'area' | 'page'
  area: Area | null
  file: boolean
  dropped: boolean
  split: { set_at: string | null; area: string; from: string; before: string[]; after: string[] } | null
  area_fallback: boolean
  rows: DiffRow[]
  changed: number
  lines: number
  same: boolean
}

export type RecentQuery = { topic?: Topic | ''; list_id?: number; only_new?: boolean; before?: string }

export const changesApi = {
  recent: (query: RecentQuery = {}) =>
    api<Recent>('/api/changes', { query: { topic: query.topic || undefined, list_id: query.list_id, only_new: query.only_new || undefined, before: query.before } }),
  seen: (body: { list_id?: number; events?: number[] }) => api<void>('/api/changes/seen', { method: 'POST', body }),
  history: (id: number, query: { before?: string; event?: number } = {}) => api<History>(`/api/entries/${id}/history`, { query }),
  compare: (id: number, query: { a: number; b: number; scope: 'area' | 'page'; area?: string }) => api<Comparison>(`/api/entries/${id}/compare`, { query }),
  zone: (zone: string) => api<void>('/api/me/zone', { method: 'PUT', body: { zone } }),
}
