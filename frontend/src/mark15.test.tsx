// @vitest-environment jsdom
/**
 * MARK-15 Import as the page shows it: the sources (AC-5, AC-10), the line of the file read, the mapping (AC-6), what
 * comes along (AC-7), the watchers (AC-8, AC-12), the sum with "Abbrechen" (AC-9), progress and result (AC-3, EC-4),
 * the reasons a file is refused (EC-1, EC-6, EC-11) and the limit of the upload (EC-14). The server's side is
 * `backend/tests/test_mark15.py`.
 */
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { makePage, type Page } from './lists/harness'
import type { ImportJob, Source } from './transfer/api'
import './transfer/register'

let page: Page
let job: ImportJob | null
let readAfterPoll: boolean
let started: unknown[]

function readJob(source: Source, extra: Partial<ImportJob> = {}): ImportJob {
  const reisen = page.server.lists.find((list) => list.name === 'Reisen')!
  return {
    id: 7,
    source,
    file_name: source === 'linkwarden_server' ? 'https://lw.example.net' : source === 'nexmark' ? 'nexmark.zip' : 'export.json',
    state: 'read',
    error: '',
    summary: {
      links: 412,
      known: 23,
      tags: 38,
      not_web: 2,
      invalid: 0,
      archive: 300,
      archive_bytes: 1.4 * 1024 ** 3,
      versions: 5,
      collections: [
        { key: 'Reisen', name: 'Reisen', count: 200, known: 20 },
        { key: 'Rezepte / Kuchen', name: 'Rezepte / Kuchen', count: 150, known: 3 },
        { key: '', name: '', count: 62, known: 0 },
      ],
      suggest: { Reisen: { list: reisen.id }, 'Rezepte / Kuchen': { new: 'Rezepte / Kuchen' }, '': { list: page.server.inbox.id } },
    },
    plan: null,
    total: 414,
    done: 0,
    result: null,
    created_at: '2026-12-12T10:00:00+00:00',
    finished_at: null,
    lists: page.server.lists.filter((list) => list.level === 'owner').map((list) => ({ id: list.id, name: list.name, inbox: list.inbox })),
    ...extra,
  }
}

function answerImports(limits = { file_mb: 200, zip_mb: 20480 }) {
  page.server.extra.unshift((method, path, body) => {
    if (path === '/api/transfer/imports' && method === 'GET') {
      if (job?.state === 'reading' && readAfterPoll) job = readJob(job.source)
      return [200, { limits, current: job }]
    }
    if (path === '/api/transfer/imports' && method === 'POST') {
      const source = page.server.query.get('source') as Source
      job = { ...readJob(source), file_name: page.server.query.get('name') ?? '', state: readAfterPoll ? 'reading' : 'read' }
      return [200, job]
    }
    if (path === '/api/transfer/imports/linkwarden') {
      job = { ...readJob('linkwarden_server'), state: 'read', file_name: (body as { url: string }).url }
      return [200, job]
    }
    if (path === '/api/transfer/imports/7/start') {
      started.push(body)
      job = { ...job!, state: 'running', done: 100 }
      return [200, job]
    }
    if (path === '/api/transfer/imports/7' && method === 'DELETE') {
      job = null
      return [204, null]
    }
    return null
  })
}

async function chooseFile(name: string, size = 1000) {
  const input = page.$('import-choose-file') as HTMLInputElement
  const file = new File(['x'], name)
  Object.defineProperty(file, 'size', { value: size })
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  await act(async () => input.dispatchEvent(new Event('change', { bubbles: true })))
  await page.settle()
}

function select(testId: string): HTMLSelectElement {
  return page.$(testId) as HTMLSelectElement
}

async function choose(testId: string, value: string) {
  const element = select(testId)
  await act(async () => {
    element.value = value
    element.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

function text(testId: string): string {
  return page.$(testId)?.textContent ?? ''
}

beforeEach(async () => {
  page = await makePage()
  page.server.addList({ name: 'Reisen' })
  job = null
  readAfterPoll = false
  started = []
  answerImports()
})

afterEach(() => page.close())

describe('MARK-15 Import', () => {
  it('AC-5: the card replaces "Kommt bald" and offers three sources with their sentences', async () => {
    await page.open('/settings/import-export')
    expect(page.$('settings-coming')).toBeNull()
    expect(text('transfer-card')).toContain('Import und Export')
    expect(text('import-panel')).toContain('1 · Quelle')
    for (const source of ['bookmarks', 'linkwarden', 'nexmark']) expect(page.$(`import-source-${source}`)).not.toBeNull()
    expect(text('import-panel')).toContain('Ordner werden zu Listen, Unterordner zu „Reisen / Italien“.')
    expect(text('import-panel')).toContain('Ein Export aus nexmark, mit Fassungen und Archiv.')
    await page.click(page.$('import-source-linkwarden'))
    expect(page.$('import-lw-mode')).not.toBeNull()
    expect(text('import-panel')).toContain('Direkt vom Linkwarden-Server')
  })

  it('AC-5, AC-6: after reading the line says what was read, every collection shows its links and its target', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-linkwarden'))
    await chooseFile('export.json')
    expect(page.server.calls.some((call) => call.method === 'POST' && call.path === '/api/transfer/imports')).toBe(true)
    expect(page.server.query.get('source')).toBe('linkwarden')
    expect(text('import-readbar')).toContain('export.json · 412 Links in 3 Sammlungen gelesen')
    expect(text('import-panel')).toContain('2 · Sammlungen zuordnen')
    const reisen = page.server.lists.find((list) => list.name === 'Reisen')!
    expect(select('import-target-Reisen').value).toBe(`list:${reisen.id}`)
    expect(select('import-target-Rezepte / Kuchen').value).toBe('new')
    expect(select('import-target-Rezepte / Kuchen').selectedOptions[0].textContent).toBe('Neue Liste „Rezepte / Kuchen“')
    expect(text('import-row-')).toContain('Ohne Sammlung')
    expect(select('import-target-').value).toBe(`list:${page.server.inbox.id}`)
    const options = [...select('import-target-Reisen').options].map((option) => option.textContent)
    expect(options).toContain('Eingang')
    expect(options).toContain('Nicht übernehmen')
  })

  it('AC-5, EC-4: the page shows that the file is being read and follows on its own', async () => {
    readAfterPoll = true
    await page.open('/settings/import-export')
    await chooseFile('bookmarks.html')
    expect(text('import-reading')).toContain('bookmarks.html wird gelesen')
    await act(async () => await new Promise((resolve) => setTimeout(resolve, 1700)))
    await page.settle()
    expect(page.$('import-readbar')).not.toBeNull()
  })

  it('AC-1, EC-3: browser bookmarks speak of folders', async () => {
    await page.open('/settings/import-export')
    await chooseFile('bookmarks.html')
    expect(page.server.query.get('source')).toBe('bookmarks')
    expect(text('import-readbar')).toContain('412 Links in 3 Ordnern gelesen')
    expect(text('import-panel')).toContain('2 · Ordner zuordnen')
    expect(text('import-row-')).toContain('Ohne Ordner')
    expect(page.$('import-opt-archive')).toBeNull()
  })

  it('AC-7: what comes along, with numbers; Linkwarden copies only from the server, with their size', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-linkwarden'))
    await chooseFile('export.json')
    expect(text('import-panel')).toContain('3 · Was mitkommt')
    expect(text('import-panel')).toContain('38 Tags, gleiche Namen werden zusammengelegt')
    expect(text('import-panel')).toContain('Notizen und Beschreibungen übernehmen')
    expect(text('import-panel')).toContain('23 Links gibt es schon in nexmark. Sie bleiben, wie sie sind.')
    const archive = (page.$('import-opt-archive') as HTMLInputElement)
    expect(archive.disabled).toBe(true)
    expect(text('import-panel')).toContain('Die Export-Datei enthält keine Archivkopien')
    await page.click(page.$('import-other-file'))
    await page.click(page.$('import-source-linkwarden'))
    await page.click([...page.$('import-lw-mode')!.querySelectorAll('button')].find((button) => button.textContent?.includes('Direkt'))!)
    await page.type(page.$('import-lw-url'), 'https://lw.example.net')
    await page.type(page.$('import-lw-key'), 'secret-key')
    await page.click(page.$('import-lw-read'))
    const call = page.server.calls.find((each) => each.path === '/api/transfer/imports/linkwarden')
    expect(call?.body).toEqual({ url: 'https://lw.example.net', key: 'secret-key' })
    const fromServer = (page.$('import-opt-archive') as HTMLInputElement)
    expect(fromServer.disabled).toBe(false)
    expect(fromServer.checked).toBe(true)
    expect(text('import-panel')).toContain('Rund 1,4 GB. Ohne sie legt nexmark beim ersten Prüfen eine eigene Kopie an.')
  })

  it('AC-8, AC-12: the watchers for the new entries; a nexmark ZIP adds "Wächter aus der Datei", chosen', async () => {
    await page.open('/settings/import-export')
    await chooseFile('bookmarks.html')
    expect([...select('import-watchers').options].map((option) => option.textContent)).toEqual([
      'Vorgabe der Zielliste',
      'Keine Wächter',
      'Jede Änderung, täglich',
    ])
    expect(text('import-panel')).toContain('Tote Seiten findet nexmark in jedem Fall.')
    await page.click(page.$('import-other-file'))
    await page.click(page.$('import-source-nexmark'))
    await chooseFile('nexmark.zip')
    expect(page.server.query.get('source')).toBe('nexmark')
    expect(text('import-readbar')).toContain('412 Einträge in 3 Listen gelesen')
    expect(text('import-panel')).toContain('2 · Listen zuordnen')
    expect(select('import-watchers').value).toBe('file')
    expect(select('import-watchers').selectedOptions[0].textContent).toBe('Wächter aus der Datei')
  })

  it('AC-9: the sum follows the choices; "Abbrechen" takes nothing over, "importieren" sends the plan', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-linkwarden'))
    await chooseFile('export.json')
    expect(text('import-sum')).toBe(
      '389 Links in 3 Listen, davon 1 neue Liste. Der Import läuft im Hintergrund weiter, wenn du die Seite verlässt.',
    )
    expect(text('import-start')).toBe('389 Links importieren')
    await choose('import-target-Rezepte / Kuchen', 'skip')
    expect(text('import-sum')).toContain('242 Links in 2 Listen, davon 0 neue Listen.')
    await page.click(page.$('import-opt-known'))
    expect(text('import-start')).toBe('262 Links importieren')
    await page.click(page.$('import-start'))
    expect(started).toHaveLength(1)
    expect(started[0]).toMatchObject({
      targets: { 'Rezepte / Kuchen': { skip: true } },
      tags: true,
      notes: true,
      skip_known: false,
      archive: false,
      watchers: 'list',
    })
    expect(text('import-progress')).toBe('100 von 414 Links bearbeitet')
    expect(text('import-running')).toContain('Der Import läuft im Hintergrund weiter, wenn du die Seite verlässt.')
  })

  it('AC-9: "Abbrechen" goes back to the sources and imports nothing', async () => {
    await page.open('/settings/import-export')
    await chooseFile('bookmarks.html')
    await page.click(page.$('import-cancel'))
    expect(page.server.calls.some((call) => call.method === 'DELETE' && call.path === '/api/transfer/imports/7')).toBe(true)
    expect(started).toHaveLength(0)
    expect(page.$('import-source-bookmarks')).not.toBeNull()
  })

  it('AC-3, AC-5: one link, one collection, one new list are said in the singular', async () => {
    const reisen = page.server.lists.find((list) => list.name === 'Reisen')!
    job = readJob('linkwarden', { file_name: 'eins.json' })
    job.summary!.links = 1
    job.summary!.known = 0
    job.summary!.collections = [{ key: 'Reisen', name: 'Reisen', count: 1, known: 0 }]
    job.summary!.suggest = { Reisen: { list: reisen.id } }
    await page.open('/settings/import-export')
    expect(text('import-readbar')).toContain('eins.json · 1 Link in 1 Sammlung gelesen')
    expect(text('import-sum')).toContain('1 Link in 1 Liste, davon 0 neue Listen.')
    job = {
      ...readJob('bookmarks'),
      state: 'done',
      result: { lists_new: 1, lists_used: 0, entries: 1, skipped: { known: 0, in_list: 0, not_web: 0, invalid: 0, not_chosen: 0 }, examples: { known: [], in_list: [], not_web: [], invalid: [], not_chosen: [] } },
    }
    await page.open('/settings/import-export')
    expect(text('import-result-line')).toBe('1 Eintrag in 1 Liste übernommen, davon 1 neue Liste.')
  })

  it('AC-3: the result counts lists and entries and names each reason something was skipped', async () => {
    job = {
      ...readJob('bookmarks'),
      state: 'done',
      result: {
        lists_new: 2,
        lists_used: 1,
        entries: 380,
        skipped: { known: 23, in_list: 1, not_web: 2, invalid: 0, not_chosen: 6 },
        examples: { known: [], in_list: [], not_web: [{ title: 'Skript', url: 'javascript:alert(1)' }, { title: '', url: '' }], invalid: [], not_chosen: [] },
      },
    }
    await page.open('/settings/import-export')
    expect(text('import-result-line')).toBe('380 Einträge in 3 Listen übernommen, davon 2 neue Listen.')
    expect(text('import-skipped-known')).toContain('23 übersprungen: schon in nexmark gespeichert')
    expect(text('import-skipped-not_web')).toContain('keine Webseite (javascript:, place:, file: oder leer)')
    expect(text('import-skipped-not_web')).toContain('Skript · ohne Adresse')
    expect(page.$('import-skipped-invalid')).toBeNull()
    await page.click(page.$('import-finish'))
    expect(page.$('import-source-bookmarks')).not.toBeNull()
  })

  it('EC-1, EC-6, EC-11, EC-12: a refused source says why', async () => {
    for (const [error, words] of [
      ['not_bookmarks', 'Das ist keine Lesezeichen-Datei.'],
      ['empty', 'In der Datei ist nichts zu übernehmen.'],
      ['lw_key', 'Linkwarden nimmt den Zugangsschlüssel nicht an.'],
      ['lw_home', 'Das kann der Betreiber unter Server › Prüfen und Aufbewahren erlauben.'],
      ['zip_newer', 'neueren Version von nexmark'],
    ]) {
      job = { ...readJob('bookmarks'), state: 'failed', error }
      await page.open('/settings/import-export')
      expect(text('import-error')).toContain(words)
      expect(page.$('import-source-bookmarks')).not.toBeNull()
      page.close()
      page = await makePage()
      page.server.addList({ name: 'Reisen' })
      answerImports()
    }
  })

  it('EC-14: a file larger than the server takes is refused with the limit before the upload', async () => {
    page.server.extra.shift()
    answerImports({ file_mb: 1, zip_mb: 20480 })
    await page.open('/settings/import-export')
    await chooseFile('huge.html', 2 * 1024 * 1024)
    expect(text('import-problem')).toBe('Die Datei ist zu groß. Der Server nimmt höchstens 1 MB an.')
    expect(page.server.calls.some((call) => call.method === 'POST' && call.path === '/api/transfer/imports')).toBe(false)
  })

  it('EC-14: the server refusing the size says so with its limit', async () => {
    page.server.failures.set('POST /api/transfer/imports', { status: 413, code: 'too_large', values: { max_mb: 200 } })
    await page.open('/settings/import-export')
    await chooseFile('bookmarks.html')
    expect(text('import-problem')).toBe('Die Datei ist zu groß. Der Server nimmt höchstens 200 MB an.')
  })
})
