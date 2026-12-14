// @vitest-environment jsdom
/**
 * MARK-2 symbol and colour of a list as nexnotes has them for its folders (finding T9): the kit's dialog "Symbol und
 * Farbe" from the menu (AC-15), the kit's fields in "Neue Liste" and "Allgemein" (AC-1, AC-4), the mark wherever a
 * list shows (AC-18), and lists stored before T9 (EC-15). The server's side: `backend/tests/test_mark2.py`.
 */
import { act } from 'react'

import { readableColor } from './lib/color'
import { makePage, windowWidth, type Page } from './lists/harness'

let page: Page

beforeEach(async () => {
  windowWidth(false)
  localStorage.clear()
  page = await makePage()
})

afterEach(() => page.close())

const sidebar = () => page.$$('shell-sidebar')[0] ?? document.body
const calls = (method: string, path: string) => page.server.calls.filter((call) => call.method === method && call.path === path)
const row = (id: number) => sidebar().querySelector<HTMLElement>(`[data-list="${id}"]`)!
const colors = (root: Element) => [...root.querySelectorAll<HTMLElement>('[data-part="color-field"] [role="radio"]')]
const chosenColors = (root: Element) => colors(root).filter((swatch) => swatch.getAttribute('aria-checked') === 'true').map((swatch) => swatch.dataset.color)
const symbol = (root: Element, name: string) => root.querySelector<HTMLElement>(`[data-part="symbol-picker"] [data-symbol="${name}"]`)
const button = (root: Element, text: string) => [...root.querySelectorAll('button')].find((each) => each.textContent?.trim() === text) ?? null
const mark = (root: Element | null) => root?.querySelector<SVGElement>('svg[data-symbol]') ?? null

async function openLook(id: number): Promise<HTMLElement> {
  await act(async () => {
    row(id).dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 40, clientY: 80 }))
  })
  await page.settle()
  await page.click(page.$('sidebar-list-menu-look'))
  return page.$('list-look')!
}

async function key(element: Element | null, name: string): Promise<void> {
  await act(async () => {
    element!.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))
  })
  await page.settle()
}

describe('MARK-2 the dialog "Symbol und Farbe" (finding T9)', () => {
  it('MARK-2 AC-15: the menu opens the kit\'s dialog with the palette, "Ohne Farbe", one colour chosen, every symbol with search and groups; only what changed is stored', async () => {
    const list = page.server.addList({ name: 'Urlaub', color: 'blue', symbol: 'bookmark' })
    await page.open('/all')
    const dialog = await openLook(list.id)
    expect(dialog.getAttribute('role')).toBe('dialog')
    expect(dialog.textContent).toContain('Symbol und Farbe')
    expect(page.$('look-preview')!.textContent).toBe('Urlaub')
    // Twelve colours and "Ohne Farbe" first; exactly one carries the choice (the finding: two looked chosen).
    expect(colors(dialog).map((swatch) => swatch.dataset.color)).toEqual(['', 'honey', 'orange', 'red', 'berry', 'violet', 'blue', 'sky', 'teal', 'green', 'lime', 'gray', 'silver'])
    expect(colors(dialog)[0].getAttribute('aria-label')).toBe('Ohne Farbe')
    expect(chosenColors(dialog)).toEqual(['blue'])
    // Every symbol of the catalogue in its groups, and a search over their names.
    expect(dialog.querySelectorAll('[data-part="symbol-picker"] [data-symbol]').length).toBeGreaterThanOrEqual(250)
    expect(dialog.querySelectorAll('[data-group]').length).toBeGreaterThan(3)
    expect(dialog.textContent).toContain('Haushalt')
    await page.type(dialog.querySelector('[data-testid="symbol-search"]'), 'Flugzeug')
    await page.click(symbol(dialog, 'plane'))
    expect(mark(page.$('look-preview'))!.dataset.symbol).toBe('plane')
    expect(calls('PATCH', `/api/lists/${list.id}`)).toHaveLength(0)
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/lists/${list.id}`).map((call) => call.body)).toEqual([{ symbol: 'plane' }])
    expect(page.$('list-look')).toBeNull()
    expect(mark(row(list.id))!.dataset.symbol).toBe('plane')
  })

  it('MARK-2 AC-15: an own colour as #rrggbb is stored in lower case and kept among the colours used last for the account; "Ohne Farbe" stores none', async () => {
    const list = page.server.addList({ name: 'Urlaub', color: 'blue' })
    const other = page.server.addList({ name: 'Küche', color: 'green' })
    await page.open('/all')
    let dialog = await openLook(list.id)
    const hex = dialog.querySelector<HTMLInputElement>('[data-testid="color-hex"]')!
    await page.type(hex, '#1E3A8A')
    await key(hex, 'Enter')
    expect(page.$('list-look')).not.toBeNull()
    expect(chosenColors(dialog)).toEqual(['#1e3a8a'])
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/lists/${list.id}`).map((call) => call.body)).toEqual([{ color: '#1e3a8a' }])
    const kept = Object.keys(localStorage).filter((name) => name.startsWith('nexmark.list.colors.'))
    expect(kept).toEqual(['nexmark.list.colors.1'])
    // The next dialog offers it again, beside the palette.
    dialog = await openLook(other.id)
    expect(colors(dialog).map((swatch) => swatch.dataset.color)).toContain('#1e3a8a')
    await page.click(colors(dialog)[0])
    await page.click(button(dialog, 'Speichern'))
    expect(calls('PATCH', `/api/lists/${other.id}`).map((call) => call.body)).toEqual([{ color: '' }])
  })

  it('MARK-2 AC-15: "Abbrechen" stores nothing; saving without a change closes without a call', async () => {
    const list = page.server.addList({ name: 'Urlaub', color: 'teal', symbol: 'star' })
    await page.open('/all')
    let dialog = await openLook(list.id)
    await page.click(symbol(dialog, 'sofa'))
    await page.click(button(dialog, 'Abbrechen'))
    expect(page.$('list-look')).toBeNull()
    dialog = await openLook(list.id)
    await page.click(button(dialog, 'Speichern'))
    expect(page.$('list-look')).toBeNull()
    expect(page.server.calls.filter((call) => call.method === 'PATCH')).toHaveLength(0)
  })

  it('MARK-2 EC-15: colours from before T9 read as the palette names them: amber as honey, the inbox\'s grey as no colour; opening and saving changes nothing', async () => {
    const list = page.server.addList({ name: 'Alt', color: 'amber', symbol: 'ticket' })
    const grey = page.server.addList({ name: 'Grau', color: 'grey', symbol: 'heart' })
    await page.open('/all')
    expect(mark(row(list.id))!.dataset.color).toBe('#f2c14e')
    expect(mark(row(grey.id))!.dataset.color).toBe('#9a9aa8')
    expect(mark(row(page.server.inbox.id))!.dataset.color).toBe('var(--color-mist-500)')
    expect(mark(row(page.server.inbox.id))!.dataset.symbol).toBe('inbox')
    let dialog = await openLook(list.id)
    expect(chosenColors(dialog)).toEqual(['honey'])
    await page.click(button(dialog, 'Speichern'))
    dialog = await openLook(page.server.inbox.id)
    expect(chosenColors(dialog)).toEqual([''])
    await page.click(button(dialog, 'Speichern'))
    expect(page.server.calls.filter((call) => call.method === 'PATCH')).toHaveLength(0)
  })
})

describe('MARK-2 the mark of a list (finding T9)', () => {
  it('MARK-2 AC-18: sidebar, head and "Liste bearbeiten" draw the symbol in its colour, an own colour readable on both looks, none in the dimmed text colour', async () => {
    const own = page.server.addList({ name: 'Eigen', color: '#1e3a8a', symbol: 'sofa' })
    const none = page.server.addList({ name: 'Ohne', color: '', symbol: 'plane' })
    const odd = page.server.addList({ name: 'Fremd', color: 'blue', symbol: 'not-a-symbol' })
    await page.open(`/lists/${own.id}`)
    expect(mark(row(own.id))!.dataset.symbol).toBe('sofa')
    expect(mark(row(own.id))!.dataset.color).toBe(readableColor('#1e3a8a'))
    expect(readableColor('#1e3a8a')).not.toBe('#1e3a8a')
    expect(mark(row(none.id))!.dataset.color).toBe('var(--color-mist-500)')
    expect(mark(row(odd.id))!.dataset.symbol).toBe('bookmark')
    expect(mark(page.$('list-page')!.querySelector('header'))!.dataset.symbol).toBe('sofa')
    await page.open(`/lists/${own.id}/edit/general`)
    expect(mark(page.$('edit-list')!.querySelector('h1'))!.dataset.symbol).toBe('sofa')
  })
})

describe('MARK-2 "Neue Liste" and "Allgemein" (finding T9)', () => {
  it('MARK-2 AC-1: "Neue Liste" has the kit\'s fields; it starts without colour and with the bookmark and makes the list as chosen', async () => {
    await page.open('/')
    await page.click(sidebar().querySelector('[data-testid="sidebar-new-list"]'))
    const dialog = page.$('new-list')!
    expect(chosenColors(dialog)).toEqual([''])
    expect(symbol(dialog, 'bookmark')!.getAttribute('aria-checked')).toBe('true')
    expect(mark(page.$('new-list-preview'))!.dataset.symbol).toBe('bookmark')
    await page.type(page.$('new-list-name'), 'Reisen')
    await page.click(colors(dialog).find((swatch) => swatch.dataset.color === 'sky')!)
    await page.type(dialog.querySelector('[data-testid="symbol-search"]'), 'Flugzeug')
    await page.click(symbol(dialog, 'plane'))
    expect(mark(page.$('new-list-preview'))!.dataset.color).toBe('#38bdf8')
    await page.click(page.$('new-list-create'))
    expect(calls('POST', '/api/lists')[0].body).toMatchObject({ name: 'Reisen', color: 'sky', symbol: 'plane' })
  })

  it('MARK-2 AC-4, EC-15: "Allgemein" has the same fields; an old key changes nothing unless the owner picks anew', async () => {
    const list = page.server.addList({ name: 'Urlaub', color: 'amber', symbol: 'star' })
    await page.open(`/lists/${list.id}/edit/general`)
    const tab = page.$('edit-general')!
    expect(chosenColors(tab)).toEqual(['honey'])
    expect((page.$('edit-save') as HTMLButtonElement).disabled).toBe(true)
    await page.click(colors(tab).find((swatch) => swatch.dataset.color === 'berry')!)
    await page.click(symbol(tab, 'gift'))
    expect(mark(page.$('edit-look-preview'))!.dataset.symbol).toBe('gift')
    await page.click(page.$('edit-save'))
    expect(calls('PATCH', `/api/lists/${list.id}`).at(-1)!.body).toEqual({ color: 'berry', symbol: 'gift' })
  })
})
