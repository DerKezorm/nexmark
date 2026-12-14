// @vitest-environment jsdom
/**
 * MARK-27 Datei als Eintrag as the page shows it: the tab "Datei" in the dialog with several files one after another
 * (AC-1), refusals per file (EC-1, EC-2), a file dropped on the open list (AC-1), the row, tile and page of an entry
 * without an address (AC-8), "Datei als Fassung hinzufügen …", "Eigenes Bild …", "Bild der Seite nehmen" (AC-5, AC-6),
 * the watcher card without an address (AC-7), an uploaded version with "Herunterladen" (AC-3) and reading only (EC-4).
 * The server's side is `backend/tests/test_mark27.py`; the real browser `backend/tests/test_mark27_browser.py`.
 */
import { act } from 'react'

import { makePage, windowWidth, type Page } from './lists/harness'
import type { FakeEntry } from './entries/fakeEntries'
import { FILE_MOST } from './entries/api'
import { ANNA } from './lists/fakeServer'

let page: Page
let forms: { method: string; path: string; form: FormData }[]

function file(name: string, size = 2000, type = 'application/pdf'): File {
  const made = new File(['x'], name, { type })
  Object.defineProperty(made, 'size', { value: size })
  return made
}

function fileEntry(listId: number, partial: Partial<FakeEntry> = {}): FakeEntry {
  const made = page.entries.add({ url: 'https://placeholder.example/', listId, title: 'Rechnung Heizung' })
  Object.assign(made, {
    url: '',
    host: 'rechnung.pdf',
    watchers: [],
    archive_state: 'ok',
    archive_error: '',
    running: false,
    running_browser: false,
    load_mode: 'simple',
    always_browser: false,
    keep: null,
    versions: 1,
    preview: null,
    preview_own: false,
    file: { kind: 'pdf', name: 'rechnung.pdf', version: 70, open: `/api/entries/${made.id}/versions/70/file` },
    ...partial,
  })
  return made
}

/** The server's upload: each file its own entry; `refuse` answers a file's name with a code. */
function uploads(refuse: Record<string, [number, string, Record<string, unknown>?]> = {}) {
  page.server.extra.unshift((method, path) => {
    if (method !== 'POST' || path !== '/api/entries/upload') return null
    const sent = forms.at(-1)!.form
    const chosen = sent.get('file') as File
    const refused = refuse[chosen.name]
    if (refused) return [refused[0], { detail: { code: refused[1], ...(refused[2] ?? {}) } }]
    const made = fileEntry(Number(sent.get('list_id')), { host: chosen.name, title: chosen.name })
    return [201, page.entries.shown(made)]
  })
}

async function pick(input: HTMLElement | null, chosen: File[]): Promise<void> {
  Object.defineProperty(input, 'files', { value: chosen, configurable: true })
  await act(async () => {
    input!.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function drop(target: HTMLElement | null, chosen: File[]): Promise<void> {
  for (const type of ['dragover', 'drop']) {
    const event = new Event(type, { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'dataTransfer', { value: { types: ['Files'], files: chosen } })
    await act(async () => {
      target!.dispatchEvent(event)
    })
  }
  await page.settle()
}

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  forms = []
  const answer = globalThis.fetch
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.body instanceof FormData) forms.push({ method: init.method ?? 'GET', path: new URL(String(input), 'http://localhost').pathname, form: init.body })
      return answer(input, init)
    }),
  )
})

afterEach(() => page.close())

describe('MARK-27 a file as an entry', () => {
  test('MARK-27 AC-1: the tab "Datei" saves several files one after another into the chosen list with note and tags', async () => {
    const list = page.server.addList({ name: 'Haus' })
    uploads()
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await page.click(page.$('save-tab-file'))
    expect(page.$('save-tab-file')!.getAttribute('aria-selected')).toBe('true')
    expect(page.$('save-url')).toBeNull()
    expect(page.$('save-watchers')).toBeNull()
    expect((page.$('save-go') as HTMLButtonElement).disabled).toBe(true)
    await pick(page.$('save-file-input'), [file('rechnung.pdf'), file('foto.png', 3000, 'image/png')])
    expect(page.$$('save-file').map((row) => row.textContent)).toEqual([expect.stringContaining('rechnung.pdf'), expect.stringContaining('foto.png')])
    expect((page.$('save-title') as HTMLInputElement).disabled).toBe(true)
    expect(page.$('save-go')!.textContent).toBe('2 Dateien speichern')
    await page.type(page.$('save-note'), 'Für die Steuer')
    await page.click(page.$('save-go'))
    expect(forms.map((sent) => [sent.method, sent.path, (sent.form.get('file') as File).name])).toEqual([
      ['POST', '/api/entries/upload', 'rechnung.pdf'],
      ['POST', '/api/entries/upload', 'foto.png'],
    ])
    expect(forms.map((sent) => [sent.form.get('list_id'), sent.form.get('note'), sent.form.get('tags'), sent.form.get('title')])).toEqual([
      [String(list.id), 'Für die Steuer', '[]', ''],
      [String(list.id), 'Für die Steuer', '[]', ''],
    ])
    expect(forms[0].form.get('key')).not.toBe(forms[1].form.get('key'))
    expect(page.$$('save-file-problem').map((line) => line.textContent)).toEqual([])
    expect(page.$('save-dialog')).toBeNull()
  })

  test('MARK-27 AC-2: one file takes the typed title; without one the server names it', async () => {
    const list = page.server.addList({ name: 'Haus' })
    uploads()
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await page.click(page.$('save-tab-file'))
    await pick(page.$('save-file-input'), [file('scan_0042.pdf')])
    expect(page.$('save-title')!.getAttribute('placeholder')).toBe('scan_0042')
    await page.type(page.$('save-title'), 'Mietvertrag')
    expect(page.$('save-go')!.textContent).toBe('Datei speichern')
    await page.click(page.$('save-go'))
    expect(forms[0].form.get('title')).toBe('Mietvertrag')
  })

  test('MARK-27 EC-1, EC-2, EC-3: a refused file stays with its reason, a too large one is not sent, the rest is saved', async () => {
    const list = page.server.addList({ name: 'Haus' })
    uploads({ 'programm.pdf': [415, 'file_kind'], 'voll.pdf': [507, 'no_room'] })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('save-link'))
    await page.click(page.$('save-tab-file'))
    await pick(page.$('save-file-input'), [file('gut.pdf'), file('programm.pdf'), file('riesig.pdf', FILE_MOST + 1), file('voll.pdf')])
    await page.click(page.$('save-go'))
    expect(forms.map((sent) => (sent.form.get('file') as File).name)).toEqual(['gut.pdf', 'programm.pdf', 'voll.pdf'])
    const left = page.$$('save-file')
    expect(left.map((row) => row.querySelector('span')!.textContent)).toEqual(['programm.pdf', 'riesig.pdf', 'voll.pdf'])
    expect(page.$$('save-file-problem').map((line) => line.textContent)).toEqual([
      'Diese Dateiart nimmt nexmark nicht an. Erlaubt sind PDF, PNG, JPEG, WebP, GIF und HTML.',
      'Die Datei ist zu groß (höchstens 25 MB).',
      'Kein Platz mehr auf dem Server.',
    ])
    expect(page.entries.entries.map((entry) => entry.host)).toEqual(['gut.pdf'])
    await page.click(page.$$('save-file-remove')[1])
    expect(page.$$('save-file')).toHaveLength(2)
  })

  test('MARK-27 AC-1: a file dropped on the open list opens the dialog on "Datei" with it; with "Lesen" nothing happens', async () => {
    const list = page.server.addList({ name: 'Haus' })
    await page.open(`/lists/${list.id}`)
    await drop(page.$('list-drop'), [file('rechnung.pdf')])
    expect(page.$('save-tab-file')!.getAttribute('aria-selected')).toBe('true')
    expect(page.$$('save-file').map((row) => row.querySelector('span')!.textContent)).toEqual(['rechnung.pdf'])
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(list.id))
    await page.click(page.$('save-cancel'))
    const theirs = page.server.shareIn('Familie', ANNA, 'read')
    await page.open(`/lists/${theirs.id}`)
    await drop(page.$('list-drop'), [file('rechnung.pdf')])
    expect(page.$('save-dialog')).toBeNull()
  })

  test('MARK-27 AC-8: row, tile and page of an entry without an address show the kind and name and open the file', async () => {
    const list = page.server.addList({ name: 'Haus' })
    const made = fileEntry(list.id)
    await page.open(`/lists/${list.id}`)
    const row = page.$('entry-row')!
    expect(row.querySelector('[data-testid="entry-title"]')!.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/70/file`)
    expect(row.querySelector('[data-testid="entry-meta"]')!.textContent).toContain('rechnung.pdf')
    expect(row.querySelector('[data-testid="entry-meta"] [data-testid="entry-file-kind"]')!.getAttribute('data-kind')).toBe('pdf')
    expect(row.querySelector('[data-testid="entry-thumb"] [data-testid="entry-file-kind"]')).not.toBeNull()
    await page.open(`/entries/${made.id}`)
    expect(page.$('entry-url')).toBeNull()
    expect(page.$('entry-file')!.textContent).toContain('rechnung.pdf')
    expect(page.$('entry-file')!.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/70/file`)
    expect(page.$('entry-open')!.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/70/file`)
    expect(page.$('watch-box')).toBeNull()
    expect(page.$('watch-box-file')!.textContent).toContain('Ohne Adresse gibt es nichts zu beobachten.')
    // AC-7: nothing to fetch, so no "Jetzt archivieren".
    expect(page.$('archive-versions')).not.toBeNull()
    expect(page.$('archive-now')).toBeNull()
  })

  test('MARK-27 AC-5, AC-6: the menu adds a file as a version, an own picture and the page picture back', async () => {
    const list = page.server.addList({ name: 'Haus' })
    const made = page.entries.add({ url: 'https://zeitung.example/artikel', listId: list.id, title: 'Artikel' })
    Object.assign(made, { archive_state: 'ok', versions: 1, preview: null, preview_own: false, file: null })
    page.server.extra.unshift((method, path) => {
      if (path === `/api/entries/${made.id}/versions/upload` && method === 'POST') return [200, page.entries.shown(made)]
      if (path === `/api/entries/${made.id}/preview` && method === 'PUT') {
        Object.assign(made, { preview_own: true, preview: '/p.jpg' })
        return [200, page.entries.shown(made)]
      }
      if (path === `/api/entries/${made.id}/preview` && method === 'DELETE') {
        Object.assign(made, { preview_own: false })
        return [200, page.entries.shown(made)]
      }
      return null
    })
    await page.open(`/entries/${made.id}`)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-add-file')!.textContent).toBe('Datei als Fassung hinzufügen …')
    expect(page.$('entry-menu-own-picture')!.textContent).toBe('Eigenes Bild …')
    expect(page.$('entry-menu-page-picture')).toBeNull()
    await page.click(page.$('entry-menu-add-file'))
    await pick(page.$('entry-version-input'), [file('artikel.html', 4000, 'text/html')])
    expect(forms.map((sent) => [sent.method, sent.path])).toEqual([['POST', `/api/entries/${made.id}/versions/upload`]])
    await pick(page.$('entry-picture-input'), [file('eigen.png', 1000, 'image/png')])
    expect(forms.at(-1)!.method).toBe('PUT')
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-page-picture')!.textContent).toBe('Bild der Seite nehmen')
    await page.click(page.$('entry-menu-page-picture'))
    expect(page.server.calls.filter((call) => call.method === 'DELETE' && call.path === `/api/entries/${made.id}/preview`)).toHaveLength(1)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-page-picture')).toBeNull()
  })

  test('MARK-27 EC-2: an own picture over 5 MB is not sent and says why', async () => {
    const list = page.server.addList({ name: 'Haus' })
    const made = fileEntry(list.id)
    await page.open(`/entries/${made.id}`)
    await pick(page.$('entry-picture-input'), [file('riesig.png', 5 * 1024 * 1024 + 1, 'image/png')])
    expect(forms).toEqual([])
    expect(page.$('entry-problem')!.textContent).toBe('Die Datei ist zu groß (höchstens 5 MB).')
  })

  test('MARK-27 EC-4: with "Lesen" the file actions are not offered', async () => {
    const theirs = page.server.shareIn('Familie', ANNA, 'read')
    const made = fileEntry(theirs.id)
    await page.open(`/entries/${made.id}`)
    await page.click(page.$('entry-more'))
    expect(page.$('entry-menu-add-file')).toBeNull()
    expect(page.$('entry-menu-own-picture')).toBeNull()
  })

  test('MARK-27 AC-3: an uploaded version says so and has "Herunterladen"', async () => {
    const list = page.server.addList({ name: 'Haus' })
    const made = fileEntry(list.id)
    const version = page.archive.add(made.id, { reason: 'upload', kind: 'pdf', file: true, file_type: 'application/pdf', file_bytes: 2000, shot: false, upload_name: 'rechnung.pdf' })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-file')!.textContent).toContain('Hochgeladen: rechnung.pdf')
    expect(page.$('archive-file-download')!.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/${version.id}/file?download=1`)
  })
})
