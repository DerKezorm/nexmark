// @vitest-environment jsdom
/**
 * MARK-2 Listen as the page shows them: the dialog "Neue Liste" (AC-1, EC-1, EC-4), the sidebar with own and shared
 * lists, numbers and the inbox (AC-2, AC-3, AC-11, AC-13, EC-5), ordering by hand (AC-7), the own view (AC-8), the head
 * of a list (AC-10), "Liste bearbeiten" (AC-4, AC-9, AC-12, EC-3), deleting and the trash (AC-5, AC-6), names as text
 * (EC-2) and a list gone while open (EC-8). The server's side is `backend/tests/test_mark2.py`.
 */
import { act } from 'react'

import i18n from './i18n'
import { ANNA } from './lists/fakeServer'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page

beforeEach(async () => {
  windowWidth(false)
  page = await makePage()
})

afterEach(() => page.close())

const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body
const names = (testId: string) => [...sidebar().querySelectorAll(`[data-testid="${testId}"] [data-testid="sidebar-list-name"]`)].map((node) => node.textContent)
const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)

async function fire(element: Element | null, event: Event): Promise<void> {
  if (!element) throw new Error('nothing to fire at')
  await act(async () => {
    element.dispatchEvent(event)
  })
  await page.settle()
}

describe('MARK-2 the dialog "Neue Liste"', () => {
  it('MARK-2 AC-1, AC-17: "+" beside "MEINE LISTEN" opens the dialog with name, colour, symbol and the defaults; "Anlegen" makes the list', async () => {
    await page.open('/')
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-list"]'))
    const dialog = page.$('new-list')!
    expect(dialog).not.toBeNull()
    expect(document.querySelector('[role="dialog"]')!.getAttribute('aria-label')).toBe('Neue Liste')
    expect(dialog.querySelector('[data-part="color-field"]')).not.toBeNull()
    expect(dialog.querySelector('[data-part="symbol-picker"]')).not.toBeNull()
    expect(dialog.textContent).toContain('Vorgaben für neue Einträge')
    expect(dialog.textContent).toContain('Jeder Eintrag kann sie später für sich ändern.')
    expect(page.$('new-list-dead')!.textContent).toBe('Ob eine Seite tot ist, prüft nexmark für jeden Link einmal am Tag, auch ohne Wächter.')
    // No watcher by default.
    expect(page.$('watch-kind-none')!.getAttribute('aria-checked')).toBe('true')
    expect((page.$('watch-every') as HTMLSelectElement).disabled).toBe(true)
    await page.type(page.$('new-list-name'), 'Urlaub 2027')
    await page.click(dialog.querySelector('[data-part="color-field"] [data-color="green"]'))
    await page.click(dialog.querySelector('[data-part="symbol-picker"] [data-symbol="plane"]'))
    await page.click(page.$('watch-kind-price'))
    await page.click(page.$('new-list-create'))
    const [made] = calls('POST', '/api/lists')
    expect(made.body).toMatchObject({ name: 'Urlaub 2027', color: 'green', symbol: 'plane', watch_defaults: [{ kind: 'price', every: '6h' }] })
    expect(String((made.body as { key: string }).key)).toMatch(/^[0-9a-f]{24}$/)
    expect(page.$('new-list')).toBeNull()
    expect(page.where()).toMatch(/^\/lists\/\d+$/)
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'Urlaub 2027'])
  })

  it('MARK-2 AC-1: "Abbrechen" closes without a list', async () => {
    await page.open('/')
    await page.click(page.$('lists-first'))
    await page.type(page.$('new-list-name'), 'Nicht')
    await page.click(page.$('new-list-cancel'))
    expect(page.$('new-list')).toBeNull()
    expect(calls('POST', '/api/lists')).toHaveLength(0)
  })

  it('MARK-2 EC-1: no list without a name; blanks at the ends go', async () => {
    await page.open('/')
    await page.click(page.$('lists-first'))
    await page.type(page.$('new-list-name'), '   ')
    expect((page.$('new-list-create') as HTMLButtonElement).disabled).toBe(true)
    await page.type(page.$('new-list-name'), '  Wunschliste  ')
    await page.click(page.$('new-list-create'))
    expect(calls('POST', '/api/lists')[0].body).toMatchObject({ name: 'Wunschliste' })
  })

  it('MARK-2 EC-4: a double click on "Anlegen" sends once', async () => {
    page.server.hold.add('POST /api/lists')
    await page.open('/')
    await page.click(page.$('lists-first'))
    await page.type(page.$('new-list-name'), 'Tickets')
    await page.click(page.$('new-list-create'))
    await page.click(page.$('new-list-create'))
    expect(calls('POST', '/api/lists')).toHaveLength(1)
  })

  it('MARK-2 AC-1: a word watcher needs a word before "Anlegen"', async () => {
    await page.open('/')
    await page.click(page.$('lists-first'))
    await page.type(page.$('new-list-name'), 'Konzerte')
    await page.click(page.$('watch-kind-word_appears'))
    expect((page.$('new-list-create') as HTMLButtonElement).disabled).toBe(true)
    await page.type(page.$('watch-words'), 'ausverkauft, sold out')
    await page.click(page.$('new-list-create'))
    expect(calls('POST', '/api/lists')[0].body).toMatchObject({ watch_defaults: [{ kind: 'word_appears', words: ['ausverkauft', 'sold out'] }] })
  })
})

describe('MARK-2 the sidebar\'s buttons after the first test (finding T4)', () => {
  it('MARK-1 AC-8: "+ Neuer Link" opens "Link speichern" for the list open now, elsewhere for the inbox', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open(`/lists/${list.id}`)
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-link"]'))
    expect(page.$('save-dialog')).not.toBeNull()
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(list.id))
    await page.click(page.$('save-cancel'))
    // On a tab of "Liste bearbeiten" it is still that list.
    await page.click(page.$('list-more'))
    await page.click(page.$('list-menu-edit'))
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-link"]'))
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(list.id))
    await page.click(page.$('save-cancel'))
    await page.click(sidebar().querySelector('[data-testid="sidebar-all"]'))
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-link"]'))
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(page.server.inbox.id))
  })

  it('MARK-1 AC-8: on a list with "Lesen" "+ Neuer Link" saves into the inbox, never into the list', async () => {
    const list = page.server.shareIn('Rezepte', ANNA, 'read')
    await page.open(`/lists/${list.id}`)
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-link"]'))
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(page.server.inbox.id))
    expect([...(page.$('save-list') as HTMLSelectElement).options].map((option) => option.textContent)).not.toContain('Rezepte')
    // The dialog has a list it may save into: "Speichern" waits only for the address.
    await page.type(page.$('save-url'), 'https://example.com/rezept')
    expect((page.$('save-go') as HTMLButtonElement).disabled).toBe(false)
  })

  it('MARK-1 AC-8: "Ersten Link speichern" on the empty start opens "Link speichern" for the inbox', async () => {
    await page.open('/')
    await page.click(page.$('lists-first-link'))
    expect((page.$('save-list') as HTMLSelectElement).value).toBe(String(page.server.inbox.id))
  })

  it('MARK-2 AC-17, EC-7: on a phone the lists\' overview has "+ Neuer Link" on top and "+" for a new list beside "MEINE LISTEN"', async () => {
    windowWidth(true)
    await page.open('/lists')
    const overview = page.$('lists-overview')!
    expect(page.$('lists-overview-link')!.textContent).toBe('Neuer Link')
    const plus = page.$('lists-overview-new')!
    expect(plus.getAttribute('aria-label')).toBe('Neue Liste')
    expect(plus.parentElement!.querySelector('h2')!.textContent).toBe('Meine Listen')
    expect(overview.contains(plus)).toBe(true)
    await page.click(plus)
    expect(page.$('new-list')).not.toBeNull()
    await page.click(page.$('new-list-cancel'))
    await page.click(page.$('lists-overview-link'))
    expect(page.$('save-dialog')).not.toBeNull()
  })
})

describe('MARK-2 the sidebar', () => {
  it('MARK-2 AC-13, EC-5: the inbox first, "Noch keine eigenen Listen" as drawn (finding T6), "Alle Einträge" 0, the empty start', async () => {
    await page.open('/')
    expect(names('sidebar-own-lists')).toEqual(['Eingang'])
    expect(sidebar().querySelector('[data-testid="sidebar-no-lists"]')!.textContent).toBe('Noch keine eigenen Listen')
    expect(sidebar().querySelector('[data-testid="sidebar-all-count"]')!.textContent).toBe('0')
    expect(sidebar().querySelector('[data-testid="sidebar-shared"]')).toBeNull()
    expect(page.$('lists-home')).not.toBeNull()
    expect((page.$('lists-first') as HTMLButtonElement).disabled).toBe(false)
  })

  it('MARK-2 EC-5: in English it says "No lists of your own yet" (finding T6)', async () => {
    await page.open('/')
    await act(async () => {
      await i18n.changeLanguage('en')
    })
    await page.settle()
    expect(sidebar().querySelector('[data-testid="sidebar-no-lists"]')!.textContent).toBe('No lists of your own yet')
  })

  it('MARK-2 AC-2, AC-3: own lists with colour, symbol and unseen changes; shared ones with the owner\'s picture', async () => {
    page.server.addList({ name: 'Urlaub', color: 'blue', symbol: 'plane', unseen: 4 })
    page.server.addList({ name: 'Rezepte', color: 'grey', symbol: 'utensils' })
    page.server.shareIn('Küche neu', ANNA, 'edit')
    await page.open('/all')
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'Urlaub', 'Rezepte'])
    expect(names('sidebar-shared-lists')).toEqual(['Küche neu'])
    expect(sidebar().querySelector('[data-testid="sidebar-shared"] h2')!.textContent).toBe('Mit mir geteilt')
    const own = [...sidebar().querySelectorAll('[data-testid="sidebar-list"]')]
    expect(own[0].querySelector('[data-symbol]')!.getAttribute('data-symbol')).toBe('plane')
    expect(own[0].querySelector('[data-symbol]')!.getAttribute('data-color')).toBe('#60a5fa')
    expect(own[0].querySelector('[data-testid="sidebar-list-unseen"]')!.textContent).toBe('4')
    expect(own[1].querySelector('[data-testid="sidebar-list-unseen"]')).toBeNull()
    const shared = sidebar().querySelector('[data-testid="sidebar-shared-lists"] [data-testid="sidebar-list"]')!
    // The owner's picture (the letter while there is none).
    expect(shared.textContent).toContain('A')
    expect(shared.querySelector('[data-symbol]')).toBeNull()
  })

  it('MARK-2 AC-11: "Alle Einträge" with its number; the start shows the home page once there is a list', async () => {
    page.server.addList({ name: 'Urlaub' })
    page.server.allEntries = 23
    await page.open('/')
    expect(page.$('lists-home')).toBeNull()
    // Since MARK-21 the home page stands at `/` in place of "Alle Einträge", which keeps its own place.
    expect(page.$('home-page')).not.toBeNull()
    expect(sidebar().querySelector('[data-testid="sidebar-all"]')!.textContent).toContain('Alle Einträge')
    expect(sidebar().querySelector('[data-testid="sidebar-all-count"]')!.textContent).toBe('23')
  })

  it('MARK-2 AC-7: dragging a list puts it in its new place; the inbox stays on top', async () => {
    const a = page.server.addList({ name: 'A' })
    page.server.addList({ name: 'B' })
    const c = page.server.addList({ name: 'C' })
    await page.open('/all')
    const link = (id: number) => sidebar().querySelector(`[data-list="${id}"]`)!
    expect(link(page.server.inbox.id).getAttribute('draggable')).toBe('false')
    await fire(link(c.id), new Event('dragstart', { bubbles: true }))
    // Onto the upper edge of A: before it (the middle hangs a list below another since MARK-22 AC-3).
    const box = link(a.id) as HTMLElement
    box.getBoundingClientRect = () => ({ top: 100, height: 40, bottom: 140, left: 0, right: 200, width: 200, x: 0, y: 100, toJSON: () => ({}) })
    await fire(box, new MouseEvent('dragover', { bubbles: true, cancelable: true, clientY: 102 }))
    await fire(box, new MouseEvent('drop', { bubbles: true, cancelable: true, clientY: 102 }))
    expect(calls('PUT', `/api/lists/${c.id}/parent`).at(-1)!.body).toEqual({ parent: null, before: a.id })
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'C', 'A', 'B'])
    // With the keyboard: Alt and the arrow keys.
    await fire(link(a.id), new KeyboardEvent('keydown', { key: 'ArrowUp', altKey: true, bubbles: true }))
    expect(calls('PUT', `/api/lists/${a.id}/parent`).at(-1)!.body).toEqual({ parent: null, before: c.id })
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'A', 'C', 'B'])
  })

  it('MARK-2 EC-2: a name with HTML and emoji shows as text', async () => {
    page.server.shareIn('<b>x</b> 🎒', ANNA, 'read')
    await page.open('/all')
    expect(names('sidebar-shared-lists')).toEqual(['<b>x</b> 🎒'])
    expect(sidebar().querySelector('[data-testid="sidebar-shared-lists"] b')).toBeNull()
  })
})

describe('MARK-2 one list', () => {
  it('MARK-2 AC-10: the head names shares with their level, the watcher default, "…"', async () => {
    const list = page.server.addList({ name: 'Urlaub 2027', shared_with: [{ ...ANNA, level: 'edit' }], watch_defaults: [{ kind: 'price', every: '6h', price_when: 'falls' }] })
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-name')!.textContent).toBe('Urlaub 2027')
    expect(page.$$('list-head-share').map((node) => node.textContent)).toEqual(['Anna: Bearbeiten'])
    expect(page.$('list-head-watch')!.textContent).toBe('Wächter-Vorgabe: Preis · alle 6 Std.')
    expect(page.$('list-head-phone')!.textContent).toBe('mit Anna · Preis · alle 6 Std.')
    expect(page.$('list-more')).not.toBeNull()
  })

  it('MARK-2 AC-10: a list without a watcher default says so; a shared one names its owner', async () => {
    const list = page.server.shareIn('Küche', ANNA, 'read')
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-head-watch')!.textContent).toBe('Wächter-Vorgabe: keine')
    // Since MARK-10 AC-9: "Von <Besitzer> · du: <Recht>", nobody else.
    expect(page.$('list-head-from')!.textContent).toBe('Von Anna · du: Lesen')
    expect(page.$$('list-head-share')).toEqual([])
  })

  it('MARK-2 AC-8: the own view is kept by the server; the owner\'s default shows until one chooses', async () => {
    const list = page.server.shareIn('Ideen', ANNA, 'read')
    list.default_view = 'tiles'
    list.view = 'tiles'
    await page.open(`/lists/${list.id}`)
    expect(page.$('list-page')!.getAttribute('data-view')).toBe('tiles')
    expect(page.$('list-view-tiles')!.getAttribute('aria-checked')).toBe('true')
    await page.click(page.$('list-view-rows'))
    expect(calls('PUT', `/api/lists/${list.id}/view`).at(-1)!.body).toEqual({ view: 'rows' })
    expect(page.$('list-page')!.getAttribute('data-view')).toBe('rows')
  })

  it('MARK-2 AC-13, EC-3: the inbox and a shared list have no "Liste löschen"; the own list has', async () => {
    const own = page.server.addList({ name: 'Urlaub' })
    const shared = page.server.shareIn('Küche', ANNA, 'edit')
    for (const [id, deletable] of [[page.server.inbox.id, false], [shared.id, false], [own.id, true]] as const) {
      await page.open(`/lists/${id}`)
      await page.click(page.$('list-more'))
      expect(page.$('list-menu-edit')).not.toBeNull()
      expect(page.$('list-menu-delete') !== null).toBe(deletable)
      page.close()
      page = await makePage()
      page.server.lists = []
      page.server.addList({ name: '', inbox: true, symbol: 'inbox', color: 'grey', id })
      page.server.addList({ ...own })
      page.server.addList({ ...shared })
    }
  })

  it('MARK-2 AC-5: deleting asks with the number of entries and takes the list away', async () => {
    const list = page.server.addList({ name: 'Urlaub', entries: 7, shared_with: [{ ...ANNA, level: 'edit' }] })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-more'))
    await page.click(page.$('list-menu-delete'))
    expect(page.$('delete-list-text')!.textContent).toBe('„Urlaub“ mit 7 Einträgen kommt für 30 Tage in den Papierkorb. Bis dahin kannst du sie zurückholen, danach ist sie endgültig weg.')
    expect(page.$('delete-list')!.textContent).toContain('Alle, mit denen du sie geteilt hast, sehen sie dann nicht mehr.')
    await page.click(page.$('delete-list-confirm'))
    expect(calls('DELETE', `/api/lists/${list.id}`)).toHaveLength(1)
    expect(page.where()).toBe('/all')
    expect(names('sidebar-own-lists')).toEqual(['Eingang'])
  })

  it('MARK-2 AC-6: the trash shows the own deleted lists; "Wiederherstellen" brings one back', async () => {
    const list = page.server.addList({ name: 'Urlaub', entries: 1 })
    list.deleted_at = new Date().toISOString()
    await page.open('/trash')
    expect(page.$$('trash-list')).toHaveLength(1)
    expect(page.$('trash-list')!.textContent).toContain('Urlaub')
    expect(page.$('trash-list')!.textContent).toContain('1 Eintrag')
    await page.click(page.$('trash-list-restore'))
    expect(calls('POST', `/api/lists/trash/${list.id}/restore`)).toHaveLength(1)
    expect(page.where()).toBe(`/lists/${list.id}`)
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'Urlaub'])
  })

  it('MARK-2 EC-8: a list deleted while open says so at the next step and keeps nothing half', async () => {
    const list = page.server.shareIn('Küche', ANNA, 'edit')
    await page.open(`/lists/${list.id}`)
    list.deleted_at = new Date().toISOString()
    await page.click(page.$('list-view-tiles'))
    expect(page.$('list-gone')!.textContent).toContain('Diese Liste ist nicht mehr da')
    expect(names('sidebar-shared-lists')).toEqual([])
  })
})

describe('MARK-2 "Liste bearbeiten"', () => {
  it('MARK-2 AC-9: four tabs, "‹ Name" back', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open(`/lists/${list.id}`)
    await page.click(page.$('list-more'))
    await page.click(page.$('list-menu-edit'))
    expect(page.where()).toBe(`/lists/${list.id}/edit/general`)
    expect(['general', 'watchers', 'notify', 'share'].map((tab) => page.$(`edit-tab-${tab}`)!.textContent)).toEqual(['Allgemein', 'Wächter', 'Meine Meldungen', 'Teilen'])
    expect(page.$('edit-back')!.textContent).toBe('Urlaub')
    // MARK-8 brings "Meine Meldungen", MARK-10 "Teilen".
    await page.click(page.$('edit-tab-notify'))
    expect(page.$('list-notify')).not.toBeNull()
    await page.click(page.$('edit-tab-share'))
    expect(page.$('share-tab')).not.toBeNull()
    await page.click(page.$('edit-back'))
    expect(page.where()).toBe(`/lists/${list.id}`)
  })

  it('MARK-2 AC-4: the owner renames and redesigns; "Verwerfen" and "Speichern" act on the open tab', async () => {
    const list = page.server.addList({ name: 'Urlaub' })
    await page.open(`/lists/${list.id}/edit/general`)
    expect((page.$('edit-save') as HTMLButtonElement).disabled).toBe(true)
    await page.type(page.$('edit-name'), 'Urlaub 2027')
    await page.click(document.querySelector('[data-part="color-field"] [data-color="orange"]'))
    await page.click(page.$('edit-view-tiles'))
    await page.click(page.$('edit-discard'))
    expect((page.$('edit-name') as HTMLInputElement).value).toBe('Urlaub')
    await page.type(page.$('edit-name'), 'Urlaub 2027')
    await page.click(page.$('edit-view-tiles'))
    await page.click(page.$('edit-save'))
    expect(calls('PATCH', `/api/lists/${list.id}`).at(-1)!.body).toEqual({ name: 'Urlaub 2027', default_view: 'tiles' })
    expect(names('sidebar-own-lists')).toEqual(['Eingang', 'Urlaub 2027'])
  })

  it('MARK-2 AC-13: the inbox\'s name cannot be changed', async () => {
    await page.open(`/lists/${page.server.inbox.id}/edit/general`)
    expect((page.$('edit-name') as HTMLInputElement).disabled).toBe(true)
    expect((page.$('edit-name') as HTMLInputElement).value).toBe('Eingang')
  })

  it('MARK-2 EC-3: edit and read see "Allgemein" without a way to change it', async () => {
    const list = page.server.shareIn('Küche', ANNA, 'edit')
    await page.open(`/lists/${list.id}/edit/general`)
    expect(page.$('edit-general-read')).not.toBeNull()
    expect(page.$('edit-name')).toBeNull()
    expect(page.$('edit-save')).toBeNull()
  })

  it('MARK-2 AC-12: edit changes and saves the watchers\' defaults; read only sees them', async () => {
    const editable = page.server.shareIn('Küche', ANNA, 'edit')
    const readable = page.server.shareIn('Rezepte', ANNA, 'read')
    readable.watch_defaults = [{ kind: 'any', every: '1d' }]
    await page.open(`/lists/${editable.id}/edit/watchers`)
    expect(page.$('edit-watchers')!.textContent).toContain('Vorgaben für Einträge dieser Liste')
    // MARK-5 docks its own tab on (several watchers with price, words and "auf bestehende anwenden").
    await page.click(page.$('spec-add'))
    await page.click(page.$('spec-kind-price-0'))
    await page.click(page.$('edit-save'))
    expect(calls('PUT', `/api/lists/${editable.id}/watch-defaults`).at(-1)!.body).toEqual({ watch_defaults: [{ kind: 'price', every: '6h', price_when: 'falls' }], apply: false })
    page.close()
    page = await makePage()
    page.server.addList({ ...readable })
    await page.open(`/lists/${readable.id}/edit/watchers`)
    expect(page.$('edit-watchers-read')).not.toBeNull()
    expect(page.$$('spec-card')).toHaveLength(1)
    expect(page.$('edit-save')).toBeNull()
    expect(page.$('spec-add')).toBeNull()
    expect((page.$('spec-kind-any-0') as HTMLInputElement).disabled).toBe(true)
  })

  it('MARK-2 AC-12: only the beats the server allows are offered', async () => {
    page.server.allowed = ['1h', '6h', '1d', '7d']
    await page.open('/')
    await page.click(page.$('lists-first'))
    await page.click(page.$('watch-kind-any'))
    expect([...(page.$('watch-every') as HTMLSelectElement).options].map((option) => option.textContent)).toEqual(['jede Stunde', 'alle 6 Stunden', 'täglich', 'wöchentlich'])
  })
})
