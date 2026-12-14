// @vitest-environment jsdom
/**
 * MARK-7 Änderungen ansehen as the page shows it: "Letzte Änderungen" at the top of the sidebar with its number (AC-8,
 * EC-5), the page with days, sentences, hints, filters, "Nur neue" and "Alles als gesehen markieren" (AC-2, AC-6,
 * AC-7, AC-10, AC-13, EC-5, EC-6, EC-10), the history with versions to pick (AC-3, AC-12, EC-1), the text comparison
 * (AC-4, EC-2, EC-3, EC-9, EC-12), the picture comparison (AC-5, EC-4, EC-13, EC-17), "Nur Bereich" (AC-9), the box
 * "Fassungen" (AC-14) and the row with one "Neu geändert" and the short diff on a phone (AC-1, AC-11). The server's
 * side is `backend/tests/test_mark7.py`.
 */
import { act } from 'react'

import type { ChangeItem, Comparison, DiffRow, History, HistoryItem, HistoryVersion, Recent } from './changes/api'
import { makePage, windowWidth, type Page } from './lists/harness'
import { ANNA } from './lists/fakeServer'

let page: Page
let recent: Recent
let history: History
let comparison: Comparison
let boxes: { size: [number, number]; boxes: unknown[] }
let asked: { path: string; query: Record<string, string> }[]

const TODAY = new Date().toISOString().slice(0, 10)
const YESTERDAY = new Date(Date.now() - 86400000).toISOString().slice(0, 10)

function item(partial: Partial<ChangeItem> = {}): ChangeItem {
  return {
    id: 1,
    entry_id: 7,
    title: 'Ferienhaus am See',
    url: 'https://ferienhaus.example.com/',
    host: 'ferienhaus.example.com',
    list: { id: 2, name: 'Urlaub 2027', inbox: false, color: 'blue' },
    owner: null,
    kind: 'change',
    topic: 'price',
    sentence: { key: 'price_down', values: { old: 1240, new: 1090, percent: -12, currency: '€' } },
    watcher_id: 3,
    watch_kind: 'price',
    created_at: new Date().toISOString(),
    day: TODAY,
    new: true,
    archived_at: null,
    version_before: 10,
    version_after: 11,
    ...partial,
  }
}

function version(id: number, partial: Partial<HistoryVersion> = {}): HistoryItem {
  return {
    item: 'version',
    id,
    created_at: new Date(Date.now() - (20 - id) * 3600000).toISOString(),
    reason: 'change',
    kind: 'page',
    title: '',
    final_url: '',
    via_browser: false,
    shot: true,
    shot_cut: false,
    shot_width: 1280,
    shot_height: 900,
    shot_missing: '',
    file: false,
    file_type: '',
    file_bytes: 0,
    text_length: 10,
    text_dropped: false,
    shot_dropped: false,
    watcher_id: null,
    sentence: null,
    events: [],
    new: false,
    ...partial,
  } as HistoryItem
}

function brief(id: number, partial: Record<string, unknown> = {}) {
  return { id, created_at: new Date().toISOString(), kind: 'page' as const, shot: true, shot_cut: false, shot_width: 1280, shot_height: 900, file: false, file_type: '', text_dropped: false, sentence: null, reason: 'change', ...partial }
}

function compared(rows: DiffRow[], partial: Partial<Comparison> = {}): Comparison {
  return { before: brief(10), after: brief(11), scope: 'page', area: null, file: false, dropped: false, split: null, area_fallback: false, rows, changed: rows.filter((row) => row.t === 'del' || row.t === 'add').length, lines: rows.length, same: false, ...partial }
}

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  asked = []
  recent = { items: [], next: null, new_total: 0, today: TODAY, zone: 'Europe/Berlin', others: null }
  history = {
    entry: { id: 7, title: 'Ferienhaus am See', url: 'https://ferienhaus.example.com/', host: 'ferienhaus.example.com', level: 'owner', dead: false, list: { id: 2, name: 'Urlaub 2027', inbox: false, color: 'blue' } },
    items: [
      version(11, { new: true, events: [{ id: 5, kind: 'change', topic: 'price', sentence: { key: 'price_down', values: { old: 1240, new: 1090, percent: -12, currency: '€' } }, watcher_id: 3, created_at: new Date().toISOString(), new: true, version_before: 10, version_after: 11 }] }),
      version(10),
      version(9, { reason: 'first' }),
    ],
    total: 3,
    first_version: 9,
    next: null,
    watchers: [{ id: 3, kind: 'price', price_when: 'falls', every: '6h', area: null }],
    area_changes: [],
    keep: null,
    keep_list: 'all',
  }
  comparison = compared([{ t: 'same', x: 'Ferienhaus am See' }, { t: 'del', x: '1.240 € pro Woche' }, { t: 'add', x: '1.090 € pro Woche' }])
  boxes = { size: [1280, 900], boxes: [[100, 200, 300, 100, '#preis', '1.090 €']] }
  page.server.extra.unshift((method, path, body, query) => {
    const params = Object.fromEntries(query.entries())
    if (path.startsWith('/api/changes') || path.includes('/history') || path.includes('/compare') || path === '/api/me/zone' || path.endsWith('/boxes')) asked.push({ path, query: params })
    if (path === '/api/changes' && method === 'GET') return [200, recent]
    if (path === '/api/changes/seen' && method === 'POST') return [204, null]
    if (path === '/api/me/zone') return [204, null]
    if (/^\/api\/entries\/\d+\/history$/.test(path)) return [200, history]
    if (/^\/api\/entries\/\d+\/compare$/.test(path)) return [200, comparison]
    if (/\/boxes$/.test(path)) return [200, boxes]
    void body
    return null
  })
})

afterEach(() => page.close())

const text = (testId: string) => (page.$(testId)?.textContent ?? '').replace(/\s/g, ' ')
const texts = (testId: string) => page.$$(testId).map((each) => (each.textContent ?? '').replace(/\s/g, ' '))
const posts = () => page.server.calls.filter((call) => call.method === 'POST' && call.path === '/api/changes/seen')

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

describe('MARK-7 the sidebar', () => {
  test('MARK-7 AC-8 EC-5 EC-16: "Letzte Änderungen" at the very top with every unseen change; without one no number', async () => {
    page.server.addList({ name: 'Urlaub 2027', unseen: 3 })
    page.server.shareIn('Geschenke', ANNA, 'read').unseen = 1
    await page.open('/')
    const places = page.$$('sidebar-changes').concat(page.$$('sidebar-all'))
    expect(places[0].compareDocumentPosition(places[1]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // "ganz oben": the first place of the sidebar, above "Suche" as well.
    const first = page.$('sidebar-place-list')!.querySelector('[data-testid^="sidebar-"]')
    expect(first?.getAttribute('data-testid')).toBe('sidebar-changes')
    expect(text('sidebar-changes')).toContain('Letzte Änderungen')
    expect(text('sidebar-changes-count')).toBe('4')
    // EC-16: the page tells the server its time zone (once per page load).
    expect(page.server.calls.some((call) => call.method === 'PUT' && call.path === '/api/me/zone')).toBe(true)
    page.close()
    page = await makePage()
    await page.open('/')
    expect(page.$('sidebar-changes')).not.toBeNull()
    expect(page.$('sidebar-changes-count')).toBeNull()
  })

})

describe('MARK-7 "Letzte Änderungen"', () => {
  test('MARK-7 AC-2 AC-13: days, title, list, sentence, kind of watcher, page, time and "Neu"; dead and area gone with hints', async () => {
    recent = {
      ...recent,
      new_total: 2,
      items: [
        item(),
        item({ id: 2, kind: 'dead', topic: 'dead', sentence: { key: 'dead', values: { reason: 'http_404', since: new Date(Date.now() - 2 * 86400000).toISOString() } }, watch_kind: '', archived_at: '2026-12-03T10:00:00Z', new: true }),
        item({ id: 3, kind: 'area_missing', topic: 'price', sentence: { key: 'area_missing', values: { area: 'Preisbox' } }, day: YESTERDAY, new: false }),
      ],
    }
    await page.open('/changes')
    expect(text('changes-lead')).toBe('Aus allen deinen Listen, neueste zuerst. 2 neu für dich.')
    const days = texts('changes-day-label')
    expect(days[0]).toMatch(/^Heute, /)
    expect(days[1]).toMatch(/^Gestern, /)
    const sentences = texts('change-sentence')
    expect(sentences[0]).toBe('Preis von 1.240 € auf 1.090 € gefallen (−12 %)')
    expect(sentences[1]).toBe('Seite tot: antwortet seit 2 Tagen mit 404')
    expect(sentences[2]).toBe('Bereich nicht gefunden, keine Änderung gemeldet')
    const metas = texts('change-meta')
    expect(metas[0]).toBe('Wächter: Preis · ferienhaus.example.com')
    expect(metas[1]).toBe('Archiv vom 03.12. bleibt erreichbar · ferienhaus.example.com')
    expect(metas[2]).toBe('Bitte Bereich neu wählen · ferienhaus.example.com')
    expect(page.$$('change-new')).toHaveLength(2)
    expect(page.$$('change-row')[0].getAttribute('href')).toBe('/entries/7/history?event=1')
  })

  test('MARK-7 EC-5: without changes the page says what will come here', async () => {
    await page.open('/changes')
    expect(text('changes-empty')).toContain('Hier erscheinen die Änderungen deiner Wächter')
    expect((page.$('changes-seen-all') as HTMLButtonElement).disabled).toBe(true)
  })

  test('MARK-7 AC-10 EC-6: kind, list and "Nur neue" go together; nothing matching says so', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    recent = { ...recent, items: [item()], new_total: 1 }
    await page.open('/changes')
    recent = { ...recent, items: [] }
    await page.click(page.$('changes-topic-price'))
    await choose(page.$('changes-list'), String(list.id))
    await page.click(page.$('changes-only-new'))
    const last = asked.filter((each) => each.path === '/api/changes').at(-1)!
    expect(last.query).toEqual({ topic: 'price', list_id: String(list.id), only_new: 'true' })
    expect(text('changes-no-match')).toContain('Zu diesen Filtern passt keine Änderung.')
    await page.click(page.$('changes-reset'))
    expect(asked.filter((each) => each.path === '/api/changes').at(-1)!.query).toEqual({})
  })

  test('MARK-7 AC-6 EC-10: "Alles als gesehen markieren" for all or the filtered list; a double click marks once', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', unseen: 1 })
    recent = { ...recent, items: [item()], new_total: 1 }
    await page.open('/changes')
    const button = page.$('changes-seen-all') as HTMLButtonElement
    await act(async () => {
      button.click()
      button.click()
    })
    await page.settle()
    expect(posts()).toHaveLength(1)
    expect(posts()[0].body).toEqual({})
    await choose(page.$('changes-list'), String(list.id))
    await page.click(page.$('changes-seen-all'))
    expect(posts()[1].body).toEqual({ list_id: list.id })
  })

  test('MARK-7 AC-7: a list somebody else has too: seen is for me only, said under the list', async () => {
    recent = { ...recent, items: [item({ owner: ANNA })], new_total: 1, others: { list: { id: 2, name: 'Urlaub 2027', inbox: false }, names: ['Ben'] } }
    await page.open('/changes')
    expect(text('changes-others')).toBe('„Gesehen“ gilt nur für dich. Ben sieht dieselben Änderungen in „Urlaub 2027“ weiter als neu, bis sie geöffnet werden.')
    expect(text('change-meta')).toContain('Liste von Anna')
  })

  test('MARK-7 EC-7 EC-8: older changes load a page at a time; a long title stays whole', async () => {
    const long = 'A very long English title of a holiday cottage by the lake with a sauna and a jetty '.repeat(3).trim()
    recent = { ...recent, items: [item({ title: long })], next: '1' }
    await page.open('/changes')
    expect(text('change-title')).toBe(long)
    expect(page.$('change-title')?.className).toContain('break-words')
    recent = { ...recent, items: [item({ id: 9, day: YESTERDAY })], next: null }
    await page.click(page.$('changes-more'))
    expect(page.$$('change-row')).toHaveLength(2)
    expect(asked.filter((each) => each.path === '/api/changes').at(-1)!.query.before).toBe('1')
    expect(page.$('changes-more')).toBeNull()
  })
})

describe('MARK-7 the history', () => {
  test('MARK-7 AC-3 AC-12 AC-2: versions with their sentences, "Neu", the change it was opened at compared', async () => {
    await page.open('/entries/7/history?event=5')
    expect(page.$$('history-version')).toHaveLength(3)
    expect(texts('history-sentence')).toEqual(['Preis von 1.240 € auf 1.090 € gefallen (−12 %)', 'Änderung erkannt', 'Erste Fassung beim Speichern'])
    expect(page.$$('history-new')).toHaveLength(1)
    const picks = page.$$('history-pick') as HTMLInputElement[]
    expect(picks.map((pick) => pick.checked)).toEqual([true, true, false])
    const compare = asked.find((each) => each.path === '/api/entries/7/compare')!
    expect(compare.query).toMatchObject({ a: '10', b: '11', scope: 'page' })
    expect(asked.find((each) => each.path === '/api/entries/7/history')!.query.event).toBe('5')
    expect(text('history-keep')).toBe('Aufbewahrung: alle Fassungen (von der Liste geerbt)')
  })

  test('MARK-7 AC-3: ticking another version compares it with the newer one ticked last', async () => {
    await page.open('/entries/7/history')
    await page.click(page.$$('history-pick')[2])
    const last = asked.filter((each) => each.path === '/api/entries/7/compare').at(-1)!
    expect(last.query).toMatchObject({ a: '9', b: '10' })
  })

  test('MARK-7 EC-1: one version: nothing to compare and no boxes to tick', async () => {
    history = { ...history, items: [version(9, { reason: 'first' })], total: 1 }
    await page.open('/entries/7/history')
    expect(page.$('history-single')).not.toBeNull()
    expect(page.$$('history-pick')).toHaveLength(0)
  })

  test('MARK-7 AC-4 EC-9: removed with "−" struck, new with "+" underlined, same lines folded; text stays text', async () => {
    comparison = compared([
      { t: 'skip', lines: ['eins', 'zwei', 'drei'] },
      { t: 'same', x: 'Ferienhaus' },
      { t: 'del', x: '<img src=x onerror=alert(1)>' },
      { t: 'add', x: '<script>alert(2)</script>' },
    ])
    await page.open('/entries/7/history')
    expect(text('diff-skip')).toBe('… 3 gleiche Zeilen zeigen')
    const removed = page.$('diff-del')!
    expect(removed.textContent).toContain('−')
    expect(removed.className).toContain('line-through')
    expect(page.$('diff-add')!.className).toContain('underline')
    expect(page.$('diff-add')!.textContent).toContain('<script>alert(2)</script>')
    expect(page.box.querySelector('script, img[src="x"]')).toBeNull()
    await page.click(page.$('diff-skip'))
    expect(page.$$('diff-same')).toHaveLength(4)
    expect(text('compare-head')).toContain('→')
  })

  test('MARK-7 EC-2: thousands of changed lines show 200 and "Alles zeigen (N Zeilen)"', async () => {
    const rows: DiffRow[] = Array.from({ length: 5000 }, (_, index) => ({ t: index % 2 ? 'add' : 'del', x: `Zeile ${index}` }))
    comparison = compared(rows)
    await page.open('/entries/7/history')
    expect(page.$$('diff-del').length + page.$$('diff-add').length).toBe(200)
    expect(text('compare-all')).toBe('Alles zeigen (5000 Zeilen)')
    await page.click(page.$('compare-all'))
    expect(page.$$('diff-del').length + page.$$('diff-add').length).toBe(5000)
  })

  test('MARK-7 EC-3: across the moment the area was chosen both stand apart with a hint', async () => {
    history = { ...history, watchers: [{ ...history.watchers[0], area: { selector: '#preis', name: 'Preisbox' } }] }
    comparison = compared([], { scope: 'area', area: { selector: '#preis', name: 'Preisbox' }, split: { set_at: '2026-12-06T10:00:00Z', area: 'Preisbox', from: '', before: ['Ganze Seite eins'], after: ['1.090 €'] } })
    await page.open('/entries/7/history')
    expect(text('compare-split-hint')).toBe('Am 06.12.2026 wurde der Bereich von „ganze Seite“ auf „Preisbox“ umgestellt. Vergleiche über diese Grenze zeigen beide Stände getrennt.')
    expect(text('compare-split')).toContain('Ganze Seite eins')
    expect(text('compare-split')).toContain('1.090 €')
  })

  test('MARK-7 EC-12: a file changed: "Datei geändert", no "Text vergleichen"', async () => {
    comparison = compared([], { file: true, before: brief(10, { kind: 'pdf', shot: false }), after: brief(11, { kind: 'pdf', shot: false }) })
    await page.open('/entries/7/history')
    expect(page.$('compare-text')).toBeNull()
    expect(page.$('compare-images')).not.toBeNull()
    expect(page.$$('compare-no-shot').length).toBeGreaterThan(0)
  })

  test('MARK-7 EC-14: a version no longer kept cannot be compared', async () => {
    page.server.extra.unshift((_method, path) => (/\/compare$/.test(path) ? [404, { detail: { code: 'version_gone' } }] : null))
    await page.open('/entries/7/history')
    expect(text('compare-problem')).toBe('Diese Fassung ist nicht mehr aufbewahrt, der Vergleich geht nicht mehr.')
  })

  test('MARK-7 AC-9: two watchers on two areas: "Nur Bereich" ab Werk, the area of the change looked at, "Ganze Seite"', async () => {
    history = {
      ...history,
      watchers: [
        { id: 3, kind: 'price', price_when: 'falls', every: '6h', area: { selector: '#preis', name: 'Preisbox' } },
        { id: 4, kind: 'word_appears', price_when: null, every: '6h', area: { selector: '#termine', name: 'Termine' } },
      ],
    }
    const first = history.items[0] as HistoryVersion
    history.items[0] = { ...first, events: [{ ...first.events[0], watcher_id: 4 }] }
    await page.open('/entries/7/history?event=5')
    let last = asked.filter((each) => each.path === '/api/entries/7/compare').at(-1)!
    expect(last.query).toMatchObject({ scope: 'area', area: '#termine' })
    await choose(page.$('compare-which-area'), '#preis')
    last = asked.filter((each) => each.path === '/api/entries/7/compare').at(-1)!
    expect(last.query).toMatchObject({ scope: 'area', area: '#preis' })
    await page.click(page.$('compare-page'))
    last = asked.filter((each) => each.path === '/api/entries/7/compare').at(-1)!
    expect(last.query.scope).toBe('page')
    expect(last.query.area).toBeUndefined()
  })

  test('MARK-7 AC-5 EC-13 EC-17 EC-4: side by side with "Vorher"/"Nachher", on top with a slider for the keys, the area framed, the cut said', async () => {
    history = { ...history, watchers: [{ ...history.watchers[0], area: { selector: '#preis', name: 'Preisbox' } }] }
    comparison = compared([], { same: true, after: brief(11, { shot_cut: true }) })
    await page.open('/entries/7/history')
    await page.click(page.$('compare-image'))
    const captions = page.$$('compare-picture').map((each) => each.querySelector('figcaption')?.textContent ?? '')
    expect(captions[0]).toMatch(/^Vorher · /)
    expect(captions[1]).toMatch(/^Nachher · /)
    expect(page.$('compare-cut')).not.toBeNull()
    // On a phone the two lie one under the other (a column below "sm").
    expect(page.$('compare-picture')!.parentElement!.className).toContain('flex-col')
    await page.click(page.$('compare-show-area'))
    expect(page.$$('compare-frame')).toHaveLength(2)
    expect(text('compare-frame')).toContain('Bereich „Preisbox“')
    await page.click(page.$('compare-over'))
    const slider = page.$('compare-slider') as HTMLInputElement
    expect(slider.type).toBe('range')
    expect(slider.getAttribute('aria-label')).toBe('Schieber zwischen Vorher und Nachher')
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(slider, '70')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await page.settle()
    expect(page.$('compare-before-layer')!.getAttribute('style')).toContain('inset(0 30% 0 0)')
  })
})

describe('MARK-7 on the entry and in the list', () => {
  function saved(extra: Record<string, unknown> = {}) {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    const made = page.entries.add({ url: 'https://ferienhaus.example.com/', listId: list.id, title: 'Ferienhaus am See' })
    Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null, watchers: [], watch_states: [] }, extra)
    return { list, made }
  }

  test('MARK-7 AC-14 EC-1: "Vergleichen" beside each version but the first, "Ganzen Verlauf zeigen (N)"', async () => {
    const { made } = saved()
    page.archive.add(made.id, { reason: 'first' })
    const second = page.archive.add(made.id, { reason: 'change' })
    await page.open(`/entries/${made.id}`)
    const links = page.$$('archive-compare')
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe(`/entries/${made.id}/history?b=${second.id}`)
    expect(text('archive-history')).toBe('Ganzen Verlauf zeigen (2)')
  })

  test('MARK-7 AC-1 AC-11: "Neu geändert" once at the title with its sentence; on a phone the short diff and "Verlauf ansehen"', async () => {
    const sentence = { key: 'price_down', values: { old: 1240, new: 1090, percent: -12, currency: '€' } }
    const { list, made } = saved({ changed: true, last_sentence: sentence })
    page.watchers.add(made.id, { kind: 'price', every: '6h' }, { state: 'changed', last_sentence: sentence })
    page.archive.add(made.id, { reason: 'first' })
    windowWidth(true)
    await page.open(`/lists/${list.id}`)
    expect(page.$$('entry-mark-changed')).toHaveLength(1)
    expect(page.$('row-state')).toBeNull()
    expect(text('entry-change')).toBe('Preis von 1.240 € auf 1.090 € gefallen (−12 %)')
    expect(text('short-diff')).toBe('− 1.240 € + 1.090 € · −12 %')
    expect(page.$('short-diff')!.querySelector('.line-through')).not.toBeNull()
    page.close()
    page = await makePage()
    const again = saved({ changed: true, last_sentence: sentence })
    page.archive.add(again.made.id, { reason: 'first' })
    await page.open(`/entries/${again.made.id}`)
    expect(page.$('phone-history-link')?.getAttribute('href')).toBe(`/entries/${again.made.id}/history`)
    expect(text('phone-history-link')).toBe('Verlauf ansehen ›')
  })
})
