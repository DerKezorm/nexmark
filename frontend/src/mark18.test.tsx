// @vitest-environment jsdom
/**
 * MARK-18 Server-Einstellungen as the page shows them: Server › "Prüfen und Aufbewahren" with its numbers (AC-5,
 * EC-6), the choices and factory values (AC-1, AC-2, AC-11, AC-14), the texts (AC-9, AC-10, AC-13), saving and
 * discarding (AC-13), the question before lower limits delete (EC-1), wrong values at their field (EC-5), the room
 * (AC-3), storage full (EC-7) and members kept out (AC-4). The server's side is `backend/tests/test_mark18.py`.
 */
import { act } from 'react'

import type { CheckKeepView, Values } from './checkKeep/api'
import './checkKeep/register'
import { makePage, windowWidth, type Page } from './lists/harness'

const FACTORY: Values = {
  shortest_interval: '15m',
  dead_after: 3,
  page_browser: true,
  page_pdf: true,
  page_html: true,
  fetch_parallel: 2,
  site_gap: 30,
  home_network: false,
  keep_versions: 'all',
  keep_text: 'always',
  keep_shots: 'always',
  keep_dead: true,
}

const GB = 1024 ** 3

let page: Page
let view: CheckKeepView
let saves: { values: Values; confirm: boolean }[]
/** What lower limits delete, as the server would say (EC-1); null: nothing. */
let cut: { versions: number; bytes: number } | null

function fresh(): CheckKeepView {
  return {
    values: { ...FACTORY },
    metrics: { watchers: 31, accounts: 3, checks_today: 184, errors_today: 2, next_check: '2026-12-12T14:05:00Z', browser: 'running' },
    space: { used: 4.2 * GB, archives: 2.9 * GB, screenshots: 1.1 * GB, database: 0.2 * GB, free: 35.8 * GB, full: false },
    full_since: '',
  }
}

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
  page.server.role = 'operator'
  view = fresh()
  saves = []
  cut = null
  page.server.extra.push((method, path, body) => {
    if (path !== '/api/server/check-keep') return null
    if (method === 'GET') return [200, view]
    const sent = body as { values: Values; confirm: boolean }
    saves.push(sent)
    if (sent.values.fetch_parallel === 9) return [422, { detail: { code: 'invalid_setting', field: 'fetch_parallel' } }]
    if (cut && !sent.confirm && sent.values.keep_versions !== view.values.keep_versions) {
      return [409, { detail: { code: 'keep_less', ...cut } }]
    }
    view = { ...view, values: { ...sent.values } }
    return [200, view]
  })
})

afterEach(() => page.close())

const $ = (testId: string) => page.$(testId)
const text = (testId: string) => $(testId)?.textContent ?? ''

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function blur(element: Element | null): Promise<void> {
  await act(async () => {
    element!.dispatchEvent(new FocusEvent('focusout', { bubbles: true }))
  })
  await page.settle()
}

const options = (testId: string) => [...($(testId) as HTMLSelectElement).options].map((option) => option.textContent)
const fieldOf = (testId: string) => $(testId) as HTMLInputElement
const errorOf = (testId: string) => document.getElementById(`${fieldOf(testId).id}-error`)?.textContent ?? ''

describe('MARK-18 the page "Prüfen und Aufbewahren"', () => {
  it('AC-5 EC-6: the numbers on top: watchers with accounts, checks with the next one, errors with the log, the browser', async () => {
    await page.open('/settings/check-keep')
    expect(text('check-keep-watchers')).toContain('31')
    expect(text('check-keep-watchers')).toContain('in 3 Konten')
    expect(text('check-keep-checks')).toContain('184')
    expect(text('check-keep-checks')).toMatch(/nächste um \d\d:05/)
    expect(text('check-keep-errors')).toContain('2')
    expect($('check-keep-log')?.getAttribute('href')).toBe('/settings/log')
    expect(text('check-keep-browser-state')).toContain('läuft')
    page.close()
    page = await makePage()
    page.server.role = 'operator'
    view = { ...fresh(), metrics: { ...fresh().metrics, browser: 'stopped', next_check: null } }
    page.server.extra.push((_method, path) => (path === '/api/server/check-keep' ? [200, view] : null))
    await page.open('/settings/check-keep')
    expect(text('check-keep-browser-state')).toContain('gestoppt')
    expect(text('check-keep-browser-state')).toContain('Die Fehler stehen im Protokoll.')
    expect(text('check-keep-checks')).toContain('keine geplant')
  })

  it('AC-1 AC-2 AC-11 AC-14 AC-8 AC-12 AC-10: the choices and the factory values, with their sentences', async () => {
    await page.open('/settings/check-keep')
    expect($('settings-coming')).toBeNull()
    expect(options('check-keep-shortest')).toEqual(['15 Minuten', '30 Minuten', '1 Stunde'])
    expect(($('check-keep-shortest') as HTMLSelectElement).value).toBe('15m')
    expect(text('check-keep')).toContain('Schneller kann niemand auf diesem Server prüfen lassen.')
    expect(options('check-keep-versions')).toEqual(['Alle', 'Die letzten 100', 'Die letzten 50', 'Die letzten 20'])
    expect(($('check-keep-versions') as HTMLSelectElement).value).toBe('all')
    expect(text('check-keep')).toContain('Die erste Fassung bleibt immer.')
    expect(options('check-keep-text')).toEqual(['Immer', '1 Jahr', '90 Tage', '30 Tage'])
    expect(options('check-keep-shots')).toEqual(['Immer', '1 Jahr', '90 Tage', '30 Tage'])
    expect(($('check-keep-text') as HTMLSelectElement).value).toBe('always')
    expect(($('check-keep-shots') as HTMLSelectElement).value).toBe('always')
    expect(($('check-keep-browser') as HTMLInputElement).checked).toBe(true)
    expect(($('check-keep-dead') as HTMLInputElement).checked).toBe(true)
    expect(($('check-keep-home') as HTMLInputElement).checked).toBe(false)
    expect(fieldOf('check-keep-dead_after').value).toBe('3')
    expect(fieldOf('check-keep-fetch_parallel').value).toBe('2')
    expect(fieldOf('check-keep-site_gap').value).toBe('30')
    // Only boxes to tick, never switches.
    expect(document.querySelectorAll('[data-testid="check-keep"] [role="switch"]')).toHaveLength(0)
  })

  it('AC-9 AC-10 AC-13 AC-8 AC-7: the words of "Höflich abrufen", the home network, the browser and the line below', async () => {
    await page.open('/settings/check-keep')
    const polite = text('check-keep-polite-text')
    expect(polite).toContain('hält den Abstand je Website ein')
    expect(polite).toContain('nach 3 Sperren nur noch täglich')
    expect(polite).toContain('robots.txt beachtet nexmark nicht: Jeder Wächter ist ein gewollter Einzelbesuch, wie im Browser.')
    expect(text('check-keep')).toContain('Eingeschaltet kann jedes Konto über nexmark Geräte im Heimnetz abrufen, etwa den Router.')
    expect(text('check-keep')).toContain('Braucht mehr Speicher')
    expect(text('check-keep')).toContain('Bei 404 und 410 sofort')
    expect(text('check-keep-no-limits')).toBe('Grenzen je Konto gibt es nicht. Alle Konten teilen sich diese Einstellungen.')
  })

  it('AC-13: "Speichern" stores the whole set for all accounts, "Verwerfen" brings back the stored values', async () => {
    await page.open('/settings/check-keep')
    expect(($('check-keep-save') as HTMLButtonElement).disabled).toBe(true)
    await choose($('check-keep-shortest'), '1h')
    await page.type($('check-keep-site_gap'), '60')
    await page.click($('check-keep-home'))
    await page.click($('check-keep-discard'))
    expect(($('check-keep-shortest') as HTMLSelectElement).value).toBe('15m')
    expect(fieldOf('check-keep-site_gap').value).toBe('30')
    expect(($('check-keep-home') as HTMLInputElement).checked).toBe(false)
    expect(saves).toEqual([])
    await choose($('check-keep-shortest'), '30m')
    await page.type($('check-keep-site_gap'), '45')
    await page.click($('check-keep-browser'))
    await page.click($('check-keep-save'))
    expect(saves).toEqual([{ values: { ...FACTORY, shortest_interval: '30m', site_gap: 45, page_browser: false }, confirm: false }])
    expect(text('check-keep-saved')).toBe('Gespeichert.')
    expect(($('check-keep-save') as HTMLButtonElement).disabled).toBe(true)
  })

  it('EC-5: 0 fetches, a negative or empty gap, 0 failures are refused at their field before anything is sent', async () => {
    await page.open('/settings/check-keep')
    await page.type($('check-keep-fetch_parallel'), '0')
    await blur($('check-keep-fetch_parallel'))
    expect(errorOf('check-keep-fetch_parallel')).toBe('Eine ganze Zahl von 1 bis 16.')
    await page.type($('check-keep-site_gap'), '-5')
    await page.type($('check-keep-dead_after'), '0')
    await page.click($('check-keep-save'))
    expect(saves).toEqual([])
    expect(errorOf('check-keep-site_gap')).toBe('Eine ganze Zahl von 1 bis 3600.')
    expect(errorOf('check-keep-dead_after')).toBe('Eine ganze Zahl von 1 bis 20.')
    await page.type($('check-keep-site_gap'), '')
    expect(errorOf('check-keep-site_gap')).toBe('Eine ganze Zahl von 1 bis 3600.')
    // What the server refuses shows at its field too.
    await page.type($('check-keep-site_gap'), '30')
    await page.type($('check-keep-dead_after'), '3')
    await page.type($('check-keep-fetch_parallel'), '9')
    await page.click($('check-keep-save'))
    expect(saves).toHaveLength(1)
    expect(errorOf('check-keep-fetch_parallel')).toBe('Eine ganze Zahl von 1 bis 16.')
  })

  it('EC-1: lower limits say how many versions and how much room go and save only after confirming', async () => {
    cut = { versions: 12, bytes: 3 * 1024 ** 2 }
    await page.open('/settings/check-keep')
    await choose($('check-keep-versions'), '20')
    await page.click($('check-keep-save'))
    expect(text('check-keep-confirm')).toContain('Damit löscht nexmark 12 Fassungen (3 MB). Die erste Fassung jedes Eintrags bleibt.')
    expect(view.values.keep_versions).toBe('all')
    await page.click(document.querySelector('[data-testid="check-keep-confirm"] [data-kind="secondary"]'))
    expect($('check-keep-confirm')).toBeNull()
    expect(view.values.keep_versions).toBe('all')
    await page.click($('check-keep-save'))
    await page.click(document.querySelector('[data-testid="check-keep-confirm"] [data-kind="danger"]'))
    expect(saves.at(-1)).toEqual({ values: { ...FACTORY, keep_versions: '20' }, confirm: true })
    expect(view.values.keep_versions).toBe('20')
    expect($('check-keep-confirm')).toBeNull()
  })

  it('AC-3: the room taken, the room free and the parts archives, screenshots, database', async () => {
    await page.open('/settings/check-keep')
    expect(text('check-keep-used')).toBe('4,2 GB belegt')
    expect(text('check-keep-free')).toBe('frei auf dem Datenträger: 35,8 GB')
    expect(text('check-keep-part-archives')).toBe('Archive 2,9 GB')
    expect(text('check-keep-part-screenshots')).toBe('Bildschirmfotos 1,1 GB')
    expect(text('check-keep-part-database')).toBe('Datenbank 205 MB')
  })

  it('EC-7: a full storage shows on the page; otherwise only the sentence what happens then', async () => {
    await page.open('/settings/check-keep')
    expect($('check-keep-full')).toBeNull()
    expect(text('check-keep')).toContain('Ist der Speicher voll, legt nexmark keine neuen Fassungen an, prüft aber weiter und meldet Änderungen. Du bekommst dann eine Mail.')
    page.close()
    page = await makePage()
    page.server.role = 'operator'
    view = { ...fresh(), space: { ...fresh().space, free: 100, full: true }, full_since: '2026-12-12T10:00:00+00:00' }
    page.server.extra.push((_method, path) => (path === '/api/server/check-keep' ? [200, view] : null))
    await page.open('/settings/check-keep')
    expect(text('check-keep-full')).toContain('Speicher voll, keine neuen Fassungen')
    expect(text('check-keep-full')).toContain('Ist wieder Platz, archiviert es von selbst weiter.')
  })

  it('AC-4: an account without the operator right has no area "Server" and the address leads away', async () => {
    page.close()
    page = await makePage()
    await page.open('/settings/check-keep')
    expect($('check-keep')).toBeNull()
    expect(page.where()).not.toBe('/settings/check-keep')
    expect(page.server.calls.some((call) => call.path === '/api/server/check-keep')).toBe(false)
  })
})
