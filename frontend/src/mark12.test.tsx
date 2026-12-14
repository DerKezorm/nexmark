// @vitest-environment jsdom
/**
 * MARK-12 Öffentlicher Link as the pages show it: the guest page with the list, its owner, prices, dead pages and
 * notes (AC-2, AC-3, AC-6), the search in what the guest sees (AC-9), the sentence under it (AC-10), HTML as text and
 * only http links (EC-7), the empty list (EC-4), "Dieser Link gilt nicht mehr" (AC-4), the password (AC-5) and the lock
 * (EC-1), always light (AC-8), the browser's language (AC-13); the globe in the sidebar (AC-11) and the operator's card
 * (EC-5, EC-2). The server's side is `backend/tests/test_mark12.py`.
 */
import { act } from 'react'

import { ANNA } from './lists/fakeServer'
import { makePage, type Page } from './lists/harness'
import { matches, openable } from './guest/words'
import { changeLanguage } from './i18n'
import { dayIn } from './sharing/days'

let page: Page
let answer: [number, unknown]
let passwords: string[]
let passwordAnswer: [number, unknown]
let settings: { guest_links: boolean; guest_url: string }
let saved: Record<string, unknown>[]

const OPEN = {
  state: 'open',
  list: { name: 'Wunschliste', owner: 'Anna', count: 3, changed_at: '2026-12-10T09:00:00+00:00', show_notes: false, color: 'blue', symbol: 'gift' },
  entries: [
    { id: 1, title: 'Lampe', host: 'shop.example.com', url: 'https://shop.example.com/lamp', preview: '/api/g/tok/entries/1/preview', price: 49.9, price_text: '49,90 €', dead: false, note: '' },
    { id: 2, title: '<img src=x onerror=alert(1)>', host: 'example.com', url: 'javascript:alert(1)', preview: null, price: null, price_text: '', dead: true, note: '' },
    { id: 3, title: 'Buch über Vögel', host: 'books.example.org', url: 'https://books.example.org/b', preview: null, price: null, price_text: '', dead: false, note: '' },
  ],
}

function languages(wanted: string[]): void {
  Object.defineProperty(window.navigator, 'languages', { configurable: true, get: () => wanted })
}

beforeEach(async () => {
  page = await makePage()
  answer = [200, OPEN]
  passwords = []
  passwordAnswer = [200, { state: 'open' }]
  settings = { guest_links: true, guest_url: '' }
  saved = []
  languages(['de-DE', 'de'])
  page.server.extra.unshift((method, path, body) => {
    if (/^\/api\/locales\/[a-z]+$/.test(path) && !/\/(de|en)$/.test(path)) return [404, { detail: { code: 'not_found' } }]
    if (path === '/api/g/tok' && method === 'GET') return answer
    if (path === '/api/g/tok/password' && method === 'POST') {
      passwords.push(String((body as { password: string }).password))
      const [status, value] = passwordAnswer
      if (status === 200) answer = [200, OPEN]
      return [status, value]
    }
    if (path === '/api/settings' && method === 'GET') return [200, settings]
    if (path === '/api/settings' && method === 'PUT') {
      saved.push(body as Record<string, unknown>)
      settings = { ...settings, ...(body as object) }
      return [200, settings]
    }
    return null
  })
})

afterEach(async () => {
  page.close()
  await changeLanguage('de', false)
})

describe('the guest page', () => {
  // The browser's address, as the frame reads it to leave accounts alone on a guest page.
  beforeEach(() => window.history.pushState({}, '', '/g/tok'))
  afterEach(() => window.history.pushState({}, '', '/'))

  it('MARK-12 AC-2 AC-3 AC-10 EC-7: the list with its owner, prices, dead pages, open links, text as text', async () => {
    await page.open('/g/tok')
    expect(page.$('guest-badge')?.textContent).toContain('Ansicht für Gäste · ohne Anmeldung')
    expect(page.$('guest-heading')?.textContent).toBe('Wunschliste von Anna')
    // MARK-2 AC-18 (finding T9): the list's symbol in its colour, as the sidebar draws it.
    const mark = page.$('guest-mark')?.querySelector<SVGElement>('svg[data-symbol]')
    expect([mark?.dataset.symbol, mark?.dataset.color]).toEqual(['gift', '#60a5fa'])
    expect(page.$('guest-facts')?.textContent).toContain('3 Einträge')
    expect(page.$('guest-facts')?.textContent).toContain('10.12.2026')
    const rows = page.$$('guest-entry')
    expect(rows).toHaveLength(3)
    expect(rows[0].querySelector('[data-testid="guest-price"]')?.textContent).toBe('49,90 €')
    expect(rows[0].querySelector('img')?.getAttribute('src')).toBe('/api/g/tok/entries/1/preview')
    expect(rows[1].querySelector('[data-testid="guest-dead"]')?.textContent).toBe('Seite antwortet nicht mehr')
    expect(rows[1].querySelector('[data-testid="guest-title"]')?.textContent).toBe('<img src=x onerror=alert(1)>')
    expect(rows[1].querySelector('img')).toBeNull()
    expect(rows[1].querySelector('[data-testid="guest-open"]')).toBeNull()
    const open = rows[0].querySelector<HTMLAnchorElement>('[data-testid="guest-open"]')!
    expect(open.getAttribute('target')).toBe('_blank')
    expect(open.getAttribute('rel')).toContain('noopener')
    expect(page.$$('guest-note')).toHaveLength(0)
    expect(page.$('guest-footer')?.textContent).toContain('Diese Seite ändert sich mit der Liste')
    expect(document.body.textContent).not.toContain('Wächter')
  })

  it('MARK-12 AC-6: the note stands under the entry with "Notizen zeigen"', async () => {
    answer = [200, { ...OPEN, list: { ...OPEN.list, show_notes: true }, entries: [{ ...OPEN.entries[0], note: 'Größe M' }] }]
    await page.open('/g/tok')
    expect(page.$('guest-note')?.textContent).toBe('Notiz: Größe M')
  })

  it('MARK-12 AC-9: the search finds only in what the guest sees', async () => {
    await page.open('/g/tok')
    await page.type(page.$('guest-search')!.querySelector('input') ?? page.$('guest-search'), 'vögel')
    expect(page.$$('guest-entry').map((row) => row.querySelector('[data-testid="guest-title"]')?.textContent)).toEqual(['Buch über Vögel'])
    await page.type(page.$('guest-search')!.querySelector('input') ?? page.$('guest-search'), 'zzz')
    expect(page.$('guest-nothing')).not.toBeNull()
    const entry = { ...OPEN.entries[0], note: 'Geheim' }
    expect(matches(entry, 'shop.example')).toBe(true)
    expect(matches({ ...entry, note: '' }, 'geheim')).toBe(false)
    expect(openable('https://example.com')).toBe(true)
    expect(openable('javascript:alert(1)')).toBe(false)
  })

  it('MARK-12 EC-4: an empty list', async () => {
    answer = [200, { ...OPEN, list: { ...OPEN.list, count: 0 }, entries: [] }]
    await page.open('/g/tok')
    expect(page.$('guest-heading')?.textContent).toBe('Wunschliste von Anna')
    expect(page.$('guest-empty')?.textContent).toBe('Noch keine Links in dieser Liste. Schau später noch einmal vorbei.')
    expect(page.$('guest-search')).toBeNull()
  })

  it('MARK-12 AC-4 EC-6: a link that no longer holds', async () => {
    answer = [404, { detail: { code: 'guest_link_gone' } }]
    await page.open('/g/tok')
    expect(page.$('guest-gone')?.textContent).toContain('Dieser Link gilt nicht mehr')
    expect(page.$('guest-gone')?.textContent).toContain('Frag nach einem neuen Link.')
  })

  it('MARK-12 AC-5: the password asks first, a wrong one says so at the field, the right one opens', async () => {
    answer = [200, { state: 'password', list: { name: 'Wunschliste', owner: 'Anna' } }]
    passwordAnswer = [401, { detail: { code: 'guest_password_wrong' } }]
    await page.open('/g/tok')
    expect(page.$('guest-password')?.textContent).toContain('„Wunschliste“ ist geschützt')
    expect(page.$('guest-password')?.textContent).toContain('Anna hat für diesen Link ein Passwort vergeben.')
    await page.type(page.$('guest-password-field'), 'falsch')
    await page.click(page.$('guest-password-open'))
    expect(page.$('guest-password')?.textContent).toContain('Das Passwort stimmt nicht.')
    passwordAnswer = [200, { state: 'open' }]
    await page.type(page.$('guest-password-field'), 'richtig')
    await page.click(page.$('guest-password-open'))
    expect(passwords).toEqual(['falsch', 'richtig'])
    expect(page.$('guest-heading')?.textContent).toBe('Wunschliste von Anna')
  })

  it('MARK-12 EC-1: five wrong ones lock the link and say until when', async () => {
    answer = [200, { state: 'password', list: { name: 'Wunschliste', owner: 'Anna' } }]
    const until = new Date(2026, 11, 12, 10, 20).toISOString()
    passwordAnswer = [429, { detail: { code: 'guest_locked', until } }]
    await page.open('/g/tok')
    await page.type(page.$('guest-password-field'), 'falsch')
    await page.click(page.$('guest-password-open'))
    expect(page.$('guest-locked')?.textContent).toContain('Zu viele Versuche')
    expect(page.$('guest-locked')?.textContent).toContain('Fünfmal das falsche Passwort.')
    expect(page.$('guest-locked-until')?.textContent).toBe('Wieder möglich um 10:20')
  })

  it('MARK-12 AC-8: always light, and the chosen look comes back after', async () => {
    localStorage.setItem('nexmark.theme', 'dark')
    document.documentElement.removeAttribute('data-theme')
    await page.open('/g/tok')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    page.close()
    expect(document.documentElement.getAttribute('data-theme')).toBeNull()
    page = await makePage()
    localStorage.removeItem('nexmark.theme')
  })

  it('MARK-12 AC-13: the browser’s language, English for one nexmark does not have', async () => {
    languages(['en-US'])
    answer = [404, { detail: { code: 'guest_link_gone' } }]
    await page.open('/g/tok')
    expect(page.$('guest-gone')?.textContent).toContain('This link no longer works')
    page.close()
    page = await makePage()
    page.server.extra.unshift((_method, path) => {
      if (/^\/api\/locales\/xx$/.test(path)) return [404, { detail: { code: 'not_found' } }]
      if (path === '/api/g/tok') return [200, { state: 'password', list: { name: 'Liste', owner: 'Anna' } }]
      return null
    })
    languages(['xx', 'de'])
    await page.open('/g/tok')
    expect(page.$('guest-password')?.textContent).toContain('ist geschützt')
    page.close()
    page = await makePage()
    page.server.extra.unshift((_method, path) => {
      if (/^\/api\/locales\/xx$/.test(path)) return [404, { detail: { code: 'not_found' } }]
      if (path === '/api/g/tok') return [200, { state: 'locked', until: new Date().toISOString(), list: { name: 'Liste', owner: 'Anna' } }]
      return null
    })
    languages(['xx'])
    await page.open('/g/tok')
    expect(page.$('guest-locked')?.textContent).toContain('Too many tries')
  })
})

describe('the owner and the operator', () => {
  it('MARK-12 AC-11: the globe marks an own list with a link for guests, for the screen reader too', async () => {
    const linked = page.server.addList({ name: 'Wunschliste' })
    linked.guest_link = true
    page.server.addList({ name: 'Privat' })
    page.server.addList({ name: 'Von Anna', level: 'read', owner: ANNA })
    await page.open('/')
    const globes = page.$$('sidebar-list-globe')
    expect(globes).toHaveLength(1)
    expect(globes[0].getAttribute('aria-label')).toBe('Öffentlicher Link')
    expect(globes[0].closest('[data-testid="sidebar-list"]')?.textContent).toContain('Wunschliste')
  })

  it('MARK-12 EC-5 EC-2: Server › Allgemein switches links for guests and keeps the address for guests', async () => {
    page.server.role = 'operator'
    await page.open('/settings/general')
    const card = page.$('guest-links-card')!
    expect(card.textContent).toContain('Links für Gäste')
    const box = page.$('guest-links-allow') as HTMLInputElement
    expect(box.type).toBe('checkbox')
    expect(box.checked).toBe(true)
    expect(card.querySelector('[role="switch"]')).toBeNull()
    await page.click(box)
    expect(saved).toEqual([{ guest_links: false }])
    await page.type(page.$('guest-links-address'), 'https://gast.example.com')
    await page.click(page.$('guest-links-save'))
    expect(saved[1]).toEqual({ guest_url: 'https://gast.example.com' })
    expect(page.$('guest-links-saved')).not.toBeNull()
  })
})

describe('the part "Link für Gäste" in the dialog "Teilen"', () => {
  type Link = { url: string; expires_on: string | null; has_password: boolean; options: Record<string, boolean> }
  let link: Link | null
  let allowed: boolean
  let made: number
  let puts: Record<string, unknown>[]
  let deletes: number

  function sharing(listId: number, name: string) {
    return {
      thing: { kind: 'list', id: listId, name },
      levels: ['read', 'edit'],
      default_level: 'read',
      options: [],
      owner: { id: 1, name: 'Tester', picture: null, letter: 'T', hue: 100, color: null },
      people: [],
      me: { id: 1, level: 'owner', operator: false, may_leave: false, leave_refused: 'share_owner' },
      guest: {
        offered: true,
        allowed,
        password: true,
        options: [{ key: 'show_notes', words: { de: 'Notizen zeigen', en: 'Show notes' }, default: false }],
        link: link && { ...link, feed: null, since: '2026-12-12T10:00:00Z', readable: true, holds: true },
      },
    }
  }

  beforeEach(() => {
    link = null
    allowed = true
    made = 0
    puts = []
    deletes = 0
    page.server.extra.unshift((method, path, body) => {
      if (path === '/api/sharing/people') return [200, { people: [] }]
      const at = path.match(/^\/api\/sharing\/list\/(\d+)(\/guest-link)?$/)
      if (!at) return /^\/api\/lists\/\d+\/sharing-extra$/.test(path) ? [200, { people: [] }] : null
      const list = page.server.lists.find((each) => each.id === Number(at[1]))!
      if (at[2] && method === 'PUT') {
        const sent = body as { expires_on: string | null; password?: string | null; options?: Record<string, boolean> }
        puts.push(sent as Record<string, unknown>)
        // The module's way: the first PUT makes the link (a new address each time), later ones change it.
        if (!link) link = { url: `https://nexmark.example.com/g/token-${++made}`, expires_on: null, has_password: false, options: {} }
        link.expires_on = sent.expires_on
        if (sent.password !== undefined) link.has_password = sent.password !== null
        if (sent.options) link.options = { ...link.options, ...sent.options }
      }
      if (at[2] && method === 'DELETE') {
        deletes++
        link = null
      }
      return [200, sharing(list.id, list.name)]
    })
  })

  async function openDialog() {
    const list = page.server.addList({ name: 'Wunschliste' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-share'))
    return list
  }

  async function choose(select: HTMLElement | null, value: string) {
    const element = select as HTMLSelectElement
    const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!
    await act(async () => {
      setter.call(element, value)
      element.dispatchEvent(new Event('change', { bubbles: true }))
    })
    await page.settle()
  }

  const address = () => (page.$('share-guest-url')?.querySelector('input') as HTMLInputElement | null)?.value ?? null

  async function confirmRevoke() {
    const ask = page.$('share-guest-revoke-ask')!
    expect(ask.textContent).toContain('Link widerrufen?')
    await page.click(ask.querySelector('button[type="submit"]'))
  }

  it('MARK-12 AC-1 AC-6: the box "Link für Gäste an" instead of the module\'s buttons; on: address, password, expiry, notes, sentence, revoke', async () => {
    await openDialog()
    const part = page.$('share-guest')!
    // The module's own part with "Link erstellen" is not there; nexmark's stands after the sentence about inviting.
    expect(page.$('share-guest-make')).toBeNull()
    expect(page.$$('share-guest')).toHaveLength(1)
    expect(page.$('share-guest-host')!.previousElementSibling!.getAttribute('data-testid')).toBe('share-invite')
    expect(part.textContent).toContain('Link für Gäste')
    const box = page.$('share-guest-on') as HTMLInputElement
    expect(box.type).toBe('checkbox')
    expect(box.checked).toBe(false)
    expect(part.textContent).toContain('Link für Gäste an')
    expect(page.$('share-guest-text')!.textContent).toBe('Gäste sehen deinen Namen, Titel, Link, Vorschaubild, bei Preis-Wächtern den aktuellen Preis und ob eine Seite nicht mehr antwortet. Wächter, Verlauf, Änderungen, Stimmen, Kommentare und Namen anderer bleiben verborgen.')
    expect(page.$('share-guest-url')).toBeNull()
    expect(part.querySelector('[role="switch"]')).toBeNull()
    await page.click(box)
    expect(puts).toEqual([{ expires_on: null }])
    expect((page.$('share-guest-on') as HTMLInputElement).checked).toBe(true)
    expect(page.$('share-guest-url')!.textContent).toContain('Kopieren')
    expect(address()).toBe('https://nexmark.example.com/g/token-1')
    expect(page.$('share-guest-password')!.textContent).toContain('Mit Passwort')
    const expires = page.$('share-guest-expires') as HTMLSelectElement
    expect([...expires.options].map((option) => option.textContent)).toEqual(['nie', 'in 1 Tag', 'in 7 Tagen', 'in 30 Tagen', 'an einem Tag …'])
    expect(expires.value).toBe('never')
    // "Notizen zeigen" is off on a new link (AC-6).
    expect((page.$('share-guest-option-show_notes') as HTMLInputElement).checked).toBe(false)
    await page.click(page.$('share-guest-option-show_notes'))
    expect(puts.at(-1)).toEqual({ expires_on: null, options: { show_notes: true } })
    expect(page.$('share-guest-revoke')!.textContent).toBe('Link widerrufen')
  })

  it('MARK-12 AC-12: unticking and "Link widerrufen" both revoke; on again is a new address', async () => {
    await openDialog()
    await page.click(page.$('share-guest-on'))
    expect(address()).toBe('https://nexmark.example.com/g/token-1')
    await page.click(page.$('share-guest-on'))
    await confirmRevoke()
    expect(deletes).toBe(1)
    expect((page.$('share-guest-on') as HTMLInputElement).checked).toBe(false)
    expect(page.$('share-guest-url')).toBeNull()
    await page.click(page.$('share-guest-on'))
    expect(address()).toBe('https://nexmark.example.com/g/token-2')
    await page.click(page.$('share-guest-revoke'))
    await confirmRevoke()
    expect(deletes).toBe(2)
    expect((page.$('share-guest-on') as HTMLInputElement).checked).toBe(false)
  })

  it('MARK-12 AC-1 AC-7 EC-8: a password (never empty) and a last day: "in 7 Tagen" or a day of one\'s own', async () => {
    await openDialog()
    await page.click(page.$('share-guest-on'))
    await page.click(page.$('share-guest-password-on'))
    await page.click(page.$('share-guest-password-save'))
    expect(page.$('share-guest-password')!.textContent).toContain('Gib ein Passwort ein.')
    await page.type(page.$('share-guest-password-field'), '   ')
    await page.click(page.$('share-guest-password-save'))
    expect(puts).toHaveLength(1)
    await page.type(page.$('share-guest-password-field'), 'sommer27')
    await page.click(page.$('share-guest-password-save'))
    expect(puts.at(-1)).toEqual({ expires_on: null, password: 'sommer27' })
    expect(page.$('share-guest-password')!.textContent).toContain('Ein Passwort ist festgelegt.')
    await choose(page.$('share-guest-expires'), '7')
    expect(puts.at(-1)).toEqual({ expires_on: dayIn(7) })
    // A last day shows as that day.
    expect((page.$('share-guest-expires') as HTMLSelectElement).value).toBe('day')
    expect((page.$('share-guest-last-day') as HTMLInputElement).value).toBe(dayIn(7))
    await choose(page.$('share-guest-expires'), 'never')
    expect(puts.at(-1)).toEqual({ expires_on: null })
    expect(page.$('share-guest-last-day')).toBeNull()
  })

  it('MARK-12 EC-5: links switched off by the operator: the part is not there, sharing with people goes on', async () => {
    allowed = false
    await openDialog()
    expect(page.$('share-dialog')).not.toBeNull()
    expect(page.$('share-guest')).toBeNull()
    expect(page.$('share-guest-make')).toBeNull()
    expect(page.$('share-search')).not.toBeNull()
  })

  it('MARK-12 AC-7: "in N Tagen" is the owner\'s day, across the month', () => {
    expect(dayIn(1, new Date(2026, 11, 31, 23, 30))).toBe('2027-01-01')
    expect(dayIn(30, new Date(2026, 1, 10, 0, 5))).toBe('2026-03-12')
  })
})
