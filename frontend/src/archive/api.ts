/**
 * The archive of an entry (MARK-4), as `routers/archive.py` answers it.
 */
import { api } from '../api/client'
import type { EntryDetail, Keep } from '../entries/api'
import type { ListRow } from '../lists/api'

/** ``browser``: the page from the account's own browser (MARK-32). */
export type Reason = 'first' | 'manual' | 'change' | 'copy' | 'upload' | 'browser'

/** What a watcher's sentence says (MARK-5): a key under `sentence.` and its values. */
export type Sentence = { key: string; values?: Record<string, unknown> }

export type Version = {
  id: number
  created_at: string
  reason: Reason
  kind: 'page' | 'pdf' | 'image'
  title: string
  final_url: string
  via_browser: boolean
  shot: boolean
  shot_cut: boolean
  shot_width: number
  shot_height: number
  shot_missing: string
  file: boolean
  file_type: string
  file_bytes: number
  /** MARK-24: the page as a PDF and as one HTML file (0: none) and why one is missing (`too_large`, `failed`). */
  pdf_bytes?: number
  html_bytes?: number
  pdf_missing?: string
  html_missing?: string
  text_length: number
  text_dropped: boolean
  shot_dropped: boolean
  watcher_id: number | null
  sentence: Sentence | null
  /** MARK-27: the name of an uploaded file ("" for a fetched version). */
  upload_name?: string
}

export type Versions = { versions: Version[]; total: number; keep: Keep | null; keep_list: Keep; keep_server: string }

/** The greatest height of a screenshot in pixels (EC-3; `models_archive.SHOT_MOST`). */
export const SHOT_MOST = 16000

export const shotUrl = (entryId: number, version: Version) => `/api/entries/${entryId}/versions/${version.id}/shot`
export const fileUrl = (entryId: number, version: Version) => `/api/entries/${entryId}/versions/${version.id}/file`
/** MARK-24 AC-3: the PDF or HTML copy, to open in a new tab or (`download`) to save under title and date. */
export const copyUrl = (entryId: number, version: Version, kind: 'pdf' | 'html', download = false) =>
  `/api/entries/${entryId}/versions/${version.id}/${kind}${download ? '?download=1' : ''}`

export const archiveApi = {
  versions: (id: number, limit?: number) => api<Versions>(`/api/entries/${id}/versions`, { query: { limit } }),
  now: (id: number) => api<EntryDetail>(`/api/entries/${id}/archive`, { method: 'POST' }),
  change: (id: number, body: { keep?: Keep | null; always_browser?: boolean; confirm?: boolean }) =>
    api<EntryDetail>(`/api/entries/${id}/archive`, { method: 'PATCH', body }),
  listKeep: (id: number, keep_default: Keep, confirm = false) =>
    api<ListRow>(`/api/lists/${id}/keep`, { method: 'PUT', body: { keep_default, confirm } }),
}
