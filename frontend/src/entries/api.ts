/**
 * The entries as the server gives them (`backend/app/routers/entries.py`, MARK-3): a page of a list, one entry, the
 * preview of the dialog "Link speichern", saving, changing per field, moving, copying, the trash, tag suggestions.
 */
import { api } from '../api/client'
import type { Sentence } from '../archive/api'
import type { Level, Person, WatchSpec } from '../lists/api'
import type { Talk } from '../talk/api'
import type { Watcher } from '../watchers/api'

export type ListBrief = { id: number; name: string; inbox: boolean; color: string; symbol: string }
export type FetchState = 'pending' | 'ok' | 'failed' | 'local'
/** `unvoted`: "Noch nicht bewertet", only in shared lists (MARK-11 AC-7). */
export type Filter = 'all' | 'pinned' | 'changed' | 'watched' | 'dead' | 'unvoted'
export type Sort = 'newest' | 'changed' | 'title' | 'price' | 'votes' | 'custom'
export type Direction = '' | 'asc' | 'desc'

/** The file of an entry without an address (MARK-27): its kind, its name, the version that holds it and where it
 * opens. Null for an entry with an address. */
export type EntryFile = { kind: 'pdf' | 'image' | 'html'; name: string; version: number; open: string }

export type Entry = {
  id: number
  list: ListBrief
  level: Level | null
  url: string
  host: string
  /** What the page shows: the own title, else the page's, else the address. */
  title: string
  own_title: string | null
  page_title: string
  description: string
  image_url: string
  note: string
  tags: string[]
  /** MARK-35: the entry's mark as a list's (a key of the palette, `#rrggbb`, a lucide name), '' for none; absent from
   *  older stand-ins. */
  color?: string
  symbol?: string
  fetch_state: FetchState
  added_by: Person | null
  /** Saved, changed or trashed by an AI program (MARK-17): its key's name and who allowed it after a request. */
  added_via?: Via | null
  changed_via?: Via | null
  created_at: string
  updated_at: string
  follows_default: boolean
  watchers: WatchSpec[]
  price: number | null
  price_text: string
  votes: number | null
  dead: boolean
  /** MARK-32 AC-9: "Nur aus dem Browser erreichbar". */
  browser_only?: boolean
  last_change: string
  last_change_at: string | null
  changed: boolean
  /** The archive (MARK-4); absent in answers of older servers and stand-ins. */
  archive_state?: ArchiveState
  archive_error?: string
  running?: boolean
  running_browser?: boolean
  running_since?: string | null
  preview?: string | null
  /** MARK-33: the preview's height by width, so the masonry keeps its room before it loads; absent without one. */
  preview_ratio?: number | null
  /** MARK-27: the file of an entry without an address, and whether the preview is an own picture. */
  file?: EntryFile | null
  preview_own?: boolean
  load_mode?: '' | 'simple' | 'browser'
  always_browser?: boolean
  browser_off?: boolean
  keep?: Keep | null
  versions?: number
  /** The watchers' states in the order of `watchers` and the sentence of the last change (MARK-5). */
  watch_states?: Watcher[]
  last_sentence?: Sentence | null
  /** Whether the page is still there (MARK-6). */
  alive?: Alive
  /** Votes and comments in a shared list, null in one nobody else has (MARK-11); absent from older stand-ins. */
  talk?: Talk | null
  /** Pinned by me (MARK-21); absent from older stand-ins. */
  pinned?: boolean
  /** Its link for guests holds (MARK-31 AC-7); absent from older stand-ins. */
  guest?: boolean
  /** Where the targets of a click lead (MARK-34, `click/target.ts`); absent from older stand-ins. */
  click?: ClickTargets
}

/** The newest version with text to read (MARK-26), and the best copy of the newest version with one (MARK-34 AC-5,
 *  AC-6): null where there is none. */
export type ClickTargets = {
  reader: number | null
  copy: { kind: 'html' | 'pdf' | 'file' | 'shot'; version: number; open: string } | null
}

/** Dead since when and why, back after how long, where it leads now, a refusing website, the newest version (MARK-6). */
export type Alive = {
  dead_since: string | null
  dead_reason: string
  back_at: string | null
  back_after: number | null
  back_changed: boolean | null
  redirect_to: string
  blocked: number | null
  checked_at: string | null
  archived_at: string | null
  /** MARK-32 AC-9: the server does not reach the page, a version came from the account's browser. */
  browser_only?: boolean
}

export type ArchiveState = 'pending' | 'ok' | 'failed' | 'full' | 'local'
export type Keep = 'all' | '50' | '10'

export type AlsoIn = { entry_id: number; list: ListBrief }
export type EntryDetail = Entry & { also_in: AlsoIn[]; list_watch_defaults: WatchSpec[] }
export type TrashedEntry = Entry & { deleted_at: string; until: string; deleted_by: Person | null; deleted_via?: Via | null }

/** What an AI program did through MCP: the key's name, the account that allowed it (empty without a request), when. */
/** Who added or changed an entry from outside: an MCP key (MARK-17), or a feed (MARK-30, `feed` its name). */
export type Via = { key?: string; approved_by?: string; at: string; feed?: string }

export type EntryPage = { items: Entry[]; counts: Partial<Record<Filter, number>>; next: string | null }

/** The entry a page already is in the chosen list (EC-2). */
export type Duplicate = {
  id: number
  title: string
  list_id: number
  list_name: string
  list_inbox: boolean
  added_by: Person | null
  created_at: string
}

export type Preview = {
  url: string
  host: string
  state: 'ok' | 'failed' | 'local'
  title: string
  description: string
  image_url: string
  duplicate: Duplicate | null
  /** The page's one price, if there is exactly one (MARK-5 AC-16). */
  price?: { value: number; currency: string; unit: string; text: string } | null
}

export type EntryIn = {
  url: string
  list_id: number | null
  title?: string
  note: string
  tags: string[]
  watchers?: WatchSpec[] | null
  key: string
}
export type EntryChange = Partial<{ title: string; note: string; tags: string[]; watchers: WatchSpec[] | null; color: string; symbol: string; seen: string }>

export type PageQuery = {
  list_id?: number
  filter: Filter
  sort: Sort
  direction?: Direction
  q?: string
  tag?: string
  cursor?: string
  limit?: number
}

function fileForm(file: File, fields: Record<string, string> = {}): FormData {
  const form = new FormData()
  for (const [name, value] of Object.entries(fields)) form.append(name, value)
  form.append('file', file, file.name)
  return form
}

/** The largest file and the largest own picture the server takes (MARK-27 EC-2), in bytes. */
export const FILE_MOST = 25 * 1024 * 1024
export const PREVIEW_MOST = 5 * 1024 * 1024
/** What the file chooser offers; the server decides by the content (EC-1). */
export const FILE_ACCEPT = '.pdf,.png,.jpg,.jpeg,.webp,.gif,.html,.htm,application/pdf,image/png,image/jpeg,image/webp,image/gif,text/html'
export const PICTURE_ACCEPT = '.png,.jpg,.jpeg,.webp,.gif,image/png,image/jpeg,image/webp,image/gif'

/** Where an entry opens: its file for an entry without an address, else its page. */
export function openOf(entry: Entry): string {
  return entry.file?.open ?? entry.url
}

export const entriesApi = {
  page: (query: PageQuery) => api<EntryPage>('/api/entries', { query: { ...query, direction: query.direction || undefined, q: query.q || undefined, tag: query.tag || undefined } }),
  /** `opened`: the page was opened (not refreshed): what is new there counts as seen (MARK-5, MARK-6). */
  get: (id: number, opened = false) => api<EntryDetail>(`/api/entries/${id}${opened ? '?opened=true' : ''}`),
  preview: (url: string, list_id: number | null) => api<Preview>('/api/entries/preview', { method: 'POST', body: { url, list_id } }),
  create: (body: EntryIn) => api<EntryDetail>('/api/entries', { method: 'POST', body }),
  change: (id: number, body: EntryChange) => api<EntryDetail>(`/api/entries/${id}`, { method: 'PATCH', body }),
  move: (id: number, list_id: number) => api<EntryDetail>(`/api/entries/${id}/move`, { method: 'POST', body: { list_id } }),
  copy: (id: number, list_id: number, key: string) => api<EntryDetail>(`/api/entries/${id}/copy`, { method: 'POST', body: { list_id, key } }),
  remove: (id: number) => api<void>(`/api/entries/${id}`, { method: 'DELETE' }),
  trash: () => api<TrashedEntry[]>('/api/entries/trash'),
  restore: (id: number) => api<EntryDetail>(`/api/entries/${id}/restore`, { method: 'POST' }),
  tags: (q: string) => api<string[]>('/api/tags', { query: { q } }),
  /** The entry's link was opened from nexmark: it counts as read (MARK-29 EC-9, "ist:ungelesen"). */
  read: (id: number) => api<void>(`/api/entries/${id}/read`, { method: 'POST' }),
  /** Every entry of the same view, at most 1,000 ("Alle auswählen", MARK-19 AC-3). */
  /** A file as a new entry without an address (MARK-27 AC-1). */
  upload: (file: File, fields: { list_id: number; title: string; note: string; tags: string[]; key: string }) =>
    api<EntryDetail>('/api/entries/upload', { method: 'POST', form: fileForm(file, { list_id: String(fields.list_id), title: fields.title, note: fields.note, tags: JSON.stringify(fields.tags), key: fields.key }) }),
  /** A file as the newest version of an entry (MARK-27 AC-5). */
  addVersion: (id: number, file: File) => api<EntryDetail>(`/api/entries/${id}/versions/upload`, { method: 'POST', form: fileForm(file) }),
  /** An own picture as the preview, and back to the page's picture (MARK-27 AC-6). */
  setPreview: (id: number, file: File) => api<EntryDetail>(`/api/entries/${id}/preview`, { method: 'PUT', form: fileForm(file) }),
  pagePreview: (id: number) => api<EntryDetail>(`/api/entries/${id}/preview`, { method: 'DELETE' }),
  /** The list's own order (MARK-28): `ids` right below `after` (null: on top, 'end': last). */
  place: (list_id: number, ids: number[], after: number | null | 'end') =>
    api<{ moved: number[] }>('/api/entries/order', { method: 'POST', body: { list_id, ids, after } }),
  ids: (query: Omit<PageQuery, 'cursor' | 'limit'>) =>
    api<{ ids: number[]; more: boolean }>('/api/entries/ids', { query: { ...query, direction: query.direction || undefined, q: query.q || undefined, tag: query.tag || undefined } }),
}
