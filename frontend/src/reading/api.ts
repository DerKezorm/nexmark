/**
 * The reading view of a version and its highlights (MARK-26), as `routers/reading.py` answers them.
 */
import { api } from '../api/client'
import type { Person } from '../lists/api'

export type BlockKind = 'h2' | 'h3' | 'h4' | 'p' | 'li' | 'quote' | 'pre'

/** A piece of the reading text: its kind, its text and its links (`[start, end, href]` inside the text). */
export type Block = { k: BlockKind; x: string; a?: [number, number, string][] }

export type HighlightColor = 'yellow' | 'green' | 'blue' | 'pink'

export const COLORS: readonly HighlightColor[] = ['yellow', 'green', 'blue', 'pink']

/** A highlight on global places of the blocks: one place between two blocks (as the server counts them). */
export type Highlight = {
  id: number
  version_id: number
  start: number
  end: number
  quote: string
  color: HighlightColor
  note: string
  created_at: string
  updated_at: string
  /** Who set it; null: an account that is gone (EC-8). */
  by?: Person | null
  version_at?: string
}

export type ReaderView = {
  entry_id: number
  version: { id: number; created_at: string; kind: 'page' | 'pdf' | 'image' }
  title: string
  url: string
  host: string
  source: 'html' | 'text'
  blocks: Block[]
  highlights: Highlight[]
  may_mark: boolean
}

export const readingApi = {
  view: (entryId: number, versionId: number) => api<ReaderView>(`/api/entries/${entryId}/versions/${versionId}/reader`),
  add: (entryId: number, versionId: number, body: { start: number; end: number; color: HighlightColor; note?: string }) =>
    api<Highlight>(`/api/entries/${entryId}/versions/${versionId}/highlights`, { method: 'POST', body }),
  change: (id: number, body: { color?: HighlightColor; note?: string }) => api<Highlight>(`/api/highlights/${id}`, { method: 'PATCH', body }),
  remove: (id: number) => api<void>(`/api/highlights/${id}`, { method: 'DELETE' }),
  ofEntry: (entryId: number) => api<{ highlights: Highlight[] }>(`/api/entries/${entryId}/highlights`),
}

/** The reading view of a version, at a highlight when given (AC-6). */
export const readerPath = (entryId: number, versionId: number, highlightId?: number) =>
  `/entries/${entryId}/read/${versionId}${highlightId ? `?h=${highlightId}` : ''}`

/** Where each block starts in the text of all blocks, one place between two blocks. */
export function starts(blocks: Block[]): number[] {
  const out: number[] = []
  let at = 0
  for (const block of blocks) {
    out.push(at)
    at += block.x.length + 1
  }
  return out
}
