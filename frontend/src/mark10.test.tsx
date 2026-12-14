// @vitest-environment jsdom
/**
 * MARK-10 Teilen mit Konten as the pages show it: "Teilen" in the head of an own list and the module's dialog with
 * nexmark's tick "Neuen Personen eine Mail schicken" and the line "seit … · hat N Einträge hinzugefügt" (AC-1, AC-6),
 * the head for the person it is shared with (AC-9), "Liste verlassen" (AC-7), the notice after an open list went away
 * (EC-4), who added an entry (AC-4, EC-1), a name with HTML (EC-10), the switch for the mail in the notifications
 * (AC-6) and the question of the handover when an account is deleted (EC-2). The server's side is
 * `backend/tests/test_mark10.py`.
 */
import { act } from 'react'

import { makePage, type Page } from './lists/harness'
import { ANNA } from './lists/fakeServer'

let page: Page
const CLARA = { id: 7, name: 'Clara', picture: null, letter: 'D', hue: 20, color: null }
const BEN = { id: 8, name: 'Ben', picture: null, letter: 'B', hue: 200, color: null }
const ME = { id: 1, name: 'Tester', picture: null, letter: 'T', hue: 100, color: null }
let shares: { person: typeof CLARA; level: 'read' | 'edit'; since: string; options: Record<string, boolean> }[]

function sharing(listId: number, name: string) {
  return {
    thing: { kind: 'list', id: listId, name },
    levels: ['read', 'edit'],
    default_level: 'read',
    options: [],
    owner: ME,
    people: shares,
    me: { id: 1, level: 'owner', operator: true, may_leave: false, leave_refused: 'share_owner' },
    guest: { offered: true, allowed: true, password: true, options: [{ key: 'show_notes', words: { de: 'Notizen zeigen', en: 'Show notes' }, default: false }], link: null },
  }
}

beforeEach(async () => {
  page = await makePage()
  shares = [{ person: CLARA, level: 'edit', since: '2026-12-01T10:00:00Z', options: {} }]
  page.server.extra.unshift((method, path, body) => {
    if (path === '/api/sharing/people') return [200, { people: [CLARA, BEN] }]
    const view = path.match(/^\/api\/sharing\/list\/(\d+)$/)
    if (view) {
      const list = page.server.lists.find((each) => each.id === Number(view[1]))!
      return [200, sharing(list.id, list.name)]
    }
    const person = path.match(/^\/api\/sharing\/list\/(\d+)\/people\/(\d+)$/)
    if (person && method === 'PUT') {
      const id = Number(person[2])
      const level = (body as { level: 'read' | 'edit' }).level
      if (!shares.some((share) => share.person.id === id)) shares.push({ person: id === BEN.id ? BEN : CLARA, level, since: '2026-12-12T10:00:00Z', options: {} })
      const list = page.server.lists.find((each) => each.id === Number(person[1]))!
      return [200, sharing(list.id, list.name)]
    }
    if (person && method === 'DELETE') return [204, null]
    const extra = path.match(/^\/api\/lists\/(\d+)\/sharing-extra$/)
    if (extra) return [200, { people: shares.map((share, index) => ({ id: share.person.id, since: share.since, added: index === 0 ? 3 : 1 })) }]
    return null
  })
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)

describe('MARK-10 the dialog "Teilen"', () => {
  it('MARK-10 AC-1, AC-6: "Teilen" opens the module\'s dialog with the tick on and the line under each person', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', shared_with: [{ id: 7, name: 'Clara', avatar: null, level: 'edit' }] })
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-head-share')!.textContent).toBe('Clara: Bearbeiten')
    await page.click(page.$('list-share'))
    expect(page.$('share-dialog')).not.toBeNull()
    expect(page.$('share-dialog')!.textContent).toContain('„Urlaub 2027“ teilen')
    expect(page.$('share-dialog')!.textContent).not.toContain('@')
    const tick = page.$('share-mail-new') as HTMLInputElement
    expect(tick.checked).toBe(true)
    expect(page.$('share-mail-new-host')!.nextElementSibling!.getAttribute('data-testid')).toBe('share-invite')
    expect(page.$$('share-row-since').map((node) => node.textContent)).toEqual(['seit 1.12. · hat 3 Einträge hinzugefügt'])
    expect(page.$('share-hint')!.textContent).toBe('„Lesen“ darf außerdem bewerten und kommentieren.')
    expect(page.$('share-guest-text')!.textContent).toContain('Gäste sehen deinen Namen, Titel, Link, Vorschaubild')
  })

  it('MARK-10 AC-6: tapping a person shares at once; with the tick off the share carries no mail', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-share'))
    await page.click(page.$('share-mail-new'))
    const ben = page.$$('share-person').find((node) => node.getAttribute('aria-label') === 'Ben hinzufügen')!
    await page.click(ben)
    const put = calls('PUT', `/api/sharing/list/${list.id}/people/${BEN.id}`)
    expect(put).toHaveLength(1)
    expect(put[0].body).toEqual({ level: 'read' })
    expect(put[0].headers['x-nexmark-share-mail']).toBe('off')
    expect(page.$$('share-row-since').map((node) => node.textContent)).toEqual(['seit 1.12. · hat 3 Einträge hinzugefügt', 'seit 12.12. · hat 1 Eintrag hinzugefügt'])
  })

  it('MARK-10 AC-6: with the tick on the share goes without the header', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-share'))
    await page.click(page.$$('share-person').find((node) => node.getAttribute('aria-label') === 'Ben hinzufügen')!)
    expect(calls('PUT', `/api/sharing/list/${list.id}/people/${BEN.id}`)[0].headers['x-nexmark-share-mail']).toBeUndefined()
  })

  it('MARK-10 EC-10: a list name with HTML stays text in the dialog', async () => {
    const list = page.server.addList({ name: '<img src=x onerror=alert(1)> 🎒' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-share'))
    expect(page.$('share-dialog')!.querySelector('img[src="x"]')).toBeNull()
    expect(page.$('share-dialog')!.textContent).toContain('„<img src=x onerror=alert(1)> 🎒“ teilen')
  })

  it('MARK-10: the inbox has no "Teilen"', async () => {
    await page.open(`/lists/${page.server.inbox.id}`)
    expect(page.$('list-name')).not.toBeNull()
    expect(page.$('list-share')).toBeNull()
  })
})

describe('MARK-10 a list shared with me', () => {
  it('MARK-10 AC-9: the head says whose it is and my level; neither "Teilen" nor who else has it', async () => {
    const list = page.server.shareIn('Küche neu', ANNA, 'edit')
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-head-from')!.textContent).toBe('Von Anna · du: Bearbeiten')
    expect(page.$('list-head-phone')!.textContent).toContain('Von Anna · du: Bearbeiten')
    expect(page.$('list-share')).toBeNull()
    expect(page.$$('list-head-share')).toEqual([])
  })

  it('MARK-10 AC-7: "Liste verlassen" under "…" asks with the module\'s words, leaves and goes to all entries', async () => {
    const list = page.server.shareIn('Küche neu', ANNA, 'read')
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-more'))
    expect(page.$('list-menu-share')).toBeNull()
    await page.click(page.$('list-menu-leave'))
    expect(page.$('leave-dialog')!.textContent).toContain('„Küche neu“ verlassen?')
    await page.click([...page.$('leave-dialog')!.querySelectorAll('button')].find((node) => node.textContent === 'Verlassen')!)
    expect(calls('DELETE', `/api/sharing/list/${list.id}/people/1`)).toHaveLength(1)
    expect(page.where()).toBe('/all')
  })

  it('MARK-10 EC-4: the share taken back while the list is open: a notice, back to all entries', async () => {
    const list = page.server.shareIn('Küche neu', ANNA, 'edit')
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-head-from')).not.toBeNull()
    page.server.lists.splice(page.server.lists.indexOf(list), 1)
    page.server.failures.set(`GET /api/lists/${list.id}`, { status: 404, code: 'not_found' })
    await act(async () => document.dispatchEvent(new Event('visibilitychange')))
    await page.settle()
    expect(page.$('list-lost')!.textContent).toContain('Du hast keinen Zugriff mehr auf „Küche neu“.')
    expect(page.where()).toBe('/all')
    await page.click(page.$('list-lost-close'))
    expect(page.$('list-lost')).toBeNull()
  })
})

describe('MARK-10 who added an entry', () => {
  it('MARK-10 AC-4: "von Anna · heute, 14:02"', async () => {
    const list = page.server.shareIn('Küche neu', ANNA, 'edit')
    const theirs = page.entries.add({ url: 'https://example.com/a', listId: list.id, added_by: ANNA })
    await page.open(`/entries/${theirs.id}`)
    expect(page.$('entry-added')!.textContent).toMatch(/^von Anna · heute, \d\d:\d\d$/)
  })

  it('MARK-10 EC-1: an entry of a deleted account says "ehemaliges Konto"', async () => {
    const list = page.server.shareIn('Küche neu', ANNA, 'edit')
    const gone = page.entries.add({ url: 'https://example.com/b', listId: list.id, added_by: null })
    await page.open(`/entries/${gone.id}`)
    expect(page.$('entry-added')!.textContent).toMatch(/^ehemaliges Konto · heute, \d\d:\d\d$/)
  })

  it('MARK-10 AC-4: my own entry says "von dir"', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const mine = page.entries.add({ url: 'https://example.com/a', listId: list.id })
    await page.open(`/entries/${mine.id}`)
    expect(page.$('entry-added')!.textContent).toMatch(/^von dir · heute, \d\d:\d\d$/)
  })
})

describe('MARK-10 the switch for the mail', () => {
  it('MARK-10 AC-6: "Wenn jemand etwas mit dir teilt" under the notifications, on from the start, saved with them', async () => {
    let saved: unknown = null
    const settings = {
      ways: {
        mail: { on: false, ready: false, server: false, address: '', probe: null },
        ntfy: { on: false, server: '', topic: '', probe: null },
        nexsift: { on: false, url: '', probe: null },
      },
      trouble: {},
      quiet: { on: false, from: '22:00', to: '07:00' },
      daily: '18:00',
      weekly: { day: 6, time: '18:00' },
      weekly_mail: true,
      daily_mail: true,
      shared: true,
      zone: 'Europe/Berlin',
      defaults: { price: 'now', word: 'now', dead: 'now', any: 'daily' },
      lists: [],
    }
    page.server.extra.unshift((method, path, body) => {
      if (path === '/api/notify' && method === 'GET') return [200, settings]
      if (path === '/api/notify' && method === 'PUT') {
        saved = body
        return [200, { ...settings, ...(body as object) }]
      }
      return null
    })
    await page.open('/settings/notifications')
    const box = page.$('share-mail') as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(page.box.textContent).toContain('Wenn jemand etwas mit dir teilt')
    await page.click(box)
    await page.click(page.$('notify-save'))
    expect(saved).toMatchObject({ shared: false })
  })

  it('MARK-10 EC-2: deleting an account asks per shared list who takes it over and sends the choice', async () => {
    page.server.role = 'operator'
    const olga = {
      id: 7, avatar: null, name: 'olga', display_name: 'Olga', email: 'olga@example.com', role: 'member', sign_in: 'password', language: 'de',
      two_factor: false, passkeys: 0, created_at: '2026-12-01T09:00:00+00:00', last_seen_at: null, locked: false, blocked: false,
      blocked_at: null, deleted_at: null, purge_at: null, has_password: true, email_confirmed: true, providers: [],
    }
    const person = (id: number, name: string) => ({ id, name, picture: null, letter: name[0], hue: 200, color: null })
    let removed: unknown = null
    page.server.extra.unshift((method, path, body) => {
      if (path === '/api/accounts' && method === 'GET') return [200, [olga]]
      if (path === '/api/accounts/7/impact') return [200, { lists: 2, entries: 3, watchers: 0, shared: 2, public_links: 1, days: 30 }]
      if (path === '/api/sharing/accounts/7/handover')
        return [200, { things: [
          { kind: 'list', id: 11, name: 'Wünsche', people: [person(2, 'Anna'), person(3, 'Ben')], guest: true },
          { kind: 'list', id: 12, name: 'Urlaub', people: [person(2, 'Anna')], guest: false },
        ] }]
      if (path === '/api/accounts/7' && method === 'DELETE') {
        removed = body
        return [204, null]
      }
      return null
    })
    await page.open('/settings/accounts')
    await page.click(page.$('account-olga')?.querySelector('[data-testid="account-manage"]') ?? null)
    await page.click(page.$('manage-account.remove'))
    const question = page.$('share-handover')
    expect(question?.textContent).toContain('Wünsche')
    expect(question?.textContent).toContain('Urlaub')
    const choices = page.$$('share-handover-choice') as HTMLSelectElement[]
    expect(choices).toHaveLength(2)
    expect([...choices[0].options].map((option) => option.textContent)).toEqual(expect.arrayContaining(['Anna', 'Ben']))
    await act(async () => {
      choices[0].value = '3'
      choices[0].dispatchEvent(new Event('change', { bubbles: true }))
    })
    const dialog = question!.closest('form')!
    await page.type(dialog.querySelector('input[type="password"]'), 'geheim-geheim')
    await page.click(dialog.querySelector('button[type="submit"]'))
    expect(removed).toMatchObject({ handover: { 'list:11': '3' } })
  })
})
