/**
 * The search as the server gives it (`backend/app/routers/search.py`, MARK-9): a page of entries with their first
 * place, every place of one entry, the places in one version.
 */
import { api } from '../api/client'
import type { Entry } from '../entries/api'
import type { Person } from '../lists/api'

export type FoundIn = 'all' | 'text' | 'title' | 'comment'
export type SearchState = 'any' | 'changed' | 'dead' | 'unwatched'
export const FOUND_IN: readonly FoundIn[] = ['all', 'text', 'title', 'comment']
export const STATES: readonly SearchState[] = ['any', 'changed', 'dead', 'unwatched']

/** Where the word stands, with the text around it (plain text, EC-5). */
export type Place = {
  place: 'title' | 'url' | 'tag' | 'note' | 'comment' | 'text' | 'highlight'
  before?: string
  match?: string
  after?: string
  /** The writer of a note or comment; null: an account that is gone. */
  person?: Person | null
  tag?: string
  /** A comment's or version's moment; `at_local` in the account's zone ("2026-12-03T23:30"). */
  at?: string
  at_local?: string
  version_id?: number
  dead?: boolean
  ref?: unknown
}

export type Hit = { entry: Entry; hit: Place | null; total_hits: number }

export type SearchPage = {
  query: string
  tag: string
  searched: boolean
  total: number
  lists: number
  items: Hit[]
  next: string | null
  building: boolean
  today: string
  yesterday: string
}

export type SearchQuery = {
  q?: string
  tag?: string
  list_id?: number
  found_in?: FoundIn
  state?: SearchState
  cursor?: string
}

export type VersionPlaces = {
  version_id: number
  at: string
  at_local: string
  today: string
  yesterday: string
  text_dropped: boolean
  places: { before: string; match: string; after: string }[]
  total: number
  /** More places than the server counts (``total`` is its limit). */
  more?: boolean
  dead: boolean
  shot: boolean
}

export const searchApi = {
  find: (query: SearchQuery) =>
    api<SearchPage>('/api/search', {
      query: {
        q: query.q || undefined,
        tag: query.tag || undefined,
        list_id: query.list_id,
        found_in: query.found_in && query.found_in !== 'all' ? query.found_in : undefined,
        state: query.state && query.state !== 'any' ? query.state : undefined,
        cursor: query.cursor,
      },
    }),
  /** Every hit of the same search, at most 1,000 ("Alle auswählen", MARK-19 AC-3). */
  ids: (query: SearchQuery) =>
    api<{ ids: number[]; more: boolean }>('/api/search/ids', {
      query: {
        q: query.q || undefined,
        tag: query.tag || undefined,
        list_id: query.list_id,
        found_in: query.found_in && query.found_in !== 'all' ? query.found_in : undefined,
        state: query.state && query.state !== 'any' ? query.state : undefined,
      },
    }),
  places: (entryId: number, q: string, foundIn: FoundIn = 'all') =>
    api<{ places: Place[]; total: number }>('/api/search/places', {
      query: {
        entry_id: entryId,
        q,
        found_in: foundIn !== 'all' ? foundIn : undefined,
      },
    }),
  /** The websites of the entries I see, for `site:` (MARK-29 AC-7). */
  sites: (q: string) => api<string[]>('/api/search/sites', { query: { q } }),
  version: (entryId: number, versionId: number, q: string) =>
    api<VersionPlaces>('/api/search/version', {
      query: { entry_id: entryId, version_id: versionId, q },
    }),
}
