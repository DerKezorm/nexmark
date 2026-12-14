/**
 * The watchers' part of the stand-in server (MARK-5) for the page's tests: answers the watchers of an entry, the
 * price of a page or a part, the blocks of a screenshot and a list's watchers, as `routers/watchers.py` does, in
 * short. Only for tests.
 */
import type { FakeEntries } from '../entries/fakeEntries'
import type { FakeServer } from '../lists/fakeServer'
import type { Box, FoundPrice, FullSpec, Watcher } from './api'

export class FakeWatchers {
  pagePrice: FoundPrice | null = null
  textPrice: FoundPrice | null = null
  /** The price in an area of the newest version, per selector; a selector not in it is unknown to the version. */
  areaPrices: Record<string, FoundPrice | null> = {}
  boxes: Box[] = []
  size: [number, number] = [1280, 2400]
  fileOnly = false
  private nextId = 5000

  constructor(
    private server: FakeServer,
    private entries: FakeEntries,
  ) {
    server.extra.push((method, path, body, query) => this.answer(method, path, body, query))
  }

  /** A watcher at an entry, shown on its row and its page. */
  add(entryId: number, spec: FullSpec, partial: Partial<Watcher> = {}): Watcher {
    const watcher: Watcher = {
      id: this.nextId++,
      spec,
      state: 'watching',
      found_price: null,
      last_check_at: null,
      last_result: null,
      last_ok: true,
      next_check_at: '2026-12-12T18:00:00Z',
      blocks: 0,
      blocked_status: null,
      daily: false,
      paused: false,
      paused_at: null,
      paused_by: null,
      last_event_at: null,
      last_sentence: null,
      ...partial,
    }
    const entry = this.entries.entries.find((each) => each.id === entryId)!
    entry.watch_states = [...(entry.watch_states ?? []), watcher]
    entry.watchers = entry.watch_states.map((each) => each.spec)
    return watcher
  }

  private overview(entryId: number) {
    const entry = this.entries.entries.find((each) => each.id === entryId)!
    const list = this.server.lists.find((each) => each.id === entry.list.id)!
    return {
      entry_id: entry.id,
      level: entry.level,
      follows_default: entry.follows_default,
      list: { id: list.id, name: list.name, inbox: list.inbox },
      list_defaults: list.watch_defaults,
      allowed_every: this.server.allowed,
      file_only: this.fileOnly,
      watchers: entry.watch_states ?? [],
    }
  }

  private answer(method: string, path: string, body: unknown, query?: URLSearchParams): [number, unknown] | null {
    const input = (body ?? {}) as Record<string, unknown>
    if (path === '/api/watch/price' && method === 'POST') return [200, { price: this.textPrice }]
    const ofList = path.match(/^\/api\/lists\/(\d+)\/watchers$/)
    if (ofList && method === 'GET') {
      const list = this.server.lists.find((each) => each.id === Number(ofList[1]))!
      const rows = this.entries.entries.filter((entry) => entry.list.id === list.id && entry.deleted_at === null)
      const following = rows.filter((entry) => entry.follows_default).length
      return [200, { defaults: list.watch_defaults, total: rows.length, following, own: rows.length - following, entries: rows.map((entry) => ({ id: entry.id, title: entry.title, host: entry.host, follows_default: entry.follows_default, watchers: entry.watchers })) }]
    }
    const boxes = path.match(/^\/api\/entries\/(\d+)\/versions\/(\d+)\/boxes$/)
    if (boxes) return [200, { size: this.size, boxes: this.boxes }]
    const match = path.match(/^\/api\/entries\/(\d+)\/(watchers|price)(?:\/(default|\d+))?(?:\/(check|pause|resume))?$/)
    if (!match) return null
    const entryId = Number(match[1])
    const entry = this.entries.entries.find((each) => each.id === entryId)
    if (!entry) return [404, { detail: { code: 'not_found' } }]
    if (match[2] === 'price') {
      const selector = query?.get('selector')
      if (!selector) return [200, { price: this.pagePrice }]
      return [200, { price: this.areaPrices[selector] ?? null, known: selector in this.areaPrices }]
    }
    if (method !== 'GET' && entry.level === 'read') return [403, { detail: { code: 'read_only' } }]
    const rows = entry.watch_states ?? []
    if (!match[3]) {
      if (method === 'GET') return [200, this.overview(entryId)]
      if (method === 'POST') {
        if (rows.length >= 10) return [422, { detail: { code: 'too_many_watchers' } }]
        this.add(entryId, input as FullSpec)
        entry.follows_default = false
        return [200, this.overview(entryId)]
      }
      return null
    }
    if (match[3] === 'default' && method === 'POST') {
      entry.follows_default = true
      return [200, this.overview(entryId)]
    }
    const row = rows.find((each) => each.id === Number(match[3]))
    if (!row) return [404, { detail: { code: 'not_found' } }]
    if (match[4] === 'check') return [200, { ...this.overview(entryId), asked: true }]
    if (match[4] === 'pause') {
      Object.assign(row, { paused: true, paused_at: '2026-12-12T10:00:00Z', paused_by: { id: 1, name: 'Anna', avatar: null } })
      return [200, this.overview(entryId)]
    }
    if (match[4] === 'resume') {
      Object.assign(row, { paused: false, paused_at: null, paused_by: null })
      return [200, this.overview(entryId)]
    }
    if (method === 'PATCH') {
      const spec: Record<string, unknown> = { ...row.spec }
      for (const [key, value] of Object.entries(input)) {
        if (value === null) delete spec[key]
        else spec[key] = value
      }
      row.spec = spec as FullSpec
      entry.follows_default = false
      entry.watchers = rows.map((each) => each.spec)
      return [200, this.overview(entryId)]
    }
    if (method === 'DELETE') {
      entry.watch_states = rows.filter((each) => each !== row)
      entry.watchers = entry.watch_states.map((each) => each.spec)
      entry.follows_default = false
      return [200, this.overview(entryId)]
    }
    return null
  }
}
