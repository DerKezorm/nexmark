// @vitest-environment jsdom
/**
 * MARK-9 Suche as the page shows it: the page "Suche" with its field, filters, tag and hits (AC-1 to AC-6), the places
 * with excerpts and "N weitere Treffer zeigen" (AC-2, EC-9), the archive of dead pages (AC-5), the version a hit opens
 * (AC-7), nothing found (EC-1), words as text (EC-2, EC-4, EC-5), long titles and the phone (EC-10), the place in the
 * sidebar and Ctrl+K. The server's side is `backend/tests/test_mark9.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'
import type { FakeSearch } from './search/fakeSearch'

let page: Page
let entries: FakeEntries
let search: FakeSearch

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
  search = page.search
})

afterEach(() => page.close())

const searchCalls = () => page.server.calls.filter((call) => call.method === 'GET' && call.path === '/api/search')

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function lastSearch(): Promise<URLSearchParams> {
  await page.settle()
  return page.server.query
}

describe('MARK-9 the page "Suche"', () => {
  it('MARK-9 AC-1: the word finds entries of own and shared lists; "N Treffer in M Listen" stands above', async () => {
    const own = page.server.addList({ name: 'Urlaub' })
    const shared = page.server.shareIn('Küche neu', ANNA, 'read')
    entries.add({ url: 'https://example.com/a', listId: own.id, title: 'Fass-Sauna' })
    entries.add({ url: 'https://example.com/b', listId: shared.id, title: 'Kamin', note: 'Neben der Sauna' })
    entries.add({ url: 'https://example.com/c', listId: own.id, title: 'Anderes' })
    await page.open('/search')
    expect(page.$('search-start')).not.toBeNull()
    await page.type(page.$('search-field'), 'sauna')
    expect((await lastSearch()).get('q')).toBe('sauna')
    expect(page.where()).toBe('/search?q=sauna')
    expect(page.$$('search-hit')).toHaveLength(2)
    expect(page.$('search-count')!.textContent).toBe('2 Treffer in 2 Listen')
  })

  it('MARK-9 AC-2: a hit names list, place and site with the word marked; "N weitere Treffer zeigen" shows the others', async () => {
    const list = page.server.addList({ name: 'Haus', color: 'green' })
    const entry = entries.add({ url: 'https://shop.example.com/ofen', listId: list.id, title: 'Saunaofen', note: 'Für die Sauna im Keller' })
    search.texts.set(entry.id, [{ version_id: 70, at_local: '2026-12-12T09:12', text: 'Sauna im Angebot' }])
    search.comments.set(entry.id, [{ text: 'Sauna ist super', person: ANNA }])
    await page.open('/search?q=sauna')
    expect(page.$('search-hit-list')!.textContent).toBe('Haus')
    expect(page.$('search-hit-where')!.textContent).toBe('Im Titel · shop.example.com')
    const excerpt = page.$('search-hit-excerpt')!
    expect(excerpt.querySelector('mark')!.textContent).toBe('Sauna')
    expect(excerpt.textContent).toBe('Saunaofen')
    expect(page.$('search-hit-more')!.textContent).toBe('3 weitere Treffer zeigen')
    await page.click(page.$('search-hit-more'))
    expect(page.$$('search-place-where').map((node) => node.textContent)).toEqual([
      'In der Notiz von Tester',
      'Im Kommentar von Anna',
      'Im Seitentext, Fassung von heute 09:12',
    ])
    expect(page.$('search-hit-more')).toBeNull()
  })

  it('MARK-9 AC-3: the tag stands as "Tag: Juli ×" above the hits and can be taken away there', async () => {
    const one = page.server.addList({ name: 'Eins' })
    const two = page.server.addList({ name: 'Zwei' })
    entries.add({ url: 'https://example.com/a', listId: one.id, tags: ['Juli'] })
    entries.add({ url: 'https://example.com/b', listId: two.id, tags: ['juli'] })
    await page.open('/search?tag=Juli')
    expect(page.$('search-tag')!.textContent).toBe('Tag: Juli')
    expect(page.$('search-tag')!.getAttribute('aria-label')).toBe('Filter nach Tag „Juli“ aufheben')
    expect(page.$$('search-hit')).toHaveLength(2)
    expect((await lastSearch()).get('tag')).toBe('Juli')
    await page.click(page.$('search-tag'))
    expect(page.$('search-tag')).toBeNull()
    expect(page.$('search-start')).not.toBeNull()
  })

  it('MARK-9 AC-4: the filter "Liste" searches only that list', async () => {
    const one = page.server.addList({ name: 'Eins' })
    const two = page.server.addList({ name: 'Zwei' })
    entries.add({ url: 'https://example.com/a', listId: one.id, title: 'Holz' })
    entries.add({ url: 'https://example.com/b', listId: two.id, title: 'Holz auch' })
    await page.open('/search?q=holz')
    const options = [...(page.$('search-list') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(options).toEqual(['Alle Listen', 'Eingang', 'Eins', 'Zwei'])
    await choose(page.$('search-list'), String(two.id))
    expect((await lastSearch()).get('list_id')).toBe(String(two.id))
    expect(page.$$('search-hit-title').map((node) => node.textContent)).toEqual(['Holz auch'])
  })

  it('MARK-9 AC-5: a hit in the archive of a dead page says so and carries "Seite tot"; the sentence about the archive stands above', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/weg', listId: list.id, title: 'Pension', dead: true })
    search.texts.set(entry.id, [{ version_id: 5, at_local: '2026-12-03T10:00', text: 'Gästezimmer mit Balkon' }])
    await page.open('/search?q=balkon')
    expect(page.$('search-archive-hint')!.textContent).toBe('Seitentext aus dem Archiv, auch von Seiten, die heute tot sind')
    expect(page.$('search-hit-dead')!.textContent).toBe('Seite tot')
    expect(page.$('search-hit-where')!.textContent).toBe('Im Archiv vom 3.12., die Seite antwortet nicht mehr · example.com')
  })

  it('MARK-9 AC-6: "Gefunden in" and "Zustand" go to the server and work with the tag; a word only in a comment counts only for "Überall" and "Kommentar"', async () => {
    const list = page.server.addList({ name: 'Garten' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Laube', tags: ['Holz'] })
    search.comments.set(entry.id, [{ text: 'Eine Pergola wäre schön', person: null }])
    await page.open('/search?q=pergola&tag=Holz')
    const foundIn = [...(page.$('search-found-in') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(foundIn).toEqual(['Überall', 'Titel, Notiz und Seitentext', 'Nur Titel und Notiz', 'Kommentar'])
    const states = [...(page.$('search-state') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(states).toEqual(['Jeder Zustand', 'Geändert', 'Seite tot', 'Ohne Wächter'])
    expect(page.$$('search-hit')).toHaveLength(1)
    expect(page.$('search-hit-where')!.textContent).toBe('Im Kommentar eines ehemaligen Kontos · example.com')
    await choose(page.$('search-found-in'), 'text')
    expect((await lastSearch()).get('found_in')).toBe('text')
    expect(page.$$('search-hit')).toHaveLength(0)
    await choose(page.$('search-found-in'), 'comment')
    expect(page.$$('search-hit')).toHaveLength(1)
    await choose(page.$('search-state'), 'dead')
    const query = await lastSearch()
    expect([query.get('state'), query.get('found_in'), query.get('tag')]).toEqual(['dead', 'comment', 'Holz'])
    expect(page.where()).toBe('/search?q=pergola&tag=Holz&found_in=comment&state=dead')
  })

  it('MARK-9 AC-7: a version with more places than the server counts says "mehr als"', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Haus' })
    search.texts.set(entry.id, [{ version_id: 9, at_local: '2026-12-11T18:00', text: 'und '.repeat(30), more: 10000 }])
    await page.open(`/entries/${entry.id}?version=9&q=und`)
    expect(page.$('found-in-version-count')!.textContent).toBe('„und“ steht hier mehr als 10.000-mal.')
    expect(page.$$('found-in-version-place')).toHaveLength(20)
  })

  it('MARK-9 AC-7: a hit in the page text opens the entry with its version, which shows where the word stands', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Haus' })
    search.texts.set(entry.id, [{ version_id: 9, at_local: '2026-12-11T18:00', text: 'Sauna hier und Sauna da', shot: true }])
    await page.open('/search?q=sauna')
    await page.click(page.$('search-hit-title'))
    expect(page.where()).toBe(`/entries/${entry.id}?version=9&q=sauna`)
    expect(page.$('found-in-version-title')!.textContent).toBe('Gefunden in der Fassung von gestern 18:00')
    expect(page.$('found-in-version-count')!.textContent).toBe('„sauna“ steht hier 2-mal.')
    expect(page.$$('found-in-version-place').map((node) => node.querySelector('mark')!.textContent)).toEqual(['Sauna', 'Sauna'])
    expect(page.$('found-in-version-shot')!.getAttribute('href')).toBe(`/api/entries/${entry.id}/versions/9/shot`)
    await page.click(page.$('found-in-version-close'))
    expect(page.$('found-in-version')).toBeNull()
    expect(page.where()).toBe(`/entries/${entry.id}`)
  })
})

describe('MARK-9 edge cases', () => {
  it('MARK-9 EC-1: nothing found names the word and the filters set', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Haus' })
    await page.open(`/search?q=zeppelin&list=${list.id}&state=dead`)
    expect(page.$('search-nothing')!.textContent).toContain('Nichts gefunden')
    expect(page.$('search-nothing-query')!.textContent).toBe('Kein Eintrag enthält „zeppelin“.')
    expect(page.$('search-nothing-filters')!.textContent).toBe('Gesetzte Filter: Liste: Urlaub · Zustand: Seite tot')
  })

  it('MARK-9 EC-2, EC-4: the word goes to the server as typed, blanks, quotes, % and emoji included; blanks alone do not search', async () => {
    page.server.addList({ name: 'Urlaub' })
    await page.open('/search')
    for (const word of ['Aerger', '"100%" *', '🎉 Feier']) {
      await page.type(page.$('search-field'), word)
      expect((await lastSearch()).get('q')).toBe(word)
      expect(page.$('search-failed')).toBeNull()
    }
    const before = searchCalls().length
    await page.type(page.$('search-field'), '   ')
    expect(searchCalls()).toHaveLength(before)
    expect(page.$('search-start')).not.toBeNull()
  })

  it('MARK-9 EC-5: HTML in an excerpt stays text', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Seite' })
    search.texts.set(entry.id, [{ version_id: 3, at_local: '2026-12-01T08:00', text: '<img src=x onerror=alert(1)> Tresor <script>x</script>' }])
    await page.open('/search?q=tresor')
    expect(page.$('search-hit-excerpt')!.textContent).toBe('<img src=x onerror=alert(1)> Tresor <script>x</script>')
    expect(document.querySelector('img[src="x"]')).toBeNull()
    expect(page.$('search-hit-excerpt')!.querySelector('script')).toBeNull()
  })

  it('MARK-9 EC-9: one entry with the word in many versions stands once, the others behind "N weitere Treffer zeigen"', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const entry = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Pellets' })
    search.texts.set(
      entry.id,
      Array.from({ length: 12 }, (_, day) => ({ version_id: 100 + day, at_local: `2026-11-${String(20 - day).padStart(2, '0')}T08:00`, text: `Holzpellets am Tag ${day}` })),
    )
    await page.open('/search?q=holzpellets')
    expect(page.$$('search-hit')).toHaveLength(1)
    expect(page.$('search-hit-more')!.textContent).toBe('11 weitere Treffer zeigen')
    await page.click(page.$('search-hit-more'))
    expect(page.$$('search-place')).toHaveLength(11)
    expect(page.$$('search-place-where')[0]!.textContent).toBe('Im Seitentext, Fassung von 19.11.2026 08:00')
  })

  it('MARK-9 EC-10: long titles and excerpts are cut, also at phone width; the filters stand in one column', async () => {
    windowWidth(true)
    const list = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Sauna '.repeat(80) })
    await page.open('/search?q=sauna')
    expect(page.$('search-hit-title')!.className).toContain('truncate')
    expect(page.$('search-hit-excerpt')!.className).toContain('line-clamp-3')
    expect(page.$('search-hit-where')!.className).toContain('truncate')
    expect(page.$('search-list')!.closest('div')!.className).toContain('grid-cols-1')
  })

  it('MARK-9: pages of 20 with "Mehr laden", and a word while the search is still being built', async () => {
    const list = page.server.addList({ name: 'Viel' })
    for (let n = 0; n < 25; n++) entries.add({ url: `https://example.com/${n}`, listId: list.id, title: `Gartenhaus ${n}` })
    search.building = true
    await page.open('/search?q=gartenhaus')
    expect(page.$('search-building')!.textContent).toBe('Der Suchbestand wird noch aufgebaut; ältere Fassungen kommen gleich dazu.')
    expect(page.$$('search-hit')).toHaveLength(20)
    await page.click(page.$('search-more'))
    expect(page.server.query.get('cursor')).toBe('20')
    expect(page.$$('search-hit')).toHaveLength(25)
    expect(page.$('search-more')).toBeNull()
  })

  it('MARK-9 with MARK-7 AC-8: "Suche" stands at the top of the sidebar right below "Letzte Änderungen"; Ctrl+K opens it from any page', async () => {
    page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    const places = [...document.querySelectorAll('nav a[data-testid^="sidebar-"]')].map((node) => node.getAttribute('data-testid'))
    expect(places.slice(0, 3)).toEqual(['sidebar-changes', 'sidebar-search', 'sidebar-all'])
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true }))
    })
    await page.settle()
    expect(page.where()).toBe('/search')
    expect(page.$('search-page')).not.toBeNull()
  })
})
