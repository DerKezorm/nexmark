// @vitest-environment jsdom
/**
 * MARK-34 the click target in the page: the card "Klick auf einen Eintrag" under Darstellung (AC-1, AC-13), title and
 * picture as real links to the chosen target in rows, tiles, "Alle Einträge" and the home page (AC-2 to AC-6, AC-9),
 * the fallbacks with their hints (AC-7, EC-2, EC-4, EC-6), the other targets in the menu "…" (AC-8), read on every
 * click (AC-10), "Lesen" (AC-11), "Öffnen" on the entry's page (AC-12), several at once (EC-1), a dead page (EC-5), the
 * phone (EC-7), no request per click and the new target after a refresh (EC-8), and back to the same place of the list
 * (AC-4). The server's side is `backend/tests/test_mark34.py`, the real browser `test_mark34_browser.py`.
 */
import { act } from 'react'

import './click/register'
import type { ClickTargets } from './entries/api'
import { entriesChanged } from './entries/bus'
import type { FakeEntry } from './entries/fakeEntries'
import i18n from './i18n'
import type { Answer } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
/** The account's choice as the stand-in server keeps it. */
let chosen: string

function answerClick(method: string, path: string, body: unknown): Answer {
  if (path !== '/api/me/click') return null
  if (method === 'PUT') chosen = (body as { target: string }).target
  return [200, { target: chosen }]
}

beforeEach(async () => {
  windowWidth(false)
  localStorage.clear()
  page = await makePage()
  chosen = 'original'
  page.server.extra.unshift(answerClick)
})

afterEach(async () => {
  page.close()
  await i18n.changeLanguage('de')
})

/** The same lists and entries in a new tab of the account, with `target` chosen (another device, a reload). */
async function reopen(target: string, at: string): Promise<void> {
  chosen = target
  const lists = page.server.lists.filter((list) => !list.inbox)
  const kept = page.entries.entries
  page.close()
  page = await makePage()
  page.server.lists.push(...lists)
  page.entries.entries.push(...kept)
  page.server.extra.unshift(answerClick)
  await page.open(at)
}

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const rowOf = (id: number) => page.$$('entry-row').find((row) => row.dataset.id === String(id))!
const tileOf = (id: number) => page.$$('entry-tile').find((tile) => tile.dataset.id === String(id))!
const titleIn = (root: Element) => root.querySelector<HTMLAnchorElement>('[data-testid="entry-title"]')!
const pictureIn = (root: Element) => root.querySelector<HTMLAnchorElement>('[data-testid="entry-picture"]')!
const item = (menu: Element, key: string) => menu.querySelector<HTMLAnchorElement>(`[data-testid="entry-row-${key}"]`)

const htmlCopy = (id: number, version: number): ClickTargets['copy'] => ({ kind: 'html', version, open: `/api/entries/${id}/versions/${version}/html` })

function made(listId: number, url: string, click: (id: number) => ClickTargets, extra: Partial<FakeEntry> = {}): FakeEntry {
  const entry = page.entries.add({ url, listId, title: `Titel ${url}`, ...extra })
  entry.click = click(entry.id)
  return entry
}
const nothing = (): ClickTargets => ({ reader: null, copy: null })

/** A link and what it says: where it leads, whether in a new tab, its hint, the target it stands for. */
function link(anchor: HTMLAnchorElement | null) {
  if (!anchor) return null
  return { href: anchor.getAttribute('href'), blank: anchor.getAttribute('target') === '_blank', hint: anchor.getAttribute('title'), to: anchor.dataset.target }
}

async function rowMenu(id: number): Promise<HTMLElement> {
  await page.click(rowOf(id).querySelector('[data-testid="entry-details"]'))
  return page.$('entry-row-menu')!
}

describe('MARK-34 the card under Darstellung', () => {
  it('MARK-34 AC-1: four choices, "Originalseite öffnen" chosen from the start, a choice holds at once and on the next device', async () => {
    const list = page.server.addList({ name: 'Lesen' })
    const entry = made(list.id, 'https://example.com/a', () => ({ reader: 7, copy: null }))
    await page.open('/settings/appearance')
    const card = page.$('click-card')!
    expect(card.textContent).toContain('Klick auf einen Eintrag')
    const radios = [...card.querySelectorAll<HTMLInputElement>('input[type="radio"]')]
    expect(radios.map((radio) => radio.dataset.testid)).toEqual(['click-choice-original', 'click-choice-detail', 'click-choice-reader', 'click-choice-copy'])
    expect(radios.map((radio) => radio.closest('label')!.querySelector('.font-medium')!.textContent)).toEqual(['Originalseite öffnen', 'Detailseite in nexmark', 'Lesemodus', 'Neueste Archivkopie'])
    expect(radios.filter((radio) => radio.checked).map((radio) => radio.dataset.testid)).toEqual(['click-choice-original'])
    expect(page.$('click-fallback')!.textContent).toContain('öffnet der Klick die Originalseite')
    // After "Aussehen", the card of every app.
    expect([...page.box.querySelectorAll('section[data-card]')].map((each) => each.getAttribute('data-card'))).toEqual(['appearance', 'click-target'])
    await page.click(page.$('click-choice-reader'))
    expect(calls('PUT', '/api/me/click').map((call) => call.body)).toEqual([{ target: 'reader' }])
    expect((page.$('click-choice-reader') as HTMLInputElement).checked).toBe(true)
    await reopen(chosen, `/lists/${list.id}`)
    expect(link(titleIn(rowOf(entry.id)))!.href).toBe(`/entries/${entry.id}/read/7`)
  })

  it('MARK-34 AC-1: a refusal puts the choice back and says why', async () => {
    page.server.failures.set('PUT /api/me/click', { status: 422, code: 'invalid_input' })
    await page.open('/settings/appearance')
    await page.click(page.$('click-choice-copy'))
    expect((page.$('click-choice-original') as HTMLInputElement).checked).toBe(true)
    expect(page.$('click-problem')).not.toBeNull()
  })

  it('MARK-34 AC-13: in English the card and the hints are translated', async () => {
    const list = page.server.addList({ name: 'Read' })
    const entry = made(list.id, 'https://example.com/a', nothing)
    await page.open('/settings/appearance')
    await act(async () => void (await i18n.changeLanguage('en')))
    await page.settle()
    const card = page.$('click-card')!
    expect(card.textContent).toContain('Clicking an entry opens')
    for (const word of ['Original page', 'Details in nexmark', 'Reader view', 'Latest archived copy']) expect(card.textContent).toContain(word)
    await reopen('copy', `/lists/${list.id}`)
    await act(async () => void (await i18n.changeLanguage('en')))
    await page.settle()
    expect(link(titleIn(rowOf(entry.id)))!.hint).toBe('No archived copy: opens the page')
    const menu = await rowMenu(entry.id)
    expect(item(menu, 'original')!.textContent).toBe('Open original page')
  })
})

describe('MARK-34 the targets of a click', () => {
  it('MARK-34 AC-2, AC-3, AC-9: by default title and picture are links to the page in a new tab, a file entry to its file', async () => {
    const list = page.server.addList({ name: 'Reisen' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 7) }))
    const file = made(list.id, 'https://example.com/f', nothing)
    file.url = ''
    file.file = { kind: 'pdf', name: 'rechnung.pdf', version: 70, open: `/api/entries/${file.id}/versions/70/file` }
    await page.open(`/lists/${list.id}`)
    for (const anchor of [titleIn(rowOf(entry.id)), pictureIn(rowOf(entry.id))]) {
      expect(link(anchor)).toEqual({ href: 'https://example.com/a', blank: true, hint: 'Öffnet die Seite in einem neuen Tab', to: 'original' })
    }
    expect(pictureIn(rowOf(entry.id)).getAttribute('tabindex')).toBe('-1')
    expect(link(titleIn(rowOf(file.id)))).toEqual({ href: `/api/entries/${file.id}/versions/70/file`, blank: true, hint: 'Öffnet die Datei in einem neuen Tab', to: 'original' })
    expect(calls('GET', '/api/me/click')).toHaveLength(1)
  })

  it('MARK-34 AC-4, AC-5: details and reading view open in this tab, from rows and tiles', async () => {
    const rows = page.server.addList({ name: 'Zeilen' })
    const tiles = page.server.addList({ name: 'Kacheln', default_view: 'tiles' })
    const inRow = made(rows.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }))
    const inTile = made(tiles.id, 'https://example.com/b', (id) => ({ reader: 9, copy: htmlCopy(id, 9) }))
    const wanted = (target: string, id: number, version: number) =>
      target === 'detail'
        ? { href: `/entries/${id}`, blank: false, hint: 'Öffnet die Details', to: 'detail' }
        : { href: `/entries/${id}/read/${version}`, blank: false, hint: 'Öffnet den Lesemodus', to: 'reader' }
    for (const target of ['detail', 'reader']) {
      await reopen(target, `/lists/${rows.id}`)
      expect(link(titleIn(rowOf(inRow.id)))).toEqual(wanted(target, inRow.id, 7))
      expect(link(pictureIn(rowOf(inRow.id)))).toEqual(wanted(target, inRow.id, 7))
      await page.click(titleIn(rowOf(inRow.id)))
      expect(page.where()).toBe(wanted(target, inRow.id, 7).href)
      await reopen(target, `/lists/${tiles.id}`)
      expect(link(titleIn(tileOf(inTile.id)))).toEqual(wanted(target, inTile.id, 9))
      expect(link(pictureIn(tileOf(inTile.id)))).toEqual(wanted(target, inTile.id, 9))
      await page.click(pictureIn(tileOf(inTile.id)))
      expect(page.where()).toBe(wanted(target, inTile.id, 9).href)
    }
  })

  it('MARK-34 AC-6: the copy opens in a new tab, the one the server named', async () => {
    chosen = 'copy'
    const list = page.server.addList({ name: 'Archiv', default_view: 'tiles' })
    const html = made(list.id, 'https://example.com/a', (id) => ({ reader: null, copy: htmlCopy(id, 8) }))
    const shot = made(list.id, 'https://example.com/b', (id) => ({ reader: null, copy: { kind: 'shot', version: 3, open: `/api/entries/${id}/versions/3/shot` } }))
    await page.open(`/lists/${list.id}`)
    expect(link(titleIn(tileOf(html.id)))).toEqual({ href: `/api/entries/${html.id}/versions/8/html`, blank: true, hint: 'Öffnet die neueste Archivkopie in einem neuen Tab', to: 'copy' })
    expect(link(pictureIn(tileOf(shot.id)))).toMatchObject({ href: `/api/entries/${shot.id}/versions/3/shot`, blank: true })
  })

  it('MARK-34 AC-7, EC-2, EC-4, EC-6: a missing target falls back and says so beforehand', async () => {
    const list = page.server.addList({ name: 'Rückfall' })
    const plain = made(list.id, 'https://example.com/a', nothing)
    const home = made(list.id, 'http://192.168.1.20/', nothing, { fetch_state: 'local' })
    const file = made(list.id, 'https://example.com/f', nothing)
    file.url = ''
    file.file = { kind: 'image', name: 'bild.png', version: 4, open: `/api/entries/${file.id}/versions/4/file` }
    const bare = made(list.id, 'https://example.com/n', nothing)
    bare.url = ''
    const expected: Record<string, [number, ReturnType<typeof link>][]> = {
      reader: [
        [plain.id, { href: 'https://example.com/a', blank: true, hint: 'Kein lesbarer Text: öffnet die Seite', to: 'original' }],
        [home.id, { href: 'http://192.168.1.20/', blank: true, hint: 'Kein lesbarer Text: öffnet die Seite', to: 'original' }],
        [file.id, { href: `/api/entries/${file.id}/versions/4/file`, blank: true, hint: 'Kein lesbarer Text: öffnet die Datei', to: 'original' }],
        [bare.id, { href: `/entries/${bare.id}`, blank: false, hint: 'Kein lesbarer Text: öffnet die Details', to: 'detail' }],
      ],
      copy: [
        [plain.id, { href: 'https://example.com/a', blank: true, hint: 'Keine Archivkopie: öffnet die Seite', to: 'original' }],
        [home.id, { href: 'http://192.168.1.20/', blank: true, hint: 'Keine Archivkopie: öffnet die Seite', to: 'original' }],
        [file.id, { href: `/api/entries/${file.id}/versions/4/file`, blank: true, hint: 'Keine Archivkopie: öffnet die Datei', to: 'original' }],
        [bare.id, { href: `/entries/${bare.id}`, blank: false, hint: 'Keine Archivkopie: öffnet die Details', to: 'detail' }],
      ],
      original: [[bare.id, { href: `/entries/${bare.id}`, blank: false, hint: 'Keine Adresse: öffnet die Details', to: 'detail' }]],
    }
    for (const [target, wanted] of Object.entries(expected)) {
      await reopen(target, `/lists/${list.id}`)
      for (const [id, shown] of wanted) expect([target, link(titleIn(rowOf(id)))]).toEqual([target, shown])
    }
  })
})

describe('MARK-34 the menu "…", reading, rights', () => {
  it('MARK-34 AC-8: the menu offers the targets the entry has after "Details", each where it leads', async () => {
    const list = page.server.addList({ name: 'Menü' })
    const full = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }))
    const bare = made(list.id, 'https://example.com/b', nothing)
    await page.open(`/lists/${list.id}`)
    let menu = await rowMenu(full.id)
    const items = [...menu.querySelectorAll<HTMLElement>('[role="menuitem"]')].map((each) => each.dataset.testid)
    expect(items.slice(0, 4)).toEqual(['entry-row-open', 'entry-row-original', 'entry-row-reader', 'entry-row-copy'])
    expect(item(menu, 'original')!.textContent).toBe('Originalseite öffnen')
    expect(link(item(menu, 'original'))).toMatchObject({ href: 'https://example.com/a', blank: true })
    expect(item(menu, 'reader')!.textContent).toBe('Lesemodus')
    expect(link(item(menu, 'reader'))).toMatchObject({ href: `/entries/${full.id}/read/7`, blank: false })
    expect(item(menu, 'copy')!.textContent).toBe('Archivkopie öffnen')
    expect(link(item(menu, 'copy'))).toMatchObject({ href: `/api/entries/${full.id}/versions/8/html`, blank: true })
    await page.click(item(menu, 'copy'))
    expect(page.$('entry-row-menu')).toBeNull()
    expect(calls('POST', `/api/entries/${full.id}/read`)).toHaveLength(1)
    menu = await rowMenu(bare.id)
    expect([item(menu, 'original'), item(menu, 'reader'), item(menu, 'copy')].map((each) => each !== null)).toEqual([true, false, false])
    await page.click(item(menu, 'original'))
    menu = await rowMenu(full.id)
    await page.click(item(menu, 'reader'))
    expect(page.where()).toBe(`/entries/${full.id}/read/7`)
  })

  it('MARK-34 AC-8: a file entry offers "Datei öffnen"', async () => {
    const list = page.server.addList({ name: 'Dateien' })
    const file = made(list.id, 'https://example.com/f', (id) => ({ reader: null, copy: { kind: 'file', version: 4, open: `/api/entries/${id}/versions/4/file` } }))
    file.url = ''
    file.file = { kind: 'pdf', name: 'a.pdf', version: 4, open: `/api/entries/${file.id}/versions/4/file` }
    await page.open(`/lists/${list.id}`)
    const menu = await rowMenu(file.id)
    expect(item(menu, 'original')!.textContent).toBe('Datei öffnen')
    expect(link(item(menu, 'original'))!.href).toBe(`/api/entries/${file.id}/versions/4/file`)
  })

  it('MARK-34 AC-10: a click on the original page or the copy tells the server it was read, the middle button too; the details open with "opened"', async () => {
    const list = page.server.addList({ name: 'Gelesen' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }))
    for (const target of ['original', 'copy']) {
      await reopen(target, `/lists/${list.id}`)
      await page.click(titleIn(rowOf(entry.id)))
      await act(async () => {
        pictureIn(rowOf(entry.id)).dispatchEvent(new MouseEvent('auxclick', { bubbles: true, button: 1 }))
      })
      await page.settle()
      expect([target, calls('POST', `/api/entries/${entry.id}/read`).length]).toEqual([target, 2])
    }
    await reopen('detail', `/lists/${list.id}`)
    await page.click(titleIn(rowOf(entry.id)))
    expect(page.where()).toBe(`/entries/${entry.id}`)
    expect(calls('GET', `/api/entries/${entry.id}`)).not.toHaveLength(0)
  })

  it('MARK-34 AC-11: in a list shared for reading the own choice holds the same way', async () => {
    chosen = 'reader'
    const list = page.server.addList({ name: 'Geteilt', level: 'read' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 5, copy: htmlCopy(id, 5) }))
    await page.open(`/lists/${list.id}`)
    expect(entry.level).toBe('read')
    expect(link(titleIn(rowOf(entry.id)))!.href).toBe(`/entries/${entry.id}/read/5`)
    const menu = await rowMenu(entry.id)
    expect([item(menu, 'original'), item(menu, 'reader'), item(menu, 'copy')].every((each) => each !== null)).toBe(true)
  })

  it('MARK-34 AC-12: "Öffnen" on the entry\'s page always opens the original page, whatever the choice', async () => {
    chosen = 'copy'
    const list = page.server.addList({ name: 'Seite' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }))
    await page.open(`/entries/${entry.id}`)
    const open = page.$('entry-open') as HTMLAnchorElement
    expect([open.getAttribute('href'), open.getAttribute('target')]).toEqual(['https://example.com/a', '_blank'])
  })
})

describe('MARK-34 the edges', () => {
  it('MARK-34 EC-1: while several are being chosen the click chooses and opens nothing', async () => {
    chosen = 'detail'
    const list = page.server.addList({ name: 'Auswahl' })
    const entry = made(list.id, 'https://example.com/a', nothing)
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    const event = new MouseEvent('click', { bubbles: true, cancelable: true })
    await act(async () => {
      titleIn(rowOf(entry.id)).dispatchEvent(event)
    })
    await page.settle()
    expect(event.defaultPrevented).toBe(true)
    expect(page.where()).toBe(`/lists/${list.id}`)
    expect(calls('POST', `/api/entries/${entry.id}/read`)).toHaveLength(0)
    expect(page.$$('entry-pick').find((pick) => pick.dataset.id === String(entry.id))!.getAttribute('aria-checked')).toBe('true')
  })

  it('MARK-34 EC-1 (review B3): while several are being chosen the middle button opens nothing and counts nothing as read', async () => {
    const list = page.server.addList({ name: 'Auswahl' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }))
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-select'))
    for (const target of [titleIn(rowOf(entry.id)), pictureIn(rowOf(entry.id))]) {
      const event = new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 })
      await act(async () => {
        target.dispatchEvent(event)
      })
      expect(event.defaultPrevented).toBe(true)
    }
    await page.settle()
    expect(calls('POST', `/api/entries/${entry.id}/read`)).toHaveLength(0)
  })

  it('MARK-34 EC-5: a dead page still opens the original page; the copy stays in the menu', async () => {
    const list = page.server.addList({ name: 'Tot' })
    const entry = made(list.id, 'https://example.com/a', (id) => ({ reader: 7, copy: htmlCopy(id, 8) }), { dead: true })
    await page.open(`/lists/${list.id}`)
    expect(link(titleIn(rowOf(entry.id)))).toMatchObject({ href: 'https://example.com/a', blank: true, to: 'original' })
    const menu = await rowMenu(entry.id)
    expect(item(menu, 'copy')).not.toBeNull()
  })

  it('MARK-34 EC-7: on a phone the same targets, the details and the reading view inside the app', async () => {
    windowWidth(true)
    chosen = 'reader'
    const list = page.server.addList({ name: 'Handy' })
    const reads = made(list.id, 'https://example.com/a', () => ({ reader: 7, copy: null }))
    const none = made(list.id, 'https://example.com/b', nothing)
    await page.open(`/lists/${list.id}`)
    expect(link(titleIn(rowOf(reads.id)))).toMatchObject({ href: `/entries/${reads.id}/read/7`, blank: false })
    expect(link(titleIn(rowOf(none.id)))).toMatchObject({ href: 'https://example.com/b', blank: true })
    await reopen('copy', `/lists/${list.id}`)
    expect(link(titleIn(rowOf(reads.id)))).toMatchObject({ href: 'https://example.com/a', blank: true })
  })

  it('MARK-34 EC-8: the targets come with the rows, a click asks for nothing, a new version shows at the next refresh', async () => {
    chosen = 'copy'
    const list = page.server.addList({ name: 'Viele' })
    const many = Array.from({ length: 30 }, (_, n) => made(list.id, `https://example.com/${n}`, nothing))
    await page.open(`/lists/${list.id}`)
    expect(page.$$('entry-row')).toHaveLength(30)
    expect(calls('GET', '/api/me/click')).toHaveLength(1)
    const late = many[3]
    expect(link(titleIn(rowOf(late.id)))!.to).toBe('original')
    const before = page.server.calls.length
    await page.click(titleIn(rowOf(late.id)))
    expect(page.server.calls.slice(before).map((call) => `${call.method} ${call.path}`)).toEqual([`POST /api/entries/${late.id}/read`])
    late.click = { reader: null, copy: htmlCopy(late.id, 12) }
    await act(async () => entriesChanged())
    await page.settle()
    expect(link(titleIn(rowOf(late.id)))).toMatchObject({ href: `/api/entries/${late.id}/versions/12/html`, to: 'copy' })
  })

  it('MARK-34 AC-2: "Alle Einträge" and the home page open the same targets', async () => {
    chosen = 'detail'
    const list = page.server.addList({ name: 'Überall' })
    const entry = made(list.id, 'https://example.com/a', nothing)
    await page.open('/all')
    expect(link(titleIn(rowOf(entry.id)))).toMatchObject({ href: `/entries/${entry.id}`, to: 'detail' })
    await reopen('detail', '/')
    const rows = page.$$('entry-row').filter((row) => row.dataset.id === String(entry.id))
    expect(rows.length).toBeGreaterThan(0)
    for (const row of rows) expect(link(titleIn(row))).toMatchObject({ href: `/entries/${entry.id}`, to: 'detail' })
  })

  it('MARK-34 AC-4: back from the details to the same place of the list, with the filter and the entries loaded', async () => {
    chosen = 'detail'
    const list = page.server.addList({ name: 'Lang' })
    const many = Array.from({ length: 60 }, (_, n) => made(list.id, `https://example.com/${n}`, nothing))
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('entries-more'))
    expect(page.$$('entry-row')).toHaveLength(60)
    const main = page.box.querySelector('main')!
    main.scrollTop = 1234
    main.dispatchEvent(new Event('scroll'))
    const deep = many[5]
    await page.click(titleIn(rowOf(deep.id)))
    expect(page.where()).toBe(`/entries/${deep.id}`)
    const asked = calls('GET', '/api/entries').length
    main.scrollTop = 0
    await page.click(page.$('entry-back'))
    expect(page.where()).toBe(`/lists/${list.id}`)
    expect(page.$$('entry-row')).toHaveLength(60)
    expect(main.scrollTop).toBe(1234)
    // Drawn again at once, then refreshed with as many as it showed (a page of 50 would leave "Mehr laden").
    expect(calls('GET', '/api/entries').length).toBe(asked + 1)
    expect(page.$('entries-more')).toBeNull()
  })

  it('MARK-34 AC-4: the link back leads to the list anew when the details were not opened from it', async () => {
    const list = page.server.addList({ name: 'Direkt' })
    const many = Array.from({ length: 60 }, (_, n) => made(list.id, `https://example.com/${n}`, nothing))
    await page.open(`/entries/${many[5].id}`)
    await page.click(page.$('entry-back'))
    expect(page.where()).toBe(`/lists/${list.id}`)
    expect(page.$$('entry-row')).toHaveLength(50)
    expect(page.$('entries-more')).not.toBeNull()
  })
})
