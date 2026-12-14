/**
 * The door of the bookmarklet and the phone's share menu (`backend/app/routers/quicksave.py`, MARK-14): the lists to
 * save into with "Zuletzt benutzt", and saving one link.
 */
import { api, ApiError } from '../api/client'
import type { WatchSpec } from '../lists/api'

export type QuickList = {
  id: number
  /** Empty for the inbox: the page names it in its language. */
  name: string
  inbox: boolean
  /** The names of the own lists above it (MARK-22 AC-6). */
  path?: string[]
  color: string
  symbol: string
  /** The owner's name of a list shared with the account; null for an own one. */
  owner: string | null
  watch_defaults: WatchSpec[]
}

export type Choices = { lists: QuickList[]; recent: number[] }

export type SavedEntry = {
  id: number
  title: string
  list: { id: number; name: string; inbox: boolean }
  also_in: { entry_id: number; list: { id: number; name: string; inbox: boolean } }[]
}

export type Saved = { state: 'saved' | 'already'; entry: SavedEntry }

export type QuickSaveIn = {
  url: string
  list_id: number
  page_title?: string
  note?: string
  /** null: the list's defaults; []: none. */
  watchers: WatchSpec[] | null
  key: string
}

export const quicksaveApi = {
  choices: () => api<Choices>('/api/quicksave'),
  save: (body: QuickSaveIn) => api<Saved>('/api/quicksave', { method: 'POST', body }),
}

/** No answer of the server at all: no network, no Tailscale, or a proxy that says nexmark is down (EC-9). */
export function unreachable(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true
  return error.status === 0 || error.status === 502 || error.status === 503 || error.status === 504
}
