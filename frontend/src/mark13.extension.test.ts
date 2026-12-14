// @vitest-environment jsdom
/**
 * MARK-13 Browser-Erweiterung, the extension itself (`extension/src`): against a stand-in for the browser's extension
 * interface (`chrome.*`/`browser.*`) and a stand-in nexmark, connecting with a code from a tab (AC-1, EC-13 to EC-15),
 * saving with a click and the popup (AC-2, AC-8 to AC-11, EC-5 to EC-7, EC-9, EC-12), the list choice (AC-3, AC-12,
 * AC-13), the menu on links (AC-4), the symbol from the addresses kept in the browser (AC-5, AC-14, EC-10), the queue
 * (EC-1, EC-2, EC-8), the area picker (AC-6, AC-20, EC-17), the browser's own pages (EC-3), the words (EC-19) and what
 * the stores get to see (AC-7, AC-18).
 */
// The popup and the picker start themselves in the browser; here the tests start them.
vi.hoisted(() => ((globalThis as { __nexmarkTest?: boolean }).__nexmarkTest = true))

import { manifestFor, messagesOf } from '../../extension/build.mjs'
import { useApi, type Api, type MenuItem, type Tab } from '../../extension/src/browser'
import * as core from '../../extension/src/core'
import { useTexts } from '../../extension/src/i18n'
import { handle, type Message } from '../../extension/src/messages'
import { start } from '../../extension/src/popup'
import { onPickerMessage, runPicker } from '../../extension/src/picker'
import { startBar } from '../../extension/src/area'
import { savable } from '../../extension/src/savable'
import { DEMO_SERVER, priceOf } from '../../extension/src/demo'
import { LIST_COLORS, listColor } from '../../extension/src/dom'
import { LIST_COLORS as PALETTE } from './lists/palette'
import { EXTENSION_API, Problem, hello, serverOrigin, type ListRow } from '../../extension/src/server'
import { selectorOf } from '../../extension/src/selector'
import { urlKey } from '../../extension/src/urlkey'
import de from './i18n/de.json'
import en from './i18n/en.json'


type Files = { readFileSync: (file: string, encoding: string) => string }
const fsName = 'node:fs'
const files = (await import(/* @vite-ignore */ fsName)) as Files
/** A file of the repository (the tests run in `frontend/`). */
const read = (path: string) => files.readFileSync(`../${path}`, 'utf-8')
const SERVER = 'https://nexmark.example.com'

function flat(tree: Record<string, unknown>, prefix = ''): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(tree)) {
    if (value && typeof value === 'object') Object.assign(out, flat(value as Record<string, unknown>, `${prefix}${key}.`))
    else out[prefix + key] = String(value)
  }
  return out
}
const GERMAN: Record<string, string> = { ...flat(de.extension), __language: 'de' }

// --- A stand-in for the browser --------------------------------------------------------------------------------------

class Area {
  data: Record<string, unknown> = {}
  async get(keys?: string | string[] | null) {
    if (keys === null || keys === undefined) return structuredClone(this.data)
    const out: Record<string, unknown> = {}
    for (const key of Array.isArray(keys) ? keys : [keys]) if (key in this.data) out[key] = structuredClone(this.data[key])
    return out
  }
  async set(items: Record<string, unknown>) {
    for (const [key, value] of Object.entries(items)) {
      if (value === undefined) delete this.data[key]
      else this.data[key] = structuredClone(value)
    }
  }
  async remove(keys: string | string[]) {
    for (const key of Array.isArray(keys) ? keys : [keys]) delete this.data[key]
  }
}

const listeners = () => ({ fns: [] as ((...args: unknown[]) => unknown)[], addListener(fn: (...args: unknown[]) => unknown) { this.fns.push(fn) } })

class FakeBrowser {
  local = new Area()
  session = new Area()
  tabs: Tab[] = [{ id: 1, url: 'https://ferienhaus.example.com/seeblick?utm_source=news', title: 'Ferienhaus Seeblick', active: true, windowId: 1 }]
  created: string[] = []
  icons = new Map<number | undefined, string>()
  badges = new Map<number | undefined, string>()
  titles = new Map<number | undefined, string>()
  menus: MenuItem[] = []
  alarms = new Set<string>()
  injected: { tabId: number; files: string[] }[] = []
  /** A page the browser keeps the extension out of: running a function there fails (MARK-30). */
  scriptFails = false
  sentToTabs: { tabId: number; message: unknown }[] = []
  registered: { id: string; matches: string[] }[] = []
  granted = { permissions: [] as string[], origins: [] as string[] }
  popupOpened = 0
  shortcut = 'Ctrl+Shift+S'
  /** "Nicht erlauben" in the browser's question for a right (MARK-25 AC-4). */
  denies = false

  api(): Api {
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const self = this
    return {
      runtime: {
        id: 'nexmark-test',
        getURL: (path: string) => `chrome-extension://nexmark-test/${path}`,
        sendMessage: (message: unknown) => handle(message as Message, {}),
        onMessage: listeners(),
        onInstalled: listeners(),
        onStartup: listeners(),
        getPlatformInfo: async () => ({ os: 'linux' }),
        getManifest: () => ({ version: '0.1.0' }),
      },
      storage: { local: this.local, session: this.session },
      tabs: {
        // The active tab, or (MARK-25) every tab of the popup's window, window 1.
        query: async (info: { active?: boolean; currentWindow?: boolean }) => self.tabs.filter((tab) => (info.active ? tab.active : (tab.windowId ?? 1) === 1)),
        get: async (tabId: number) => {
          const found = self.tabs.find((tab) => tab.id === tabId)
          if (!found) throw new Error('No tab')
          return found
        },
        create: async ({ url }: { url: string }) => {
          self.created.push(url)
          return { id: 100 + self.created.length, url }
        },
        update: async (tabId: number, info: { active?: boolean }) => {
          for (const tab of self.tabs) tab.active = info.active ? tab.id === tabId : tab.active
          return self.tabs.find((tab) => tab.id === tabId)!
        },
        remove: async () => undefined,
        sendMessage: async (tabId: number, message: unknown) => {
          self.sentToTabs.push({ tabId, message })
          return undefined
        },
        onUpdated: listeners(),
        onActivated: listeners(),
        onRemoved: listeners(),
      },
      windows: { create: async () => undefined, update: async () => undefined },
      action: {
        setIcon: async ({ tabId, path }: { tabId?: number; path: Record<string, string> }) => void self.icons.set(tabId, path['16']),
        setBadgeText: async ({ tabId, text }: { tabId?: number; text: string }) => void self.badges.set(tabId, text),
        setBadgeBackgroundColor: async () => undefined,
        setTitle: async ({ tabId, title }: { tabId?: number; title: string }) => void self.titles.set(tabId, title),
        openPopup: async () => void self.popupOpened++,
      },
      contextMenus: {
        create: (item: MenuItem) => self.menus.push(item),
        update: () => undefined,
        removeAll: async () => void (self.menus = []),
        onClicked: listeners(),
      },
      commands: { getAll: async () => [{ name: 'pick-list', shortcut: self.shortcut }, { name: 'pick-area', shortcut: 'Ctrl+Shift+B' }], onCommand: listeners() },
      alarms: {
        create: (name: string) => void self.alarms.add(name),
        clear: async (name: string) => self.alarms.delete(name),
        onAlarm: listeners(),
      },
      permissions: {
        contains: async () => true,
        request: async (perms: { permissions?: string[]; origins?: string[] }) => {
          if (self.denies) return false
          self.granted.permissions.push(...(perms.permissions ?? []))
          self.granted.origins.push(...(perms.origins ?? []))
          return true
        },
        remove: async () => true,
        onAdded: listeners(),
      },
      scripting: {
        // A function (MARK-30) runs against this document, as if it were the page's.
        executeScript: async ({ target, files, func }: { target: { tabId: number }; files?: string[]; func?: () => unknown }) => {
          if (func) {
            if (self.scriptFails) throw new Error('Cannot access contents of the page')
            return [{ frameId: 0, result: func() }]
          }
          self.injected.push({ tabId: target.tabId, files: files ?? [] })
        },
        registerContentScripts: async (scripts: { id: string; matches: string[] }[]) => void self.registered.push(...scripts.map((script) => ({ id: script.id, matches: script.matches }))),
        unregisterContentScripts: async () => void (self.registered = []),
        getRegisteredContentScripts: async () => self.registered,
      },
      i18n: { getMessage: () => '', getUILanguage: () => 'de' },
    } as unknown as Api
  }
}

// --- A stand-in nexmark ------------------------------------------------------------------------------------------

type Saved = { id: number; url: string; list: number; title: string; note: string; tags: string[]; created_at: string; changed: boolean; deleted: boolean; watchers: unknown[]; follows_default: boolean }

class FakeNexmark {
  up = true
  revoked = false
  api = 1
  minExtension = 1
  token = 'nmk_' + 'x'.repeat(12)
  lists: ListRow[] = [
    { id: 1, name: '', inbox: true, color: 'grey', symbol: 'inbox', owner: null, watch_defaults: [] },
    { id: 2, name: 'Urlaub 2027', inbox: false, color: 'blue', symbol: 'plane', owner: null, watch_defaults: [{ kind: 'price', every: '6h' }] },
    { id: 3, name: 'Wunschliste', inbox: false, color: 'green', symbol: 'star', owner: null, watch_defaults: [] },
    { id: 4, name: 'Küche neu', inbox: false, color: 'orange', symbol: 'house', owner: 'Anna', watch_defaults: [] },
  ]
  gone = new Set<number>()
  prefs: { target: 'last' | 'ask' | number; bell: boolean } = { target: 'last', bell: true }
  recent: number[] = []
  entries: Saved[] = []
  calls: { method: string; path: string; body: unknown; auth: string }[] = []
  allowedEvery = ['15m', '1h', '6h', '1d', '7d']
  tag = 0
  /** The answers of "Alle Tabs speichern" by key (MARK-25 EC-7). */
  keys = new Map<string, unknown>()
  /** MARK-30: the addresses checked and the feeds subscribed. */
  feedChecks: string[] = []
  feeds: { url: string; list_id: number; every: number; name: string }[] = []

  private nextId = 10

  detail(entry: Saved) {
    const list = this.lists.find((row) => row.id === entry.list)!
    return {
      id: entry.id,
      url: entry.url,
      title: entry.title,
      own_title: null,
      note: entry.note,
      tags: entry.tags,
      created_at: entry.created_at,
      list: { id: list.id, name: list.name, inbox: list.inbox, color: list.color },
      also_in: this.entries.filter((other) => !other.deleted && other.id !== entry.id && urlKey(other.url) === urlKey(entry.url)).map((other) => ({ entry_id: other.id, list: { id: other.list, name: this.lists.find((row) => row.id === other.list)!.name, inbox: false } })),
      follows_default: entry.follows_default,
      watchers: entry.watchers,
      level: 'owner',
      changed: entry.changed,
    }
  }

  writable() {
    return this.lists.filter((row) => !this.gone.has(row.id))
  }

  fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input))
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(String(init.body)) : null
    const auth = new Headers(init?.headers).get('Authorization') ?? ''
    this.calls.push({ method, path: url.pathname + url.search, body, auth })
    if (!this.up) throw new TypeError('Failed to fetch')
    const json = (status: number, data: unknown, headers: Record<string, string> = {}) => new Response(data === null ? null : JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json', ...headers } })
    const path = url.pathname
    if (url.origin !== SERVER) return json(404, { detail: 'Not Found' })
    if (path === '/api/extension/hello') return json(200, { app: 'nexmark', version: '0.1.0', api: this.api, min_extension_api: this.minExtension })
    if (path === '/api/extension/token') {
      if (body.code !== 'the-code') return json(400, { detail: { code: 'code_invalid' } })
      return json(200, { token: this.token, account: { id: 1, name: 'robin', display_name: 'Robin' }, connection: { id: 7, name: 'Chrome auf Linux', created_at: '2026-12-12T10:00:00Z', last_used_at: null } })
    }
    if (auth !== `Bearer ${this.token}` || this.revoked) return json(401, { detail: { code: 'connection_ended' } })
    const writable = this.writable()
    const inbox = writable.find((row) => row.inbox)!.id
    if (path === '/api/extension/state') {
      const target = this.prefs.target === 'ask' ? null : this.prefs.target === 'last' ? (this.recent[0] ?? inbox) : this.prefs.target
      return json(200, { app: 'nexmark', version: '0.1.0', api: this.api, min_extension_api: 1, account: { id: 1, name: 'robin', display_name: 'Robin' }, connection: { id: 7, name: 'Chrome auf Linux', created_at: '2026-12-12T10:00:00Z', last_used_at: null }, prefs: this.prefs, default_list: target, lists: writable, recent: this.recent.length ? this.recent : [inbox], allowed_every: this.allowedEvery })
    }
    if (path === '/api/extension/saved') {
      const tag = `"t${this.tag}"`
      if (new Headers(init?.headers).get('If-None-Match') === tag) return new Response(null, { status: 304, headers: { ETag: tag } })
      return json(200, { tag: `t${this.tag}`, items: this.entries.filter((entry) => !entry.deleted).map((entry) => [urlKey(entry.url), entry.id, entry.list, entry.changed ? 1 : 0]) }, { ETag: tag })
    }
    if (path === '/api/extension/save') {
      let list = body.list_id ?? (this.prefs.target === 'last' ? (this.recent[0] ?? inbox) : this.prefs.target === 'ask' ? inbox : this.prefs.target)
      let fallback = null
      if (!writable.some((row) => row.id === list)) {
        fallback = { list_id: list, name: this.lists.find((row) => row.id === list)?.name ?? '', inbox: false }
        list = inbox
      }
      this.recent = [list, ...this.recent.filter((id) => id !== list)]
      this.tag++
      const found = this.entries.find((entry) => !entry.deleted && entry.list === list && urlKey(entry.url) === urlKey(body.url))
      if (found) return json(200, { state: 'already', fallback, entry: this.detail(found) })
      const made: Saved = { id: this.nextId++, url: body.url, list, title: body.page_title || body.url, note: '', tags: [], created_at: '2026-12-08T09:00:00Z', changed: false, deleted: false, watchers: body.watchers ?? this.lists.find((row) => row.id === list)!.watch_defaults, follows_default: !body.watchers }
      this.entries.push(made)
      return json(200, { state: 'saved', fallback, entry: this.detail(made) })
    }
    if (path === '/api/extension/save-tabs') {
      if (this.keys.has(body.key)) return json(200, this.keys.get(body.key))
      const list = writable.find((row) => row.id === body.list_id)
      if (!list) return json(404, { detail: { code: 'list_gone' } })
      const out = { saved: 0, already: 0, failed: [] as { url: string; title: string; reason: string }[], list: { id: list.id, name: list.name, inbox: list.inbox } }
      for (const each of body.tabs as { url: string; title: string }[]) {
        if (each.url.includes('kaputt')) out.failed.push({ url: each.url, title: each.title, reason: 'not_web_address' })
        else if (this.entries.some((entry) => !entry.deleted && entry.list === list.id && urlKey(entry.url) === urlKey(each.url))) out.already++
        else {
          this.entries.push({ id: this.nextId++, url: each.url, list: list.id, title: each.title || each.url, note: '', tags: [], created_at: '2026-12-13T09:00:00Z', changed: false, deleted: false, watchers: list.watch_defaults, follows_default: true })
          out.saved++
        }
      }
      this.tag++
      this.keys.set(body.key, out)
      return json(200, out)
    }
    const moving = path.match(/^\/api\/extension\/entries\/(\d+)\/list$/)
    if (moving) {
      const entry = this.entries.find((each) => each.id === Number(moving[1]))!
      entry.list = body.list_id
      this.tag++
      return json(200, this.detail(entry))
    }
    if (path === '/api/extension/connection' && method === 'DELETE') {
      this.revoked = true
      return new Response(null, { status: 204 })
    }
    const one = path.match(/^\/api\/entries\/(\d+)$/)
    if (one) {
      const entry = this.entries.find((each) => each.id === Number(one[1]))!
      if (method === 'PATCH') Object.assign(entry, body.title !== undefined ? { title: body.title ?? entry.url } : {}, body.note !== undefined ? { note: body.note } : {}, body.tags ? { tags: body.tags } : {})
      if (method === 'DELETE') {
        entry.deleted = true
        this.tag++
        return new Response(null, { status: 204 })
      }
      if (url.searchParams.get('opened') === 'true') entry.changed = false
      return json(200, this.detail(entry))
    }
    const watching = path.match(/^\/api\/entries\/(\d+)\/watchers$/)
    if (watching) {
      this.entries.find((each) => each.id === Number(watching[1]))!.watchers.push(body)
      return json(200, {})
    }
    if (path === '/api/watch/price') return json(200, { price: /349/.test(body.text) ? { value: 349, currency: 'EUR', text: '349,00 €' } : null })
    if (path === '/api/feeds/check') {
      this.feedChecks.push(body.url)
      if (body.url.includes('kein-feed')) return json(422, { detail: { code: 'feed_not_feed' } })
      return json(200, { url: body.url, title: body.url.includes('atom') ? 'Bastelblog (Atom)' : 'Bastelblog', count: 7 })
    }
    if (path === '/api/feeds' && method === 'POST') {
      if (this.feeds.some((feed) => feed.url === body.url)) return json(409, { detail: { code: 'feed_exists' } })
      const list = writable.find((row) => row.id === body.list_id)
      if (!list) return json(404, { detail: { code: 'list_gone' } })
      this.feeds.push(body)
      return json(201, { id: this.feeds.length, url: body.url, name: body.name || 'blog.example.com', every: body.every, list: { id: list.id, name: list.name, inbox: list.inbox } })
    }
    if (path === '/api/lists' && method === 'POST') {
      const made: ListRow = { id: 50 + this.lists.length, name: body.name, inbox: false, color: 'blue', symbol: 'bookmark', owner: null, watch_defaults: [] }
      this.lists.push(made)
      return json(200, made)
    }
    return json(404, { detail: { code: 'not_found' } })
  }
}

let browser: FakeBrowser
let nexmark: FakeNexmark

async function flush(): Promise<void> {
  for (let n = 0; n < 40; n++) await new Promise((resolve) => setTimeout(resolve, 0))
}

beforeEach(() => {
  browser = new FakeBrowser()
  nexmark = new FakeNexmark()
  useApi(browser.api())
  useTexts(GERMAN)
  core.forgetMemory()
  vi.stubGlobal('fetch', vi.fn(nexmark.fetch))
  if (!(globalThis as { CSS?: { escape?: unknown } }).CSS?.escape) vi.stubGlobal('CSS', { escape: (text: string) => text.replace(/[^\w-]/g, (char) => `\\${char}`) })
  window.close = vi.fn()
  document.body.replaceChildren()
})

afterEach(async () => {
  vi.useRealTimers()
  // What a test left running ends against its own stand-ins.
  await flush()
  ;(window as { __nexmarkPicker?: { stop(): void } }).__nexmarkPicker?.stop()
  for (const host of document.querySelectorAll('nexmark-area-picker')) host.remove()
  useTexts(undefined)
  vi.unstubAllGlobals()
})

async function connected(): Promise<void> {
  await browser.local.set({ server: SERVER, token: nexmark.token, account: { id: 1, name: 'robin', display_name: 'Robin' }, connection: { id: 7, name: 'Chrome auf Linux', created_at: '2026-12-12T10:00:00Z', last_used_at: null }, lastServer: 'nexmark.example.com' })
  await core.refreshState()
  await core.syncSaved()
}

const tab = () => browser.tabs[0]
const send = (message: Message) => handle(message, {})
const view = async (message: Message) => (await send(message)) as { ok: true; value: core.View }
const visitedAddressSent = (address: string) => nexmark.calls.some((call) => call.path.includes(address) || JSON.stringify(call.body ?? '').includes(address))

// --- Addresses and pages -------------------------------------------------------------------------------------------

describe('MARK-13 addresses and pages', () => {
  it('AC-14 EC-5: the address keys in the browser are the server\'s (shared vectors)', () => {
    const vectors = JSON.parse(read('extension/test/url-keys.json')) as [string, string][]
    expect(vectors.length).toBeGreaterThan(20)
    for (const [given, expected] of vectors) expect([given, urlKey(given)]).toEqual([given, expected])
  })

  it('EC-3: the browser\'s own pages and the stores cannot be saved', () => {
    for (const url of ['chrome://newtab/', 'about:blank', 'edge://settings', 'chrome-extension://abc/popup.html', 'moz-extension://x/y', 'about:addons', 'https://chromewebstore.google.com/detail/x', 'https://addons.mozilla.org/de/firefox/', 'https://microsoftedge.microsoft.com/addons/detail/x', 'file:///home/x.html', undefined])
      expect([url, savable(url)]).toEqual([url, false])
    expect(savable('https://example.com/a')).toBe(true)
    expect(savable('http://192.168.1.1/')).toBe(true)
  })

  it('EC-13: a typed address becomes an origin; a path means no nexmark', () => {
    expect(serverOrigin('nexmark.example.com')).toBe('https://nexmark.example.com')
    expect(serverOrigin(' https://nexmark.example.com/ ')).toBe('https://nexmark.example.com')
    expect(serverOrigin('http://10.0.0.5:8720')).toBe('http://10.0.0.5:8720')
    expect(() => serverOrigin('https://example.com/nexmark')).toThrow()
    expect(() => serverOrigin('ftp://example.com')).toThrow()
    expect(() => serverOrigin('')).toThrow()
  })

  it('EC-13 EC-14: the hello tells nexmark, and which side is too old', async () => {
    expect((await hello(SERVER)).app).toBe('nexmark')
    nexmark.api = 0
    await expect(hello(SERVER)).rejects.toMatchObject({ kind: 'server_old' })
    nexmark.api = 1
    nexmark.minExtension = EXTENSION_API + 1
    await expect(hello(SERVER)).rejects.toMatchObject({ kind: 'extension_old' })
    await expect(hello('https://other.example.com')).rejects.toMatchObject({ kind: 'not_nexmark' })
    nexmark.up = false
    await expect(hello(SERVER)).rejects.toMatchObject({ kind: 'not_nexmark' })
  })

  it('AC-6: the selector of a block is the one nexmark\'s page browser makes', () => {
    document.body.innerHTML = '<main><div><p>a</p><p class="x">b</p></div><section id="price"><span>349,00 €</span></section><div id="item-12345"><b>c</b></div></main>'
    expect(selectorOf(document.querySelector('p.x')!)).toBe('body > main:nth-of-type(1) > div:nth-of-type(1) > p:nth-of-type(2)')
    expect(selectorOf(document.querySelector('#price span')!)).toBe('#price > span:nth-of-type(1)')
    expect(selectorOf(document.querySelector('b')!)).toBe('body > main:nth-of-type(1) > div:nth-of-type(2) > b:nth-of-type(1)')
  })
})

// --- Connecting -----------------------------------------------------------------------------------------------------

describe('MARK-13 connecting', () => {
  it('AC-1: a fresh extension shows the first start; the tab at nexmark with state, challenge and the browser\'s name', async () => {
    const opened = await view({ type: 'open', tab: tab() })
    expect(opened.value).toEqual({ view: 'setup', server: '' })
    const answer = (await send({ type: 'connect', server: 'nexmark.example.com' })) as { ok: true; value: { ok: boolean } }
    expect(answer.value.ok).toBe(true)
    const address = new URL(browser.created[0])
    expect(address.origin + address.pathname).toBe(`${SERVER}/extension/connect`)
    expect(address.searchParams.get('name')).toBe('Chrome auf Linux')
    const pending = (await browser.session.get('pending')).pending as { state: string; verifier: string }
    expect(address.searchParams.get('state')).toBe(pending.state)
    expect(address.searchParams.get('code_challenge')).toBe(await core.challengeOf(pending.verifier))
    // The tab after "Erlauben": the key, the bridge on nexmark's pages, the lists.
    await core.tabChanged(101, `${SERVER}/extension/connected?code=the-code&state=${pending.state}`)
    const kept = await core.stored()
    expect(kept.token).toBe(nexmark.token)
    expect(kept.account?.display_name).toBe('Robin')
    expect(browser.registered).toEqual([{ id: 'nm-bridge', matches: [`${SERVER}/*`] }])
    expect(nexmark.calls.find((call) => call.path === '/api/extension/token')?.body).toEqual({ code: 'the-code', code_verifier: pending.verifier })
    expect((await view({ type: 'open', tab: { id: 2, url: 'chrome://newtab/' } })).value.view).toBe('connected')
    // The tab after "Erlauben" is nexmark's own page: the popup shows the connection there, it saves nothing.
    expect((await view({ type: 'open', tab: { id: 101, url: `${SERVER}/extension/connected?code=the-code&state=${pending.state}` } })).value).toMatchObject({ view: 'connected', blocked: false })
    expect(nexmark.calls.some((call) => call.path === '/api/extension/save')).toBe(false)
  })

  it('EC-15: "Nicht erlauben", a foreign state or a wrong code leave the first start, without half a connection', async () => {
    await send({ type: 'connect', server: 'nexmark.example.com' })
    const pending = (await browser.session.get('pending')).pending as { state: string }
    await core.tabChanged(101, `${SERVER}/extension/connected?code=the-code&state=someone-else`)
    expect((await core.stored()).token).toBeUndefined()
    await core.tabChanged(101, `${SERVER}/extension/connected?error=denied&state=${pending.state}`)
    expect((await core.stored()).token).toBeUndefined()
    expect((await browser.session.get('pending')).pending).toBeUndefined()
    await send({ type: 'connect', server: 'nexmark.example.com' })
    const again = (await browser.session.get('pending')).pending as { state: string }
    await core.tabChanged(101, `${SERVER}/extension/connected?code=wrong&state=${again.state}`)
    expect((await core.stored()).token).toBeUndefined()
    expect((await view({ type: 'open', tab: tab() })).value.view).toBe('setup')
  })

  it('EC-13 EC-14: no nexmark at the address, or one too old: the popup says so instead of hanging', async () => {
    const wrong = (await send({ type: 'connect', server: 'https://other.example.com' })) as { ok: true; value: { ok: false; problem: string } }
    expect(wrong.value.problem).toBe(GERMAN['setup.notNexmark'])
    const path = (await send({ type: 'connect', server: 'https://nexmark.example.com/nexmark' })) as { ok: true; value: { ok: false; problem: string } }
    expect(path.value.problem).toBe(GERMAN['setup.notNexmark'])
    nexmark.api = 0
    const old = (await send({ type: 'connect', server: 'nexmark.example.com' })) as { ok: true; value: { ok: false; problem: string } }
    expect(old.value.problem).toContain('ist zu alt für diese Erweiterung')
    expect(browser.created).toEqual([])
  })

  it('AC-8 AC-9: connected shows account, server, default list, key, since; Trennen ends the key and shows the first start', async () => {
    await connected()
    const info = await core.connectedInfo()
    expect(info).toEqual({ account: 'Robin', server: 'nexmark.example.com', target: 'zuletzt benutzte Liste', since: '12.12.2026', pickKey: 'Ctrl+Shift+S' })
    await send({ type: 'disconnect' })
    expect(nexmark.calls.some((call) => call.method === 'DELETE' && call.path === '/api/extension/connection')).toBe(true)
    const kept = await core.stored()
    expect(kept.token).toBeUndefined()
    expect(browser.registered).toEqual([])
    expect((await view({ type: 'open', tab: tab() })).value).toEqual({ view: 'setup', server: 'nexmark.example.com' })
  })
})

// --- Saving ---------------------------------------------------------------------------------------------------

describe('MARK-13 saving', () => {
  it('AC-2 AC-19 EC-4: a click saves into the default list (factory: last used, first the inbox), with the title of the tab', async () => {
    await connected()
    const opened = (await view({ type: 'open', tab: tab() })).value
    expect(opened.view).toBe('saved')
    if (opened.view !== 'saved') return
    expect(opened.answer.entry.list.inbox).toBe(true)
    expect(opened.answer.entry.title).toBe('Ferienhaus Seeblick')
    expect(nexmark.calls.find((call) => call.path === '/api/extension/save')?.body).toMatchObject({ url: tab().url, page_title: 'Ferienhaus Seeblick', list_id: null })
  })

  it('AC-17 AC-3: with "Immer fragen" the click opens the list choice', async () => {
    nexmark.prefs.target = 'ask'
    await connected()
    const opened = (await view({ type: 'open', tab: tab() })).value
    expect(opened.view).toBe('pick')
    expect(nexmark.calls.some((call) => call.path === '/api/extension/save')).toBe(false)
  })

  it('EC-9 EC-5: a double click saves once; later the popup shows "Schon in … seit …"', async () => {
    await connected()
    const [first, second] = await Promise.all([core.save({ url: tab().url!, title: 'x', tabId: 1 }, 2), core.save({ url: tab().url!, title: 'x', tabId: 1 }, 2)])
    expect(first).toBe(second)
    expect(nexmark.calls.filter((call) => call.path === '/api/extension/save')).toHaveLength(1)
    core.forgetMemory()
    const other = await core.save({ url: 'https://ferienhaus.example.com/seeblick?utm_medium=mail', title: 'x' }, 2)
    expect(other.view === 'saved' && other.answer.state).toBe('already')
    expect(nexmark.entries).toHaveLength(1)
  })

  it('AC-5 AC-14: the symbol from the kept addresses: not saved, saved, changed (only with the bell); surfing sends nothing', async () => {
    await connected()
    const visited = 'https://somewhere.example.org/private-page'
    await core.tabChanged(5, visited)
    expect(browser.icons.get(5)).toBe('icons/state-none-16.png')
    expect(browser.titles.get(5)).toBe('In nexmark speichern')
    await core.save({ url: tab().url!, title: 'x', tabId: 1 }, 2)
    await core.tabChanged(6, 'https://ferienhaus.example.com/seeblick#map')
    expect(browser.icons.get(6)).toBe('icons/state-saved-16.png')
    nexmark.entries[0].changed = true
    nexmark.tag++
    await core.syncSaved()
    await core.tabChanged(6, 'https://ferienhaus.example.com/seeblick')
    expect(browser.icons.get(6)).toBe('icons/state-changed-16.png')
    nexmark.prefs.bell = false
    await core.refreshState()
    await core.tabChanged(6, 'https://ferienhaus.example.com/seeblick')
    expect(browser.icons.get(6)).toBe('icons/state-saved-16.png')
    for (let n = 0; n < 5; n++) await core.tabChanged(7, `${visited}?n=${n}`)
    expect(visitedAddressSent('somewhere.example.org')).toBe(false)
  })

  it('EC-10 EC-11: the kept addresses follow the server (ETag); 10,000 of them answer at once', async () => {
    await connected()
    const before = nexmark.calls.length
    await core.syncSaved()
    expect(nexmark.calls.at(-1)?.path).toBe('/api/extension/saved')
    expect(nexmark.calls.length).toBe(before + 1)
    for (let n = 0; n < 10000; n++) nexmark.entries.push({ id: 1000 + n, url: `https://shop.example.com/p/${n}`, list: 2, title: '', note: '', tags: [], created_at: '', changed: false, deleted: false, watchers: [], follows_default: true })
    nexmark.tag++
    await core.syncSaved()
    const started = performance.now()
    expect(await core.lookOf('https://shop.example.com/p/9999')).toBe('saved')
    expect(await core.lookOf('https://shop.example.com/p/10001')).toBe('none')
    expect(performance.now() - started).toBeLessThan(500)
    nexmark.entries.find((entry) => entry.id === 10999)!.deleted = true
    nexmark.tag++
    await core.syncSaved()
    expect(await core.lookOf('https://shop.example.com/p/9999')).toBe('none')
  })

  it('EC-6: the page in a further list is its own entry and says where else it stands', async () => {
    await connected()
    await core.save({ url: tab().url!, title: 'x' }, 2)
    const second = await core.save({ url: tab().url!, title: 'x' }, 3)
    expect(second.view === 'saved' && second.answer.state).toBe('saved')
    expect(second.view === 'saved' && second.answer.entry.also_in.map((row) => row.list.name)).toEqual(['Urlaub 2027'])
  })
})

// --- Server away, connection ended ------------------------------------------------------------------------------

describe('MARK-13 the queue', () => {
  it('EC-1 EC-8: nexmark does not answer: queued with its list, kept in the browser, sent without help once it answers', async () => {
    await connected()
    nexmark.up = false
    const offline = (await view({ type: 'open', tab: tab() })).value
    expect(offline.view).toBe('offline')
    if (offline.view !== 'offline') return
    expect(offline.list).toBe('Eingang')
    expect(offline.queued.map((item) => item.url)).toEqual([tab().url])
    await core.save({ url: 'https://faehre.example.net/fahrplan', title: 'Fähre Fahrplan 2027' }, 2)
    expect(((await browser.local.get('queue')).queue as unknown[]).length).toBe(2)
    expect(browser.badges.get(undefined)).toBe('2')
    expect(browser.alarms.has('nm-retry')).toBe(true)
    // The browser closes and opens again: the queue and the connection are still there.
    useApi(browser.api())
    await core.started()
    expect((await core.stored()).token).toBe(nexmark.token)
    nexmark.up = true
    await core.alarmRang('nm-retry')
    expect((await core.stored()).queue).toEqual([])
    expect(nexmark.entries.map((entry) => [entry.url, entry.list])).toEqual([
      [tab().url, 1],
      ['https://faehre.example.net/fahrplan', 2],
    ])
    expect(browser.badges.get(undefined)).toBe('')
    expect(browser.alarms.has('nm-retry')).toBe(false)
  })

  it('EC-1: "Vormerkungen verwerfen" forgets the queue', async () => {
    await connected()
    nexmark.up = false
    await view({ type: 'open', tab: tab() })
    await send({ type: 'discard' })
    expect((await core.stored()).queue).toEqual([])
    nexmark.up = true
    await core.replay()
    expect(nexmark.entries).toEqual([])
  })

  it('EC-7: a queued page whose list is no longer writable lands in the inbox; the symbol says so', async () => {
    await connected()
    nexmark.up = false
    await core.save({ url: 'https://example.com/kitchen', title: 'Spüle' }, 4)
    nexmark.up = true
    nexmark.gone.add(4)
    await core.replay()
    expect(nexmark.entries[0].list).toBe(1)
    expect(browser.badges.get(undefined)).toBe('!')
    expect(browser.titles.get(undefined)).toBe('Küche neu ist nicht mehr beschreibbar, gespeichert in Eingang')
    // Opening the popup clears the sign.
    await view({ type: 'open', tab: { id: 2, url: 'chrome://newtab/' } })
    expect(browser.badges.get(undefined)).toBe('')
  })

  it('EC-2: revoked in nexmark: "Nicht mehr verbunden"; what should be saved meanwhile waits and goes after connecting again', async () => {
    await connected()
    nexmark.revoked = true
    const ended = (await view({ type: 'open', tab: tab() })).value
    expect(ended.view).toBe('ended')
    if (ended.view !== 'ended') return
    expect(ended.server).toBe(SERVER)
    expect(ended.queued.map((item) => item.url)).toEqual([tab().url])
    expect(browser.icons.get(1)).toBe('icons/state-none-16.png')
    nexmark.revoked = false
    nexmark.token = 'nmk_' + 'y'.repeat(12)
    await send({ type: 'connect', server: SERVER })
    const pending = (await browser.session.get('pending')).pending as { state: string }
    await core.tabChanged(101, `${SERVER}/extension/connected?code=the-code&state=${pending.state}`)
    expect((await core.stored()).ended).toBe(false)
    expect((await core.stored()).queue).toEqual([])
    expect(nexmark.entries.map((entry) => entry.url)).toEqual([tab().url])
  })

  it('EC-16: the key alone saves; no cookie is ever sent', async () => {
    await connected()
    await core.save({ url: tab().url!, title: 'x' }, null)
    const calls = (fetch as unknown as { mock: { calls: [unknown, RequestInit][] } }).mock.calls
    expect(calls.every(([, init]) => init.credentials === 'omit')).toBe(true)
    expect(nexmark.calls.filter((call) => call.path.startsWith('/api/extension/save')).every((call) => call.auth === `Bearer ${nexmark.token}`)).toBe(true)
  })
})

// --- The menu on links -------------------------------------------------------------------------------------------

describe('MARK-13 the menu on links', () => {
  it('AC-4 AC-13: "In nexmark speichern" › last used list, Eingang, Liste wählen …; the link is saved without opening it', async () => {
    nexmark.recent = [2]
    await connected()
    expect(browser.menus.map((item) => [item.id, item.title, item.parentId ?? ''])).toEqual([
      ['nm-link', 'In nexmark speichern', ''],
      ['nm-link-list-2', 'Urlaub 2027', 'nm-link'],
      ['nm-link-inbox', 'Eingang', 'nm-link'],
      ['nm-link-choose', 'Liste wählen …', 'nm-link'],
    ])
    expect(browser.menus.every((item) => item.contexts?.includes('link'))).toBe(true)
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    await core.menuClicked({ menuItemId: 'nm-link-inbox', linkUrl: 'https://haus.example.com/schilfblick', linkText: 'Haus Schilfblick ansehen' }, tab())
    expect(nexmark.entries.map((entry) => [entry.url, entry.list, entry.title])).toEqual([['https://haus.example.com/schilfblick', 1, 'Haus Schilfblick ansehen']])
    expect(browser.created).toEqual([])
    expect(browser.badges.get(1)).toBe('✓')
    await core.menuClicked({ menuItemId: 'nm-link-list-2', linkUrl: 'https://haus.example.com/seeblick' }, tab())
    expect(nexmark.entries.at(-1)?.list).toBe(2)
    await core.menuClicked({ menuItemId: 'nm-link-choose', linkUrl: 'https://haus.example.com/rohr' }, tab())
    expect(browser.popupOpened).toBe(1)
    expect((await browser.session.get('pickFor')).pickFor).toEqual({ url: 'https://haus.example.com/rohr', title: '' })
    const picking = (await view({ type: 'open', tab: tab() })).value
    expect(picking.view === 'pick' && picking.target.url).toBe('https://haus.example.com/rohr')
  })
})

// --- The popup ---------------------------------------------------------------------------------------------

/** The popup as the browser opens it, over the active tab (or over ``open``). */
async function popup(open?: Tab): Promise<HTMLElement> {
  if (open) {
    for (const each of browser.tabs) each.active = false
    browser.tabs.push({ ...open, active: true })
  }
  const root = document.createElement('div')
  root.id = 'app'
  document.body.append(root)
  await start(root)
  await flush()
  return root
}

const q = (root: HTMLElement, testId: string) => root.querySelector<HTMLElement>(`[data-testid="${testId}"]`)

describe('MARK-13 the popup', () => {
  it('AC-1: the first start: title, address field, the button and the sentence about what goes to the server', async () => {
    const root = await popup()
    await flush()
    expect(root.querySelector('[data-view="setup"]')).not.toBeNull()
    expect(root.textContent).toContain('Mit deinem nexmark verbinden')
    expect(root.textContent).toContain('Adresse deines Servers')
    expect(q(root, 'connect')!.textContent).toBe('Im Browser bestätigen')
    expect(root.textContent).toContain('Die Erweiterung schickt nur, was du speicherst. Welche Seiten du besuchst, erfährt dein Server nicht.')
    ;(q(root, 'server') as HTMLInputElement).value = 'nexmark.example.com'
    q(root, 'connect')!.closest('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await flush()
    expect(browser.granted).toEqual({ permissions: ['tabs'], origins: [`${SERVER}/*`] })
    expect(browser.created[0]).toContain(`${SERVER}/extension/connect?`)
  })

  it('AC-2 AC-10 AC-11 EC-12: saved in <Liste>, title, note, tags; what the list watches; changes reach nexmark; text stays text', async () => {
    nexmark.recent = [2]
    tab().title = '<img src=x onerror="window.hacked=1">Ferienhaus'
    await connected()
    const root = await popup()
    await flush()
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    expect(root.textContent).toContain('Gespeichert in')
    const select = q(root, 'list-select') as HTMLSelectElement
    expect(select.selectedOptions[0].textContent).toBe('Urlaub 2027')
    expect([...select.options].map((option) => option.textContent)).toEqual(['Eingang', 'Urlaub 2027', 'Wunschliste', 'Küche neu · von Anna'])
    expect((q(root, 'title') as HTMLInputElement).value).toBe('<img src=x onerror="window.hacked=1">Ferienhaus')
    expect(root.querySelector('img')).toBeNull()
    expect(q(root, 'from-list')!.textContent).toBe('Von der Liste: Preis-Wächter, alle 6 Std.')
    expect(q(root, 'set-up-watcher')!.textContent).toBe('Wächter einrichten')
    const note = q(root, 'note') as HTMLTextAreaElement
    note.value = 'Mit Steg, Hund erlaubt'
    note.dispatchEvent(new Event('input'))
    q(root, 'add-tag')!.click()
    const adding = q(root, 'tag-input') as HTMLInputElement
    adding.value = 'Juli'
    adding.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    q(root, 'done')!.click()
    await flush()
    expect(nexmark.entries[0].note).toBe('Mit Steg, Hund erlaubt')
    expect(nexmark.entries[0].tags).toEqual(['Juli'])
    expect(window.close).toHaveBeenCalled()
  })

  it('AC-2 EC-7: another list in the popup moves the entry just saved', async () => {
    nexmark.recent = [2]
    await connected()
    const root = await popup()
    await flush()
    const select = q(root, 'list-select') as HTMLSelectElement
    select.value = '3'
    select.dispatchEvent(new Event('change'))
    await flush()
    expect(nexmark.entries[0].list).toBe(3)
    expect(nexmark.calls.some((call) => call.path === `/api/extension/entries/${nexmark.entries[0].id}/list`)).toBe(true)
  })

  it('AC-11 AC-20: "In nexmark öffnen ↗" and "Wächter einrichten" open nexmark in a new tab; "Entfernen" puts it into the trash', async () => {
    await connected()
    let root = await popup()
    await flush()
    const id = nexmark.entries[0].id
    q(root, 'open-entry')!.click()
    await flush()
    expect(browser.created.at(-1)).toBe(`${SERVER}/entries/${id}`)
    q(root, 'set-up-watcher')!.click()
    await flush()
    expect(browser.created.at(-1)).toBe(`${SERVER}/entries/${id}?watch=1&from=extension&tab=1`)
    document.body.replaceChildren()
    root = await popup()
    await flush()
    q(root, 'remove')!.click()
    await flush()
    expect(nexmark.entries[0].deleted).toBe(true)
    expect(browser.icons.get(1)).toBe('icons/state-none-16.png')
  })

  it('EC-5 EC-7: the popup names an existing entry and a list that is no longer writable', async () => {
    nexmark.prefs.target = 3
    await connected()
    nexmark.gone.add(3)
    let root = await popup()
    await flush()
    expect(q(root, 'fallback')!.textContent).toBe('Wunschliste ist nicht mehr beschreibbar, gespeichert in Eingang')
    expect(root.querySelector('[data-view="pick"]')).toBeNull()
    document.body.replaceChildren()
    core.forgetMemory()
    nexmark.prefs.target = 1
    root = await popup()
    await flush()
    expect(q(root, 'already')!.textContent).toBe('Schon in Eingang seit 8.12.2026')
  })

  it('AC-3 AC-12 AC-13 EC-11: the list choice: search, recent with the inbox ("fest"), all lists with "von", new list, keys only', async () => {
    nexmark.prefs.target = 'ask'
    nexmark.recent = [2]
    for (let n = 0; n < 100; n++) nexmark.lists.push({ id: 200 + n, name: `Liste ${n}`, inbox: false, color: 'teal', symbol: 'star', owner: null, watch_defaults: [] })
    await connected()
    const root = await popup()
    await flush()
    expect(root.querySelector('[data-view="pick"]')).not.toBeNull()
    expect(root.textContent).toContain('Speichern in …')
    const groups = [...root.querySelectorAll('.group')].map((group) => group.textContent)
    expect(groups).toEqual(['Zuletzt benutzt', 'Alle Listen'])
    const names = [...root.querySelectorAll('[data-testid="choice"] .name')].map((name) => name.textContent)
    expect(names.slice(0, 4)).toEqual(['Urlaub 2027', 'Eingang', 'Wunschliste', 'Küche neu'])
    expect(names).toHaveLength(104)
    expect(root.textContent).toContain('fest')
    expect(root.textContent).toContain('von Anna')
    expect(root.textContent).toContain('Listen, in denen du nur lesen darfst, fehlen.')
    expect(root.textContent).toContain('↑ ↓ wählen · Enter speichern · Esc schließen')
    const search = q(root, 'search') as HTMLInputElement
    search.value = 'liste 99'
    search.dispatchEvent(new Event('input'))
    expect([...root.querySelectorAll('[data-testid="choice"] .name')].map((name) => name.textContent)).toEqual(['Liste 99'])
    search.value = 'kuche'
    search.dispatchEvent(new Event('input'))
    expect([...root.querySelectorAll('[data-testid="choice"] .name')].map((name) => name.textContent)).toEqual(['Küche neu'])
    search.value = 'Url'
    search.dispatchEvent(new Event('input'))
    expect(q(root, 'new-list')!.textContent).toContain('Neue Liste „Url“')
    search.value = 'Zelten'
    search.dispatchEvent(new Event('input'))
    expect(q(root, 'no-match')!.textContent).toBe('„Zelten“ passt nicht zur Suche.')
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    await flush()
    expect(nexmark.lists.filter((row) => row.name === 'Zelten')).toHaveLength(1)
    expect(nexmark.entries.map((entry) => nexmark.lists.find((row) => row.id === entry.list)!.name)).toEqual(['Zelten'])
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
  })

  it('AC-3: ↓ and Enter save into the chosen list; Esc closes', async () => {
    nexmark.prefs.target = 'ask'
    nexmark.recent = [2]
    await connected()
    const root = await popup()
    await flush()
    const search = q(root, 'search') as HTMLInputElement
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown' }))
    expect(root.querySelector('.choice.on .name')!.textContent).toBe('Eingang')
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    await flush()
    expect(nexmark.entries[0].list).toBe(1)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flush()
    expect(window.close).toHaveBeenCalled()
  })

  it('EC-1: not answering: the sentence with server and list, "Vorgemerkt (n)", retry and discard, the hint', async () => {
    nexmark.recent = [2]
    await connected()
    nexmark.up = false
    const root = await popup()
    await flush()
    expect(root.textContent).toContain('nexmark ist gerade nicht erreichbar')
    expect(root.textContent).toContain('Die Seite ist vorgemerkt. Sobald nexmark.example.com wieder antwortet, wird sie in Urlaub 2027 gespeichert.')
    expect(root.textContent).toContain('Vorgemerkt (1)')
    expect(q(root, 'queue')!.textContent).toContain('Ferienhaus Seeblick · ferienhaus.example.com')
    expect(root.textContent).toContain('Zu Hause aus oder kein Tailscale? Vorgemerktes bleibt nur in diesem Browser.')
    q(root, 'retry')!.click()
    await flush()
    expect(root.textContent).toContain('nexmark antwortet noch nicht.')
    nexmark.up = true
    q(root, 'retry')!.click()
    await flush()
    expect(window.close).toHaveBeenCalled()
    expect(nexmark.entries).toHaveLength(1)
  })

  it('EC-2: "Nicht mehr verbunden" with the address, "Neu verbinden" and "Anderen Server eintragen"', async () => {
    await connected()
    nexmark.revoked = true
    const root = await popup()
    await flush()
    expect(root.textContent).toContain('Nicht mehr verbunden')
    expect(root.textContent).toContain('Die Verbindung zu nexmark.example.com wurde in nexmark widerrufen. Verbinde dich neu, um wieder zu speichern.')
    expect(q(root, 'ended-queued')!.textContent).toBe('Seiten, die du inzwischen speichern wolltest, sind vorgemerkt und werden danach nachgereicht.')
    expect(q(root, 'reconnect')!.textContent).toBe('Neu verbinden')
    q(root, 'other-server')!.click()
    await flush()
    expect(root.querySelector('[data-view="setup"]')).not.toBeNull()
    expect((q(root, 'server') as HTMLInputElement).value).toBe('')
  })

  it('EC-3 AC-8: on a page of the browser: "Diese Seite lässt sich nicht speichern" with "nexmark öffnen", and the connection below', async () => {
    await connected()
    const root = await popup({ id: 3, url: 'chrome://settings/' })
    await flush()
    expect(q(root, 'blocked')!.textContent).toContain('Diese Seite lässt sich nicht speichern')
    expect(q(root, 'blocked')!.textContent).toContain('Neue Tabs, Einstellungen und Erweiterungs-Seiten des Browsers sind für Erweiterungen gesperrt.')
    expect(root.textContent).toContain('Verbunden')
    expect(root.textContent).toContain('Robin')
    expect(q(root, 'target')!.textContent).toBe('zuletzt benutzte Liste')
    expect(root.textContent).toContain('Strg+Umschalt+S')
    expect(root.textContent).toContain('12.12.2026')
    expect(q(root, 'shortcuts')!.textContent).toBe('Tastenkürzel ändern')
    expect(q(root, 'disconnect')!.textContent).toBe('Trennen')
    expect(nexmark.calls.some((call) => call.path === '/api/extension/save')).toBe(false)
  })
})

// --- The area picker ---------------------------------------------------------------------------------------------

describe('MARK-13 watching an area', () => {
  const LISTS = [{ id: 1, name: 'Eingang', owner: null }, { id: 3, name: 'Wunschliste', owner: null }, { id: 4, name: 'Küche neu', owner: 'Anna' }]
  const CONFIG: core.AreaConfig = { url: 'https://shop.example.com/barista', lists: LISTS, listId: 3, entryId: null, entryList: null, allowed: ['15m', '1h', '6h', '1d', '7d'], every: '6h' }

  beforeEach(() => {
    document.body.innerHTML = '<main><h1>Kaffeemaschine Barista 3</h1><div id="price"><b>349,00 €</b></div><p>Auf Lager</p></main>'
  })

  /** The background with a run for tab 1, as ``startArea`` leaves it, and the picker on the page talking to it. */
  async function picker(config: Partial<core.AreaConfig> = {}) {
    const run = 'ab'.repeat(16)
    await browser.session.set({ areaRuns: { [run]: { tabId: 1, config: { ...CONFIG, ...config } } } })
    const asked: Message[] = []
    const fromPage = (message: unknown) => {
      asked.push(message as Message)
      return handle(message as Message, { tab: { id: 1 } })
    }
    const page = runPicker(run, fromPage)
    return { run, page, asked, $: (testId: string) => page.shadow.querySelector<HTMLElement>(`[data-testid="${testId}"]`) }
  }

  /** The bar in its frame (here an element of its own), talking to the background as an extension page. */
  async function bar(run: string) {
    const asked: Message[] = []
    const root = document.createElement('div')
    document.body.append(root)
    await startBar(run, root, (message) => {
      asked.push(message)
      return handle(message, {})
    })
    await flush()
    return { root, asked, $: (testId: string) => root.querySelector<HTMLElement>(`[data-testid="${testId}"]`) }
  }

  it('AC-6: the hint, a click picks the block, the bar with name, list, kind, threshold and beat; "Beobachten" sends the watcher', async () => {
    await connected()
    const { run, page, $: onPage } = await picker()
    expect(onPage('area-hint')!.textContent).toBe('Klicke auf den Bereich, den nexmark beobachten soll. Esc bricht ab.')
    await page.pickElement(document.querySelector('#price b')!)
    expect(onPage('area-frame')!.getAttribute('src')).toBe(`chrome-extension://nexmark-test/area.html#${run}`)
    const { $ } = await bar(run)
    expect($('area-bar')!.textContent).toContain('Bereich beobachten')
    expect($('area-picked')!.textContent).toContain('gewählt: Preisblock „349,00 €“')
    expect($('area-picked')!.textContent).toContain('in Liste')
    expect(($('area-list') as HTMLSelectElement).value).toBe('3')
    expect([...($('area-list') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Eingang', 'Wunschliste', 'Küche neu · von Anna'])
    expect([...($('area-every') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['alle 15 Min.', 'jede Stunde', 'alle 6 Std.', 'täglich', 'wöchentlich'])
    expect(($('area-every') as HTMLSelectElement).value).toBe('6h')
    expect($('area-bar')!.textContent).toContain('Melden, wenn höchstens (optional)')
    expect($('area-again')!.textContent).toBe('Anderen Bereich wählen')
    ;($('area-target') as HTMLInputElement).value = '300'
    $('area-watch')!.click()
    await flush()
    expect(nexmark.entries.map((entry) => [entry.url, entry.list, entry.watchers])).toEqual([
      [window.location.href, 3, [{ kind: 'price', every: '6h', area: { selector: '#price > b:nth-of-type(1)', name: 'Preisblock' }, price_when: 'below', target: 300 }]],
    ])
    expect($('area-done')!.textContent).toBe('Wird beobachtet.')
    page.stop()
  })

  it('AC-6 Prüfung 2 C2: the page gets no list, no owner and no button: a closed root with hint, frame and the extension\'s frame', async () => {
    await connected()
    // What the page could ever have seen of the start: the run's number, nothing more.
    await core.startArea(tab(), null)
    const start = browser.sentToTabs.at(-1)!.message as Record<string, unknown>
    expect(Object.keys(start).sort()).toEqual(['run', 'type'])
    expect(JSON.stringify(start)).not.toContain('Wunschliste')
    const { run, page } = await picker()
    await page.pickElement(document.querySelector('#price b')!)
    const host = document.querySelector('nexmark-area-picker')!
    // A script of the page: the shadow root is closed, the document holds nothing of the lists.
    expect(host.shadowRoot).toBeNull()
    const pageSees = document.documentElement.outerHTML + host.textContent
    // Even inside the closed root (only the picker holds it) there is only the hint and a frame of the extension.
    const inside = page.shadow.innerHTML + page.shadow.textContent
    for (const secret of ['Wunschliste', 'Küche neu', 'Anna', 'Eingang', 'Beobachten', 'Abbrechen']) {
      expect(pageSees).not.toContain(secret)
      expect(inside).not.toContain(secret)
    }
    expect([...page.shadow.querySelectorAll('button, select, input, option')]).toEqual([])
    const frame = page.shadow.querySelector('iframe')!
    expect(frame.getAttribute('src')).toBe(`chrome-extension://nexmark-test/area.html#${run}`)
    // The page cannot speak for the bar: the background takes a pick only from the picker in the run's tab.
    expect(await handle({ type: 'areaPicked', run, pick: { selector: 'x', name: 'x', text: '', url: 'https://evil.example/', title: '' } }, { tab: { id: 2 } })).toEqual({ ok: true, value: { ok: false } })
    page.stop()
  })

  it('AC-6 EC-18: Esc or "Abbrechen" leaves nothing behind; "Anderen Bereich wählen" picks again', async () => {
    await connected()
    const first = await picker()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(document.querySelector('nexmark-area-picker')).toBeNull()
    await flush()
    expect((await browser.session.get('areaRuns')).areaRuns).toEqual({})
    const second = await picker()
    await second.page.pickElement(document.querySelector('p')!)
    const { $, asked } = await bar(second.run)
    $('area-again')!.click()
    await flush()
    expect(browser.sentToTabs.at(-1)).toEqual({ tabId: 1, message: { type: 'nm-area-again', run: second.run } })
    onPickerMessage(browser.sentToTabs.at(-1)!.message)
    expect(second.$('area-frame')).toBeNull()
    expect(second.$('area-hint')!.style.display).toBe('')
    await second.page.pickElement(document.querySelector('p')!)
    const third = await bar(second.run)
    third.$('area-cancel')!.click()
    await flush()
    expect(browser.sentToTabs.at(-1)).toEqual({ tabId: 1, message: { type: 'nm-area-stop', run: second.run } })
    onPickerMessage(browser.sentToTabs.at(-1)!.message)
    expect(document.querySelector('nexmark-area-picker')).toBeNull()
    // Esc inside the bar's frame ends it as well.
    const fourth = await picker()
    await fourth.page.pickElement(document.querySelector('p')!)
    await bar(fourth.run)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flush()
    expect(browser.sentToTabs.at(-1)).toEqual({ tabId: 1, message: { type: 'nm-area-stop', run: fourth.run } })
    expect([...first.asked, ...second.asked, ...asked, ...fourth.asked].some((message) => message.type === 'areaWatch')).toBe(false)
    expect(nexmark.entries).toEqual([])
  })

  it('AC-6 EC-17: a word needs a word; only the beats from the server\'s shortest on', async () => {
    await connected()
    const { run, page } = await picker({ allowed: ['1h', '6h', '1d', '7d'] })
    await page.pickElement(document.querySelector('p')!)
    const { root, $ } = await bar(run)
    expect([...($('area-every') as HTMLSelectElement).options].map((option) => option.value)).toEqual(['1h', '6h', '1d', '7d'])
    root.querySelector<HTMLElement>('[data-kind="word"]')!.click()
    $('area-watch')!.click()
    expect(root.querySelector('.problem')!.textContent).toBe('Trag ein Wort ein.')
    ;($('area-word') as HTMLInputElement).value = 'ausverkauft'
    $('area-watch')!.click()
    await flush()
    expect(nexmark.entries[0].watchers).toEqual([{ kind: 'word_appears', every: '6h', area: { selector: 'body > main:nth-of-type(1) > p:nth-of-type(1)', name: 'Auf Lager' }, words: ['ausverkauft'] }])
    page.stop()
  })

  it('AC-6: a page not saved yet is saved with the watcher; a saved one gets the watcher at its entry', async () => {
    await connected()
    await core.watch({ url: 'https://shop.example.com/barista', title: 'Barista', listId: 3, entryId: null, spec: { kind: 'any', every: '6h', area: { selector: '#price', name: 'Preis' } } }, 1)
    expect(nexmark.entries.map((entry) => [entry.list, entry.watchers])).toEqual([[3, [{ kind: 'any', every: '6h', area: { selector: '#price', name: 'Preis' } }]]])
    await core.watch({ url: 'https://shop.example.com/barista', title: 'Barista', listId: 3, entryId: null, spec: { kind: 'price', every: '1d', area: { selector: '#price', name: 'Preis' } } }, 1)
    expect(nexmark.entries).toHaveLength(1)
    expect(nexmark.entries[0].watchers).toHaveLength(2)
  })

  it('AC-20 EC-3: from nexmark\'s dialog back to the page\'s tab, the picker there for this entry; the dialog hears when it is done', async () => {
    await connected()
    await core.save({ url: tab().url!, title: 'x', tabId: 1 }, 2)
    const id = nexmark.entries[0].id
    browser.tabs.push({ id: 9, url: `${SERVER}/entries/${id}?watch=1&from=extension&tab=1`, active: true, windowId: 1 })
    tab().active = false
    const started = (await handle({ type: 'pick-area', entryId: id, tab: 1 }, { tab: { id: 9 } })) as { ok: true; value: { ok: boolean } }
    expect(started.value.ok).toBe(true)
    expect(tab().active).toBe(true)
    expect(browser.injected).toEqual([{ tabId: 1, files: ['picker.js'] }])
    const run = (browser.sentToTabs[0].message as { run: string }).run
    const page = runPicker(run, (message) => handle(message as Message, { tab: { id: 1 } }))
    await page.pickElement(document.querySelector('#price b')!)
    const { root, $ } = await bar(run)
    // The entry is known: its list is named, there is no list to choose.
    expect($('area-list')).toBeNull()
    expect($('area-picked')!.textContent).toContain('Urlaub 2027')
    root.querySelector<HTMLElement>('[data-kind="price"]')!.click()
    $('area-watch')!.click()
    await flush()
    expect(nexmark.calls.some((call) => call.path === `/api/entries/${id}/watchers`)).toBe(true)
    expect(browser.sentToTabs.some((sent) => JSON.stringify(sent) === JSON.stringify({ tabId: 9, message: { type: 'nm-watched', entryId: id } }))).toBe(true)
    page.stop()
    const gone = (await handle({ type: 'pick-area', entryId: id, tab: 77 }, { tab: { id: 9 } })) as { ok: true; value: { ok: boolean; problem: string } }
    expect(gone.value).toEqual({ ok: false, problem: 'tab_gone' })
    const blocked = await core.startArea({ id: 3, url: 'chrome://settings/' })
    expect(blocked.ok).toBe(false)
  })
  it('MARK-5 EC-12 EC-13: a click on "749," takes the block with the whole price; its struck price goes along to be passed over', async () => {
    await connected()
    document.body.innerHTML = '<main><h1>Fernseher</h1><div id="offer"><span>UVP <del>999,– €</del></span> <span class="now"><b>749,</b><i>- €</i></span></div></main>'
    const { run, page, asked } = await picker()
    await page.pickElement(document.querySelector('#offer .now b')!)
    const picked = asked.find((message) => message.type === 'areaPicked') as { pick: core.AreaPick } | undefined
    expect(picked!.pick.selector).toBe('#offer > span:nth-of-type(2)')
    expect(picked!.pick.text).toBe('749,- €')
    expect(picked!.pick.struck).toEqual([])
    page.stop()
    // A block that holds the struck price too sends its text along.
    const again = await picker()
    await again.page.pickElement(document.querySelector('#offer')!)
    const whole = again.asked.find((message) => message.type === 'areaPicked') as { pick: core.AreaPick }
    expect(whole.pick.struck).toEqual(['999,– €'])
    await bar(run)
    const sent = nexmark.calls.filter((call) => call.path === '/api/watch/price').at(-1)!
    expect(sent.body).toEqual({ text: 'UVP 999,– € 749,- €', struck: ['999,– €'] })
    again.page.stop()
  })
})

// --- Words and stores ----------------------------------------------------------------------------------------

describe('MARK-13 words and stores', () => {
  it('AC-2 MARK-10 EC-3: a list choice the server refuses (an older entry in somebody else\'s list) says why', () => {
    expect(core.problemText(new Problem('refused', 'owner_only', 403))).toBe('Diesen Eintrag verschiebt nur der Besitzer der Liste.')
  })

  it('EC-19: every word the extension uses is there in German and English; the browser gets them as its messages', async () => {
    const sources = ['core.ts', 'messages.ts', 'popup.ts', 'picker.ts', 'area.ts', 'demo.ts'].map((name) => read(`extension/src/${name}`)).join('\n')
    const used = new Set([...sources.matchAll(/\bt\('([\w.]+)'/g)].map((match) => match[1]))
    for (const kind of ['15m', '1h', '6h', '1d', '7d']) used.add(`every.${kind}`)
    const german = flat(de.extension)
    const english = flat(en.extension)
    expect([...used].filter((key) => !(key in german))).toEqual([])
    expect([...used].filter((key) => !(key in english))).toEqual([])
    const manifest = JSON.parse(read('extension/manifest.json'))
    expect(manifest.default_locale).toBe('en')
    for (const name of JSON.stringify(manifest).match(/__MSG_(\w+)__/g) ?? []) expect(Object.keys(english).map((key) => key.replace(/\./g, '_'))).toContain(name.slice(6, -2))
    // The build writes them as the browser's messages: "setup.title" is "setup_title", a "$" is doubled.
    const built = messagesOf('de')
    expect(built.setup_title.message).toBe('Mit deinem nexmark verbinden')
    expect(Object.keys(built)).toHaveLength(Object.keys(german).length)
    expect(Object.keys(messagesOf('en'))).toEqual(Object.keys(built))
    expect(english.extDescription.length).toBeLessThanOrEqual(132)
    expect(german.extDescription.length).toBeLessThanOrEqual(132)
  })

  it('AC-18: no right to bookmarks or history; reading the tabs\' addresses is asked only when connecting', () => {
    const manifest = JSON.parse(read('extension/manifest.json'))
    const all = [...manifest.permissions, ...(manifest.optional_permissions ?? [])]
    expect(all).not.toContain('bookmarks')
    expect(all).not.toContain('history')
    expect(manifest.permissions).not.toContain('tabs')
    expect(manifest.optional_permissions).toEqual(['tabs'])
    expect(manifest.host_permissions).toBeUndefined()
    expect([...manifest.permissions].sort()).toEqual(['activeTab', 'alarms', 'contextMenus', 'scripting', 'storage'])
    expect(manifest.commands['pick-list'].suggested_key.default).toBe('Ctrl+Shift+S')
    expect(manifest.commands['pick-area'].suggested_key.default).toBe('Ctrl+Shift+B')
    // Prüfung 2, C2: pages may load only the bar of the area picker, which shows nothing without its run.
    expect(manifest.homepage_url).toBe('https://github.com/DerKezorm/nexmark')
    expect(manifest.web_accessible_resources).toEqual([{ resources: ['area.html', 'area.js', 'area.css'], matches: ['http://*/*', 'https://*/*'] }])
  })

  it('one code for Chrome, Edge and Firefox: the build adds what each browser wants to its manifest', () => {
    const chromium = manifestFor('chromium')
    expect(chromium.background).toEqual({ service_worker: 'background.js', type: 'module' })
    expect(chromium.browser_specific_settings).toBeUndefined()
    const firefox = manifestFor('firefox')
    expect(firefox.background).toEqual({ scripts: ['background.js'], type: 'module' })
    expect(firefox.browser_specific_settings?.gecko.id).toBe('{3f2f41ca-a566-4219-a24e-5bdaa3d0626d}')
    expect(firefox.browser_specific_settings?.gecko.data_collection_permissions).toEqual({ required: ['none'] })
    for (const manifest of [chromium, firefox]) expect(manifest.permissions).toEqual(['storage', 'contextMenus', 'activeTab', 'scripting', 'alarms'])
  })

  it('AC-7: the store texts say in English that a nexmark server of your own is needed and that it works without AI', () => {
    const listing = read('extension/store/listing.md')
    expect(listing).toContain('Requires your own nexmark server. nexmark is self-hosted.')
    expect(listing).toContain('Works without AI')
    expect(en.extension.extDescription).toContain('Requires your own nexmark server')
    expect(en.extension.extDescription).toContain('Works without AI')
    const image = read('extension/store/promo-marquee.svg')
    expect(image).toContain('Requires your own nexmark server.')
    expect(image).toContain('Works without AI.')
  })
})

// --- The demo (a change after the contract: the stores' reviewers have no server) --------------------------------------

describe('MARK-13 the demo', () => {
  /** Everything that could leave the browser; the demo must never call any of it (EC-20). */
  let net: string[]

  beforeEach(() => {
    net = []
    const record = (what: string) => (...args: unknown[]) => {
      net.push(`${what} ${String(args[0] ?? '')}`)
      throw new TypeError('no network in the demo')
    }
    vi.stubGlobal('fetch', vi.fn(record('fetch')))
    vi.stubGlobal('XMLHttpRequest', vi.fn(record('XMLHttpRequest')))
    vi.stubGlobal('WebSocket', vi.fn(record('WebSocket')))
    vi.stubGlobal('EventSource', vi.fn(record('EventSource')))
    Object.defineProperty(navigator, 'sendBeacon', { value: vi.fn(record('sendBeacon')), configurable: true })
  })

  /** No address outside the extension in what the popup or the picker shows: no image, no style, no link (EC-20). */
  function outside(root: ParentNode): string[] {
    const found: string[] = []
    for (const element of root.querySelectorAll('*')) {
      for (const attribute of element.attributes) {
        if (attribute.name === 'xmlns') continue
        if (/^(https?:)?\/\//i.test(attribute.value.trim()) || /url\(/i.test(attribute.value)) found.push(`${element.tagName} ${attribute.name}=${attribute.value}`)
      }
    }
    return found
  }

  const demo = async () => (await core.stored()).demo!
  const startDemo = () => view({ type: 'demoStart' })

  it('AC-21 AC-22 EC-20: "Demo ausprobieren" under connecting; the demo asks for no server, shows its hint, example lists and no "Trennen"', async () => {
    let root = await popup()
    await flush()
    expect(root.textContent).toContain('Ohne eigenen Server? Probier die Erweiterung mit Beispiellisten aus, die nur in diesem Browser liegen.')
    expect(q(root, 'try-demo')!.textContent).toBe('Demo ausprobieren')
    expect(q(root, 'demo-banner')).toBeNull()
    q(root, 'try-demo')!.click()
    await flush()
    // Only the right to read the tabs' addresses (for the symbol); no server, no host at all.
    expect(browser.granted).toEqual({ permissions: ['tabs'], origins: [] })
    expect(root.querySelector('[data-view="connected"]')).not.toBeNull()
    expect(q(root, 'demo-banner')!.textContent).toBe('Demo ohne Server: alles bleibt in diesem Browser.Demo beenden')
    expect(q(root, 'end-demo')!.textContent).toBe('Demo beenden')
    expect(root.querySelector('.who')!.textContent).toBe('DDemoBeispiel-Server')
    expect(root.querySelector('.pill')!.textContent).toBe('Demo')
    expect([...q(root, 'demo-lists')!.querySelectorAll('li')].map((row) => row.textContent)).toEqual(['Eingang1 Eintrag', 'Urlaub 20271 Eintrag', 'Wunschliste1 Eintrag', 'Küche neu · von Anna0 Einträge'])
    expect(q(root, 'target')!.textContent).toBe('zuletzt benutzte Liste')
    expect(q(root, 'disconnect')).toBeNull()
    expect(q(root, 'demo-down')!.closest('label')!.textContent).toBe('Server nicht erreichbar spielen')
    expect(browser.created).toEqual([])
    expect(browser.registered).toEqual([])
    expect(outside(root)).toEqual([])
    // The popup opened again on a page: the hint stands on top of the saved view too.
    document.body.replaceChildren()
    root = await popup()
    await flush()
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    expect(root.firstElementChild).toBe(q(root, 'demo-banner'))
    expect(outside(root)).toEqual([])
    expect(net).toEqual([])
  })

  it('AC-21 AC-5 EC-9 EC-20: the symbol knows the example pages; a click saves into the last used list, once; edit, move, remove', async () => {
    await startDemo()
    await core.showTab(5, 'https://example.com/')
    await core.showTab(6, 'https://example.org/')
    await core.showTab(7, 'https://nothing.example.net/')
    expect([browser.icons.get(5), browser.icons.get(6), browser.icons.get(7)]).toEqual(['icons/state-changed-16.png', 'icons/state-saved-16.png', 'icons/state-none-16.png'])
    const first = (await view({ type: 'open', tab: tab() })).value
    const twice = (await view({ type: 'open', tab: tab() })).value
    expect(first.view).toBe('saved')
    if (first.view !== 'saved') return
    expect(twice).toEqual(first)
    expect(first.answer.entry.list.name).toBe('Wunschliste')
    expect(first.answer.entry.title).toBe('Ferienhaus Seeblick')
    expect((await demo()).entries.filter((entry) => entry.url === tab().url)).toHaveLength(1)
    expect(browser.icons.get(1)).toBe('icons/state-saved-16.png')
    // The same page with other utm_ is the same entry (EC-5).
    const again = (await view({ type: 'save', target: { url: 'https://ferienhaus.example.com/seeblick?utm_source=mail', title: 'x' }, listId: 3 })).value
    expect(again.view === 'saved' && again.answer.state).toBe('already')
    // A changed example page opened in the popup counts as seen: the dot goes.
    browser.tabs.push({ id: 5, url: 'https://example.com/', title: 'Example Domain', active: false })
    const seen = (await view({ type: 'open', tab: browser.tabs.at(-1) })).value
    expect(seen.view === 'saved' && seen.answer.state).toBe('already')
    await flush()
    expect((await demo()).entries.find((entry) => entry.url === 'https://example.com/')!.changed).toBe(false)
    await core.showTab(5, 'https://example.com/')
    expect(browser.icons.get(5)).toBe('icons/state-saved-16.png')
    const id = first.answer.entry.id
    await send({ type: 'edit', entryId: id, fields: { title: 'Seeblick am Wald', note: 'Mit Steg', tags: ['Juli'] } })
    await send({ type: 'move', entryId: id, listId: 2 })
    const kept = (await demo()).entries.find((entry) => entry.id === id)!
    expect([kept.own_title, kept.note, kept.tags, kept.list]).toEqual(['Seeblick am Wald', 'Mit Steg', ['Juli'], 2])
    expect((await demo()).recent[0]).toBe(2)
    await send({ type: 'remove', entryId: id })
    expect((await demo()).entries.some((entry) => entry.id === id)).toBe(false)
    expect(browser.icons.get(1)).toBe('icons/state-none-16.png')
    expect(net).toEqual([])
  })

  it('AC-21 AC-3 AC-12 AC-13: the list choice in the demo, with the shared example list and a new list', async () => {
    await startDemo()
    const picking = (await view({ type: 'open', mode: 'pick', tab: tab() })).value
    expect(picking.view).toBe('pick')
    if (picking.view !== 'pick') return
    expect(picking.lists.map((row) => [row.name || 'Eingang', row.owner])).toEqual([['Eingang', null], ['Urlaub 2027', null], ['Wunschliste', null], ['Küche neu', 'Anna']])
    const made = (await view({ type: 'createList', name: 'Ideen', target: picking.target })).value
    expect(made.view === 'saved' && made.answer.entry.list.name).toBe('Ideen')
    expect(((await send({ type: 'createList', name: 'wunschliste', target: picking.target })) as { ok: false; problem: string }).problem).toBe('Eine Liste mit diesem Namen gibt es schon.')
    const root = await popup()
    await flush()
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    expect(net).toEqual([])
  })

  it('AC-21 AC-4: a link saved per right click lands in the demo, the tab stays closed', async () => {
    await startDemo()
    expect(browser.menus.map((item) => item.title)).toEqual(['In nexmark speichern', 'Wunschliste', 'Eingang', 'Liste wählen …'])
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    await core.menuClicked({ menuItemId: 'nm-link-inbox', linkUrl: 'https://haus.example.com/schilfblick', linkText: 'Haus Schilfblick' }, tab())
    expect((await demo()).entries.at(-1)).toMatchObject({ url: 'https://haus.example.com/schilfblick', list: 1, title: 'Haus Schilfblick' })
    expect(browser.badges.get(1)).toBe('✓')
    expect(browser.created).toEqual([])
    expect(net).toEqual([])
  })

  it('AC-21 AC-6: "Wächter einrichten" starts the area picker on the page; the demo names the price block and keeps the watcher', async () => {
    await startDemo()
    let root = await popup()
    await flush()
    expect(q(root, 'open-entry')).toBeNull()
    q(root, 'set-up-watcher')!.click()
    await flush()
    expect(browser.created).toEqual([])
    expect(browser.injected).toEqual([{ tabId: 1, files: ['picker.js'] }])
    const started = browser.sentToTabs.at(-1)!.message as { type: string; run: string }
    expect(started.type).toBe('nm-area-start')
    // The picker on a page and its bar, talking to the background as in the browser.
    document.body.innerHTML = '<main><h1>Kaffeemaschine Barista 3</h1><div id="price"><b>349,00 €</b></div></main>'
    const page = runPicker(started.run, (message) => handle(message as Message, { tab: { id: 1 } }))
    await page.pickElement(document.querySelector('#price b')!)
    await flush()
    expect(page.shadow.querySelector('iframe')!.getAttribute('src')).toBe(`chrome-extension://nexmark-test/area.html#${started.run}`)
    const frame = document.createElement('div')
    document.body.append(frame)
    await startBar(started.run, frame, (message) => handle(message, {}))
    await flush()
    const $ = (testId: string) => frame.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
    expect($('area-picked')!.textContent).toContain('gewählt: Preisblock „349,00 €“')
    expect($('area-picked')!.textContent).toContain('Wunschliste')
    expect(outside(page.shadow)).toEqual([])
    expect(outside(frame)).toEqual([])
    $('area-watch')!.click()
    await flush()
    expect($('area-done')!.textContent).toBe('Wird beobachtet.')
    page.stop()
    // The page was saved in the demo already: the watcher hangs at that entry.
    const watched = (await demo()).entries.find((entry) => entry.url === tab().url)!
    expect(watched.watchers).toContainEqual({ kind: 'price', every: '6h', area: { selector: '#price > b:nth-of-type(1)', name: 'Preisblock' } })
    document.body.replaceChildren()
    root = await popup()
    await flush()
    expect(outside(root)).toEqual([])
    expect(net).toEqual([])
  })

  it('AC-24 EC-20: "Server nicht erreichbar spielen" queues like a server away; without it the pages go into the example lists', async () => {
    await startDemo()
    let root = await popup({ id: 3, url: 'chrome://newtab/', title: 'Neuer Tab' })
    await flush()
    expect(q(root, 'blocked')!.querySelector('button')).toBeNull()
    const box = q(root, 'demo-down') as HTMLInputElement
    box.checked = true
    box.dispatchEvent(new Event('change'))
    await flush()
    expect((await demo()).down).toBe(true)
    expect((q(root, 'demo-down') as HTMLInputElement).checked).toBe(true)
    document.body.replaceChildren()
    root = await popup({ id: 4, url: 'https://faehre.example.net/fahrplan', title: 'Fähre Fahrplan' })
    await flush()
    expect(root.querySelector('[data-view="offline"]')).not.toBeNull()
    expect(root.textContent).toContain('nexmark ist gerade nicht erreichbar')
    expect(root.textContent).toContain('Sobald Beispiel-Server wieder antwortet, wird sie in Wunschliste gespeichert.')
    expect(root.textContent).toContain('Vorgemerkt (1)')
    expect(q(root, 'demo-banner')).not.toBeNull()
    expect(browser.badges.get(undefined)).toBe('1')
    q(root, 'retry')!.click()
    await flush()
    expect(root.textContent).toContain('nexmark antwortet noch nicht.')
    const info = (await send({ type: 'demoDown', down: false })) as { ok: true; value: core.ConnectedInfo }
    expect(info.value.demo?.down).toBe(false)
    expect((await core.stored()).queue).toEqual([])
    expect((await demo()).entries.some((entry) => entry.url === 'https://faehre.example.net/fahrplan' && entry.list === 3)).toBe(true)
    expect(browser.badges.get(undefined)).toBe('')
    expect(net).toEqual([])
  })

  it('EC-22: the demo survives a restart of the browser; no bridge, no alarm sends anything out', async () => {
    await startDemo()
    await view({ type: 'open', tab: tab() })
    core.forgetMemory()
    useApi(browser.api())
    await core.started()
    await core.alarmRang('nm-sync')
    expect((await core.stored()).server).toBe(DEMO_SERVER)
    expect(browser.registered).toEqual([])
    await core.showTab(1, tab().url)
    expect(browser.icons.get(1)).toBe('icons/state-saved-16.png')
    const root = await popup()
    await flush()
    expect(q(root, 'demo-banner')).not.toBeNull()
    expect(net).toEqual([])
  })

  it('AC-23 EC-21 EC-23: "Demo beenden" leaves nothing of the demo; pages waiting from before come back; then connecting as usual', async () => {
    // Pages left from an earlier server ("Anderen Server eintragen"): they wait for the next one.
    vi.stubGlobal('fetch', vi.fn(nexmark.fetch))
    await connected()
    nexmark.up = false
    await view({ type: 'open', tab: tab() })
    await send({ type: 'otherServer' })
    const before = (await core.stored()).queue!
    expect(before).toHaveLength(1)
    vi.stubGlobal('fetch', vi.fn(() => { net.push('fetch'); throw new TypeError('no network in the demo') }))
    await startDemo()
    expect((await core.stored()).queue).toEqual([])
    await view({ type: 'save', target: { url: 'https://demo-only.example.com/a', title: 'Nur Demo' }, listId: null })
    await core.alarmRang('nm-retry')
    let root = await popup()
    await flush()
    q(root, 'end-demo')!.click()
    await flush()
    expect(root.querySelector('[data-view="setup"]')).not.toBeNull()
    expect(q(root, 'demo-banner')).toBeNull()
    const kept = await core.stored()
    expect([kept.demo, kept.token, kept.server, kept.state, kept.saved, kept.queueBeforeDemo]).toEqual([undefined, undefined, undefined, undefined, undefined, undefined])
    expect(kept.queue).toEqual(before)
    await core.showTab(5, 'https://example.com/')
    expect(browser.icons.get(5)).toBe('icons/state-none-16.png')
    expect(net).toEqual([])
    // Connecting as usual afterwards: the server learns nothing of the demo, the symbol shows the real account only.
    nexmark.up = true
    nexmark.revoked = false
    vi.stubGlobal('fetch', vi.fn(nexmark.fetch))
    nexmark.calls = []
    await send({ type: 'connect', server: 'nexmark.example.com' })
    const pending = (await browser.session.get('pending')).pending as { state: string }
    await core.tabChanged(101, `${SERVER}/extension/connected?code=the-code&state=${pending.state}`)
    const sent = JSON.stringify(nexmark.calls)
    for (const word of ['demo-only', 'example.com/"', 'wikipedia', 'Wunschliste', 'Nur Demo']) expect([word, sent.includes(word)]).toEqual([word, false])
    expect(nexmark.entries.map((entry) => entry.url)).toEqual([tab().url])
    await core.showTab(5, 'https://example.com/')
    expect(browser.icons.get(5)).toBe('icons/state-none-16.png')
    document.body.replaceChildren()
    root = await popup()
    await flush()
    expect(q(root, 'demo-banner')).toBeNull()
  })

  it('AC-21: the demo reads prices as nexmark does, small: currency before or after, thousands, cents', () => {
    expect(priceOf('Jetzt nur 349,00 € statt 399 €')).toEqual({ value: 349, currency: 'EUR', text: '349,00 €' })
    expect(priceOf('$1,299.99 today')).toEqual({ value: 1299.99, currency: 'USD', text: '$1,299.99' })
    expect(priceOf('1.299,- EUR')?.value).toBe(1299)
    expect(priceOf('CHF 12.50')).toEqual({ value: 12.5, currency: 'CHF', text: 'CHF 12.50' })
    expect(priceOf('Auf Lager')).toBeNull()
  })

  it('AC-25: the store texts tell the reviewers of all three stores to use "Try demo"', () => {
    const listing = read('extension/store/listing.md')
    expect(listing).toContain('nexmark is self-hosted. To test without a server, choose "Try demo"')
    expect(listing).toMatch(/Notes for the reviewers[\s\S]*Chrome Web Store[\s\S]*Microsoft Edge Add-ons[\s\S]*Firefox Add-ons/)
    expect(en.extension.demo.try).toBe('Try demo')
    expect(de.extension.demo.try).toBe('Demo ausprobieren')
  })
})

describe('MARK-2 the colour of a list in the extension (finding T9)', () => {
  it('MARK-2 AC-18, EC-15: the swatch knows the palette of the page, an own #rrggbb, the keys from before T9 and no colour', () => {
    expect(LIST_COLORS).toEqual(Object.fromEntries(PALETTE.map((color) => [color.key, color.hex])))
    expect(listColor('sky')).toBe('#38bdf8')
    expect(listColor('#1E3A8A')).toBe('#1e3a8a')
    expect(listColor('amber')).toBe('#f2c14e')
    expect(listColor('grey')).toBe('#9a9aa8')
    expect(listColor('grey', true)).toBe('var(--muted)')
    expect(listColor('')).toBe('var(--muted)')
    expect(listColor('#fff')).toBe('var(--muted)')
    expect(listColor(undefined)).toBe('var(--muted)')
  })
})

// --- MARK-25 all tabs of the window ---------------------------------------------------------------------------------

describe('MARK-25 save all tabs', () => {
  /** A window with web pages, a browser page, a store, the same page twice and a tab of another window. */
  function window1(): void {
    browser.tabs = [
      { id: 1, url: 'chrome://newtab/', title: 'Neuer Tab', active: true, windowId: 1 },
      { id: 2, url: 'https://ferienhaus.example.com/seeblick?utm_source=news', title: 'Ferienhaus Seeblick', active: false, windowId: 1 },
      { id: 3, url: 'https://bahn.example.com/fahrplan', title: 'Fahrplan', active: false, windowId: 1 },
      { id: 4, url: 'https://ferienhaus.example.com/seeblick', title: 'Ferienhaus (doppelt)', active: false, windowId: 1 },
      { id: 5, url: 'https://chromewebstore.google.com/detail/x', title: 'Store', active: false, windowId: 1 },
      { id: 6, url: 'https://anderes-fenster.example.com/', title: 'Anderes Fenster', active: false, windowId: 2 },
    ]
  }

  const saveCalls = () => nexmark.calls.filter((call) => call.path === '/api/extension/save-tabs')

  it('AC-1 AC-2: "Alle Tabs speichern …" asks for the right to read the tabs only now; n tabs, the list choice, "n Tabs speichern"', async () => {
    window1()
    nexmark.recent = [2]
    await connected()
    browser.granted = { permissions: [], origins: [] }
    const root = await popup()
    expect(q(root, 'all-tabs')!.textContent).toBe('Alle Tabs speichern …')
    expect(browser.granted.permissions).toEqual([])
    q(root, 'all-tabs')!.click()
    await flush()
    expect(browser.granted).toEqual({ permissions: ['tabs'], origins: [] })
    expect(root.querySelector('[data-view="tabs"]')).not.toBeNull()
    expect(q(root, 'tabs-count')!.textContent).toBe('2 Tabs in diesem Fenster')
    expect(q(root, 'tabs-most')).toBeNull()
    expect([...root.querySelectorAll('.group')].map((group) => group.textContent)).toEqual(['Zuletzt benutzt', 'Alle Listen'])
    const rows = [...root.querySelectorAll<HTMLElement>('[data-testid="tabs-choice"]')]
    expect(rows.map((row) => row.querySelector('.name')!.textContent)).toEqual(['Urlaub 2027', 'Eingang', 'Wunschliste', 'Küche neu'])
    expect(rows[0].getAttribute('aria-selected')).toBe('true')
    expect(q(root, 'tabs-save')!.textContent).toBe('2 Tabs speichern')
    // Nothing goes to nexmark before the click.
    expect(saveCalls()).toEqual([])
  })

  it('AC-3: each tab saved with its title into the chosen list; "k gespeichert, m schon in der Liste", what was not saved and why', async () => {
    window1()
    browser.tabs.push({ id: 7, url: 'https://kaputt.example.com/', title: 'Kaputt', active: false, windowId: 1 })
    await connected()
    await core.save({ url: 'https://bahn.example.com/fahrplan', title: 'Fahrplan' }, 3)
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    root.querySelector<HTMLElement>('[data-testid="tabs-choice"][data-list="3"]')!.click()
    expect(q(root, 'tabs-save')!.textContent).toBe('3 Tabs speichern')
    q(root, 'tabs-save')!.click()
    await flush()
    expect(saveCalls()).toHaveLength(1)
    expect(saveCalls()[0].body).toMatchObject({ list_id: 3, tabs: [
      { url: 'https://ferienhaus.example.com/seeblick?utm_source=news', title: 'Ferienhaus Seeblick' },
      { url: 'https://bahn.example.com/fahrplan', title: 'Fahrplan' },
      { url: 'https://kaputt.example.com/', title: 'Kaputt' },
    ] })
    expect(root.querySelector('[data-view="tabs-done"]')).not.toBeNull()
    expect(root.querySelector('.saved-in')!.textContent).toBe('Gespeichert in Wunschliste')
    expect(q(root, 'tabs-result')!.textContent).toBe('1 gespeichert, 1 schon in der Liste')
    expect(q(root, 'tabs-failed')!.textContent).toBe('1 nicht gespeichertKaputt · Das ist keine Webadresse, sie lässt sich nicht speichern.')
    expect(nexmark.entries.filter((entry) => entry.list === 3).map((entry) => entry.title)).toEqual(['Fahrplan', 'Ferienhaus Seeblick'])
    // The symbol knows the saved pages at once.
    expect((await core.stored()).saved!.items.some(([key]) => key === urlKey('https://ferienhaus.example.com/seeblick'))).toBe(true)
    q(root, 'done')!.click()
    await flush()
    expect(window.close).toHaveBeenCalled()
  })

  it('AC-2 AC-12: "+ Neue Liste" in the choice makes the list, then saves the tabs into it; also from the saved view', async () => {
    window1()
    browser.tabs[0] = { id: 1, url: 'https://wetter.example.com/', title: 'Wetter', active: true, windowId: 1 }
    await connected()
    const root = await popup()
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    q(root, 'all-tabs')!.click()
    await flush()
    expect(q(root, 'tabs-count')!.textContent).toBe('3 Tabs in diesem Fenster')
    const search = q(root, 'tabs-search') as HTMLInputElement
    search.value = 'Reise Juli'
    search.dispatchEvent(new Event('input'))
    expect(q(root, 'tabs-new-list')!.getAttribute('aria-selected')).toBe('true')
    q(root, 'tabs-save')!.click()
    await flush()
    const made = nexmark.lists.find((row) => row.name === 'Reise Juli')!
    expect(saveCalls()[0].body).toMatchObject({ list_id: made.id })
    expect(q(root, 'tabs-result')!.textContent).toBe('3 gespeichert, 0 schon in der Liste')
  })

  it('AC-4: "Nicht erlauben": the popup says nexmark cannot save the tabs without that right; nothing is sent', async () => {
    window1()
    await connected()
    browser.denies = true
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    expect(root.querySelector('[data-view="tabs-denied"]')).not.toBeNull()
    expect(q(root, 'problem')!.textContent).toBe('Ohne das Recht, die Tabs zu lesen, kann nexmark sie nicht speichern.')
    expect(saveCalls()).toEqual([])
    browser.denies = false
    q(root, 'tabs-again')!.click()
    await flush()
    expect(root.querySelector('[data-view="tabs"]')).not.toBeNull()
  })

  it('EC-2: no web page in the window: said, and the button stays off', async () => {
    browser.tabs = [{ id: 1, url: 'chrome://newtab/', title: 'Neuer Tab', active: true, windowId: 1 }, { id: 2, url: 'about:blank', title: '', active: false, windowId: 1 }]
    await connected()
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    expect(q(root, 'tabs-none')!.textContent).toBe('In diesem Fenster ist keine Webseite offen.')
    expect((q(root, 'tabs-save') as HTMLButtonElement).disabled).toBe(true)
    q(root, 'tabs-save')!.click()
    await flush()
    expect(saveCalls()).toEqual([])
  })

  it('EC-3: at most 100 at once; the hint says so and only the first 100 go to nexmark', async () => {
    browser.tabs = [{ id: 1, url: 'chrome://newtab/', title: '', active: true, windowId: 1 }, ...Array.from({ length: 120 }, (_, n) => ({ id: 10 + n, url: `https://example.com/seite-${n}`, title: `Seite ${n}`, active: false, windowId: 1 }))]
    expect(core.TABS_MOST).toBe(100)
    await connected()
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    expect(q(root, 'tabs-count')!.textContent).toBe('120 Tabs in diesem Fenster')
    expect(q(root, 'tabs-most')!.textContent).toBe('Höchstens 100 auf einmal. Gespeichert werden die ersten 100.')
    expect(q(root, 'tabs-save')!.textContent).toBe('100 Tabs speichern')
    q(root, 'tabs-save')!.click()
    await flush()
    expect((saveCalls()[0].body as { tabs: unknown[] }).tabs).toHaveLength(100)
    expect(q(root, 'tabs-result')!.textContent).toBe('100 gespeichert, 0 schon in der Liste')
  })

  it('EC-4: a list gone or without the right to edit is said like a single save; nothing saved, not into the inbox', async () => {
    window1()
    await connected()
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    root.querySelector<HTMLElement>('[data-testid="tabs-choice"][data-list="3"]')!.click()
    nexmark.gone.add(3)
    q(root, 'tabs-save')!.click()
    await flush()
    expect(q(root, 'problem')!.textContent).toBe('Diese Liste gibt es nicht mehr.')
    expect(root.querySelector('[data-view="tabs"]')).not.toBeNull()
    expect(nexmark.entries).toEqual([])
    expect((await core.stored()).queue ?? []).toEqual([])
    expect((q(root, 'tabs-save') as HTMLButtonElement).disabled).toBe(false)
  })

  it('EC-1: nexmark does not answer: every page waits in the queue with its list and is sent once it answers', async () => {
    window1()
    await connected()
    nexmark.up = false
    const offline = (await view({ type: 'saveTabs', pages: core.tabPages(browser.tabs.filter((tab) => tab.windowId === 1)), listId: 2 })).value
    expect(offline.view).toBe('offline')
    if (offline.view !== 'offline') return
    expect(offline.list).toBe('Urlaub 2027')
    expect(offline.queued.map((item) => [item.url, item.list_id])).toEqual([
      ['https://ferienhaus.example.com/seeblick?utm_source=news', 2],
      ['https://bahn.example.com/fahrplan', 2],
    ])
    nexmark.up = true
    await core.alarmRang('nm-retry')
    expect(nexmark.entries.map((entry) => [entry.url, entry.list])).toEqual([
      ['https://ferienhaus.example.com/seeblick?utm_source=news', 2],
      ['https://bahn.example.com/fahrplan', 2],
    ])
  })

  it('EC-7: a double click creates nothing twice: the second click gets the first answer', async () => {
    window1()
    await connected()
    const pages = core.tabPages(browser.tabs.filter((tab) => tab.windowId === 1))
    const [first, second] = await Promise.all([view({ type: 'saveTabs', pages, listId: 2 }), view({ type: 'saveTabs', pages, listId: 2 })])
    expect(first.value).toEqual(second.value)
    expect(saveCalls()).toHaveLength(1)
    expect(nexmark.entries).toHaveLength(2)
    // In the popup: the button is off while it saves.
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    const button = q(root, 'tabs-save') as HTMLButtonElement
    button.click()
    expect(button.disabled).toBe(true)
    button.click()
    await flush()
    expect(saveCalls().length).toBeLessThanOrEqual(2)
  })

  it('AC-2 EC-5: the pages that count: web pages once each, home-network addresses too; browser pages and stores not', () => {
    window1()
    browser.tabs.push({ id: 8, url: 'http://192.168.1.10:8123/lovelace', title: 'Home Assistant', active: false, windowId: 1 })
    expect(core.tabPages(browser.tabs).map((page) => page.title)).toEqual(['Ferienhaus Seeblick', 'Fahrplan', 'Anderes Fenster', 'Home Assistant'])
  })

  it('AC-5: the demo saves all tabs into its example lists, without any network', async () => {
    window1()
    const net: string[] = []
    vi.stubGlobal('fetch', vi.fn((...args: unknown[]) => {
      net.push(String(args[0]))
      throw new TypeError('no network in the demo')
    }))
    await send({ type: 'demoStart' })
    const root = await popup()
    q(root, 'all-tabs')!.click()
    await flush()
    expect(root.querySelector('[data-view="tabs"]')).not.toBeNull()
    const lists = (await core.stored()).demo!.lists
    const target = lists.find((row) => !row.inbox)!
    root.querySelector<HTMLElement>(`[data-testid="tabs-choice"][data-list="${target.id}"]`)!.click()
    q(root, 'tabs-save')!.click()
    await flush()
    expect(q(root, 'tabs-result')!.textContent).toBe('2 gespeichert, 0 schon in der Liste')
    const demo = (await core.stored()).demo!
    expect(demo.entries.filter((entry) => entry.list === target.id).map((entry) => entry.title)).toEqual(expect.arrayContaining(['Ferienhaus Seeblick', 'Fahrplan']))
    expect(net).toEqual([])
  })
})

describe('MARK-30 the feed of the page', () => {
  function feedLinks(...links: { href: string; type?: string; title?: string; rel?: string }[]): void {
    for (const link of links) {
      const element = document.createElement('link')
      element.rel = link.rel ?? 'alternate'
      element.type = link.type ?? 'application/rss+xml'
      element.href = link.href
      if (link.title) element.title = link.title
      element.dataset.feedTest = '1'
      document.head.append(element)
    }
  }

  afterEach(() => {
    for (const element of document.head.querySelectorAll('[data-feed-test]')) element.remove()
  })

  const POST = { id: 9, url: 'https://blog.example.com/eintrag', title: 'Ein Eintrag' }

  async function choose(root: HTMLElement, testId: string, value: string): Promise<void> {
    const select = q(root, testId) as HTMLSelectElement
    select.value = value
    select.dispatchEvent(new Event('change'))
    await flush()
  }

  it('AC-7: a page naming feeds offers "Feed dieser Seite abonnieren …"; the view checks it, offers the lists and beats, subscribes', async () => {
    feedLinks({ href: 'https://blog.example.com/feed.xml', title: 'Bastelblog' }, { href: '/atom.xml', type: 'application/atom+xml', title: 'Atom' })
    nexmark.recent = [2]
    await connected()
    const root = await popup(POST)
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    expect(q(root, 'feed-offer')!.textContent).toBe('Feed dieser Seite abonnieren …')
    // Nothing goes to nexmark about feeds before the click.
    expect(nexmark.feedChecks).toEqual([])
    q(root, 'feed-offer')!.click()
    await flush()
    expect(root.querySelector('[data-view="feed"]')).not.toBeNull()
    expect([...(q(root, 'feed-choice') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Bastelblog', 'Atom'])
    expect(nexmark.feedChecks).toEqual(['https://blog.example.com/feed.xml'])
    expect(q(root, 'feed-found')!.textContent).toBe('„Bastelblog“ mit 7 Artikeln')
    expect((q(root, 'feed-name') as HTMLInputElement).value).toBe('Bastelblog')
    expect([...(q(root, 'feed-list') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Eingang', 'Urlaub 2027', 'Wunschliste', 'Küche neu · von Anna'])
    expect((q(root, 'feed-list') as HTMLSelectElement).value).toBe('2')
    expect([...(q(root, 'feed-every') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Stündlich', 'Alle 6 Stunden', 'Täglich'])
    expect((q(root, 'feed-every') as HTMLSelectElement).value).toBe('6')
    // The second feed of the page: a relative address, resolved at the page.
    await choose(root, 'feed-choice', '1')
    expect(nexmark.feedChecks.at(-1)).toMatch(/^https?:\/\/[^/]+\/atom\.xml$/)
    expect(q(root, 'feed-found')!.textContent).toBe('„Bastelblog (Atom)“ mit 7 Artikeln')
    await choose(root, 'feed-choice', '0')
    await choose(root, 'feed-list', '3')
    await choose(root, 'feed-every', '24')
    ;(q(root, 'feed-subscribe') as HTMLButtonElement).click()
    await flush()
    expect(nexmark.feeds).toEqual([{ url: 'https://blog.example.com/feed.xml', list_id: 3, every: 24, name: 'Bastelblog' }])
    expect(root.querySelector('[data-view="feed-done"]')).not.toBeNull()
    expect(q(root, 'feed-done')!.textContent).toBe('„Bastelblog“ abonniert, neue Artikel kommen in Wunschliste')
    expect(nexmark.calls.filter((call) => call.path.startsWith('/api/feeds')).every((call) => call.auth === `Bearer ${nexmark.token}`)).toBe(true)
  })

  it('AC-7: no offer on a page without a feed, with only other links, with a script address, or where the browser keeps the extension out', async () => {
    await connected()
    let root = await popup(POST)
    expect(root.querySelector('[data-view="saved"]')).not.toBeNull()
    expect(q(root, 'feed-offer')).toBeNull()
    root.remove()
    feedLinks({ href: 'https://blog.example.com/style.css', rel: 'stylesheet', type: 'text/css' }, { href: 'https://blog.example.com/en', type: 'text/html' }, { href: 'https://blog.example.com/preload.xml', rel: 'preload' }, { href: 'javascript:alert(1)' })
    root = await popup()
    expect(q(root, 'feed-offer')).toBeNull()
    root.remove()
    feedLinks({ href: 'https://blog.example.com/feed.xml' })
    expect(await core.pageFeeds(9)).toEqual([{ url: 'https://blog.example.com/feed.xml', title: '' }])
    browser.scriptFails = true
    expect(await core.pageFeeds(9)).toEqual([])
    root = await popup()
    expect(q(root, 'feed-offer')).toBeNull()
    expect(nexmark.feedChecks).toEqual([])
  })

  it('AC-1 AC-7: a feed that is none, or one already subscribed, says why and subscribes nothing', async () => {
    feedLinks({ href: 'https://blog.example.com/kein-feed.xml' })
    await connected()
    let root = await popup(POST)
    q(root, 'feed-offer')!.click()
    await flush()
    expect(q(root, 'problem')!.textContent).toBe('Unter dieser Adresse ist kein gültiger Feed.')
    expect((q(root, 'feed-subscribe') as HTMLButtonElement).disabled).toBe(true)
    root.remove()
    for (const element of document.head.querySelectorAll('[data-feed-test]')) element.remove()
    feedLinks({ href: 'https://blog.example.com/feed.xml' })
    nexmark.feeds.push({ url: 'https://blog.example.com/feed.xml', list_id: 1, every: 6, name: 'x' })
    root = await popup()
    q(root, 'feed-offer')!.click()
    await flush()
    ;(q(root, 'feed-subscribe') as HTMLButtonElement).click()
    await flush()
    expect(q(root, 'problem')!.textContent).toBe('Diesen Feed hast du schon abonniert.')
    expect(root.querySelector('[data-view="feed"]')).not.toBeNull()
  })

  describe('in the demo', () => {
    let net: string[]
    beforeEach(() => {
      net = []
      vi.stubGlobal('fetch', vi.fn((...args: unknown[]) => {
        net.push(String(args[0]))
        throw new TypeError('no network in the demo')
      }))
    })

    it('AC-7: the demo offers its example feed on any page, subscribes it without the network and puts its articles in the list', async () => {
      await view({ type: 'demoStart' })
      const root = await popup({ id: 9, url: 'https://ohne-feed.example.net/', title: 'Ohne Feed' })
      q(root, 'feed-offer')!.click()
      await flush()
      expect(q(root, 'feed-choice')).toBeNull()
      expect(q(root, 'feed-found')!.textContent).toBe('„Beispiel-Blog“ mit 12 Artikeln')
      await choose(root, 'feed-list', '2')
      await core.syncSaved()
      ;(q(root, 'feed-subscribe') as HTMLButtonElement).click()
      await flush()
      expect(q(root, 'feed-done')!.textContent).toBe('„Beispiel-Blog“ abonniert, neue Artikel kommen in Urlaub 2027')
      const data = (await core.stored()).demo!
      expect(data.feeds).toMatchObject([{ url: 'https://example.com/feed.xml', name: 'Beispiel-Blog', list: 2, every: 6 }])
      expect(data.entries.filter((entry) => entry.url.startsWith('https://example.com/blog/')).map((entry) => [entry.title, entry.list])).toEqual([
        ['Beispiel-Artikel 1', 2], ['Beispiel-Artikel 2', 2], ['Beispiel-Artikel 3', 2]])
      // The symbol knows them as saved.
      await core.syncSaved()
      expect((await core.stored()).saved!.items.some(([key]) => key === urlKey('https://example.com/blog/1'))).toBe(true)
      expect(net).toEqual([])
    })

    it('AC-7: a page with its own feed shows that one in the demo, checked by the demo, never fetched', async () => {
      feedLinks({ href: 'https://blog.example.com/feed.xml', title: 'Bastelblog' })
      await view({ type: 'demoStart' })
      const root = await popup(POST)
      q(root, 'feed-offer')!.click()
      await flush()
      expect(q(root, 'feed-found')!.textContent).toBe('„blog.example.com“ mit 10 Artikeln')
      expect((q(root, 'feed-name') as HTMLInputElement).value).toBe('Bastelblog')
      ;(q(root, 'feed-subscribe') as HTMLButtonElement).click()
      await flush()
      expect(root.querySelector('[data-view="feed-done"]')).not.toBeNull()
      expect(net).toEqual([])
    })
  })
})
