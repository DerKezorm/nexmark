// @vitest-environment jsdom
/**
 * MARK-22 Unterlisten in the page: the tree in the sidebar with open and closed kept per browser, "Neue Unterliste …",
 * hanging by dragging, by the keyboard and by "Verschieben nach …", the path and the chips on a list's page, the path in
 * the pickers, the trash with the lists below, the hint in the sharing dialog and the phone's overview. The server's
 * side stays `backend/tests/test_mark22.py`.
 */
import { act } from 'react'

import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page

beforeEach(async () => {
  localStorage.clear()
  windowWidth(false)
  page = await makePage()
})

afterEach(() => page.close())

const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body
const row = (id: number) => sidebar().querySelector<HTMLElement>(`[data-list="${id}"]`)
const names = () => [...sidebar().querySelectorAll('[data-testid="sidebar-own-lists"] [data-testid="sidebar-list-name"]')].map((node) => node.textContent)
const depths = () => [...sidebar().querySelectorAll<HTMLElement>('[data-testid="sidebar-own-lists"] [data-testid="sidebar-list-row"]')].map((node) => Number(node.dataset.depth))
const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const toggle = (id: number) => row(id)!.parentElement!.querySelector<HTMLElement>('[data-testid="sidebar-list-toggle"]')

async function fire(element: Element | null, event: Event): Promise<void> {
  if (!element) throw new Error('nothing to fire at')
  await act(async () => {
    element.dispatchEvent(event)
  })
  await page.settle()
}

/** A drag event at a height of the row (0 its top, 1 its bottom); jsdom draws no boxes, so the row gets one. */
function at(element: HTMLElement, kind: string, share: number): Event {
  element.getBoundingClientRect = () => ({ top: 100, height: 40, bottom: 140, left: 0, right: 200, width: 200, x: 0, y: 100, toJSON: () => ({}) })
  const event = new MouseEvent(kind, { bubbles: true, cancelable: true, clientY: 100 + 40 * share })
  return event
}

async function drag(moving: HTMLElement, target: HTMLElement, share: number): Promise<void> {
  await fire(moving, new Event('dragstart', { bubbles: true }))
  await fire(target, at(target, 'dragover', share))
  await fire(target, at(target, 'drop', share))
}

async function rightClick(element: Element): Promise<void> {
  await act(async () => {
    element.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 2 }))
    element.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }))
  })
  await page.settle()
}

function travel() {
  const reisen = page.server.addList({ name: 'Reisen', entries: 2 })
  const italien = page.server.addList({ name: 'Italien', parent_id: reisen.id, entries: 3 })
  const rom = page.server.addList({ name: 'Rom', parent_id: italien.id, entries: 1 })
  const arbeit = page.server.addList({ name: 'Arbeit' })
  return { reisen, italien, rom, arbeit }
}

describe('MARK-22 the tree in the sidebar', () => {
  it('MARK-22 AC-2: lists below are closed at first; the arrow opens them indented and this browser keeps it', async () => {
    const { reisen, italien } = travel()
    await page.open('/all')
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit'])
    expect(toggle(reisen.id)!.getAttribute('aria-label')).toBe('„Reisen“ aufklappen')
    expect(toggle(page.server.inbox.id)).toBeNull()
    await page.click(toggle(reisen.id))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Arbeit'])
    expect(depths()).toEqual([0, 0, 1, 0])
    expect(row(reisen.id)!.getAttribute('aria-expanded')).toBe('true')
    expect(JSON.parse(localStorage.getItem('nexmark.tree.1')!)).toEqual([reisen.id])
    await page.click(toggle(italien.id))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Rom', 'Arbeit'])
    // After a reload the tree stands as it was left.
    page.close()
    page = await makePage()
    travel()
    await page.open('/all')
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Rom', 'Arbeit'])
  })

  it('MARK-22 AC-2: the list open and those above it always stand open; the arrow keys open and close', async () => {
    const { reisen, rom } = travel()
    await page.open(`/lists/${rom.id}`)
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Rom', 'Arbeit'])
    // Only shown open, not kept: elsewhere the tree stands as the person left it.
    await page.click(sidebar().querySelector('[data-testid="sidebar-all"]'))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit'])
    await fire(row(reisen.id), new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Arbeit'])
    await fire(row(reisen.id), new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true, cancelable: true }))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit'])
  })

  it('MARK-22 EC-8: the indentation grows up to the fifth level and stops there; long names are cut', async () => {
    let parent: number | null = null
    const ids: number[] = []
    for (const name of ['1', '2', '3', '4', '5']) {
      const made = page.server.addList({ name: `${name} ${'lang '.repeat(20)}`, parent_id: parent })
      ids.push(made.id)
      parent = made.id
    }
    localStorage.setItem('nexmark.tree.1', JSON.stringify(ids))
    await page.open('/all')
    expect(depths()).toEqual([0, 0, 1, 2, 3, 4])
    const pad = (id: number) => Number.parseInt(row(id)!.style.paddingLeft, 10)
    expect(pad(ids[1]) - pad(ids[0])).toBe(14)
    expect(pad(ids[4]) - pad(ids[3])).toBe(14)
    expect(row(ids[4])!.querySelector('[data-testid="sidebar-list-name"]')!.className).toContain('truncate')
  })

  it('MARK-22 AC-3: a list dropped on the middle of another goes below it, on an edge before or after it, on "MEINE LISTEN" to the top', async () => {
    const { reisen, italien, arbeit } = travel()
    await page.open('/all')
    await drag(row(arbeit.id)!, row(reisen.id)!, 0.5)
    expect(calls('PUT', `/api/lists/${arbeit.id}/parent`).at(-1)!.body).toEqual({ parent: reisen.id })
    // The list it went into opens, so the moved list stays in sight.
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Arbeit'])
    await drag(row(arbeit.id)!, row(italien.id)!, 0.1)
    expect(calls('PUT', `/api/lists/${arbeit.id}/parent`).at(-1)!.body).toEqual({ parent: reisen.id, before: italien.id })
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit', 'Italien'])
    await drag(row(arbeit.id)!, row(reisen.id)!, 0.9)
    expect(calls('PUT', `/api/lists/${arbeit.id}/parent`).at(-1)!.body).toEqual({ parent: null })
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Arbeit'])
    await drag(row(italien.id)!, row(arbeit.id)!, 0.5)
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit', 'Italien'])
    await fire(row(italien.id), new Event('dragstart', { bubbles: true }))
    const heading = page.$('sidebar-own-heading')!
    await fire(heading, new Event('dragover', { bubbles: true, cancelable: true }))
    await fire(heading, new Event('drop', { bubbles: true, cancelable: true }))
    expect(calls('PUT', `/api/lists/${italien.id}/parent`).at(-1)!.body).toEqual({ parent: null })
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit', 'Italien'])
    expect(depths()).toEqual([0, 0, 0, 0])
  })

  it('MARK-22 EC-1, EC-3: a list takes no drop into itself or its branch, the inbox none at all', async () => {
    const { reisen, italien } = travel()
    await page.open(`/lists/${italien.id}`)
    const before = page.server.calls.length
    await drag(row(reisen.id)!, row(italien.id)!, 0.5)
    await drag(row(reisen.id)!, row(page.server.inbox.id)!, 0.5)
    expect(page.server.calls.slice(before).filter((call) => call.path.endsWith('/parent'))).toEqual([])
    expect(row(page.server.inbox.id)!.getAttribute('draggable')).toBe('false')
  })

  it('MARK-22 AC-3: Alt and the arrow keys move a list among its siblings only', async () => {
    const { reisen, arbeit } = travel()
    const japan = page.server.addList({ name: 'Japan', parent_id: reisen.id })
    await page.open('/all')
    await page.click(toggle(reisen.id))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Japan', 'Arbeit'])
    await fire(row(japan.id), new KeyboardEvent('keydown', { key: 'ArrowUp', altKey: true, bubbles: true }))
    expect(names()).toEqual(['Eingang', 'Reisen', 'Japan', 'Italien', 'Arbeit'])
    await fire(row(japan.id), new KeyboardEvent('keydown', { key: 'ArrowUp', altKey: true, bubbles: true }))
    expect(calls('PUT', `/api/lists/${japan.id}/parent`)).toHaveLength(1)
    await fire(row(arbeit.id), new KeyboardEvent('keydown', { key: 'ArrowUp', altKey: true, bubbles: true }))
    expect(calls('PUT', `/api/lists/${arbeit.id}/parent`).at(-1)!.body).toEqual({ parent: null, before: reisen.id })
    expect(names()).toEqual(['Eingang', 'Arbeit', 'Reisen', 'Japan', 'Italien'])
  })

  it('MARK-22 EC-2: what the server refuses is said under the lists', async () => {
    const { reisen, arbeit } = travel()
    page.server.failures.set(`PUT /api/lists/${arbeit.id}/parent`, { status: 409, code: 'too_deep', values: { most: 5 } })
    await page.open('/all')
    await drag(row(arbeit.id)!, row(reisen.id)!, 0.5)
    expect(page.$('sidebar-tree-problem')!.textContent).toBe('Höchstens 5 Ebenen.')
  })
})

describe('MARK-22 the menu of a list', () => {
  it('MARK-22 AC-1: "Neue Unterliste …" opens "Neue Liste" with "In:", and the new list hangs below', async () => {
    const { reisen, rom } = travel()
    await page.open('/all')
    await rightClick(row(reisen.id)!)
    const items = page.$$('sidebar-list-menu').flatMap((menu) => [...menu.querySelectorAll('[role="menuitem"]')].map((item) => item.textContent))
    expect(items).toEqual(['Umbenennen', 'Symbol und Farbe …', 'Neue Unterliste …', 'Verschieben nach …', 'Teilen …', 'Wächter-Vorgabe …', 'Meldungen', 'Feed abonnieren …', 'In den Papierkorb'])
    await page.click(page.$('sidebar-list-menu-sublist'))
    expect(page.$('new-list')!.closest('[role="dialog"]')!.textContent).toContain('Neue Unterliste')
    expect(page.$('new-list-in')!.textContent).toBe('In:Reisen')
    await page.type(page.$('new-list-name'), 'Japan')
    await page.click(page.$('new-list-create'))
    expect(calls('POST', '/api/lists').at(-1)!.body).toMatchObject({ name: 'Japan', parent_id: reisen.id })
    expect(names()).toEqual(['Eingang', 'Reisen', 'Italien', 'Japan', 'Arbeit'])
    // On the fifth level there is no list below any more; the inbox has neither entry.
    await rightClick(row(page.server.inbox.id)!)
    expect(page.$('sidebar-list-menu-sublist')).toBeNull()
    expect(page.$('sidebar-list-menu-move')).toBeNull()
    void rom
  })

  it('MARK-22 AC-4, EC-1, EC-2: "Verschieben nach …" offers the top and the own lists as a tree, without the list and its branch, a place too deep greyed, and works without a mouse', async () => {
    const { reisen, italien, arbeit } = travel()
    const deep = [arbeit.id]
    for (const name of ['A2', 'A3', 'A4', 'A5']) deep.push(page.server.addList({ name, parent_id: deep.at(-1)! }).id)
    await page.open('/all')
    await rightClick(row(reisen.id)!)
    await page.click(page.$('sidebar-list-menu-move'))
    const dialog = page.$('list-move')!
    expect(dialog.closest('[role="dialog"]')!.textContent).toContain('„Reisen“ verschieben')
    const targets = page.$$('list-move-target').map((node) => [node.textContent, node.getAttribute('aria-disabled')])
    expect(targets).toEqual([
      ['Oberste Ebeneliegt hier', null],
      ['Arbeit', null],
      ['A2', null],
      ['A3zu tief', 'true'],
      ['A4zu tief', 'true'],
      ['A5zu tief', 'true'],
    ])
    expect(targets.some(([text]) => text?.startsWith('Eingang'))).toBe(false)
    expect(page.$('list-move-save')!.textContent).toBe('Verschieben')
    expect((page.$('list-move-save') as HTMLButtonElement).disabled).toBe(true)
    const search = page.$('list-move-search')!
    await page.type(search, 'a2')
    expect(page.$$('list-move-target').map((node) => node.textContent)).toEqual(['Arbeit', 'A2'])
    await fire(search, new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true }))
    await fire(search, new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true }))
    expect(page.$('list-move-save')!.textContent).toBe('Verschieben')
    expect(page.$$('list-move-target').find((node) => node.getAttribute('aria-selected') === 'true')!.textContent).toBe('A2')
    await fire(search, new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    expect(calls('PUT', `/api/lists/${reisen.id}/parent`).at(-1)!.body).toEqual({ parent: deep[1] })
    expect(page.$('list-move')).toBeNull()
    expect(page.server.lists.find((list) => list.id === reisen.id)!.parent_id).toBe(deep[1])
    void italien
  })
})

describe('MARK-22 a list with lists above and below', () => {
  it('MARK-22 AC-5: the page names the lists above as links and shows the lists below as chips', async () => {
    const { reisen, italien, rom } = travel()
    await page.open(`/lists/${italien.id}`)
    expect(page.$$('list-path-link').map((node) => [node.textContent, node.getAttribute('href')])).toEqual([['Reisen', `/lists/${reisen.id}`]])
    expect(page.$$('list-sublist').map((node) => node.textContent)).toEqual(['Rom1'])
    await page.click(page.$('list-sublist'))
    expect(page.where()).toBe(`/lists/${rom.id}`)
    expect(page.$$('list-path-link').map((node) => node.textContent)).toEqual(['Reisen', 'Italien'])
    expect(page.$('list-sublists')).toBeNull()
  })

  it('MARK-22 AC-8: a shared list stands alone, without the names above; the sharing dialog says that sublists are shared one by one', async () => {
    const { reisen } = travel()
    const shared = page.server.shareIn('Geteilt', ANNA, 'edit')
    page.server.extra.unshift((_method, path) => {
      const view = path.match(/^\/api\/sharing\/list\/(\d+)$/)
      if (view)
        return [200, { thing: { kind: 'list', id: Number(view[1]), name: 'Reisen' }, levels: ['read', 'edit'], default_level: 'read', options: [], owner: { id: 1, name: 'Tester', picture: null, letter: 'T', hue: 100, color: null }, people: [], me: { id: 1, level: 'owner', operator: true, may_leave: false, leave_refused: 'share_owner' }, guest: null }]
      if (/^\/api\/lists\/\d+\/sharing-extra$/.test(path)) return [200, { people: [] }]
      if (path === '/api/sharing/people') return [200, { people: [] }]
      return null
    })
    await page.open(`/lists/${shared.id}`)
    expect(page.$('list-path')).toBeNull()
    expect(page.$('list-sublists')).toBeNull()
    await page.click(row(reisen.id))
    await page.click(page.$('list-share'))
    expect(document.body.textContent).toContain('Unterlisten teilst du jede für sich.')
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    await page.settle()
    expect(document.body.textContent).not.toContain('Unterlisten teilst du jede für sich.')
  })

  it('MARK-22 AC-6: the pickers name each list with its path', async () => {
    travel()
    await page.open('/search')
    const options = [...page.$('search-list')!.querySelectorAll('option')].map((node) => node.textContent)
    expect(options).toContain('Reisen › Italien › Rom')
    await page.click(page.$('sidebar-new-link'))
    const save = [...page.$('save-list')!.querySelectorAll('option')].map((node) => node.textContent)
    expect(save).toEqual(['Eingang', 'Reisen', 'Reisen › Italien', 'Reisen › Italien › Rom', 'Arbeit'])
  })

  it('MARK-22 AC-7: the question names the lists below and all entries; the trash shows the top one with their number and gives all back', async () => {
    const { reisen, italien, rom } = travel()
    await page.open(`/lists/${rom.id}`)
    await rightClick(row(reisen.id)!)
    await page.click(page.$('sidebar-list-menu-trash'))
    expect(page.$('delete-list')!.closest('[role="dialog"]')!.textContent).toContain('Liste „Reisen“ mit 2 Unterlisten und 6 Einträgen in den Papierkorb legen?')
    expect(page.$('delete-list-text')!.textContent).toBe('Sie bleiben 30 Tage im Papierkorb, „Wiederherstellen“ holt alle zusammen zurück. Danach sind sie endgültig weg.')
    await page.click(page.$('delete-list-confirm'))
    expect(page.where()).toBe('/all')
    expect(names()).toEqual(['Eingang', 'Arbeit'])
    await page.click(sidebar().querySelector('[data-testid="sidebar-trash"]'))
    expect(page.$$('trash-list')).toHaveLength(1)
    expect(page.$('trash-list-sublists')!.textContent).toBe('mit 2 Unterlisten · ')
    await page.click(page.$('trash-list-restore'))
    expect(page.server.lists.filter((list) => [reisen.id, italien.id, rom.id].includes(list.id)).every((list) => list.deleted_at === null)).toBe(true)
    expect(names()).toEqual(['Eingang', 'Reisen', 'Arbeit'])
  })
})

describe('MARK-22 on a phone', () => {
  it('MARK-22 AC-12: the overview of the lists shows the same tree with open and closed', async () => {
    windowWidth(true)
    const { reisen } = travel()
    await page.open('/lists')
    const overview = page.$('lists-overview')!
    const shown = () => [...overview.querySelectorAll('[data-testid="sidebar-own-lists"] [data-testid="sidebar-list-name"]')].map((node) => node.textContent)
    expect(shown()).toEqual(['Eingang', 'Reisen', 'Arbeit'])
    await page.click(overview.querySelector(`[data-list="${reisen.id}"]`)!.parentElement!.querySelector('[data-testid="sidebar-list-toggle"]'))
    expect(shown()).toEqual(['Eingang', 'Reisen', 'Italien', 'Arbeit'])
  })
})
