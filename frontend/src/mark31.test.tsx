// @vitest-environment jsdom
/**
 * MARK-31 Eintrag öffentlich teilen as the pages show it: "Link für Gäste …" in the menu of a row and of the entry's
 * page, for the owner only (AC-1, EC-1), the dialog with its ticks and "Neue Adresse" (AC-1, AC-6), the globe (AC-7)
 * and the guest page of one entry (AC-2 to AC-4, EC-6, EC-8). The server's side is `backend/tests/test_mark31.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
import { changeLanguage } from './i18n'
import { ANNA } from './lists/fakeServer'
import { makePage, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries
let link: { url: string; expires_on: string | null; has_password: boolean; options: Record<string, boolean> } | null
let made: number
let puts: Record<string, unknown>[]
let renews: number
let allowed: boolean
let answer: [number, unknown]

function sharing(entryId: number) {
  return {
    thing: { kind: 'entry', id: entryId, name: 'Lampe' },
    levels: ['read'],
    default_level: 'read',
    options: [],
    owner: { id: 1, name: 'Tester', picture: null, letter: 'T', hue: 100, color: null },
    people: [],
    me: { id: 1, level: 'owner', operator: false, may_leave: false, leave_refused: 'share_owner' },
    guest: {
      offered: true,
      allowed,
      password: true,
      options: [
        { key: 'show_notes', words: { de: 'Notiz zeigen', en: 'Show note' }, default: false },
        { key: 'show_archive', words: { de: 'Archivkopie zeigen', en: 'Show archive copy' }, default: false },
      ],
      link: link && { ...link, feed: null, since: '2026-12-13T10:00:00Z', readable: true, holds: true },
    },
  }
}

beforeEach(async () => {
  page = await makePage()
  entries = page.entries
  link = null
  made = 0
  puts = []
  renews = 0
  allowed = true
  answer = [404, { detail: { code: 'guest_link_gone' } }]
  page.server.extra.unshift((method, path, body) => {
    if (/^\/api\/locales\/[a-z]+$/.test(path) && !/\/(de|en)$/.test(path)) return [404, { detail: { code: 'not_found' } }]
    if (path === '/api/g/tok' && method === 'GET') return answer
    if (path === '/api/g/tok/read') return [200, { title: 'Lampe', source: 'html', blocks: [{ k: 'h2', x: 'Die Lampe' }, { k: 'p', x: 'Sie leuchtet hell.' }], highlights: [] }]
    const at = path.match(/^\/api\/sharing\/entry\/(\d+)(\/guest-link)?(\/renew)?$/)
    if (!at) return null
    if (at[3] && method === 'POST') {
      renews++
      if (link) link = { ...link, url: `https://nexmark.example.com/g/entry-${++made}` }
    } else if (at[2] && method === 'PUT') {
      const sent = body as { expires_on: string | null; password?: string | null; options?: Record<string, boolean> }
      puts.push(sent as Record<string, unknown>)
      if (!link) link = { url: `https://nexmark.example.com/g/entry-${++made}`, expires_on: null, has_password: false, options: {} }
      link.expires_on = sent.expires_on
      if (sent.options) link.options = { ...link.options, ...sent.options }
    } else if (at[2] && method === 'DELETE') {
      link = null
    }
    return [200, sharing(Number(at[1]))]
  })
})

afterEach(async () => {
  page.close()
  await changeLanguage('de', false)
})

const address = () => (page.$('share-guest-url')?.querySelector('input') as HTMLInputElement | null)?.value ?? null

function rowOf(id: number): HTMLElement {
  return page.$$('entry-row').find((node) => (node as HTMLElement).dataset.id === String(id)) as HTMLElement
}

describe('MARK-31 the link of an entry', () => {
  it('MARK-31 AC-1 AC-6: "Link für Gäste …" in the menu of a row; ticked, an address of its own, ticks for note and archive copy, a new address', async () => {
    const list = page.server.addList({ name: 'Wünsche' })
    const lamp = entries.add({ url: 'https://shop.example.com/lamp', listId: list.id, title: 'Lampe' })
    await page.open(`/lists/${list.id}`)
    await page.click(rowOf(lamp.id).querySelector('[data-testid="entry-details"]'))
    expect(page.$('entry-row-guest')!.textContent).toBe('Link für Gäste …')
    await page.click(page.$('entry-row-guest'))
    const dialog = page.$('entry-guest-dialog')!
    expect(document.body.textContent).toContain('Link für Gäste: „Lampe“')
    expect(page.$('share-guest-text')!.textContent).toContain('Die Liste, andere Einträge und Namen bleiben verborgen.')
    await page.click(page.$('share-guest-on'))
    expect(puts).toEqual([{ expires_on: null }])
    expect(address()).toBe('https://nexmark.example.com/g/entry-1')
    expect(dialog.textContent).toContain('Notiz zeigen')
    expect(dialog.textContent).toContain('Archivkopie zeigen')
    expect((page.$('share-guest-option-show_archive') as HTMLInputElement).checked).toBe(false)
    await page.click(page.$('share-guest-option-show_archive'))
    expect(puts.at(-1)).toEqual({ expires_on: null, options: { show_archive: true } })
    expect(page.$('share-guest-new-address')!.textContent).toBe('Neue Adresse')
    await page.click(page.$('share-guest-new-address'))
    expect(renews).toBe(1)
    expect(address()).toBe('https://nexmark.example.com/g/entry-2')
  })

  it('MARK-31 EC-1: offered to the owner of the list only, in the row and on the entry\'s page', async () => {
    const own = page.server.addList({ name: 'Meine' })
    const shared = page.server.shareIn('Annas', ANNA, 'edit')
    const mine = entries.add({ url: 'https://example.com/mine', listId: own.id, title: 'Meins' })
    const hers = entries.add({ url: 'https://example.com/hers', listId: shared.id, title: 'Ihrs' })
    await page.open(`/lists/${shared.id}`)
    await page.click(rowOf(hers.id).querySelector('[data-testid="entry-details"]'))
    expect(page.$('entry-row-open')).not.toBeNull()
    expect(page.$('entry-row-guest')).toBeNull()
    await page.open(`/entries/${hers.id}`)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-guest')).toBeNull()
    await page.open(`/entries/${mine.id}`)
    await page.click(page.$('entry-more'))
    await page.click(page.$('entry-menu-guest'))
    expect(page.$('entry-guest-dialog')).not.toBeNull()
  })

  it('MARK-31 AC-8: links switched off by the operator: the dialog says so and offers nothing', async () => {
    allowed = false
    const list = page.server.addList({ name: 'Aus' })
    const lamp = entries.add({ url: 'https://example.com/off', listId: list.id, title: 'Lampe' })
    await page.open(`/entries/${lamp.id}`)
    await page.click(page.$('entry-more'))
    await page.click(page.$('entry-menu-guest'))
    expect(page.$('share-guest-off')!.textContent).toBe('Links für Gäste sind auf diesem Server ausgeschaltet.')
    expect(page.$('share-guest-on')).toBeNull()
  })

  it('MARK-31 AC-7: Server › Allgemein › "Links für Gäste" counts the working links of lists and of entries', async () => {
    page.server.role = 'operator'
    page.server.extra.unshift((method, path) =>
      path === '/api/settings' && method === 'GET' ? [200, { guest_links: true, guest_url: '', guest_held: { lists: 2, entries: 3 } }] : null,
    )
    await page.open('/settings/general')
    expect(page.$('guest-links-held')!.textContent).toBe('Gültige Links: 2 für Listen, 3 für Einträge')
  })

  it('MARK-31 AC-7: the globe "Öffentlich geteilt" on a row, a tile and the entry\'s page while the link holds', async () => {
    const list = page.server.addList({ name: 'Globus' })
    const shown = entries.add({ url: 'https://example.com/g', listId: list.id, title: 'Geteilt' })
    const quiet = entries.add({ url: 'https://example.com/q', listId: list.id, title: 'Still' })
    shown.guest = true
    await page.open(`/lists/${list.id}`)
    const mark = rowOf(shown.id).querySelector('[data-testid="entry-mark-guest"]')
    expect(mark?.getAttribute('title')).toBe('Öffentlich geteilt')
    expect(mark?.textContent).toBe('Öffentlich geteilt')
    expect(rowOf(quiet.id).querySelector('[data-testid="entry-mark-guest"]')).toBeNull()
    await page.open(`/entries/${shown.id}`)
    expect(page.$('entry-mark-guest')).not.toBeNull()
  })
})

describe('MARK-31 the guest page of one entry', () => {
  beforeEach(() => {
    Object.defineProperty(window.navigator, 'languages', { configurable: true, get: () => ['de-DE', 'de'] })
    window.history.pushState({}, '', '/g/tok')
  })
  afterEach(() => window.history.pushState({}, '', '/'))

  const ENTRY = { title: 'Lampe', host: 'shop.example.com', url: 'https://shop.example.com/lamp', preview: '/api/g/tok/entries/4/preview', price: 49.9, price_text: '49,90 €', dead: false }

  it('MARK-31 AC-2 EC-8: the entry alone: title, site, price, "Öffnen" without telling where it was opened from; no list, no owner, no search', async () => {
    // A note that came along anyway stays hidden without "Notiz zeigen".
    answer = [200, { state: 'open', kind: 'entry', entry: { ...ENTRY, note: 'Geheim' }, show_notes: false, show_archive: false }]
    await page.open('/g/tok')
    expect(page.$('guest-title')!.textContent).toBe('Lampe')
    expect(page.$('guest-host')!.textContent).toBe('shop.example.com')
    expect(page.$('guest-price')!.textContent).toBe('49,90 €')
    const open = page.$('guest-open') as HTMLAnchorElement
    expect(open.href).toBe('https://shop.example.com/lamp')
    expect(open.rel.split(' ')).toContain('noreferrer')
    expect(page.$('guest-heading')).toBeNull()
    expect(page.$('guest-search')).toBeNull()
    expect(page.$('guest-note')).toBeNull()
    expect(page.$('guest-archive')).toBeNull()
    expect(page.$('guest-no-archive')).toBeNull()
    expect(document.title).toContain('Lampe')
  })

  it('MARK-31 AC-3 AC-4: with the ticks the note, the highlights, the archive copy with its date and "Lesen" without marking', async () => {
    answer = [200, {
      state: 'open', kind: 'entry', entry: { ...ENTRY, note: 'Fürs Wohnzimmer', highlights: [{ text: 'leuchtet hell', color: 'green', note: 'Gut' }] },
      show_notes: true, show_archive: true,
      archive: { at: '2026-12-10T09:00:00+00:00', kind: 'html', shot: '/api/g/tok/shot', copy: '/api/g/tok/copy', file: null, read: true },
    }]
    await page.open('/g/tok')
    expect(page.$('guest-note')!.textContent).toBe('Notiz: Fürs Wohnzimmer')
    expect(page.$('guest-highlights')!.textContent).toContain('„leuchtet hell“')
    expect(page.$('guest-highlights')!.textContent).toContain('Gut')
    expect(page.$('guest-archive-at')!.textContent).toBe('Archivkopie vom 10.12.2026')
    expect((page.$('guest-shot') as HTMLImageElement).getAttribute('src')).toBe('/api/g/tok/shot')
    const copy = page.$('guest-copy') as HTMLAnchorElement
    expect(copy.textContent).toBe('Archivkopie öffnen')
    expect(copy.getAttribute('href')).toBe('/api/g/tok/copy')
    expect(copy.rel.split(' ')).toContain('noreferrer')
    expect(page.$('guest-file')).toBeNull()
    await page.click(page.$('guest-read'))
    const reading = page.$('guest-reading')!
    expect(reading.textContent).toContain('Sie leuchtet hell.')
    expect(reading.querySelector('button[data-testid^="reader-"]')).toBeNull()
    await page.click(page.$('guest-reading-close'))
    expect(page.$('guest-reading')).toBeNull()
  })

  it('MARK-31 EC-6: no version yet says so; a file without an address: no "Öffnen", the file instead', async () => {
    answer = [200, { state: 'open', kind: 'entry', entry: ENTRY, show_notes: false, show_archive: true, archive: null }]
    await page.open('/g/tok')
    expect(page.$('guest-no-archive')!.textContent).toBe('Noch keine Archivkopie.')
    answer = [200, {
      state: 'open', kind: 'entry', entry: { ...ENTRY, url: '', host: '', price: null }, show_notes: false, show_archive: true,
      archive: { at: '2026-12-10T09:00:00+00:00', kind: 'pdf', shot: null, copy: null, file: '/api/g/tok/file', read: true },
    }]
    await page.open('/g/tok')
    expect(page.$('guest-open')).toBeNull()
    expect(page.$('guest-copy')).toBeNull()
    expect((page.$('guest-file') as HTMLAnchorElement).getAttribute('href')).toBe('/api/g/tok/file')
    expect(page.$('guest-file')!.textContent).toBe('Datei öffnen')
  })

  it('MARK-31 AC-5: the password names the entry, not its owner', async () => {
    answer = [200, { state: 'password', kind: 'entry', entry: { title: 'Lampe' } }]
    await page.open('/g/tok')
    const asked = page.$('guest-password')!
    expect(asked.textContent).toContain('„Lampe“ ist geschützt')
    expect(asked.textContent).toContain('Für diesen Link wurde ein Passwort vergeben.')
    expect(page.$('guest-password-open')!.textContent).toBe('Eintrag öffnen')
    await act(async () => undefined)
  })
})
