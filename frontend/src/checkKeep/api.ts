/**
 * Server › "Prüfen und Aufbewahren" as the server gives it (`backend/app/routers/check_keep.py`, MARK-18): the values
 * for all accounts, the numbers above them and the room on the disk.
 */
import { api } from '../api/client'

export type Every = '15m' | '30m' | '1h'
export type KeepVersions = 'all' | '100' | '50' | '20'
export type KeepAge = 'always' | '1y' | '90d' | '30d'
export type BrowserState = 'running' | 'stopped' | 'off' | 'none'

export type Values = {
  shortest_interval: Every
  dead_after: number
  page_browser: boolean
  /** MARK-24 AC-5: each version from the page browser also as a PDF and as one HTML file. */
  page_pdf: boolean
  page_html: boolean
  fetch_parallel: number
  site_gap: number
  home_network: boolean
  keep_versions: KeepVersions
  keep_text: KeepAge
  keep_shots: KeepAge
  keep_dead: boolean
}

export type Metrics = {
  watchers: number
  accounts: number
  checks_today: number
  errors_today: number
  next_check: string | null
  browser: BrowserState
}

export type Space = { used: number; archives: number; screenshots: number; database: number; free: number; full: boolean }

export type CheckKeepView = { values: Values; metrics: Metrics; space: Space; full_since: string }

export const EVERY: Every[] = ['15m', '30m', '1h']
export const KEEP_VERSIONS: KeepVersions[] = ['all', '100', '50', '20']
export const KEEP_AGE: KeepAge[] = ['always', '1y', '90d', '30d']
/** The bounds of the numbers, as the server checks them (EC-5). */
export const BOUNDS = { fetch_parallel: [1, 16], site_gap: [1, 3600], dead_after: [1, 20] } as const
export type NumberKey = keyof typeof BOUNDS

const PATH = '/api/server/check-keep'

export const checkKeepApi = {
  read: () => api<CheckKeepView>(PATH),
  save: (values: Values, confirm = false) => api<CheckKeepView>(PATH, { method: 'PUT', body: { values, confirm } }),
}
