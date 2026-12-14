// @vitest-environment jsdom
/**
 * MARK-21 pinning and the home page: the pin on rows and in the entry's menu, the filter "Angeheftet" (also from
 * "Alle ansehen"), the home page's sections with their empty texts and links, "Startseite anpassen" with ticks, order,
 * a list and reset, no sections, the phone. The server's side stays `backend/tests/test_mark21.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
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
const sections = () => page.$$('home-section').map((node) => (node as HTMLElement).dataset.key)
const section = (key: string) => page.$$('home-section').find((node) => (node as HTMLElement).dataset.key === key) as HTMLElement
const titles = (root: Element) => [...root.querySelectorAll('[data-testid="entry-title"]')].map((node) => node.textContent)
const layoutRows = () => page.$$('home-layout-row').map((node) => (node as HTMLElement).dataset.key)

async function choose(element: Element | null, value: string): Promise<void> {
  const field = element as HTMLSelectElement
  await act(async () => {
    field.value = value
    field.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

function some() {
  const list = page.server.addList({ name: 'Reisen' })
  const a = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Alpha', created_at: '2026-12-01T10:00:00Z' })
  const b = entries.add({ url: 'https://example.com/b', listId: list.id, title: 'Beta', created_at: '2026-12-02T10:00:00Z', last_change: 'Preis gesunken auf 12 €', last_change_at: '2026-12-10T10:00:00Z' })
  return { list, a, b }
}

describe('MARK-21 pinning', () => {
  it('MARK-21 AC-1: "Anheften" in the menu "…" of a row pins the entry, which then carries a pin and offers "Lösen"', async () => {
    const { list, a } = some()
    await page.open(`/lists/${list.id}`)
    const row = page.$$('entry-row').find((node) => (node as HTMLElement).dataset.id === String(a.id))!
    expect(row.querySelector('[data-testid="entry-mark-pinned"]')).toBeNull()
    await page.click(row.querySelector('[data-testid="entry-details"]'))
    expect(page.$('entry-row-pin')!.textContent).toBe('Anheften')
    await page.click(page.$('entry-row-pin'))
    expect(calls('PUT', `/api/entries/${a.id}/pin`)).toHaveLength(1)
    const again = page.$$('entry-row').find((node) => (node as HTMLElement).dataset.id === String(a.id))!
    expect(again.querySelector('[data-testid="entry-mark-pinned"]')).not.toBeNull()
    await page.click(again.querySelector('[data-testid="entry-details"]'))
    expect(page.$('entry-row-pin')!.textContent).toBe('Lösen')
  })

  it('MARK-21 AC-1: "Anheften" in the menu of the entry\'s page, then "Lösen"', async () => {
    const { a } = some()
    await page.open(`/entries/${a.id}`)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-pin')!.textContent).toBe('Anheften')
    await page.click(page.$('entry-menu-pin'))
    expect(calls('PUT', `/api/entries/${a.id}/pin`)).toHaveLength(1)
    expect(page.$('entry-page')!.querySelector('[data-testid="entry-mark-pinned"]')).not.toBeNull()
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-pin')!.textContent).toBe('Lösen')
  })

  it('MARK-21 AC-3: the filter "Angeheftet" right after "Alle", with its number', async () => {
    const { list, a } = some()
    a.pinned_at = '2026-12-12T10:00:00Z'
    await page.open(`/lists/${list.id}`)
    const filters = page.$$('entries-filter-count').map((node) => node.parentElement!.dataset.testid)
    expect(filters.slice(0, 2)).toEqual(['entries-filter-all', 'entries-filter-pinned'])
    expect(page.$('entries-filter-pinned')!.textContent).toBe('Angeheftet 1')
    await page.click(page.$('entries-filter-pinned'))
    expect(titles(page.$('entries-rows')!)).toEqual(['Alpha'])
  })
})

describe('MARK-21 the home page', () => {
  it('MARK-21 AC-4, AC-5, AC-7: by default Angeheftet, Zuletzt geändert, Neueste; empty pins say how they come', async () => {
    some()
    await page.open('/')
    expect(sections()).toEqual(['pinned', 'changed', 'recent'])
    expect(section('pinned').querySelector('[data-testid="home-section-empty"]')!.textContent).toBe('Noch nichts angeheftet. Über „…“ › „Anheften“ holst du Einträge hierher.')
    expect(titles(section('changed'))).toEqual(['Beta'])
    expect(section('changed').textContent).toContain('Preis gesunken auf 12 €')
    expect(titles(section('recent'))).toEqual(['Beta', 'Alpha'])
    expect(section('recent').querySelector('[data-testid="home-section-count"]')!.textContent).toBe('2')
  })

  it('MARK-21 AC-7: without changes "Noch keine Änderungen."', async () => {
    const list = page.server.addList({ name: 'X' })
    entries.add({ url: 'https://example.com/x', listId: list.id })
    await page.open('/')
    expect(section('changed').querySelector('[data-testid="home-section-empty"]')!.textContent).toBe('Noch keine Änderungen.')
  })

  it('MARK-21 AC-5, AC-6, AC-7: "Alle ansehen" leads to the pinned filter, all entries and the recent changes', async () => {
    const { a } = some()
    a.pinned_at = '2026-12-12T10:00:00Z'
    await page.open('/')
    const links = page.$$('home-section-all').map((node) => node.getAttribute('href'))
    expect(links).toEqual(['/all?filter=pinned', '/changes', '/all'])
    await page.click(section('pinned').querySelector('[data-testid="home-section-all"]'))
    expect(page.$('entries-filter-pinned')!.getAttribute('aria-pressed')).toBe('true')
    expect(titles(page.$('entries-rows')!)).toEqual(['Alpha'])
  })

  it('MARK-21 AC-9, AC-8: the dialog orders, ticks, adds a list and saves; the list shows as a section', async () => {
    const { list } = some()
    await page.open('/')
    await page.click(page.$('home-adjust'))
    expect(layoutRows()).toEqual(['pinned', 'changed', 'recent'])
    await page.click(page.$$('home-layout-up')[2])
    expect(layoutRows()).toEqual(['pinned', 'recent', 'changed'])
    await page.click(page.$$('home-layout-check')[0])
    await choose(page.$('home-layout-add'), String(list.id))
    expect(layoutRows()).toEqual(['pinned', 'recent', 'changed', `list:${list.id}`])
    await page.click(page.$('home-layout-save'))
    expect(calls('PUT', '/api/home/layout').at(-1)!.body).toEqual({ sections: ['recent', 'changed', `list:${list.id}`] })
    expect(sections()).toEqual(['recent', 'changed', `list:${list.id}`])
    expect(section(`list:${list.id}`).querySelector('[data-testid="home-section-title"]')!.textContent).toBe('Reisen')
    expect(section(`list:${list.id}`).querySelector('[data-testid="home-section-all"]')!.getAttribute('href')).toBe(`/lists/${list.id}`)
  })

  it('MARK-21 AC-9: "Zurücksetzen" brings the default back, "Abbrechen" keeps nothing', async () => {
    some()
    page.home.layout = ['recent']
    await page.open('/')
    await page.click(page.$('home-adjust'))
    expect(layoutRows()).toEqual(['recent', 'pinned', 'changed'])
    await page.click(page.$('home-layout-reset'))
    expect(layoutRows()).toEqual(['pinned', 'changed', 'recent'])
    await page.click(page.$('home-layout-cancel'))
    expect(calls('PUT', '/api/home/layout')).toHaveLength(0)
    expect(sections()).toEqual(['recent'])
  })

  it('MARK-21 EC-3: no section chosen says so with "Startseite anpassen"', async () => {
    some()
    page.home.layout = []
    await page.open('/')
    expect(page.$('home-none')!.textContent).toContain('Keine Abschnitte gewählt.')
    expect(page.$('home-none')!.querySelector('[data-testid="home-adjust"]')).not.toBeNull()
  })

  it('MARK-21 AC-4: an account with nothing keeps the empty start of MARK-1', async () => {
    await page.open('/')
    expect(page.$('home-page')).toBeNull()
  })

  it('MARK-21 EC-6: on a phone the order moves with buttons big enough for a finger', async () => {
    windowWidth(true)
    some()
    await page.open('/')
    await page.click(page.$('home-adjust'))
    const up = page.$$('home-layout-up')[1]
    expect(up.className).toContain('h-9')
    await page.click(up)
    expect(layoutRows()).toEqual(['changed', 'pinned', 'recent'])
  })
})
