// @vitest-environment jsdom
/**
 * MARK-35 symbol and colour of an entry in the page: "Symbol und Farbe …" in the menu "…" of a row, a tile and an
 * entry's page only with the right to change (EC-1), the kit's dialog with the palette of the lists and "Ohne Symbol"
 * (AC-1, AC-13), the mark before the title in rows, tiles, the entry's page, the search, the home page and the guest
 * pages (AC-2, AC-4, AC-5, AC-7), nothing without a choice (AC-3), a symbol the catalogue does not hold (EC-6), and
 * several at once (AC-6). The server's side is `backend/tests/test_mark35.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
import i18n from './i18n'
import { readableColor } from './lib/color'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries

beforeEach(async () => {
  windowWidth(false)
  localStorage.clear()
  page = await makePage()
  entries = page.entries
})

afterEach(async () => {
  page.close()
  await i18n.changeLanguage('de')
})

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const colors = (root: Element) => [...root.querySelectorAll<HTMLElement>('[data-part="color-field"] [role="radio"]')]
const chosenColors = (root: Element) => colors(root).filter((swatch) => swatch.getAttribute('aria-checked') === 'true').map((swatch) => swatch.dataset.color)
const symbol = (root: Element, name: string) => root.querySelector<HTMLElement>(`[data-part="symbol-picker"] [data-symbol="${name}"]`)
const button = (root: Element, text: string) => [...root.querySelectorAll('button')].find((each) => each.textContent?.trim() === text) ?? null
const rowOf = (id: number) => page.$$('entry-row').find((row) => row.dataset.id === String(id))!
const markIn = (root: Element | null) => root?.querySelector<HTMLElement>('[data-testid="entry-look-mark"]') ?? null
const svgIn = (root: Element | null) => markIn(root)?.querySelector<SVGElement>('svg[data-symbol]') ?? null

async function rowMenu(id: number): Promise<HTMLElement> {
  await page.click(rowOf(id).querySelector('[data-testid="entry-details"]'))
  return page.$('entry-row-menu')!
}

describe('MARK-35 the dialog from the menu', () => {
  it('MARK-35 AC-1, AC-2: "Symbol und Farbe …" opens the kit\'s dialog with the palette, "Keine Farbe", "Ohne Symbol" and the search; only what changed is stored and the row shows it', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const entry = entries.add({ url: 'https://example.com/hotel', listId: list.id, title: 'Hotel' })
    await page.open(`/lists/${list.id}`)
    expect(markIn(rowOf(entry.id))).toBeNull()
    const menu = await rowMenu(entry.id)
    expect(menu.querySelector('[data-testid="entry-row-look"]')!.textContent).toBe('Symbol und Farbe …')
    await page.click(menu.querySelector('[data-testid="entry-row-look"]'))
    const dialog = page.$('entry-look')!
    expect(dialog.getAttribute('role')).toBe('dialog')
    expect(dialog.textContent).toContain('Symbol und Farbe')
    expect(page.$('look-preview')!.textContent).toBe('Hotel')
    expect(colors(dialog).map((swatch) => swatch.dataset.color)).toEqual(['', 'honey', 'orange', 'red', 'berry', 'violet', 'blue', 'sky', 'teal', 'green', 'lime', 'gray', 'silver'])
    expect(chosenColors(dialog)).toEqual([''])
    expect(dialog.querySelector('[data-testid="color-hex"]')).not.toBeNull()
    // "Ohne Symbol" first and chosen, then every symbol of the catalogue with a search.
    const none = dialog.querySelector<HTMLElement>('[data-testid="symbol-none"]')!
    expect(none.getAttribute('aria-label')).toBe('Ohne Symbol')
    expect(dialog.querySelectorAll('[data-part="symbol-picker"] [data-symbol]').length).toBeGreaterThanOrEqual(250)
    await page.type(dialog.querySelector('[data-testid="symbol-search"]'), 'Stern')
    await page.click(symbol(dialog, 'star'))
    await page.click(colors(dialog).find((swatch) => swatch.dataset.color === 'red')!)
    expect(calls('PATCH', `/api/entries/${entry.id}`)).toHaveLength(0)
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/entries/${entry.id}`).map((call) => call.body)).toEqual([{ color: 'red', symbol: 'star' }])
    expect(page.$('entry-look')).toBeNull()
    const svg = svgIn(rowOf(entry.id))!
    expect(svg.dataset.symbol).toBe('star')
    expect(svg.dataset.color).toBe('#fb7185')
    // The mark stands before the title, as wide as a list's symbol in the sidebar (EC-7).
    const title = rowOf(entry.id).querySelector('[data-testid="entry-title"]')!
    expect(markIn(rowOf(entry.id))!.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(svg.getAttribute('width')).toBe('16')
  })

  it('MARK-35 AC-1: the dialog starts from the entry\'s mark; "Ohne Symbol" and "Keine Farbe" store "" and nothing changed stores nothing', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const entry = entries.add({ url: 'https://example.com/hotel', listId: list.id, title: 'Hotel', color: 'teal', symbol: 'plane' })
    await page.open(`/lists/${list.id}`)
    await page.click((await rowMenu(entry.id)).querySelector('[data-testid="entry-row-look"]'))
    let dialog = page.$('entry-look')!
    expect(chosenColors(dialog)).toEqual(['teal'])
    await page.click(button(dialog, 'Speichern'))
    expect(page.server.calls.filter((call) => call.method === 'PATCH')).toHaveLength(0)
    await page.click((await rowMenu(entry.id)).querySelector('[data-testid="entry-row-look"]'))
    dialog = page.$('entry-look')!
    await page.click(dialog.querySelector('[data-testid="symbol-none"]'))
    await page.click(colors(dialog)[0])
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/entries/${entry.id}`).map((call) => call.body)).toEqual([{ color: '', symbol: '' }])
    expect(markIn(rowOf(entry.id))).toBeNull()
  })

  it('MARK-35 AC-1: the entry\'s page has it in its menu "…" and shows the mark before its title', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const entry = entries.add({ url: 'https://example.com/hotel', listId: list.id, title: 'Hotel' })
    await page.open(`/entries/${entry.id}`)
    expect(markIn(page.$('entry-page-title'))).toBeNull()
    await page.click(page.$('entry-more'))
    await page.click(page.$('entry-menu-look'))
    const dialog = page.$('entry-look')!
    await page.click(symbol(dialog, 'heart'))
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/entries/${entry.id}`).map((call) => call.body)).toEqual([{ symbol: 'heart' }])
    expect(svgIn(page.$('entry-page-title'))!.dataset.symbol).toBe('heart')
    expect(page.$('entry-page-title')!.textContent).toBe('Hotel')
  })

  it('MARK-35 EC-1: with "Lesen" neither the row nor the page offers it, the mark shows all the same', async () => {
    const list = page.server.addList({ name: 'Annas Liste', level: 'read' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Lampe', color: 'blue', symbol: 'lamp' })
    await page.open(`/lists/${list.id}`)
    expect(svgIn(rowOf(entry.id))!.dataset.symbol).toBe('lamp')
    const menu = await rowMenu(entry.id)
    expect(menu.querySelector('[data-testid="entry-row-look"]')).toBeNull()
    await page.open(`/entries/${entry.id}`)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-look')).toBeNull()
    expect(svgIn(page.$('entry-page-title'))!.dataset.symbol).toBe('lamp')
  })

  it('MARK-35 AC-13: in English the menu and the dialog speak English', async () => {
    const list = page.server.addList({ name: 'Trips' })
    const entry = entries.add({ url: 'https://example.com/hotel', listId: list.id, title: 'Hotel' })
    await page.open(`/lists/${list.id}`)
    await act(async () => {
      await i18n.changeLanguage('en')
    })
    await page.settle()
    const menu = await rowMenu(entry.id)
    expect(menu.querySelector('[data-testid="entry-row-look"]')!.textContent).toBe('Symbol and colour …')
    await page.click(menu.querySelector('[data-testid="entry-row-look"]'))
    const dialog = page.$('entry-look')!
    expect(dialog.textContent).toContain('Symbol and colour')
    expect(button(dialog, 'Save')).not.toBeNull()
    expect(dialog.querySelector('[data-testid="symbol-none"]')!.getAttribute('aria-label')).toBe('No symbol')
  })
})

describe('MARK-35 the mark', () => {
  it('MARK-35 AC-3, AC-4, AC-5, EC-6: nothing takes no room; a colour alone is a dot; a symbol alone takes the text\'s colour; an own colour is made readable; an unknown symbol counts as none', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const bare = entries.add({ url: 'https://example.com/1', listId: list.id, title: 'Leer' })
    const dot = entries.add({ url: 'https://example.com/2', listId: list.id, title: 'Punkt', color: 'green' })
    const plain = entries.add({ url: 'https://example.com/3', listId: list.id, title: 'Nur Symbol', symbol: 'flag' })
    const own = entries.add({ url: 'https://example.com/4', listId: list.id, title: 'Eigen', color: '#fffde0', symbol: 'star' })
    const lost = entries.add({ url: 'https://example.com/5', listId: list.id, title: 'Weg', color: 'blue', symbol: 'no-such-symbol' })
    const gone = entries.add({ url: 'https://example.com/6', listId: list.id, title: 'Weg ohne Farbe', symbol: 'no-such-symbol' })
    await page.open(`/lists/${list.id}`)
    expect(markIn(rowOf(bare.id))).toBeNull()
    expect(markIn(rowOf(gone.id))).toBeNull()
    expect(rowOf(dot.id).querySelector<HTMLElement>('[data-testid="entry-look-dot"]')!.style.background).toBe('rgb(74, 222, 128)')
    expect(svgIn(rowOf(dot.id))).toBeNull()
    expect(svgIn(rowOf(plain.id))!.dataset.symbol).toBe('flag')
    expect(svgIn(rowOf(plain.id))!.dataset.color).toBeUndefined()
    expect(svgIn(rowOf(own.id))!.dataset.color).toBe(readableColor('#fffde0'))
    expect(readableColor('#fffde0')).not.toBe('#fffde0')
    expect(svgIn(rowOf(lost.id))).toBeNull()
    expect(rowOf(lost.id).querySelector('[data-testid="entry-look-dot"]')).not.toBeNull()
  })

  it('MARK-35 AC-2: tiles, "Alle Einträge", the search and the home page show it before the title', async () => {
    const list = page.server.addList({ name: 'Reisen', default_view: 'tiles' })
    const entry = entries.add({ url: 'https://example.com/zebra', listId: list.id, title: 'Zebra', color: 'violet', symbol: 'gem' })
    await page.open(`/lists/${list.id}`)
    const tile = page.$$('entry-tile').find((each) => each.dataset.id === String(entry.id))!
    expect(svgIn(tile)!.dataset.symbol).toBe('gem')
    await page.open('/all')
    expect(svgIn(rowOf(entry.id))!.dataset.symbol).toBe('gem')
    await page.open('/search?q=zebra')
    const hit = page.$$('search-hit').find((each) => each.dataset.id === String(entry.id))!
    expect(svgIn(hit)!.dataset.symbol).toBe('gem')
    entry.pinned_at = '2026-12-13T10:00:00Z'
    await page.open('/')
    const pinned = page.$$('home-section').find((section) => section.dataset.key === 'pinned')!
    expect(svgIn(pinned)!.dataset.symbol).toBe('gem')
  })
})

describe('MARK-35 several at once', () => {
  it('MARK-35 AC-6: "Symbol und Farbe …" in the bar sets the choice on all chosen ones and names the skipped ones', async () => {
    const list = page.server.addList({ name: 'Import' })
    const read = page.server.addList({ name: 'Annas', level: 'read' })
    const a = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'A' })
    const b = entries.add({ url: 'https://example.com/b', listId: list.id, title: 'B' })
    const c = entries.add({ url: 'https://example.com/c', listId: read.id, title: 'C' })
    await page.open('/all')
    await page.click(page.$('entries-select'))
    for (const id of [a.id, b.id, c.id]) await page.click(page.$$('entry-pick').find((node) => node.dataset.id === String(id))!)
    expect(page.$('bulk-look')!.textContent).toBe('Symbol und Farbe …')
    await page.click(page.$('bulk-look'))
    const dialog = page.$('bulk-look-dialog')!
    expect(page.$('look-preview')!.textContent).toBe('3 Einträge ausgewählt')
    expect(dialog.querySelector('[data-testid="symbol-none"]')).not.toBeNull()
    await page.click(symbol(dialog, 'flag'))
    await page.click(colors(dialog).find((swatch) => swatch.dataset.color === 'orange')!)
    await page.click(button(dialog, 'Speichern'))
    const sent = calls('POST', '/api/entries/bulk').map((call) => call.body as Record<string, unknown>)
    expect(sent).toHaveLength(1)
    expect(sent[0]).toMatchObject({ action: 'look', color: 'orange', symbol: 'flag' })
    expect((sent[0].ids as number[]).sort()).toEqual([a.id, b.id, c.id].sort())
    expect(page.$('bulk-notice')!.textContent).toContain('Symbol und Farbe von 2 Einträgen geändert · 1 übersprungen: 1 nur Lesen')
    expect(svgIn(rowOf(a.id))!.dataset.symbol).toBe('flag')
    expect(svgIn(rowOf(c.id))).toBeNull()
  })
})

describe('MARK-35 guests', () => {
  beforeEach(() => window.history.pushState({}, '', '/g/tok'))
  afterEach(() => window.history.pushState({}, '', '/'))

  const entry = { title: 'Lampe', host: 'shop.example.com', url: 'https://shop.example.com/lamp', preview: null, price: null, price_text: '', dead: false }

  it('MARK-35 AC-7: the guest page of a list shows the mark before the title of an entry, none where there is none', async () => {
    page.server.extra.unshift((method, path) => {
      if (path === '/api/g/tok' && method === 'GET')
        return [
          200,
          {
            state: 'open',
            list: { name: 'Wunschliste', owner: 'Anna', count: 2, changed_at: '2026-12-10T09:00:00+00:00', show_notes: false, color: 'blue', symbol: 'gift' },
            entries: [
              { id: 1, ...entry, note: '', color: 'red', symbol: 'heart' },
              { id: 2, ...entry, title: 'Buch', note: '', color: '', symbol: '' },
            ],
          },
        ]
      return null
    })
    await page.open('/g/tok')
    const rows = page.$$('guest-entry')
    expect(rows).toHaveLength(2)
    expect(svgIn(rows[0])!.dataset.symbol).toBe('heart')
    expect(svgIn(rows[0])!.dataset.color).toBe('#fb7185')
    expect(markIn(rows[1])).toBeNull()
  })

  it('MARK-35 AC-7: the guest page of one entry shows its mark', async () => {
    page.server.extra.unshift((method, path) => {
      if (path === '/api/g/tok' && method === 'GET') return [200, { state: 'open', kind: 'entry', entry: { ...entry, color: 'lime', symbol: '' }, show_notes: false, show_archive: false }]
      return null
    })
    await page.open('/g/tok')
    expect(page.$('guest-title')!.textContent).toBe('Lampe')
    expect(document.querySelector('[data-testid="entry-look-dot"]')).not.toBeNull()
  })
})
