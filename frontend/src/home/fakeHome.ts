/**
 * The home page's part of the stand-in server for the tests (`mark21.test.tsx`): answers `/api/home` and
 * `/api/home/layout` as `services/home.py` does, in short, over the entries of `entries/fakeEntries.ts`. Only for tests.
 */
import type { FakeEntries, FakeEntry } from '../entries/fakeEntries'
import type { FakeServer } from '../lists/fakeServer'
import type { SectionKey } from './api'

const DEFAULT: SectionKey[] = ['pinned', 'changed', 'recent']

export class FakeHome {
  layout: SectionKey[] | null = null

  constructor(
    private server: FakeServer,
    private entries: FakeEntries,
  ) {
    server.extra.push((method, path, body) => this.answer(method, path, (body ?? {}) as Record<string, unknown>))
  }

  private page() {
    const alive = this.entries.entries.filter((entry) => entry.deleted_at === null && this.server.lists.some((list) => list.id === entry.list.id && list.deleted_at === null))
    const newest = (found: FakeEntry[]) => [...found].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
    const layout = this.layout ?? DEFAULT
    const sections = []
    for (const key of layout) {
      let found: FakeEntry[]
      let list
      if (key === 'pinned') found = alive.filter((entry) => entry.pinned_at).sort((a, b) => b.pinned_at!.localeCompare(a.pinned_at!))
      else if (key === 'changed') found = alive.filter((entry) => entry.last_change_at).sort((a, b) => b.last_change_at!.localeCompare(a.last_change_at!))
      else if (key === 'recent') found = newest(alive)
      else {
        const id = Number(key.slice(5))
        list = this.server.lists.find((each) => each.id === id && each.deleted_at === null)
        if (!list) continue
        found = newest(alive.filter((entry) => entry.list.id === id))
      }
      sections.push({
        key,
        items: found.slice(0, 6).map((entry) => this.entries.shown(entry)),
        total: found.length,
        ...(list ? { list: { id: list.id, name: list.name, inbox: list.inbox, color: list.color, symbol: list.symbol } } : {}),
      })
    }
    return { layout, default: DEFAULT, sections }
  }

  private answer(method: string, path: string, input: Record<string, unknown>): [number, unknown] | null {
    if (path === '/api/home' && method === 'GET') return [200, this.page()]
    if (path === '/api/home/layout' && method === 'PUT') {
      this.layout = [...new Set(input.sections as SectionKey[])]
      return [200, this.page()]
    }
    return null
  }
}
