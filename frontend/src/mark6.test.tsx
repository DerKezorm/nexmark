// @vitest-environment jsdom
/**
 * MARK-6 Seite tot as the page shows it: the mark "Seite tot" with the sentence and the date of the archive, "täglich
 * geprüft" and "Archiv öffnen" (AC-2), "Wieder erreichbar" with the outage and the content (AC-3), the filter with its
 * count (AC-4), the hint "einmal am Tag" (AC-5), no switch (AC-6), a redirect (EC-3) and a refusing website (EC-4).
 * The server's side is `backend/tests/test_mark6.py`.
 */
import type { Alive } from './entries/api'
import type { FakeEntries } from './entries/fakeEntries'
import i18n from './i18n'
import { makePage, windowWidth, type Page } from './lists/harness'
import { backText, sinceText } from './alive/lines'

let page: Page
let entries: FakeEntries

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
})

afterEach(() => page.close())

const text = (testId: string) => (page.$(testId)?.textContent ?? '').replace(/\s/g, ' ')
const DAY = 24 * 3600 * 1000

function alive(partial: Partial<Alive> = {}): Alive {
  return { dead_since: null, dead_reason: '', back_at: null, back_after: null, back_changed: null, redirect_to: '', blocked: null, checked_at: null, archived_at: null, ...partial }
}

function entry(title: string, extra: Record<string, unknown> = {}) {
  const list = page.server.lists.find((each) => each.name === 'Camping') ?? page.server.addList({ name: 'Camping' })
  const made = entries.add({ url: `https://${title.toLowerCase().replace(/\W+/g, '-')}.example.com/`, listId: list.id, title })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 2, preview: null, watch_states: [], alive: alive() }, extra)
  return { list, made }
}

describe('MARK-6 the cards of a list', () => {
  test('MARK-6 AC-2: a dead link has the mark, the sentence with the date of its archive, "täglich geprüft" and "Archiv öffnen"', async () => {
    const since = new Date(Date.now() - 2 * DAY - 3600_000).toISOString()
    const { list, made } = entry('Camping Nordsee', { dead: true, alive: alive({ dead_since: since, dead_reason: 'http_404', archived_at: '2026-12-03T10:00:00Z' }) })
    await page.open(`/lists/${list.id}`)
    expect(text('entry-mark-dead')).toBe('Seite tot')
    expect(text('entry-change')).toBe('Antwortet seit 2 Tagen mit 404 · Archiv vom 03.12.2026')
    expect(page.$('row-state')!.getAttribute('data-state')).toBe('dead')
    expect(text('row-state')).toContain('täglich geprüft')
    await page.click(page.$('row-state-archive'))
    expect(page.where()).toBe(`/entries/${made.id}`)
    expect(text('alive-dead')).toBe('Seite totAntwortet seit 2 Tagen mit 404. Das Archiv vom 03.12.2026 bleibt.täglich geprüft')
    expect(page.$('archive-versions')!.id).toBe('archive')
  })

  test('MARK-6 AC-1: the sentence for no answer and for today', () => {
    const t = i18n.getFixedT('de')
    expect(sinceText(alive({ dead_since: new Date(Date.now() - 3600_000).toISOString(), dead_reason: 'http_410' }), t)).toBe('Antwortet seit heute mit 410')
    expect(sinceText(alive({ dead_since: new Date(Date.now() - DAY - 60_000).toISOString(), dead_reason: 'no_answer' }), t)).toBe('Antwortet seit 1 Tag nicht')
  })

  test('MARK-6 AC-3: "Wieder erreichbar" with how long it was down and whether the content changed', async () => {
    const { list } = entry('Ostsee', { alive: alive({ back_at: new Date().toISOString(), back_after: 5 * 86400, back_changed: false }) })
    await page.open(`/lists/${list.id}`)
    expect(page.$('row-state')!.getAttribute('data-state')).toBe('back')
    expect(text('row-state')).toContain('Wieder erreichbar')
    expect(text('entry-change')).toBe('Nach 5 Tagen Ausfall antwortet die Seite wieder. Inhalt unverändert.')
    const t = i18n.getFixedT('de')
    expect(backText(alive({ back_after: 3600, back_changed: true }), t)).toBe('Nach kurzem Ausfall antwortet die Seite wieder. Inhalt geändert.')
  })

  test('MARK-6 AC-4: the filter "Seite tot" shows the dead ones and their count', async () => {
    const { list } = entry('Nordsee', { dead: true, alive: alive({ dead_since: new Date().toISOString(), dead_reason: 'http_404' }) })
    entry('Harz')
    await page.open(`/lists/${list.id}`)
    const filter = page.$('entries-filter-dead')
    expect(filter!.textContent!.replace(/\s/g, ' ')).toBe('Seite tot 1')
    await page.click(filter)
    expect(page.$$('entry-mark-dead')).toHaveLength(1)
    expect(document.body.textContent).not.toContain('Harz')
  })

  test('MARK-6 EC-4: a refusing website without a watcher says "Gesperrt", not dead', async () => {
    const { list } = entry('Kajak', { alive: alive({ blocked: 403 }) })
    await page.open(`/lists/${list.id}`)
    expect(page.$('row-state')!.getAttribute('data-state')).toBe('blocked')
    expect(text('row-state')).toContain('Gesperrt')
    expect(text('entry-change')).toBe('Die Seite weist nexmark ab (403). Ob sie noch da ist, lässt sich so nicht prüfen.')
    expect(page.$('entry-mark-dead')).toBeNull()
  })
})

describe('MARK-6 the entry', () => {
  test('MARK-6 EC-3: a redirect elsewhere is a hint at the entry, not dead', async () => {
    const { made } = entry('Produkt', { alive: alive({ redirect_to: 'https://shop.example.com/' }) })
    await page.open(`/entries/${made.id}`)
    expect(text('alive-redirect')).toBe('WeiterleitungDie Adresse leitet jetzt auf https://shop.example.com/ weiter. Vielleicht gibt es die Seite so nicht mehr.')
    expect(page.$('alive-dead')).toBeNull()
  })

  test('MARK-6 AC-5 AC-6: the hint "einmal am Tag" and no switch to turn the check off', async () => {
    const { list, made } = entry('Zelt')
    await page.open(`/lists/${list.id}/edit/watchers`)
    expect(text('edit-watchers')).toContain('Ob eine Seite tot ist, prüft nexmark für jeden Link einmal am Tag, auch ohne Wächter.')
    const labels = [...document.querySelectorAll('label')].map((label) => label.textContent ?? '')
    expect(labels.some((label) => /tot/i.test(label) && label.includes('prüfen'))).toBe(false)
    page.close()
    page = await makePage()
    entries = page.entries
    const again = entry('Zelt')
    await page.open(`/entries/${again.made.id}`)
    expect([...document.querySelectorAll('input[type="checkbox"]')].some((box) => /tot/i.test(box.closest('label')?.textContent ?? ''))).toBe(false)
    expect(made.id).toBeGreaterThan(0)
  })

  test('MARK-6 AC-2: dead at the phone width', async () => {
    windowWidth(true)
    const { list } = entry('Nordsee', { dead: true, alive: alive({ dead_since: new Date().toISOString(), dead_reason: 'http_404', archived_at: '2026-12-10T10:00:00Z' }) })
    await page.open(`/lists/${list.id}`)
    expect(text('entry-mark-dead')).toBe('Seite tot')
    expect(text('entry-change')).toBe('Antwortet seit heute mit 404 · Archiv vom 10.12.2026')
  })
})
