/**
 * Talking to the account's nexmark: the address as typed made into an origin, the hello that tells nexmark and its
 * interface (MARK-13 EC-13, EC-14), and every call with the connection's key. A problem comes back as `Problem` with
 * one of a few kinds the popup can say something about.
 */

/** The interface this extension speaks, and the oldest server interface it works with. */
export const EXTENSION_API = 1
export const MIN_SERVER_API = 1
const TIMEOUT_MS = 12000
/** A page sent from the browser (MARK-32) may be 25 MB on a slow line. */
const UPLOAD_TIMEOUT_MS = 120000

export type ProblemKind =
  | 'unreachable' // no answer, a proxy without nexmark behind it (EC-1)
  | 'ended' // the connection was ended in nexmark (EC-2)
  | 'server_old' // nexmark on the server is too old for this extension (EC-14)
  | 'extension_old' // this extension is too old for the server (EC-14)
  | 'not_nexmark' // no nexmark answers at the address (EC-13)
  | 'refused' // nexmark said no, with a code

export class Problem extends Error {
  kind: ProblemKind
  code: string
  status: number
  values: Record<string, unknown>

  constructor(kind: ProblemKind, code = '', status = 0, values: Record<string, unknown> = {}) {
    super(code || kind)
    this.kind = kind
    this.code = code
    this.status = status
    this.values = values
  }
}

/** The origin for what was typed ("nexmark.example.com" means https). A path makes it no nexmark address: nexmark
 * never runs under a path (MARK-1). */
export function serverOrigin(typed: string): string {
  let text = typed.trim()
  if (!text) throw new Problem('not_nexmark', 'empty')
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) text = 'https://' + text
  let parsed: URL
  try {
    parsed = new URL(text)
  } catch {
    throw new Problem('not_nexmark')
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') throw new Problem('not_nexmark')
  if ((parsed.pathname && parsed.pathname !== '/') || parsed.search || parsed.username) throw new Problem('not_nexmark', 'path')
  return parsed.origin
}

export interface Answer<T = unknown> {
  status: number
  data: T
  etag: string | null
}

async function fetchWithin(url: string, init: RequestInit, within = TIMEOUT_MS): Promise<Response> {
  const stop = new AbortController()
  const timer = setTimeout(() => stop.abort(), within)
  try {
    return await fetch(url, { ...init, signal: stop.signal, credentials: 'omit', cache: 'no-store', redirect: 'error' })
  } catch {
    throw new Problem('unreachable')
  } finally {
    clearTimeout(timer)
  }
}

async function body(response: Response): Promise<unknown> {
  const text = await response.text().catch(() => '')
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

/** A call with the connection's key. A ``FormData`` goes as a form (the page from the browser, MARK-32), anything
 * else as JSON. */
export async function call<T = unknown>(server: string, token: string, method: string, path: string, payload?: unknown, headers: Record<string, string> = {}): Promise<Answer<T>> {
  const form = typeof FormData !== 'undefined' && payload instanceof FormData
  const response = await fetchWithin(
    server + path,
    {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        'X-Nexmark-Client': 'nexmark-extension',
        ...(payload === undefined || form ? {} : { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: payload === undefined ? undefined : form ? (payload as FormData) : JSON.stringify(payload),
    },
    form ? UPLOAD_TIMEOUT_MS : TIMEOUT_MS,
  )
  if (response.status === 304) return { status: 304, data: null as T, etag: response.headers.get('etag') }
  const data = await body(response)
  if (response.ok) return { status: response.status, data: data as T, etag: response.headers.get('etag') }
  const detail = (data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : null) as { code?: string } | null
  const code = detail && typeof detail === 'object' && typeof detail.code === 'string' ? detail.code : ''
  if (response.status === 401) throw new Problem('ended', code, 401)
  if (response.status >= 500 || response.status === 0) throw new Problem('unreachable', code, response.status)
  if (response.status === 404 && path.startsWith('/api/extension/') && !code) throw new Problem('server_old', '', 404)
  throw new Problem('refused', code, response.status, (detail as Record<string, unknown>) ?? {})
}

export interface Hello {
  app: string
  version: string
  api: number
  min_extension_api: number
}

/** Checks that nexmark answers at the origin and that both sides are new enough (EC-13, EC-14). */
export async function hello(server: string): Promise<Hello> {
  let response: Response
  try {
    response = await fetchWithin(server + '/api/extension/hello', { method: 'GET' })
  } catch {
    throw new Problem('not_nexmark', 'no_answer')
  }
  const data = (await body(response)) as Partial<Hello> | null
  if (response.ok && data && data.app === 'nexmark' && typeof data.api === 'number') {
    if (data.api < MIN_SERVER_API) throw new Problem('server_old')
    if (EXTENSION_API < (data.min_extension_api ?? 1)) throw new Problem('extension_old')
    return data as Hello
  }
  if (response.status === 404) {
    // A nexmark from before the extension: its health says so.
    const health = await fetchWithin(server + '/api/health', { method: 'GET' }).catch(() => null)
    const said = health && health.ok ? ((await body(health)) as { app?: string } | null) : null
    if (said && said.app === 'nexmark') throw new Problem('server_old')
  }
  throw new Problem('not_nexmark')
}

/** Trades the code of the connect page for the connection's key (no key needed). */
export async function redeem(server: string, code: string, verifier: string): Promise<{ token: string; account: Account; connection: Connection }> {
  const response = await fetchWithin(server + '/api/extension/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Nexmark-Client': 'nexmark-extension' },
    body: JSON.stringify({ code, code_verifier: verifier }),
  })
  const data = await body(response)
  if (!response.ok) throw new Problem(response.status >= 500 ? 'unreachable' : 'refused', 'code_invalid', response.status)
  return data as { token: string; account: Account; connection: Connection }
}

export interface Account {
  id: number
  name: string
  display_name: string
}

export interface Connection {
  id: number
  name: string
  created_at: string
  last_used_at: string | null
}

export interface ListRow {
  id: number
  name: string
  inbox: boolean
  color: string
  symbol: string
  owner: string | null
  watch_defaults: WatchSpec[]
  /** The names of the own lists above it, the top one first (MARK-22); empty on top and for shared lists. */
  path?: string[]
  /** MARK-32: others see what is sent into it (shared or with a guest link), and saving into it sends the page from
   * the browser along by itself (the account's setting). Missing on a server without MARK-32. */
  shared?: boolean
  capture?: boolean
}

export interface WatchSpec {
  kind: string
  every?: string
  price_when?: string
  target?: number
  words?: string[]
  area?: { selector: string; name: string }
}

export interface State extends Hello {
  account: Account
  connection: Connection | null
  prefs: { target: 'last' | 'ask' | number; bell: boolean }
  default_list: number | null
  lists: ListRow[]
  recent: number[]
  allowed_every: string[]
  /** MARK-32 EC-11: the server takes the page from the browser, with its limits; missing on an older server. */
  capture?: { html_most: number; shot_most: number; capture_always: boolean; capture_lists: number[] }
}

export interface Entry {
  id: number
  url: string
  title: string
  own_title: string | null
  note: string
  tags: string[]
  created_at: string
  list: { id: number; name: string; inbox: boolean; color?: string }
  also_in: { entry_id: number; list: { id: number; name: string; inbox: boolean } }[]
  changed: boolean
  follows_default: boolean
  watchers: WatchSpec[]
  level: string
}

export interface SaveAnswer {
  state: 'saved' | 'already'
  fallback: { list_id: number; name: string; inbox: boolean } | null
  entry: Entry
}

/** The answer to a page sent from the browser (MARK-32). */
export interface CaptureAnswer {
  version: { id: number; shot_bytes: number | null; html_bytes: number | null; final_url: string }
  entry: Entry
  /** Only in the demo: the small picture it keeps instead of the screenshot. */
  thumb?: string | null
}
