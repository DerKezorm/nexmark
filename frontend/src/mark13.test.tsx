// @vitest-environment jsdom
/**
 * MARK-13 Browser-Erweiterung, nexmark's side: Mein Konto › "Erweiterung und Lesezeichen" with the connected browsers,
 * the store, the keys, the default list and the bell (AC-15 to AC-18), the connect pages (AC-1, EC-15) and "Bereich
 * auf dieser Seite wählen" in the watcher dialog (AC-20). The extension itself is `mark13.extension.test.ts`, the
 * server `backend/tests/test_mark13.py`.
 */
import { act } from 'react'

import './addon/register'
import { NAVIGATE } from './addon/ConnectPage'
import { makePage, windowWidth, type Page } from './lists/harness'

type Connection = { id: number; name: string; created_at: string; last_used_at: string | null }

let page: Page
let connections: Connection[]
let prefs: { target: 'last' | 'ask' | number; bell: boolean }
let puts: unknown[]
let allowed: { code_challenge: string; name: string }[]
let went: string[]

const CHALLENGE = 'c'.repeat(43)
const STATE = 's'.repeat(43)

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  const today = new Date()
  today.setHours(14, 58, 0, 0)
  connections = [
    { id: 7, name: 'Chrome auf Linux', created_at: '2026-12-10T09:00:00Z', last_used_at: today.toISOString() },
    { id: 8, name: 'Edge auf Windows', created_at: '2026-12-02T09:00:00Z', last_used_at: null },
  ]
  prefs = { target: 'last', bell: true }
  puts = []
  allowed = []
  went = []
  NAVIGATE.to = (path: string) => went.push(path)
  page.server.extra.push((method, path, body) => {
    const lists = page.server.lists.filter((row) => row.level !== 'read').map((row) => ({ id: row.id, name: row.name, inbox: row.inbox, color: row.color, symbol: row.symbol, owner: row.level === 'owner' ? null : 'Anna' }))
    if (path === '/api/extension/connections' && method === 'GET') return [200, { connections }]
    if (path.startsWith('/api/extension/connections/') && method === 'DELETE') {
      connections = connections.filter((row) => row.id !== Number(path.split('/').pop()))
      return [204, null]
    }
    if (path === '/api/extension/prefs') {
      if (method === 'PUT') {
        puts.push(body)
        prefs = { ...prefs, ...(body as object) }
      }
      return [200, { ...prefs, lists }]
    }
    if (path === '/api/extension/connect' && method === 'POST') {
      allowed.push(body as { code_challenge: string; name: string })
      return [200, { code: 'the-code' }]
    }
    return null
  })
})

afterEach(() => {
  page.close()
  delete document.documentElement.dataset.nexmarkExtension
})

const $ = (testId: string) => page.$(testId)
const text = (testId: string) => ($(testId)?.textContent ?? '').replace(/\s+/g, ' ').trim()

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

function agent(value: string): void {
  Object.defineProperty(window.navigator, 'userAgent', { configurable: true, get: () => value })
}

describe('MARK-13 Mein Konto › Erweiterung und Lesezeichen', () => {
  afterEach(() => agent('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) jsdom'))

  it('AC-16: connected browsers with since and last active, Trennen ends one; the store and how to connect a new browser', async () => {
    agent('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36')
    page.server.addList({ name: 'Urlaub 2027' })
    await page.open('/settings/extension')
    expect($('settings-coming')).toBeNull()
    const rows = text('connections')
    expect(rows).toContain('Chrome auf Linux')
    expect(rows).toContain('verbunden 10.12.2026 · zuletzt aktiv 14:58')
    expect(rows).toContain('Edge auf Windows')
    expect(rows).toContain('verbunden 02.12.2026 · noch nicht aktiv')
    expect(text('extension-card')).toContain('Erweiterung für Chrome holen')
    expect(text('extension-card')).toContain('Läuft in Chrome, Edge, Brave und anderen Chromium-Browsern.')
    expect($('store-link')!.getAttribute('href')).toContain('chromewebstore.google.com')
    expect(text('extension-card')).toContain('Neuen Browser verbinden')
    expect(text('connect-text')).toContain(window.location.host)
    await page.click($('disconnect-7'))
    expect(page.server.calls.some((call) => call.method === 'DELETE' && call.path === '/api/extension/connections/7')).toBe(true)
    expect(text('connections')).not.toContain('Chrome auf Linux')
  })

  it('AC-16: in Firefox the card offers the Firefox store; without any browser it says so', async () => {
    agent('Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0')
    connections = []
    await page.open('/settings/extension')
    expect(text('extension-card')).toContain('Erweiterung für Firefox holen')
    expect(text('extension-card')).toContain('Läuft in Firefox.')
    expect($('store-link')!.getAttribute('href')).toContain('addons.mozilla.org')
    expect(text('connections-none')).toBe('Noch kein Browser verbunden.')
    expect(text('keys-where')).toContain('Tastenkombinationen für Erweiterungen verwalten')
  })

  it('AC-15: both keys with the way to the browser\'s key settings', async () => {
    agent('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36')
    await page.open('/settings/extension')
    expect(text('extension-card')).toContain('Liste wählen und speichern')
    expect(text('key-S')).toBe('StrgUmschaltS')
    expect(text('extension-card')).toContain('Bereich zum Beobachten wählen')
    expect(text('key-B')).toBe('StrgUmschaltB')
    expect(text('keys-where')).toBe('Ändern kannst du die Tasten im Browser unter chrome://extensions/shortcuts.')
  })

  it('AC-17: "Klick aufs Symbol speichert in" with the last used list (factory), every writable list and "Immer fragen"; the bell is a box, ticked', async () => {
    const holiday = page.server.addList({ name: 'Urlaub 2027' })
    await page.open('/settings/extension')
    const select = $('target') as HTMLSelectElement
    expect(select.value).toBe('last')
    expect([...select.options].map((option) => option.textContent)).toEqual(['Zuletzt benutzte Liste', 'Eingang', 'Urlaub 2027', 'Immer fragen'])
    expect(text('extension-card')).toContain('Ein Klick, ohne Rückfrage.')
    await choose(select, String(holiday.id))
    await choose($('target'), 'ask')
    expect(puts).toEqual([{ target: holiday.id }, { target: 'ask' }])
    const bell = $('bell') as HTMLInputElement
    expect(bell.type).toBe('checkbox')
    expect(bell.checked).toBe(true)
    expect(text('extension-card')).toContain('Glocke im Symbol zeigen, wenn eine gespeicherte Seite sich geändert hat')
    await page.click(bell)
    expect(puts.at(-1)).toEqual({ bell: false })
    expect(document.querySelectorAll('[data-testid="extension-card"] [role="switch"]')).toHaveLength(0)
  })

  it('AC-18 AC-16: Browser-Lesezeichen: the import link and that the extension needs no right to bookmarks', async () => {
    await page.open('/settings/extension')
    expect(text('bookmarks-import')).toBe('Deine bisherigen Lesezeichen holst du einmalig über Import herein.')
    expect($('bookmarks-import')!.querySelector('a')!.getAttribute('href')).toBe('/settings/import-export')
    expect(text('bookmarks-no-right')).toBe('Die Erweiterung legt keine Lesezeichen im Browser an und braucht deshalb kein Recht auf deine Lesezeichen.')
  })

  it('AC-16: the card fits a phone: no fixed widths', async () => {
    windowWidth(true)
    await page.open('/settings/extension')
    expect($('extension-card')!.innerHTML).not.toMatch(/w-\[\d{3,}px\]/)
  })
})

describe('MARK-13 the connect pages', () => {
  it('AC-1: the signed-in account allows; the code goes into the address of the next page with the state', async () => {
    await page.open(`/extension/connect?state=${STATE}&code_challenge=${CHALLENGE}&name=${encodeURIComponent('Chrome auf Linux')}`)
    expect(text('connect-text')).toContain('Chrome auf Linux möchte sich mit deinem nexmark verbinden.')
    expect(text('extension-connect')).toContain('Angemeldet als')
    await page.click($('connect-allow'))
    expect(allowed).toEqual([{ code_challenge: CHALLENGE, name: 'Chrome auf Linux' }])
    expect(went).toEqual([`/extension/connected?code=the-code&state=${STATE}`])
  })

  it('EC-15: "Nicht erlauben" asks nothing of the server and says denied to the extension; a broken link allows nothing', async () => {
    await page.open(`/extension/connect?state=${STATE}&code_challenge=${CHALLENGE}&name=Firefox`)
    await page.click($('connect-deny'))
    expect(allowed).toEqual([])
    expect(went).toEqual([`/extension/connected?error=denied&state=${STATE}`])
    page.close()
    page = await makePage()
    await page.open('/extension/connect?state=x&code_challenge=short')
    expect(text('connect-bad')).toBe('Dieser Link ist unvollständig. Starte das Verbinden in der Erweiterung neu.')
    expect($('connect-allow')).toBeNull()
  })

  it('AC-1 EC-15: the page after: connected, or not connected', async () => {
    await page.open(`/extension/connected?code=the-code&state=${STATE}`)
    expect(text('connect-done')).toBe('Die Erweiterung ist verbunden. Du kannst diesen Tab schließen.')
    page.close()
    page = await makePage()
    await page.open(`/extension/connected?error=denied&state=${STATE}`)
    expect(text('connect-denied')).toBe('Du hast die Verbindung nicht erlaubt. Die Erweiterung bleibt getrennt.')
  })
})

describe('MARK-13 Bereich auf dieser Seite wählen', () => {
  /** The extension's bridge answers on the page as the browser delivers it: from this window, at this origin. */
  function answer(data: unknown): void {
    setTimeout(() => window.dispatchEvent(new MessageEvent('message', { data, origin: window.location.origin, source: window })), 0)
  }

  function entry() {
    const list = page.server.addList({ name: 'Wunschliste' })
    const made = page.entries.add({ url: 'https://shop.example.com/barista', listId: list.id, title: 'Kaffeemaschine' })
    Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null, watchers: [], watch_states: [] })
    return made
  }

  it('AC-20: "Wächter einrichten" from the popup opens the dialog; with the extension on the page the button goes back to the tab', async () => {
    const made = entry()
    document.documentElement.dataset.nexmarkExtension = '1'
    const posted: unknown[] = []
    const listen = (event: MessageEvent) => {
      const data = event.data as { source?: string; type?: string; entryId?: number }
      if (data?.source === 'nexmark-page') {
        posted.push(data)
        answer({ source: 'nexmark-extension', type: 'pick-area-result', entryId: data.entryId, ok: true })
      }
    }
    window.addEventListener('message', listen)
    await page.open(`/entries/${made.id}?watch=1&from=extension&tab=42`)
    expect($('watcher-dialog')).not.toBeNull()
    expect(text('pick-on-page-button')).toBe('Bereich auf dieser Seite wählen')
    await page.click($('pick-on-page-button'))
    await new Promise((resolve) => setTimeout(resolve, 20))
    await page.settle()
    window.removeEventListener('message', listen)
    expect(posted).toEqual([{ source: 'nexmark-page', type: 'pick-area', entryId: made.id, tab: 42 }])
    expect($('watcher-dialog')).toBeNull()
    expect(page.where()).toBe(`/entries/${made.id}`)
  })

  it('AC-20: the tab of the page is gone: the dialog says so and stays', async () => {
    const made = entry()
    document.documentElement.dataset.nexmarkExtension = '1'
    const listen = (event: MessageEvent) => {
      const data = event.data as { source?: string; entryId?: number }
      if (data?.source === 'nexmark-page') answer({ source: 'nexmark-extension', type: 'pick-area-result', entryId: data.entryId, ok: false, problem: 'tab_gone' })
    }
    window.addEventListener('message', listen)
    await page.open(`/entries/${made.id}?watch=1&from=extension&tab=42`)
    await page.click($('pick-on-page-button'))
    await new Promise((resolve) => setTimeout(resolve, 20))
    await page.settle()
    window.removeEventListener('message', listen)
    expect(text('pick-on-page-problem')).toContain('Der Tab der Seite ist nicht mehr offen.')
    expect($('watcher-dialog')).not.toBeNull()
  })

  it('AC-20: without the extension on the page, or not from the popup, there is no such button', async () => {
    const made = entry()
    await page.open(`/entries/${made.id}?watch=1&from=extension&tab=42`)
    expect($('watcher-dialog')).not.toBeNull()
    expect($('pick-on-page')).toBeNull()
    page.close()
    page = await makePage()
    document.documentElement.dataset.nexmarkExtension = '1'
    const again = entry()
    await page.open(`/entries/${again.id}?watch=1`)
    expect($('watcher-dialog')).not.toBeNull()
    expect($('pick-on-page')).toBeNull()
  })
})
