/**
 * The search's part of the stand-in server (`lists/fakeServer.ts`) for the page's tests (`mark9.test.tsx`): answers
 * `/api/search…` as `routers/search.py` does, in short, from the stand-in entries, with page texts and comments a
 * test gives. Only for tests.
 */
import type { FakeEntries } from '../entries/fakeEntries'
import type { Entry } from '../entries/api'
import type { FakeServer } from '../lists/fakeServer'
import { ME } from '../lists/fakeServer'
import type { Person } from '../lists/api'
import type { Place, SearchPage, VersionPlaces } from './api'

export type FakeText = { version_id: number; at_local: string; text: string; shot?: boolean; more?: number }
export type FakeComment = { text: string; person: Person | null }

const GERMAN: Record<string, string> = { ä: 'ae', ö: 'oe', ü: 'ue', ß: 'ss' }
const fold = (text: string) => text.toLowerCase().replace(/[äöüß]/g, (char) => GERMAN[char] ?? char)

function excerpt(text: string, word: string): Pick<Place, 'before' | 'match' | 'after'> | null {
  const at = fold(text).indexOf(fold(word))
  if (at < 0) return null
  return { before: text.slice(0, at), match: text.slice(at, at + word.length), after: text.slice(at + word.length) }
}

export class FakeSearch {
  texts = new Map<number, FakeText[]>()
  comments = new Map<number, FakeComment[]>()
  building = false
  /** The websites `/api/search/sites` names (MARK-29). */
  sites: string[] = []
  today = '2026-12-12'
  yesterday = '2026-12-11'
  /** Entries per page, like the server's 20. */
  page = 20

  constructor(
    server: FakeServer,
    private entries: FakeEntries,
  ) {
    server.extra.push((method, path, _body, query) => (method === 'GET' ? this.answer(path, query) : null))
  }

  private places(entry: Entry, word: string, foundIn: string): Place[] {
    const out: Place[] = []
    const add = (place: Place['place'], text: string, more: Partial<Place> = {}) => {
      const found = excerpt(text, word)
      if (found) out.push({ place, ...found, ...more })
    }
    if (foundIn !== 'comment') {
      add('title', entry.title)
      entry.tags.forEach((tag) => add('tag', tag, { tag }))
      if (entry.note) add('note', entry.note, { person: ME })
    }
    if (foundIn === 'all' || foundIn === 'comment') for (const one of this.comments.get(entry.id) ?? []) add('comment', one.text, { person: one.person })
    if (foundIn === 'all' || foundIn === 'text')
      for (const one of this.texts.get(entry.id) ?? []) add('text', one.text, { version_id: one.version_id, at_local: one.at_local, dead: entry.dead })
    return out
  }

  private answer(path: string, query: URLSearchParams): [number, unknown] | null {
    const word = (query.get('q') ?? '').trim()
    const foundIn = query.get('found_in') ?? 'all'
    const rows = this.entries.entries.filter((entry) => entry.deleted_at === null) as Entry[]
    if (path === '/api/search' || path === '/api/search/ids') {
      const tag = (query.get('tag') ?? '').trim()
      const listId = query.get('list_id')
      const state = query.get('state') ?? 'any'
      const base: SearchPage = { query: word, tag, searched: false, total: 0, lists: 0, items: [], next: null, building: this.building, today: this.today, yesterday: this.yesterday }
      if (!word && !tag) return [200, path === '/api/search/ids' ? { ids: [], more: false } : base]
      let found = rows
        .filter((entry) => !listId || entry.list.id === Number(listId))
        .filter((entry) => !tag || entry.tags.some((each) => fold(each) === fold(tag)))
        .filter((entry) => state === 'any' || (state === 'dead' && entry.dead) || (state === 'changed' && entry.changed) || (state === 'unwatched' && entry.watchers.length === 0))
        .map((entry) => ({ entry, places: word ? this.places(entry, word, foundIn) : [] }))
      if (word) found = found.filter((one) => one.places.length > 0)
      if (path === '/api/search/ids') return [200, { ids: !word && !tag ? [] : found.slice(0, 1000).map((one) => one.entry.id), more: found.length > 1000 }]
      const offset = Number(query.get('cursor') ?? 0)
      const items = found.slice(offset, offset + this.page).map(({ entry, places }) => ({ entry, hit: places[0] ?? null, total_hits: places.length }))
      return [
        200,
        { ...base, searched: true, total: found.length, lists: new Set(found.map((one) => one.entry.list.id)).size, items, next: offset + this.page < found.length ? String(offset + this.page) : null },
      ]
    }
    if (path === '/api/search/sites') {
      const typed = (query.get('q') ?? '').toLowerCase()
      return [200, this.sites.filter((site) => site.includes(typed)).slice(0, 8)]
    }
    if (path === '/api/search/places') {
      const entry = rows.find((each) => each.id === Number(query.get('entry_id')))
      if (!entry) return [404, { detail: { code: 'not_found' } }]
      const places = this.places(entry, word, foundIn)
      return [200, { places, total: places.length }]
    }
    if (path === '/api/search/version') {
      const entry = rows.find((each) => each.id === Number(query.get('entry_id')))
      const version = this.texts.get(entry?.id ?? -1)?.find((one) => one.version_id === Number(query.get('version_id')))
      if (!entry || !version) return [404, { detail: { code: 'not_found' } }]
      const places: VersionPlaces['places'] = []
      let rest = version.text
      let found = excerpt(rest, word)
      while (found) {
        places.push({ before: found.before!, match: found.match!, after: '' })
        rest = found.after!
        found = excerpt(rest, word)
      }
      const answer: VersionPlaces = {
        version_id: version.version_id,
        at: `${version.at_local}:00Z`,
        at_local: version.at_local,
        today: this.today,
        yesterday: this.yesterday,
        text_dropped: false,
        places: places.slice(0, 20),
        total: version.more ?? places.length,
        more: version.more !== undefined,
        dead: entry.dead,
        shot: version.shot ?? false,
      }
      return [200, answer]
    }
    return null
  }
}
