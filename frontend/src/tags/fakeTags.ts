/**
 * The page "Tags"' part of the stand-in server for the page's tests (`mark20.test.tsx`): answers `/api/tags/…` as
 * `services/tag_admin.py` does, in short, over the entries of `entries/fakeEntries.ts`. Only for tests.
 */
import type { FakeEntries } from '../entries/fakeEntries'
import type { FakeServer } from '../lists/fakeServer'
import { fold } from '../lib/fold'

export class FakeTags {
  constructor(server: FakeServer, private entries: FakeEntries) {
    server.extra.push((method, path, body) => this.answer(method, path, (body ?? {}) as Record<string, unknown>))
  }

  private alive() {
    return this.entries.entries.filter((entry) => entry.deleted_at === null)
  }

  private answer(method: string, path: string, input: Record<string, unknown>): [number, unknown] | null {
    if (path === '/api/tags/overview' && method === 'GET') {
      const found = new Map<string, { name: string; count: number; read_only: number }>()
      for (const entry of this.alive())
        for (const tag of entry.tags) {
          const row = found.get(fold(tag)) ?? { name: tag, count: 0, read_only: 0 }
          row.count += 1
          if (entry.level === 'read') row.read_only += 1
          found.set(fold(tag), row)
        }
      return [200, [...found.values()].sort((a, b) => a.name.localeCompare(b.name, 'de'))]
    }
    if (method !== 'POST' || !path.startsWith('/api/tags/')) return null
    const from = fold(String(input.from ?? input.name ?? ''))
    const mine = this.alive().filter((entry) => entry.level !== 'read' && entry.tags.some((tag) => fold(tag) === from))
    const kept = this.alive().filter((entry) => entry.level === 'read' && entry.tags.some((tag) => fold(tag) === from)).length
    if (path === '/api/tags/delete') {
      for (const entry of mine) entry.tags = entry.tags.filter((tag) => fold(tag) !== from)
      return [200, { changed: mine.length, kept }]
    }
    const to = String(input.to ?? '').trim()
    if (!to) return [422, { detail: { code: 'tag_empty' } }]
    const existing = this.alive()
      .flatMap((entry) => entry.tags)
      .find((tag) => fold(tag) === fold(to) && fold(tag) !== from)
    if (path === '/api/tags/rename' && existing && !input.merge) return [409, { detail: { code: 'tag_exists', name: existing } }]
    const name = existing ?? to
    for (const entry of mine) {
      const rest = entry.tags.filter((tag) => fold(tag) !== fold(name))
      entry.tags = rest.map((tag) => (fold(tag) === from ? name : tag))
    }
    return [200, { changed: mine.length, kept, name }]
  }
}
