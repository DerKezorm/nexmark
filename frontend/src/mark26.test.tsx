// @vitest-environment jsdom
/**
 * MARK-26 Lesemodus und Markierungen as the page shows it: the reading view with title, website and date (AC-1), the
 * blocks and only web links (AC-2, EC-6), size and width kept per account (AC-3), choosing text and a colour (AC-4),
 * note, colour and "Entfernen" on a highlight (AC-5), the box "Markierungen (n)" and "Lesen" (AC-6), the search's
 * place (AC-8), reading only (EC-1), no text (EC-2), overlapping (EC-3). The server's side is
 * `backend/tests/test_mark26.py`; the real browser `backend/tests/test_mark26_browser.py`.
 */
import { act } from 'react'

import { makePage, windowWidth, type Page } from './lists/harness'
import './reading/register'
import type { Block, Highlight, ReaderView } from './reading/api'
import { placeTarget, placeWords } from './search/words'
import i18n from './i18n'

let page: Page

const BLOCKS: Block[] = [
  { k: 'h2', x: 'Lage und Umgebung' },
  { k: 'p', x: 'Das Haus liegt direkt am Wasser und hat einen eigenen Steg.' },
  { k: 'p', x: 'Zum Bahnhof sind es zehn Minuten, hier steht nichts.', a: [[4, 11, 'https://bahn.example/'], [33, 37, 'javascript:alert(1)']] },
  { k: 'li', x: 'Sauna im Keller' },
  { k: 'li', x: 'Kamin im Wohnzimmer' },
  { k: 'quote', x: 'Der schönste Blick auf die Berge.' },
]

const WHOLE = BLOCKS.map((block) => block.x).join('\n')

type Fake = { view: ReaderView; calls: { method: string; path: string; body: unknown }[]; next: number }

function fake(entryId: number, versionId: number, extra: Partial<ReaderView> = {}): Fake {
  const state: Fake = {
    view: {
      entry_id: entryId,
      version: { id: versionId, created_at: '2026-12-10T09:12:00Z', kind: 'page' },
      title: 'Ferienhaus am See',
      url: 'https://ferienhaus.example.com/',
      host: 'ferienhaus.example.com',
      source: 'html',
      blocks: BLOCKS,
      highlights: [],
      may_mark: true,
      ...extra,
    },
    calls: [],
    next: 500,
  }
  page.server.extra.unshift((method, path, body) => {
    if (path === `/api/entries/${entryId}/versions/${versionId}/reader` && method === 'GET') return [200, state.view]
    if (path === `/api/entries/${entryId}/highlights` && method === 'GET')
      return [200, { highlights: state.view.highlights.map((mark) => ({ ...mark, version_at: state.view.version.created_at })) }]
    if (path === `/api/entries/${entryId}/versions/${versionId}/highlights` && method === 'POST') {
      state.calls.push({ method, path, body })
      const input = body as { start: number; end: number; color: Highlight['color'] }
      if (state.view.highlights.some((mark) => mark.start < input.end && input.start < mark.end)) return [409, { detail: { code: 'highlight_overlap' } }]
      const made: Highlight = { id: state.next++, version_id: versionId, start: input.start, end: input.end, quote: WHOLE.slice(input.start, input.end), color: input.color, note: '', created_at: '', updated_at: '', by: { id: 1, name: 'Tester', avatar: null } }
      state.view = { ...state.view, highlights: [...state.view.highlights, made] }
      return [201, made]
    }
    const one = /^\/api\/highlights\/(\d+)$/.exec(path)
    if (one) {
      state.calls.push({ method, path, body })
      const id = Number(one[1])
      if (method === 'DELETE') {
        state.view = { ...state.view, highlights: state.view.highlights.filter((mark) => mark.id !== id) }
        return [204, null]
      }
      const changed = { ...state.view.highlights.find((mark) => mark.id === id)!, ...(body as object) }
      state.view = { ...state.view, highlights: state.view.highlights.map((mark) => (mark.id === id ? changed : mark)) }
      return [200, changed]
    }
    return null
  })
  return state
}

function entry() {
  const list = page.server.addList({ name: 'Urlaub 2027' })
  const made = page.entries.add({ url: 'https://ferienhaus.example.com/', listId: list.id, title: 'Ferienhaus am See' })
  Object.assign(made, { archive_state: 'ok', archive_error: '', running: false, running_browser: false, load_mode: 'simple', always_browser: false, keep: null, versions: 1, preview: null })
  return made
}

function mark(partial: Partial<Highlight> & { start: number; end: number }): Highlight {
  return { id: 900 + partial.start, version_id: 0, quote: WHOLE.slice(partial.start, partial.end), color: 'yellow', note: '', created_at: '', updated_at: '', by: { id: 2, name: 'Anna', avatar: null }, ...partial }
}

/** Selects the words in the reading text as a person would and lets the page see it. */
async function choose(words: string, until?: string): Promise<void> {
  const root = page.$('reader-text')!
  const nodes: Text[] = []
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) nodes.push(walker.currentNode as Text)
  const startNode = nodes.find((node) => node.data.includes(words))!
  const endNode = until ? nodes.find((node) => node.data.includes(until))! : startNode
  const range = document.createRange()
  range.setStart(startNode, startNode.data.indexOf(words))
  range.setEnd(endNode, until ? endNode.data.indexOf(until) + until.length : startNode.data.indexOf(words) + words.length)
  const chosen = window.getSelection()!
  chosen.removeAllRanges()
  chosen.addRange(range)
  await act(async () => {
    document.dispatchEvent(new Event('selectionchange'))
    await new Promise((resolve) => setTimeout(resolve, 300))
  })
  await page.settle()
}

beforeEach(async () => {
  windowWidth(false)
  window.localStorage.clear()
  page = await makePage()
})

afterEach(() => {
  window.getSelection()?.removeAllRanges()
  page.close()
})

describe('MARK-26 the reading view', () => {
  test('MARK-26 AC-1, AC-2, EC-6: title, website, date and the blocks; only web links, in a new tab', async () => {
    const made = entry()
    fake(made.id, 7)
    await page.open(`/entries/${made.id}/read/7`)
    expect(page.$('reader-title')!.textContent).toBe('Ferienhaus am See')
    expect(page.$('reader-meta')!.textContent).toContain('ferienhaus.example.com')
    expect(page.$('reader-meta')!.textContent).toContain('Fassung vom 10.12.2026')
    const text = page.$('reader-text')!
    expect(text.querySelector('h2')!.textContent).toBe('Lage und Umgebung')
    expect([...text.querySelectorAll('li')].map((item) => item.textContent)).toEqual(['Sauna im Keller', 'Kamin im Wohnzimmer'])
    expect(text.querySelector('ul')).not.toBeNull()
    expect(text.querySelector('blockquote')!.textContent).toBe('Der schönste Blick auf die Berge.')
    const links = [...text.querySelectorAll('a')]
    expect(links.map((link) => link.textContent)).toEqual(['Bahnhof'])
    expect(links[0].getAttribute('href')).toBe('https://bahn.example/')
    expect(links[0].getAttribute('target')).toBe('_blank')
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer')
    expect(text.textContent).toContain('hier steht nichts')
    expect(text.innerHTML).not.toContain('javascript')
    expect(page.$('reader-back')!.getAttribute('href')).toBe(`/entries/${made.id}`)
  })

  test('MARK-26 AC-3: size and width stay for this account in this browser', async () => {
    const made = entry()
    fake(made.id, 7)
    await page.open(`/entries/${made.id}/read/7`)
    const size = () => page.$('reader-text')!.style.fontSize
    expect(size()).toBe('17px')
    await page.click(page.$('reader-larger'))
    await page.click(page.$('reader-larger'))
    expect(size()).toBe('21px')
    await page.click(page.$('reader-width'))
    expect(page.$('reader-width')!.getAttribute('aria-pressed')).toBe('true')
    expect(JSON.parse(window.localStorage.getItem('nexmark.reader.1')!)).toEqual({ size: 3, wide: true })
    page.close()
    page = await makePage()
    fake(made.id, 7)
    await page.open(`/entries/${made.id}/read/7`)
    expect(page.$('reader-text')!.style.fontSize).toBe('21px')
    for (let index = 0; index < 5; index++) await page.click(page.$('reader-smaller'))
    expect(page.$('reader-text')!.style.fontSize).toBe('15px')
    expect((page.$('reader-smaller') as HTMLButtonElement).disabled).toBe(true)
  })

  test('MARK-26 EC-2: no text, nothing to mark', async () => {
    const made = entry()
    fake(made.id, 7, { blocks: [], may_mark: false })
    await page.open(`/entries/${made.id}/read/7`)
    expect(page.$('reader-empty')!.textContent).toBe('Für diese Fassung gibt es keinen Text zum Lesen.')
    expect(page.$('reader-text')).toBeNull()
  })

  test('MARK-26 EC-9: a version one may not see says so', async () => {
    const made = entry()
    page.server.extra.unshift((_method, path) => (path.endsWith('/read/77') || path.endsWith('/versions/77/reader') ? [404, { detail: { code: 'not_found' } }] : null))
    await page.open(`/entries/${made.id}/read/77`)
    expect(page.$('reader-gone')!.textContent).toBe('Diese Fassung gibt es nicht oder nicht mehr.')
  })
})

describe('MARK-26 highlights', () => {
  test('MARK-26 AC-4: choosing text and a colour makes a highlight at the places of the text', async () => {
    const made = entry()
    const state = fake(made.id, 7)
    await page.open(`/entries/${made.id}/read/7`)
    expect(page.$('reader-hint')).not.toBeNull()
    await choose('eigenen Steg')
    expect(page.$('reader-bar')).not.toBeNull()
    expect(page.$('reader-remove')).toBeNull()
    await page.click(page.$('reader-color-green'))
    const start = WHOLE.indexOf('eigenen Steg')
    expect(state.calls[0].body).toEqual({ start, end: start + 'eigenen Steg'.length, color: 'green' })
    const marks = page.$$('reader-mark')
    expect(marks.map((one) => one.textContent)).toEqual(['eigenen Steg'])
    expect(marks[0].getAttribute('data-color')).toBe('green')
    expect(page.$('reader-bar')).toBeNull()
  })

  test('MARK-26 EC-3: over several blocks it is one highlight; over another it is refused', async () => {
    const made = entry()
    const state = fake(made.id, 7, { highlights: [mark({ start: WHOLE.indexOf('Kamin'), end: WHOLE.indexOf('Kamin') + 5 })] })
    await page.open(`/entries/${made.id}/read/7`)
    await choose('Sauna', 'Keller')
    await page.click(page.$('reader-color-blue'))
    const start = WHOLE.indexOf('Sauna')
    expect(state.calls[0].body).toEqual({ start, end: start + 'Sauna im Keller'.length, color: 'blue' })
    await choose('direkt am Wasser', 'Bahnhof')
    await page.click(page.$('reader-color-yellow'))
    const over = state.calls[1].body as { start: number; end: number }
    expect([over.start, over.end]).toEqual([WHOLE.indexOf('direkt'), WHOLE.indexOf('Bahnhof') + 7])
    await choose('Kamin', 'im Wohn')
    await page.click(page.$('reader-color-pink'))
    expect(page.$('reader-problem')!.textContent).toBe('Markierungen dürfen sich nicht überschneiden.')
  })

  test('MARK-26 AC-5: a highlight gets a note, another colour, and goes again', async () => {
    const made = entry()
    const start = WHOLE.indexOf('eigenen Steg')
    const state = fake(made.id, 7, { highlights: [mark({ id: 41, start, end: start + 12 })] })
    await page.open(`/entries/${made.id}/read/7`)
    await page.click(page.$('reader-mark'))
    expect(page.$('reader-remove')).not.toBeNull()
    expect(page.$('reader-color-yellow')!.getAttribute('aria-pressed')).toBe('true')
    await page.click(page.$('reader-color-blue'))
    expect(state.calls.at(-1)).toEqual({ method: 'PATCH', path: '/api/highlights/41', body: { color: 'blue' } })
    await page.click(page.$('reader-note'))
    await page.type(page.$('reader-note-text'), 'Für das Kanu')
    await page.click(page.$('reader-note-save'))
    expect(state.calls.at(-1)).toEqual({ method: 'PATCH', path: '/api/highlights/41', body: { note: 'Für das Kanu' } })
    expect(page.$('reader-note-dialog')).toBeNull()
    expect(page.$('reader-mark')!.getAttribute('title')).toBe('Für das Kanu')
    await page.click(page.$('reader-mark'))
    expect(page.$('reader-bar-note')!.textContent).toBe('Für das Kanu')
    await page.click(page.$('reader-remove'))
    expect(state.calls.at(-1)).toMatchObject({ method: 'DELETE', path: '/api/highlights/41' })
    expect(page.$$('reader-mark')).toHaveLength(0)
  })

  test('MARK-26 AC-5: "Notiz" on chosen text makes a yellow highlight and asks for the note', async () => {
    const made = entry()
    const state = fake(made.id, 7)
    await page.open(`/entries/${made.id}/read/7`)
    await choose('zehn Minuten')
    await page.click(page.$('reader-note'))
    expect((state.calls[0].body as { color: string }).color).toBe('yellow')
    expect(page.$('reader-note-dialog')).not.toBeNull()
  })

  test('MARK-26 EC-1: reading only shows the highlights and their notes, never the bar', async () => {
    const made = entry()
    const start = WHOLE.indexOf('eigenen Steg')
    const state = fake(made.id, 7, { may_mark: false, highlights: [mark({ start, end: start + 12, note: 'Für das Kanu' })] })
    await page.open(`/entries/${made.id}/read/7`)
    expect(page.$('reader-read-only')).not.toBeNull()
    await choose('zehn Minuten')
    expect(page.$('reader-bar')).toBeNull()
    window.getSelection()?.removeAllRanges()
    await page.click(page.$('reader-mark'))
    expect(page.$('reader-bar-note')!.textContent).toBe('Für das Kanu')
    expect(page.$('reader-color-yellow')).toBeNull()
    expect(page.$('reader-remove')).toBeNull()
    expect(state.calls).toEqual([])
  })

  test('MARK-26 AC-6: opened at a highlight, the page shows it', async () => {
    const made = entry()
    const start = WHOLE.indexOf('Bahnhof')
    fake(made.id, 7, { highlights: [mark({ id: 55, start, end: start + 7 })] })
    await page.open(`/entries/${made.id}/read/7?h=55`)
    expect(page.$('reader-mark')!.className).toContain('outline')
  })
})

describe('MARK-26 on the entry and in the search', () => {
  test('MARK-26 AC-6, AC-7, EC-8: "Lesen" at every version and the box "Markierungen (n)" under the note', async () => {
    const made = entry()
    const version = page.archive.add(made.id, { created_at: '2026-12-10T10:00:00Z' })
    const start = WHOLE.indexOf('Bahnhof')
    fake(made.id, version.id, {
      highlights: [
        mark({ id: 61, version_id: version.id, start, end: start + 7, note: 'zu Fuß' }),
        mark({ id: 62, version_id: version.id, start: 0, end: 4, color: 'pink', by: null }),
      ],
    })
    await page.open(`/entries/${made.id}`)
    const read = page.$('archive-read')!
    expect(read.textContent).toBe('Lesen')
    expect(read.getAttribute('href')).toBe(`/entries/${made.id}/read/${version.id}`)
    const box = page.$('highlights-box')!
    expect(box.querySelector('h2')!.textContent).toBe('Markierungen (2)')
    expect(box.compareDocumentPosition(page.$('entry-note')!) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    const items = page.$$('highlights-item')
    expect(items[0].getAttribute('href')).toBe(`/entries/${made.id}/read/${version.id}?h=61`)
    expect(items[0].textContent).toContain('Bahnhof')
    expect(page.$$('highlights-note')[0].textContent).toBe('zu Fuß')
    expect(page.$$('highlights-by').map((one) => one.textContent)).toEqual([
      'Anna · Fassung vom 10.12.2026, 10:12',
      'Ehemaliges Konto · Fassung vom 10.12.2026, 10:12',
    ])
  })

  test('MARK-26 AC-6: without highlights there is no box', async () => {
    const made = entry()
    const version = page.archive.add(made.id)
    fake(made.id, version.id)
    await page.open(`/entries/${made.id}`)
    expect(page.$('archive-read')).not.toBeNull()
    expect(page.$('highlights-box')).toBeNull()
  })

  test('MARK-26 AC-8: a hit in a highlight reads "In einer Markierung" and opens the reading view there', () => {
    const place = { place: 'highlight' as const, before: '', match: 'Steg', after: '', ref: { highlight: 61, version_id: 7 } }
    expect(placeWords(place, i18n.t, 'de', '', '')).toBe('In einer Markierung')
    expect(placeTarget(3, place, 'steg')).toBe('/entries/3/read/7?h=61')
  })
})
