/** The server's `/api/transfer` (MARK-15 import, MARK-16 export), as `backend/app/routers/transfer.py` describes it. */
import { api } from '../api/client'

export type Source = 'bookmarks' | 'linkwarden' | 'linkwarden_server' | 'nexmark' | 'pocket' | 'wallabag' | 'omnivore'
/** Sources without folders: the rows are the states "Ungelesen" and "Archiviert" (MARK-23). */
export const STATE_SOURCES: readonly Source[] = ['pocket', 'wallabag', 'omnivore']
export type ImportState = 'reading' | 'read' | 'running' | 'done' | 'failed'
export type Reason = 'known' | 'in_list' | 'not_web' | 'invalid' | 'not_chosen'
export const REASONS: readonly Reason[] = ['known', 'in_list', 'not_web', 'invalid', 'not_chosen']
export type WatcherChoice = 'file' | 'list' | 'none' | 'any_daily'

export type Target = { list: number } | { new: string } | { skip: true }

export type Collection = {
  key: string
  name: string
  count: number
  known: number
  inbox?: boolean
  /** The key of the collection above it (MARK-22 AC-9): its new list hangs below that one's list. */
  parent?: string | null
  /** `unread` or `archive` for the rows of Pocket, Wallabag and Omnivore (MARK-23, B408): the page names them. */
  label?: 'unread' | 'archive'
}

export type ImportSummary = {
  links: number
  known: number
  tags: number
  not_web: number
  invalid: number
  collections: Collection[]
  suggest?: Record<string, Target>
  archive?: number
  archive_bytes?: number
  versions?: number
  shots?: number
  copies?: number
  /** Links with a note or description; articles with a saved text; starred ones (MARK-23). */
  notes?: number
  texts?: number
  starred?: number
}

export type ImportResult = {
  lists_new: number
  lists_used: number
  entries: number
  skipped: Record<Reason, number>
  examples: Record<Reason, { title: string; url: string }[]>
}

export type ImportJob = {
  id: number
  source: Source
  file_name: string
  state: ImportState
  error: string
  summary: ImportSummary
  plan: { watchers: WatcherChoice } | null
  total: number
  done: number
  result: ImportResult | null
  created_at: string
  finished_at: string | null
  lists: { id: number; name: string; inbox: boolean; path?: string[] }[]
}

export type ImportView = { limits: { file_mb: number; zip_mb: number }; current: ImportJob | null }

export type Plan = {
  targets: Record<string, Target>
  tags: boolean
  notes: boolean
  skip_known: boolean
  archive: boolean
  watchers: WatcherChoice
  /** MARK-23: the saved text as first version (Wallabag, Omnivore), starred articles pinned (Wallabag). */
  text?: boolean
  pins?: boolean
}

export const importApi = {
  current: () => api<ImportView>('/api/transfer/imports'),
  upload: (source: Exclude<Source, 'linkwarden_server'>, file: File) =>
    api<ImportJob>('/api/transfer/imports', { method: 'POST', query: { source, name: file.name }, raw: file }),
  server: (url: string, key: string) => api<ImportJob>('/api/transfer/imports/linkwarden', { method: 'POST', body: { url, key } }),
  start: (id: number, plan: Plan) => api<ImportJob>(`/api/transfer/imports/${id}/start`, { method: 'POST', body: plan }),
  dismiss: (id: number) => api<void>(`/api/transfer/imports/${id}`, { method: 'DELETE' }),
}

export type ExportFormat = 'html' | 'zip' | 'csv'
export const FORMATS: readonly ExportFormat[] = ['html', 'zip', 'csv']
export type ExportState = 'waiting' | 'running' | 'done' | 'failed' | 'expired'

export type ExportList = {
  id: number
  name: string
  inbox?: boolean
  /** The names of the own lists above it (MARK-22 AC-6). */
  path?: string[]
  owner?: string
  count: number
  shots: number
  copies: number
}

export type ExportJob = {
  id: number
  format: ExportFormat
  lists: string
  shared: boolean
  shots: boolean
  copies: boolean
  state: ExportState
  error: string
  size: number
  entries: number
  /** MARK-27 AC-9: entries without an address a bookmark file leaves out. */
  left_out?: number
  created_at: string
  finished_at: string | null
  expires_at: string | null
}

export type ExportView = { own: ExportList[]; shared: ExportList[]; exports: ExportJob[] }

export type ExportAsk = {
  format: ExportFormat
  lists: 'own' | number
  shared: boolean
  shots: boolean
  copies: boolean
  key: string
}

export const exportApi = {
  view: () => api<ExportView>('/api/transfer/exports'),
  ask: (body: ExportAsk) => api<ExportJob>('/api/transfer/exports', { method: 'POST', body }),
  fileUrl: (id: number) => `/api/transfer/exports/${id}/file`,
}
