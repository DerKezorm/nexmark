// @vitest-environment jsdom
/**
 * MARK-19 several entries at once in the page: "Auswählen" in a list, in "Alle Einträge" and in the search, picking
 * by click, Shift and the space bar, "Alle auswählen" from the server, the four actions with their dialogs, the
 * answer with the skipped ones, "Rückgängig", the end by "Fertig", Escape or another list. The server's side stays
 * `backend/tests/test_mark19.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const picks = () => page.$$('entry-pick')
const pick = (id: number) => picks().find((node) => node.dataset.id === String(id))!
const chosen = () => picks().filter((node) => node.getAttribute('aria-checked') === 'true').map((node) => Number(node.dataset.id))
const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body

async function fire(element: Element | null, event: Event): Promise<void> {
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

/** A list with five entries, the newest first in the view. */
function five(name = 'Import') {
  const list = page.server.addList({ name })
  const made = [1, 2, 3, 4, 5].map((n) => entries.add({ url: `https://example.com/${n}`, listId: list.id, title: `Seite ${n}`, created_at: `2026-12-0${n}T10:00:00Z` }))
  return { list, ids: made.map((entry) => entry.id).reverse() }
}

describe('MARK-19 picking', () => {
  it('MARK-19 AC-1, AC-2: "Auswählen" puts a box before each row and the bar at the foot; a click picks instead of opening, Shift the stretch', async () => {
    const { list, ids } = five()
    await page.open(`/lists/${list.id}`)
    expect(page.$('bulk-bar')).toBeNull()
    await page.click(page.$('entries-select'))
    expect(picks()).toHaveLength(5)
    const bar = page.$('bulk-bar')!
    expect(page.$('bulk-count')!.textContent).toBe('0 ausgewählt')
    expect(['bulk-all', 'bulk-move', 'bulk-tags', 'bulk-archive', 'bulk-trash', 'bulk-done'].map((id) => bar.querySelector(`[data-testid="${id}"]`)?.textContent)).toEqual([
      'Alle auswählen',
      'Verschieben …',
      'Tags …',
      'Neu archivieren',
      'In den Papierkorb',
      'Fertig',
    ])
    expect(page.$('bulk-move')!.hasAttribute('disabled')).toBe(true)
    // A click on the title picks; the link does not open.
    const title = pick(ids[1]).querySelector('[data-testid="entry-title"]')!
    const click = new MouseEvent('click', { bubbles: true, cancelable: true })
    await fire(title, click)
    expect(click.defaultPrevented).toBe(true)
    expect(chosen()).toEqual([ids[1]])
    await fire(pick(ids[3]), new MouseEvent('click', { bubbles: true, cancelable: true, shiftKey: true }))
    expect(chosen()).toEqual([ids[1], ids[2], ids[3]])
    expect(page.$('bulk-count')!.textContent).toBe('3 ausgewählt')
    await page.click(pick(ids[2]))
    expect(chosen()).toEqual([ids[1], ids[3]])
    expect(page.$('bulk-move')!.hasAttribute('disabled')).toBe(false)
  })

  it('MARK-19 EC-10: the space bar picks the row with the focus', async () => {
    const { list, ids } = five()
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    expect(pick(ids[0]).getAttribute('tabindex')).toBe('0')
    await fire(pick(ids[0]), new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true }))
    expect(chosen()).toEqual([ids[0]])
  })

  it('MARK-19 AC-9: "Fertig", Escape and another list end the selection without a change', async () => {
    const { list, ids } = five()
    const other = page.server.addList({ name: 'Anders' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(page.$('bulk-done'))
    expect(page.$('bulk-bar')).toBeNull()
    expect(picks()).toHaveLength(0)
    await page.click(page.$('entries-select'))
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    await page.settle()
    expect(page.$('bulk-bar')).toBeNull()
    await page.click(page.$('entries-select'))
    await page.click(sidebar().querySelector(`[data-list="${other.id}"]`))
    expect(page.$('bulk-bar')).toBeNull()
    expect(calls('POST', '/api/entries/bulk')).toHaveLength(0)
  })

  it('MARK-19 AC-3, EC-7: "Alle auswählen" takes the entries not loaded yet too, at most 1,000, and the picks stay while more loads', async () => {
    const list = page.server.addList({ name: 'Viele' })
    for (let n = 0; n < 1002; n++) entries.add({ url: `https://example.com/${n}`, listId: list.id, created_at: new Date(Date.UTC(2026, 0, 1) + n * 60_000).toISOString() })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    const first = Number(picks()[0].dataset.id)
    await page.click(picks()[0])
    await page.click(page.$('entries-more'))
    expect(picks()).toHaveLength(100)
    expect(chosen()).toEqual([first])
    await page.click(page.$('bulk-all'))
    expect(calls('GET', '/api/entries/ids').at(-1)!.path).toBe('/api/entries/ids')
    expect(page.$('bulk-count')!.textContent).toBe('1000 ausgewählt')
    expect(page.$('bulk-limit')!.textContent).toBe('Höchstens 1.000 auf einmal')
  })

  it('MARK-19 AC-10: a selection of read-only entries locks the actions and says why', async () => {
    const shared = page.server.shareIn('Geteilt', ANNA, 'read')
    entries.add({ url: 'https://example.com/r', listId: shared.id })
    await page.open(`/lists/${shared.id}`)
    await page.click(page.$('entries-select'))
    await page.click(picks()[0])
    expect(page.$('bulk-read-only')!.textContent).toBe('In dieser Auswahl darfst du nichts ändern.')
    for (const id of ['bulk-move', 'bulk-tags', 'bulk-archive', 'bulk-trash']) expect(page.$(id)!.hasAttribute('disabled')).toBe(true)
  })
})

describe('MARK-19 the actions', () => {
  it('MARK-19 AC-4, AC-8: "Verschieben …" offers the lists the account may move into and says what moved and what was skipped', async () => {
    const { list, ids } = five()
    const target = page.server.addList({ name: 'Reisen' })
    const below = page.server.addList({ name: 'Italien', parent_id: target.id })
    page.server.shareIn('Nur lesen', ANNA, 'read')
    entries.add({ url: 'https://example.com/1', listId: below.id })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(pick(ids[4]))
    await page.click(page.$('bulk-move'))
    expect(document.body.textContent).toContain('2 Einträge verschieben')
    const options = [...page.$('bulk-move-target')!.querySelectorAll('option')].map((node) => node.textContent)
    expect(options).toEqual(['Eingang', 'Import', 'Reisen', 'Reisen › Italien'])
    await choose(page.$('bulk-move-target'), String(below.id))
    await page.click(page.$('bulk-move-save'))
    const sent = calls('POST', '/api/entries/bulk').at(-1)!.body as Record<string, unknown>
    expect(sent).toMatchObject({ action: 'move', ids: [ids[0], ids[4]], target: below.id })
    expect(page.$('bulk-notice')!.textContent).toContain('1 Eintrag verschoben · 1 übersprungen: 1 liegt schon in der Ziel-Liste')
    expect(page.$('bulk-bar')).toBeNull()
    expect(picks()).toHaveLength(0)
    expect(page.$$('entry-row')).toHaveLength(4)
  })

  it('MARK-19 AC-5: "Tags …" adds by default and replaces on choice', async () => {
    const { list, ids } = five()
    entries.entries.find((entry) => entry.id === ids[0])!.tags = ['Juli']
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(pick(ids[1]))
    await page.click(page.$('bulk-tags'))
    expect(document.body.textContent).toContain('Tags für 2 Einträge')
    expect(page.$('bulk-tags-save')!.hasAttribute('disabled')).toBe(true)
    const field = page.$('bulk-tags-dialog')!.querySelector('input')!
    await page.type(field, 'See')
    await fire(field, new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    await page.click(page.$('bulk-tags-save'))
    expect(calls('POST', '/api/entries/bulk').at(-1)!.body).toMatchObject({ action: 'tags', ids: [ids[0], ids[1]], tags: ['See'], mode: 'add' })
    expect(entries.entries.find((entry) => entry.id === ids[0])!.tags).toEqual(['Juli', 'See'])
    expect(page.$('bulk-notice')!.textContent).toContain('Tags von 2 Einträgen geändert')
    // "Ersetzen" with nothing takes all tags away.
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(page.$('bulk-tags'))
    await page.click([...page.$('bulk-tags-mode')!.querySelectorAll('button')].find((node) => node.textContent === 'Ersetzen')!)
    expect(page.$('bulk-tags-clear')).not.toBeNull()
    await page.click(page.$('bulk-tags-save'))
    expect(calls('POST', '/api/entries/bulk').at(-1)!.body).toMatchObject({ mode: 'replace', tags: [] })
    expect(entries.entries.find((entry) => entry.id === ids[0])!.tags).toEqual([])
  })

  it('MARK-19 AC-6, EC-5: "In den Papierkorb" asks, sends one key per question, and "Rückgängig" brings exactly these back', async () => {
    const { list, ids } = five()
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(pick(ids[1]))
    await page.click(page.$('bulk-trash'))
    expect(document.body.textContent).toContain('2 Einträge in den Papierkorb legen?')
    const confirm = page.$('bulk-trash-dialog')!.querySelector<HTMLElement>('[data-kind="danger"]')!
    await page.click(confirm)
    expect(page.$('bulk-notice')!.textContent).toContain('2 Einträge im Papierkorb')
    expect(page.$$('entry-row')).toHaveLength(3)
    await page.click(page.$('bulk-undo'))
    const sent = calls('POST', '/api/entries/bulk')
    expect(sent.map((call) => (call.body as { action: string }).action)).toEqual(['trash', 'restore'])
    expect((sent[1].body as { ids: number[] }).ids).toEqual([ids[0], ids[1]])
    expect(page.$('bulk-notice')!.textContent).toContain('2 Einträge zurückgeholt')
    expect(page.$$('entry-row')).toHaveLength(5)
  })

  it('MARK-19 AC-7, MARK-36 AC-2: "Neu archivieren" opens the dialog of a job that names entries of the home network as skipped', async () => {
    const { list, ids } = five()
    page.server.extra.unshift((method, path, body) => {
      if (path === '/api/rearchive/plan') return [200, { count: 1, skipped: { home_network: 1 }, has_sublists: false, bytes: 2048 }]
      if (path === '/api/rearchive' && method === 'POST') return [201, { job: null, plan: { count: 1, skipped: {}, has_sublists: false, bytes: 0, body } }]
      return null
    })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    await page.click(pick(ids[1]))
    await page.click(page.$('bulk-archive'))
    expect(calls('POST', '/api/rearchive/plan').at(-1)!.body).toEqual({ ids: [ids[0], ids[1]] })
    expect(page.$('rearchive-question')!.textContent).toBe('1 Eintrag neu archivieren?')
    expect(page.$('rearchive-skipped')!.textContent).toBe('Übersprungen: 1 im Heimnetz')
    await page.click(page.$('rearchive-start'))
    expect(calls('POST', '/api/rearchive').at(-1)!.body).toMatchObject({ ids: [ids[0], ids[1]] })
    expect(calls('POST', '/api/entries/bulk')).toHaveLength(0)
    expect(page.$('rearchive-dialog')).toBeNull()
    expect(page.$('bulk-bar')).toBeNull()
  })

  it('MARK-19 EC-6: without a connection the dialog says nothing started and the selection stays', async () => {
    const { list, ids } = five()
    page.server.extra.unshift((_method, path) => (path === '/api/rearchive/plan' ? [200, { count: 1, skipped: {}, has_sublists: false, bytes: 0 }] : null))
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    await page.click(pick(ids[0]))
    page.server.drops.add('POST /api/rearchive')
    await page.click(page.$('bulk-archive'))
    await page.click(page.$('rearchive-start'))
    expect(page.$('rearchive-problem')!.textContent).toBe('Keine Verbindung. Nichts gestartet.')
    expect(chosen()).toEqual([ids[0]])
  })
})

describe('MARK-19 elsewhere', () => {
  it('MARK-19 AC-1: "Alle Einträge" and tiles have the boxes too', async () => {
    const { list } = five()
    page.server.lists.find((each) => each.id === list.id)!.own_view = 'tiles'
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    expect(page.$$('entry-tile')).toHaveLength(5)
    expect(picks()).toHaveLength(5)
    await page.open('/all')
    await page.click(page.$('entries-select'))
    expect(picks().length).toBeGreaterThanOrEqual(5)
  })

  it('MARK-19 AC-1, AC-3: the hits of the search can be picked, and "Alle auswählen" takes every hit of the same search', async () => {
    const { ids } = five()
    await page.open('/search?q=Seite')
    await page.click(page.$('entries-select'))
    expect(picks()).toHaveLength(5)
    await page.click(page.$('bulk-all'))
    expect(page.server.calls.filter((call) => call.path === '/api/search/ids')).toHaveLength(1)
    expect(chosen().sort()).toEqual([...ids].sort())
    await page.click(page.$('bulk-trash'))
    await page.click(page.$('bulk-trash-dialog')!.querySelector<HTMLElement>('[data-kind="danger"]'))
    expect(page.$('bulk-notice')!.textContent).toContain('5 Einträge im Papierkorb')
  })
})
