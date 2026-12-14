// @vitest-environment jsdom
/**
 * MARK-8 Benachrichtigungen as the pages show it: Settings › Meldungen with the ways, tests, trouble, quiet hours,
 * moments and "Je Liste" (AC-1, AC-3, AC-4, AC-5, AC-6, AC-11, AC-13, AC-15, EC-1, EC-2, EC-4, EC-9, EC-10), a
 * list's dialog and tab with beats, ways and bundling, also for a reader (AC-2, AC-7, AC-8, AC-9, AC-10), the line in
 * the head of a list (AC-15), the line at an entry (AC-10) and the page of an unsubscribe link (AC-12). The server's
 * side is `backend/tests/test_mark8.py`.
 */
import { act } from 'react'

import { makePage, type Page } from './lists/harness'
import { ANNA } from './lists/fakeServer'
import type { Beats, EntryNotify, ListNotify, NotifySettings, StopInfo } from './notify/api'

let page: Page
let settings: NotifySettings
let lists: Record<number, ListNotify>
let entry: EntryNotify
let stopInfo: StopInfo
let stopOk: boolean
let saveAnswer: [number, unknown] | null
let probeAnswer: unknown

const DEFAULTS: Beats = { price: 'now', word: 'now', dead: 'now', any: 'daily' }

function listNotify(partial: Partial<ListNotify> = {}): ListNotify {
  return { beats: { ...DEFAULTS }, ways: null, bundle: true, account_ways: [], ready: { mail: false, ntfy: false, nexsift: false }, entries: [], others: [], defaults: DEFAULTS, ...partial }
}

beforeEach(async () => {
  page = await makePage()
  settings = {
    ways: {
      mail: { on: false, ready: false, server: false, address: '', probe: null },
      ntfy: { on: false, server: '', topic: '', probe: null },
      nexsift: { on: false, url: '', probe: null },
    },
    trouble: {},
    quiet: { on: true, from: '22:00', to: '07:00' },
    daily: '18:00',
    weekly: { day: 6, time: '18:00' },
    weekly_mail: true,
    daily_mail: true,
    zone: 'Europe/Berlin',
    defaults: DEFAULTS,
    lists: [],
  }
  lists = {}
  entry = { beat: null, quiet_through: false, mail_off: false, list_beats: { ...DEFAULTS } }
  stopInfo = { scope: 'entry', title: 'Ferienhaus am See', stopped: true }
  stopOk = true
  saveAnswer = null
  probeAnswer = { at: '2026-12-12T13:55:00Z', ok: true }
  page.server.extra.unshift((method, path, body, query) => {
    if (path === '/api/notify' && method === 'GET') return [200, settings]
    if (path === '/api/notify' && method === 'PUT') {
      if (saveAnswer) return saveAnswer
      const given = body as { ntfy?: { on: boolean; server: string; topic: string }; nexsift?: { on: boolean; url: string }; quiet?: NotifySettings['quiet']; daily?: string }
      settings = {
        ...settings,
        ways: {
          ...settings.ways,
          ntfy: { ...settings.ways.ntfy, ...given.ntfy },
          nexsift: { ...settings.ways.nexsift, ...given.nexsift },
        },
        quiet: given.quiet ?? settings.quiet,
        daily: given.daily ?? settings.daily,
      }
      return [200, settings]
    }
    if (path === '/api/notify/probe') return [200, probeAnswer]
    const list = path.match(/^\/api\/lists\/(\d+)\/notify$/)
    if (list) {
      const id = Number(list[1])
      if (method === 'PUT') {
        const given = body as Partial<ListNotify>
        lists[id] = { ...(lists[id] ?? listNotify()), ...given }
      }
      return [200, lists[id] ?? listNotify()]
    }
    if (/^\/api\/entries\/\d+\/notify$/.test(path)) {
      if (method === 'PUT') entry = { ...entry, ...(body as Partial<EntryNotify>) }
      return [200, entry]
    }
    if (path === '/api/notify/stop' || path === '/api/notify/stop/undo') {
      if (!stopOk || query.get('t') !== 'good') return [404, { detail: { code: 'not_found', message: '' } }]
      stopInfo = { ...stopInfo, stopped: path === '/api/notify/stop' }
      return [200, stopInfo]
    }
    return null
  })
})

afterEach(() => page.close())

const text = (testId: string) => (page.$(testId)?.textContent ?? '').replace(/\s/g, ' ')
const puts = (path: string) => page.server.calls.filter((call) => call.method === 'PUT' && call.path === path)
const box = (testId: string) => page.$(testId) as HTMLInputElement

async function choose(element: Element | null, value: string): Promise<void> {
  const select = element as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

describe('MARK-8 Settings › Meldungen', () => {
  test('MARK-8 AC-1 AC-3 EC-2 EC-4: in the app always, no way ticked, mail closed without a mail server, defaults and time zone', async () => {
    await page.open('/settings/notifications')
    expect(text('notify-lead')).toContain('„Letzte Änderungen“')
    expect(box('notify-mail').checked).toBe(false)
    expect(box('notify-mail').disabled).toBe(true)
    expect(text('notify-way-mail')).toContain('Server › Mail')
    expect(box('notify-ntfy').checked).toBe(false)
    expect(box('notify-nexsift').checked).toBe(false)
    expect(text('notify-defaults')).toBe('Ab Werk: Preis, Wort und Seite tot sofort, jede Änderung täglich.')
    expect(text('notify-zone')).toContain('Europe/Berlin')
    // AC-5: quiet hours on from 22 to 7; AC-6/AC-11: the moments.
    expect(box('notify-quiet').checked).toBe(true)
    expect(box('notify-quiet-from').value).toBe('22:00')
    expect(box('notify-quiet-to').value).toBe('07:00')
    expect((page.$('notify-weekly-day') as HTMLSelectElement).value).toBe('6')
    expect(page.$('notify-probe-mail')).toBeNull()
  })

  test('MARK-8 EC-2: with a mail server but no confirmed address the hint says so; ready mail names the address', async () => {
    settings.ways.mail = { on: false, ready: false, server: true, address: '', probe: null }
    await page.open('/settings/notifications')
    expect(text('notify-way-mail')).toContain('Profil')
    page.close()
    page = await makePage()
    page.server.extra.unshift((_method, path) => (path === '/api/notify' ? [200, { ...settings, ways: { ...settings.ways, mail: { on: false, ready: true, server: true, address: 'ben@example.com', probe: null } } }] : null))
    await page.open('/settings/notifications')
    expect(box('notify-mail').disabled).toBe(false)
    expect(text('notify-way-mail')).toContain('An ben@example.com')
  })

  test('MARK-8 EC-9: a topic with a space is refused at its field; nothing else changes', async () => {
    await page.open('/settings/notifications')
    await page.click(page.$('notify-ntfy'))
    await page.type(page.$('notify-ntfy-server'), 'https://ntfy.example.net')
    await page.type(page.$('notify-ntfy-topic'), 'mein thema')
    saveAnswer = [422, { detail: { code: 'invalid_input', message: '', fields: ['ntfy.topic'] } }]
    await page.click(page.$('notify-save'))
    expect(document.body.textContent).toContain('Das Thema braucht Buchstaben, Ziffern, - oder _, ohne Leerzeichen.')
    const sent = puts('/api/notify')[0].body as { ntfy: { on: boolean; server: string; topic: string } }
    expect(sent.ntfy).toEqual({ on: true, server: 'https://ntfy.example.net', topic: 'mein thema' })
    expect(page.$('notify-saved')).toBeNull()
  })

  test('MARK-8 AC-13 EC-10: saving twice at once saves once; then "Probe senden" says when it went out', async () => {
    await page.open('/settings/notifications')
    await page.click(page.$('notify-ntfy'))
    await page.type(page.$('notify-ntfy-server'), 'https://ntfy.example.net')
    await page.type(page.$('notify-ntfy-topic'), 'nexmark')
    // Before saving there is no test of the way being typed.
    expect(page.$('notify-probe-ntfy')).toBeNull()
    const save = page.$('notify-save')!
    await act(async () => {
      save.click()
      save.click()
    })
    await page.settle()
    expect(puts('/api/notify')).toHaveLength(1)
    expect(text('notify-saved')).toBe('Gespeichert.')
    await page.click(page.$('notify-probe-ntfy'))
    expect(page.server.calls.filter((call) => call.path === '/api/notify/probe')[0].body).toEqual({ way: 'ntfy' })
    expect(text('notify-probe-result')).toMatch(/^✓ Probe am .+ um .+ verschickt$/)
  })

  test('MARK-8 AC-13 D8: a failed test names the host and why', async () => {
    settings.ways.nexsift = { on: true, url: 'https://sift.example.net/api/v1/hook/abc', probe: null }
    probeAnswer = { at: '2026-12-12T13:55:00Z', ok: false, code: 'home', host: '192.168.1.5' }
    await page.open('/settings/notifications')
    await page.click(page.$('notify-probe-nexsift'))
    expect(page.$('notify-probe-result')!.dataset.ok).toBe('false')
    expect(text('notify-probe-result')).toContain('192.168.1.5 liegt im Heimnetz')
  })

  test('MARK-8 EC-1: a way that fails says since when and how many wait', async () => {
    settings.ways.ntfy = { on: true, server: 'https://ntfy.example.net', topic: 'nexmark', probe: null }
    settings.trouble = { ntfy: { code: 'unreachable', host: 'ntfy.example.net', since: new Date().toISOString(), waiting: 3 } }
    await page.open('/settings/notifications')
    expect(text('notify-trouble-ntfy')).toMatch(/^ntfy\.example\.net antwortet nicht \(seit .+, 3 Meldungen offen\)$/)
  })

  test('MARK-8 AC-15: "Je Liste" shows every list with its beats; "Ändern" opens its dialog', async () => {
    const own = page.server.addList({ name: 'Urlaub 2027' })
    settings.lists = [
      { id: own.id, name: 'Urlaub 2027', inbox: false, color: 'blue', owner: null, beats: { ...DEFAULTS }, own_ways: false, bundle: true },
      { id: 99, name: 'Geschenke', inbox: false, color: 'red', owner: { id: 2, name: 'Anna', avatar: null }, beats: { price: 'daily', word: 'off', dead: 'now', any: 'weekly' }, own_ways: false, bundle: true },
    ]
    await page.open('/settings/notifications')
    const names = page.$$('notify-list-name').map((each) => each.textContent)
    expect(names).toEqual(['Urlaub 2027', 'Geschenke (von Anna)'])
    expect(page.$$('notify-list-beats')[1].textContent).toBe('Preis: täglich · Wort: aus · tot: sofort · Jede Änderung: wöchentlich')
    await page.click(page.$$('notify-list-change')[1])
    expect(document.querySelector('[role="dialog"]')?.getAttribute('aria-label')).toBe('Meldungen für „Geschenke“')
  })
})

describe('MARK-8 a list', () => {
  test('MARK-8 AC-2 AC-8 AC-9 AC-10 EC-10: the dialog from "…": beats, ways for this list, bundling, own entries; saved once', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    lists[list.id] = listNotify({
      account_ways: ['mail', 'ntfy'],
      ready: { mail: true, ntfy: true, nexsift: false },
      entries: [{ id: 7, title: 'Ferienhaus am See', beat: 'off', quiet_through: false }],
    })
    await page.open(`/lists/${list.id}`)
    expect(text('list-head-notify')).toBe('Meldungen: sofort')
    await page.click(page.$('list-more'))
    await page.click(page.$('list-menu-notify'))
    expect(page.$('list-menu')).toBeNull()
    expect(text('list-notify-only')).toBe('Gilt nur für dich.')
    expect(text('list-notify-defaults')).toContain('Ab Werk')
    expect(text('list-notify-like-account')).toBe('Wie im Konto (Mail, ntfy)')
    expect(text('list-notify-entries')).toBe('1 Eintrag hat einen eigenen Takt: Ferienhaus am See (aus)')
    await choose(page.$('list-notify-beat-word'), 'daily')
    await page.click(page.$('list-notify-own'))
    expect(page.$('list-notify-way-nexsift')).toBeNull()
    await page.click(page.$('list-notify-way-mail'))
    await page.click(page.$('list-notify-bundle'))
    const save = page.$('list-notify-save')!
    await act(async () => {
      save.click()
      save.click()
    })
    await page.settle()
    const sent = puts(`/api/lists/${list.id}/notify`)
    expect(sent).toHaveLength(1)
    expect(sent[0].body).toEqual({ beats: { ...DEFAULTS, word: 'daily' }, ways: { mail: false, ntfy: true, nexsift: false }, bundle: false })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    // AC-15: the head reads again; price, word and dead no longer go alike.
    expect(text('list-head-notify')).toBe('Meldungen: gemischt')
  })

  test('MARK-8 AC-7: a reader sets their own; the others are named; the head says "Deine Meldungen"', async () => {
    const shared = page.server.shareIn('Geschenke', ANNA, 'read')
    lists[shared.id] = listNotify({ others: ['Anna'] })
    await page.open(`/lists/${shared.id}`)
    expect(text('list-head-notify')).toBe('Deine Meldungen: sofort')
    await page.click(page.$('list-more'))
    await page.click(page.$('list-menu-notify'))
    expect(text('list-notify-only')).toBe('Gilt nur für dich. Anna stellt die eigenen Meldungen selbst ein.')
    // EC-4: without any way the notices stay in the app; no ways to pick.
    expect(text('list-notify-no-way')).toContain('nur in der App')
    expect(page.$('list-notify-own')).toBeNull()
    await choose(page.$('list-notify-beat-any'), 'off')
    await page.click(page.$('list-notify-save'))
    expect(puts(`/api/lists/${shared.id}/notify`)[0].body).toMatchObject({ beats: { any: 'off' }, ways: null })
  })

  test('MARK-8 AC-2: the tab "Meine Meldungen" in "Liste bearbeiten" holds the same form', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    await page.open(`/lists/${list.id}/edit/notify`)
    expect(page.$('list-notify')).not.toBeNull()
    await choose(page.$('list-notify-beat-dead'), 'weekly')
    await page.click(page.$('list-notify-save'))
    expect(puts(`/api/lists/${list.id}/notify`)[0].body).toMatchObject({ beats: { dead: 'weekly' } })
    expect(page.$('list-notify')).not.toBeNull()
  })
})

describe('MARK-8 an entry', () => {
  test('MARK-8 AC-10 AC-12: "Meldungen sofort, wie die Liste ›"; an own beat, through quiet hours, no mails', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    const made = page.entries.add({ url: 'https://ferienhaus.example.com/', listId: list.id, title: 'Ferienhaus am See' })
    await page.open(`/entries/${made.id}`)
    expect(text('entry-notify-line')).toBe('Meldungen sofort, wie die Liste ›')
    await page.click(page.$('entry-notify-line'))
    expect(page.$('entry-notify-quiet')).toBeNull()
    await choose(page.$('entry-notify-beat'), 'now')
    await page.click(page.$('entry-notify-quiet'))
    await page.click(page.$('entry-notify-mail-off'))
    await page.click(page.$('entry-notify-save'))
    expect(puts(`/api/entries/${made.id}/notify`)[0].body).toEqual({ beat: 'now', quiet_through: true, mail_off: true })
    expect(text('entry-notify-line')).toBe('Meldungen sofort, eigener Takt ›')
  })
})

describe('MARK-8 unsubscribing', () => {
  test('MARK-8 AC-12: the link ends the mails as it opens, without signing in, and can be undone', async () => {
    await page.open('/notify/stop?t=good')
    const posted = page.server.calls.filter((call) => call.method === 'POST' && call.path === '/api/notify/stop')
    expect(posted).toHaveLength(1)
    expect(text('notify-stop-text')).toBe('Du bekommst keine Mails mehr zu „Ferienhaus am See“.')
    expect(document.body.textContent).toContain('ntfy und nexsift bleiben, wie sie sind.')
    await page.click(page.$('notify-stop-flip'))
    expect(text('notify-stop-text')).toBe('Wieder an: diese Mails kommen wieder.')
    expect(text('notify-stop-flip')).toBe('Doch abbestellen')
  })

  test('MARK-8 AC-12: a forged link changes nothing and says so', async () => {
    await page.open('/notify/stop?t=forged')
    expect(text('notify-stop-bad')).toContain('stimmt nicht')
    expect(page.$('notify-stop-text')).toBeNull()
  })
})
