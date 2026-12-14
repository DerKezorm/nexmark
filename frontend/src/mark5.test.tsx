// @vitest-environment jsdom
/**
 * MARK-5 Wächter as the page shows it: the dialog with its kinds, price, words, area and beats (AC-1, AC-4 to AC-6,
 * AC-8, AC-11, EC-8, EC-11), the box on an entry's page (AC-9, AC-10, AC-12), the state of every card with its word
 * (AC-13, EC-1, EC-4), the sentences of a change (AC-2, AC-4, AC-5, EC-3), "Anpassen" and "Preis erkannt" in "Link
 * speichern" (AC-7, AC-16) and the list's defaults with "auf bestehende anwenden" (AC-14). The server's side is
 * `backend/tests/test_mark5.py`.
 */
import { act } from 'react'

import type { FakeArchive } from './archive/fakeArchive'
import type { FakeEntries } from './entries/fakeEntries'
import i18n from './i18n'
import { makePage, windowWidth, type Page } from './lists/harness'
import type { FakeWatchers } from './watchers/fakeWatchers'
import { money, sentenceText } from './watchers/sentence'

let page: Page
let entries: FakeEntries
let archive: FakeArchive
let watchers: FakeWatchers

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
  archive = page.archive
  watchers = page.watchers
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const text = (testId: string) => (page.$(testId)?.textContent ?? '').replace(/\s/g, ' ')

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

function entry(extra: Record<string, unknown> = {}, listExtra: Record<string, unknown> = {}, title = 'Ferienhaus am See') {
  const list = page.server.lists.find((each) => each.name === 'Urlaub 2027') ?? Object.assign(page.server.addList({ name: 'Urlaub 2027' }), listExtra)
  const made = entries.add({ url: `https://${title.toLowerCase().replace(/\W+/g, '-')}.example.com/`, listId: list.id, title })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null, watchers: [], watch_states: [] }, extra)
  return { list, made }
}

async function openDialog(entryId: number): Promise<void> {
  await page.open(`/entries/${entryId}`)
  await page.click(page.$('watch-box-edit') ?? page.$('watch-box-set'))
}

describe('MARK-5 the dialog "Wächter"', () => {
  test('MARK-5 AC-1 AC-11: the kinds with their hints, a second watcher with its own kind, "Wächter entfernen"', async () => {
    const { made } = entry({ follows_default: false })
    const price = watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' })
    await openDialog(made.id)
    const kinds = page.$$('spec-editor')[0].querySelectorAll('label')
    expect([...kinds].slice(0, 5).map((label) => label.querySelector('.font-medium')?.textContent)).toEqual(['Jede Änderung', 'Preis', 'Wort taucht auf', 'Wort verschwindet', 'Nur Seite tot'])
    expect(page.$('spec-editor')!.textContent).toContain('Datum, Uhrzeit und Zähler zählen nicht.')
    await page.click(page.$('spec-add'))
    await page.click(page.$('spec-kind-word_appears-1'))
    await page.type(page.$('spec-words-1'), 'Pool, Sauna')
    await page.click(page.$('watcher-save'))
    expect(calls('POST', `/api/entries/${made.id}/watchers`)[0].body).toEqual({ kind: 'word_appears', every: '6h', words: ['Pool', 'Sauna'] })
    expect(calls('PATCH', `/api/entries/${made.id}/watchers/${price.id}`)).toHaveLength(0)
    await openDialog(made.id)
    await page.click(page.$('spec-remove-0'))
    await page.click(page.$('watcher-save'))
    expect(calls('DELETE', `/api/entries/${made.id}/watchers/${price.id}`)).toHaveLength(1)
  })

  test('MARK-5 AC-4 EC-8 EC-11: "unter Zielpreis" needs a number, a wrong one stays at its field, then only the changed fields go', async () => {
    const { made } = entry()
    const price = watchers.add(made.id, { kind: 'price', every: '1h', price_when: 'falls' })
    await openDialog(made.id)
    expect([...(page.$('spec-when-0') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['sich ändert', 'fällt', 'unter Zielpreis fällt'])
    await choose(page.$('spec-when-0'), 'below')
    await page.type(page.$('spec-target-0'), 'tausend')
    await page.click(page.$('watcher-save'))
    expect(text('spec-target-problem-0')).toBe('Gib eine Zahl ein, etwa 1090 oder 1.090,50.')
    expect(page.server.calls.filter((call) => call.method === 'PATCH')).toHaveLength(0)
    await page.type(page.$('spec-target-0'), '1.090')
    await page.click(page.$('watcher-save'))
    expect(calls('PATCH', `/api/entries/${made.id}/watchers/${price.id}`)[0].body).toEqual({ price_when: 'below', target: 1090 })
  })

  test('MARK-5 AC-5: a word watcher needs one word at least', async () => {
    const { made } = entry()
    await openDialog(made.id)
    await page.click(page.$('spec-kind-word_gone-0'))
    await page.click(page.$('watcher-save'))
    expect(text('spec-words-problem-0')).toBe('Gib mindestens ein Wort ein.')
    expect(page.server.calls.filter((call) => call.method === 'POST' && call.path.endsWith('/watchers'))).toHaveLength(0)
  })

  test('MARK-5 AC-6: the five beats, the list\'s marked "(Vorgabe)"', async () => {
    const { made } = entry({}, { watch_defaults: [{ kind: 'any', every: '1d' }] })
    watchers.add(made.id, { kind: 'any', every: '1d' })
    await openDialog(made.id)
    const options = [...(page.$('spec-every-0') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(options).toEqual(['alle 15 Minuten', 'jede Stunde', 'alle 6 Stunden', 'täglich (Vorgabe)', 'wöchentlich'])
  })

  test('MARK-5 AC-11: behind the address lies a file, only "Jede Änderung" or none', async () => {
    const { made } = entry()
    watchers.fileOnly = true
    await openDialog(made.id)
    expect(text('spec-file-only')).toContain('Sie kann nur auf jede Änderung geprüft werden.')
    expect(page.$('spec-kind-price-0')).toBeNull()
    expect(page.$('spec-kind-any-0')).not.toBeNull()
  })

  test('MARK-5 AC-8 EC-1 AC-16: a gone area says so on the card, "Neu wählen" opens the picker, a click and a name take it', async () => {
    const { list, made } = entry()
    const row = watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls', area: { selector: '#old', name: 'Preis' } }, { state: 'area_missing', last_check_at: '2026-12-12T09:00:00Z' })
    archive.add(made.id)
    watchers.boxes = [
      [0, 0, 1280, 2400, 'body', 'Ferienhaus am See 1.090 € pro Woche'],
      [0, 0, 1280, 400, '#price', '1.090 € pro Woche'],
    ]
    watchers.textPrice = { value: 1090, currency: '€', unit: 'pro Woche', text: '1.090 € pro Woche' }
    await page.open(`/lists/${list.id}`)
    expect(text('row-state')).toContain('Bereich fehlt')
    expect(text('entry-change')).toBe('Den Bereich „Preis“ gibt es so nicht mehr. Die Seite wurde umgebaut.')
    await page.click(page.$('row-state-rechoose'))
    expect(page.where()).toBe(`/entries/${made.id}?area=${row.id}`)
    expect(text('area-picker')).toContain('Klicke auf den Teil der Seite, den nexmark beobachten soll.')
    await act(async () => {
      page.$('area-shot')!.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 10, clientY: 10 }))
    })
    await page.settle()
    expect(text('area-picked')).toBe('Gewählt: „1.090 € pro Woche“')
    expect(text('area-price')).toBe('Gefunden: 1.090 € pro Woche. Rest der Seite wird nicht beachtet.')
    await page.click(page.$('area-take'))
    expect(text('area-name-problem')).toBe('Gib dem Bereich einen Namen.')
    await page.type(page.$('area-name'), 'Preis')
    await page.click(page.$('area-take'))
    expect(text('spec-area-0')).toBe('Bereich: „Preis“')
    await page.click(page.$('watcher-save'))
    expect(calls('PATCH', `/api/entries/${made.id}/watchers/${row.id}`)[0].body).toEqual({ area: { selector: '#price', name: 'Preis' } })
  })

  test('MARK-5 AC-8: "Ganze Seite" takes the area away', async () => {
    const { made } = entry()
    const row = watchers.add(made.id, { kind: 'any', every: '6h', area: { selector: '#news', name: 'Neuigkeiten' } })
    await openDialog(made.id)
    await page.click(page.$('spec-whole-0'))
    expect(text('spec-area-0')).toBe('Bereich: Ganze Seite')
    await page.click(page.$('watcher-save'))
    expect(calls('PATCH', `/api/entries/${made.id}/watchers/${row.id}`)[0].body).toEqual({ area: null })
  })

  test('MARK-5 the dialog fits a phone', async () => {
    windowWidth(true)
    const { made } = entry()
    watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' })
    await openDialog(made.id)
    expect(page.$('watcher-dialog')).not.toBeNull()
    expect(page.$('watcher-save')!.textContent).toBe('Speichern')
  })
})

describe('MARK-5 the box "Wächter" on the entry', () => {
  test('MARK-5 AC-9 AC-10 AC-12: what, beat, last and next; "Jetzt prüfen", "Pausieren" with who and when, "Fortsetzen"', async () => {
    const { made } = entry({ follows_default: true }, { watch_defaults: [{ kind: 'price', every: '6h' }] })
    const row = watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' }, { last_check_at: '2026-12-12T10:00:00Z', found_price: { value: 312, currency: '€', unit: '', text: '312 €' } })
    await page.open(`/entries/${made.id}`)
    expect(text('watch-box-kind')).toBe('Preis')
    expect(text('watch-box-every')).toBe('alle 6 Stunden (Vorgabe der Liste)')
    expect(text('watch-box-last')).toContain('unverändert 312 €')
    expect(text('watch-box-mark')).toBe('Vorgabe')
    await page.click(page.$('watch-box-check'))
    expect(calls('POST', `/api/entries/${made.id}/watchers/${row.id}/check`)).toHaveLength(1)
    await page.click(page.$('watch-box-pause'))
    expect(calls('POST', `/api/entries/${made.id}/watchers/${row.id}/pause`)).toHaveLength(1)
    expect(text('watch-box-next')).toContain('Pausiert von Anna am')
    expect(text('watch-box-next')).toContain('Seite tot wird weiter täglich geprüft.')
    await page.click(page.$('watch-box-resume'))
    expect(calls('POST', `/api/entries/${made.id}/watchers/${row.id}/resume`)).toHaveLength(1)
  })

  test('MARK-5 AC-13: opening the entry sees "Neu geändert", its refreshes do not', async () => {
    const { made } = entry()
    watchers.add(made.id, { kind: 'any', every: '6h' })
    await page.open(`/entries/${made.id}`)
    await page.click(page.$('watch-box-check'))
    const asked = vi.mocked(fetch).mock.calls.map(([url]) => String(url)).filter((url) => url.startsWith(`/api/entries/${made.id}`) && !url.includes('/watchers') && !url.includes('/versions') && !url.includes('/notify'))
    expect(asked[0]).toBe(`/api/entries/${made.id}?opened=true`)
    expect(asked.slice(1).length).toBeGreaterThan(0)
    expect(asked.slice(1).every((url) => url === `/api/entries/${made.id}`)).toBe(true)
  })

  test('MARK-5 AC-15: who may only read sees the watchers, not the buttons', async () => {
    const { made } = entry({ level: 'read' })
    watchers.add(made.id, { kind: 'any', every: '6h' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('watch-box-row')).not.toBeNull()
    expect(page.$('watch-box-edit')).toBeNull()
    expect(page.$('watch-box-check')).toBeNull()
  })
})

describe('MARK-5 the cards of a list', () => {
  test('MARK-5 AC-13 AC-4 EC-4: every state with a word, the change as a sentence, "Fortsetzen"', async () => {
    const { list, made: changed } = entry({ changed: true, last_sentence: { key: 'price_down', values: { old: 349, new: 299, percent: -14, currency: '€' } } }, {}, 'Ferienhaus')
    watchers.add(changed.id, { kind: 'price', every: '6h' }, { state: 'changed', last_sentence: { key: 'price_down', values: { old: 349, new: 299, percent: -14, currency: '€' } } })
    const { made: quiet } = entry({}, {}, 'Fahrrad')
    watchers.add(quiet.id, { kind: 'price', every: '6h' }, { last_check_at: '2026-12-12T12:00:00Z', found_price: { value: 312, currency: '€', unit: '', text: '312 €' } })
    const { made: paused } = entry({}, {}, 'Zelt')
    watchers.add(paused.id, { kind: 'any', every: '6h' }, { paused: true, paused_at: '2026-12-10T12:00:00Z', paused_by: { id: 1, name: 'Anna', avatar: null } })
    const { made: blocked } = entry({}, {}, 'Kajak')
    watchers.add(blocked.id, { kind: 'any', every: '6h' }, { state: 'blocked', blocks: 3, blocked_status: 403, daily: true })
    await page.open(`/lists/${list.id}`)
    const states = page.$$('row-state').map((each) => each.getAttribute('data-state'))
    // "Neu geändert" stands once, at the title (MARK-7), not again as a state.
    expect(states.sort()).toEqual(['blocked', 'paused', 'watching'])
    expect(page.$$('entry-mark-changed')).toHaveLength(1)
    const lines = page.$$('entry-change').map((each) => (each.textContent ?? '').replace(/\s/g, ' '))
    expect(lines).toContain('Preis von 349 € auf 299 € gefallen (−14 %)')
    expect(lines).toContain('Die Seite weist nexmark ab (403). Dreimal versucht, Takt auf täglich gesenkt.')
    expect(lines.some((line) => line.startsWith('Unverändert 312 €, zuletzt geprüft'))).toBe(true)
    expect(lines.some((line) => line.startsWith('Pausiert von Anna am') && line.endsWith('Seite tot wird weiter täglich geprüft.'))).toBe(true)
    await page.click(page.$('row-state-resume'))
    expect(page.server.calls.some((call) => call.method === 'POST' && call.path.endsWith('/resume'))).toBe(true)
  })
})

describe('MARK-5 the sentences', () => {
  test('MARK-5 AC-2 AC-5 AC-8: paragraphs, words and an area in words', () => {
    const t = i18n.getFixedT('de')
    expect(sentenceText({ key: 'paragraphs', values: { changed: 3, added: 1, removed: 0 } }, t, 'de')).toBe('3 Absätze geändert, 1 neu')
    expect(sentenceText({ key: 'paragraphs', values: { changed: 1, added: 0, removed: 2, area: 'News' } }, t, 'de')).toBe('Bereich „News“: 1 Absatz geändert, 2 weg')
    expect(sentenceText({ key: 'word_appears', values: { word: 'Pool' } }, t, 'de')).toBe('„Pool“ steht jetzt auf der Seite')
    expect(sentenceText({ key: 'price_below', values: { target: 1100, new: 1090, currency: '€' } }, t, 'de').replace(/\s/g, ' ')).toBe('Preis unter 1.100 € gefallen: jetzt 1.090 €')
  })

  test('MARK-5 EC-3: euro, dollar, pound and franc as people read them', () => {
    expect(money(299, '€', 'de').replace(/\s/g, ' ')).toBe('299 €')
    expect(money(1299, '$', 'en')).toBe('$1,299')
    expect(money(49.9, '£', 'en')).toBe('£49.90')
    expect(money(120, 'CHF', 'de')).toContain('CHF')
    const t = i18n.getFixedT('en')
    expect(sentenceText({ key: 'price_up', values: { old: 1000, new: 1100, percent: 10, currency: '$' } }, t, 'en')).toBe('Price rose from $1,000 to $1,100 (+10%)')
  })
})

describe('MARK-5 "Link speichern" and the list', () => {
  test('MARK-5 AC-16 AC-7: "Preis erkannt" from the page, "Anpassen" gives the link its own watchers', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', watch_defaults: [{ kind: 'price', every: '6h' }] })
    const url = 'https://ferienhaus.example.com/haus'
    entries.previews.set(url, { title: 'Haus Lindenhof', price: { value: 1240, currency: '€', unit: 'pro Woche', text: '1.240 € pro Woche' } })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await page.type(page.$('save-url'), url)
    await act(async () => {
      page.$('save-url')!.dispatchEvent(new FocusEvent('focusout', { bubbles: true }))
    })
    await page.settle()
    expect((page.$('save-fetched')?.textContent ?? '').replace(/\s/g, ' ')).toContain('Preis erkannt: 1.240 € pro Woche')
    await page.click(page.$('save-adjust'))
    await choose(page.$('spec-every-0'), '1h')
    await page.click(page.$('adjust-take'))
    expect(text('save-watchers')).toContain('Eigene')
    await page.click(page.$('save-go'))
    expect(calls('POST', '/api/entries')[0].body).toMatchObject({ watchers: [{ kind: 'price', every: '1h', price_when: 'falls' }] })
  })

  test('MARK-5 AC-14 AC-7: "Vorgaben auch auf bestehende Einträge anwenden" with the count, each entry "Vorgabe" or "Eigene"', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', watch_defaults: [{ kind: 'price', every: '6h' }] })
    for (const [at, own] of [false, false, false, true, true, true].entries()) entry({ follows_default: !own }, {}, `Haus ${at + 1}`)
    await page.open(`/lists/${list.id}/edit/watchers`)
    expect(text('list-apply-count')).toBe('3 von 6 Einträgen folgen der Vorgabe. 3 haben eigene Einstellungen und bleiben, wie sie sind.')
    expect(page.$$('list-entry-mark').map((each) => each.textContent).sort()).toEqual(['Eigene', 'Eigene', 'Eigene', 'Vorgabe', 'Vorgabe', 'Vorgabe'])
    await page.click(page.$('spec-add'))
    await page.click(page.$('spec-kind-word_appears-1'))
    await page.type(page.$('spec-words-1'), 'Pool')
    await page.click(page.$('list-apply'))
    await page.click(page.$('edit-save'))
    expect(calls('PUT', `/api/lists/${list.id}/watch-defaults`)[0].body).toEqual({
      watch_defaults: [
        { kind: 'price', every: '6h', price_when: 'falls' },
        { kind: 'word_appears', every: '6h', words: ['Pool'] },
      ],
      apply: true,
    })
  })
})

describe('MARK-5 test findings, round 1 (T1, T8)', () => {
  test('MARK-5 AC-21: "Preis nicht gefunden" and the warning under the title lead straight to choosing the area', async () => {
    const { list, made } = entry()
    const row = watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' }, { state: 'no_price', last_check_at: '2026-12-12T09:00:00Z' })
    archive.add(made.id)
    await page.open(`/lists/${list.id}`)
    expect(text('row-state')).toContain('Preis nicht gefunden')
    expect(text('entry-change')).toBe('Kein eindeutiger Preis gefunden. Wähle den Bereich mit dem Preis.')
    await page.click(page.$('entry-change-link'))
    expect(page.where()).toBe(`/entries/${made.id}?area=${row.id}`)
    expect(text('area-picker')).toContain('Klicke auf den Teil der Seite, den nexmark beobachten soll.')
    await page.open(`/lists/${list.id}`)
    expect(text('row-state-choose-area')).toBe('Bereich wählen')
    await page.click(page.$('row-state-choose-area'))
    expect(page.where()).toBe(`/entries/${made.id}?area=${row.id}`)
    expect(page.$('area-picker')).not.toBeNull()
  })

  test('MARK-5 AC-21: who may only read gets "Details" and no link on the warning', async () => {
    const { list, made } = entry({ level: 'read' })
    watchers.add(made.id, { kind: 'price', every: '6h' }, { state: 'no_price' })
    await page.open(`/lists/${list.id}`)
    expect(page.$('row-state-choose-area')).toBeNull()
    expect(page.$('entry-change-link')).toBeNull()
    expect(page.$('row-state-details')).not.toBeNull()
  })

  test('MARK-5 AC-21: "Wächter für diesen Link" shows the area and where it is chosen', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', watch_defaults: [{ kind: 'price', every: '6h' }] })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await page.type(page.$('save-url'), 'https://markt.example.com/tv')
    await page.click(page.$('save-adjust'))
    expect(text('adjust-dialog')).toContain('Wächter 1')
    expect(text('spec-area-later-0')).toBe('Bereich: Ganze SeiteDen Bereich wählst du nach dem Speichern im Wächter des Eintrags, sobald das erste Bildschirmfoto da ist.')
  })

  test('MARK-5 EC-12 AC-20 EC-14: a click on "749," takes the whole price, read on the newest version; an area without one says so', async () => {
    const { made } = entry()
    const row = watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' }, { state: 'no_price' })
    archive.add(made.id)
    watchers.boxes = [
      [0, 0, 1280, 2400, 'body', 'Fernseher 55 Zoll UVP 999,– € 749,- € Versand 4,95 €'],
      [0, 0, 1280, 80, '#titel', 'Fernseher 55 Zoll'],
      [100, 200, 400, 80, '#preis', 'UVP 999,– € 749,- €'],
      [300, 210, 60, 40, '#preis > span:nth-of-type(2)', '749,'],
    ]
    watchers.areaPrices = { '#preis': { value: 749, currency: '€', unit: '', text: '749,- €' }, '#titel': null }
    await page.open(`/entries/${made.id}?area=${row.id}`)
    await act(async () => {
      page.$('area-shot')!.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 320, clientY: 220 }))
    })
    await page.settle()
    expect(text('area-picked')).toBe('Gewählt: „UVP 999,– € 749,- €“')
    expect(text('area-price')).toBe('Gefunden: 749 €. Rest der Seite wird nicht beachtet.')
    await act(async () => {
      page.$('area-shot')!.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 20, clientY: 20 }))
    })
    await page.settle()
    expect(text('area-picked')).toBe('Gewählt: „Fernseher 55 Zoll“')
    expect(text('area-price')).toBe('Im gewählten Bereich steht kein Preis.')
  })

  test('MARK-5 EC-14: a watcher whose area holds no price says so on the card, in the box and in the dialog', async () => {
    const { list, made } = entry()
    watchers.add(made.id, { kind: 'price', every: '6h', area: { selector: '#preis', name: 'Preis' } }, { state: 'no_price', last_check_at: '2026-12-12T09:00:00Z' })
    archive.add(made.id)
    await page.open(`/lists/${list.id}`)
    expect(text('entry-change')).toBe('Im gewählten Bereich „Preis“ steht kein Preis. Wähle den Bereich neu.')
    expect(text('row-state-choose-area')).toBe('Neu wählen')
    await page.open(`/entries/${made.id}`)
    expect(text('watch-box-last')).toContain('Im gewählten Bereich „Preis“ steht kein Preis.')
    await page.click(page.$('watch-box-edit'))
    expect(text('watcher-dialog')).toContain('Im gewählten Bereich steht kein Preis.')
  })
})
