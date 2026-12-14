// @vitest-environment jsdom
/**
 * MARK-16 Export as the page shows it: three formats with their sentences (AC-1), which lists with numbers and the
 * shared ones on request (AC-1, AC-4), screenshots and copies only for the ZIP with their size (AC-6), "Export
 * erstellen" (EC-12), "Fertige Exporte" with "Abholbar bis", "Herunterladen", "abgelaufen" (AC-7, EC-7) and the link of
 * the mail (AC-8). The server's side is `backend/tests/test_mark16.py`.
 */
import { act } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { makePage, type Page } from './lists/harness'
import type { ExportJob, ExportView } from './transfer/api'
import './transfer/register'

let page: Page
let view: ExportView
let asked: Record<string, unknown>[]

function job(extra: Partial<ExportJob>): ExportJob {
  return {
    id: 1,
    format: 'zip',
    lists: 'own',
    shared: false,
    shots: false,
    copies: false,
    state: 'done',
    error: '',
    size: 38 * 1024 * 1024,
    entries: 12,
    created_at: '2026-12-12T13:41:00+00:00',
    finished_at: '2026-12-12T13:42:00+00:00',
    expires_at: '2026-12-19T13:42:00+00:00',
    ...extra,
  }
}

beforeEach(async () => {
  page = await makePage()
  asked = []
  view = {
    own: [
      { id: 1, name: '', inbox: true, count: 2, shots: 0, copies: 0 },
      { id: 2, name: 'Urlaub 2027', count: 10, shots: 1.1 * 1024 ** 3, copies: 2 * 1024 ** 3 },
      { id: 3, name: 'Rezepte', count: 4, shots: 0, copies: 0.9 * 1024 ** 3 },
    ],
    shared: [{ id: 9, name: 'Küche neu', owner: 'Anna', count: 3, shots: 0, copies: 0 }],
    exports: [],
  }
  page.server.extra.unshift((method, path, body) => {
    if (path === '/api/transfer/imports' && method === 'GET') return [200, { limits: { file_mb: 200, zip_mb: 20480 }, current: null }]
    if (path === '/api/transfer/exports' && method === 'GET') return [200, view]
    if (path === '/api/transfer/exports' && method === 'POST') {
      asked.push(body as Record<string, unknown>)
      const made = job({ id: 5, state: 'waiting', expires_at: null, finished_at: null, size: 0 })
      view = { ...view, exports: [made, ...view.exports] }
      return [200, made]
    }
    return null
  })
})

afterEach(() => page.close())

async function openExport(at = '/settings/import-export') {
  await page.open(at)
  if (!page.$('export-panel')) {
    await page.click([...page.$('transfer-tabs')!.querySelectorAll('button')].find((button) => button.textContent === 'Export')!)
  }
}

function text(testId: string): string {
  return page.$(testId)?.textContent ?? ''
}

describe('MARK-16 Export', () => {
  it('AC-1: three formats with what comes along, all own lists with their number or one alone', async () => {
    await openExport()
    for (const [format, words] of [
      ['html', 'Für jeden Browser und für Linkwarden. Listen werden zu Ordnern, ohne Wächter.'],
      ['zip', 'Lässt sich in nexmark wieder einspielen.'],
      ['csv', 'Eine Zeile je Eintrag mit Liste, Titel, Link, Tags und letztem Preis.'],
    ]) {
      expect(page.$(`export-format-${format}`)).not.toBeNull()
      expect(text('export-panel')).toContain(words)
    }
    expect((page.$('export-format-zip') as HTMLInputElement).checked).toBe(true)
    const options = [...(page.$('export-lists') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(options).toEqual(['Alle eigenen Listen (3)', 'Nur Eingang', 'Nur Urlaub 2027', 'Nur Rezepte'])
  })

  it('AC-4: lists shared with me only on request, off by default, named with their owner', async () => {
    await openExport()
    const box = page.$('export-shared') as HTMLInputElement
    expect(box.checked).toBe(false)
    expect(text('export-panel')).toContain('Küche neu (von Anna). Ab Werk aus; die Listen bleiben danach trotzdem bei ihren Eigentümern.')
    await page.click(box)
    await page.click(page.$('export-create'))
    expect(asked[0]).toMatchObject({ format: 'zip', lists: 'own', shared: true })
  })

  it('AC-4: without shared lists there is no such choice', async () => {
    view = { ...view, shared: [] }
    await openExport()
    expect(page.$('export-shared')).toBeNull()
  })

  it('AC-6: screenshots and copies with their size only for the ZIP, "nur beim ZIP" otherwise', async () => {
    await openExport()
    expect(text('export-panel')).toContain('Etwa 1,1 GB')
    expect(text('export-panel')).toContain('Etwa 2,9 GB')
    const select = page.$('export-lists') as HTMLSelectElement
    await act(async () => {
      select.value = '3'
      select.dispatchEvent(new Event('change', { bubbles: true }))
    })
    await page.settle()
    expect(text('export-panel')).toContain('Etwa 0 B')
    expect(text('export-panel')).toContain('Etwa 922 MB')
    await page.click(page.$('export-format-csv'))
    expect((page.$('export-shots') as HTMLInputElement).disabled).toBe(true)
    expect((page.$('export-copies') as HTMLInputElement).disabled).toBe(true)
    expect(text('export-panel')).toContain('Nur beim ZIP')
    await page.click(page.$('export-create'))
    expect(asked[0]).toMatchObject({ format: 'csv', lists: 3, shots: false, copies: false })
  })

  it('AC-6, EC-12: the ZIP with screenshots; a second click while the first is sent makes no second export', async () => {
    await openExport()
    await page.click(page.$('export-shots'))
    await page.click(page.$('export-copies'))
    const button = page.$('export-create') as HTMLElement
    await act(async () => {
      button.click()
      button.click()
    })
    await page.settle()
    expect(asked).toHaveLength(1)
    expect(asked[0]).toMatchObject({ format: 'zip', shots: true, copies: true })
    expect(typeof asked[0].key).toBe('string')
    expect(text('export-state-5')).toBe('Wird erstellt …')
  })

  it('AC-7, EC-7: finished exports with format, made, size, until when and download; an expired one without', async () => {
    view = {
      ...view,
      exports: [job({ id: 1 }), job({ id: 2, format: 'html', state: 'expired', size: 412 * 1024, expires_at: '2026-12-08T10:00:00+00:00' })],
    }
    await openExport()
    const done = text('export-row-1')
    expect(done).toContain('Alles (ZIP)')
    expect(done).toContain('38 MB')
    expect(text('export-state-1')).toBe('Abholbar bis 19.12.2026')
    expect(page.$('export-download-1')?.getAttribute('href')).toBe('/api/transfer/exports/1/file')
    expect(text('export-row-2')).toContain('Lesezeichen (HTML)')
    expect(text('export-state-2')).toBe('abgelaufen')
    expect(page.$('export-download-2')).toBeNull()
    expect(text('export-done')).toContain('Fertige Exporte liegen sieben Tage bereit, dann löscht nexmark sie.')
  })

  it('EC-6: an export that did not work says so and offers nothing', async () => {
    view = { ...view, exports: [job({ id: 4, state: 'failed', error: 'no_space', expires_at: null })] }
    await openExport()
    expect(text('export-state-4')).toBe('Hat nicht geklappt: kein Platz mehr auf dem Datenträger.')
    expect(page.$('export-download-4')).toBeNull()
  })

  it('AC-8: the link of the mail opens the export straight away', async () => {
    await page.open('/settings/import-export?tab=export')
    expect(page.$('export-panel')).not.toBeNull()
    expect(page.$('import-panel')).toBeNull()
  })
})
