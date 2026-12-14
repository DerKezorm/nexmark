// @vitest-environment jsdom
/**
 * MARK-24 Archiv als PDF und HTML as the page shows it: "PDF" and "HTML" with their sizes beside the screenshot of the
 * newest version and in the versions, opening in a new tab and "Herunterladen" (AC-3), the reasons of a missing copy
 * (EC-2, EC-3), nothing for a file or an old version (EC-4, EC-7), and the operator's two ticks (AC-5). The server's
 * side is `backend/tests/test_mark24.py`.
 */
import type { CheckKeepView, Values } from './checkKeep/api'
import './checkKeep/register'
import type { FakeArchive } from './archive/fakeArchive'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page
let archive: FakeArchive

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  archive = page.archive
})

afterEach(() => page.close())

function entry() {
  const list = page.server.addList({ name: 'Urlaub 2027' })
  const made = page.entries.add({ url: 'https://ferienhaus.example.com/', listId: list.id, title: 'Ferienhaus am See' })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 0, preview: null })
  return made
}

const text = (testId: string) => page.$(testId)?.textContent ?? ''

describe('MARK-24 PDF and HTML of a version', () => {
  test('MARK-24 AC-3: "PDF" and "HTML" with their sizes open in a new tab; "Herunterladen" saves them', async () => {
    const made = entry()
    const old = archive.add(made.id, { created_at: '2026-12-10T10:00:00Z', pdf_bytes: 900 * 1024, html_bytes: 0 })
    const newest = archive.add(made.id, { created_at: '2026-12-13T10:00:00Z', pdf_bytes: 1.2 * 1024 * 1024, html_bytes: 340 * 1024 })
    await page.open(`/entries/${made.id}`)
    const box = page.$('archive-copies')!
    expect(box.closest('[data-testid="archive-newest"]')).not.toBeNull()
    const pdf = page.$('archive-copy-pdf-open')!
    expect(pdf.textContent).toBe('PDF · 1,2 MB')
    expect(pdf.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/${newest.id}/pdf`)
    expect(pdf.getAttribute('target')).toBe('_blank')
    expect(pdf.getAttribute('rel')).toContain('noopener')
    expect(page.$('archive-copy-html-open')!.textContent).toBe('HTML · 340 KB')
    const download = page.$('archive-copy-html-download')!
    expect(download.textContent).toBe('Herunterladen')
    expect(download.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/${newest.id}/html?download=1`)
    expect(download.hasAttribute('download')).toBe(true)
    const rows = page.$$('archive-row-copies')
    expect(rows).toHaveLength(2)
    expect(rows[1].textContent).toBe('PDF · 900 KB')
    expect(rows[1].querySelector('a')!.getAttribute('href')).toBe(`/api/entries/${made.id}/versions/${old.id}/pdf`)
  })

  test('MARK-24 EC-2, EC-3: a missing copy says why: too large, could not be made', async () => {
    const made = entry()
    archive.add(made.id, { pdf_bytes: 0, pdf_missing: 'too_large', html_bytes: 0, html_missing: 'failed' })
    await page.open(`/entries/${made.id}`)
    expect(text('archive-copy-pdf-missing')).toBe('PDF zu groß')
    expect(text('archive-copy-html-missing')).toBe('HTML ließ sich nicht anlegen')
    expect(page.$('archive-copy-pdf-open')).toBeNull()
    expect(page.$('archive-shot')).not.toBeNull()
  })

  test('MARK-24 EC-4, EC-7, AC-6: a file, a version from before and one past the screenshot age offer nothing', async () => {
    const made = entry()
    archive.add(made.id, { created_at: '2026-01-01T10:00:00Z', pdf_bytes: 5000, html_bytes: 5000, shot_dropped: true, shot: false })
    archive.add(made.id, { created_at: '2026-06-01T10:00:00Z' })
    archive.add(made.id, { kind: 'pdf', file: true, file_type: 'application/pdf', file_bytes: 300, shot: false })
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-copies')).toBeNull()
    expect(page.$$('archive-row-copies')).toHaveLength(0)
    expect(page.$('archive-file-open')).not.toBeNull()
  })
})

describe('MARK-24 the operator\'s ticks', () => {
  const values: Values = {
    shortest_interval: '15m', dead_after: 3, page_browser: true, page_pdf: true, page_html: true, fetch_parallel: 2,
    site_gap: 30, home_network: false, keep_versions: 'all', keep_text: 'always', keep_shots: 'always', keep_dead: true,
  }

  test('MARK-24 AC-5: "PDF der Seite anlegen" and "Seite als einzelne HTML-Datei anlegen", on from the start', async () => {
    let view: CheckKeepView = {
      values: { ...values },
      metrics: { watchers: 0, accounts: 1, checks_today: 0, errors_today: 0, next_check: null, browser: 'running' },
      space: { used: 1, archives: 1, screenshots: 0, database: 0, free: 1e9, full: false },
      full_since: '',
    }
    const saves: Values[] = []
    page.server.role = 'operator'
    page.server.extra.push((method, path, body) => {
      if (path !== '/api/server/check-keep') return null
      if (method === 'GET') return [200, view]
      saves.push((body as { values: Values }).values)
      view = { ...view, values: { ...(body as { values: Values }).values } }
      return [200, view]
    })
    await page.open('/settings/check-keep')
    const pdf = page.$('check-keep-pdf') as HTMLInputElement
    const html = page.$('check-keep-html') as HTMLInputElement
    expect(pdf.type).toBe('checkbox')
    expect(pdf.checked && html.checked).toBe(true)
    expect(text('check-keep')).toContain('PDF der Seite anlegen')
    expect(text('check-keep')).toContain('Seite als einzelne HTML-Datei anlegen')
    expect(text('check-keep')).toContain('Zählt wie ein Bildschirmfoto und wird mit ihm gelöscht.')
    await page.click(pdf)
    await page.click(page.$('check-keep-save'))
    expect(saves).toEqual([{ ...values, page_pdf: false }])
  })
})
