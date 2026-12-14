// @vitest-environment jsdom
/**
 * MARK-28 dragging and the list's own order in the page: "Eigene Reihenfolge" in a list, dragging onto a list in the
 * sidebar (one and the selection) with "Rückgängig", the marked and dimmed lists, reordering by dragging, by Alt and
 * the arrow keys and by a long press, reading only, another sort, a stopped drag and the server saying no. The
 * server's side is `backend/tests/test_mark28.py`, the real mouse and finger `backend/tests/test_mark28_browser.py`.
 */
import { act } from 'react'

import { entriesChanged } from './entries/bus'
import type { FakeEntries } from './entries/fakeEntries'
import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries

beforeEach(async () => {
  windowWidth(false)
  localStorage.clear()
  page = await makePage()
  entries = page.entries
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const lastOrder = () => calls('POST', '/api/entries/order').at(-1)?.body as { list_id: number; ids: number[]; after: number | null | 'end' } | undefined
const items = () => page.$$('entry-order')
const item = (id: number) => items().find((node) => node.dataset.orderId === String(id))!
const shown = () => items().map((node) => Number(node.dataset.orderId))
const sideList = (id: number) => document.querySelector<HTMLElement>(`[data-testid="sidebar-list"][data-list="${id}"], [data-testid="sidebar-inbox"][data-list="${id}"]`)

async function fire(element: EventTarget | null, event: Event): Promise<void> {
  if (!element) throw new Error('nothing to fire at')
  await act(async () => {
    element.dispatchEvent(event)
  })
  await page.settle()
}

async function choose(element: Element | null, value: string): Promise<void> {
  const field = element as HTMLSelectElement
  await act(async () => {
    field.value = value
    field.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

const transfer = () => {
  const data = new Map<string, string>()
  return { types: [] as string[], effectAllowed: '', dropEffect: '', setData: (type: string, value: string) => data.set(type, value), getData: (type: string) => data.get(type) ?? '', setDragImage: () => undefined }
}
let carried = transfer()

function drag(type: string, y = 0): Event {
  const event = new Event(type, { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'dataTransfer', { value: carried })
  Object.defineProperty(event, 'clientX', { value: 0 })
  Object.defineProperty(event, 'clientY', { value: y })
  return event
}

function touch(type: string, x = 0, y = 0): Event {
  const event = new Event(type, { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'touches', { value: type === 'touchend' ? [] : [{ clientX: x, clientY: y }] })
  return event
}

function keys(key: string): KeyboardEvent {
  return new KeyboardEvent('keydown', { key, altKey: true, bubbles: true, cancelable: true })
}

/** A list with five entries, the newest (Seite 5) on top. */
function five(name = 'Reise', level?: 'read' | 'edit') {
  const list = level ? page.server.shareIn(name, ANNA, level) : page.server.addList({ name })
  const made = [1, 2, 3, 4, 5].map((n) => entries.add({ url: `https://example.com/${n}`, listId: list.id, title: `Seite ${n}`, created_at: `2026-12-0${n}T10:00:00Z` }))
  return { list, ids: made.map((entry) => entry.id).reverse() }
}

async function custom(listId: number): Promise<void> {
  await page.open(`/lists/${listId}`)
  await choose(page.$('entries-sort'), 'custom')
}

beforeEach(() => {
  carried = transfer()
})

describe('MARK-28 the own order', () => {
  it('MARK-28 AC-4: "Eigene Reihenfolge" is a sort of a list, not of "Alle Einträge", and stays chosen for the list', async () => {
    const { list, ids } = five()
    await page.open('/all')
    expect([...(page.$('entries-sort') as HTMLSelectElement).options].map((option) => option.value)).not.toContain('custom')
    // An own order that is not "Neueste": the page shows the server's.
    ids.forEach((id, index) => entries.positions.set(id, index % 2 ? index : -index))
    await custom(list.id)
    expect(shown()).toEqual(entries.ordered(list.id).map((entry) => entry.id))
    expect(shown()).not.toEqual(ids)
    expect(page.$$('entry-grip')).toHaveLength(5)
    await page.open('/all')
    expect((page.$('entries-sort') as HTMLSelectElement).value).toBe('newest')
    await page.open(`/lists/${list.id}`)
    expect((page.$('entries-sort') as HTMLSelectElement).value).toBe('custom')
  })

  it('MARK-28 AC-5: dragging an entry onto another puts it before or after, at once and for the server', async () => {
    const { list, ids } = five()
    await custom(list.id)
    await fire(item(ids[3]), drag('dragstart'))
    await fire(item(ids[0]), drag('dragover', 0))
    expect(page.$('entry-order-before')).not.toBeNull()
    await fire(item(ids[0]), drag('drop', 0))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[3]], after: null })
    expect(shown()).toEqual([ids[3], ids[0], ids[1], ids[2], ids[4]])
    await fire(item(ids[0]), drag('dragstart'))
    await fire(item(ids[4]), drag('dragover', 1))
    await fire(item(ids[4]), drag('drop', 1))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[0]], after: ids[4] })
    expect(shown()).toEqual([ids[3], ids[1], ids[2], ids[4], ids[0]])
    expect(entries.ordered(list.id).map((entry) => entry.id)).toEqual(shown())
  })

  it('MARK-28 AC-5, AC-2: the selection moves together, in its order', async () => {
    const { list, ids } = five()
    await custom(list.id)
    await page.click(page.$('entries-select'))
    for (const id of [ids[1], ids[3]]) await page.click(page.$$('entry-pick').find((node) => node.dataset.id === String(id))!)
    await fire(item(ids[3]), drag('dragstart'))
    await fire(item(ids[4]), drag('dragover', 1))
    await fire(item(ids[4]), drag('drop', 1))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[1], ids[3]], after: ids[4] })
    expect(shown()).toEqual([ids[0], ids[2], ids[4], ids[1], ids[3]])
  })

  it('MARK-28 AC-6: Alt and the arrows move the focused entry a place, Home and End to the edges; the screen reader hears the place', async () => {
    const { list, ids } = five()
    await custom(list.id)
    const title = item(ids[0]).querySelector<HTMLElement>('[data-testid="entry-title"]')!
    title.focus()
    await fire(title, keys('ArrowDown'))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[0]], after: ids[1] })
    expect(shown()).toEqual([ids[1], ids[0], ids[2], ids[3], ids[4]])
    expect(page.$('entries-order-live')!.textContent).toBe('Stelle 2 von 5')
    expect(document.activeElement).toBe(title)
    await fire(title, keys('End'))
    expect(lastOrder()!.after).toBe('end')
    expect(page.$('entries-order-live')!.textContent).toBe('Stelle 5 von 5')
    await fire(title, keys('ArrowUp'))
    expect(lastOrder()!.after).toBe(ids[3])
    await fire(title, keys('Home'))
    expect(lastOrder()!.after).toBeNull()
    expect(shown()[0]).toBe(ids[0])
    const before = calls('POST', '/api/entries/order').length
    await fire(title, keys('ArrowUp'))
    expect(calls('POST', '/api/entries/order')).toHaveLength(before)
  })

  it('MARK-28 AC-6 (finding 3): the focus comes back once after the move, a later reload leaves it where it went', async () => {
    const { list, ids } = five()
    await custom(list.id)
    const title = item(ids[0]).querySelector<HTMLElement>('[data-testid="entry-title"]')!
    title.focus()
    await fire(title, keys('ArrowDown'))
    expect(document.activeElement).toBe(title)
    const elsewhere = page.$('entries-sort')!
    elsewhere.focus()
    entries.add({ url: 'https://example.com/6', listId: list.id, title: 'Seite 6' })
    await act(async () => {
      entriesChanged()
    })
    await page.settle()
    expect(shown()).toHaveLength(6)
    expect(document.activeElement).toBe(elsewhere)
  })

  it('MARK-28 AC-6 (finding 4): Alt+End with more to load moves the entry below them, and it comes only once', async () => {
    const list = page.server.addList({ name: 'Lang' })
    const made = Array.from({ length: 55 }, (_, n) => entries.add({ url: `https://example.com/l${n}`, listId: list.id, title: `Lang ${n}` }))
    await custom(list.id)
    const first = Number(items()[0].dataset.orderId)
    const title = item(first).querySelector<HTMLElement>('[data-testid="entry-title"]')!
    title.focus()
    await fire(title, keys('End'))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [first], after: 'end' })
    expect(shown()).not.toContain(first)
    await page.click(page.$('entries-more'))
    expect(shown().filter((id) => id === first)).toHaveLength(1)
    expect(shown().at(-1)).toBe(first)
    expect(new Set(shown()).size).toBe(made.length)
  })

  it('MARK-28 AC-7: a long press lifts the entry and lets it be put elsewhere; moving at once scrolls instead', async () => {
    const { list, ids } = five()
    await custom(list.id)
    const original = document.elementFromPoint
    document.elementFromPoint = () => item(ids[4])
    try {
      await fire(item(ids[0]), touch('touchstart', 5, 5))
      await fire(document, touch('touchmove', 5, 40))
      await act(async () => await new Promise((done) => setTimeout(done, 600)))
      expect(page.$('entries-order-ghost')).toBeNull()
      await fire(document, touch('touchend'))
      await fire(item(ids[0]), touch('touchstart', 5, 5))
      await act(async () => await new Promise((done) => setTimeout(done, 600)))
      expect(page.$('entries-order-ghost')!.textContent).toBe('Seite 5')
      await fire(document, touch('touchmove', 5, 200))
      await fire(document, touch('touchend'))
      expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[0]], after: ids[4] })
      expect(page.$('entries-order-ghost')).toBeNull()
    } finally {
      document.elementFromPoint = original
      // The lift swallows the next click on the document for 400 ms; it must not eat a click of the next test.
      await act(async () => await new Promise((done) => setTimeout(done, 450)))
    }
  })

  it('MARK-28 EC-1: with "Lesen" the order shows, but nothing reorders', async () => {
    const { list, ids } = five('Von Anna', 'read')
    await custom(list.id)
    expect(shown()).toEqual(ids)
    expect(page.$$('entry-grip')).toHaveLength(0)
    expect(item(ids[0]).getAttribute('draggable')).toBe('false')
    await fire(item(ids[0]).querySelector('[data-testid="entry-title"]'), keys('ArrowDown'))
    expect(calls('POST', '/api/entries/order')).toHaveLength(0)
  })

  it('MARK-28 EC-2: in another sort a drag only goes onto a list, and the hint says where reordering goes', async () => {
    const { list, ids } = five()
    await page.open(`/lists/${list.id}`)
    expect(page.$$('entry-grip')).toHaveLength(0)
    await fire(item(ids[0]), drag('dragstart'))
    await fire(item(ids[2]), drag('dragover'))
    expect(page.$('entries-order-hint')!.textContent).toBe('Umordnen geht bei „Eigene Reihenfolge“.')
    await fire(item(ids[2]), drag('drop'))
    await fire(item(ids[0]), drag('dragend'))
    expect(calls('POST', '/api/entries/order')).toHaveLength(0)
    expect(page.$('entries-order-hint')).toBeNull()
  })

  it('MARK-28 EC-5: when the server says no, the order comes back and the page says why', async () => {
    const { list, ids } = five()
    await custom(list.id)
    page.server.failures.set('POST /api/entries/order', { status: 403, code: 'read_only' })
    await fire(item(ids[3]), drag('dragstart'))
    await fire(item(ids[0]), drag('drop', 0))
    expect(page.$('entries-order-notice')!.textContent).toContain('Du darfst diese Liste nur lesen.')
    expect(shown()).toEqual(ids)
  })
})

describe('MARK-28 onto a list', () => {
  it('MARK-28 AC-1, AC-3: an entry dragged onto a list in the sidebar moves there, with "Rückgängig"; the lists say whether they take it', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Später' })
    const reading = page.server.shareIn('Von Anna', ANNA, 'read')
    const editing = page.server.shareIn('Mit Anna', ANNA, 'edit')
    await page.open(`/lists/${list.id}`)
    await fire(item(ids[0]), drag('dragstart'))
    expect(sideList(target.id)!.dataset.takes).toBe('true')
    expect(sideList(editing.id)!.dataset.takes).toBe('true')
    expect(sideList(page.server.inbox.id)!.dataset.takes).toBe('true')
    expect(sideList(list.id)!.dataset.takes).toBe('false')
    expect(sideList(reading.id)!.dataset.takes).toBe('false')
    await fire(sideList(target.id), drag('dragover'))
    expect(sideList(target.id)!.className).toContain('ring-2')
    await fire(sideList(target.id), drag('drop'))
    expect(calls('POST', '/api/entries/bulk').at(-1)!.body).toMatchObject({ action: 'move', ids: [ids[0]], target: target.id })
    expect(page.$('entries-order-notice')!.textContent).toContain('Verschoben nach Später')
    expect(shown()).not.toContain(ids[0])
    expect(sideList(target.id)!.dataset.takes).toBeUndefined()
    await page.click(page.$('entries-order-undo'))
    expect(calls('POST', '/api/entries/bulk').at(-1)!.body).toMatchObject({ action: 'move', ids: [ids[0]], target: list.id })
    expect(shown()).toContain(ids[0])
  })

  it('MARK-28 AC-1 (finding 1): "Rückgängig" puts the entry back at its old place, not on top', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Später' })
    await custom(list.id)
    await fire(item(ids[2]), drag('dragstart'))
    await fire(sideList(target.id), drag('drop'))
    expect(shown()).toEqual([ids[0], ids[1], ids[3], ids[4]])
    await page.click(page.$('entries-order-undo'))
    expect(lastOrder()).toEqual({ list_id: list.id, ids: [ids[2]], after: ids[1] })
    expect(shown()).toEqual(ids)
  })

  it('MARK-28 AC-2: dragging one of the selection takes all of it; skipped ones are named', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Später' })
    entries.add({ url: 'https://example.com/2', listId: target.id, title: 'Schon da' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    for (const id of [ids[0], ids[3]]) await page.click(page.$$('entry-pick').find((node) => node.dataset.id === String(id))!)
    await fire(item(ids[0]), drag('dragstart'))
    await fire(sideList(target.id), drag('drop'))
    expect(calls('POST', '/api/entries/bulk').at(-1)!.body).toMatchObject({ action: 'move', ids: [ids[0], ids[3]], target: target.id })
    expect(page.$('entries-order-notice')!.textContent).toBe('1 Eintrag verschoben · 1 übersprungen: 1 liegt schon in der Ziel-ListeRückgängig')
  })

  it('MARK-28 EC-4: a drag let go elsewhere changes nothing and ends the marks', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Später' })
    await page.open(`/lists/${list.id}`)
    await fire(item(ids[0]), drag('dragstart'))
    await fire(item(ids[0]), drag('dragend'))
    expect(sideList(target.id)!.dataset.takes).toBeUndefined()
    expect(calls('POST', '/api/entries/bulk')).toHaveLength(0)
    expect(shown()).toEqual(ids)
  })

  it('MARK-28 EC-5: a list gone in between leaves the entry and says why', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Später' })
    await page.open(`/lists/${list.id}`)
    page.server.failures.set('POST /api/entries/bulk', { status: 410, code: 'list_gone' })
    await fire(item(ids[0]), drag('dragstart'))
    await fire(sideList(target.id), drag('drop'))
    expect(page.$('entries-order-notice')).not.toBeNull()
    expect(page.$('entries-order-undo')).toBeNull()
    expect(shown()).toContain(ids[0])
  })

  it('MARK-28 AC-1: an entry of a list shared for editing reorders but goes onto no list (moving is for own lists)', async () => {
    const { list, ids } = five('Mit Anna', 'edit')
    const target = page.server.addList({ name: 'Später' })
    await custom(list.id)
    await fire(item(ids[0]), drag('dragstart'))
    expect(sideList(target.id)!.dataset.takes).toBe('false')
    await fire(item(ids[0]), drag('dragend'))
    expect(page.$$('entry-grip')).toHaveLength(5)
  })
})
