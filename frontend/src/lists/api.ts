/**
 * The lists as the server gives them (`backend/app/routers/lists.py`, MARK-2): the sidebar's listing, one list, making,
 * changing, ordering, the own view, the watchers' defaults, the trash.
 */
import { api } from '../api/client'

export type Level = 'owner' | 'edit' | 'read'
export type View = 'rows' | 'tiles' | 'masonry'
export type Every = '15m' | '1h' | '6h' | '1d' | '7d'
export type WatchKind = 'any' | 'price' | 'word_appears' | 'word_gone'

/** What a watcher looks for (the server's `services/watch_spec.py`). */
export type WatchSpec = {
  kind: WatchKind
  every: Every
  price_when?: 'changes' | 'falls' | 'below'
  target?: number
  words?: string[]
}

export type Person = { id: number; name: string; avatar: string | null }
export type SharedWith = Person & { level: 'edit' | 'read' }

export type ListRow = {
  id: number
  /** Empty for the inbox: the page names it in its language. */
  name: string
  inbox: boolean
  color: string
  symbol: string
  level: Level
  owner: Person | null
  default_view: View
  own_view: View | ''
  view: View
  watch_defaults: WatchSpec[]
  /** How many versions its entries keep (MARK-4); absent in stand-ins. */
  keep_default?: 'all' | '50' | '10'
  shared_with: SharedWith[]
  /** Others have the list (MARK-11: votes and comments only then); absent from older stand-ins. */
  shared?: boolean
  /** The list has a link for guests that holds (the owner's; MARK-12 AC-11). */
  guest_link?: boolean
  entries: number
  unseen: number
  created_at: string
  updated_at: string
  /** The own list it hangs below (MARK-22); null on top and for every list shared with the account. */
  parent_id?: number | null
  /** The names of the lists above it, the top one first; empty on top and for shared lists. */
  path?: string[]
}

export type Listing = {
  own: ListRow[]
  shared: ListRow[]
  all_entries: number
  trash: number
  allowed_every: Every[]
}

export type TrashedList = {
  id: number
  name: string
  color: string
  symbol: string
  deleted_at: string
  until: string
  entries: number
  /** The lists below it that went into the trash with it (MARK-22 AC-7). */
  sublists?: number
}

export type ListIn = { name: string; color: string; symbol: string; watch_defaults: WatchSpec[]; key?: string; parent_id?: number | null }
export type ListChange = Partial<{ name: string; color: string; symbol: string; default_view: View }>

export const listsApi = {
  listing: () => api<Listing>('/api/lists'),
  get: (id: number) => api<ListRow>(`/api/lists/${id}`),
  create: (body: ListIn) => api<ListRow>('/api/lists', { method: 'POST', body }),
  change: (id: number, body: ListChange) => api<ListRow>(`/api/lists/${id}`, { method: 'PATCH', body }),
  setDefaults: (id: number, watch_defaults: WatchSpec[]) =>
    api<ListRow>(`/api/lists/${id}/watch-defaults`, { method: 'PUT', body: { watch_defaults } }),
  setView: (id: number, view: View | '') => api<ListRow>(`/api/lists/${id}/view`, { method: 'PUT', body: { view } }),
  order: (section: 'own' | 'shared', ids: number[]) => api<void>('/api/lists/order', { method: 'PUT', body: { section, ids } }),
  /** Hangs an own list below another own list or on top (null), before `before` among its new siblings or last
   *  (MARK-22 AC-3, AC-4); the server refuses a loop, more than five levels and the inbox. */
  setParent: (id: number, parent: number | null, before: number | null = null) =>
    api<ListRow>(`/api/lists/${id}/parent`, { method: 'PUT', body: before === null ? { parent } : { parent, before } }),
  remove: (id: number) => api<void>(`/api/lists/${id}`, { method: 'DELETE' }),
  trash: () => api<TrashedList[]>('/api/lists/trash'),
  restore: (id: number) => api<ListRow>(`/api/lists/trash/${id}/restore`, { method: 'POST' }),
}
