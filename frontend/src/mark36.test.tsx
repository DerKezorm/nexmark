// @vitest-environment jsdom
/**
 * MARK-36 "Archiv verwalten" as the pages show it: "Archivkopien neu anlegen …" in the menu of a list one may edit
 * (AC-1, EC-1), the dialog with the count, "Unterlisten einschließen", the skipped ones, the room and the sentence on
 * keeping (AC-4, EC-11), the bar of one's job with progress, "Abbrechen", the result and "Fehlgeschlagene erneut
 * versuchen" (AC-6, AC-7, AC-12, EC-4, EC-9), the operator's cards "Archiv verwalten" and "Warteschlange" (AC-3, AC-9,
 * AC-10, EC-2) and the phone (AC-13). The server's side is `backend/tests/test_mark36.py`.
 */
import { act } from 'react'

import './checkKeep/register'
import './rearchive/register'
import type { Job, Plan, Queue } from './rearchive/api'
import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

const CHECK_KEEP = {
  values: {
    shortest_interval: '15m', dead_after: 3, page_browser: true, page_pdf: true, page_html: true, fetch_parallel: 2, site_gap: 30,
    home_network: false, keep_versions: 'all', keep_text: 'always', keep_shots: 'always', keep_dead: true,
  },
  metrics: { watchers: 1, accounts: 2, checks_today: 3, errors_today: 0, next_check: null, browser: 'running' },
  space: { used: 1, archives: 1, screenshots: 0, database: 0, free: 1024 ** 3, full: false },
  full_since: '',
}

let page: Page
let plan: Plan
let mine: Job[]
let jobs: Job[]
let queue: Queue

function job(partial: Partial<Job> = {}): Job {
  return {
    id: 7, scope: 'list', wide: false, sublists: false, total: 400, state: 'running', end_reason: '', made: 110, failed: 10,
    skipped: 0, done: 120, paused: false, closed: false, created_at: '2026-12-13T10:00:00+00:00', ended_at: null, mine: true,
    list: { id: 1, name: 'Rezepte' }, ...partial,
  }
}

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const text = (testId: string) => page.$(testId)?.textContent ?? ''

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  plan = { count: 37, skipped: { home_network: 2, no_address: 1 }, has_sublists: true, bytes: 12 * 1024 * 1024 }
  mine = []
  jobs = []
  queue = {
    running: { count: 1, rows: [{ entry_id: 11, host: 'example.com', kind: 'job', at: '2026-12-13T10:00:00+00:00', reason: '', title: 'Rezept Linsen', url: 'https://example.com/a', list_id: 1 }] },
    waiting: { count: 2, rows: [
      { entry_id: 12, host: 'other.example', kind: 'first', at: '2026-12-13T09:00:00+00:00', reason: '' },
      { entry_id: 13, host: 'example.com', kind: 'manual', at: '2026-12-13T09:30:00+00:00', reason: '', title: 'Eigenes', url: 'https://example.com/b', list_id: 1 },
    ] },
    failed: { count: 150, rows: Array.from({ length: 100 }, (_, n) => ({ entry_id: 100 + n, host: 'slow.example', kind: 'job' as const, at: null, reason: 'http_500', title: `Kaputt ${n}`, url: `https://slow.example/${n}`, list_id: 1 })) },
    checks: 3,
  }
  page.server.extra.unshift((method, path) => {
    if (path === '/api/server/check-keep') return [200, CHECK_KEEP]
    if (!path.startsWith('/api/rearchive')) return null
    if (path === '/api/rearchive/plan' || path === '/api/rearchive/all/plan') return [200, plan]
    if ((path === '/api/rearchive' || path === '/api/rearchive/all') && method === 'POST') {
      const made = job({ id: 8, done: 0, made: 0, failed: 0, total: plan.count, scope: path.endsWith('all') ? 'all' : 'list' })
      mine = [made]
      return [201, { job: made, plan }]
    }
    if (path === '/api/rearchive/mine') return [200, { jobs: mine }]
    if (path === '/api/rearchive/jobs') return [200, { jobs }]
    if (path === '/api/rearchive/queue') return [200, queue]
    if (path === '/api/rearchive/queue/retry') return [201, { job: null }]
    if (/^\/api\/rearchive\/queue\/\d+\/retry$/.test(path)) return [200, { ok: true }]
    const id = Number(path.split('/')[3])
    if (path.endsWith('/cancel')) {
      mine = mine.map((each) => (each.id === id ? { ...each, state: 'ended', end_reason: 'cancelled' } : each))
      jobs = jobs.filter((each) => each.id !== id)
      return [200, mine.find((each) => each.id === id) ?? job({ id })]
    }
    if (path.endsWith('/close')) {
      mine = mine.filter((each) => each.id !== id)
      return [200, { ok: true }]
    }
    if (path.endsWith('/retry')) {
      const again = job({ id: 9, scope: 'retry', total: 10, done: 0, made: 0, failed: 0 })
      mine = [...mine.filter((each) => each.id !== id), again]
      return [201, { job: again }]
    }
    return [404, { detail: { code: 'not_found' } }]
  })
})

afterEach(() => {
  vi.useRealTimers()
  page.close()
})

async function openMenu(listId: number): Promise<void> {
  await page.open(`/lists/${listId}`)
  await page.click(page.$('list-more'))
}

describe('MARK-36 the dialog', () => {
  it('AC-1 AC-4 EC-11: the menu of a list opens the dialog with the count, the sublists, the skipped ones, the room and keeping', async () => {
    const list = page.server.addList({ name: 'Rezepte' })
    await openMenu(list.id)
    await page.click(page.$('list-menu-rearchive'))
    expect(calls('POST', '/api/rearchive/plan').at(-1)!.body).toEqual({ list_id: list.id, sublists: false })
    expect(text('rearchive-question')).toBe('37 Einträge neu archivieren?')
    expect(text('rearchive-skipped')).toBe('Übersprungen: 1 ohne Adresse, 2 im Heimnetz')
    expect(text('rearchive-size')).toContain('Braucht etwa 12')
    expect(text('rearchive-keep')).toContain('auch wenn sich die Seite nicht geändert hat')
    expect(text('rearchive-keep')).toContain('Ältere Fassungen gehen nach der Aufbewahrung der Liste.')
    const box = page.$('rearchive-sublists')!.querySelector('input') ?? page.$('rearchive-sublists')!
    expect(box.getAttribute('type') === 'checkbox' || box.getAttribute('role') === 'checkbox').toBe(true)
    plan = { ...plan, count: 52 }
    await page.click(box)
    expect(calls('POST', '/api/rearchive/plan').at(-1)!.body).toEqual({ list_id: list.id, sublists: true })
    expect(text('rearchive-question')).toBe('52 Einträge neu archivieren?')
    await page.click(page.$('rearchive-start'))
    expect(calls('POST', '/api/rearchive').at(-1)!.body).toMatchObject({ list_id: list.id, sublists: true })
    expect(page.$('rearchive-dialog')).toBeNull()
    expect(text('rearchive-job-text')).toContain('Archivkopien werden neu angelegt: 0 von 52')
  })

  it('AC-4: without sublists the box is not there, and "Abbrechen" starts nothing', async () => {
    plan = { ...plan, has_sublists: false, skipped: {} }
    const list = page.server.addList({ name: 'Flach' })
    await openMenu(list.id)
    await page.click(page.$('list-menu-rearchive'))
    expect(page.$('rearchive-sublists')).toBeNull()
    expect(page.$('rearchive-skipped')).toBeNull()
    await page.click(page.$('rearchive-cancel'))
    expect(page.$('rearchive-dialog')).toBeNull()
    expect(calls('POST', '/api/rearchive')).toHaveLength(0)
  })

  it('EC-1: a list shared for reading has no "Archivkopien neu anlegen …"', async () => {
    const list = page.server.shareIn('Nur lesen', ANNA, 'read')
    await openMenu(list.id)
    expect(page.$('list-menu-rearchive')).toBeNull()
  })

  it('AC-1: a list shared for editing has it', async () => {
    const list = page.server.shareIn('Bearbeiten', ANNA, 'edit')
    await openMenu(list.id)
    expect(text('list-menu-rearchive')).toBe('Archivkopien neu anlegen …')
  })

  it('AC-4: nothing to do says so and keeps "Neu archivieren" locked', async () => {
    plan = { count: 0, skipped: { waiting: 3 }, has_sublists: false, bytes: 0 }
    const list = page.server.addList({ name: 'Leer' })
    await openMenu(list.id)
    await page.click(page.$('list-menu-rearchive'))
    expect(text('rearchive-question')).toBe('Hier ist nichts neu zu archivieren.')
    expect(text('rearchive-skipped')).toBe('Übersprungen: 3 warten schon')
    expect(page.$('rearchive-start')!.hasAttribute('disabled')).toBe(true)
  })
})

describe('MARK-36 the bar', () => {
  it('AC-7 AC-6: the bar shows the progress, reads again every 10 seconds, and "Abbrechen" ends the job', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    mine = [job()]
    await page.open('/all')
    expect(text('rearchive-job-text')).toContain('Archivkopien werden neu angelegt: 120 von 400')
    expect(page.$('rearchive-bar')!.querySelector('[role="progressbar"]')!.getAttribute('aria-valuenow')).toBe('120')
    const before = calls('GET', '/api/rearchive/mine').length
    mine = [job({ done: 130, made: 120 })]
    await act(async () => {
      vi.advanceTimersByTime(10_000) // the number itself (review B2), not the constant
    })
    await page.settle()
    expect(calls('GET', '/api/rearchive/mine').length).toBeGreaterThan(before)
    expect(text('rearchive-job-text')).toContain('130 von 400')
    await page.click(page.$('rearchive-job-cancel'))
    expect(calls('POST', '/api/rearchive/7/cancel')).toHaveLength(1)
    expect(text('rearchive-job-text')).toBe('Abgebrochen: 120 neu')
    await page.click(page.$('rearchive-job-close'))
    expect(page.$('rearchive-bar')).toBeNull()
  })

  it('AC-12 EC-9: the result names new and failed, "Fehlgeschlagene erneut versuchen" starts a job for them', async () => {
    mine = [job({ state: 'done', done: 400, made: 390, failed: 10 })]
    await page.open('/all')
    expect(text('rearchive-job-text')).toBe('Fertig: 390 neu, 10 fehlgeschlagen')
    await page.click(page.$('rearchive-job-retry'))
    expect(calls('POST', '/api/rearchive/7/retry')).toHaveLength(1)
    expect(text('rearchive-job-text')).toContain('0 von 10')
  })

  it('AC-12 (review B2): "Fehlgeschlagene erneut versuchen" only where something failed', async () => {
    mine = [job({ state: 'done', done: 400, made: 400, failed: 0 }), job({ id: 3, state: 'done', done: 400, made: 399, failed: 1 })]
    await page.open('/all')
    expect(page.$$('rearchive-job-text')).toHaveLength(2)
    expect(page.$$('rearchive-job-retry')).toHaveLength(1)
  })

  it('EC-4 EC-9: a full data folder says "Angehalten: Speicher voll", a restore names its end', async () => {
    mine = [job({ paused: true }), job({ id: 3, state: 'ended', end_reason: 'restored', made: 5 })]
    await page.open('/all')
    const lines = page.$$('rearchive-job-text').map((node) => node.textContent)
    expect(lines[0]).toBe('Angehalten: Speicher voll (120 von 400)')
    expect(lines[1]).toBe('Unterbrochen durch Wiederherstellen: 5 neu')
  })

  it('AC-13: on a phone the bar is one short line with "Abbrechen"', async () => {
    windowWidth(true)
    mine = [job()]
    await page.open('/all')
    const line = page.$('rearchive-job-text')!
    expect(line.className).toContain('truncate')
    expect(line.querySelector('.md\\:hidden')!.textContent).toBe('Neu archivieren: 120 von 400')
    expect(page.$('rearchive-job-cancel')).not.toBeNull()
  })
})

describe('MARK-36 the operator', () => {
  it('AC-3: the cards are under Prüfen und Aufbewahren, "Alle Einträge neu archivieren …" opens the dialog for all', async () => {
    page.server.role = 'operator'
    jobs = [job({ id: 4, scope: 'all', wide: true, list: null, starter: { id: 2, name: 'Ben' }, mine: false })]
    await page.open('/settings/check-keep')
    expect(page.$('rearchive-manage')).not.toBeNull()
    expect(page.$('rearchive-queue')).not.toBeNull()
    expect(text('rearchive-jobs-row')).toContain('Alle Einträge')
    expect(text('rearchive-jobs-row')).toContain('von Ben')
    expect(text('rearchive-jobs-row')).toContain('120 von 400')
    await page.click(page.$('rearchive-all'))
    expect(calls('POST', '/api/rearchive/all/plan')).toHaveLength(1)
    expect(document.body.textContent).toContain('Alle Einträge neu archivieren')
    await page.click(page.$('rearchive-start'))
    expect(calls('POST', '/api/rearchive/all')).toHaveLength(1)
    await page.click(page.$('rearchive-jobs-cancel'))
    expect(calls('POST', '/api/rearchive/4/cancel')).toHaveLength(1)
  })

  it('AC-9 EC-2: the queue in three parts with counts, others\' entries only by their website, "Mehr" and the checks', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    page.server.role = 'operator'
    await page.open('/settings/check-keep')
    expect(text('rearchive-queue-head-running')).toBe('Läuft (1)')
    expect(text('rearchive-queue-head-waiting')).toBe('Wartend (2)')
    expect(text('rearchive-queue-head-failed')).toBe('Fehlgeschlagen (150)')
    const waiting = page.$$('rearchive-queue-row-waiting')
    expect(waiting[0].textContent).toContain('Eintrag eines anderen Kontos')
    expect(waiting[0].textContent).toContain('other.example')
    expect(waiting[0].textContent).toContain('Erste Archivkopie')
    expect(waiting[1].textContent).toContain('Eigenes')
    expect(page.$$('rearchive-queue-row-failed')).toHaveLength(100)
    expect(page.$$('rearchive-queue-row-failed')[0].textContent).toContain('Die Seite antwortet mit Fehler 500.')
    expect(text('rearchive-queue-checks')).toBe('Daneben laufen gerade 3 Prüfungen für Wächter und Erreichbarkeit.')
    await page.click(page.$('rearchive-queue-more-failed'))
    expect(page.server.calls.filter((call) => call.path === '/api/rearchive/queue').length).toBeGreaterThan(1)
    const before = calls('GET', '/api/rearchive/queue').length
    await act(async () => {
      vi.advanceTimersByTime(5_000) // the number itself (review B2), not the constant
    })
    await page.settle()
    expect(calls('GET', '/api/rearchive/queue').length).toBeGreaterThan(before)
  })

  it('AC-10: "Erneut versuchen" at a row and "Alle erneut versuchen"', async () => {
    page.server.role = 'operator'
    await page.open('/settings/check-keep')
    await page.click(page.$$('rearchive-queue-retry')[0])
    expect(calls('POST', '/api/rearchive/queue/100/retry')).toHaveLength(1)
    await page.click(page.$('rearchive-queue-retry-all'))
    expect(calls('POST', '/api/rearchive/queue/retry')).toHaveLength(1)
  })

  it('AC-3: a member sees neither card', async () => {
    await page.open('/settings/check-keep')
    expect(page.$('rearchive-manage')).toBeNull()
    expect(page.$('rearchive-queue')).toBeNull()
  })
})
