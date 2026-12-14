// @vitest-environment jsdom
/**
 * MARK-29 Suchoperatoren as the page shows them: suggestions while typing an operator (AC-7), the help "So suchst du"
 * (AC-8), the marks under the field with × and red for a wrong value (AC-11, EC-2), the same in "In der Liste suchen"
 * (AC-10), the line sent as typed (AC-9), and opening a link from nexmark counting as read (EC-9). The parser's own
 * test is `search/operators.test.ts`, the server's side `backend/tests/test_mark29.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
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

const field = (id = 'search-field') => page.$(id) as HTMLInputElement

async function typeIn(value: string, id = 'search-field') {
  const input = field(id)
  await act(async () => input.focus())
  await page.type(input, value)
}

async function key(name: string, id = 'search-field') {
  await act(async () => {
    field(id).dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))
  })
  await page.settle()
}

const options = () => page.$$('search-suggestion').map((one) => one.textContent)
const marks = () => page.$$('search-mark').map((one) => one.textContent)

describe('MARK-29 suggestions while typing', () => {
  it('MARK-29 AC-7: after tag: the own tags; arrows move, Enter takes one, Escape closes', async () => {
    entries.tags = ['reise', 'rezept', 'haus']
    await page.open('/search')
    await typeIn('ferien tag:re')
    expect(options()).toEqual(['reise', 'rezept'])
    expect(field().getAttribute('aria-expanded')).toBe('true')
    await key('ArrowDown')
    expect(page.$$('search-suggestion')[1].getAttribute('aria-selected')).toBe('true')
    expect(field().getAttribute('aria-activedescendant')).toBe(page.$$('search-suggestion')[1].id)
    await key('Enter')
    expect(field().value).toBe('ferien tag:rezept ')
    expect(new URLSearchParams(page.where().split('?')[1]).get('q')).toBe('ferien tag:rezept ')
    expect(page.$('search-field-suggestions')).toBeNull()
    await typeIn('tag:h')
    expect(options()).toEqual(['haus'])
    await key('Escape')
    expect(page.$('search-field-suggestions')).toBeNull()
    expect(field().value).toBe('tag:h')
  })

  it('MARK-29 AC-7: after liste: the lists with their path; a name with a blank comes in quotation marks; Tab takes it', async () => {
    page.server.addList({ name: 'Reise 2027' })
    page.server.addList({ name: 'Haus' })
    page.server.addList({ name: 'Reisen' })
    await page.open('/search')
    await typeIn('-liste:rei')
    expect(options()).toEqual(['Reise 2027', 'Reisen'])
    await key('Tab')
    expect(field().value).toBe('-liste:"Reise 2027" ')
  })

  it('MARK-29 AC-7: ist:/hat: offer their values in the language of the key word; site: the websites, at most 8', async () => {
    search.sites = Array.from({ length: 12 }, (_, at) => `s${at}.example.com`)
    await page.open('/search')
    await typeIn('ist:')
    expect(options()).toEqual(['tot', 'angeheftet', 'ungelesen', 'beobachtet', 'geändert', 'Datei'])
    await typeIn('is:d')
    expect(options()).toEqual(['tot'])
    await key('Enter')
    expect(field().value).toBe('is:dead ')
    await typeIn('hat:m')
    expect(options()).toEqual(['Markierung'])
    await typeIn('site:s')
    expect(options()).toHaveLength(8)
    const click = page.$$('search-suggestion')[2]
    await page.click(click)
    expect(field().value).toBe('site:s2.example.com ')
    expect(page.server.calls.some((call) => call.path === '/api/search/sites')).toBe(true)
  })
})

describe('MARK-29 the help and the marks', () => {
  it('MARK-29 AC-8: "?" lists every operator with an example and the English word beside; a click puts it into the field', async () => {
    await page.open('/search')
    await page.click(page.$('search-field-help'))
    const box = page.$('search-field-helpbox')!
    expect(box.getAttribute('role')).toBe('dialog')
    expect(box.textContent).toContain('So suchst du')
    expect(page.$$('search-help-row')).toHaveLength(9)
    const text = box.textContent!
    for (const word of ['tag:reise', 'liste:"Reise 2027"', 'site:example.com', 'ist:tot', 'hat:notiz', 'vor:2026-12-13', 'nach:2026-12', '-tag:alt', 'auch list:', 'auch is:', 'auch before:']) {
      expect(text).toContain(word)
    }
    await typeIn('ferien')
    const example = page.$$('search-help-example').find((one) => one.textContent === 'ist:tot')!
    await page.click(example)
    expect(field().value).toBe('ferien ist:tot')
    expect(page.$('search-field-helpbox')).toBeNull()
  })

  it('MARK-29 AC-11, EC-2: operators and negations stand as marks, a wrong value red with its reason; × takes one out', async () => {
    await page.open('/search')
    await typeIn('ferien -ist:tot tag:reise ist:blau nach:morgen hat:preis -"am see"')
    expect(marks()).toEqual([
      'nicht: tot',
      'Tag: reise',
      'Ist: blau – Unbekannter Wert',
      'Nach: morgen – Datum nicht erkannt',
      'Hat: Preis',
      'nicht: "am see"',
    ])
    expect(page.$$('search-mark').map((one) => one.dataset.problem ?? '')).toEqual(['', '', 'value', 'date', '', ''])
    const remove = page.$$('search-mark-remove')[1]
    expect(remove.getAttribute('aria-label')).toBe('„Tag: reise“ aus der Suche nehmen')
    await page.click(remove)
    expect(field().value).toBe('ferien -ist:tot ist:blau nach:morgen hat:preis -"am see"')
    expect(new URLSearchParams(page.where().split('?')[1]).get('q')).toBe(field().value)
  })
})

describe('MARK-29 in the list and when opening', () => {
  it('MARK-29 AC-10: "In der Liste suchen" has the same suggestions and marks, and searches inside the list', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    entries.tags = ['reise']
    entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Hotel', tags: ['reise'] })
    await page.open(`/lists/${list.id}`)
    await typeIn('tag:r', 'entries-search')
    expect(options()).toEqual(['reise'])
    await key('Enter', 'entries-search')
    expect(field('entries-search').value).toBe('tag:reise ')
    expect(marks()).toEqual(['Tag: reise'])
    expect(page.$('list-search')).not.toBeNull()
    const asked = page.server.calls.filter((call) => call.path === '/api/search')
    expect(asked.length).toBeGreaterThan(0)
  })

  it('MARK-29 EC-9: opening the link of an entry from nexmark tells the server it was read', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const made = entries.add({ url: 'https://example.com/a', listId: list.id, title: 'Hotel' })
    await page.open(`/lists/${list.id}`)
    const stay = (event: Event) => event.preventDefault()
    document.addEventListener('click', stay)
    await page.click(page.$('entry-title'))
    document.removeEventListener('click', stay)
    expect(page.server.calls.some((call) => call.method === 'POST' && call.path === `/api/entries/${made.id}/read`)).toBe(true)
  })
})
