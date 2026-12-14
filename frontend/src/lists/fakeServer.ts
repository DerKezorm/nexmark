/**
 * A small stand-in for the server in the page's tests of the lists (`mark2.test.tsx` and later): the frame's answers
 * (setup, me, methods, languages), the lists as `routers/lists.py` answers them, and every request in `calls`. Later
 * features answer their own paths through `extra`. Only for tests; nothing of the app imports it.
 */
import type { Every, ListRow, Person, TrashedList, View, WatchSpec } from './api'

export type Call = { method: string; path: string; body: unknown; headers: Record<string, string> }
export type Answer = [number, unknown] | null

export const ME: Person = { id: 1, name: 'Tester', avatar: null }
export const ANNA: Person = { id: 2, name: 'Anna', avatar: null }
export const BEN: Person = { id: 3, name: 'Ben', avatar: null }

type FakeList = ListRow & { deleted_at: string | null; position: number | null; trashed_with?: number | null }

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

export class FakeServer {
  lists: FakeList[] = []
  calls: Call[] = []
  /** The signed-in account's role (`operator` for the server's pages, MARK-18). */
  role: 'member' | 'operator' = 'member'
  allEntries = 0
  allowed: Every[] = ['15m', '1h', '6h', '1d', '7d']
  /** Answers the next request to a path with this problem instead (`{status, code}`), once. */
  failures = new Map<string, { status: number; code: string; values?: Record<string, unknown> }>()
  /** Requests to these paths never answer (a click while one is under way). */
  hold = new Set<string>()
  /** Requests to these paths fail as a lost connection would, once. */
  drops = new Set<string>()
  /** Answers of later features: tried before the lists' own. */
  extra: ((method: string, path: string, body: unknown, query: URLSearchParams) => Answer)[] = []
  query = new URLSearchParams()
  nextId = 100
  private keys = new Map<string, number>()

  constructor() {
    this.addList({ name: '', inbox: true, symbol: 'inbox', color: 'grey' })
  }

  get inbox(): FakeList {
    return this.lists.find((list) => list.inbox)!
  }

  addList(partial: Partial<FakeList> & { name: string }): FakeList {
    const now = new Date().toISOString()
    const list: FakeList = {
      id: partial.id ?? this.nextId++,
      name: partial.name,
      inbox: partial.inbox ?? false,
      color: partial.color ?? 'blue',
      symbol: partial.symbol ?? 'bookmark',
      level: partial.level ?? 'owner',
      owner: partial.owner ?? ME,
      default_view: partial.default_view ?? 'rows',
      own_view: partial.own_view ?? '',
      view: partial.view ?? (partial.own_view || partial.default_view || 'rows'),
      watch_defaults: partial.watch_defaults ?? [],
      shared_with: partial.shared_with ?? [],
      entries: partial.entries ?? 0,
      unseen: partial.unseen ?? 0,
      created_at: now,
      updated_at: now,
      deleted_at: null,
      position: null,
      parent_id: partial.parent_id ?? null,
    }
    this.lists.push(list)
    return list
  }

  /** The own lists above, the top one first (MARK-22). */
  above(list: FakeList): FakeList[] {
    const out: FakeList[] = []
    let at = list.parent_id
    while (at != null) {
      const found = this.lists.find((each) => each.id === at && each.deleted_at === null && each.level === 'owner')
      if (!found || out.includes(found)) break
      out.unshift(found)
      at = found.parent_id
    }
    return out
  }

  private shown(list: FakeList): ListRow {
    const { deleted_at: _deleted, position: _position, trashed_with: _with, ...row } = list
    void _deleted
    void _position
    void _with
    const own = list.level === 'owner'
    const above = own ? this.above(list) : []
    return { ...row, view: (row.own_view || row.default_view) as View, parent_id: own && above.length ? list.parent_id : null, path: above.map((each) => each.name) }
  }

  private sorted(rows: FakeList[]): FakeList[] {
    return rows.sort((a, b) => Number(b.inbox) - Number(a.inbox) || (a.position ?? 1e9) - (b.position ?? 1e9) || a.id - b.id)
  }

  private section(own: boolean): FakeList[] {
    const rows = this.sorted(this.lists.filter((list) => list.deleted_at === null && (list.level === 'owner') === own))
    if (!own) return rows
    // As the tree reads (the server's `_tree_sorted`): each list followed by the lists below it.
    const out: FakeList[] = []
    const walk = (parent: number | null) => {
      for (const list of rows.filter((row) => (this.above(row).at(-1)?.id ?? null) === parent)) {
        if (out.includes(list)) continue
        out.push(list)
        walk(list.id)
      }
    }
    walk(null)
    return out
  }

  /** The list and the alive lists below it. */
  branch(id: number): FakeList[] {
    const out: FakeList[] = []
    const walk = (at: number) => {
      const list = this.lists.find((each) => each.id === at)
      if (!list || out.includes(list)) return
      out.push(list)
      for (const child of this.lists.filter((each) => each.parent_id === at && each.deleted_at === null)) walk(child.id)
    }
    walk(id)
    return out
  }

  listing() {
    return {
      own: this.section(true).map((list) => this.shown(list)),
      shared: this.section(false).map((list) => this.shown(list)),
      all_entries: this.allEntries,
      trash: this.lists.filter((list) => list.deleted_at !== null).length,
      allowed_every: this.allowed,
    }
  }

  private find(id: number): FakeList | Answer {
    const list = this.lists.find((each) => each.id === id)
    if (!list) return [404, { detail: { code: 'not_found' } }]
    if (list.deleted_at !== null) return [404, { detail: { code: 'list_gone' } }]
    return list
  }

  answer(method: string, path: string, body: unknown): Answer {
    for (const extra of this.extra) {
      const found = extra(method, path, body, this.query)
      if (found) return found
    }
    const input = (body ?? {}) as Record<string, unknown>
    if (path === '/api/lists' && method === 'GET') return [200, this.listing()]
    if (path === '/api/lists' && method === 'POST') {
      const key = String(input.key ?? '')
      if (key && this.keys.has(key)) return [200, this.shown(this.lists.find((list) => list.id === this.keys.get(key))!)]
      const name = String(input.name ?? '').trim()
      if (!name) return [422, { detail: { code: 'name_required' } }]
      const made = this.addList({ name, color: String(input.color), symbol: String(input.symbol), watch_defaults: (input.watch_defaults as WatchSpec[]) ?? [], parent_id: (input.parent_id as number | undefined) ?? null })
      if (key) this.keys.set(key, made.id)
      return [200, this.shown(made)]
    }
    if (path === '/api/lists/order' && method === 'PUT') {
      const ids = input.ids as number[]
      ids.forEach((id, index) => {
        const list = this.lists.find((each) => each.id === id)
        if (list) list.position = index
      })
      return [204, null]
    }
    if (path === '/api/lists/trash' && method === 'GET') {
      const rows: TrashedList[] = this.lists
        .filter((list) => list.deleted_at !== null && list.level === 'owner')
        .filter((list) => !list.trashed_with)
        .map((list) => ({ id: list.id, name: list.name, color: list.color, symbol: list.symbol, deleted_at: list.deleted_at!, until: new Date(Date.parse(list.deleted_at!) + 30 * 86_400_000).toISOString(), entries: list.entries, sublists: this.lists.filter((each) => each.trashed_with === list.id).length }))
      return [200, rows]
    }
    const restore = path.match(/^\/api\/lists\/trash\/(\d+)\/restore$/)
    if (restore && method === 'POST') {
      const list = this.lists.find((each) => each.id === Number(restore[1]))
      if (!list || list.deleted_at === null || list.trashed_with) return [404, { detail: { code: 'not_found' } }]
      list.deleted_at = null
      for (const child of this.lists.filter((each) => each.trashed_with === list.id)) {
        child.deleted_at = null
        child.trashed_with = null
      }
      return [200, this.shown(list)]
    }
    const one = path.match(/^\/api\/lists\/(\d+)(\/[a-z-]+)?$/)
    if (one) {
      const found = this.find(Number(one[1]))
      if (Array.isArray(found) || found === null) return found
      const list = found
      const rest = one[2] ?? ''
      if (rest === '' && method === 'GET') return [200, this.shown(list)]
      if (rest === '' && method === 'PATCH') {
        if (list.level !== 'owner') return [403, { detail: { code: 'owner_only' } }]
        if (input.name !== undefined && list.inbox) return [409, { detail: { code: 'inbox_fixed' } }]
        for (const field of ['name', 'color', 'symbol', 'default_view'] as const) if (input[field] !== undefined) Object.assign(list, { [field]: input[field] })
        list.updated_at = new Date(Date.now() + this.nextId++).toISOString()
        return [200, this.shown(list)]
      }
      if (rest === '' && method === 'DELETE') {
        if (list.level !== 'owner') return [403, { detail: { code: 'owner_only' } }]
        if (list.inbox) return [409, { detail: { code: 'inbox_fixed' } }]
        const now = new Date().toISOString()
        for (const each of this.branch(list.id)) {
          each.deleted_at = now
          each.trashed_with = each.id === list.id ? null : list.id
        }
        return [204, null]
      }
      if (rest === '/parent' && method === 'PUT') {
        // MARK-22 AC-3, AC-4, EC-1 to EC-3 as `services/lists.py` `set_parent`.
        if (list.level !== 'owner') return [403, { detail: { code: 'owner_only' } }]
        const parent = (input.parent as number | null | undefined) ?? null
        const target = parent === null ? null : this.lists.find((each) => each.id === parent && each.deleted_at === null && each.level === 'owner')
        if (parent !== null && !target) return [404, { detail: { code: 'not_found' } }]
        if (list.inbox || target?.inbox) return [409, { detail: { code: 'inbox_fixed' } }]
        if (target && this.branch(list.id).includes(target)) return [409, { detail: { code: 'parent_loop' } }]
        const height = (at: FakeList): number => 1 + Math.max(0, ...this.lists.filter((each) => each.parent_id === at.id && each.deleted_at === null).map(height))
        if (target && this.above(target).length + 1 + height(list) > 5) return [409, { detail: { code: 'too_deep', most: 5 } }]
        list.parent_id = parent
        const siblings = this.sorted(this.lists.filter((each) => each.deleted_at === null && each.level === 'owner' && !each.inbox && each.id !== list.id && (this.above(each).at(-1)?.id ?? null) === parent))
        const before = input.before as number | undefined
        const at = before !== undefined ? siblings.findIndex((each) => each.id === before) : -1
        siblings.splice(at < 0 ? siblings.length : at, 0, list)
        siblings.forEach((each, index) => (each.position = index))
        return [200, this.shown(list)]
      }
      if (rest === '/view' && method === 'PUT') {
        list.own_view = input.view as View | ''
        return [200, this.shown(list)]
      }
      if (rest === '/watch-defaults' && method === 'PUT') {
        if (list.level === 'read') return [403, { detail: { code: 'read_only' } }]
        list.watch_defaults = input.watch_defaults as WatchSpec[]
        list.updated_at = new Date(Date.now() + this.nextId++).toISOString()
        return [200, this.shown(list)]
      }
    }
    return null
  }

  /** A list shared with the signed-in account by `owner`, with `level`. Who else has it is the owner's to see
   * (MARK-10 AC-9): the others stay out of the answer. */
  shareIn(name: string, owner: Person, level: 'edit' | 'read'): FakeList {
    return this.addList({ name, owner, level, shared_with: [] })
  }

  fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input), 'http://localhost')
    const method = init?.method ?? 'GET'
    let body: unknown
    try {
      body = init?.body ? JSON.parse(String(init.body)) : null
    } catch {
      body = null
    }
    this.query = url.searchParams
    this.calls.push({ method, path: url.pathname, body, headers: Object.fromEntries(new Headers(init?.headers).entries()) })
    if (this.hold.has(`${method} ${url.pathname}`)) return new Promise<Response>(() => undefined)
    if (this.drops.delete(`${method} ${url.pathname}`)) throw new TypeError('Failed to fetch')
    const failure = this.failures.get(`${method} ${url.pathname}`)
    if (failure) {
      this.failures.delete(`${method} ${url.pathname}`)
      return json(failure.status, { detail: { code: failure.code, ...failure.values } })
    }
    const frame: Record<string, unknown> = {
      '/api/setup': { needs_setup: false, signed_in: true, code_required: true, version: '0.1.0', min_password: 12 },
      '/api/auth/me': {
        id: 1, name: 'tester', display_name: 'Tester', email: 'tester@example.com', email_confirmed: true, sign_in: 'password', language: 'de',
        two_factor: false, two_factor_recovery_left: 0, version: '0.1.0', whats_new_seen: '0.1.0', theme: 'system', role: this.role,
      },
      '/api/auth/methods': { password: true, providers: [], passkeys: false },
      '/api/locales': [
        { code: 'de', name: 'Deutsch', keys: 0, built_in: true, own: false },
        { code: 'en', name: 'English', keys: 0, built_in: true, own: false },
      ],
    }
    if (url.pathname in frame) return json(200, frame[url.pathname])
    const found = this.answer(method, url.pathname, body)
    if (found) return found[0] === 204 ? new Response(null, { status: 204 }) : json(found[0], found[1])
    return json(200, [])
  }
}
