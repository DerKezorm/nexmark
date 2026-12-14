// @vitest-environment jsdom
/**
 * MARK-20 the page "Tags": the place in the sidebar and the phone's overview, the rows with their numbers, search and
 * sorting, a click into the search, renaming with the question before merging, merging, deleting, the hint for
 * read-only entries, the empty page and names as text. The server's side stays `backend/tests/test_mark20.py`.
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

const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body
const names = () => page.$$('tag-name').map((node) => node.textContent)
const calls = (path: string) => page.server.calls.filter((call) => call.method === 'POST' && call.path === path)
const row = (name: string) => page.$$('tag-row').find((node) => node.querySelector('[data-testid="tag-name"]')?.textContent === name)!

async function choose(element: Element | null, value: string): Promise<void> {
  const field = element as HTMLSelectElement
  await act(async () => {
    field.value = value
    field.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function menu(name: string, action: string): Promise<void> {
  await page.click(row(name).querySelector('[data-testid="tag-more"]'))
  await page.click(page.$(`tag-menu-${action}`))
}

function some() {
  const list = page.server.addList({ name: 'Küche' })
  entries.add({ url: 'https://example.com/a', listId: list.id, tags: ['Rezept', 'Abend'] })
  entries.add({ url: 'https://example.com/b', listId: list.id, tags: ['Rezept'] })
  entries.add({ url: 'https://example.com/c', listId: list.id, tags: ['Rezepte', 'Äpfel'] })
  return list
}

describe('MARK-20 the page', () => {
  it('MARK-20 AC-1, AC-2: "Tags" below "Alle Einträge" lists the tags by name with their numbers, searchable and sortable', async () => {
    some()
    await page.open('/all')
    const places = [...sidebar().querySelectorAll('a')].map((node) => node.dataset.testid).filter(Boolean)
    expect(places.indexOf('sidebar-tags')).toBe(places.indexOf('sidebar-all') + 1)
    await page.click(sidebar().querySelector('[data-testid="sidebar-tags"]'))
    expect(page.where()).toBe('/tags')
    expect(names()).toEqual(['Abend', 'Äpfel', 'Rezept', 'Rezepte'])
    expect(page.$$('tag-count').map((node) => node.textContent)).toEqual(['1 Eintrag', '1 Eintrag', '2 Einträge', '1 Eintrag'])
    await page.type(page.$('tags-search'), 'APF')
    expect(names()).toEqual(['Äpfel'])
    await page.type(page.$('tags-search'), '')
    await choose(page.$('tags-sort'), 'count')
    expect(names()[0]).toBe('Rezept')
  })

  it('MARK-20 AC-3: a click on a name searches the tag over every list', async () => {
    some()
    await page.open('/tags')
    await page.click(row('Rezept').querySelector('[data-testid="tag-name"]'))
    expect(page.where()).toBe('/search?tag=Rezept')
  })

  it('MARK-20 EC-3, EC-6: the empty page says how tags come; names with HTML show as text', async () => {
    await page.open('/tags')
    expect(page.$('tags-empty')!.textContent).toBe('Noch keine Tags. Tags gibst du einem Eintrag in seiner Ansicht.')
    page.close()
    page = await makePage()
    const list = page.server.addList({ name: 'X' })
    page.entries.add({ url: 'https://example.com/x', listId: list.id, tags: ['<script>alert(1)</script>'] })
    await page.open('/tags')
    expect(names()).toEqual(['<script>alert(1)</script>'])
    expect(page.$('tags-rows')!.querySelector('script')).toBeNull()
  })

  it('MARK-20 EC-8: the phone overview has "Tags" too', async () => {
    windowWidth(true)
    await page.open('/lists')
    expect(page.$('lists-overview')!.querySelector('[data-testid="sidebar-tags"]')).not.toBeNull()
  })
})

describe('MARK-20 changing a tag', () => {
  it('MARK-20 AC-4: "Umbenennen …" gives the entries the new name', async () => {
    some()
    await page.open('/tags')
    await menu('Abend', 'rename')
    const field = page.$('tag-rename-name') as HTMLInputElement
    expect(field.value).toBe('Abend')
    await page.type(field, 'Abendessen')
    await page.click(page.$('tag-rename-save'))
    expect(calls('/api/tags/rename').at(-1)!.body).toEqual({ from: 'Abend', to: 'Abendessen', merge: false })
    expect(names()).toEqual(['Abendessen', 'Äpfel', 'Rezept', 'Rezepte'])
    expect(page.$('tags-notice')!.textContent).toBe('1 Eintrag geändert.')
  })

  it('MARK-20 AC-5: a name that exists asks "Zusammenführen?" and merges on yes', async () => {
    some()
    await page.open('/tags')
    await menu('Rezept', 'rename')
    await page.type(page.$('tag-rename-name'), 'rezepte')
    await page.click(page.$('tag-rename-save'))
    expect(document.body.textContent).toContain('Den Tag „Rezepte“ gibt es schon. Zusammenführen?')
    await page.click(page.$('tag-join-dialog')!.querySelector('[data-kind="primary"]'))
    expect(calls('/api/tags/rename').at(-1)!.body).toEqual({ from: 'Rezept', to: 'Rezepte', merge: true })
    expect(names()).toEqual(['Abend', 'Äpfel', 'Rezepte'])
    expect(row('Rezepte').querySelector('[data-testid="tag-count"]')!.textContent).toBe('3 Einträge')
  })

  it('MARK-20 AC-6: "Zusammenführen mit …" offers the other tags', async () => {
    some()
    await page.open('/tags')
    await menu('Rezepte', 'merge')
    const options = [...page.$('tag-merge-target')!.querySelectorAll('option')].map((node) => node.textContent)
    expect(options).toEqual(['Abend', 'Äpfel', 'Rezept'])
    await choose(page.$('tag-merge-target'), 'Rezept')
    await page.click(page.$('tag-merge-save'))
    expect(calls('/api/tags/merge').at(-1)!.body).toEqual({ from: 'Rezepte', to: 'Rezept' })
    expect(names()).toEqual(['Abend', 'Äpfel', 'Rezept'])
  })

  it('MARK-20 AC-7, AC-8: "Löschen …" asks with the number and names the read-only entries that keep the tag', async () => {
    const list = some()
    const shared = page.server.shareIn('Geteilt', ANNA, 'read')
    entries.add({ url: 'https://example.com/r', listId: shared.id, tags: ['Rezept'] })
    void list
    await page.open('/tags')
    await menu('Rezept', 'delete')
    const dialog = page.$('tag-delete-dialog')!.closest('[role="dialog"]') ?? page.$('tag-delete-dialog')!
    expect(dialog.textContent).toContain('Tag „Rezept“ von 2 Einträgen entfernen?')
    expect(dialog.textContent).toContain('Die Einträge bleiben. 1 Eintrag in Listen, die du nur lesen kannst, behält den Tag.')
    await page.click(page.$('tag-delete-dialog')!.querySelector('[data-kind="danger"]'))
    expect(calls('/api/tags/delete').at(-1)!.body).toEqual({ name: 'Rezept' })
    expect(page.$('tags-notice')!.textContent).toBe('2 Einträge geändert. 1 behält den alten Tag.')
    expect(row('Rezept').querySelector('[data-testid="tag-count"]')!.textContent).toBe('1 Eintrag')
  })

  it('MARK-20 EC-1: an empty name is refused before sending, the server\'s refusal is shown', async () => {
    some()
    await page.open('/tags')
    await menu('Abend', 'rename')
    await page.type(page.$('tag-rename-name'), '   ')
    expect(page.$('tag-rename-save')!.hasAttribute('disabled')).toBe(true)
    await page.type(page.$('tag-rename-name'), 'x'.repeat(60))
    page.server.failures.set('POST /api/tags/rename', { status: 422, code: 'tag_too_long', values: { most: 50 } })
    await page.click(page.$('tag-rename-save'))
    expect(page.$('tag-problem')!.textContent).toContain('50')
  })
})
