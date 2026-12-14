/**
 * What the page keeps of the lists, outside React's tree: the sidebar's listing and the lists opened, each loaded once
 * and asked again after a change, when the tab comes back, and every half minute while it is in front (so what another
 * window or another person changed shows; MARK-2 EC-9). Signing out forgets it all.
 */
import { useEffect, useSyncExternalStore } from 'react'

import { ApiError } from '../api/client'
import { onAccountChange } from '../state/account'
import { listsApi, type ListRow, type Listing } from './api'

type ListingState = { listing: Listing | null; failed: boolean }
/** `gone`: the list went to the trash while this account had it (EC-8); `missing`: it is not there for this account. */
export type ListState = { list: ListRow | null; gone: boolean; missing: boolean; failed: boolean }

let state: ListingState = { listing: null, failed: false }
const lists = new Map<number, ListState>()
const listeners = new Set<() => void>()
let loading: Promise<void> | null = null
/** Called when a list somebody shared with this account went away while it had it open (MARK-10 EC-4). */
export const LIST_LOST: ((list: ListRow) => void)[] = []
const listLoading = new Map<number, Promise<void>>()

function changed(): void {
  for (const listener of [...listeners]) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function refreshLists(): Promise<void> {
  if (loading) return loading
  loading = listsApi
    .listing()
    .then((listing) => {
      state = { listing, failed: false }
      // What the listing knows is the newest word on every list open.
      for (const row of [...listing.own, ...listing.shared]) {
        if (lists.has(row.id)) lists.set(row.id, { list: row, gone: false, missing: false, failed: false })
      }
    })
    .catch(() => {
      state = { ...state, failed: state.listing === null }
    })
    .finally(() => {
      loading = null
      changed()
    })
  return loading
}

export function refreshList(id: number): Promise<void> {
  const running = listLoading.get(id)
  if (running) return running
  const load = listsApi
    .get(id)
    .then((list) => {
      lists.set(id, { list, gone: false, missing: false, failed: false })
    })
    .catch((error) => {
      const before = lists.get(id)
      if (error instanceof ApiError && error.code === 'list_gone') lists.set(id, { list: before?.list ?? null, gone: true, missing: false, failed: false })
      else if (error instanceof ApiError && error.status === 404) {
        lists.set(id, { list: null, gone: false, missing: true, failed: false })
        const lost = before?.list
        if (lost && lost.level !== 'owner') for (const tell of LIST_LOST) tell(lost)
      }
      else lists.set(id, { list: before?.list ?? null, gone: false, missing: false, failed: !before?.list })
      if (error instanceof ApiError && error.status === 404) dropFromListing(id)
    })
    .finally(() => {
      listLoading.delete(id)
      changed()
    })
  listLoading.set(id, load)
  return load
}

/** The answer of a change, shown at once; the sidebar is asked again. */
export function keepList(list: ListRow): void {
  lists.set(list.id, { list, gone: false, missing: false, failed: false })
  if (state.listing) {
    const swap = (rows: ListRow[]) => rows.map((row) => (row.id === list.id ? list : row))
    state = { ...state, listing: { ...state.listing, own: swap(state.listing.own), shared: swap(state.listing.shared) } }
  }
  changed()
  void refreshLists()
}

/** A step in a list found it gone (`list_gone`, EC-8): the page says so instead of half a result. */
export function markGone(id: number): void {
  const before = lists.get(id)
  lists.set(id, { list: before?.list ?? null, gone: true, missing: false, failed: false })
  dropFromListing(id)
  changed()
}

/** A list just deleted: gone from the sidebar at once. */
export function forgetList(id: number): void {
  lists.delete(id)
  dropFromListing(id)
  changed()
  void refreshLists()
}

function dropFromListing(id: number): void {
  if (state.listing) {
    const keep = (rows: ListRow[]) => rows.filter((row) => row.id !== id)
    state = { ...state, listing: { ...state.listing, own: keep(state.listing.own), shared: keep(state.listing.shared) } }
  }
}

/** The new order of a section, shown at once while the server learns it (AC-7). */
export function showOrder(section: 'own' | 'shared', ids: number[]): void {
  if (!state.listing) return
  const rows = state.listing[section]
  const byId = new Map(rows.map((row) => [row.id, row]))
  const ordered = ids.map((id) => byId.get(id)).filter((row): row is ListRow => !!row)
  const rest = rows.filter((row) => !ids.includes(row.id))
  state = { ...state, listing: { ...state.listing, [section]: [...ordered, ...rest] } }
  changed()
}

const REFRESH_MS = 30_000

function useRefreshing(refresh: () => void, enabled = true): void {
  useEffect(() => {
    if (!enabled) return
    refresh()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refresh()
    }, REFRESH_MS)
    const back = () => {
      if (document.visibilityState === 'visible') refresh()
    }
    document.addEventListener('visibilitychange', back)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', back)
    }
  }, [refresh, enabled])
}

const readListing = () => state
const refreshListing = () => void refreshLists()

export function useLists(): ListingState {
  const found = useSyncExternalStore(subscribe, readListing)
  useRefreshing(refreshListing)
  return found
}

const EMPTY: ListState = { list: null, gone: false, missing: false, failed: false }
const refreshers = new Map<number, () => void>()

function refresherOf(id: number): () => void {
  let found = refreshers.get(id)
  if (!found) {
    found = () => void refreshList(id)
    refreshers.set(id, found)
  }
  return found
}

export function useList(id: number): ListState {
  const found = useSyncExternalStore(subscribe, () => lists.get(id) ?? EMPTY)
  useRefreshing(refresherOf(id), Number.isFinite(id))
  return found
}

/** Every list the account sees, own (the inbox first) then shared: for pickers of other features. */
export function allLists(): ListRow[] {
  return state.listing ? [...state.listing.own, ...state.listing.shared] : []
}

onAccountChange(() => {
  state = { listing: null, failed: false }
  lists.clear()
  changed()
})
