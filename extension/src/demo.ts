/**
 * The demo: a nexmark that lives only in the browser's storage, for trying the extension without a server of one's own
 * (the stores' reviewers). It answers the calls `core` makes to nexmark (`/api/extension/…`, `/api/entries/…`,
 * `/api/lists`, `/api/watch/price`) with example lists in the browser's language, and never touches the network: no
 * `fetch`, no images, no tabs.
 *
 * Everything sits under one key of `storage.local` (``demo``), so it survives a restart of the browser and goes as a
 * whole when the demo ends.
 */
import { api } from './browser'
import { t } from './i18n'
import { savable } from './savable'
import { EXTENSION_API, Problem, type Answer, type ListRow, type WatchSpec } from './server'
import { urlKey } from './urlkey'

/** What `server` holds while the demo runs. Not an address: nothing could ever be fetched from it. */
export const DEMO_SERVER = 'nexmark-demo'
export const DEMO_TOKEN = 'demo'
/** The example feed the demo offers on a page without one (MARK-30 AC-7); nothing is ever fetched from it. */
export const DEMO_FEED = 'https://example.com/feed.xml'
const FEED_EVERY = [1, 6, 24]

export interface DemoEntry {
  id: number
  url: string
  list: number
  title: string
  own_title: string | null
  note: string
  tags: string[]
  created_at: string
  changed: boolean
  watchers: WatchSpec[]
  follows_default: boolean
}

export interface DemoData {
  since: string
  lists: ListRow[]
  entries: DemoEntry[]
  recent: number[]
  prefs: { target: 'last' | 'ask' | number; bell: boolean }
  tag: number
  next: number
  /** Keys of saves already answered, against a page sent twice from the queue. */
  keys: [string, number][]
  /** "Server nicht erreichbar spielen": every call answers as if nexmark were away. */
  down: boolean
  /** The feeds subscribed in the demo (MARK-30); missing in a demo started before. */
  feeds?: { id: number; url: string; name: string; list: number; every: number }[]
  /** The pages sent from the browser in the demo (MARK-32 AC-12): only their sizes and a small picture. */
  captures?: DemoCapture[]
}

export interface DemoCapture {
  entry: number
  key: string
  shot: number
  html: number
  thumb: string | null
  at: string
}

/** The most the demo keeps of a screenshot (AC-12). */
export const THUMB_MOST = 50 * 1024
const DEMO_LIMITS = { html_most: 15 * 1024 * 1024, shot_most: 10 * 1024 * 1024 }

const ALLOWED_EVERY = ['15m', '1h', '6h', '1d', '7d']
const INBOX = 1

function daysAgo(now: Date, days: number): string {
  return new Date(now.getTime() - days * 86400000).toISOString()
}

/** The example lists and entries, named in the browser's language. */
export function demoData(now = new Date()): DemoData {
  const lists: ListRow[] = [
    { id: INBOX, name: '', inbox: true, color: '', symbol: 'inbox', owner: null, watch_defaults: [] },
    { id: 2, name: t('demo.listTrip'), inbox: false, color: 'blue', symbol: 'plane', owner: null, watch_defaults: [{ kind: 'price', every: '6h' }] },
    { id: 3, name: t('demo.listWishes'), inbox: false, color: 'green', symbol: 'star', owner: null, watch_defaults: [] },
    { id: 4, name: t('demo.listKitchen'), inbox: false, color: 'orange', symbol: 'house', owner: t('demo.owner'), watch_defaults: [] },
  ]
  const entry = (id: number, url: string, list: number, title: string, days: number, changed = false): DemoEntry => ({
    id,
    url,
    list,
    title,
    own_title: null,
    note: '',
    tags: [],
    created_at: daysAgo(now, days),
    changed,
    watchers: [...(lists.find((row) => row.id === list)?.watch_defaults ?? [])],
    follows_default: true,
  })
  return {
    since: now.toISOString(),
    lists,
    // example.com shows the symbol "geändert", example.org "gespeichert" (the reviewers' first try).
    entries: [entry(10, 'https://example.com/', 3, 'Example Domain', 3, true), entry(11, 'https://example.org/', 2, 'Example Domain', 5), entry(12, 'https://www.wikipedia.org/', INBOX, 'Wikipedia', 1)],
    recent: [3],
    prefs: { target: 'last', bell: true },
    tag: 1,
    next: 20,
    keys: [],
    down: false,
  }
}

// --- Keeping it -------------------------------------------------------------------------------------------------------

let line: Promise<unknown> = Promise.resolve()

/** One change at a time: two calls from the popup and the background must not write over each other. */
function inLine<T>(work: () => Promise<T>): Promise<T> {
  const next = line.then(work, work)
  line = next.catch(() => undefined)
  return next
}

async function load(): Promise<DemoData | null> {
  return ((await api().storage.local.get('demo')).demo ?? null) as DemoData | null
}

async function store(data: DemoData): Promise<void> {
  await api().storage.local.set({ demo: data })
}

/** "Server nicht erreichbar spielen" (MARK-13 AC-24). */
export function setDown(down: boolean): Promise<void> {
  return inLine(async () => {
    const data = await load()
    if (!data) return
    data.down = down
    await store(data)
  })
}

// --- Answering ----------------------------------------------------------------------------------------------------------

function inboxOf(data: DemoData): number {
  return data.lists.find((row) => row.inbox)?.id ?? INBOX
}

function detail(data: DemoData, entry: DemoEntry) {
  const list = data.lists.find((row) => row.id === entry.list) ?? data.lists[0]
  return {
    id: entry.id,
    url: entry.url,
    title: entry.own_title ?? entry.title,
    own_title: entry.own_title,
    note: entry.note,
    tags: entry.tags,
    created_at: entry.created_at,
    list: { id: list.id, name: list.name, inbox: list.inbox, color: list.color },
    also_in: data.entries
      .filter((other) => other.id !== entry.id && urlKey(other.url) === urlKey(entry.url))
      .map((other) => {
        const where = data.lists.find((row) => row.id === other.list) ?? data.lists[0]
        return { entry_id: other.id, list: { id: where.id, name: where.name, inbox: where.inbox } }
      }),
    changed: entry.changed,
    follows_default: entry.follows_default,
    watchers: entry.watchers,
    level: 'owner',
  }
}

function answer<T>(data: unknown, status = 200, etag: string | null = null): Answer<T> {
  return { status, data: data as T, etag }
}

function refused(code: string, status = 400): never {
  throw new Problem('refused', code, status, { code })
}

function entryOf(data: DemoData, id: string | undefined): DemoEntry {
  const found = data.entries.find((entry) => entry.id === Number(id))
  if (!found) refused('not_found', 404)
  return found
}

function fold(text: string): string {
  return text.trim().toLocaleLowerCase()
}

/** Answers one call as nexmark would, from what the browser keeps. */
export function demoCall<T = unknown>(method: string, path: string, payload?: unknown, headers: Record<string, string> = {}): Promise<Answer<T>> {
  const capturing = method === 'POST' ? path.match(/^\/api\/extension\/entries\/(\d+)\/capture$/) : null
  // The small picture is made before the line: it takes a moment and touches nothing the demo keeps.
  const shot = capturing && typeof FormData !== 'undefined' && payload instanceof FormData ? payload.get('shot') : null
  const thumbing = shot instanceof Blob ? thumbOf(shot) : Promise.resolve(null)
  return inLine(async () => {
    const data = await load()
    if (!data) throw new Problem('ended', 'not_connected', 401)
    if (data.down) throw new Problem('unreachable')
    if (capturing) {
      const result = captureReply(data, capturing[1], payload instanceof FormData ? payload : null, await thumbing)
      await store(data)
      return result as Answer<T>
    }
    const body = (payload ?? {}) as Record<string, unknown>
    const [route, query = ''] = path.split('?')
    const result = reply(data, method, route, new URLSearchParams(query), body, headers)
    await store(data)
    return result as Answer<T>
  })
}

function reply(data: DemoData, method: string, path: string, query: URLSearchParams, body: Record<string, unknown>, headers: Record<string, string>): Answer {
  const inbox = inboxOf(data)
  if (path === '/api/extension/state' && method === 'GET') {
    const target = data.prefs.target === 'ask' ? null : data.prefs.target === 'last' ? (data.recent[0] ?? inbox) : data.prefs.target
    return answer({
      app: 'nexmark',
      version: 'demo',
      api: EXTENSION_API,
      min_extension_api: 1,
      account: { id: 1, name: 'demo', display_name: t('demo.account') },
      connection: { id: 1, name: t('demo.server'), created_at: data.since, last_used_at: null },
      prefs: data.prefs,
      default_list: target,
      // MARK-32: the kitchen list is another account's (shared); nothing is sent by itself in the demo.
      lists: data.lists.map((row) => ({ ...row, shared: row.owner !== null, capture: false })),
      recent: data.recent.length ? data.recent : [inbox],
      allowed_every: ALLOWED_EVERY,
      capture: { ...DEMO_LIMITS, capture_always: false, capture_lists: [] },
    })
  }
  if (path === '/api/extension/saved' && method === 'GET') {
    const tag = `demo-${data.tag}`
    if (headers['If-None-Match'] === `"${tag}"`) return answer(null, 304, `"${tag}"`)
    return answer({ tag, items: data.entries.map((entry) => [urlKey(entry.url), entry.id, entry.list, entry.changed ? 1 : 0]) }, 200, `"${tag}"`)
  }
  if (path === '/api/extension/save' && method === 'POST') return save(data, body)
  if (path === '/api/extension/save-tabs' && method === 'POST') return saveTabs(data, body)
  const moving = path.match(/^\/api\/extension\/entries\/(\d+)\/list$/)
  if (moving && method === 'POST') {
    const entry = entryOf(data, moving[1])
    const wanted = Number(body.list_id)
    if (!data.lists.some((row) => row.id === wanted)) refused('list_gone', 404)
    entry.list = wanted
    data.recent = [wanted, ...data.recent.filter((id) => id !== wanted)].slice(0, 10)
    data.tag++
    return answer(detail(data, entry))
  }
  if (path === '/api/extension/connection' && method === 'DELETE') return answer(null, 204)
  const one = path.match(/^\/api\/entries\/(\d+)$/)
  if (one) {
    const entry = entryOf(data, one[1])
    if (method === 'DELETE') {
      data.entries = data.entries.filter((each) => each.id !== entry.id)
      data.tag++
      return answer(null, 204)
    }
    if (method === 'PATCH') {
      if ('title' in body) entry.own_title = typeof body.title === 'string' && body.title.trim() ? body.title.trim().slice(0, 500) : null
      if (typeof body.note === 'string') entry.note = body.note.slice(0, 20000)
      if (Array.isArray(body.tags)) entry.tags = body.tags.map((tag) => String(tag).trim().slice(0, 50)).filter(Boolean).slice(0, 30)
      return answer(detail(data, entry))
    }
    if (query.get('opened') === 'true' && entry.changed) {
      entry.changed = false
      data.tag++
    }
    return answer(detail(data, entry))
  }
  const watching = path.match(/^\/api\/entries\/(\d+)\/watchers$/)
  if (watching && method === 'POST') {
    const entry = entryOf(data, watching[1])
    if (entry.watchers.length >= 10) refused('too_many_watchers')
    entry.watchers.push(body as unknown as WatchSpec)
    entry.follows_default = false
    return answer({})
  }
  if (path === '/api/watch/price' && method === 'POST') return answer({ price: priceOf(String(body.text ?? '')) })
  if (path === '/api/feeds/check' && method === 'POST') {
    const url = String(body.url ?? '')
    if (!savable(url)) refused('feed_not_feed', 422)
    return answer({ url, title: url === DEMO_FEED ? t('demo.feedTitle') : new URL(url).hostname, count: url === DEMO_FEED ? 12 : 10 })
  }
  if (path === '/api/feeds' && method === 'POST') return subscribe(data, body)
  if (path === '/api/lists' && method === 'POST') {
    const name = String(body.name ?? '').trim().slice(0, 200)
    if (!name) refused('name_missing')
    if (data.lists.some((row) => !row.inbox && fold(row.name) === fold(name))) refused('name_taken', 409)
    const made: ListRow = { id: data.next++, name, inbox: false, color: '', symbol: 'bookmark', owner: null, watch_defaults: [] }
    data.lists.push(made)
    return answer(made)
  }
  refused('not_found', 404)
}

/** A page sent from the browser in the demo (AC-12): nothing goes anywhere; the demo keeps the sizes and the small
 * picture until it ends. The same key again is the same version (EC-4). */
function captureReply(data: DemoData, id: string, form: FormData | null, thumb: string | null): Answer {
  const entry = entryOf(data, id)
  const shot = form?.get('shot')
  const html = form?.get('html')
  const key = String(form?.get('key') ?? '')
  const captures = (data.captures ??= [])
  const known = key ? captures.find((each) => each.key === key && each.entry === entry.id) : undefined
  const made: DemoCapture = known ?? {
    entry: entry.id,
    key,
    shot: shot instanceof Blob ? shot.size : 0,
    html: html instanceof Blob ? html.size : 0,
    thumb,
    at: new Date().toISOString(),
  }
  if (made.shot > DEMO_LIMITS.shot_most) refused('shot_too_big', 413)
  if (made.html > DEMO_LIMITS.html_most) refused('html_too_big', 413)
  if (!known) data.captures = [...captures, made].slice(-20)
  return answer({
    version: { id: (data.captures ?? []).indexOf(made) + 1, shot_bytes: made.shot || null, html_bytes: made.html || null, final_url: entry.url },
    entry: detail(data, entry),
    thumb: made.thumb,
  })
}

/** A picture of the screenshot no larger than ``THUMB_MOST`` (AC-12), where the browser can draw off screen; else
 * none. */
export async function thumbOf(shot: Blob): Promise<string | null> {
  const scope = globalThis as { createImageBitmap?: (blob: Blob) => Promise<ImageBitmap>; OffscreenCanvas?: new (w: number, h: number) => OffscreenCanvas }
  if (!scope.createImageBitmap || !scope.OffscreenCanvas) return null
  try {
    const picture = await scope.createImageBitmap(shot)
    for (const width of [320, 240, 160]) {
      const height = Math.max(1, Math.round((picture.height * width) / Math.max(1, picture.width)))
      const canvas = new scope.OffscreenCanvas(width, height)
      const pen = canvas.getContext('2d')
      if (!pen) return null
      pen.drawImage(picture, 0, 0, width, height)
      const small = await canvas.convertToBlob({ type: 'image/jpeg', quality: 0.6 })
      if (small.size > THUMB_MOST) continue
      const bytes = new Uint8Array(await small.arrayBuffer())
      let text = ''
      for (const byte of bytes) text += String.fromCharCode(byte)
      return `data:image/jpeg;base64,${btoa(text)}`
    }
  } catch {
    return null
  }
  return null
}

/** "Feed abonnieren" in the demo: the subscription, and for the example feed its newest three articles in the list. */
function subscribe(data: DemoData, body: Record<string, unknown>): Answer {
  const url = String(body.url ?? '')
  if (!savable(url)) refused('feed_not_feed', 422)
  const list = data.lists.find((row) => row.id === body.list_id)
  if (!list) refused('list_gone', 404)
  const every = Number(body.every)
  if (!FEED_EVERY.includes(every)) refused('invalid_input', 422)
  const feeds = (data.feeds ??= [])
  if (feeds.some((each) => urlKey(each.url) === urlKey(url))) refused('feed_exists', 409)
  const name = String(body.name ?? '').replace(/\s+/g, ' ').trim().slice(0, 200) || (url === DEMO_FEED ? t('demo.feedTitle') : new URL(url).hostname)
  const feed = { id: data.next++, url, name, list: list.id, every }
  feeds.push(feed)
  if (url === DEMO_FEED) {
    for (const n of [1, 2, 3]) {
      const address = `https://example.com/blog/${n}`
      if (data.entries.some((entry) => entry.list === list.id && urlKey(entry.url) === urlKey(address))) continue
      data.entries.push({ id: data.next++, url: address, list: list.id, title: t('demo.feedArticle', { n }), own_title: null, note: '', tags: [], created_at: new Date().toISOString(), changed: false, watchers: [...list.watch_defaults], follows_default: true })
    }
    data.tag++
  }
  return answer({ id: feed.id, url, name, every, paused: false, state: 'ok', list: { id: list.id, name: list.name, inbox: list.inbox } }, 201)
}

function save(data: DemoData, body: Record<string, unknown>): Answer {
  const url = String(body.url ?? '')
  if (!savable(url)) refused('not_web_address')
  const key = typeof body.key === 'string' ? body.key : ''
  const known = key ? data.keys.find(([each]) => each === key) : undefined
  const before = known ? data.entries.find((entry) => entry.id === known[1]) : undefined
  if (before) return answer({ state: 'already', fallback: null, entry: detail(data, before) })
  const inbox = inboxOf(data)
  const wanted = typeof body.list_id === 'number' ? body.list_id : data.prefs.target === 'last' ? (data.recent[0] ?? inbox) : typeof data.prefs.target === 'number' ? data.prefs.target : inbox
  let list = wanted
  let fallback = null
  if (!data.lists.some((row) => row.id === list)) {
    fallback = { list_id: list, name: '', inbox: false }
    list = inbox
  }
  data.recent = [list, ...data.recent.filter((id) => id !== list)].slice(0, 10)
  const found = data.entries.find((entry) => entry.list === list && urlKey(entry.url) === urlKey(url))
  if (found) return answer({ state: 'already', fallback, entry: detail(data, found) })
  const asked = Array.isArray(body.watchers) ? (body.watchers as WatchSpec[]) : null
  const made: DemoEntry = {
    id: data.next++,
    url,
    list,
    title: String(body.page_title ?? '').trim().slice(0, 500) || url,
    own_title: null,
    note: '',
    tags: [],
    created_at: new Date().toISOString(),
    changed: false,
    watchers: asked ?? [...(data.lists.find((row) => row.id === list)?.watch_defaults ?? [])],
    follows_default: !asked,
  }
  data.entries.push(made)
  data.tag++
  if (key) data.keys = [...data.keys, [key, made.id] as [string, number]].slice(-50)
  return answer({ state: 'saved', fallback, entry: detail(data, made) })
}

/** "Alle Tabs speichern" (MARK-25 AC-5): every page into the one list, as nexmark answers it. */
function saveTabs(data: DemoData, body: Record<string, unknown>): Answer {
  const list = data.lists.find((row) => row.id === body.list_id)
  if (!list) refused('list_gone', 404)
  const tabs = (Array.isArray(body.tabs) ? body.tabs : []).slice(0, 100) as { url?: unknown; title?: unknown }[]
  let saved = 0
  let already = 0
  const failed: { url: string; title: string; reason: string }[] = []
  const seen = new Set<string>()
  for (const tab of tabs) {
    const url = String(tab.url ?? '')
    const title = String(tab.title ?? '').trim().slice(0, 500)
    if (!savable(url)) {
      failed.push({ url, title, reason: 'not_web_address' })
      continue
    }
    const key = urlKey(url)
    if (seen.has(key)) continue
    seen.add(key)
    if (data.entries.some((entry) => entry.list === list.id && urlKey(entry.url) === key)) {
      already++
      continue
    }
    data.entries.push({
      id: data.next++,
      url,
      list: list.id,
      title: title || url,
      own_title: null,
      note: '',
      tags: [],
      created_at: new Date().toISOString(),
      changed: false,
      watchers: [...list.watch_defaults],
      follows_default: true,
    })
    saved++
  }
  data.recent = [list.id, ...data.recent.filter((id) => id !== list.id)].slice(0, 10)
  data.tag++
  return answer({ saved, already, failed, list: { id: list.id, name: list.name, inbox: list.inbox } })
}

// --- Prices (the server's own reading, small) ---------------------------------------------------------------------------

const CURRENCY: Record<string, string> = { '€': 'EUR', eur: 'EUR', euro: 'EUR', $: 'USD', usd: 'USD', '£': 'GBP', gbp: 'GBP', chf: 'CHF', 'fr.': 'CHF' }
const SIGN = '(€|EUR|Euro|\\$|USD|£|GBP|CHF|Fr\\.)'
const NUMBER = "(\\d{1,3}(?:[.,'\\u00a0 ]\\d{3})+(?:[.,]\\d{1,2})?|\\d+(?:[.,]\\d{1,2})?)(?:,-)?"
const PRICE = new RegExp(`${SIGN}\\s?${NUMBER}|${NUMBER}\\s?${SIGN}`, 'i')

function amount(text: string): number {
  const plain = text.replace(/[\s']/g, '')
  const decimal = plain.match(/[.,](\d{1,2})$/)
  const whole = (decimal ? plain.slice(0, -decimal[0].length) : plain).replace(/[.,]/g, '')
  return Number(whole) + (decimal ? Number(decimal[1].padEnd(2, '0')) / 100 : 0)
}

/** The first price in a text ("349,00 €", "$1,299.99"), as the area picker names its block "Preisblock". */
export function priceOf(text: string): { value: number; currency: string; text: string } | null {
  const found = text.match(PRICE)
  if (!found) return null
  const sign = (found[1] ?? found[4] ?? '').toLowerCase()
  const number = found[2] ?? found[3] ?? ''
  const value = amount(number)
  if (!Number.isFinite(value)) return null
  return { value, currency: CURRENCY[sign] ?? 'EUR', text: found[0].trim() }
}
