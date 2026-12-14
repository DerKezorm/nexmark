// @vitest-environment jsdom
/**
 * MARK-32 Seite aus dem Browser, nexmark's page: the mark "aus dem Browser" and "nur sichtbarer Teil" at the version,
 * in the history and the comparison and for guests (AC-5), the address the browser took the page on (EC-5), "Nur aus
 * dem Browser erreichbar" in every view and at the entry (AC-9, AC-10), the card in the settings (AC-3, EC-7) and the
 * words in German and English (AC-14). The extension is `mark32.extension.test.ts`, the server
 * `backend/tests/test_mark32.py`.
 */
import { act } from 'react'

import './addon/register'
import type { Alive } from './entries/api'
import type { FakeEntries } from './entries/fakeEntries'
import de from './i18n/de.json'
import en from './i18n/en.json'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
})

afterEach(() => page.close())

const text = (testId: string) => (page.$(testId)?.textContent ?? '').replace(/\s+/g, ' ').trim()

function alive(partial: Partial<Alive> = {}): Alive {
  return { dead_since: null, dead_reason: '', back_at: null, back_after: null, back_changed: null, redirect_to: '', blocked: null, checked_at: null, archived_at: null, ...partial }
}

function entry(title: string, extra: Record<string, unknown> = {}) {
  const list = page.server.lists.find((each) => each.name === 'Konten') ?? page.server.addList({ name: 'Konten' })
  const made = entries.add({ url: `https://${title.toLowerCase().replace(/\W+/g, '-')}.example.com/`, listId: list.id, title })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null, watchers: [], watch_states: [], alive: alive() }, extra)
  return { list, made }
}

describe('MARK-32 the version from the browser', () => {
  test('MARK-32 AC-5 EC-5: the newest version says "aus dem Browser", its screenshot "nur sichtbarer Teil", and where it was taken', async () => {
    const { made } = entry('Bestellung')
    page.archive.add(made.id, { reason: 'first', created_at: '2026-12-12T09:00:00Z' })
    page.archive.add(made.id, { reason: 'browser', final_url: 'https://bestellung.example.com/konto/4711', html_bytes: 120_000 } as never)
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-from-browser')!.textContent).toBe('aus dem Browser')
    expect(text('archive-newest')).toContain('nur sichtbarer Teil')
    expect(text('archive-taken-on')).toBe('Aufgenommen auf https://bestellung.example.com/konto/4711')
    const lines = page.$$('archive-version-text').map((each) => (each.textContent ?? '').trim())
    expect(lines).toEqual(['Aus dem Browser · nur sichtbarer Teil', 'Erste Fassung beim Speichern'])
  })

  test('MARK-32 EC-5: taken on the entry\'s own address, no extra line; without a screenshot, the reason', async () => {
    const { made } = entry('Konto')
    page.archive.add(made.id, { reason: 'browser', final_url: made.url, shot: false, shot_missing: 'not_sent' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-taken-on')).toBeNull()
    expect(text('archive-no-shot')).toBe('Ohne Bildschirmfoto: Aus dem Browser kam nur die Seite.')
    expect(text('archive-version-text')).toBe('Aus dem Browser')
  })

  test('MARK-32 AC-5: the history and the comparison mark the version from the browser', async () => {
    const version = (id: number, reason: string) => ({ item: 'version', id, created_at: new Date(Date.now() - (20 - id) * 3600000).toISOString(), reason, kind: 'page', title: '', final_url: '', via_browser: false, shot: true, shot_cut: false, shot_width: 1280, shot_height: 900, shot_missing: '', file: false, file_type: '', file_bytes: 0, text_length: 10, text_dropped: false, shot_dropped: false, watcher_id: null, sentence: null, events: [], new: false })
    const brief = (id: number, reason: string) => ({ id, created_at: new Date().toISOString(), kind: 'page', shot: true, shot_cut: false, shot_width: 1280, shot_height: 900, file: false, file_type: '', text_dropped: false, sentence: null, reason })
    page.server.extra.unshift((_method, path) => {
      if (/^\/api\/entries\/7\/history$/.test(path))
        return [200, { entry: { id: 7, title: 'Bestellung', url: 'https://shop.example.com/', host: 'shop.example.com', level: 'owner', dead: false, list: { id: 2, name: 'Konten', inbox: false, color: 'blue' } }, items: [version(11, 'browser'), version(10, 'first')], total: 2, first_version: 10, next: null, watchers: [], area_changes: [], keep: null, keep_list: 'all' }]
      if (/^\/api\/entries\/7\/compare$/.test(path))
        return [200, { before: brief(10, 'first'), after: brief(11, 'browser'), scope: 'page', area: null, file: false, dropped: false, split: null, area_fallback: false, rows: [{ t: 'same', x: 'Bestellung' }], changed: 0, lines: 1, same: true }]
      if (/\/boxes$/.test(path)) return [200, { size: [1280, 900], boxes: [] }]
      if (path === '/api/me/zone') return [204, null]
      return null
    })
    await page.open('/entries/7/history')
    const versions = page.$$('history-version')
    expect(versions[0].querySelector('[data-testid="archive-from-browser"]')!.textContent).toBe('aus dem Browser')
    expect(versions[1].querySelector('[data-testid="archive-from-browser"]')).toBeNull()
    await page.click(page.$('compare-image'))
    const marks = page.$$('compare-from-browser').map((each) => (each.textContent ?? '').trim())
    expect(marks.length).toBeGreaterThan(0)
    expect(marks.every((mark) => mark.includes('aus dem Browser · nur sichtbarer Teil'))).toBe(true)
  })
})

describe('MARK-32 "Nur aus dem Browser erreichbar"', () => {
  test('MARK-32 AC-9: instead of dead: the word on the card, the line in the warning tone, the box at the entry', async () => {
    const { list, made } = entry('Kundenkonto', { browser_only: true, alive: alive({ browser_only: true }) })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entry-mark-dead')).toBeNull()
    expect(page.$('row-state')!.getAttribute('data-state')).toBe('browser_only')
    expect(text('row-state')).toContain('Nur aus dem Browser erreichbar')
    const line = page.$('entry-change')!
    expect(line.textContent!.trim()).toBe('Nur aus dem Browser erreichbar')
    expect(line.className).toContain('text-warn-500')
    await page.open(`/entries/${made.id}`)
    expect(text('alive-browser-only')).toBe('Nur aus dem Browser erreichbarDer Server erreicht die Seite nicht; die letzte Fassung kam aus deinem Browser.'.replace(/\s+/g, ' '))
    expect(page.$('alive-dead')).toBeNull()
    expect(page.$('alive-blocked')).toBeNull()
  })

  test('MARK-32 AC-9 (MARK-33): the warning shows in the tiles too, where only warnings stay', async () => {
    const { list } = entry('Kundenkonto', { browser_only: true, alive: alive({ browser_only: true }) })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-view-tiles'))
    expect(page.$$('entry-change').map((each) => (each.textContent ?? '').trim())).toContain('Nur aus dem Browser erreichbar')
  })

  test('MARK-32 AC-10: a watcher on such a page names it instead of an error', async () => {
    const { made } = entry('Kundenkonto', { browser_only: true, alive: alive({ browser_only: true }) })
    page.watchers.add(made.id, { kind: 'any', every: '6h' }, { state: 'browser_only' as never, last_check_at: '2026-12-13T08:00:00Z', last_result: { key: 'browser_only', values: {} }, last_ok: false })
    await page.open(`/entries/${made.id}`)
    expect(page.$('watch-box-row')!.getAttribute('data-state')).toBe('browser_only')
    expect(text('watch-box-last')).toContain('Nur aus dem Browser erreichbar')
  })
})

describe('MARK-32 the guest page', () => {
  beforeEach(() => {
    Object.defineProperty(window.navigator, 'languages', { configurable: true, get: () => ['de-DE', 'de'] })
    window.history.pushState({}, '', '/g/tok')
  })
  afterEach(() => window.history.pushState({}, '', '/'))

  test('MARK-32 AC-5 EC-7: guests see that the archive copy came from the owner\'s browser', async () => {
    page.server.extra.unshift((method, path) => {
      if (path === '/api/g/tok' && method === 'GET')
        return [200, {
          state: 'open', kind: 'entry', show_notes: false, show_archive: true,
          entry: { title: 'Bestellung', host: 'shop.example.com', url: 'https://shop.example.com/b', preview: null, price: null, price_text: '', dead: false },
          archive: { at: '2026-12-13T09:00:00+00:00', kind: 'html', shot: '/api/g/tok/shot', copy: '/api/g/tok/copy', file: null, read: true, from_browser: true },
        }]
      return null
    })
    await page.open('/g/tok')
    expect(text('guest-from-browser')).toBe('aus dem Browser · nur sichtbarer Teil')
  })
})

describe('MARK-32 the card in the settings', () => {
  let prefs: { target: 'last'; bell: boolean; capture_always?: boolean; capture_lists?: number[] }
  let puts: Record<string, unknown>[]
  let older: boolean

  beforeEach(() => {
    prefs = { target: 'last', bell: true, capture_always: false, capture_lists: [] }
    puts = []
    older = false
    page.server.addList({ name: 'Familie' })
    page.server.extra.unshift((method, path, body) => {
      const lists = page.server.lists.map((row) => ({ id: row.id, name: row.name, inbox: row.inbox, color: row.color, symbol: row.symbol, owner: null, path: [], shared: row.name === 'Familie' }))
      if (path === '/api/extension/connections') return [200, { connections: [] }]
      if (path === '/api/extension/prefs') {
        if (method === 'PUT') {
          puts.push(body as Record<string, unknown>)
          prefs = { ...prefs, ...(body as object) }
        }
        if (older) return [200, { target: prefs.target, bell: prefs.bell, lists }]
        return [200, { ...prefs, lists }]
      }
      return null
    })
  })

  test('MARK-32 AC-3 EC-7: "immer" for the own lists, the lists to tick, the hint for a shared one and the sentence', async () => {
    await page.open('/settings/extension')
    expect(page.$('capture-card')).not.toBeNull()
    expect(document.body.textContent).toContain('Seite aus dem Browser mitschicken')
    expect(text('capture-note')).toBe('Mitgeschickt wird nur, wenn du die Erweiterung anklickst. Eingabefelder und Passwörter gehen nie mit.')
    const family = page.server.lists.find((row) => row.name === 'Familie')!
    const row = page.$(`capture-list-${family.id}`)!
    expect(row.closest('div.flex')!.parentElement!.textContent).toContain('Geteilt: Alle mit Zugriff sehen die Seite so, wie du sie siehst.')
    const always = page.$('capture-always') as HTMLInputElement
    expect(always.type).toBe('checkbox')
    await page.click(always)
    await page.click(row)
    expect(puts).toEqual([{ capture_always: true }, { capture_lists: [family.id] }])
    await page.click(row)
    expect(puts[2]).toEqual({ capture_lists: [] })
  })

  test('MARK-32 EC-11: an older server without the choice shows no card', async () => {
    older = true
    await page.open('/settings/extension')
    await act(async () => undefined)
    expect(page.$('capture-card')).toBeNull()
    expect(page.$('extension-card')).not.toBeNull()
  })
})

describe('MARK-32 the words', () => {
  test('MARK-32 AC-14: German and English', () => {
    expect(de.archive.reason.browser).toBe('Aus dem Browser')
    expect(en.archive.fromBrowser.mark).toBe('from the browser')
    expect(en.alive.browserOnly.title).toBe('Only reachable from the browser')
    expect(en.watchers.state.browser_only).toBe('Only reachable from the browser')
    expect(Object.keys(en.addon.capture).sort()).toEqual(Object.keys(de.addon.capture).sort())
  })
})
