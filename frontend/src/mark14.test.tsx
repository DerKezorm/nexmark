// @vitest-environment jsdom
/**
 * MARK-14 Lesezeichen-Skript und Handy-Teilen as the page shows it: the card "Lesezeichen-Skript" (AC-1), the
 * bookmarklet's code (AC-2, EC-3), "In nexmark speichern" for the bookmarklet and the share target (AC-2 to AC-4, AC-6,
 * EC-1, EC-2, EC-4 to EC-12) and the phone's bar (AC-5). The server's side is `backend/tests/test_mark14.py`.
 */
import { act } from 'react'

import type { FakeEntries } from './entries/fakeEntries'
import { ANNA, type FakeServer } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'
import { bookmarkletCode } from './quicksave/bookmarklet'
import { findLinks } from './quicksave/links'

let page: Page
let entries: FakeEntries
let saved: Record<string, unknown>[]
let recent: number[]

type FakeList = FakeServer['lists'][number]

/** The server's `/api/quicksave`: the lists one may write into, "Zuletzt benutzt", saving with doubles per list. */
function answerQuickSave() {
  saved = []
  recent = []
  const keys = new Map<string, number>()
  page.server.extra.unshift((method, path, body) => {
    if (path !== '/api/quicksave') return null
    const writable = page.server.lists.filter((list: FakeList) => !list.deleted_at && list.level !== 'read')
    const shown = writable.map((list) => ({
      id: list.id,
      name: list.name,
      inbox: list.inbox,
      color: list.color,
      symbol: list.symbol,
      owner: list.level === 'owner' ? null : (list.owner?.name ?? ''),
      watch_defaults: list.watch_defaults,
    }))
    if (method === 'GET') return [200, { lists: shown, recent: recent.length ? recent : [page.server.inbox.id] }]
    const input = body as { url: string; list_id: number; key: string; page_title?: string; note: string; watchers: unknown }
    const target = writable.find((list) => list.id === input.list_id)!
    const brief = (list: FakeList) => ({ id: list.id, name: list.name, inbox: list.inbox })
    const bare = (url: string) => url.replace(/[?&]utm_[^&]*/g, '')
    const there = entries.entries.find((entry) => entry.list.id === target.id && bare(entry.url) === bare(input.url))
    if (there) return [200, { state: 'already', entry: { id: there.id, title: there.title, list: brief(target), also_in: [] } }]
    const known = keys.get(input.key)
    if (known) return [200, { state: 'saved', entry: { id: known, title: '', list: brief(target), also_in: [] } }]
    saved.push(input)
    recent = [target.id, ...recent.filter((id) => id !== target.id)]
    const others = entries.entries.filter((entry) => entry.list.id !== target.id && bare(entry.url) === bare(input.url))
    const made = entries.add({ url: input.url, listId: target.id, title: input.page_title ?? input.url, note: input.note })
    keys.set(input.key, made.id)
    const also_in = others.map((entry) => ({ entry_id: entry.id, list: brief(page.server.lists.find((list) => list.id === entry.list.id)!) }))
    return [200, { state: 'saved', entry: { id: made.id, title: made.title, list: brief(target), also_in } }]
  })
}

beforeEach(async () => {
  windowWidth(true)
  page = await makePage()
  entries = page.entries
  answerQuickSave()
})

afterEach(() => page.close())

async function write(element: Element | null, value: string): Promise<void> {
  const area = element as HTMLTextAreaElement
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!
  await act(async () => {
    setter.call(area, value)
    area.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await page.settle()
}

const share = (params: Record<string, string>) => `/share?${new URLSearchParams(params).toString()}`
const chips = () => page.$$('quicksave-list').map((chip) => chip.textContent)
const chosen = () => page.$$('quicksave-list').find((chip) => chip.getAttribute('aria-checked') === 'true')?.textContent

describe('MARK-14 the card "Lesezeichen-Skript"', () => {
  it('MARK-14 AC-1: "Erweiterung und Lesezeichen" has the bookmark to drag, "Code kopieren" and the Safari steps', async () => {
    windowWidth(false)
    await page.open('/settings/extension')
    expect(page.$('bookmarklet-card')).not.toBeNull()
    const link = page.$('bookmarklet-link') as HTMLAnchorElement
    expect(link.getAttribute('href')).toBe(bookmarkletCode())
    expect(link.getAttribute('href')!.startsWith('javascript:')).toBe(true)
    expect(link.getAttribute('draggable')).toBe('true')
    expect(page.$('bookmarklet-iphone')!.textContent).toContain('Safari auf dem iPhone')
    expect(page.$('bookmarklet-mac')!.textContent).toContain('Favoritenleiste')
    const writeText = vi.fn(async () => undefined)
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
    await page.click(page.$('bookmarklet-copy'))
    expect(writeText).toHaveBeenCalledWith(bookmarkletCode())
    expect(page.$('bookmarklet-copied')!.textContent).toBe('Code kopiert.')
  })
})

describe('MARK-14 the bookmarklet', () => {
  function run(code: string, opened: (string | null)[]) {
    const calls: string[][] = []
    const fake = {
      open: (...args: string[]) => {
        calls.push(args)
        return opened.shift() ?? null
      },
    }
    const where = { href: 'https://shop.example/teil?x=1&y=2' }
    new Function('window', 'location', 'document', code.slice('javascript:'.length))(fake, where, { title: 'Teil <b>&</b>' })
    return { calls, where }
  }

  it('MARK-14 AC-2: a click opens the small window /save with address and title', () => {
    const { calls } = run(bookmarkletCode('https://nexmark.example'), ['window'])
    expect(calls).toHaveLength(1)
    const url = new URL(calls[0][0])
    expect(url.origin + url.pathname).toBe('https://nexmark.example/save')
    expect(url.searchParams.get('url')).toBe('https://shop.example/teil?x=1&y=2')
    expect(url.searchParams.get('title')).toBe('Teil <b>&</b>')
    expect(url.searchParams.get('via')).toBe('popup')
    expect(calls[0][2]).toContain('popup')
  })

  it('MARK-14 EC-3: a page that forbids other windows gets nexmark in a new tab, else the tab itself goes there', () => {
    const tab = run(bookmarkletCode('https://nexmark.example'), [null, 'tab'])
    expect(tab.calls).toHaveLength(2)
    expect(tab.calls[1][1]).toBe('_blank')
    expect(new URL(tab.calls[1][0]).searchParams.get('via')).toBe('tab')
    const here = run(bookmarkletCode('https://nexmark.example'), [null, null])
    expect(new URL(here.where.href).searchParams.get('via')).toBe('here')
    expect(new URL(here.where.href).pathname).toBe('/save')
  })
})

describe('MARK-14 "In nexmark speichern"', () => {
  it('MARK-14 AC-3: the share target shows title and address, the lists, the note, "Abbrechen" and "Sichern"', async () => {
    page.server.addList({ name: 'Urlaub' })
    page.server.shareIn('Geschenke', ANNA, 'edit')
    page.server.shareIn('Rezepte', ANNA, 'read')
    await page.open(share({ title: 'Hotel Bergblick', text: 'https://example.com/hotel' }))
    expect(page.$('quicksave')).not.toBeNull()
    expect(page.$('phone-bar')).toBeNull()
    expect(page.$('quicksave-title')!.textContent).toBe('Hotel Bergblick')
    expect(page.$('quicksave-url')!.textContent).toBe('https://example.com/hotel')
    expect(chips()).toEqual(['Eingang', 'Urlaub', 'Geschenke (von Anna)'])
    expect(chosen()).toBe('Eingang')
    expect(page.$('quicksave-new-list')).not.toBeNull()
    expect(page.$('quicksave-note')).not.toBeNull()
    expect(page.$('quicksave-cancel')!.textContent).toBe('Abbrechen')
    expect(page.$('quicksave-go')!.textContent).toBe('Sichern')
    await page.click(page.$$('quicksave-list')[1])
    await write(page.$('quicksave-note'), 'Mit Seeblick')
    await page.click(page.$('quicksave-go'))
    expect(saved).toHaveLength(1)
    expect(saved[0]).toMatchObject({ url: 'https://example.com/hotel', page_title: 'Hotel Bergblick', note: 'Mit Seeblick', watchers: [] })
    expect(page.$('quicksave-done-text')!.textContent).toBe('Gesichert in Urlaub.')
  })

  it('MARK-14 AC-3: the lists used last come first', async () => {
    const trip = page.server.addList({ name: 'Urlaub' })
    page.server.addList({ name: 'Lesen' })
    recent = [trip.id]
    await page.open(share({ url: 'https://example.com/a' }))
    expect(chips()[0]).toBe('Urlaub')
    expect(chosen()).toBe('Urlaub')
  })

  it('MARK-14 AC-4, EC-10: "Keiner", "Wie die Liste: …" and "Jede Änderung", the list\'s default first; no area', async () => {
    page.server.addList({ name: 'Preise', watch_defaults: [{ kind: 'price', every: '6h', price_when: 'falls' }] })
    await page.open(share({ url: 'https://example.com/a' }))
    // The inbox has no default: "Keiner" (EC-10), no "Wie die Liste".
    expect((page.$('quicksave-watch-none') as HTMLInputElement).checked).toBe(true)
    expect(page.$('quicksave-watch-list')).toBeNull()
    await page.click(page.$$('quicksave-list')[1])
    expect((page.$('quicksave-watch-list') as HTMLInputElement).checked).toBe(true)
    expect(page.$('quicksave-watch')!.textContent).toContain('Wie die Liste:')
    expect(page.$('quicksave-area-hint')!.textContent).toBe('Einen Bereich der Seite wählst du später am Rechner oder in der Eintragsansicht.')
    await page.click(page.$('quicksave-go'))
    expect(saved[0].watchers).toBeNull()
  })

  it('MARK-14 AC-4: "Jede Änderung" saves one watcher for any change', async () => {
    await page.open(share({ url: 'https://example.com/a' }))
    await page.click(page.$('quicksave-watch-any'))
    await page.click(page.$('quicksave-go'))
    expect(saved[0].watchers).toEqual([{ kind: 'any', every: '6h' }])
  })

  it('MARK-14 AC-6: "+ Neue" makes a list with its name, chooses it and saves there', async () => {
    await page.open(share({ url: 'https://example.com/a' }))
    await page.click(page.$('quicksave-new-list'))
    await page.type(page.$('quicksave-new-list-name'), 'Ideen fürs Bad')
    await page.click(page.$('quicksave-new-list-make'))
    const made = page.server.lists.find((list) => list.name === 'Ideen fürs Bad')!
    expect(made).toBeDefined()
    expect(chosen()).toBe('Ideen fürs Bad')
    await page.click(page.$('quicksave-go'))
    expect(saved[0].list_id).toBe(made.id)
  })

  it('MARK-14 EC-1: without a session it goes to the sign-in and comes back to the same address', async () => {
    page.server.failures.set('GET /api/auth/me', { status: 401, code: 'not_signed_in' })
    const at = share({ text: 'Schau mal: https://example.com/a' })
    await page.open(at)
    expect(page.where().startsWith('/login?')).toBe(true)
    expect(new URLSearchParams(page.where().split('?')[1]).get('next')).toBe(at)
  })

  it('MARK-14 EC-2: a link in the middle of the text is found', async () => {
    await page.open(share({ text: 'Schau mal: https://example.com/sauna, toll!' }))
    expect(page.$('quicksave-url')!.textContent).toBe('https://example.com/sauna')
    expect(page.$('quicksave-title')!.textContent).toBe('Schau mal: toll!')
  })

  it('MARK-14 EC-4: a text without a link says so and saves nothing', async () => {
    await page.open(share({ text: 'Nur ein Gedanke' }))
    expect(page.$('quicksave-no-link')!.textContent).toContain('Im geteilten Text ist kein Link.')
    expect(page.$('quicksave-go')).toBeNull()
    expect(saved).toHaveLength(0)
  })

  it('MARK-14 EC-5: of three links the first is chosen, another can be; only that one is saved', async () => {
    await page.open(share({ text: 'https://a.example/1 und https://b.example/2 oder https://c.example/3' }))
    const choices = page.$$('quicksave-link') as HTMLInputElement[]
    expect(choices).toHaveLength(3)
    expect(choices[0].checked).toBe(true)
    await page.click(choices[1])
    expect(page.$('quicksave-url')!.textContent).toBe('https://b.example/2')
    await page.click(page.$('quicksave-go'))
    expect(saved.map((one) => one.url)).toEqual(['https://b.example/2'])
  })

  it('MARK-14 EC-6: a link already in the list opens the entry there, nothing twice', async () => {
    const trip = page.server.addList({ name: 'Urlaub' })
    const there = entries.add({ url: 'https://example.com/hotel?utm_source=a', listId: trip.id, title: 'Hotel' })
    recent = [trip.id]
    await page.open(share({ url: 'https://example.com/hotel?utm_source=b' }))
    await page.click(page.$('quicksave-go'))
    expect(saved).toHaveLength(0)
    expect(page.where()).toBe(`/entries/${there.id}`)
  })

  it('MARK-14 EC-7: in another list it is saved and names the other list', async () => {
    const trip = page.server.addList({ name: 'Urlaub' })
    entries.add({ url: 'https://example.com/hotel', listId: trip.id, title: 'Hotel' })
    await page.open(share({ url: 'https://example.com/hotel' }))
    await page.click(page.$('quicksave-go'))
    expect(saved).toHaveLength(1)
    expect(page.$('quicksave-also-in')!.textContent).toBe('Steht auch in Urlaub.')
  })

  it('MARK-14 EC-8: "Sichern" twice sends one key and makes one entry', async () => {
    page.server.hold.add('POST /api/quicksave')
    await page.open(share({ url: 'https://example.com/a' }))
    await page.click(page.$('quicksave-go'))
    expect((page.$('quicksave-go') as HTMLButtonElement).disabled).toBe(true)
    await page.click(page.$('quicksave-go'))
    expect(page.server.calls.filter((call) => call.method === 'POST' && call.path === '/api/quicksave')).toHaveLength(1)
  })

  it('MARK-14 EC-9: without the server "nicht erreichbar" with "Nochmal"; inputs stay; "Nochmal" saves once', async () => {
    const trip = page.server.addList({ name: 'Urlaub' })
    await page.open(share({ url: 'https://example.com/a' }))
    await page.click(page.$$('quicksave-list').find((chip) => chip.dataset.list === String(trip.id))!)
    await write(page.$('quicksave-note'), 'Für später')
    page.server.drops.add('POST /api/quicksave')
    await page.click(page.$('quicksave-go'))
    expect(page.$('quicksave-offline')!.textContent).toContain('nexmark ist gerade nicht erreichbar.')
    expect(page.$('quicksave-retry')!.textContent).toBe('Nochmal')
    expect(saved).toHaveLength(0)
    expect((page.$('quicksave-note') as HTMLTextAreaElement).value).toBe('Für später')
    expect(chosen()).toBe('Urlaub')
    await page.click(page.$('quicksave-retry'))
    expect(saved).toHaveLength(1)
    expect(saved[0]).toMatchObject({ list_id: trip.id, note: 'Für später' })
    expect(page.$('quicksave-offline')).toBeNull()
    const keys = page.server.calls.filter((call) => call.method === 'POST' && call.path === '/api/quicksave').map((call) => (call.body as { key: string }).key)
    expect(new Set(keys).size).toBe(1)
  })

  it('MARK-14 EC-9: lists that do not load also say so, "Nochmal" loads them', async () => {
    page.server.drops.add('GET /api/quicksave')
    await page.open(share({ url: 'https://example.com/a' }))
    expect(page.$('quicksave-offline')).not.toBeNull()
    await page.click(page.$('quicksave-retry'))
    expect(chips()).toEqual(['Eingang'])
  })

  it('MARK-14 EC-11: HTML, script and emoji in title and text show as text', async () => {
    await page.open(share({ title: '<img src=x onerror=alert(1)> Hotel 🏨', url: 'https://example.com/a' }))
    expect(page.$('quicksave-title')!.textContent).toBe('<img src=x onerror=alert(1)> Hotel 🏨')
    expect(page.$('quicksave')!.querySelector('img')).toBeNull()
  })

  it('MARK-14 EC-12: over 20 lists with long names stay reachable and are cut', async () => {
    for (let i = 0; i < 25; i++) page.server.addList({ name: `Eine sehr lange Liste mit einem Namen ohne Ende Nummer ${i}` })
    await page.open(share({ url: 'https://example.com/a' }))
    expect(page.$$('quicksave-list')).toHaveLength(26)
    expect(page.$('quicksave-lists')!.className).toContain('overflow-y-auto')
    expect(page.$$('quicksave-list')[1].querySelector('.truncate')).not.toBeNull()
  })

  it("MARK-14 AC-2: the bookmarklet's window takes address and title from its own address", async () => {
    await page.open('/save?url=https%3A%2F%2Fshop.example%2Fteil&title=Teil%2042&via=popup')
    expect(page.$('quicksave-url')!.textContent).toBe('https://shop.example/teil')
    expect(page.$('quicksave-title')!.textContent).toBe('Teil 42')
    const close = vi.spyOn(window, 'close').mockImplementation(() => undefined)
    await page.click(page.$('quicksave-go'))
    await page.click(page.$('quicksave-finish'))
    expect(close).toHaveBeenCalled()
  })
})

describe('MARK-14 the links of a shared text', () => {
  it('MARK-14 EC-2, EC-5: links anywhere, each once, without the punctuation after them, at most ten', () => {
    expect(findLinks('Schau (https://example.com/a). Und https://example.com/a!')).toEqual(['https://example.com/a'])
    expect(findLinks('https://de.wikipedia.org/wiki/Sauna_(Begriff)')).toEqual(['https://de.wikipedia.org/wiki/Sauna_(Begriff)'])
    expect(findLinks(null, 'kein Link', 'ftp://x')).toEqual([])
    expect(findLinks(Array.from({ length: 15 }, (_, i) => `https://e.example/${i}`).join(' '))).toHaveLength(10)
  })
})

describe("MARK-14 the phone's bar", () => {
  it('MARK-14 AC-5: four targets Listen (with the number), Änderungen, Suche, Ich; "Listen" shows the lists', async () => {
    page.server.addList({ name: 'Urlaub', unseen: 2 })
    page.server.shareIn('Geschenke', ANNA, 'edit').unseen = 3
    await page.open('/all')
    const bar = page.$('phone-bar')!
    expect(bar.className).toContain('md:hidden')
    expect([...bar.querySelectorAll('a')].map((link) => link.textContent?.replace(/\d+/g, ''))).toEqual(['Listen', 'Änderungen', 'Suche', 'Ich'])
    expect(page.$('phone-bar-count')!.textContent).toBe('5')
    // The number stands at "Listen" (the sum of what the lists show), not at "Änderungen".
    expect(page.$('phone-bar-lists')!.contains(page.$('phone-bar-count'))).toBe(true)
    expect(page.$('phone-bar-changes')!.querySelector('[data-testid="phone-bar-count"]')).toBeNull()
    await page.click(page.$('phone-bar-lists'))
    expect(page.where()).toBe('/lists')
    expect(page.$('lists-overview')!.textContent).toContain('Urlaub')
    expect(page.$('lists-overview')!.textContent).toContain('Geschenke')
    await page.click(page.$('phone-bar-search'))
    expect(page.where()).toBe('/search')
    await page.click(page.$('phone-bar-me'))
    expect(page.where().startsWith('/settings')).toBe(true)
  })
})
