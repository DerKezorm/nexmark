// @vitest-environment jsdom
/**
 * MARK-2 the menu of a list in the sidebar, after the first test (finding T3): a right click or the keyboard opens
 * it with the entries the person may use (AC-14, EC-13), "Umbenennen" and "Symbol und Farbe" as small dialogs (AC-15; the look itself in `mark2.look.test.tsx`),
 * the others through nexmark's own ways, and the trash from the menu keeps the page open (EC-14). The server's side
 * stays `backend/tests/test_mark2.py` (the owner alone changes a list, EC-3).
 */
import { act } from 'react'

import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
})

afterEach(() => page.close())

const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body
const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const row = (id: number) => sidebar().querySelector<HTMLElement>(`[data-list="${id}"]`)!
const entries = () => page.$$('sidebar-list-menu').flatMap((menu) => [...menu.querySelectorAll('[role="menuitem"]')].map((item) => item.textContent))
const names = () => [...sidebar().querySelectorAll('[data-testid="sidebar-own-lists"] [data-testid="sidebar-list-name"]')].map((node) => node.textContent)

async function rightClick(element: Element): Promise<MouseEvent> {
  const event = new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 20, clientY: 40 })
  await act(async () => {
    // As in a browser, the button goes down first (a menu open elsewhere closes), then the menu is asked for.
    element.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 2 }))
    element.dispatchEvent(event)
  })
  await page.settle()
  return event
}

async function press(element: Element, key: string, more: KeyboardEventInit = {}): Promise<void> {
  await act(async () => {
    element.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more }))
  })
  await page.settle()
}

describe('MARK-2 the menu of a list in the sidebar (finding T3)', () => {
  it('MARK-2 AC-14: a right click on an own list opens nexmark\'s menu instead of the browser\'s, with every entry in order', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    const event = await rightClick(row(list.id))
    expect(event.defaultPrevented).toBe(true)
    expect(page.$$('sidebar-list-menu')).toHaveLength(1)
    expect(page.$('sidebar-list-menu')!.getAttribute('aria-label')).toBe('Menü von Urlaub')
    // "Neue Unterliste …" and "Verschieben nach …" came with MARK-22 (AC-1, AC-4).
    expect(entries()).toEqual(['Umbenennen', 'Symbol und Farbe …', 'Neue Unterliste …', 'Verschieben nach …', 'Teilen …', 'Wächter-Vorgabe …', 'Meldungen', 'Feed abonnieren …', 'In den Papierkorb'])
    expect(page.$('sidebar-list-menu-trash')!.className).toContain('text-bad-500')
    // A click beside it closes it.
    await act(async () => {
      document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    })
    expect(page.$('sidebar-list-menu')).toBeNull()
  })

  it('MARK-2 EC-13: the inbox has no "Umbenennen", "Teilen" or trash; "Bearbeiten" and "Lesen" see only what they may', async () => {
    const editable = page.server.shareIn('Küche', ANNA, 'edit')
    const readable = page.server.shareIn('Rezepte', ANNA, 'read')
    await page.open('/all')
    await rightClick(row(page.server.inbox.id))
    expect(page.$('sidebar-list-menu')!.getAttribute('aria-label')).toBe('Menü von Eingang')
    expect(entries()).toEqual(['Symbol und Farbe …', 'Wächter-Vorgabe …', 'Meldungen', 'Feed abonnieren …'])
    // MARK-30: "Feed abonnieren …" only where one may add entries.
    await rightClick(row(editable.id))
    expect(entries()).toEqual(['Wächter-Vorgabe …', 'Meldungen', 'Liste verlassen', 'Feed abonnieren …'])
    await rightClick(row(readable.id))
    expect(entries()).toEqual(['Wächter-Vorgabe …', 'Meldungen', 'Liste verlassen'])
  })

  it('MARK-2 AC-14: "Umbenennen" asks for the name and stores it trimmed; everybody sees it at once; an empty name cannot be stored', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-rename'))
    expect(page.$('sidebar-list-menu')).toBeNull()
    expect(document.querySelector('[role="dialog"]')!.getAttribute('aria-label')).toBe('Liste umbenennen')
    const field = page.$('list-rename-name') as HTMLInputElement
    expect(field.value).toBe('Urlaub')
    await page.type(field, '   ')
    expect((page.$('list-rename-save') as HTMLButtonElement).disabled).toBe(true)
    await page.type(field, '  Urlaub 2027  ')
    await page.click(page.$('list-rename-save'))
    expect(calls('PATCH', `/api/lists/${list.id}`).map((call) => call.body)).toEqual([{ name: 'Urlaub 2027' }])
    expect(page.$('list-rename')).toBeNull()
    expect(names()).toEqual(['Eingang', 'Urlaub 2027'])
  })

  it('MARK-2 AC-14: "Abbrechen" and an unchanged name store nothing', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-rename'))
    await page.type(page.$('list-rename-name'), 'Anders')
    await page.click(page.$('list-rename-cancel'))
    expect(page.$('list-rename')).toBeNull()
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-rename'))
    await page.click(page.$('list-rename-save'))
    expect(page.$('list-rename')).toBeNull()
    expect(calls('PATCH', `/api/lists/${list.id}`)).toHaveLength(0)
  })

  it('MARK-2 AC-14, EC-8: a list gone meanwhile says so in the dialog and stays as it was', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    page.server.failures.set(`PATCH /api/lists/${list.id}`, { status: 404, code: 'list_gone' })
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-rename'))
    await page.type(page.$('list-rename-name'), 'Neu')
    await page.click(page.$('list-rename-save'))
    expect(page.$('list-dialog-problem')!.textContent).not.toBe('')
    expect(page.$('list-rename')).not.toBeNull()
  })

  it('MARK-2 AC-14: "Wächter-Vorgabe …" opens the tab "Wächter" of "Liste bearbeiten"', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-watchers'))
    expect(page.where()).toBe(`/lists/${list.id}/edit/watchers`)
    expect(page.$('edit-tab-watchers')!.getAttribute('aria-current')).toBe('page')
  })

  it('MARK-2 AC-14: "Teilen …" and "Meldungen" open the dialogs of MARK-10 and MARK-8', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-notify'))
    expect(page.$('list-notify-only')).not.toBeNull()
    await page.close()
    page = await makePage()
    page.server.addList({ ...list })
    // The module's answers for the dialog (as in mark10.test.tsx), nobody shared yet.
    const me = { id: 1, name: 'Tester', picture: null, letter: 'T', hue: 100, color: null }
    page.server.extra.unshift((_method, path) => {
      if (path === '/api/sharing/people') return [200, { people: [] }]
      if (path === `/api/sharing/list/${list.id}`)
        return [200, { thing: { kind: 'list', id: list.id, name: 'Urlaub' }, levels: ['read', 'edit'], default_level: 'read', options: [], owner: me, people: [], me: { id: 1, level: 'owner', operator: true, may_leave: false, leave_refused: 'share_owner' }, guest: { offered: false, allowed: false, password: false, options: [], link: null } }]
      if (path === `/api/lists/${list.id}/sharing-extra`) return [200, { people: [] }]
      return null
    })
    await page.open('/all')
    await rightClick(row(list.id))
    await page.click(page.$('sidebar-list-menu-share'))
    expect(page.$('share-dialog')!.textContent).toContain('„Urlaub“ teilen')
    // The dialog's state lives beside the page: closed again for the tests after this one.
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    await page.settle()
    expect(page.$('share-dialog')).toBeNull()
  })

  it('MARK-2 AC-14, EC-14: "In den Papierkorb" asks as "Liste löschen" does; the page open stays unless it was that list', async () => {
    const urlaub = page.server.addList({ name: 'Urlaub', entries: 3 })
    const tickets = page.server.addList({ name: 'Tickets' })
    await page.open(`/lists/${tickets.id}`)
    await rightClick(row(urlaub.id))
    await page.click(page.$('sidebar-list-menu-trash'))
    expect(page.$('delete-list-text')!.textContent).toContain('„Urlaub“ mit 3 Einträgen kommt für 30 Tage in den Papierkorb.')
    await page.click(page.$('delete-list-confirm'))
    expect(calls('DELETE', `/api/lists/${urlaub.id}`)).toHaveLength(1)
    expect(names()).toEqual(['Eingang', 'Tickets'])
    expect(page.where()).toBe(`/lists/${tickets.id}`)
    await rightClick(row(tickets.id))
    await page.click(page.$('sidebar-list-menu-trash'))
    await page.click(page.$('delete-list-confirm'))
    expect(page.where()).toBe('/all')
  })
})

describe('MARK-2 the menu of a list with the keyboard (finding T3)', () => {
  it('MARK-2 AC-14: Shift+F10 or the menu key opens it, the arrows go through it, Escape closes it and gives the focus back', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    const link = row(list.id)
    act(() => link.focus())
    await press(link, 'F10', { shiftKey: true })
    expect(page.$('sidebar-list-menu')).not.toBeNull()
    expect(document.activeElement).toBe(page.$('sidebar-list-menu-rename'))
    await press(document.activeElement!, 'ArrowDown')
    expect(document.activeElement).toBe(page.$('sidebar-list-menu-look'))
    await press(document.activeElement!, 'Escape')
    expect(page.$('sidebar-list-menu')).toBeNull()
    expect(document.activeElement).toBe(link)
    // F10 alone is the browser's.
    await press(link, 'F10')
    expect(page.$('sidebar-list-menu')).toBeNull()
    await press(link, 'ContextMenu')
    expect(page.$('sidebar-list-menu')).not.toBeNull()
  })

  it('MARK-2 AC-14, EC-13: F2 renames and Delete asks before the trash, only where the person may', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const shared = page.server.shareIn('Küche', ANNA, 'edit')
    await page.open('/all')
    await press(row(list.id), 'F2')
    expect(page.$('list-rename')).not.toBeNull()
    await page.click(page.$('list-rename-cancel'))
    await press(row(list.id), 'Delete')
    expect(page.$('delete-list')).not.toBeNull()
    await page.click(page.$('delete-list')!.querySelector('button.nn-btn-quiet'))
    for (const other of [page.server.inbox, shared]) {
      await press(row(other.id), 'F2')
      await press(row(other.id), 'Delete')
    }
    expect(page.$('list-rename')).toBeNull()
    expect(page.$('delete-list')).toBeNull()
  })
})

describe('MARK-2 "…" at each list of the sidebar (finding T5)', () => {
  const more = (id: number) => row(id).closest('[data-testid="sidebar-list-row"]')!.querySelector<HTMLButtonElement>('[data-testid="sidebar-list-more"]')!

  it('MARK-2 AC-16: every list has "…", shown on pointing or focus and always on a touch screen, out of the tab order', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    const shared = page.server.shareIn('Küche', ANNA, 'read')
    await page.open('/all')
    for (const [id, name] of [[page.server.inbox.id, 'Eingang'], [list.id, 'Urlaub'], [shared.id, 'Küche']] as const) {
      const button = more(id)
      expect(button.getAttribute('aria-label')).toBe(`Menü von ${name}`)
      expect(button.getAttribute('aria-haspopup')).toBe('menu')
      expect(button.tabIndex).toBe(-1)
      // Hidden at rest; the row's pointer or focus shows it, a touch screen always.
      for (const look of ['hidden', 'group-hover/row:flex', 'group-focus-within/row:flex', 'pointer-coarse:flex']) expect(button.className.split(' ')).toContain(look)
      // Beside the list, not inside its link: a click on it opens no page.
      expect(row(id).contains(button)).toBe(false)
    }
  })

  it('MARK-2 AC-16: "…" opens the same menu as the right click and closes it again; the page stays', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/all')
    await rightClick(row(list.id))
    const byRightClick = entries()
    await act(async () => {
      document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    })
    await page.click(more(list.id))
    expect(entries()).toEqual(byRightClick)
    expect(page.where()).toBe('/all')
    // While its menu is open, "…" stays and says so.
    expect(more(list.id).getAttribute('aria-expanded')).toBe('true')
    expect(more(list.id).className.split(' ')).toContain('flex')
    expect(more(list.id).className.split(' ')).not.toContain('hidden')
    await page.click(more(list.id))
    expect(page.$('sidebar-list-menu')).toBeNull()
    expect(more(list.id).getAttribute('aria-expanded')).toBe('false')
    await page.click(more(list.id))
    await page.click(page.$('sidebar-list-menu-rename'))
    expect(page.$('list-rename')).not.toBeNull()
  })

  it('MARK-2 AC-16, AC-3: the number of unseen changes moves aside for "…", it never hides', async () => {
    const list = page.server.addList({ name: 'Urlaub', unseen: 4 })
    await page.open('/all')
    const count = row(list.id).querySelector('[data-testid="sidebar-list-unseen"]')!
    expect(count.className).not.toMatch(/hidden/)
    for (const room of ['group-hover/row:pr-9', 'group-focus-within/row:pr-9', 'pointer-coarse:pr-9']) expect(row(list.id).className.split(' ')).toContain(room)
    await page.click(more(list.id))
    expect(row(list.id).className.split(' ')).toContain('pr-9')
  })

  it('MARK-2 AC-16: on a phone the lists\' overview has "…" at each list too', async () => {
    windowWidth(true)
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open('/lists')
    const overview = page.$('lists-overview')!
    const button = overview.querySelector<HTMLButtonElement>(`[data-list="${list.id}"]`)!.closest('[data-testid="sidebar-list-row"]')!.querySelector<HTMLButtonElement>('[data-testid="sidebar-list-more"]')!
    expect(button.className.split(' ')).toContain('pointer-coarse:flex')
    await page.click(button)
    expect(entries()).toContain('Umbenennen')
  })
})
