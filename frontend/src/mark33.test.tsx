// @vitest-environment jsdom
/**
 * MARK-33 more views in the page: "Zeilen | Kacheln | Mauerwerk" in a list and in "Alle Einträge" (AC-1 to AC-3), the
 * masonry in the order of the list without gaps and without jumps (AC-4, AC-5, EC-4, EC-5), "Darstellung …" with the
 * columns per view and size of the window (AC-6 to AC-8, EC-1, EC-2) and the fields (AC-9, AC-10, EC-3, EC-7, EC-10),
 * picking, the menu "…" and Alt+arrows in the masonry (AC-11), the keyboard (AC-12), English (AC-14), unknown values
 * (EC-6). The server's side is `backend/tests/test_mark33.py`, the real browser `test_mark33_browser.py`.
 */
import { act } from 'react'

import { autoColumns, columnsFor, DEFAULT_DISPLAY, fitting, sizeOf } from './entries/display'
import type { FakeEntry } from './entries/fakeEntries'
import i18n from './i18n'
import { ANNA, type Answer } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
/** The account's settings as the stand-in server keeps them (only what was chosen). */
let stored: Record<string, unknown>
/** The next PUT of the settings is refused with this code. */
let refuse = ''

function deep(base: Record<string, unknown>, change: Record<string, unknown>): Record<string, unknown> {
  const out = { ...base }
  for (const [key, value] of Object.entries(change)) {
    out[key] = value && typeof value === 'object' && !Array.isArray(value) ? deep((base[key] as Record<string, unknown>) ?? {}, value as Record<string, unknown>) : value
  }
  return out
}

function answerDisplay(method: string, path: string, body: unknown): Answer {
  if (path !== '/api/me/display') return null
  if (method === 'PUT') {
    if (refuse) {
      const code = refuse
      refuse = ''
      return [422, { detail: { code } }]
    }
    stored = deep(stored, body as Record<string, unknown>)
  }
  return [200, stored]
}

const heights = new Map<string, number>()
let room = 0
const offsetHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')!

function setWindow(width: number): void {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: width })
}

beforeEach(async () => {
  windowWidth(false)
  setWindow(1100)
  localStorage.clear()
  heights.clear()
  room = 0
  refuse = ''
  // The height of a cell of the masonry as a browser would measure it; the room of the views for EC-1.
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
    configurable: true,
    get(this: HTMLElement) {
      return this.dataset?.testid === 'masonry-cell' ? (heights.get(this.dataset.key ?? '') ?? 100) : 0
    },
  })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    get(this: HTMLElement) {
      return this.dataset?.testid === 'entries-masonry' || this.dataset?.testid === 'entries-tiles' ? room : 0
    },
  })
  page = await makePage()
  stored = {}
  page.server.extra.unshift(answerDisplay)
})

afterEach(async () => {
  page.close()
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', offsetHeight)
  delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth
  await i18n.changeLanguage('de')
})

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const cells = () => page.$$('masonry-cell')
const cellIds = () => cells().map((cell) => Number(cell.dataset.key))
const cardOf = (id: number) => page.$$('entry-card').find((card) => card.dataset.id === String(id))!
const top = (cell: HTMLElement) => parseFloat(cell.style.top)

async function fire(target: Element, event: Event): Promise<void> {
  await act(async () => {
    target.dispatchEvent(event)
  })
  await page.settle()
}

async function resize(width: number): Promise<void> {
  setWindow(width)
  await fire(window as unknown as Element, new Event('resize'))
}

/** A list with `count` entries, the newest (Seite `count`) first, with pictures of different shapes. */
function made(count: number, name = 'Rezepte') {
  const list = page.server.addList({ name })
  const shapes = [0.5, 1.5, 0.75, 2, 1, 0.625, 1.25, 0.8, 3, 0.4]
  const entries = Array.from({ length: count }, (_, at) => {
    const entry = page.entries.add({ url: `https://example.com/${at + 1}`, listId: list.id, title: `Seite ${at + 1}`, created_at: `2026-12-${String(at + 1).padStart(2, '0')}T10:00:00Z` })
    entry.preview = `/api/entries/${entry.id}/preview`
    entry.preview_ratio = shapes[at % shapes.length]
    return entry
  })
  return { list, entries, ids: entries.map((entry) => entry.id).reverse() }
}

async function openMasonry(listId: number): Promise<void> {
  page.server.lists.find((list) => list.id === listId)!.own_view = 'masonry'
  await page.open(`/lists/${listId}`)
}

async function openDisplay(): Promise<HTMLElement> {
  await page.click(page.$('display-button'))
  return page.$('display-popover')!
}

describe('MARK-33 the views of a list', () => {
  it('MARK-33 AC-1: "Mauerwerk" in the head of a list shows the cards and is kept for the person by the server', async () => {
    const { list, ids } = made(3)
    await page.open(`/lists/${list.id}`)
    const switcher = page.$('list-view')!
    expect([...switcher.querySelectorAll('[role="radio"]')].map((radio) => radio.textContent)).toEqual(['Zeilen', 'Kacheln', 'Mauerwerk'])
    expect(page.$('entries-rows')).not.toBeNull()
    await page.click(page.$('list-view-masonry'))
    expect(calls('PUT', `/api/lists/${list.id}/view`).at(-1)!.body).toEqual({ view: 'masonry' })
    expect(page.$('list-view-masonry')!.getAttribute('aria-checked')).toBe('true')
    expect(page.$('entries-masonry')).not.toBeNull()
    expect(page.$('entries-rows')).toBeNull()
    expect(cellIds()).toEqual(ids)
    // Another browser of the account: the server's own view.
    page.close()
    const lists = page.server.lists
    const kept = page.entries.entries
    page = await makePage()
    page.server.lists.splice(0, page.server.lists.length, ...lists)
    page.entries.entries.push(...kept)
    page.server.extra.unshift(answerDisplay)
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-page')!.dataset.view).toBe('masonry')
    expect(page.$('entries-masonry')).not.toBeNull()
  })

  it('MARK-33 AC-2: the owner offers masonry as the default view; somebody without an own choice sees it, "Lesen" only reads it', async () => {
    const { list } = made(2)
    await page.open(`/lists/${list.id}/edit/general`)
    const options = [...page.$('edit-default-view')!.querySelectorAll('[role="radio"]')].map((radio) => radio.textContent)
    expect(options).toEqual(['Zeilen', 'Kacheln', 'Mauerwerk'])
    await page.click(page.$('edit-view-masonry'))
    await page.click(page.$('edit-save'))
    expect(calls('PATCH', `/api/lists/${list.id}`).at(-1)!.body).toEqual({ default_view: 'masonry' })
    const shared = page.server.shareIn('Von Anna', ANNA, 'read')
    shared.default_view = 'masonry'
    page.entries.add({ url: 'https://example.com/anna', listId: shared.id })
    await page.open(`/lists/${shared.id}`)
    expect(page.$('list-page')!.dataset.view).toBe('masonry')
    expect(page.$('entries-masonry')).not.toBeNull()
    await page.open(`/lists/${shared.id}/edit/general`)
    expect(page.$('edit-general-read')!.textContent).toContain('Mauerwerk')
  })

  it('MARK-33 EC-6: a view the page does not know shows as rows; settings it does not know read as automatic and the default fields', async () => {
    const { list, entries } = made(2)
    entries[0].tags = ['Pasta']
    page.server.lists.find((each) => each.id === list.id)!.own_view = 'columns' as never
    stored = { all_view: 'kanban', columns: { tiles: { desktop: 9 } }, fields: { title: false, tags: 'no' } }
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-page')!.dataset.view).toBe('rows')
    expect(page.$('list-view-rows')!.getAttribute('aria-checked')).toBe('true')
    expect(page.$('entries-rows')).not.toBeNull()
    await page.open('/all')
    expect(page.$('all-entries')!.dataset.view).toBe('rows')
    expect(page.$$('entry-title')).toHaveLength(2)
    expect(page.$$('entry-tags')).toHaveLength(1)
    expect(page.$('entry-description')).toBeNull()
  })
})

describe('MARK-33 "Alle Einträge"', () => {
  it('MARK-33 AC-3: rows by default; a view chosen there is the account\'s and comes back from the server', async () => {
    made(3)
    await page.open('/all')
    expect(page.$('all-entries')!.dataset.view).toBe('rows')
    expect(page.$('all-view')).not.toBeNull()
    expect(page.$('display-button')).not.toBeNull()
    await page.click(page.$('all-view-masonry'))
    expect(calls('PUT', '/api/me/display').at(-1)!.body).toEqual({ all_view: 'masonry' })
    expect(page.$('entries-masonry')).not.toBeNull()
    // EC-10: "Liste" shows only where entries of several lists stand.
    expect(page.$$('entry-list')[0].textContent).toBe('Rezepte')
    page.close()
    const lists = page.server.lists
    const kept = page.entries.entries
    page = await makePage()
    page.server.lists.splice(0, page.server.lists.length, ...lists)
    page.entries.entries.push(...kept)
    page.server.extra.unshift(answerDisplay)
    await page.open('/all')
    expect(page.$('all-entries')!.dataset.view).toBe('masonry')
  })
})

describe('MARK-33 the masonry', () => {
  it('MARK-33 AC-4: the cards run row by row from left to right in the order of the list, each right below the one above it', async () => {
    const { list, ids } = made(9)
    // A tall first card: a layout that fills the shortest column would put the fifth card elsewhere.
    const sizes = [400, 100, 120, 90, 100, 150, 80, 200, 110]
    ids.forEach((id, at) => heights.set(String(id), sizes[at]))
    await openMasonry(list.id)
    const grid = page.$('entries-masonry')!
    expect(grid.dataset.columns).toBe('4')
    expect(cellIds()).toEqual(ids)
    expect(cells().map((cell) => Number(cell.dataset.column))).toEqual(ids.map((_, at) => at % 4))
    const shown = cells()
    shown.forEach((cell, at) => {
      if (at < 4) return expect(top(cell)).toBe(0)
      const above = shown[at - 4]
      expect(top(cell)).toBe(top(above) + heights.get(above.dataset.key!)! + 12)
    })
    const bottoms = [0, 1, 2, 3].map((column) => Math.max(...shown.filter((cell) => cell.dataset.column === String(column)).map((cell) => top(cell) + heights.get(cell.dataset.key!)!)))
    expect(parseFloat(grid.style.height)).toBe(Math.max(...bottoms))
  })

  it('MARK-33 AC-5, EC-4: the room of a picture stands before it loads, in its own shape, at most three times as high as wide and cut softly', async () => {
    const { list, entries } = made(1)
    entries[0].preview_ratio = 0.5
    const tall = page.entries.add({ url: 'https://example.com/shot', listId: list.id, title: 'Ganze Seite' })
    tall.preview = `/api/entries/${tall.id}/preview`
    tall.preview_ratio = 6.2
    const old = page.entries.add({ url: 'https://example.com/old', listId: list.id, title: 'Ohne Form' })
    old.preview = `/api/entries/${old.id}/preview`
    await openMasonry(list.id)
    const box = (entry: FakeEntry) => cardOf(entry.id).querySelector<HTMLElement>('[data-testid="entry-masonry-picture"]')!
    expect(box(entries[0]).style.aspectRatio).toBe('1 / 0.5')
    expect(box(tall).style.aspectRatio).toBe('1 / 3')
    expect(box(tall).dataset.cut).toBe('true')
    expect(box(tall).querySelector('[data-testid="entry-masonry-fade"]')).not.toBeNull()
    expect(box(entries[0]).querySelector('[data-testid="entry-masonry-fade"]')).toBeNull()
    expect(box(old).style.aspectRatio).toBe('1 / 0.625')
    // EC-8: pictures load only near the window.
    expect(box(tall).querySelector('img')!.getAttribute('loading')).toBe('lazy')
  })

  it('MARK-33 EC-5: "Mehr laden" adds cards below; no card shown before moves', async () => {
    const { list, ids } = made(55)
    ids.forEach((id, at) => heights.set(String(id), 90 + ((at * 53) % 140)))
    await openMasonry(list.id)
    expect(cells()).toHaveLength(50)
    const before = new Map(cells().map((cell) => [cell.dataset.key, [cell.dataset.column, cell.style.top]]))
    await page.click(page.$('entries-more'))
    expect(cells()).toHaveLength(55)
    expect(cellIds()).toEqual(ids)
    for (const cell of cells().slice(0, 50)) expect([cell.dataset.column, cell.style.top]).toEqual(before.get(cell.dataset.key))
  })

  it('MARK-33 EC-3: an entry without a picture, a file or the field "Bild" off is a card with its words and no empty picture', async () => {
    const { list, entries } = made(1)
    const bare = page.entries.add({ url: 'https://example.com/bare', listId: list.id, title: 'Ohne Bild' })
    await openMasonry(list.id)
    expect(cardOf(bare.id).querySelector('[data-testid="entry-picture"]')).toBeNull()
    expect(cardOf(bare.id).querySelector('[data-testid="entry-title"]')!.className).toContain('line-clamp-3')
    expect(cardOf(entries[0].id).querySelector('[data-testid="entry-picture"]')).not.toBeNull()
    const popover = await openDisplay()
    await page.click(popover.querySelector('[data-testid="display-field-image"]'))
    expect(page.$$('entry-picture')).toHaveLength(0)
    await page.click(page.$('list-view-tiles'))
    expect(page.$$('entry-tile')).toHaveLength(2)
    expect(page.$$('entry-picture')).toHaveLength(0)
  })
})

describe('MARK-33 columns', () => {
  it('MARK-33 AC-8: "Automatisch" gives tiles 1 / 2 / 3 (2 below 1280 px) and masonry 2 / 3 / 4 (5 from 1536 px, 1 below 360 px)', () => {
    expect([375, 700, 1100, 1300].map((width) => autoColumns('tiles', width))).toEqual([1, 2, 2, 3])
    expect([340, 375, 700, 1100, 1600].map((width) => autoColumns('masonry', width))).toEqual([1, 2, 3, 4, 5])
    expect([639, 640, 1023, 1024].map(sizeOf)).toEqual(['phone', 'tablet', 'tablet', 'desktop'])
    // The edges themselves (review B6).
    expect([1279, 1280].map((width) => autoColumns('tiles', width))).toEqual([2, 3])
    expect([359, 360, 1535, 1536].map((width) => autoColumns('masonry', width))).toEqual([1, 2, 4, 5])
  })

  it('MARK-33 AC-8: tiles look as before by default, masonry has four columns on a computer', async () => {
    const { list } = made(4)
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-view-tiles'))
    expect(page.$('entries-tiles')!.dataset.columns).toBe('2')
    expect(page.$('entries-tiles')!.style.gridTemplateColumns).toBe('repeat(2, minmax(0, 1fr))')
    await resize(1300)
    expect(page.$('entries-tiles')!.dataset.columns).toBe('3')
  })

  it('MARK-33 AC-6, AC-7: "Spalten" offers Automatisch and 1 to 6 on a computer; a number shows at once, for this view and size only', async () => {
    const { list } = made(8)
    await openMasonry(list.id)
    const popover = await openDisplay()
    expect(popover.dataset.size).toBe('desktop')
    const columns = popover.querySelector('[data-testid="display-columns"]')!
    expect([...columns.querySelectorAll('[role="radio"]')].map((radio) => radio.textContent)).toEqual(['Automatisch', '1', '2', '3', '4', '5', '6'])
    expect(columns.textContent).toContain('Gilt für Mauerwerk auf dem Rechner.')
    expect(page.$('display-columns-auto')!.getAttribute('aria-checked')).toBe('true')
    await page.click(page.$('display-columns-6'))
    expect(calls('PUT', '/api/me/display').at(-1)!.body).toEqual({ columns: { masonry: { desktop: 6 } } })
    expect(page.$('entries-masonry')!.dataset.columns).toBe('6')
    // Tiles keep their own choice, and the tablet its own.
    await page.click(page.$('list-view-tiles'))
    expect(page.$('entries-tiles')!.dataset.columns).toBe('2')
    await page.click(page.$('list-view-masonry'))
    await resize(800)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('3')
  })

  it('MARK-33 AC-7, EC-2: on a phone at most 2, on a tablet 4; a new size of the window takes its own number at once', async () => {
    const { list } = made(6)
    stored = { columns: { masonry: { phone: 1, tablet: 4 } } }
    setWindow(500)
    await openMasonry(list.id)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('1')
    let popover = await openDisplay()
    expect(popover.dataset.size).toBe('phone')
    expect([...popover.querySelectorAll('[data-testid="display-columns"] [role="radio"]')].map((radio) => radio.textContent)).toEqual(['Automatisch', '1', '2'])
    expect(popover.textContent).toContain('Gilt für Mauerwerk auf dem Handy.')
    await resize(900)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('4')
    popover = page.$('display-popover')!
    expect([...popover.querySelectorAll('[data-testid="display-columns"] [role="radio"]')].map((radio) => radio.textContent)).toEqual(['Automatisch', '1', '2', '3', '4'])
    expect(popover.textContent).toContain('Gilt für Mauerwerk auf dem Tablet.')
    await resize(1400)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('4')
  })

  it('MARK-33 EC-1: no card narrower than 150 px; the choice stays and "Darstellung …" says how many fit', async () => {
    expect(fitting(500)).toBe(3)
    expect(fitting(0)).toBe(Infinity)
    expect(columnsFor('masonry', { ...DEFAULT_DISPLAY.columns, masonry: { phone: 'auto', tablet: 'auto', desktop: 6 } }, 1100, 640)).toEqual({ wanted: 6, shown: 4, chosen: true })
    const { list } = made(8)
    stored = { columns: { masonry: { desktop: 6 } } }
    room = 500
    await openMasonry(list.id)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('3')
    const popover = await openDisplay()
    expect(page.$('display-columns-6')!.getAttribute('aria-checked')).toBe('true')
    expect(popover.querySelector('[data-testid="display-fits"]')!.textContent).toBe('Passt gerade nur 3.')
    room = 1100
    await resize(1100)
    expect(page.$('entries-masonry')!.dataset.columns).toBe('6')
    expect(page.$('display-fits')).toBeNull()
  })

  it('MARK-33 AC-6: a choice the server refuses comes back and says why', async () => {
    const { list } = made(3)
    await openMasonry(list.id)
    await openDisplay()
    refuse = 'invalid_input'
    await page.click(page.$('display-columns-2'))
    expect(page.$('entries-masonry')!.dataset.columns).toBe('4')
    expect(page.$('display-problem')).not.toBeNull()
  })
})

describe('MARK-33 fields', () => {
  it('MARK-33 AC-9: all but description and date ticked by default, the title locked; a box changes rows, tiles and masonry alike', async () => {
    const { list, entries } = made(2)
    entries[0].tags = ['Pasta']
    entries[0].description = 'Ein Rezept für frische Pasta mit Salbei.'
    await page.open(`/lists/${list.id}`)
    const popover = await openDisplay()
    expect(popover.querySelector('[data-testid="display-columns"]')).toBeNull()
    const boxes = [...popover.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')]
    expect(boxes.map((box) => box.closest('div')!.textContent)).toEqual(['Bild', 'Symbol', 'Titel', 'Website', 'Beschreibung', 'Tags', 'Liste', 'Datum', 'Wächter-Status'])
    expect(boxes.map((box) => box.checked)).toEqual([true, true, true, true, false, true, true, false, true])
    expect(page.$('display-field-title')!.hasAttribute('disabled')).toBe(true)
    expect(popover.textContent).toContain('Gilt für Zeilen, Kacheln und Mauerwerk in allen Listen.')
    expect(page.$$('entry-tags')).toHaveLength(1)
    expect(page.$('entry-description')).toBeNull()
    await page.click(page.$('display-field-tags'))
    expect(calls('PUT', '/api/me/display').at(-1)!.body).toEqual({ fields: { tags: false } })
    await page.click(page.$('display-field-description'))
    await page.click(page.$('display-field-date'))
    expect(page.$$('entry-tags')).toHaveLength(0)
    expect(page.$('entry-description')!.className).toContain('line-clamp-2')
    expect(page.$$('entry-meta')[0].textContent).toContain('Gespeichert am')
    await page.click(page.$('list-view-tiles'))
    expect(page.$$('entry-tags')).toHaveLength(0)
    expect(page.$('entry-description')!.className).toContain('line-clamp-3')
    expect(page.$$('entry-date')).toHaveLength(2)
    await page.click(page.$('list-view-masonry'))
    expect(page.$$('entry-tags')).toHaveLength(0)
    expect(page.$('entry-description')!.className).toContain('line-clamp-4')
    expect(page.$$('entry-date')[0].textContent).toMatch(/^Gespeichert am \d\d\.\d\d\.2026$/)
  })

  it('MARK-33 AC-10, EC-7: with only the title the marks, the warnings, "…" and the box of the selection stay; picking and opening go on', async () => {
    const { list, entries } = made(3)
    Object.assign(entries[0], { pinned: true, dead: true, tags: ['Alt'] })
    Object.assign(entries[1], { fetch_state: 'local' })
    stored = { fields: { image: false, symbol: false, site: false, description: false, tags: false, list: false, date: false, watch: false } }
    for (const view of ['rows', 'tiles', 'masonry'] as const) {
      page.server.lists.find((each) => each.id === list.id)!.own_view = view
      await page.open(`/lists/${list.id}`)
      expect(page.$$('entry-title')).toHaveLength(3)
      expect(page.$$('entry-picture')).toHaveLength(0)
      expect(page.$$('entry-tags')).toHaveLength(0)
      expect(page.$$('entry-watch')).toHaveLength(0)
      expect(page.$('entry-mark-pinned')).not.toBeNull()
      expect(page.$('entry-mark-dead')).not.toBeNull()
      expect(page.$$('entry-details')).toHaveLength(3)
      expect(document.body.textContent).toContain('Heimnetz, wird nicht abgerufen')
      expect(document.body.textContent).not.toContain('example.com')
      expect(page.$$('entry-title')[0].getAttribute('href')).toBe('https://example.com/3')
      await page.click(page.$('entries-select'))
      expect(page.$$('entry-pick-box')).toHaveLength(3)
      page.close()
      const lists = page.server.lists
      const kept = page.entries.entries
      const keptStored = stored
      page = await makePage()
      page.server.lists.splice(0, page.server.lists.length, ...lists)
      page.entries.entries.push(...kept)
      stored = keptStored
      page.server.extra.unshift(answerDisplay)
    }
  })

  it('MARK-33 EC-10 (review B1): "Liste" in a single list and "Wächter-Status" without a watcher leave no placeholder on a card; a row keeps "kein Wächter" (EC-9)', async () => {
    const { list, entries } = made(2)
    page.watchers.add(entries[1].id, { kind: 'any', every: '6h' })
    stored = { fields: { description: true, date: false } }
    await eachView(list.id, (view) => {
      expect(page.$('entry-list')).toBeNull()
      expect(page.$('entry-description')).toBeNull()
      const watch = page.$$('entry-watch').map((each) => each.textContent ?? '')
      if (view === 'rows') expect(watch).toEqual([expect.stringContaining('Jede Änderung'), expect.stringContaining('kein Wächter')])
      else expect([view, watch.length, watch.some((text) => text.includes('kein Wächter'))]).toEqual([view, 1, false])
    })
  })

  it('MARK-33 EC-7 (review B2): with the field "Wächter-Status" off only warnings stay: a dead page and a watcher that cannot work, not "wacht" or "Pausiert"', async () => {
    const { list, entries } = made(4)
    const [calm, paused, blocked, dead] = entries
    page.watchers.add(calm.id, { kind: 'any', every: '6h' })
    page.watchers.add(paused.id, { kind: 'any', every: '6h' }, { paused: true, paused_at: '2026-12-10T10:00:00Z' })
    page.watchers.add(blocked.id, { kind: 'any', every: '6h' }, { state: 'blocked', blocks: 2, blocked_status: 403 })
    Object.assign(dead, { dead: true })
    stored = { fields: { watch: false } }
    await eachView(list.id, (view) => {
      const states = page.$$('row-state').map((each) => each.dataset.state)
      expect([view, states.sort()]).toEqual([view, ['blocked', 'dead']])
    })
    stored = {}
    await eachView(list.id, (view) => {
      const states = page.$$('row-state').map((each) => each.dataset.state)
      expect([view, states.sort()]).toEqual([view, ['blocked', 'dead', 'paused', 'watching']])
    })
  })

  it('MARK-33 AC-10, AC-9 (review B3): "Wächter-Status" off hides the line with the sentence, "Symbol" off the mark, in rows, tiles and masonry', async () => {
    const { list, entries } = made(2)
    Object.assign(entries[0], { last_change: 'Preis von 1.090 € auf 990 € gefallen', last_change_at: '2026-12-12T10:00:00Z' })
    Object.assign(entries[1], { symbol: 'heart', color: 'red' })
    await eachView(list.id, (view) => {
      expect([view, page.$$('entry-change').map((each) => each.textContent)]).toEqual([view, ['Preis von 1.090 € auf 990 € gefallen']])
      expect([view, page.$$('entry-look-mark').map((each) => each.dataset.symbol)]).toEqual([view, ['heart']])
    })
    stored = { fields: { watch: false, symbol: false } }
    await eachView(list.id, (view) => {
      expect([view, page.$$('entry-change').length, page.$$('entry-look-mark').length]).toEqual([view, 0, 0])
    })
  })
})

/** Opens the list in rows, tiles and masonry one after the other (a new page each time, as the account's settings
 * are asked once per page) and runs `check` in each. */
async function eachView(listId: number, check: (view: 'rows' | 'tiles' | 'masonry') => void): Promise<void> {
  for (const view of ['rows', 'tiles', 'masonry'] as const) {
    page.server.lists.find((each) => each.id === listId)!.own_view = view
    await page.open(`/lists/${listId}`)
    check(view)
    page.close()
    const lists = page.server.lists
    const kept = page.entries.entries
    const keptStored = stored
    page = await makePage()
    page.server.lists.splice(0, page.server.lists.length, ...lists)
    page.entries.entries.push(...kept)
    stored = keptStored
    page.server.extra.unshift(answerDisplay)
  }
}

describe('MARK-33 working in the masonry', () => {
  it('MARK-33 AC-11: picking with a click and Shift goes in the order of reading; "…" has the entries of a row', async () => {
    const { list, ids } = made(6)
    await openMasonry(list.id)
    await page.click(page.$('entries-select'))
    const pick = (id: number) => page.$$('entry-pick').find((each) => each.dataset.id === String(id))!
    await page.click(pick(ids[1]))
    await fire(pick(ids[4]), new MouseEvent('click', { bubbles: true, cancelable: true, shiftKey: true }))
    expect(page.$$('entry-pick').filter((each) => each.dataset.chosen).map((each) => Number(each.dataset.id))).toEqual([ids[1], ids[2], ids[3], ids[4]])
    await page.click(page.$('bulk-done'))
    await page.click(cardOf(ids[0]).querySelector('[data-testid="entry-details"]'))
    const menu = page.$('entry-row-menu')!
    expect(menu.querySelector('[data-testid="entry-row-open"]')).not.toBeNull()
    expect(menu.querySelector('[data-testid="entry-row-look"]')).not.toBeNull()
  })

  it('MARK-33 AC-11: with "Eigene Reihenfolge" Alt and the arrows move a card in the masonry as in tiles', async () => {
    const { list, ids } = made(5)
    await openMasonry(list.id)
    await act(async () => {
      const field = page.$('entries-sort') as HTMLSelectElement
      field.value = 'custom'
      field.dispatchEvent(new Event('change', { bubbles: true }))
    })
    await page.settle()
    const title = cardOf(ids[0]).querySelector<HTMLElement>('[data-testid="entry-title"]')!
    title.focus()
    await fire(title, new KeyboardEvent('keydown', { key: 'ArrowDown', altKey: true, bubbles: true, cancelable: true }))
    expect(calls('POST', '/api/entries/order').at(-1)!.body).toEqual({ list_id: list.id, ids: [ids[0]], after: ids[1] })
    expect(cellIds()).toEqual([ids[1], ids[0], ids[2], ids[3], ids[4]])
    expect(cells()[1].dataset.column).toBe('1')
    expect(document.activeElement).toBe(title)
    expect(page.$$('entry-order').every((item) => item.getAttribute('draggable') === 'true')).toBe(true)
  })

  it('MARK-33 AC-12: Tab follows the order of reading; the popover takes the focus, Escape closes it and gives it back', async () => {
    const { list, ids } = made(5)
    await openMasonry(list.id)
    const links = [...page.$('entries-masonry')!.querySelectorAll<HTMLAnchorElement>('a[data-testid="entry-title"]')]
    expect(links.map((link) => link.textContent)).toEqual(ids.map((id) => page.entries.entries.find((entry) => entry.id === id)!.title))
    const button = page.$('display-button')!
    const popover = await openDisplay()
    expect(popover.getAttribute('role')).toBe('dialog')
    expect(popover.contains(document.activeElement)).toBe(true)
    expect(document.activeElement).toBe(page.$('display-columns-auto'))
    const boxes = [...popover.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')]
    expect(boxes.filter((box) => !box.disabled).every((box) => box.tabIndex === 0)).toBe(true)
    await fire(document.activeElement!, new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))
    expect(page.$('display-popover')).toBeNull()
    expect(document.activeElement).toBe(button)
  })
})

describe('MARK-33 English', () => {
  it('MARK-33 AC-14: every word of the views and of "Darstellung …" in English', async () => {
    const { list } = made(2)
    await openMasonry(list.id)
    await act(async () => void (await i18n.changeLanguage('en')))
    await page.settle()
    expect([...page.$('list-view')!.querySelectorAll('[role="radio"]')].map((radio) => radio.textContent)).toEqual(['Rows', 'Tiles', 'Masonry'])
    expect(page.$('display-button')!.textContent).toBe('Display …')
    const popover = await openDisplay()
    expect(popover.textContent).toContain('Columns')
    expect(popover.textContent).toContain('Automatic')
    expect(popover.textContent).toContain('Applies to masonry on a computer.')
    expect(popover.querySelector('legend')!.textContent).toBe('Fields')
    expect([...popover.querySelectorAll('input[type="checkbox"]')].map((box) => box.closest('div')!.textContent)).toEqual(['Picture', 'Symbol', 'Title', 'Website', 'Description', 'Tags', 'List', 'Date', 'Watcher status'])
  })
})
