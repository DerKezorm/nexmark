// @vitest-environment jsdom
/**
 * MARK-11 Bewerten und Kommentieren as the pages show it: the thumbs with their numbers and the comments on the rows
 * of a shared list (AC-1, AC-2, EC-7), "Noch nicht bewertet" (AC-7), nothing of it in a list nobody else has (AC-11),
 * the sentence under the list (AC-12); on an entry "Dafür"/"Dagegen" with the names (AC-6), the history "Kommentare und
 * Änderungen" (AC-8), writing, changing and deleting comments (AC-3, AC-4, EC-4, EC-8), HTML and links (EC-2),
 * "@" with the people of the list (EC-6) and a former account (EC-3). The server's side is
 * `backend/tests/test_mark11.py`.
 */
import { ANNA, BEN, ME } from './lists/fakeServer'
import { makePage, type Page } from './lists/harness'
import type { Person } from './lists/api'

let page: Page

type FakeComment = { id: number; author: Person | null; text: string; created_at: string; edited_at: string | null }
type Store = { votes: Map<number, 1 | -1>; comments: FakeComment[]; events: { id: number; created_at: string }[] }

let stores: Map<number, Store>
let keys: Map<string, number>
let failSend: boolean
let nextId: number

function store(entryId: number): Store {
  if (!stores.has(entryId)) stores.set(entryId, { votes: new Map(), comments: [], events: [] })
  return stores.get(entryId)!
}

const PEOPLE: Record<number, Person> = { [ME.id]: ME, [ANNA.id]: ANNA, [BEN.id]: BEN }

function votesOf(entryId: number) {
  const votes = [...store(entryId).votes.entries()]
  return {
    up: votes.filter(([, value]) => value === 1).length,
    down: votes.filter(([, value]) => value === -1).length,
    mine: store(entryId).votes.get(ME.id) ?? 0,
    up_people: votes.filter(([, value]) => value === 1).map(([id]) => PEOPLE[id] ?? null),
    down_people: votes.filter(([, value]) => value === -1).map(([id]) => PEOPLE[id] ?? null),
  }
}

function commentView(comment: FakeComment, owner: boolean) {
  const mine = comment.author?.id === ME.id
  return { type: 'comment', ...comment, mine, may_edit: mine, may_delete: mine || owner }
}

beforeEach(async () => {
  page = await makePage()
  stores = new Map()
  keys = new Map()
  failSend = false
  nextId = 500
  page.server.extra.unshift((method, path, body) => {
    const input = (body ?? {}) as Record<string, unknown>
    const vote = path.match(/^\/api\/entries\/(\d+)\/vote$/)
    if (vote && method === 'PUT') {
      const id = Number(vote[1])
      const value = input.value as 1 | -1 | 0
      if (value === 0) store(id).votes.delete(ME.id)
      else store(id).votes.set(ME.id, value)
      return [200, votesOf(id)]
    }
    const talk = path.match(/^\/api\/entries\/(\d+)\/talk$/)
    if (talk) {
      const id = Number(talk[1])
      const entry = page.entries.entries.find((each) => each.id === id)!
      const owner = entry.level === 'owner'
      if (!entry.talk) return [200, { shared: false, votes: null, items: [], owner }]
      const items = [
        ...store(id).comments.map((comment) => commentView(comment, owner)),
        ...store(id).events.map((event) => ({ type: 'event', id: event.id, kind: 'change', sentence: { key: 'price_down', values: { old: 1240, new: 1090, percent: -12, currency: '€' } }, created_at: event.created_at })),
      ].sort((a, b) => a.created_at.localeCompare(b.created_at))
      return [200, { shared: true, votes: votesOf(id), items, owner }]
    }
    if (/^\/api\/entries\/\d+\/mentions$/.test(path)) return [200, { people: [{ ...ANNA, handle: 'anna' }, { ...BEN, handle: 'ben' }] }]
    const comments = path.match(/^\/api\/entries\/(\d+)\/comments$/)
    if (comments && method === 'POST') {
      if (failSend) return [503, { detail: { code: 'network' } }]
      const key = String(input.key ?? '')
      const id = Number(comments[1])
      const before = keys.get(key)
      const found = store(id).comments.find((comment) => comment.id === before)
      if (found) return [201, commentView(found, true)]
      const made = { id: nextId++, author: ME, text: String(input.text).trim(), created_at: new Date().toISOString(), edited_at: null }
      store(id).comments.push(made)
      keys.set(key, made.id)
      return [201, commentView(made, true)]
    }
    const one = path.match(/^\/api\/comments\/(\d+)$/)
    if (one) {
      for (const each of stores.values()) {
        const found = each.comments.find((comment) => comment.id === Number(one[1]))
        if (!found) continue
        if (method === 'PATCH') {
          found.text = String(input.text).trim()
          found.edited_at = new Date().toISOString()
          return [200, commentView(found, true)]
        }
        each.comments.splice(each.comments.indexOf(found), 1)
        return [204, null]
      }
      return [404, { detail: { code: 'not_found' } }]
    }
    return null
  })
})

afterEach(() => page.close())

const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const TALK = { up: 0, down: 0, mine: 0 as const, comments: 0 }

function sharedList() {
  return page.server.addList({ name: 'Ferien', shared_with: [{ ...ANNA, level: 'read' }] })
}

describe('MARK-11 the rows of a shared list', () => {
  it('MARK-11 AC-1, AC-2: thumbs with their numbers and the comments; a click votes, a second takes it back', async () => {
    const list = sharedList()
    const entry = page.entries.add({ url: 'https://example.com/haus', listId: list.id, talk: { up: 2, down: 1, mine: 0, comments: 3 } })
    store(entry.id).votes.set(ANNA.id, 1).set(BEN.id, 1).set(7, -1)
    await page.open(`/lists/${list.id}`)
    expect(page.$('row-up')!.textContent).toBe('2')
    expect(page.$('row-down')!.textContent).toBe('1')
    expect(page.$('row-comments')!.textContent).toBe('3')
    expect(page.$('row-talk-line')!.textContent).toBe('2 dafür, 1 dagegen')
    await page.click(page.$('row-vote-up'))
    expect(calls('PUT', `/api/entries/${entry.id}/vote`).map((call) => call.body)).toEqual([{ value: 1 }])
    expect(page.$('row-vote-up')!.getAttribute('aria-pressed')).toBe('true')
    expect(page.$('row-up')!.textContent).toBe('3')
    await page.click(page.$('row-vote-down'))
    expect(page.$('row-vote-down')!.getAttribute('aria-pressed')).toBe('true')
    expect(page.$('row-up')!.textContent).toBe('2')
    expect(page.$('row-down')!.textContent).toBe('2')
    await page.click(page.$('row-vote-down'))
    expect(calls('PUT', `/api/entries/${entry.id}/vote`).map((call) => call.body)).toEqual([{ value: 1 }, { value: -1 }, { value: 0 }])
    expect(page.$('row-vote-down')!.getAttribute('aria-pressed')).toBe('false')
    expect(page.$('row-down')!.textContent).toBe('1')
  })

  it('MARK-11 EC-7: a quick double click ends in the state the server has', async () => {
    const list = sharedList()
    const entry = page.entries.add({ url: 'https://example.com/haus', listId: list.id, talk: TALK })
    await page.open(`/lists/${list.id}`)
    const up = page.$('row-vote-up')!
    up.click()
    up.click()
    await page.settle()
    expect(calls('PUT', `/api/entries/${entry.id}/vote`).map((call) => call.body)).toEqual([{ value: 1 }, { value: 0 }])
    expect(up.getAttribute('aria-pressed')).toBe('false')
    expect(page.$('row-up')!.textContent).toBe('0')
  })

  it('MARK-11 AC-7, AC-12: "Noch nicht bewertet" with its number and the sentence under the list', async () => {
    const list = sharedList()
    page.entries.add({ url: 'https://example.com/a', listId: list.id, talk: { ...TALK, mine: 1 } })
    page.entries.add({ url: 'https://example.com/b', listId: list.id, talk: TALK })
    await page.open(`/lists/${list.id}`)
    expect(page.$('entries-filter-unvoted')!.textContent).toBe('Noch nicht bewertet 1')
    await page.click(page.$('entries-filter-unvoted'))
    expect(page.$$('entry-row').map((row) => row.querySelector('[data-testid="entry-title"]')!.textContent)).toEqual(['https://example.com/b'])
    expect(page.$('talk-shared-note')!.textContent).toBe('Stimmen und Kommentare sehen alle, die die Liste sehen. Gäste über den Link sehen sie nicht.')
  })

  it('MARK-11 AC-11: a list nobody else has: no thumbs, no filter, no sentence', async () => {
    const list = page.server.addList({ name: 'Nur ich' })
    page.entries.add({ url: 'https://example.com/a', listId: list.id, talk: null, votes: 3 })
    await page.open(`/lists/${list.id}`)
    expect(page.$('row-talk')).toBeNull()
    expect(page.$('entry-votes')).toBeNull()
    expect(page.$('entries-filter-unvoted')).toBeNull()
    expect(page.$('talk-shared-note')).toBeNull()
  })
})

describe('MARK-11 an entry of a shared list', () => {
  async function openEntry(level: 'owner' | 'read' = 'owner') {
    const list = level === 'owner' ? sharedList() : page.server.shareIn('Ferien', ANNA, 'read')
    const entry = page.entries.add({ url: 'https://example.com/haus', listId: list.id, talk: TALK })
    return entry
  }

  it('MARK-11 AC-6, AC-8, AC-3: "Dafür"/"Dagegen" with names, comments and changes by time, the hint under the field', async () => {
    const entry = await openEntry()
    store(entry.id).votes.set(ANNA.id, 1).set(BEN.id, 1).set(9, -1)
    store(entry.id).comments.push({ id: 1, author: ANNA, text: 'Zu weit vom Strand', created_at: '2026-12-10T09:00:00Z', edited_at: null })
    store(entry.id).events.push({ id: 77, created_at: '2026-12-11T09:00:00Z' })
    store(entry.id).comments.push({ id: 2, author: null, text: 'Von früher', created_at: '2026-12-12T09:00:00Z', edited_at: null })
    await page.open(`/entries/${entry.id}`)
    expect(page.$('talk-up')!.textContent).toBe('Dafür · 2')
    expect(page.$('talk-down')!.textContent).toBe('Dagegen · 1')
    expect(page.$('talk-up-names')!.textContent).toBe('Dafür: Anna, Ben')
    expect(page.$('talk-down-names')!.textContent).toBe('Dagegen: ehemaliges Konto')
    const history = page.$('talk-history')!
    expect([...history.querySelectorAll('li')].map((row) => row.getAttribute('data-testid'))).toEqual(['talk-comment', 'talk-event', 'talk-comment'])
    expect(page.$('talk-event-sentence')!.textContent!.replace(/\s/g, ' ')).toBe('Preis von 1.240 € auf 1.090 € gefallen (−12 %)')
    expect(page.$('talk-event-view')!.getAttribute('href')).toBe(`/entries/${entry.id}/history?event=77`)
    expect(page.$$('talk-comment-author').map((node) => node.textContent)).toEqual(['Anna', 'ehemaliges Konto'])
    expect(page.$('talk-hint')!.textContent).toBe('Erwähnte bekommen eine Meldung. Alle mit Zugriff sehen den Kommentar.')
    await page.click(page.$('talk-up'))
    expect(calls('PUT', `/api/entries/${entry.id}/vote`).map((call) => call.body)).toEqual([{ value: 1 }])
    expect(page.$('talk-up')!.textContent).toBe('Dafür · 3')
    expect(page.$('talk-up')!.getAttribute('aria-pressed')).toBe('true')
  })

  it('MARK-11 AC-3, AC-10, EC-4: "Lesen" writes a comment; empty or spaces cannot be sent; it shows with name and time', async () => {
    const entry = await openEntry('read')
    await page.open(`/entries/${entry.id}`)
    const send = page.$('talk-send') as HTMLButtonElement
    expect(send.disabled).toBe(true)
    await page.type(page.$('talk-field'), '   ')
    expect(send.disabled).toBe(true)
    await page.type(page.$('talk-field'), '  Schön hier 🏖️\nÄrgerlich nur der Weg  ')
    await page.click(send)
    const posted = calls('POST', `/api/entries/${entry.id}/comments`)
    expect(posted).toHaveLength(1)
    expect((posted[0].body as { text: string }).text).toBe('  Schön hier 🏖️\nÄrgerlich nur der Weg  ')
    expect((page.$('talk-field') as HTMLTextAreaElement).value).toBe('')
    expect(page.$('talk-comment-text')!.textContent).toBe('Schön hier 🏖️\nÄrgerlich nur der Weg')
    expect(page.$('talk-comment-author')!.textContent).toBe('Tester')
    expect(page.$('talk-comment-time')!.textContent).toMatch(/^heute, \d\d:\d\d$/)
  })

  it('MARK-11 EC-8: a send that did not arrive keeps the text; sent again it carries the same key', async () => {
    const entry = await openEntry()
    await page.open(`/entries/${entry.id}`)
    failSend = true
    await page.type(page.$('talk-field'), 'Einmal bitte')
    await page.click(page.$('talk-send'))
    expect((page.$('talk-field') as HTMLTextAreaElement).value).toBe('Einmal bitte')
    expect(page.$('talk-problem')).not.toBeNull()
    failSend = false
    await page.click(page.$('talk-send'))
    const posted = calls('POST', `/api/entries/${entry.id}/comments`).map((call) => (call.body as { key: string }).key)
    expect(posted).toHaveLength(2)
    expect(posted[0]).toBe(posted[1])
    expect(page.$$('talk-comment')).toHaveLength(1)
  })

  it('MARK-11 AC-4: the own comment is changed and deleted; another\'s has no buttons for a reader', async () => {
    const entry = await openEntry()
    store(entry.id).comments.push({ id: 3, author: ME, text: 'Erster Gedanke', created_at: '2026-12-12T08:00:00Z', edited_at: null })
    await page.open(`/entries/${entry.id}`)
    await page.click(page.$('talk-comment-edit'))
    await page.type(page.$('talk-edit-field'), 'Zweiter Gedanke')
    await page.click(page.$('talk-edit-save'))
    expect(calls('PATCH', '/api/comments/3').map((call) => call.body)).toEqual([{ text: 'Zweiter Gedanke' }])
    expect(page.$('talk-comment-text')!.textContent).toBe('Zweiter Gedanke')
    expect(page.$('talk-comment-time')!.textContent).toContain('bearbeitet')
    await page.click(page.$('talk-comment-delete'))
    expect(page.$('talk-delete-dialog')!.textContent).toContain('Kommentar löschen?')
    await page.click([...page.$('talk-delete-dialog')!.querySelectorAll('button')].find((node) => node.textContent === 'Löschen')!)
    expect(calls('DELETE', '/api/comments/3')).toHaveLength(1)
    expect(page.$$('talk-comment')).toHaveLength(0)
    expect(page.$('talk-empty')!.textContent).toBe('Noch keine Kommentare.')
  })

  it('MARK-11 AC-4: a reader sees no "Bearbeiten" or "Löschen" at the comment of another', async () => {
    const entry = await openEntry('read')
    store(entry.id).comments.push({ id: 4, author: BEN, text: 'Von Ben', created_at: '2026-12-12T08:00:00Z', edited_at: null })
    await page.open(`/entries/${entry.id}`)
    expect(page.$('talk-comment-text')!.textContent).toBe('Von Ben')
    expect(page.$('talk-comment-edit')).toBeNull()
    expect(page.$('talk-comment-delete')).toBeNull()
  })

  it('MARK-11 EC-2: HTML stays text, a javascript: link is no link, an https link is', async () => {
    const entry = await openEntry()
    store(entry.id).comments.push({ id: 5, author: ANNA, text: '<img src=x onerror=alert(1)> javascript:alert(1) https://example.com/strand', created_at: '2026-12-12T08:00:00Z', edited_at: null })
    await page.open(`/entries/${entry.id}`)
    const text = page.$('talk-comment-text')!
    expect(text.querySelector('img')).toBeNull()
    expect(text.textContent).toBe('<img src=x onerror=alert(1)> javascript:alert(1) https://example.com/strand')
    expect([...text.querySelectorAll('a')].map((link) => link.getAttribute('href'))).toEqual(['https://example.com/strand'])
    expect(text.querySelector('a')!.getAttribute('rel')).toContain('noopener')
  })

  it('MARK-11 EC-6: "@" suggests only the people of the list and puts the name in', async () => {
    const entry = await openEntry()
    await page.open(`/entries/${entry.id}`)
    const field = page.$('talk-field') as HTMLTextAreaElement
    field.focus()
    await page.settle()
    await page.type(field, 'Schau mal @a')
    expect(page.$$('talk-mention-name').map((node) => node.textContent)).toEqual(['Anna'])
    await page.click(page.$('talk-mention'))
    expect(field.value).toBe('Schau mal @Anna ')
    expect(page.$('talk-mentions')).toBeNull()
  })

  it('MARK-11 AC-11: an entry of a list nobody else has shows neither votes nor comments', async () => {
    const list = page.server.addList({ name: 'Nur ich' })
    const entry = page.entries.add({ url: 'https://example.com/a', listId: list.id, talk: null })
    await page.open(`/entries/${entry.id}`)
    expect(page.$('talk-votes')).toBeNull()
    expect(page.$('talk-history')).toBeNull()
    expect(calls('GET', `/api/entries/${entry.id}/talk`)).toHaveLength(0)
  })
})
