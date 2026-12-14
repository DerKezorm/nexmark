// @vitest-environment jsdom
/**
 * MARK-30 RSS as the pages show it: the card "Feeds (RSS und Atom)" under Import und Export with each feed's state
 * (AC-5), "Feed abonnieren …" with "Prüfen", title and count, list and beat (AC-1), "…" with "Jetzt prüfen",
 * "Bearbeiten", "Pausieren"/"Fortsetzen", "Abbestellen" (AC-6), the same dialog from a list's menu with the list
 * chosen, the origin "Aus dem Feed …" at an entry (AC-3), and RSS and Atom at the foot of the guest page (AC-8, EC-9).
 * The server's side is `backend/tests/test_mark30.py`.
 */
import { act } from 'react'

import type { Feed } from './feeds/api'
import { ANNA } from './lists/fakeServer'
import { makePage, type Page } from './lists/harness'

let page: Page
let feeds: Feed[]
let calls: { method: string; path: string; body: unknown }[]
let checkAnswer: [number, unknown]

function feed(partial: Partial<Feed> = {}): Feed {
  return {
    id: 1, url: 'https://blog.example.com/feed.xml', name: 'Bastelblog', every: 6, paused: false, state: 'ok', error: '',
    list: { id: page.server.inbox.id, name: '', inbox: true }, checked_at: '2026-12-13T10:00:00+00:00', new_last: 3,
    new_at: '2026-12-13T10:00:00+00:00', created_at: '2026-12-12T10:00:00+00:00', ...partial,
  }
}

beforeEach(async () => {
  page = await makePage()
  feeds = []
  calls = []
  checkAnswer = [200, { url: 'https://blog.example.com/feed.xml', title: 'Bastelblog', count: 7 }]
  page.server.extra.unshift((method, path, body) => {
    if (!path.startsWith('/api/feeds')) return null
    calls.push({ method, path, body })
    if (path === '/api/feeds' && method === 'GET') return [200, { items: feeds }]
    if (path === '/api/feeds/check') return checkAnswer
    if (path === '/api/feeds' && method === 'POST') {
      const input = body as { url: string; list_id: number; every: 1 | 6 | 24; name: string }
      const list = [...page.server.lists].find((each) => each.id === input.list_id)!
      const made = feed({ id: 10 + feeds.length, url: input.url, name: input.name, every: input.every, list: { id: list.id, name: list.name, inbox: list.inbox } })
      feeds.push(made)
      return [201, made]
    }
    const id = Number(path.split('/')[3])
    const found = feeds.find((each) => each.id === id)
    if (!found) return [404, { detail: { code: 'not_found' } }]
    if (method === 'DELETE') {
      feeds = feeds.filter((each) => each.id !== id)
      return [204, null]
    }
    if (path.endsWith('/pull')) Object.assign(found, { new_last: 2, checked_at: '2026-12-13T12:00:00+00:00' })
    if (method === 'PATCH') Object.assign(found, body as object)
    return [200, found]
  })
})

afterEach(() => page.close())

const rows = () => page.$$('feed-row')
const text = (id: string) => page.$(id)?.textContent ?? ''

async function choose(id: string, value: string) {
  const select = page.$(id) as HTMLSelectElement
  await act(async () => {
    select.value = value
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await page.settle()
}

async function submit(id: string) {
  await act(async () => (page.$(id) as HTMLFormElement).requestSubmit())
  await page.settle()
}

describe('MARK-30 the card "Feeds (RSS und Atom)"', () => {
  it('MARK-30 AC-5: each feed names list, beat, last check and new ones, and its state as the watchers do', async () => {
    feeds = [
      feed(),
      feed({ id: 2, name: 'Nachrichten', paused: true, every: 1 }),
      feed({ id: 3, name: 'Kaputt', state: 'error', error: 'not_feed', every: 24 }),
      feed({ id: 4, name: 'Weg', state: 'error', error: 'list_gone', list: null }),
    ]
    await page.open('/settings/import-export')
    expect(page.$('feeds-card')).not.toBeNull()
    expect(rows().map((row) => row.querySelector('[data-testid="feed-state"]')?.textContent)).toEqual([
      'Läuft', 'Pausiert', 'Kein gültiger Feed', 'Liste gibt es nicht mehr'])
    expect(rows()[0].textContent).toContain('Eingang · Alle 6 Stunden · zuletzt geprüft')
    expect(rows()[0].textContent).toContain('Neu: 3')
    expect(rows()[1].textContent).toContain('Stündlich')
    expect(rows()[2].textContent).toContain('Täglich')
    expect(rows()[3].textContent).toContain('Keine Liste')
  })

  it('MARK-30 AC-1: "Prüfen" shows title and count, then name, list and beat; "Abonnieren" adds the feed', async () => {
    const reisen = page.server.addList({ name: 'Reisen' })
    page.server.shareIn('Annas Liste', ANNA, 'read')
    await page.open('/settings/import-export')
    expect(text('feeds-empty')).toBe('Noch keine Feeds abonniert.')
    await page.click(page.$('feeds-add'))
    expect(page.$('feed-save')).toBeNull()
    await page.type(page.$('feed-address'), 'https://blog.example.com/')
    await submit('feed-dialog')
    expect(text('feed-checked')).toBe('„Bastelblog“ mit 7 Artikeln')
    expect((page.$('feed-name') as HTMLInputElement).value).toBe('Bastelblog')
    const options = [...(page.$('feed-list') as HTMLSelectElement).options].map((option) => option.textContent)
    expect(options).toEqual(['Eingang', 'Reisen'])
    expect([...(page.$('feed-every') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['Stündlich', 'Alle 6 Stunden', 'Täglich'])
    await choose('feed-list', String(reisen.id))
    await choose('feed-every', '24')
    await submit('feed-dialog')
    expect(calls.find((call) => call.method === 'POST' && call.path === '/api/feeds')?.body).toEqual({
      url: 'https://blog.example.com/feed.xml', list_id: reisen.id, every: 24, name: 'Bastelblog' })
    expect(page.$('feed-dialog')).toBeNull()
    expect(rows()).toHaveLength(1)
    expect(rows()[0].textContent).toContain('Reisen · Täglich')
  })

  it('MARK-30 AC-1: an address without a feed says why and offers nothing to save', async () => {
    checkAnswer = [422, { detail: { code: 'feed_not_feed' } }]
    await page.open('/settings/import-export')
    await page.click(page.$('feeds-add'))
    await page.type(page.$('feed-address'), 'https://plain.example.com/')
    await submit('feed-dialog')
    expect(text('feed-problem')).toBe('Unter dieser Adresse ist kein gültiger Feed, und die Seite nennt keinen.')
    expect(page.$('feed-save')).toBeNull()
  })

  it('MARK-30 AC-6: "…" checks now, edits, pauses and goes on, and unsubscribes after a question', async () => {
    feeds = [feed()]
    await page.open('/settings/import-export')
    await page.click(page.$('feed-more'))
    await page.click(page.$('feed-menu-pull'))
    expect(calls.some((call) => call.method === 'POST' && call.path === '/api/feeds/1/pull')).toBe(true)
    expect(rows()[0].textContent).toContain('Neu: 2')
    await page.click(page.$('feed-more'))
    await page.click(page.$('feed-menu-pause'))
    expect(rows()[0].querySelector('[data-testid="feed-state"]')?.textContent).toBe('Pausiert')
    await page.click(page.$('feed-more'))
    expect(text('feed-menu-pause')).toBe('Fortsetzen')
    await page.click(page.$('feed-menu-pause'))
    expect(rows()[0].querySelector('[data-testid="feed-state"]')?.textContent).toBe('Läuft')
    await page.click(page.$('feed-more'))
    await page.click(page.$('feed-menu-edit'))
    expect(text('feed-dialog-url')).toBe('https://blog.example.com/feed.xml')
    await page.type(page.$('feed-name'), 'Blog')
    await choose('feed-every', '1')
    await submit('feed-dialog')
    expect(calls.find((call) => call.method === 'PATCH' && (call.body as { name?: string }).name)?.body).toEqual({ name: 'Blog', list_id: page.server.inbox.id, every: 1 })
    expect(rows()[0].textContent).toContain('Blog')
    await page.click(page.$('feed-more'))
    await page.click(page.$('feed-menu-drop'))
    expect(text('feed-drop')).toContain('Die Einträge, die der Feed angelegt hat, bleiben in der Liste.')
    await act(async () => page.$('feed-drop')!.querySelector('form')!.requestSubmit())
    await page.settle()
    expect(calls.some((call) => call.method === 'DELETE' && call.path === '/api/feeds/1')).toBe(true)
    expect(rows()).toHaveLength(0)
  })
})

describe('MARK-30 in a list, at an entry and on the guest page', () => {
  it('MARK-30 AC-1: "Feed abonnieren …" in the menu of a list opens the dialog with that list; not in a list one only reads', async () => {
    const reisen = page.server.addList({ name: 'Reisen' })
    const read = page.server.shareIn('Annas Liste', ANNA, 'read')
    await page.open(`/lists/${read.id}`)
    await page.click(page.$('list-more'))
    expect(page.$('list-menu-feed')).toBeNull()
    await page.open(`/lists/${reisen.id}`)
    await page.click(page.$('list-more'))
    expect(text('list-menu-feed')).toBe('Feed abonnieren …')
    await page.click(page.$('list-menu-feed'))
    await page.type(page.$('feed-address'), 'https://blog.example.com/feed.xml')
    await submit('feed-dialog')
    expect((page.$('feed-list') as HTMLSelectElement).value).toBe(String(reisen.id))
    await submit('feed-dialog')
    expect((calls.find((call) => call.method === 'POST' && call.path === '/api/feeds')?.body as { list_id: number }).list_id).toBe(reisen.id)
  })

  it('MARK-30 AC-3: an entry from a feed says "Aus dem Feed <Name>"', async () => {
    const entry = page.entries.add({ url: 'https://blog.example.com/a/1', listId: page.server.inbox.id, title: 'Artikel' })
    Object.assign(entry, { added_via: { feed: 'Bastelblog', feed_id: 1, at: '2026-12-13T10:00:00+00:00' } })
    await page.open(`/entries/${entry.id}`)
    expect(text('entry-added')).toContain('Aus dem Feed Bastelblog')
  })

  it('MARK-30 AC-8, EC-9: the guest page names RSS and Atom at its foot, and none when the server gives none', async () => {
    const open = {
      state: 'open',
      list: { name: 'Tipps', owner: 'Anna', count: 0, changed_at: '2026-12-10T09:00:00+00:00', show_notes: false, color: '', symbol: 'bookmark' },
      entries: [],
    }
    let answer: unknown = { ...open, feeds: { rss: '/g/tok/rss', atom: '/g/tok/atom' } }
    page.server.extra.unshift((_method, path) => (path === '/api/g/tok' ? [200, answer] : null))
    window.history.pushState({}, '', '/g/tok')
    await page.open('/g/tok')
    expect(page.$('guest-feed-rss')?.getAttribute('href')).toBe('/g/tok/rss')
    expect(page.$('guest-feed-atom')?.getAttribute('href')).toBe('/g/tok/atom')
    page.close()
    page = await makePage()
    answer = open
    page.server.extra.unshift((_method, path) => (path === '/api/g/tok' ? [200, answer] : null))
    await page.open('/g/tok')
    expect(page.$('guest-heading')).not.toBeNull()
    expect(page.$('guest-feeds')).toBeNull()
    window.history.pushState({}, '', '/')
  })
})
