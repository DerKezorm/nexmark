/** The calls of the feed subscriptions (MARK-30, `routers/feeds.py`). */
import { api } from '../api/client'

export type Every = 1 | 6 | 24
export const EVERY_HOURS: readonly Every[] = [1, 6, 24]

export type FeedError = 'no_answer' | 'not_feed' | 'home' | 'list_gone' | 'no_right' | 'too_big'

export type Feed = {
  id: number
  url: string
  name: string
  every: Every
  paused: boolean
  state: 'new' | 'ok' | 'error'
  error: FeedError | ''
  list: { id: number; name: string; inbox: boolean } | null
  checked_at: string | null
  new_last: number
  new_at: string | null
  created_at: string
}

export type Checked = { url: string; title: string; count: number }

export type FeedChange = { name?: string; list_id?: number; every?: Every; paused?: boolean }

export const feedsApi = {
  list: () => api<{ items: Feed[] }>('/api/feeds'),
  check: (url: string) => api<Checked>('/api/feeds/check', { method: 'POST', body: { url } }),
  subscribe: (body: { url: string; list_id: number; every: Every; name: string }) => api<Feed>('/api/feeds', { method: 'POST', body }),
  change: (id: number, change: FeedChange) => api<Feed>(`/api/feeds/${id}`, { method: 'PATCH', body: change }),
  drop: (id: number) => api<void>(`/api/feeds/${id}`, { method: 'DELETE' }),
  pull: (id: number) => api<Feed>(`/api/feeds/${id}/pull`, { method: 'POST' }),
}

/** Said on `window` when a feed was subscribed elsewhere (the menu of a list), so the card reads them anew. */
export const FEEDS_CHANGED = 'nexmark:feeds-changed'
/** Said on `window` with a list's number: open "Feed abonnieren …" with that list chosen. */
export const FEED_SUBSCRIBE = 'nexmark:feed-subscribe'
