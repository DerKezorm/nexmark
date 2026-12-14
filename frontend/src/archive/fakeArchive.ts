/**
 * The archive's part of the stand-in server (MARK-4) for the page's tests: answers the versions, "Jetzt archivieren"
 * and "Fassungen aufbewahren" of an entry and of a list, as `routers/archive.py` does, in short. Only for tests.
 */
import type { FakeEntries } from '../entries/fakeEntries'
import type { Keep } from '../entries/api'
import type { FakeServer } from '../lists/fakeServer'
import type { Version } from './api'

const LIMITS: Record<Keep, number | null> = { all: null, '50': 50, '10': 10 }

export class FakeArchive {
  versions = new Map<number, Version[]>()
  keepServer = 'all'
  private nextId = 1000

  constructor(
    private server: FakeServer,
    private entries: FakeEntries,
  ) {
    server.extra.push((method, path, body, query) => this.answer(method, path, body, query))
  }

  add(entryId: number, partial: Partial<Version> = {}): Version {
    const version: Version = {
      id: this.nextId++,
      created_at: new Date().toISOString(),
      reason: 'first',
      kind: 'page',
      title: '',
      final_url: '',
      via_browser: false,
      shot: true,
      shot_cut: false,
      shot_width: 1280,
      shot_height: 2400,
      shot_missing: '',
      file: false,
      file_type: '',
      file_bytes: 0,
      text_length: 100,
      text_dropped: false,
      shot_dropped: false,
      watcher_id: null,
      sentence: null,
      ...partial,
    }
    const list = this.versions.get(entryId) ?? []
    list.unshift(version)
    this.versions.set(entryId, list)
    const entry = this.entries.entries.find((each) => each.id === entryId)
    if (entry) {
      entry.versions = list.length
      entry.archive_state = 'ok'
    }
    return version
  }

  private surplus(entryId: number, keep: Keep): number {
    const limit = LIMITS[keep]
    const count = this.versions.get(entryId)?.length ?? 0
    return limit === null ? 0 : Math.max(0, count - limit)
  }

  private answer(method: string, path: string, body: unknown, query: URLSearchParams): [number, unknown] | null {
    const input = (body ?? {}) as Record<string, unknown>
    const listKeep = path.match(/^\/api\/lists\/(\d+)\/keep$/)
    if (listKeep && method === 'PUT') {
      const list = this.server.lists.find((each) => each.id === Number(listKeep[1]))
      if (!list) return [404, { detail: { code: 'not_found' } }]
      const keep = input.keep_default as Keep
      const going = this.entries.entries.filter((entry) => entry.list.id === list.id && !entry.keep).reduce((sum, entry) => sum + this.surplus(entry.id, keep), 0)
      if (going && !input.confirm) return [409, { detail: { code: 'keep_less', versions: going } }]
      list.keep_default = keep
      return [200, list]
    }
    const one = path.match(/^\/api\/entries\/(\d+)\/(versions|archive)$/)
    if (!one) return null
    const entry = this.entries.entries.find((each) => each.id === Number(one[1]))
    if (!entry) return [404, { detail: { code: 'not_found' } }]
    const list = this.server.lists.find((each) => each.id === entry.list.id)
    const all = this.versions.get(entry.id) ?? []
    if (one[2] === 'versions' && method === 'GET') {
      const limit = Number(query.get('limit') ?? 0)
      return [200, { versions: limit ? all.slice(0, limit) : all, total: all.length, keep: entry.keep ?? null, keep_list: list?.keep_default ?? 'all', keep_server: this.keepServer }]
    }
    if (entry.level === 'read') return [403, { detail: { code: 'read_only' } }]
    if (method === 'POST') {
      entry.running = true
      return [200, { ...entry }]
    }
    if (method === 'PATCH') {
      if ('keep' in input) {
        const keep = (input.keep as Keep | null) ?? list?.keep_default ?? 'all'
        const going = this.surplus(entry.id, keep)
        if (going && !input.confirm) return [409, { detail: { code: 'keep_less', versions: going } }]
        entry.keep = (input.keep as Keep | null) ?? null
        const limit = LIMITS[keep]
        if (limit !== null && all.length > limit) this.versions.set(entry.id, [...all.slice(0, limit - 1), all[all.length - 1]])
        entry.versions = this.versions.get(entry.id)?.length ?? 0
      }
      if (typeof input.always_browser === 'boolean') entry.always_browser = input.always_browser
      return [200, { ...entry }]
    }
    return null
  }
}
