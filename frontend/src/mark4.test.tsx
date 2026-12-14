// @vitest-environment jsdom
/**
 * MARK-4 Seitenabruf und Archiv as the page shows it: the newest version with its screenshot and the versions (AC-1,
 * AC-7), "Jetzt archivieren" (AC-8), the browser's hint and state (AC-2), "Immer im Browser laden" (AC-3), "Fassungen
 * aufbewahren" for the entry and the list with the question before deleting (AC-5, EC-6), a cut screenshot (EC-3), a
 * PDF (EC-5), errors at the entry (EC-1, EC-10, EC-11), storage full (EC-8), a home-network bookmark (AC-12), the
 * entry's own preview picture and a page title as text (EC-12). The server's side is `backend/tests/test_mark4.py`.
 */
import { act } from 'react'

import type { FakeArchive } from './archive/fakeArchive'
import type { FakeEntries } from './entries/fakeEntries'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let entries: FakeEntries
let archive: FakeArchive

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  entries = page.entries
  archive = page.archive
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function openWatchers(): Promise<void> {
  await page.click(page.$('watch-box-edit') ?? page.$('watch-box-set'))
  await page.settle()
}

function entry(extra: Record<string, unknown> = {}, listExtra: Record<string, unknown> = {}) {
  const list = Object.assign(page.server.addList({ name: 'Urlaub 2027' }), listExtra)
  const made = entries.add({ url: 'https://ferienhaus.example.com/', listId: list.id, title: 'Ferienhaus am See' })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null }, extra)
  return { list, made }
}

describe('MARK-4 the archive on the entry', () => {
  test('MARK-4 AC-1 AC-7: the newest version shows its screenshot, the versions end with the first one when saved', async () => {
    const { made } = entry()
    archive.add(made.id, { reason: 'first', created_at: '2026-12-10T10:00:00Z' })
    const newest = archive.add(made.id, { reason: 'manual', created_at: '2026-12-12T13:02:00Z' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-newest')?.textContent).toContain('Neueste Fassung')
    expect(page.$('archive-shot')?.getAttribute('src')).toBe(`/api/entries/${made.id}/versions/${newest.id}/shot`)
    const rows = page.$$('archive-version-text').map((row) => row.textContent)
    expect(rows).toEqual(['Jetzt archiviert', 'Erste Fassung beim Speichern'])
  })

  test('MARK-4 AC-8: "Jetzt archivieren" asks the server for a new version at once', async () => {
    const { made } = entry()
    archive.add(made.id)
    await page.open(`/entries/${made.id}`)
    await page.click(page.$('archive-now'))
    expect(calls('POST', `/api/entries/${made.id}/archive`)).toHaveLength(1)
    expect(page.$('archive-now')?.textContent).toBe('Kommt gleich')
  })

  test('MARK-4 AC-8: a reader sees the versions but no "Jetzt archivieren"', async () => {
    const { made } = entry({}, { level: 'read' })
    made.level = 'read'
    archive.add(made.id)
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-version')).not.toBeNull()
    expect(page.$('archive-now')).toBeNull()
  })

  test('MARK-4 AC-2: while the page opens in the browser the entry says so, and the dialog "Wächter" explains the browser', async () => {
    const { made } = entry({ running: true, running_browser: true, load_mode: 'browser' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-running')?.textContent).toBe('Seite wird im Browser geöffnet …')
    expect(page.$('archive-browser-hint')).toBeNull()
    await openWatchers()
    const dialog = page.$('watcher-dialog')!
    expect(dialog.querySelector('[data-testid="archive-browser-hint"]')?.textContent).toBe(
      'Diese Seite baut ihren Inhalt erst im Browser auf. nexmark öffnet sie deshalb in einem eigenen Browser; das braucht etwas länger.',
    )
  })

  test('MARK-4 AC-2: a page that loads simply has no browser hint in the dialog', async () => {
    const { made } = entry()
    await page.open(`/entries/${made.id}`)
    await openWatchers()
    expect(page.$('watcher-dialog')?.querySelector('[data-testid="archive-browser-hint"]')).toBeNull()
  })

  test('MARK-4 AC-3: "Immer im Browser laden" is a checkbox that the server keeps', async () => {
    const { made } = entry()
    await page.open(`/entries/${made.id}`)
    const box = page.$('archive-always-browser') as HTMLInputElement
    expect(box.type).toBe('checkbox')
    await page.click(box)
    expect(calls('PATCH', `/api/entries/${made.id}/archive`).at(-1)?.body).toEqual({ always_browser: true })
    expect((page.$('archive-always-browser') as HTMLInputElement).checked).toBe(true)
  })

  test('MARK-18 EC-11: with the page browser off, "Immer im Browser laden" at the entry says the operator switched it off', async () => {
    const { made } = entry({ always_browser: true, browser_off: true })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-browser-off')?.textContent).toBe('Der Betreiber hat den Seiten-Browser abgeschaltet. Die Seite wird deshalb einfach geladen.')
    made.always_browser = false
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-browser-off')).toBeNull()
  })

  test('MARK-4 AC-5 EC-6: in the dialog "Wächter" the entry inherits the list\'s choice; a lower one asks first, then deletes', async () => {
    const { made } = entry({}, { keep_default: '50' })
    for (let i = 0; i < 12; i++) archive.add(made.id, { reason: i === 0 ? 'first' : 'manual' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-keep')).toBeNull()
    await openWatchers()
    const select = page.$('watcher-dialog')!.querySelector('[data-testid="archive-keep"]') as HTMLSelectElement
    expect([...select.options].map((option) => option.textContent)).toEqual(['Wie die Liste (die letzten 50)', 'alle', 'die letzten 50', 'die letzten 10'])
    expect(select.value).toBe('')
    await choose(select, '10')
    expect(calls('PATCH', `/api/entries/${made.id}/archive`)).toHaveLength(0)
    await page.click(page.$('watcher-save'))
    const ask = page.$('archive-keep-confirm')
    expect(ask?.textContent).toContain('Damit fallen 2 ältere Fassungen weg')
    expect(ask?.textContent).toContain('Die erste Fassung bleibt.')
    const yes = [...(ask?.querySelectorAll('button') ?? [])].find((button) => button.textContent?.includes('Löschen und speichern'))
    await page.click(yes ?? null)
    expect(calls('PATCH', `/api/entries/${made.id}/archive`).at(-1)?.body).toEqual({ keep: '10', confirm: true })
    expect(page.$('archive-keep-confirm')).toBeNull()
    expect(archive.versions.get(made.id)).toHaveLength(10)
    expect(archive.versions.get(made.id)?.at(-1)?.reason).toBe('first')
  })

  test('MARK-4 AC-5: an entry with two watchers has one "Fassungen aufbewahren" in the dialog, not one per watcher', async () => {
    const { made } = entry()
    page.watchers.add(made.id, { kind: 'price', every: '6h', price_when: 'falls' })
    page.watchers.add(made.id, { kind: 'any', every: '1d' })
    await page.open(`/entries/${made.id}`)
    await openWatchers()
    const dialog = page.$('watcher-dialog')!
    expect(dialog.querySelectorAll('[data-testid="archive-keep"]')).toHaveLength(1)
    expect(dialog.textContent).toContain('Fassungen aufbewahren')
    await choose(dialog.querySelector('[data-testid="archive-keep"]'), 'all')
    await page.click(page.$('watcher-save'))
    expect(calls('PATCH', `/api/entries/${made.id}/archive`).at(-1)?.body).toEqual({ keep: 'all', confirm: false })
    expect(page.$('watcher-dialog')).toBeNull()
  })

  test('MARK-4 AC-5 AC-6: the dialog names the server\'s limit and that the first version stays', async () => {
    const { made } = entry()
    archive.keepServer = '20'
    await page.open(`/entries/${made.id}`)
    await openWatchers()
    expect(page.$('watcher-keep')?.textContent).toContain('Die erste Fassung bleibt immer. Der Server behält höchstens 20 Fassungen je Eintrag.')
  })

  test('MARK-4 AC-5: the list chooses for its entries under "Wächter" in "Liste bearbeiten"', async () => {
    const { list } = entry()
    await page.open(`/lists/${list.id}/edit/watchers`)
    const select = page.$('list-keep-select') as HTMLSelectElement
    expect(page.$('list-keep')?.textContent).toContain('Fassungen je Eintrag aufbewahren')
    await choose(select, '10')
    expect(calls('PUT', `/api/lists/${list.id}/keep`).at(-1)?.body).toEqual({ keep_default: '10', confirm: false })
  })

  test('MARK-4 EC-3: a cut screenshot says so at the version', async () => {
    const { made } = entry()
    archive.add(made.id, { shot_cut: true, shot_height: 16000 })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-shot-cut')?.textContent).toBe('Bildschirmfoto gekürzt: Die Seite ist länger als 16.000 Pixel.')
    expect(page.$('archive-version-text')?.textContent).toContain('gekürzt')
  })

  test('MARK-4 EC-5: a PDF is archived as the file and opens from the version', async () => {
    const { made } = entry()
    const version = archive.add(made.id, { kind: 'pdf', shot: false, file: true, file_type: 'application/pdf', file_bytes: 2048 })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-file')?.textContent).toContain('Hinter der Adresse liegt ein PDF; die Datei selbst ist archiviert.')
    expect(page.$('archive-file-open')?.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/${version.id}/file`)
  })

  test('MARK-4 EC-10: a page without the browser keeps its text and says why there is no screenshot', async () => {
    const { made } = entry()
    archive.add(made.id, { shot: false, shot_missing: 'browser_missing' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-no-shot')?.textContent).toBe('Ohne Bildschirmfoto: Der Seiten-Browser fehlt auf dem Server.')
  })

  test('MARK-4 EC-1 EC-10 EC-11: why a fetch made no version stands at the entry', async () => {
    const { made } = entry({ archive_state: 'failed', archive_error: 'browser_missing' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-failed')?.textContent).toBe('Keine Fassung: Diese Seite braucht den Seiten-Browser, und der fehlt auf dem Server.')
    made.archive_error = 'http_500'
    await page.close()
    page = await makePage()
    entries = page.entries
    const second = entry({ archive_state: 'failed', archive_error: 'redirects' })
    await page.open(`/entries/${second.made.id}`)
    expect(page.$('archive-failed')?.textContent).toBe('Keine Fassung: Die Seite leitet endlos weiter.')
  })

  test('MARK-4 EC-1: an error code of the page is named with its number', async () => {
    const { made } = entry({ archive_state: 'failed', archive_error: 'http_503' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-failed')?.textContent).toBe('Keine Fassung: Die Seite antwortet mit Fehler 503.')
  })

  test('MARK-4 EC-8: a full data folder shows "Speicher voll, keine neue Fassung", the versions stay', async () => {
    const { made } = entry({ archive_state: 'full' })
    archive.add(made.id)
    made.archive_state = 'full'
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-full')?.textContent).toBe('Speicher voll, keine neue Fassung')
    expect(page.$$('archive-version')).toHaveLength(1)
  })

  test('MARK-4 AC-12: a home-network address is a bookmark: no archive, no box, no watcher, the reason is said', async () => {
    const { made } = entry({ archive_state: 'local' })
    made.fetch_state = 'local'
    await page.open(`/entries/${made.id}`)
    expect(page.$('entry-local')?.textContent).toBe('Heimnetz, wird nicht abgerufen')
    expect(page.$('archive-versions')).toBeNull()
    expect(page.$('archive-side')).toBeNull()
    expect(page.$('watch-box')).toBeNull()
  })

  test('MARK-4 AC-1: a row shows the entry\'s own preview picture', async () => {
    const { list, made } = entry({ preview: '/api/entries/7/preview?v=1' })
    await page.open(`/lists/${list.id}`)
    const thumb = page.$('entry-thumb')
    expect(thumb?.tagName).toBe('IMG')
    expect(thumb?.getAttribute('src')).toBe('/api/entries/7/preview?v=1')
    void made
  })

  test('MARK-4 EC-12: a page title with HTML and script appears as text', async () => {
    const { made } = entry()
    made.title = '<script>alert(1)</script><b>Fett</b>'
    archive.add(made.id)
    await page.open(`/entries/${made.id}`)
    expect(page.$('entry-page-title')?.textContent).toBe('<script>alert(1)</script><b>Fett</b>')
    expect(page.box.querySelector('script, b')).toBeNull()
  })

  test('MARK-4 AC-1 (MARK-7 AC-14): the whole history opens with "Ganzen Verlauf zeigen"', async () => {
    const { made } = entry()
    for (let i = 0; i < 7; i++) archive.add(made.id, { reason: i === 0 ? 'first' : 'manual' })
    await page.open(`/entries/${made.id}`)
    expect(page.$$('archive-version')).toHaveLength(5)
    expect(page.$('archive-history')?.textContent).toBe('Ganzen Verlauf zeigen (7)')
    expect(page.$('archive-history')?.getAttribute('href')).toBe(`/entries/${made.id}/history`)
  })
})
