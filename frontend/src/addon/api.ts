/**
 * The browser extension's side in nexmark (`backend/app/routers/extension.py`, MARK-13): the connected browsers,
 * "Tasten und Vorgaben", and allowing an extension from the connect page. Only from a signed-in browser.
 */
import { api } from '../api/client'

export type Connection = { id: number; name: string; created_at: string; last_used_at: string | null }
export type Target = 'last' | 'ask' | number
export type WritableList = {
  id: number
  name: string
  inbox: boolean
  color: string
  symbol: string
  owner: string | null
  path?: string[]
  /** MARK-32 EC-7: others see the list (shared or a guest link). */
  shared?: boolean
}
/** ``capture_always``/``capture_lists``: MARK-32 AC-3, missing on an older server. */
export type Prefs = { target: Target; bell: boolean; lists: WritableList[]; capture_always?: boolean; capture_lists?: number[] }

export const addonApi = {
  connections: () => api<{ connections: Connection[] }>('/api/extension/connections'),
  disconnect: (id: number) => api<void>(`/api/extension/connections/${id}`, { method: 'DELETE' }),
  prefs: () => api<Prefs>('/api/extension/prefs'),
  setPrefs: (values: { target?: Target; bell?: boolean; capture_always?: boolean; capture_lists?: number[] }) => api<Prefs>('/api/extension/prefs', { method: 'PUT', body: values }),
  allow: (challenge: string, name: string) => api<{ code: string }>('/api/extension/connect', { method: 'POST', body: { code_challenge: challenge, name } }),
}

/** The store of a browser, until the listings have their own addresses: the search for nexmark there. */
export const STORES = {
  chrome: { name: 'Chrome', url: 'https://chromewebstore.google.com/search/nexmark' },
  edge: { name: 'Edge', url: 'https://microsoftedge.microsoft.com/addons/search/nexmark' },
  firefox: { name: 'Firefox', url: 'https://addons.mozilla.org/firefox/search/?q=nexmark' },
} as const

export type StoreKey = keyof typeof STORES

/** The browser this page runs in, for "Erweiterung für <Browser> holen" (AC-16). */
export function browserOf(agent: string): StoreKey {
  if (/Firefox\//.test(agent)) return 'firefox'
  if (/\bEdg\//.test(agent)) return 'edge'
  return 'chrome'
}

/** Messages between nexmark's page and the extension's bridge on it (AC-20). */
export const PAGE_SOURCE = 'nexmark-page'
export const EXTENSION_SOURCE = 'nexmark-extension'

export function extensionHere(): boolean {
  return document.documentElement.dataset.nexmarkExtension === '1'
}
