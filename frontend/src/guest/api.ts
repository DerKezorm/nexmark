/**
 * The page of a list's link for guests (MARK-12): `GET /api/g/<token>`, `POST /api/g/<token>/password`.
 */
import { api } from '../api/client'

export type GuestEntry = {
  id: number
  title: string
  /** MARK-35 AC-7: the entry's mark; absent from older servers. */
  color?: string
  symbol?: string
  host: string
  url: string
  preview: string | null
  price: number | null
  price_text: string
  dead: boolean
  note: string
  /** MARK-26 AC-11: the highlights with "Notizen zeigen" (text, colour, note, no names). */
  highlights?: { text: string; color: 'yellow' | 'green' | 'blue' | 'pink'; note: string }[]
  /** MARK-27 AC-11: the kind of file of an entry without an address; guests get no file. */
  file?: 'pdf' | 'image' | 'html'
}

export type GuestList = { name: string; owner: string; count: number; changed_at: string; show_notes: boolean; color: string; symbol: string }

/** One entry behind its own link (MARK-31): no list, no owner, no other entry. */
export type GuestAlone = {
  title: string
  color?: string
  symbol?: string
  host: string
  url: string
  preview: string | null
  price: number | null
  price_text: string
  dead: boolean
  /** Only with "Notiz zeigen" (AC-3). */
  note?: string
  highlights?: GuestEntry['highlights']
}

/** The newest version with "Archivkopie zeigen" (AC-4): its date and the ways to its screenshot, copy and file. */
export type GuestArchive = {
  at: string
  kind: 'html' | 'pdf' | 'image'
  shot: string | null
  copy: string | null
  file: string | null
  read: boolean
  /** MARK-32 AC-5: the version came from the owner's browser, its screenshot shows the visible part only. */
  from_browser?: boolean
}

export type GuestEntryPage = {
  state: 'open'
  kind: 'entry'
  entry: GuestAlone
  show_notes: boolean
  show_archive: boolean
  /** With "Archivkopie zeigen": null while there is no version yet (EC-6); without the tick not there. */
  archive?: GuestArchive | null
}

/** "Lesen" for a guest (AC-4): the blocks of the newest version, never anything to mark. */
export type GuestReading = { title: string; source: 'html' | 'text'; blocks: { k: string; x: string }[]; highlights: { start: number; end: number; color: string; note: string }[] }

export type GuestPage =
  | GuestEntryPage
  | { state: 'password'; kind: 'entry'; entry: { title: string } }
  | { state: 'locked'; until: string; kind: 'entry'; entry: { title: string } }
  | { state: 'open'; kind?: undefined; list: GuestList; entries: GuestEntry[]; /** The list's own order of the entries (MARK-28 AC-9). */ order?: number[]; /** Its feeds (MARK-30 AC-8), never with a password. */ feeds?: { rss: string; atom: string } }
  | { state: 'password'; kind?: undefined; list: { name: string; owner: string } }
  | { state: 'locked'; until: string; kind?: undefined; list: { name: string; owner: string } }

const path = (token: string) => `/api/g/${encodeURIComponent(token)}`

export const guestApi = {
  page: (token: string) => api<GuestPage>(path(token)),
  read: (token: string) => api<GuestReading>(`${path(token)}/read`),
  password: (token: string, password: string) => api<{ state: 'open' }>(`${path(token)}/password`, { method: 'POST', body: { password } }),
}
