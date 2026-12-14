// @vitest-environment jsdom
/**
 * MARK-23 more sources of the import: the three new sources with their sentences, the rows "Ungelesen" and
 * "Archiviert", "Was mitkommt" per source (notes only where there are some, the saved text, favorites), the plan sent,
 * the refusal of a foreign file and the ZIP's limit for Omnivore. The server's side is `backend/tests/test_mark23.py`.
 */
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { makePage, type Page } from './lists/harness'
import type { ImportJob, Source } from './transfer/api'
import './transfer/register'

let page: Page
let job: ImportJob | null
let started: unknown[]
let uploads: string[]

function readJob(source: Source, extra: Partial<ImportJob['summary']> = {}): ImportJob {
  return {
    id: 7,
    source,
    file_name: 'export',
    state: 'read',
    error: '',
    summary: {
      links: 30,
      known: 0,
      tags: 4,
      not_web: 0,
      invalid: 0,
      notes: 0,
      texts: 12,
      starred: 3,
      collections: [
        { key: 'unread', name: '', label: 'unread', count: 20, known: 0 },
        { key: 'archive', name: '', label: 'archive', count: 10, known: 0 },
      ],
      suggest: { unread: { list: page.server.inbox.id }, archive: { new: '' } },
      ...extra,
    },
    plan: null,
    total: 30,
    done: 0,
    result: null,
    created_at: '2026-12-13T10:00:00+00:00',
    finished_at: null,
    lists: page.server.lists.filter((list) => list.level === 'owner').map((list) => ({ id: list.id, name: list.name, inbox: list.inbox })),
  }
}

function answerImports() {
  page.server.extra.unshift((method, path, body) => {
    if (path === '/api/transfer/imports' && method === 'GET') return [200, { limits: { file_mb: 1, zip_mb: 20480 }, current: job }]
    if (path === '/api/transfer/imports' && method === 'POST') {
      const source = page.server.query.get('source') as Source
      uploads.push(source)
      job = readJob(source)
      return [200, job]
    }
    if (path === '/api/transfer/imports/7/start') {
      started.push(body)
      job = { ...job!, state: 'running', done: 1 }
      return [200, job]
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

const text = (testId: string) => page.$(testId)?.textContent ?? ''

beforeEach(async () => {
  page = await makePage()
  job = null
  started = []
  uploads = []
  answerImports()
})

afterEach(() => page.close())

describe('MARK-23 more sources', () => {
  it('MARK-23 AC-1: Pocket, Wallabag and Omnivore with a sentence on where the file comes from', async () => {
    await page.open('/settings/import-export')
    for (const source of ['pocket', 'wallabag', 'omnivore']) expect(page.$(`import-source-${source}`)).not.toBeNull()
    expect(text('import-panel')).toContain('Pocket (CSV)')
    expect(text('import-panel')).toContain('Die CSV-Datei aus Pockets Export')
    expect(text('import-panel')).toContain('In Wallabag unter „Exportieren“ › „JSON“.')
    expect(text('import-panel')).toContain('Das ZIP aus Omnivores Export')
    await page.click(page.$('import-source-pocket'))
    expect(page.$('import-choose-file')!.getAttribute('accept')).toBe('.csv,text/csv')
  })

  it('MARK-23 AC-2, AC-5: Pocket maps "Ungelesen" to the inbox and "Archiviert" to a new list, without notes or text', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-pocket'))
    await chooseFile('part_000000.csv')
    expect(uploads).toEqual(['pocket'])
    expect(text('import-row-unread')).toContain('Ungelesen')
    expect(text('import-row-archive')).toContain('Archiviert')
    expect((page.$('import-target-unread') as HTMLSelectElement).value).toBe(`list:${page.server.inbox.id}`)
    expect((page.$('import-target-archive') as HTMLSelectElement).selectedOptions[0].textContent).toContain('Archiviert')
    expect(text('import-panel')).toContain('Ungelesenes und Archiviertes zuordnen')
    expect(page.$('import-opt-notes')).toBeNull()
    expect(page.$('import-opt-text')).toBeNull()
    expect(page.$('import-opt-pins')).toBeNull()
    await page.click(page.$('import-start'))
    expect(started[0]).toMatchObject({ targets: { unread: { list: page.server.inbox.id }, archive: { new: 'Archiviert' } }, notes: false })
    expect(started[0]).not.toHaveProperty('text')
  })

  it('MARK-23 AC-3, AC-5: Wallabag offers the saved text and "Favoriten anheften", both on; off they go off', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-wallabag'))
    await chooseFile('wallabag.json')
    expect(text('import-panel')).toContain('Gespeicherten Text übernehmen')
    expect(text('import-panel')).toContain('12 Artikel haben einen. Dieser Text wird die erste Fassung des Eintrags')
    expect(text('import-panel')).toContain('3 markierte Artikel werden für dich angeheftet.')
    expect((page.$('import-opt-text') as HTMLInputElement).checked).toBe(true)
    expect((page.$('import-opt-pins') as HTMLInputElement).checked).toBe(true)
    await page.click(page.$('import-opt-pins'))
    await page.click(page.$('import-start'))
    expect(started[0]).toMatchObject({ text: true, pins: false })
  })

  it('MARK-23 AC-4, AC-5: Omnivore offers the saved text and notes (it has descriptions), no favorites', async () => {
    page.server.extra.unshift((method, path) => {
      if (path === '/api/transfer/imports' && method === 'POST') {
        uploads.push('omnivore')
        job = readJob('omnivore', { notes: 5 })
        return [200, job]
      }
      return null
    })
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-omnivore'))
    expect(text('import-panel')).toContain('20 GB')
    await chooseFile('omnivore.zip', 50 * 1024 * 1024)
    expect(uploads).toEqual(['omnivore'])
    expect(page.$('import-opt-notes')).not.toBeNull()
    expect(page.$('import-opt-text')).not.toBeNull()
    expect(page.$('import-opt-pins')).toBeNull()
    await page.click(page.$('import-opt-text'))
    await page.click(page.$('import-start'))
    expect(started[0]).toMatchObject({ text: false, notes: true })
    expect(started[0]).not.toHaveProperty('pins')
  })

  it('MARK-23 EC-1: a foreign file says "Das ist keine Datei aus <Quelle>."', async () => {
    for (const [error, words] of [
      ['not_pocket', 'Das ist keine Datei aus Pocket.'],
      ['not_wallabag', 'Das ist keine Datei aus Wallabag.'],
      ['not_omnivore', 'Das ist keine Datei aus Omnivore.'],
    ]) {
      job = { ...readJob('pocket'), state: 'failed', error }
      await page.open('/settings/import-export')
      expect(text('import-error')).toBe(words)
      page.close()
      page = await makePage()
      answerImports()
    }
  })

  it('MARK-23 EC-7: a CSV over the file limit is refused before the upload', async () => {
    await page.open('/settings/import-export')
    await page.click(page.$('import-source-pocket'))
    await chooseFile('big.csv', 2 * 1024 * 1024)
    expect(uploads).toEqual([])
    expect(text('import-panel')).toContain('1 MB')
  })
})
