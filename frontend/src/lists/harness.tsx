/**
 * The page with a stand-in server, for the tests of the lists (`mark2.test.tsx` and later): the whole
 * app as the browser gets it, with the lists docked on, at a given address. Only for tests.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, useLocation } from 'react-router-dom'

import App from '../App'
import { accountChanged } from '../state/account'
import { AuthProvider } from '../state/auth'
import i18n from '../i18n'
import { FakeServer } from './fakeServer'
import './register'
import '../entries/register'
import '../archive/register'
import '../watchers/register'
import '../alive/register'
import '../changes/register'
import '../notify/register'
import '../search/register'
import '../tags/register'
import '../home/register'
import '../quicksave/register'
import '../sharing/register'
import '../talk/register'
import '../guest/register'
import '../feeds/register'
import '../entryguest/register'
import { FakeEntries } from '../entries/fakeEntries'
import { FakeArchive } from '../archive/fakeArchive'
import { FakeWatchers } from '../watchers/fakeWatchers'
import { FakeSearch } from '../search/fakeSearch'
import { FakeTags } from '../tags/fakeTags'
import { FakeHome } from '../home/fakeHome'

// eslint-disable-next-line react-refresh/only-export-components -- a file of tests, never refreshed
function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

export type Page = {
  server: FakeServer
  /** The entries' answers (MARK-3). */
  entries: FakeEntries
  /** The archive's answers (MARK-4). */
  archive: FakeArchive
  /** The watchers' answers (MARK-5). */
  watchers: FakeWatchers
  /** The search's answers (MARK-9). */
  search: FakeSearch
  home: FakeHome
  box: HTMLDivElement
  open: (at: string) => Promise<void>
  close: () => void
  $: (testId: string) => HTMLElement | null
  $$: (testId: string) => HTMLElement[]
  where: () => string
  settle: () => Promise<void>
  click: (element: Element | null) => Promise<void>
  type: (element: Element | null, value: string) => Promise<void>
}

export async function settle(): Promise<void> {
  for (let i = 0; i < 30; i++) await act(async () => await Promise.resolve())
}

/** A narrow window (a phone) or a wide one, as `matchMedia` answers it. */
export function windowWidth(phone: boolean): void {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      matches: query.includes('max-width') ? phone : false,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      onchange: null,
      dispatchEvent: () => false,
    }),
  })
}

export async function makePage(): Promise<Page> {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  const server = new FakeServer()
  const entries = new FakeEntries(server)
  const archive = new FakeArchive(server, entries)
  const watchers = new FakeWatchers(server, entries)
  const search = new FakeSearch(server, entries)
  new FakeTags(server, entries)
  const home = new FakeHome(server, entries)
  // MARK-8: every list and entry answers its notices as they are by default; a test's own answer comes first.
  const beats = { price: 'now', word: 'now', dead: 'now', any: 'daily' }
  server.extra.unshift((_method, path) => {
    if (/^\/api\/lists\/\d+\/notify$/.test(path))
      return [200, { beats, ways: null, bundle: true, account_ways: [], ready: { mail: false, ntfy: false, nexsift: false }, entries: [], others: [], defaults: beats }]
    if (/^\/api\/entries\/\d+\/notify$/.test(path)) return [200, { beat: null, quiet_through: false, mail_off: false, list_beats: beats }]
    return null
  })
  vi.stubGlobal('fetch', vi.fn(server.fetch))
  accountChanged()
  const box = document.createElement('div')
  document.body.append(box)
  let root: Root | null = null
  await i18n.changeLanguage('de')
  const $ = (testId: string) => document.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
  const $$ = (testId: string) => [...document.querySelectorAll<HTMLElement>(`[data-testid="${testId}"]`)]
  return {
    server,
    entries,
    archive,
    watchers,
    search,
    home,
    box,
    $,
    $$,
    settle,
    where: () => $('where')?.textContent ?? '',
    open: async (at: string) => {
      // One root per box: a second open would otherwise leave the first one rendering after the test ends.
      if (root) act(() => root!.unmount())
      root = createRoot(box)
      await act(async () =>
        root!.render(
          <MemoryRouter initialEntries={[at]}>
            <AuthProvider>
              <App />
              <Where />
            </AuthProvider>
          </MemoryRouter>,
        ),
      )
      await settle()
    },
    close: () => {
      if (root) act(() => root!.unmount())
      box.remove()
      accountChanged()
      vi.unstubAllGlobals()
    },
    click: async (element: Element | null) => {
      if (!element) throw new Error('nothing to click')
      await act(async () => (element as HTMLElement).click())
      await settle()
    },
    type: async (element: Element | null, value: string) => {
      if (!element) throw new Error('nothing to type into')
      const input = element as HTMLInputElement
      const kind = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement
      const setter = Object.getOwnPropertyDescriptor(kind.prototype, 'value')!.set!
      await act(async () => {
        setter.call(input, value)
        input.dispatchEvent(new Event('input', { bubbles: true }))
      })
      await settle()
    },
  }
}
