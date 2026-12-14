// @vitest-environment jsdom
/**
 * MARK-32 Seite aus dem Browser, the extension's part (`extension/src`): against a stand-in for the browser's extension
 * interface and a stand-in nexmark, the box "Bildschirmfoto und Seite mitschicken" and its preset (AC-1, AC-3), never
 * without a click (AC-2), "Neue Fassung aus dem Browser" (AC-4), the limits (AC-8), the demo without network (AC-12),
 * fields emptied in the browser (EC-2), pages the browser keeps the extension out of (EC-3), "Nochmal senden" (EC-4),
 * nothing queued (EC-6), the hint for lists others see (EC-7), too many (EC-9) and an older server (EC-11).
 */
vi.hoisted(() => ((globalThis as { __nexmarkTest?: boolean }).__nexmarkTest = true))

import { useApi, type Api, type MenuItem, type Tab } from '../../extension/src/browser'
import * as core from '../../extension/src/core'
import { THUMB_MOST } from '../../extension/src/demo'
import { useTexts } from '../../extension/src/i18n'
import { handle, type Message } from '../../extension/src/messages'
import { megabytes, start } from '../../extension/src/popup'
import { pageSnapshot } from '../../extension/src/snapshot'
import type { ListRow } from '../../extension/src/server'
import { urlKey } from '../../extension/src/urlkey'
import de from './i18n/de.json'
import en from './i18n/en.json'

const SERVER = 'https://nexmark.example.com'
const PAGE = 'https://shop.example.com/konto/bestellung/4711'

function flat(tree: Record<string, unknown>, prefix = ''): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(tree)) {
    if (value && typeof value === 'object') Object.assign(out, flat(value as Record<string, unknown>, `${prefix}${key}.`))
    else out[prefix + key] = String(value)
  }
  return out
}
const GERMAN: Record<string, string> = { ...flat(de.extension), __language: 'de' }

class Area {
  data: Record<string, unknown> = {}
  async get(keys?: string | string[] | null) {
    if (keys === null || keys === undefined) return { ...this.data }
    const out: Record<string, unknown> = {}
    for (const key of Array.isArray(keys) ? keys : [keys]) if (key in this.data) out[key] = this.data[key]
    return out
  }
  async set(items: Record<string, unknown>) {
    for (const [key, value] of Object.entries(items)) {
      if (value === undefined) delete this.data[key]
      else this.data[key] = JSON.parse(JSON.stringify(value))
    }
  }
  async remove(keys: string | string[]) {
    for (const key of Array.isArray(keys) ? keys : [keys]) delete this.data[key]
  }
}

const listeners = () => ({ fns: [] as ((...args: unknown[]) => unknown)[], addListener(fn: (...args: unknown[]) => unknown) { this.fns.push(fn) } })

/** A JPEG as ``captureVisibleTab`` gives it, ``size`` bytes. */
function jpegUrl(size = 2000): string {
  return 'data:image/jpeg;base64,' + btoa('\xff\xd8\xff' + 'x'.repeat(size - 3))
}

class FakeBrowser {
  local = new Area()
  session = new Area()
  tabs: Tab[] = [{ id: 1, url: PAGE, title: 'Meine Bestellung', active: true, windowId: 1 }]
  menus: MenuItem[] = []
  /** What the page asked of the browser: every screenshot and every function run in the page. */
  shots = 0
  scripts = 0
  shotSize = 2000
  /** A page the browser keeps the extension out of (EC-3). */
  closed = false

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
        query: async (info: { active?: boolean }) => self.tabs.filter((tab) => (info.active ? tab.active : true)),
        get: async (tabId: number) => {
          const found = self.tabs.find((tab) => tab.id === tabId)
          if (!found) throw new Error('No tab')
          return found
        },
        create: async ({ url }: { url: string }) => ({ id: 99, url }),
        update: async (tabId: number) => self.tabs.find((tab) => tab.id === tabId)!,
        remove: async () => undefined,
        sendMessage: async () => undefined,
        captureVisibleTab: async () => {
          self.shots++
          if (self.closed) throw new Error('Cannot access contents of the page')
          return jpegUrl(self.shotSize)
        },
        onUpdated: listeners(),
        onActivated: listeners(),
        onRemoved: listeners(),
      },
      windows: { create: async () => undefined, update: async () => undefined },
      action: {
        setIcon: async () => undefined,
        setBadgeText: async () => undefined,
        setBadgeBackgroundColor: async () => undefined,
        setTitle: async () => undefined,
        openPopup: async () => undefined,
      },
      contextMenus: { create: (item: MenuItem) => self.menus.push(item), update: () => undefined, removeAll: async () => void (self.menus = []), onClicked: listeners() },
      commands: { getAll: async () => [{ name: 'pick-list', shortcut: 'Ctrl+Shift+S' }], onCommand: listeners() },
      alarms: { create: () => undefined, clear: async () => true, onAlarm: listeners() },
      permissions: { contains: async () => true, request: async () => true, remove: async () => true, onAdded: listeners() },
      scripting: {
        executeScript: async ({ func }: { func?: () => unknown }) => {
          if (!func) return undefined
          // Only the page itself counts here; the feeds of the page (MARK-30) ask for something else.
          if (func.name === 'pageSnapshot') self.scripts++
          if (self.closed) throw new Error('Cannot access contents of the page')
          return [{ frameId: 0, result: func() }]
        },
        registerContentScripts: async () => undefined,
        unregisterContentScripts: async () => undefined,
        getRegisteredContentScripts: async () => [],
      },
      i18n: { getMessage: () => '', getUILanguage: () => 'de' },
    } as unknown as Api
  }
}

function blobText(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(blob)
  })
}

type Saved = { id: number; url: string; list: number; level: string }
type Sent = { entry: number; key: string; shot: number; html: string | null; url: string; title: string }

class FakeNexmark {
  up = true
  /** EC-11: a server from before MARK-32 says nothing about the page from the browser. */
  captures = true
  answerCapture: { status: number; code: string } | null = null
  limits = { html_most: 15 * 1024 * 1024, shot_most: 10 * 1024 * 1024 }
  lists: (ListRow & { shared?: boolean; capture?: boolean })[] = [
    { id: 1, name: '', inbox: true, color: 'grey', symbol: 'inbox', owner: null, watch_defaults: [], shared: false, capture: false },
    { id: 2, name: 'Bestellungen', inbox: false, color: 'blue', symbol: 'box', owner: null, watch_defaults: [], shared: false, capture: true },
    { id: 3, name: 'Familie', inbox: false, color: 'green', symbol: 'house', owner: null, watch_defaults: [], shared: true, capture: false },
  ]
  recent: number[] = [2]
  entries: Saved[] = []
  saves: Record<string, unknown>[] = []
  sent: Sent[] = []
  calls: string[] = []
  private nextId = 10

  detail(entry: Saved) {
    const list = this.lists.find((row) => row.id === entry.list)!
    return { id: entry.id, url: entry.url, title: 'Meine Bestellung', own_title: null, note: '', tags: [], created_at: '2026-12-13T09:00:00Z', list: { id: list.id, name: list.name, inbox: list.inbox, color: list.color }, also_in: [], follows_default: true, watchers: [], level: entry.level, changed: false }
  }

  fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input))
    const method = init?.method ?? 'GET'
    this.calls.push(`${method} ${url.pathname}`)
    if (!this.up) throw new TypeError('Failed to fetch')
    const json = (status: number, data: unknown) => new Response(data === null ? null : JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
    const path = url.pathname
    if (path === '/api/extension/state') {
      const lists = this.captures ? this.lists : this.lists.map(({ shared: _shared, capture: _capture, ...row }) => row)
      return json(200, {
        app: 'nexmark', version: '0.1.0', api: 1, min_extension_api: 1, account: { id: 1, name: 'robin', display_name: 'Robin' }, connection: null,
        prefs: { target: 'last', bell: true }, default_list: this.recent[0] ?? 1, lists, recent: this.recent, allowed_every: ['1d'],
        ...(this.captures ? { capture: { ...this.limits, capture_always: false, capture_lists: [] } } : {}),
      })
    }
    if (path === '/api/extension/saved') return json(200, { tag: `t${this.entries.length}`, items: this.entries.map((entry) => [urlKey(entry.url), entry.id, entry.list, 0]) })
    if (path === '/api/extension/save') {
      const body = JSON.parse(String(init!.body))
      this.saves.push(body)
      const list = body.list_id ?? this.recent[0] ?? 1
      const found = this.entries.find((entry) => entry.list === list && urlKey(entry.url) === urlKey(body.url))
      if (found) return json(200, { state: 'already', fallback: null, entry: this.detail(found) })
      const made = { id: this.nextId++, url: body.url, list, level: 'owner' }
      this.entries.push(made)
      return json(200, { state: 'saved', fallback: null, entry: this.detail(made) })
    }
    if (path === '/api/extension/save-tabs') {
      const body = JSON.parse(String(init!.body))
      this.saves.push(body)
      for (const each of body.tabs as { url: string }[]) this.entries.push({ id: this.nextId++, url: each.url, list: body.list_id, level: 'owner' })
      return json(200, { saved: body.tabs.length, already: 0, failed: [], list: { id: body.list_id, name: 'Bestellungen', inbox: false } })
    }
    const capturing = path.match(/^\/api\/extension\/entries\/(\d+)\/capture$/)
    if (capturing && method === 'POST') {
      const form = init!.body as FormData
      const shot = form.get('shot') as Blob | null
      const html = form.get('html') as Blob | null
      const entry = this.entries.find((each) => each.id === Number(capturing[1]))
      if (!entry) return json(404, { detail: { code: 'not_found' } })
      if (this.answerCapture) return json(this.answerCapture.status, { detail: { code: this.answerCapture.code } })
      const key = String(form.get('key'))
      const known = this.sent.find((each) => each.key === key)
      if (!known) this.sent.push({ entry: entry.id, key, shot: shot?.size ?? 0, html: html ? await blobText(html) : null, url: String(form.get('url')), title: String(form.get('title')) })
      return json(200, { version: { id: this.sent.length, shot_bytes: shot?.size ?? null, html_bytes: html?.size ?? null, final_url: String(form.get('url')) }, entry: this.detail(entry) })
    }
    const moving = path.match(/^\/api\/extension\/entries\/(\d+)\/list$/)
    if (moving && method === 'POST') {
      const entry = this.entries.find((each) => each.id === Number(moving[1]))!
      entry.list = JSON.parse(String(init!.body)).list_id
      return json(200, this.detail(entry))
    }
    const one = path.match(/^\/api\/entries\/(\d+)$/)
    if (one) return json(200, this.detail(this.entries.find((each) => each.id === Number(one[1]))!))
    return json(404, { detail: { code: 'not_found' } })
  }
}

let browser: FakeBrowser
let nexmark: FakeNexmark

async function flush(): Promise<void> {
  for (let n = 0; n < 60; n++) await new Promise((resolve) => setTimeout(resolve, 0))
}

beforeEach(() => {
  browser = new FakeBrowser()
  nexmark = new FakeNexmark()
  useApi(browser.api())
  useTexts(GERMAN)
  core.forgetMemory()
  vi.stubGlobal('fetch', vi.fn(nexmark.fetch))
  window.close = vi.fn()
  document.body.replaceChildren()
  document.head.replaceChildren()
  document.body.innerHTML =
    '<h1>Bestellung 4711</h1><p>Geliefert an die Packstation.</p>' +
    '<form><input name="user" value="geheim-name"><input type="password" value="geheim-passwort"><input type="hidden" value="geheim-token">' +
    '<input type="checkbox" checked><textarea>geheim-text</textarea><select><option value="a" selected>Erste</option></select></form>' +
    '<script>steal()</script><iframe src="https://evil.example/"></iframe><a href="/konto" onclick="steal()">Konto</a>'
  ;(document.querySelector('input[name="user"]') as HTMLInputElement).value = 'getippt-name'
})

afterEach(async () => {
  await flush()
  useTexts(undefined)
  vi.unstubAllGlobals()
})

async function connected(): Promise<void> {
  await browser.local.set({ server: SERVER, token: 'nmk_test', account: { id: 1, name: 'robin', display_name: 'Robin' }, lastServer: 'nexmark.example.com' })
  await core.refreshState()
}

const tab = () => browser.tabs[0]
const send = (message: Message, sender = {}) => handle(message, sender)

async function popup(): Promise<HTMLElement> {
  const root = document.createElement('div')
  root.id = 'app'
  document.body.append(root)
  await start(root)
  await flush()
  return root
}

const q = (root: HTMLElement, testId: string) => root.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
const all = (root: HTMLElement, testId: string) => Array.from(root.querySelectorAll<HTMLElement>(`[data-testid="${testId}"]`))

describe('MARK-32 the page from the browser', () => {
  it('AC-1 AC-3: a click into a list set to send: saved, then screenshot and page go along, the popup names the sizes', async () => {
    await connected()
    const root = await popup()
    expect(nexmark.saves[0].capture).toBe(true)
    expect(nexmark.sent).toHaveLength(1)
    const [sent] = nexmark.sent
    expect(sent.shot).toBe(2000)
    expect(sent.url).toBe(window.location.href)
    expect(sent.html).toContain('Bestellung 4711')
    const box = q(root, 'capture-box') as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(q(root, 'capture-sent')!.textContent).toMatch(/^Mitgeschickt: Bildschirmfoto 0,1 MB, Seite \d+,\d MB$/)
    expect(root.textContent).toContain('Bildschirmfoto und Seite mitschicken')
  })

  it('AC-3: a list without its check sends nothing by itself; the box sends on the click', async () => {
    nexmark.lists[1].capture = false
    await connected()
    const root = await popup()
    expect(nexmark.saves[0].capture).toBeUndefined()
    expect(nexmark.sent).toHaveLength(0)
    expect(browser.shots + browser.scripts).toBe(0)
    const box = q(root, 'capture-box') as HTMLInputElement
    expect(box.checked).toBe(false)
    box.click()
    await flush()
    expect(nexmark.sent).toHaveLength(1)
    expect(q(root, 'capture-sent')!.textContent).toContain('Mitgeschickt: Bildschirmfoto')
  })

  it('AC-2: never without a click: the queue, the alarm, a link from the menu and "Alle Tabs" take nothing of the page', async () => {
    await connected()
    nexmark.up = false
    await send({ type: 'open', tab: tab() })
    nexmark.up = true
    await core.alarmRang('nm-retry')
    await core.menuClicked({ menuItemId: 'nm-link-list-2', linkUrl: 'https://shop.example.com/andere' }, tab())
    await core.saveTabs([{ url: 'https://shop.example.com/drei', title: 'Drei' }], 2)
    await flush()
    expect(nexmark.entries.length).toBeGreaterThanOrEqual(2)
    expect(nexmark.sent).toHaveLength(0)
    expect(browser.shots + browser.scripts).toBe(0)
    expect(nexmark.saves.every((body) => body.capture === undefined)).toBe(true)
  })

  it('AC-2: a script of the extension on a page cannot ask for the page; the popup in its own window can', async () => {
    await connected()
    await core.save({ url: PAGE, title: 'x', tabId: 1 }, 3)
    const entry = nexmark.entries[0].id
    const fromPage = await send({ type: 'capture', entryId: entry, tabId: 1 }, { tab: { id: 1, url: PAGE }, url: PAGE })
    expect(fromPage.ok).toBe(false)
    expect(nexmark.sent).toHaveLength(0)
    const fromWindow = await send({ type: 'capture', entryId: entry, tabId: 1 }, { tab: { id: 5 }, url: 'chrome-extension://nexmark-test/popup.html?window=1' })
    expect(fromWindow.ok).toBe(true)
    expect(nexmark.sent).toHaveLength(1)
  })

  it('AC-2: the manifest asks for no new right', async () => {
    const { manifestFor } = await import('../../extension/build.mjs')
    for (const target of ['chromium', 'firefox'] as const) {
      const manifest = manifestFor(target) as unknown as { permissions: string[]; host_permissions?: string[]; optional_permissions?: string[] }
      expect(manifest.permissions).toContain('activeTab')
      expect(manifest.permissions).toContain('scripting')
      expect(manifest.permissions).not.toContain('tabs')
      expect(manifest.permissions).not.toContain('<all_urls>')
      expect(manifest.host_permissions ?? []).not.toContain('<all_urls>')
    }
  })

  it('AC-3 EC-7: in the list choice the box follows the list under the cursor; a list others see says so', async () => {
    await connected()
    const root = document.createElement('div')
    root.id = 'app'
    document.body.append(root)
    await browser.session.set({ pickFor: { url: PAGE, title: 'Meine Bestellung', tabId: 1 } })
    await start(root)
    await flush()
    const box = q(root, 'capture-box') as HTMLInputElement
    const search = q(root, 'search') as HTMLInputElement
    // "Bestellungen" first (the recent list, set to send).
    expect(box.checked).toBe(true)
    search.value = 'Familie'
    search.dispatchEvent(new Event('input'))
    expect(box.checked).toBe(false)
    box.click()
    expect(q(root, 'capture-shared')!.textContent).toBe('Alle mit Zugriff auf Familie sehen die Seite so, wie du sie siehst.')
    q(root, 'choice')!.click()
    await flush()
    await flush()
    expect(nexmark.saves[0].capture).toBe(true)
    expect(nexmark.saves[0].list_id).toBe(3)
    expect(nexmark.sent).toHaveLength(1)
  })

  it('EC-7 (review B3): in the saved view a list others see says so under the box before anything goes', async () => {
    nexmark.recent = [3]
    await connected()
    const root = await popup()
    const box = q(root, 'capture-box') as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(nexmark.sent).toHaveLength(0)
    expect(q(root, 'capture-shared')!.textContent).toBe('Alle mit Zugriff auf Familie sehen die Seite so, wie du sie siehst.')
    // Moved to an own list nobody else sees: the hint goes; back into the shared one: it comes back.
    const select = q(root, 'list-select') as HTMLSelectElement
    select.value = '2'
    select.dispatchEvent(new Event('change'))
    await flush()
    expect(q(root, 'capture-shared')).toBeNull()
    box.click()
    await flush()
    expect(nexmark.sent).toHaveLength(1)
  })

  it('EC-7 (review B3): "Neue Fassung aus dem Browser" on a page in a list others see says so before the click', async () => {
    nexmark.recent = [3]
    await connected()
    nexmark.entries.push({ id: 5, url: PAGE, list: 3, level: 'owner' })
    const root = await popup()
    expect(q(root, 'capture-new')).not.toBeNull()
    expect(q(root, 'capture-shared')!.textContent).toBe('Alle mit Zugriff auf Familie sehen die Seite so, wie du sie siehst.')
    expect(nexmark.sent).toHaveLength(0)
  })

  it('AC-2 (review B10): a tab no longer in front when the box is ticked gives nothing of itself', async () => {
    nexmark.lists[1].capture = false
    await connected()
    const root = await popup()
    browser.tabs[0].active = false
    ;(q(root, 'capture-box') as HTMLInputElement).click()
    await flush()
    expect(browser.shots + browser.scripts).toBe(0)
    expect(nexmark.sent).toHaveLength(0)
    expect(q(root, 'capture-problem')!.dataset.problem).toBe('not_capturable')
  })

  it('AC-4: on a page saved before, "Neue Fassung aus dem Browser" adds a version; read only offers nothing', async () => {
    await connected()
    nexmark.entries.push({ id: 5, url: PAGE, list: 2, level: 'owner' })
    let root = await popup()
    expect(nexmark.sent).toHaveLength(0)
    const button = q(root, 'capture-new')!
    expect(button.textContent).toBe('Neue Fassung aus dem Browser')
    button.click()
    await flush()
    expect(nexmark.sent.map((each) => each.entry)).toEqual([5])
    root.remove()
    core.forgetMemory()
    nexmark.entries[0].level = 'read'
    root = await popup()
    expect(q(root, 'capture-new')).toBeNull()
    expect(q(root, 'capture-box')).toBeNull()
  })

  it('AC-8: a page over its limit stays home and is said; the screenshot goes', async () => {
    nexmark.limits.html_most = 100
    await connected()
    await core.save({ url: PAGE, title: '', tabId: 1 }, 3)
    await flush()
    const entry = nexmark.entries[0].id
    const result = await core.capture(entry, 1)
    expect(result.problems).toEqual(['html_too_big'])
    expect(result.sent).toEqual({ shot: 2000, html: 0 })
    expect(nexmark.sent[0].html).toBeNull()
    nexmark.limits = { html_most: 15 * 1024 * 1024, shot_most: 200 }
    await core.refreshState()
    const second = await core.capture(entry, 1)
    expect(second.problems).toEqual(['shot_too_big'])
    expect(nexmark.sent[1].shot).toBe(0)
    expect(nexmark.sent[1].html).toContain('Bestellung 4711')
    expect(GERMAN['capture.problem.html_too_big']).toBe('Seite zu groß zum Mitschicken.')
    expect(GERMAN['capture.problem.shot_too_big']).toBe('Bildschirmfoto zu groß.')
  })

  it('EC-2: no typed value, no hidden or password field, no script, frame or handler leaves the browser', async () => {
    await connected()
    await popup()
    const html = nexmark.sent[0].html!
    for (const secret of ['geheim-name', 'getippt-name', 'geheim-passwort', 'geheim-token', 'geheim-text', 'steal', '<script', '<iframe', 'evil.example', 'checked', 'selected']) {
      expect(html, secret).not.toContain(secret)
    }
    expect(html).toContain('<option value="a">Erste</option>')
    expect(html).toContain(`href="${new URL('/konto', window.location.href).href}"`)
    // The page itself stays as it was.
    expect((document.querySelector('input[name="user"]') as HTMLInputElement).value).toBe('getippt-name')
    expect(pageSnapshot().html.startsWith('<!DOCTYPE html>')).toBe(true)
  })

  it('EC-3: a page the browser keeps the extension out of is saved without and says so', async () => {
    await connected()
    browser.closed = true
    const root = await popup()
    expect(nexmark.entries).toHaveLength(1)
    expect(nexmark.sent).toHaveLength(0)
    expect(q(root, 'capture-problem')!.textContent).toBe('Diese Seite lässt sich nicht mitschicken.')
    expect(q(root, 'capture-again')).toBeNull()
  })

  it('EC-4: the sending fails: the entry stays, the reason is said, "Nochmal senden" sends the same with the same key', async () => {
    await connected()
    nexmark.answerCapture = { status: 507, code: 'no_room' }
    const root = await popup()
    expect(nexmark.entries).toHaveLength(1)
    expect(q(root, 'capture-problem')!.textContent).toBe('Auf dem Server ist kein Platz mehr.')
    nexmark.answerCapture = null
    const shotsBefore = browser.shots
    q(root, 'capture-again')!.click()
    await flush()
    expect(browser.shots).toBe(shotsBefore)
    expect(nexmark.sent).toHaveLength(1)
    const key = nexmark.sent[0].key
    // A double click: the same key again makes nothing twice.
    await core.capture(nexmark.entries[0].id, 1, true)
    expect(nexmark.sent).toHaveLength(1)
    expect(nexmark.sent[0].key).toBe(key)
    expect(q(root, 'capture-sent')!.textContent).toContain('Mitgeschickt')
  })

  it('EC-6: without a server the link waits, the screenshot and the page do not', async () => {
    await connected()
    nexmark.up = false
    const root = await popup()
    expect(q(root, 'capture-not-queued')!.textContent).toBe('Bildschirmfoto und Seite werden nicht vorgemerkt.')
    const kept = JSON.stringify(browser.local.data)
    expect(kept).not.toContain('Bestellung 4711')
    expect(((await browser.local.get('queue')).queue as { url: string }[]).map((item) => item.url)).toEqual([PAGE])
    expect(browser.shots + browser.scripts).toBe(0)
  })

  it('EC-9: too many just now is said, the entry stays', async () => {
    await connected()
    nexmark.answerCapture = { status: 429, code: 'too_many_captures' }
    const root = await popup()
    expect(nexmark.entries).toHaveLength(1)
    expect(q(root, 'capture-problem')!.textContent).toBe('Gerade zu viele Seiten mitgeschickt, gleich wieder.')
  })

  it('EC-11: a server without MARK-32: no box, no button, nothing sent', async () => {
    nexmark.captures = false
    await connected()
    let root = await popup()
    expect(q(root, 'capture-box')).toBeNull()
    expect(nexmark.saves[0].capture).toBeUndefined()
    expect(browser.shots + browser.scripts).toBe(0)
    root.remove()
    core.forgetMemory()
    root = await popup()
    expect(q(root, 'capture-new')).toBeNull()
  })

  it('AC-14: the words are there in German and English', () => {
    const english = flat(en.extension)
    for (const key of Object.keys(GERMAN).filter((each) => each.startsWith('capture.'))) expect(english[key], key).toBeTruthy()
    expect(english['capture.send']).toBe('Send screenshot and page')
    expect(megabytes(1.25 * 1024 * 1024)).toBe('1,3 MB')
  })
})

describe('MARK-32 the demo', () => {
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
    Object.defineProperty(navigator, 'sendBeacon', { value: vi.fn(record('sendBeacon')), configurable: true })
  })

  it('AC-12: with the box the demo takes screenshot and page in the browser, says "Mitgeschickt (Demo)" and keeps only sizes and a small picture', async () => {
    await send({ type: 'demoStart' })
    browser.tabs[0] = { id: 1, url: 'https://example.net/konto', title: 'Konto', active: true, windowId: 1 }
    const root = await popup()
    const box = q(root, 'capture-box') as HTMLInputElement
    expect(box.checked).toBe(false)
    box.click()
    await flush()
    expect(q(root, 'capture-sent')!.textContent).toMatch(/^Mitgeschickt \(Demo\): Bildschirmfoto 0,1 MB, Seite /)
    const kept = (await core.stored()).demo!.captures!
    expect(kept).toHaveLength(1)
    expect(kept[0].shot).toBe(2000)
    expect(kept[0].html).toBeGreaterThan(0)
    expect(kept[0].thumb === null || kept[0].thumb.length <= (THUMB_MOST * 4) / 3 + 40).toBe(true)
    expect(JSON.stringify(browser.local.data)).not.toContain('Bestellung 4711')
    expect(net).toEqual([])
    await send({ type: 'demoEnd' })
    expect((await core.stored()).demo).toBeUndefined()
  })

  it('AC-12 EC-6: "Server nicht erreichbar spielen" shows that nothing of the page is queued', async () => {
    await send({ type: 'demoStart' })
    await send({ type: 'demoDown', down: true })
    browser.tabs[0] = { id: 1, url: 'https://example.net/konto', title: 'Konto', active: true, windowId: 1 }
    const first = await core.save({ url: 'https://example.net/konto', title: 'Konto', tabId: 1 }, 2, { capture: true })
    expect(first.view).toBe('offline')
    expect(first.view === 'offline' && first.captureDropped).toBe(true)
    expect(browser.shots + browser.scripts).toBe(0)
    expect(net).toEqual([])
    expect(all(document.body, 'capture-sent')).toHaveLength(0)
  })
})
