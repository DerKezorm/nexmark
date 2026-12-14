// @vitest-environment jsdom
/**
 * MARK-3 Einträge as the page shows them: the dialog "Link speichern" in its four states (AC-1, EC-1, EC-2, EC-4) with
 * double clicks and a lost connection (EC-10, EC-11), the rows and tiles of a list (AC-5, AC-6, AC-12), filters,
 * sorting, search and pages (AC-7, AC-8, AC-9, EC-7), the details (AC-2, AC-11, AC-13), tags (AC-10, AC-15), moving,
 * copying, deleting and the trash (AC-3, AC-4, AC-14), "Lesen" (EC-6), texts as text (EC-5) and an entry gone while
 * open (EC-12). The server's side is `backend/tests/test_mark3.py`.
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
const lastQuery = () => {
  const found = page.server.calls.filter((call) => call.method === 'GET' && call.path === '/api/entries').at(-1)
  return found ? found : null
}

async function fire(element: Element | null, event: Event): Promise<void> {
  if (!element) throw new Error('nothing to fire at')
  await act(async () => {
    element.dispatchEvent(event)
  })
  await page.settle()
}

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function typeArea(element: Element | null, value: string): Promise<void> {
  const area = element as HTMLTextAreaElement
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!
  await act(async () => {
    setter.call(area, value)
    area.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await page.settle()
}

async function address(value: string): Promise<void> {
  await page.type(page.$('save-url'), value)
  await fire(page.$('save-url'), new FocusEvent('focusout', { bubbles: true }))
}

/** The GET of the entries with its query, as the page asked last. */
async function asked(): Promise<URLSearchParams> {
  await page.settle()
  return page.server.query
}

describe('MARK-3 the dialog "Link speichern"', () => {
  it('MARK-3 AC-1: address, "Von der Seite geholt", list with "(von Name)", title, note, tags, watcher line; "Speichern" puts the entry into the list', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', watch_defaults: [{ kind: 'price', every: '6h' }] })
    page.server.shareIn('Küche neu', ANNA, 'edit')
    page.server.shareIn('Nur lesen', ANNA, 'read')
    entries.previews.set('https://ferienhaus.example.com/haus', { title: 'Ferienhaus am See – Haus Lindenhof' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    expect(document.querySelector('[role="dialog"]')!.getAttribute('aria-label')).toBe('Link speichern')
    const options = [...(page.$('save-list') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(options).toEqual(['Eingang', 'Urlaub 2027', 'Küche neu (von Anna)'])
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(list.id))
    expect(page.$('save-watch-line')!.textContent).toBe('Wächter: Preis · alle 6 Std.')
    expect(page.$('save-watchers')!.textContent).toContain('Vorgabe der Liste „Urlaub 2027“')
    await address('  https://ferienhaus.example.com/haus ')
    expect(page.$('save-fetched')!.textContent).toContain('Von der Seite geholt')
    expect(page.$('save-fetched-title')!.textContent).toBe('Ferienhaus am See – Haus Lindenhof')
    await typeArea(page.$('save-note'), 'Steg am Haus')
    await page.type(page.$('tag-input'), 'Juli')
    await fire(page.$('tag-input'), new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await page.click(page.$('save-go'))
    const [made] = calls('POST', '/api/entries')
    expect(made.body).toMatchObject({ url: 'https://ferienhaus.example.com/haus', list_id: list.id, note: 'Steg am Haus', tags: ['Juli'] })
    // No own title: the page's counts (AC-1).
    expect(made.body).not.toHaveProperty('title')
    expect(String((made.body as { key: string }).key)).toMatch(/^[0-9a-f]{24}$/)
    expect(page.$('save-dialog')).toBeNull()
    expect(page.$$('entry-title').map((node) => node.textContent)).toEqual(['Ferienhaus am See – Haus Lindenhof'])
  })

  it('MARK-3 EC-1: no web address: the sentence, "Speichern" off', async () => {
    await page.open('/all')
    await page.click(page.$('save-link'))
    for (const bad of ['hallo', 'javascript:alert(1)', 'file:///etc/passwd', 'ftp://example.com/x']) {
      await address(bad)
      expect(page.$('save-invalid')!.textContent).toBe('Das ist keine Web-Adresse. Sie beginnt mit https:// oder http://.')
      expect((page.$('save-go') as HTMLButtonElement).disabled).toBe(true)
    }
    await address('https://example.com/')
    expect(page.$('save-invalid')).toBeNull()
  })

  it('MARK-3 EC-2, EC-3: a page already in the list (also with utm_): the sentence, "Abbrechen" and "Eintrag öffnen", no second entry', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    const first = entries.add({ url: 'https://bergblick.example.org/', listId: list.id, title: 'Hotel Bergblick', added_by: ANNA, created_at: '2026-12-11T10:00:00Z' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await address('https://bergblick.example.org/?utm_source=mail')
    expect(page.$('save-duplicate-text')!.textContent).toBe('Diese Seite liegt schon in „Urlaub 2027“ als „Hotel Bergblick“, von Anna am 11.12.2026 gespeichert.')
    expect(page.$('save-cancel')!.textContent).toBe('Abbrechen')
    await page.click(page.$('save-open-existing'))
    expect(page.where()).toBe(`/entries/${first.id}`)
    expect(calls('POST', '/api/entries')).toHaveLength(0)
  })

  it('MARK-3 EC-4: the page does not answer: the sentence, saving still works', async () => {
    entries.previews.set('https://slow.example.com/', { state: 'failed' })
    await page.open('/all')
    await page.click(page.$('save-link'))
    await address('https://slow.example.com/')
    expect(page.$('save-no-answer')!.textContent).toBe('Die Seite antwortet gerade nicht. Du kannst trotzdem speichern; Titel und Bild holt nexmark beim nächsten Versuch.')
    expect((page.$('save-go') as HTMLButtonElement).disabled).toBe(false)
    await page.click(page.$('save-go'))
    expect(calls('POST', '/api/entries')[0].body).toMatchObject({ url: 'https://slow.example.com/', list_id: page.server.inbox.id })
  })

  it('MARK-3 EC-10: a double click on "Speichern" sends once', async () => {
    await page.open('/all')
    await page.click(page.$('save-link'))
    await address('https://example.com/a')
    page.server.hold.add('POST /api/entries')
    await page.click(page.$('save-go'))
    await page.click(page.$('save-go'))
    expect(calls('POST', '/api/entries')).toHaveLength(1)
  })

  it('MARK-3 EC-11: the connection drops while saving: inputs stay, a hint, no entry', async () => {
    await page.open('/all')
    await page.click(page.$('save-link'))
    await address('https://example.com/a')
    await typeArea(page.$('save-note'), 'Bleibt da')
    page.server.drops.add('POST /api/entries')
    await page.click(page.$('save-go'))
    expect(page.$('save-problem')!.textContent).toBe('Die Verbindung ist abgebrochen. Deine Eingaben sind noch da; versuch es gleich noch einmal.')
    expect((page.$('save-url') as HTMLInputElement).value).toBe('https://example.com/a')
    expect((page.$('save-note') as HTMLTextAreaElement).value).toBe('Bleibt da')
    expect(entries.entries).toHaveLength(0)
    await page.click(page.$('save-go'))
    expect(entries.entries).toHaveLength(1)
  })
})

describe('MARK-3 the list of entries', () => {
  it('MARK-3 AC-5, AC-6: a row shows letter, title, marks, change sentence, site · who · when, tags, watcher, votes; the title opens the page in a new tab', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    entries.add({ url: 'https://wanderkarte.example.org/', listId: list.id, title: 'Wanderkarte', watchers: [], created_at: '2026-11-28T10:00:00Z' })
    entries.add({
      url: 'https://ferienhaus.example.com/haus', listId: list.id, title: 'Ferienhaus am See', changed: true, last_change: 'Preis von 1.240 € auf 1.090 € gefallen (−12 %)',
      tags: ['Juli', 'See'], watchers: [{ kind: 'price', every: '6h' }], votes: 2, added_by: ANNA,
    })
    await page.open(`/lists/${list.id}`)
    const [first, second] = page.$$('entry-row')
    const title = first.querySelector<HTMLAnchorElement>('[data-testid="entry-title"]')!
    expect(title.textContent).toBe('Ferienhaus am See')
    expect(title.getAttribute('href')).toBe('https://ferienhaus.example.com/haus')
    expect(title.getAttribute('target')).toBe('_blank')
    expect(title.getAttribute('rel')).toContain('noopener')
    expect(first.querySelector('[data-testid="entry-thumb"]')!.textContent).toBe('F')
    expect(first.querySelector('[data-testid="entry-mark-changed"]')!.textContent).toBe('Neu geändert')
    expect(first.querySelector('[data-testid="entry-change"]')!.textContent).toBe('Preis von 1.240 € auf 1.090 € gefallen (−12 %)')
    expect(first.querySelector('[data-testid="entry-meta"]')!.textContent).toMatch(/^ferienhaus\.example\.com · von Anna · heute, \d\d:\d\d$/)
    expect([...first.querySelectorAll('[data-testid="entry-tag"]')].map((node) => node.textContent)).toEqual(['Juli', 'See'])
    expect(first.querySelector('[data-testid="entry-watch"]')!.textContent).toBe('Preis · 6 Std.')
    expect(first.querySelector('[data-testid="entry-votes"]')!.textContent).toBe('2 dafür')
    expect(second.querySelector('[data-testid="entry-watch"]')!.textContent).toBe('kein Wächter')
    expect(second.querySelector('[data-testid="entry-meta"]')!.textContent).toContain('28.11.2026')
    // The details through their own button (AC-6).
    await page.click(first.querySelector('[data-testid="entry-details"]'))
    expect(page.$('entry-row-open')!.textContent).toBe('Details')
    await page.click(page.$('entry-row-open'))
    expect(page.where()).toMatch(/^\/entries\/\d+$/)
  })

  it('MARK-3 AC-5: a dead page shows "Seite tot"; an address in the home network says it is not fetched', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://camping.example.com/', listId: list.id, title: 'Camping Nordsee', dead: true, last_change: 'Antwortet seit 2 Tagen mit 404' })
    entries.add({ url: 'http://192.168.0.5/', listId: list.id, fetch_state: 'local' })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entry-mark-dead')!.textContent).toBe('Seite tot')
    expect(page.$$('entry-meta').filter((node) => node.textContent!.includes('Heimnetz, wird nicht abgerufen')).map((node) => node.textContent!.split(' · ')[0])).toEqual(['192.168.0.5'])
  })

  it('MARK-3 AC-7: the filters carry their numbers and ask the server for their entries', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://example.com/a', listId: list.id, changed: true })
    entries.add({ url: 'https://example.com/b', listId: list.id, watchers: [{ kind: 'any', every: '1d' }] })
    entries.add({ url: 'https://example.com/c', listId: list.id, dead: true, watchers: [] })
    await page.open(`/lists/${list.id}`)
    const label = (name: string) => page.$(`entries-filter-${name}`)!.textContent
    expect([label('all'), label('changed'), label('watched'), label('dead')]).toEqual(['Alle 3', 'Geändert 1', 'Mit Wächter 1', 'Seite tot 1'])
    await page.click(page.$('entries-filter-dead'))
    expect((await asked()).get('filter')).toBe('dead')
    expect(page.$$('entry-row')).toHaveLength(1)
    expect(page.$('entries-filter-dead')!.getAttribute('aria-pressed')).toBe('true')
  })

  it('MARK-3 AC-8: "Sortieren" offers the five orders; price and votes turn round', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open(`/lists/${list.id}`)
    const options = [...(page.$('entries-sort') as HTMLSelectElement).options].map((option) => option.textContent)
    // A list also has its own order (MARK-28 AC-4).
    expect(options).toEqual(['Neueste zuerst', 'Zuletzt geändert', 'Titel', 'Preis', 'Meiste Stimmen', 'Eigene Reihenfolge'])
    expect((page.$('entries-sort') as HTMLSelectElement).value).toBe('newest')
    expect(page.$('entries-direction')).toBeNull()
    await choose(page.$('entries-sort'), 'price')
    expect((await asked()).get('sort')).toBe('price')
    await page.click(page.$('entries-direction'))
    expect((await asked()).get('direction')).toBe('desc')
    await choose(page.$('entries-sort'), 'votes')
    expect((await asked()).get('direction')).toBeNull()
  })

  it('MARK-3 AC-9 with MARK-9 AC-4: "In der Liste suchen" shows the search\'s hits of this list instead of the rows', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Größe 42' })
    entries.add({ url: 'https://example.com/b', listId: list.id, title: 'Anderes' })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entries-search')!.getAttribute('placeholder')).toBe('In der Liste suchen')
    await page.type(page.$('entries-search'), 'größe')
    const query = await asked()
    expect(page.server.calls.at(-1)!.path).toBe('/api/search')
    expect(query.get('q')).toBe('größe')
    expect(query.get('list_id')).toBe(String(list.id))
    expect(page.$$('search-hit-title').map((node) => node.textContent)).toEqual(['Größe 42'])
    expect(page.$('entries-rows')).toBeNull()
    expect(page.$('entries-sort')).toBeNull()
    await page.type(page.$('entries-search'), '')
    expect(page.$$('entry-title')).toHaveLength(2)
  })

  it('MARK-3 AC-12: the view "Kacheln" shows tiles with the big picture', async () => {
    const list = page.server.addList({ name: 'Urlaub', default_view: 'tiles' })
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Haus' })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entries-tiles')).not.toBeNull()
    expect(page.$$('entry-tile')).toHaveLength(1)
    await page.click(page.$('list-view-rows'))
    expect(page.$('entries-rows')).not.toBeNull()
  })

  it('MARK-3 EC-7: a long list comes a page at a time with "Mehr laden"', async () => {
    const list = page.server.addList({ name: 'Viel' })
    for (let n = 0; n < 60; n++) entries.add({ url: `https://example.com/${n}`, listId: list.id, created_at: new Date(Date.UTC(2026, 0, 1, 0, 0, 60 - n)).toISOString() })
    await page.open(`/lists/${list.id}`)
    expect(page.$$('entry-row')).toHaveLength(50)
    expect(lastQuery()).not.toBeNull()
    await page.click(page.$('entries-more'))
    expect(page.server.query.get('cursor')).toBe('50')
    expect(page.$$('entry-row')).toHaveLength(60)
    expect(page.$('entries-more')).toBeNull()
  })

  it('MARK-3 AC-15 with MARK-9 AC-3: a click on a tag opens the search with it over every list', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const other = page.server.addList({ name: 'Andere' })
    entries.add({ url: 'https://example.com/a', listId: list.id, tags: ['Juli'] })
    entries.add({ url: 'https://example.com/b', listId: list.id, tags: [] })
    entries.add({ url: 'https://example.com/c', listId: other.id, tags: ['juli'] })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entry-tag'))
    expect(page.where()).toBe('/search?tag=Juli')
    expect(page.$('search-tag')!.textContent).toBe('Tag: Juli')
    expect(page.$$('search-hit')).toHaveLength(2)
  })

  it('MARK-2 AC-11 with MARK-3: "Alle Einträge" shows the entries of every list with their list', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const shared = page.server.shareIn('Küche neu', ANNA, 'read')
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Eins' })
    entries.add({ url: 'https://example.com/b', listId: shared.id, title: 'Zwei' })
    await page.open('/all')
    expect(page.$$('entry-title').map((node) => node.textContent).sort()).toEqual(['Eins', 'Zwei'])
    expect(page.$$('entry-meta').map((node) => node.textContent!.split(' · ')[0]).sort()).toEqual(['Küche neu', 'Urlaub'])
  })

  it('MARK-3 EC-5: HTML in a title, a note or a tag stays text', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: '<img src=x onerror=alert(1)>', note: '<script>x</script>', tags: ['<b>t</b>'] })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entry-title')!.textContent).toBe('<img src=x onerror=alert(1)>')
    expect(document.querySelector('img[src="x"]')).toBeNull()
    expect(page.$('entry-tag')!.textContent).toBe('<b>t</b>')
    page.close()
    page = await makePage()
    entries = page.entries
    page.server.addList({ ...list })
    entries.entries.push({ ...entry, deleted_at: null, deleted_by: null })
    await page.open(`/entries/${entry.id}`)
    expect(page.$('entry-page-title')!.textContent).toBe('<img src=x onerror=alert(1)>')
    expect((page.$('entry-note') as HTMLTextAreaElement).value).toBe('<script>x</script>')
    expect(document.querySelector('script')).toBeNull()
  })
})

describe('MARK-3 the details of an entry', () => {
  it('MARK-3 AC-13, AC-6, AC-11: back to the list, title, address ↗, change, "Verschieben …", "…", "Seite öffnen", note, tags with "+ Tag", list, "Hinzugefügt von"', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    const wishes = page.server.addList({ name: 'Wunschliste' })
    const entry = entries.add({ url: 'https://ferienhaus.example.com/haus', listId: list.id, title: 'Ferienhaus am See', note: 'Steg am Haus', tags: ['Juli'], last_change: 'Preis gefallen', last_change_at: new Date().toISOString(), added_by: ANNA })
    entries.add({ url: 'https://ferienhaus.example.com/haus?utm_source=x', listId: wishes.id })
    await page.open(`/entries/${entry.id}`)
    expect(page.$('entry-back')!.textContent).toBe('‹ Urlaub 2027')
    expect(page.$('entry-page-title')!.textContent).toBe('Ferienhaus am See')
    expect(page.$('entry-url')!.textContent).toBe('ferienhaus.example.com/haus ↗')
    expect(page.$('entry-also-in')!.textContent).toBe('Steht auch in Wunschliste, dort mit eigenem Archiv und Wächter.')
    expect(page.$('entry-page-change')!.textContent).toMatch(/^Preis gefallen · heute, \d\d:\d\d$/)
    expect(page.$('entry-move')!.textContent).toBe('Verschieben …')
    expect(page.$('entry-more')).not.toBeNull()
    const open = page.$('entry-open') as HTMLAnchorElement
    expect(open.textContent).toBe('Seite öffnen')
    expect(open.getAttribute('href')).toBe('https://ferienhaus.example.com/haus')
    expect(open.getAttribute('target')).toBe('_blank')
    expect((page.$('entry-note') as HTMLTextAreaElement).value).toBe('Steg am Haus')
    expect(page.$('tag-chip')!.textContent).toBe('Juli')
    expect(page.$('tag-input')!.getAttribute('placeholder')).toBe('+ Tag')
    expect(page.$('entry-page-list')!.textContent).toBe('Urlaub 2027')
    expect(page.$('entry-added')!.textContent).toMatch(/^von Anna · heute, \d\d:\d\d$/)
    await page.click(page.$('entry-back'))
    expect(page.where()).toBe(`/lists/${list.id}`)
  })

  it('MARK-3 AC-2: note and tags are saved field by field', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, tags: ['Juli'] })
    await page.open(`/entries/${entry.id}`)
    await typeArea(page.$('entry-note'), 'Vor dem 15.1. buchen')
    await fire(page.$('entry-note'), new FocusEvent('focusout', { bubbles: true }))
    await page.type(page.$('tag-input'), 'See')
    await fire(page.$('tag-input'), new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    const changes = calls('PATCH', `/api/entries/${entry.id}`).map((call) => {
      // Since MARK-10 EC-13 every change carries the state it starts from.
      const { seen: _seen, ...body } = call.body as Record<string, unknown>
      return body
    })
    expect(changes).toEqual([{ note: 'Vor dem 15.1. buchen' }, { tags: ['Juli', 'See'] }])
    await page.click(page.$('entry-more'))
    await page.click(page.$('entry-menu-title'))
    await page.type(page.$('title-input'), 'Mein Titel')
    await page.click(page.$('title-go'))
    expect(calls('PATCH', `/api/entries/${entry.id}`).at(-1)!.body).toMatchObject({ title: 'Mein Titel' })
    expect(page.$('entry-page-title')!.textContent).toBe('Mein Titel')
  })

  it('MARK-3 AC-10, AC-15: tags are suggested from those one sees; "juli" takes the spelling "Juli" and is not added twice', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id })
    entries.tags = ['Juli', 'Berge']
    await page.open(`/entries/${entry.id}`)
    await page.type(page.$('tag-input'), 'ju')
    expect(page.$$('tag-suggestion').map((node) => node.textContent)).toEqual(['Juli'])
    await page.type(page.$('tag-input'), 'juli')
    await fire(page.$('tag-input'), new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(calls('PATCH', `/api/entries/${entry.id}`).at(-1)!.body).toMatchObject({ tags: ['Juli'] })
    await page.type(page.$('tag-input'), 'JULI')
    await fire(page.$('tag-input'), new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(calls('PATCH', `/api/entries/${entry.id}`)).toHaveLength(1)
  })

  it('MARK-3 AC-3: "Verschieben …" into another list one may edit', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const other = page.server.addList({ name: 'Wunschliste' })
    page.server.shareIn('Nur lesen', ANNA, 'read')
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id })
    await page.open(`/entries/${entry.id}`)
    await page.click(page.$('entry-move'))
    expect(page.$('move-dialog')!.textContent).toContain('Archiv und eigene Wächter kommen mit.')
    expect([...(page.$('move-target') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Eingang', 'Wunschliste'])
    await choose(page.$('move-target'), String(other.id))
    await page.click(page.$('move-go'))
    expect(calls('POST', `/api/entries/${entry.id}/move`)[0].body).toEqual({ list_id: other.id })
    expect(page.$('entry-page-list')!.textContent).toBe('Wunschliste')
  })

  it('MARK-3 AC-14, EC-6: with "Lesen" nothing changes, but copying into an own list works', async () => {
    const theirs = page.server.shareIn('Küche neu', ANNA, 'read')
    const mine = page.server.addList({ name: 'Meins' })
    const entry = entries.add({ url: 'https://example.com/a', listId: theirs.id, title: 'Herd', note: 'Notiz', tags: ['Küche'] })
    await page.open(`/lists/${theirs.id}`)
    expect(page.$('save-link')).toBeNull()
    await page.click(page.$('entry-details'))
    await page.click(page.$('entry-row-open'))
    expect(page.$('entry-move')).toBeNull()
    expect(page.$('entry-note')).toBeNull()
    expect(page.$('entry-note-read')!.textContent).toBe('Notiz')
    expect(page.$('tag-input')).toBeNull()
    expect(page.$('tag-remove')).toBeNull()
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-delete')).toBeNull()
    expect(page.$('entry-menu-title')).toBeNull()
    await page.click(page.$('entry-menu-copy'))
    expect(page.$('copy-dialog')!.textContent).toContain('Wächter kommen nicht mit')
    await choose(page.$('move-target'), String(mine.id))
    await page.click(page.$('move-go'))
    const [copied] = calls('POST', `/api/entries/${entry.id}/copy`)
    expect(copied.body).toMatchObject({ list_id: mine.id })
    expect(page.$('entry-page-list')!.textContent).toBe('Meins')
    expect(entries.entries.find((each) => each.id === entry.id)!.list.id).toBe(theirs.id)
  })

  it('MARK-3 AC-4: "Löschen" puts the entry into the trash; there it comes back', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Haus' })
    await page.open(`/entries/${entry.id}`)
    await page.click(page.$('entry-more'))
    await page.click(page.$('entry-menu-delete'))
    expect(page.$('delete-entry')!.textContent).toContain('„Haus“ kommt in den Papierkorb und lässt sich 30 Tage lang wiederherstellen.')
    await page.click(page.$('delete-entry-confirm'))
    expect(calls('DELETE', `/api/entries/${entry.id}`)).toHaveLength(1)
    expect(page.where()).toBe(`/lists/${list.id}`)
    expect(page.$$('entry-row')).toHaveLength(0)
    await page.click(page.$('sidebar-trash'))
    const row = page.$('trash-entry')!
    expect(row.textContent).toContain('Haus')
    expect(row.textContent).toContain('gelöscht von Tester')
    await page.click(page.$('trash-entry-restore'))
    expect(calls('POST', `/api/entries/${entry.id}/restore`)).toHaveLength(1)
    expect(page.where()).toBe(`/entries/${entry.id}`)
  })

  it('MARK-3 EC-12: an entry deleted meanwhile: the next step says so, nothing half done', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id })
    await page.open(`/entries/${entry.id}`)
    entries.entries[0].deleted_at = new Date().toISOString()
    await typeArea(page.$('entry-note'), 'zu spät')
    await fire(page.$('entry-note'), new FocusEvent('focusout', { bubbles: true }))
    expect(page.$('entry-gone')!.textContent).toContain('Dieser Eintrag ist nicht mehr da')
    expect(entries.entries[0].note).toBe('')
  })
})
