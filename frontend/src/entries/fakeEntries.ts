/**
 * The entries' part of the stand-in server (`lists/fakeServer.ts`) for the page's tests (`mark3.test.tsx`): answers
 * `/api/entries…` and `/api/tags` as `routers/entries.py` does, in short. Only for tests.
 */
import type { FakeServer } from '../lists/fakeServer'
import { ME } from '../lists/fakeServer'
import type { Person } from '../lists/api'
import type { Entry, EntryDetail, Filter, Preview } from './api'

export type FakeEntry = Entry & { deleted_at: string | null; deleted_by: Person | null; pinned_at?: string | null }

function keyOf(url: string): string {
  const parts = new URL(url.trim())
  for (const name of [...parts.searchParams.keys()]) if (name.toLowerCase().startsWith('utm_')) parts.searchParams.delete(name)
  parts.hash = ''
  return parts.toString().toLowerCase()
}

export class FakeEntries {
  entries: FakeEntry[] = []
  previews = new Map<string, Partial<Preview>>()
  tags: string[] = []
  private keys = new Map<string, number>()
  private bulkAnswers = new Map<string, unknown>()
  /** The lists' own order (MARK-28), smallest first; new ones on top. */
  positions = new Map<number, number>()

  private top(listId: number): number {
    const places = this.entries.filter((each) => each.list.id === listId && each.deleted_at === null).map((each) => this.positions.get(each.id) ?? 0)
    return places.length ? Math.min(...places) - 1 : 0
  }

  /** In the list's own order (MARK-28), as `services/order.py`. */
  ordered(listId: number): FakeEntry[] {
    return this.visible()
      .filter((entry) => entry.list.id === listId)
      .sort((a, b) => (this.positions.get(a.id) ?? 0) - (this.positions.get(b.id) ?? 0) || b.id - a.id)
  }

  private place(input: Record<string, unknown>): [number, unknown] {
    const listId = Number(input.list_id)
    const list = this.server.lists.find((each) => each.id === listId)
    if (!list) return [404, { detail: { code: 'not_found' } }]
    if (list.level === 'read') return [403, { detail: { code: 'read_only' } }]
    const ids = (input.ids as number[]) ?? []
    const all = this.ordered(listId).map((entry) => entry.id)
    const moving = all.filter((id) => ids.includes(id))
    if (!moving.length) return [404, { detail: { code: 'not_found' } }]
    const rest = all.filter((id) => !ids.includes(id))
    const after = input.after === 'end' ? (rest.at(-1) ?? null) : (input.after as number | null)
    if (after !== null && !rest.includes(after)) return [422, { detail: { code: 'invalid_input' } }]
    const at = after === null ? 0 : rest.indexOf(after) + 1
    ;[...rest.slice(0, at), ...moving, ...rest.slice(at)].forEach((id, index) => this.positions.set(id, index))
    return [200, { moved: moving }]
  }

  constructor(private server: FakeServer) {
    server.extra.push((method, path, body, query) => this.answer(method, path, body, query))
  }

  add(partial: Partial<FakeEntry> & { url: string; listId: number }): FakeEntry {
    const list = this.server.lists.find((each) => each.id === partial.listId)!
    const now = new Date().toISOString()
    const position = this.top(list.id)
    const entry: FakeEntry = {
      id: partial.id ?? this.server.nextId++,
      list: { id: list.id, name: list.name, inbox: list.inbox, color: list.color, symbol: list.symbol },
      level: list.level,
      url: partial.url,
      host: new URL(partial.url).hostname.replace(/^www\./, ''),
      title: partial.title ?? partial.url,
      own_title: partial.own_title ?? null,
      page_title: partial.page_title ?? '',
      description: '',
      image_url: '',
      note: partial.note ?? '',
      tags: partial.tags ?? [],
      color: partial.color ?? '',
      symbol: partial.symbol ?? '',
      fetch_state: partial.fetch_state ?? 'ok',
      added_by: partial.added_by === undefined ? ME : partial.added_by,
      created_at: partial.created_at ?? now,
      updated_at: now,
      follows_default: true,
      watchers: partial.watchers ?? list.watch_defaults,
      price: partial.price ?? null,
      price_text: '',
      votes: partial.votes ?? null,
      dead: partial.dead ?? false,
      last_change: partial.last_change ?? '',
      last_change_at: partial.last_change_at ?? null,
      changed: partial.changed ?? false,
      deleted_at: null,
      deleted_by: null,
      ...(partial.talk !== undefined ? { talk: partial.talk } : {}),
    }
    this.entries.push(entry)
    this.positions.set(entry.id, position)
    return entry
  }

  shown(entry: FakeEntry): EntryDetail {
    const { deleted_at: _at, deleted_by: _by, pinned_at: pinnedAt, ...row } = entry
    void _at
    void _by
    if (pinnedAt !== undefined) row.pinned = !!pinnedAt
    const also = this.entries
      .filter((other) => other.id !== entry.id && other.deleted_at === null && entry.url !== '' && other.url !== '' && keyOf(other.url) === keyOf(entry.url))
      .map((other) => ({ entry_id: other.id, list: other.list }))
    const list = this.server.lists.find((each) => each.id === entry.list.id)
    return { ...row, also_in: also, list_watch_defaults: list?.watch_defaults ?? [] }
  }

  private visible(): FakeEntry[] {
    const ids = new Set(this.server.lists.filter((list) => list.deleted_at === null).map((list) => list.id))
    return this.entries.filter((entry) => entry.deleted_at === null && ids.has(entry.list.id))
  }

  private duplicate(listId: number, url: string) {
    const found = this.visible().find((entry) => entry.list.id === listId && keyOf(entry.url) === keyOf(url))
    if (!found) return null
    return { id: found.id, title: found.title, list_id: listId, list_name: found.list.name, list_inbox: found.list.inbox, added_by: found.added_by, created_at: found.created_at }
  }

  /** MARK-19 as `services/bulk.py`, in short: each entry on its own, skipped ones with their reason. */
  private bulk(input: Record<string, unknown>): [number, unknown] {
    const key = String(input.key ?? '')
    if (key && this.bulkAnswers.has(key)) return [200, this.bulkAnswers.get(key)]
    const action = String(input.action)
    const ids = (input.ids as number[]) ?? []
    const target = this.server.lists.find((list) => list.id === Number(input.target))
    if (action === 'move' && (!target || target.level === 'read')) return [403, { detail: { code: 'read_only' } }]
    const done: number[] = []
    const skipped: Record<string, number[]> = {}
    const skip = (reason: string, id: number) => (skipped[reason] ??= []).push(id)
    for (const id of ids) {
      const entry = this.entries.find((each) => each.id === id)
      if (!entry) {
        skip('gone', id)
        continue
      }
      if (action === 'restore') {
        if (entry.deleted_at === null) skip('gone', id)
        else if (this.duplicate(entry.list.id, entry.url)) skip('duplicate', id)
        else {
          entry.deleted_at = null
          done.push(id)
        }
        continue
      }
      if (entry.deleted_at !== null) skip('gone', id)
      else if (entry.level === 'read') skip('read_only', id)
      else if (action === 'move' && entry.level !== 'owner') skip('not_own', id)
      else if (action === 'move' && (entry.list.id === target!.id || this.duplicate(target!.id, entry.url))) skip('in_target', id)
      else if (action === 'tags' && input.mode !== 'replace' && new Set([...entry.tags, ...(input.tags as string[])].map((tag) => tag.toLowerCase())).size > 30) skip('too_many_tags', id)
      else if (action === 'archive' && entry.fetch_state === 'local') skip('home_network', id)
      else {
        if (action === 'move') {
          this.positions.set(id, this.top(target!.id))
          entry.list = { id: target!.id, name: target!.name, inbox: target!.inbox, color: target!.color, symbol: target!.symbol }
          entry.level = target!.level
        } else if (action === 'tags') {
          const given = input.tags as string[]
          entry.tags = input.mode === 'replace' ? [...given] : [...entry.tags, ...given.filter((tag) => !entry.tags.some((each) => each.toLowerCase() === tag.toLowerCase()))]
        } else if (action === 'trash') {
          entry.deleted_at = new Date().toISOString()
          entry.deleted_by = ME
        } else if (action === 'look') {
          if (typeof input.color === 'string') entry.color = input.color
          if (typeof input.symbol === 'string') entry.symbol = input.symbol
        }
        done.push(id)
      }
    }
    const answer = { action, done: done.length, ids: done, skipped }
    if (key) this.bulkAnswers.set(key, answer)
    return [200, answer]
  }

  answer(method: string, path: string, body: unknown, query: URLSearchParams): [number, unknown] | null {
    const input = (body ?? {}) as Record<string, unknown>
    const bad: [number, unknown] = [422, { detail: { code: 'not_web_address' } }]
    if (path === '/api/tags') {
      const typed = (query.get('q') ?? '').toLowerCase()
      return [200, this.tags.filter((tag) => tag.toLowerCase().startsWith(typed))]
    }
    if (path === '/api/entries/preview' && method === 'POST') {
      const url = String(input.url ?? '').trim()
      if (!/^https?:\/\/\S+$/.test(url)) return bad
      const list = input.list_id as number | null
      return [200, { url, host: new URL(url).hostname, state: 'ok', title: '', description: '', image_url: '', ...this.previews.get(url), duplicate: list ? this.duplicate(list, url) : null }]
    }
    if ((path === '/api/entries' || path === '/api/entries/ids') && method === 'GET') {
      const listId = query.get('list_id')
      let found = this.visible().filter((entry) => !listId || entry.list.id === Number(listId))
      const q = (query.get('q') ?? '').toLowerCase()
      if (q) found = found.filter((entry) => `${entry.title} ${entry.url} ${entry.note} ${entry.tags.join(' ')}`.toLowerCase().includes(q))
      const tag = (query.get('tag') ?? '').toLowerCase()
      if (tag) found = found.filter((entry) => entry.tags.some((each) => each.toLowerCase() === tag))
      const tests: Partial<Record<Filter, (entry: FakeEntry) => boolean>> = { all: () => true, pinned: (entry) => !!entry.pinned_at, changed: (entry) => entry.changed, watched: (entry) => entry.watchers.length > 0, dead: (entry) => entry.dead }
      if (found.some((entry) => entry.talk)) tests.unvoted = (entry) => !!entry.talk && entry.talk.mine === 0
      const counts = Object.fromEntries(Object.entries(tests).map(([name, test]) => [name, found.filter(test).length]))
      found = found.filter(tests[(query.get('filter') ?? 'all') as Filter] ?? (() => true))
      if (query.get('sort') === 'custom' && listId) {
        const place = new Map(this.ordered(Number(listId)).map((entry, index) => [entry.id, index]))
        found.sort((a, b) => (place.get(a.id) ?? 0) - (place.get(b.id) ?? 0))
      } else found.sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
      if (path === '/api/entries/ids') return [200, { ids: found.slice(0, 1000).map((entry) => entry.id), more: found.length > 1000 }]
      const offset = Number(query.get('cursor') ?? 0)
      const limit = Number(query.get('limit') ?? 50)
      const page = found.slice(offset, offset + limit)
      return [200, { items: page.map((entry) => this.shown(entry)), counts, next: offset + limit < found.length ? String(offset + limit) : null }]
    }
    if (path === '/api/entries' && method === 'POST') {
      const key = String(input.key ?? '')
      if (key && this.keys.has(key)) return [201, this.shown(this.entries.find((entry) => entry.id === this.keys.get(key))!)]
      const url = String(input.url ?? '').trim()
      if (!/^https?:\/\/\S+$/.test(url)) return bad
      const listId = Number(input.list_id ?? this.server.inbox.id)
      const list = this.server.lists.find((each) => each.id === listId)!
      if (list.level === 'read') return [403, { detail: { code: 'read_only' } }]
      const duplicate = this.duplicate(listId, url)
      if (duplicate) return [409, { detail: { code: 'duplicate', entry: duplicate } }]
      const page = this.previews.get(url)
      const made = this.add({ url, listId, title: (input.title as string) ?? page?.title ?? url, own_title: (input.title as string) ?? null, note: String(input.note ?? ''), tags: (input.tags as string[]) ?? [] })
      if (key) this.keys.set(key, made.id)
      return [201, this.shown(made)]
    }
    if (path === '/api/entries/bulk' && method === 'POST') return this.bulk(input)
    if (path === '/api/entries/order' && method === 'POST') return this.place(input)
    if (path === '/api/entries/trash' && method === 'GET') {
      const rows = this.entries
        .filter((entry) => entry.deleted_at !== null && entry.level !== 'read')
        .map((entry) => ({ ...this.shown(entry), deleted_at: entry.deleted_at, deleted_by: entry.deleted_by, until: new Date(Date.parse(entry.deleted_at!) + 30 * 86_400_000).toISOString() }))
      return [200, rows]
    }
    const one = path.match(/^\/api\/entries\/(\d+)(\/[a-z]+)?$/)
    if (!one) return null
    const entry = this.entries.find((each) => each.id === Number(one[1]))
    if (!entry) return [404, { detail: { code: 'not_found' } }]
    const rest = one[2] ?? ''
    if (rest === '/restore' && method === 'POST') {
      entry.deleted_at = null
      return [200, this.shown(entry)]
    }
    if (entry.deleted_at !== null) return [404, { detail: { code: 'entry_gone' } }]
    if (rest === '' && method === 'GET') return [200, this.shown(entry)]
    if (rest === '/pin' && (method === 'PUT' || method === 'DELETE')) {
      entry.pinned_at = method === 'PUT' ? (entry.pinned_at ?? new Date().toISOString()) : null
      return [200, { pinned: method === 'PUT' }]
    }
    if (entry.level === 'read' && (method === 'PATCH' || method === 'DELETE')) return [403, { detail: { code: 'read_only' } }]
    if (rest === '' && method === 'PATCH') {
      if (input.title !== undefined) {
        entry.own_title = String(input.title) || null
        entry.title = entry.own_title ?? entry.page_title ?? entry.url
      }
      if (input.note !== undefined) entry.note = String(input.note)
      if (input.tags !== undefined) entry.tags = input.tags as string[]
      if (input.color !== undefined) entry.color = String(input.color)
      if (input.symbol !== undefined) entry.symbol = String(input.symbol)
      return [200, this.shown(entry)]
    }
    if (rest === '' && method === 'DELETE') {
      entry.deleted_at = new Date().toISOString()
      entry.deleted_by = ME
      return [204, null]
    }
    const target = this.server.lists.find((list) => list.id === Number(input.list_id))
    if (rest === '/move' && method === 'POST' && target) {
      if (entry.level !== 'owner') return [403, { detail: { code: 'owner_only' } }]
      entry.list = { id: target.id, name: target.name, inbox: target.inbox, color: target.color, symbol: target.symbol }
      entry.level = target.level
      return [200, this.shown(entry)]
    }
    if (rest === '/copy' && method === 'POST' && target) {
      const made = this.add({ url: entry.url, listId: target.id, title: entry.title, note: entry.note, tags: entry.tags, color: entry.color, symbol: entry.symbol })
      return [201, this.shown(made)]
    }
    return null
  }
}
