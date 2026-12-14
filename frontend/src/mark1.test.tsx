// @vitest-environment jsdom
/**
 * MARK-1, the frame as the page shows it: the shell with the sidebar after the drawing (AC-2), the empty start word
 * for word with its three ways (AC-3), the settings with "‹ Zurück zu nexmark", their areas in the plan's order and
 * SERVER for the operator only (AC-6), the sign-in for a visitor without a session and the pages of a public link
 * outside it (AC-7), a session that ends during the work (EC-1), and the phone width (EC-5). The server's side is
 * `backend/tests/test_mark1.py`.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, useLocation } from 'react-router-dom'

import App from './App'
import { SIGNED_OUT_EVENT } from './api/client'
import { ACTIONS, addSettingsCard, GUEST_ROUTES, SETTINGS_CARDS, SIDEBAR_LISTS, SIDEBAR_PLACES } from './extensions'
import i18n, { BUILT_IN } from './i18n'
import { AuthProvider } from './state/auth'

const SENTENCE_DE =
  'Lege eine Liste an, etwa \u201eUrlaub\u201c oder \u201eWunschliste\u201c, und speichere Links hinein. Auf Wunsch sagt dir nexmark Bescheid, wenn sich eine Seite, ein Preis oder ein Wort darauf ändert.'

let role: 'member' | 'operator' = 'member'
let signedIn = true
let language = ''
let root: Root
let box: HTMLDivElement

const ME = () => ({
  id: 1, name: 'tester', display_name: 'Tester', email: 'tester@example.com', email_confirmed: true, sign_in: 'password', language,
  two_factor: false, two_factor_recovery_left: 0, version: '0.1.0', whats_new_seen: '0.1.0', theme: 'system', role,
})

function answer(path: string, init?: RequestInit): unknown {
  const url = path.split('?')[0]
  if (url === '/api/me/language' && init?.method === 'PUT') {
    language = (JSON.parse(String(init.body)) as { language: string }).language
    return ME()
  }
  const answers: Record<string, unknown> = {
    '/api/setup': { needs_setup: false, signed_in: signedIn, code_required: true, version: '0.1.0', min_password: 12 },
    '/api/auth/me': ME(),
    '/api/auth/methods': { password: true, providers: [], passkeys: false },
    '/api/locales': [
      { code: 'de', name: 'Deutsch', keys: 0, built_in: true, own: false },
      { code: 'en', name: 'English', keys: 0, built_in: true, own: false },
    ],
  }
  return answers[url]
}

beforeEach(async () => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  role = 'member'
  signedIn = true
  language = ''
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const found = answer(String(input), init)
      if (found === undefined && !signedIn) return new Response(JSON.stringify({ detail: { code: 'sign_in_required' } }), { status: 401, headers: { 'Content-Type': 'application/json' } })
      return new Response(JSON.stringify(found ?? []), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }),
  )
  box = document.createElement('div')
  document.body.append(box)
  root = createRoot(box)
  await i18n.changeLanguage('de')
})

afterEach(() => {
  act(() => root.unmount())
  box.remove()
  vi.unstubAllGlobals()
  delete ACTIONS.newList
  delete ACTIONS.newLink
  delete SIDEBAR_LISTS.own
  delete SIDEBAR_LISTS.shared
  SIDEBAR_PLACES.length = 0
  for (const slug of Object.keys(SETTINGS_CARDS)) delete SETTINGS_CARDS[slug]
  GUEST_ROUTES.length = 0
})

async function settle(): Promise<void> {
  for (let i = 0; i < 25; i++) await act(async () => await Promise.resolve())
}

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

async function open(at: string): Promise<void> {
  await act(async () =>
    root.render(
      <MemoryRouter initialEntries={[at]}>
        <AuthProvider>
          <App />
          <Where />
        </AuthProvider>
      </MemoryRouter>,
    ),
  )
  await settle()
}

const $ = (testId: string) => box.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
const sidebar = () => box.querySelector<HTMLElement>('[data-testid="shell-sidebar"]')!
const where = () => $('where')!.textContent

describe('MARK-1 the shell', () => {
  it('MARK-1 AC-2, AC-8: the sidebar has the mark with NEX MARK and "+ Neuer Link" at the top, "+" for a new list at "MEINE LISTEN", and the account with the gear at the bottom (finding T4)', async () => {
    await open('/')
    const side = sidebar()
    const mark = side.querySelector('a[href="/"]')!
    expect(mark.querySelector('svg')).not.toBeNull()
    expect(mark.textContent).toBe('NEXMARK')
    const newLink = side.querySelector<HTMLButtonElement>('[data-testid="sidebar-new-link"]')!
    expect(newLink.textContent).toBe('Neuer Link')
    // "+" is the symbol in front of the word, as in the drawing; outlined, not the page's filled main action.
    expect(newLink.querySelector('svg')).not.toBeNull()
    expect(newLink.className).toContain('nn-btn-ghost')
    // The mark comes first, then "+ Neuer Link", then the places and lists.
    expect(mark.compareDocumentPosition(newLink) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(newLink.compareDocumentPosition(side.querySelector('[data-testid="sidebar-places"]')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // "Neue Liste" is a "+" on the right of the heading "MEINE LISTEN", as "ORDNER +" in nexnotes: named for readers.
    const newList = side.querySelector<HTMLButtonElement>('[data-testid="sidebar-own"] [data-testid="sidebar-new-list"]')!
    expect(newList.textContent).toBe('')
    expect(newList.getAttribute('aria-label')).toBe('Neue Liste')
    expect(newList.title).toBe('Neue Liste')
    expect(newList.querySelector('svg')).not.toBeNull()
    expect(newList.parentElement!.querySelector('h2')!.textContent).toBe('Meine Listen')
    expect(side.querySelectorAll('[data-testid="sidebar-new-list"]')).toHaveLength(1)
    expect(side.querySelector('[data-testid="sidebar-own"] h2')!.textContent).toBe('Meine Listen')
    expect(side.querySelector('[data-testid="sidebar-own-empty"]')!.textContent).toBe('Noch keine eigenen Listen')
    // "Mit mir geteilt" only once there is something shared (MARK-10).
    expect(side.querySelector('[data-testid="sidebar-shared"]')).toBeNull()
    const account = side.querySelector<HTMLAnchorElement>('[data-testid="sidebar-account"]')!
    expect(account.getAttribute('href')).toBe('/settings')
    expect(account.textContent).toContain('Tester')
    expect(account.querySelector('[data-testid="sidebar-gear"]')).not.toBeNull()
    // The account sits below the lists: the last part of the sidebar.
    const nav = side.querySelector('nav')!
    expect(nav.lastElementChild!.contains(account)).toBe(true)
  })

  it('MARK-1 AC-2: the headings are in capitals as the drawing writes them', async () => {
    SIDEBAR_LISTS.shared = () => <p>Geteilt</p>
    await open('/')
    expect(sidebar().querySelector('[data-testid="sidebar-own"] h2')!.className).toContain('uppercase')
    expect(sidebar().querySelector('[data-testid="sidebar-shared"] h2')!.textContent).toBe('Mit mir geteilt')
    expect(sidebar().querySelector('[data-testid="sidebar-shared"] h2')!.className).toContain('uppercase')
  })

  it('MARK-1 AC-2: the places and lists of the features take their place in the sidebar', async () => {
    SIDEBAR_PLACES.push({ key: 'changes', render: () => <a data-testid="place-changes">Letzte Änderungen</a> })
    SIDEBAR_LISTS.own = () => <p data-testid="own-list">Eingang</p>
    await open('/')
    expect(sidebar().querySelector('[data-testid="place-changes"]')!.textContent).toBe('Letzte Änderungen')
    expect(sidebar().querySelector('[data-testid="own-list"]')!.textContent).toBe('Eingang')
    expect(sidebar().querySelector('[data-testid="sidebar-own-empty"]')).toBeNull()
    // The places stand above "MEINE LISTEN", as in the drawing.
    const places = sidebar().querySelector('[data-testid="sidebar-place-list"]')!
    expect(places.compareDocumentPosition(sidebar().querySelector('[data-testid="sidebar-own"]')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('MARK-1 AC-2: the accent is Kobaltblau, light and dark (design system)', async () => {
    type Files = { readFileSync: (file: string, encoding: string) => string }
    const fsName = 'node:fs'
    const files = (await import(/* @vite-ignore */ fsName)) as Files
    const css = files.readFileSync('src/styles/index.css', 'utf-8').toLowerCase()
    for (const colour of ['#2346c8', '#1c38a3', '#1f3fb3', '#8aa4ff', '#7590f5', '#a9bcff', '#0b1230']) expect(css).toContain(colour)
    for (const file of ['public/logo.svg', 'public/favicon.svg']) {
      const svg = files.readFileSync(file, 'utf-8').toLowerCase()
      expect(svg).toContain('#2346c8')
      expect(svg).toContain('#8aa4ff')
      expect(svg).toContain('prefers-color-scheme:dark')
    }
  })

  it('MARK-1 EC-5: on a phone the sidebar waits behind the menu button, the page keeps the whole width', async () => {
    await open('/')
    // Hidden below md (768 px), shown from it: the shell's own classes, as in nexnotes.
    expect(sidebar().className).toContain('hidden')
    expect(sidebar().className).toContain('md:flex')
    const menu = box.querySelector<HTMLButtonElement>('header button[aria-label="Menü öffnen"]')!
    expect(menu.closest('header')!.className).toContain('md:hidden')
    await act(async () => menu.click())
    expect(box.querySelectorAll('[data-testid="sidebar-new-list"]')).toHaveLength(2)
  })
})

describe('MARK-1 the empty start', () => {
  it('MARK-1 AC-3, AC-8: "Sammle Links, die du im Auge behältst", the sentence word for word, "Ersten Link speichern" as the main button and "Erste Liste anlegen" beside it (finding T4)', async () => {
    await open('/')
    const empty = $('lists-empty')!
    expect(empty.querySelector('h1')!.textContent).toBe('Sammle Links, die du im Auge behältst')
    expect(empty.querySelector('h1 + p')!.textContent).toBe(SENTENCE_DE)
    expect($('lists-first-link')!.textContent).toBe('Ersten Link speichern')
    expect($('lists-first-link')!.className).toContain('nn-btn-accent')
    expect($('lists-first')!.textContent).toBe('Erste Liste anlegen')
    expect($('lists-first')!.className).not.toContain('nn-btn-accent')
    expect($('lists-first-link')!.compareDocumentPosition($('lists-first')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(document.title).toBe('Meine Listen · nexmark')
  })

  it('MARK-1 AC-3: the cards "Browser-Erweiterung" with "Erweiterung holen" and "Lesezeichen übernehmen" with "Importieren"', async () => {
    await open('/')
    const extension = $('lists-extension')!
    expect(extension.querySelector('h2')!.textContent).toBe('Browser-Erweiterung')
    expect(extension.querySelector('p')!.textContent).toBe('Speichert die offene Seite mit einem Klick, für Chrome, Edge und Firefox.')
    expect($('lists-extension-go')!.textContent).toBe('Erweiterung holen')
    const bookmarks = $('lists-import')!
    expect(bookmarks.querySelector('h2')!.textContent).toBe('Lesezeichen übernehmen')
    expect(bookmarks.querySelector('p')!.textContent).toBe('Aus der Lesezeichen-Datei deines Browsers oder aus Linkwarden. Ordner werden zu Listen.')
    expect($('lists-import-go')!.textContent).toBe('Importieren')
  })

  it('MARK-1 AC-3: "Erweiterung holen" leads to Erweiterung und Lesezeichen, "Importieren" to Import und Export', async () => {
    await open('/')
    await act(async () => $('lists-extension-go')!.click())
    await settle()
    expect(where()).toBe('/settings/extension')
    expect(box.querySelector('h1')!.textContent).toBe('Erweiterung und Lesezeichen')
    await act(async () => $('settings-back')!.click())
    await settle()
    await act(async () => $('lists-import-go')!.click())
    await settle()
    expect(where()).toBe('/settings/import-export')
    expect(box.querySelector('h1')!.textContent).toBe('Import und Export')
  })

  it('MARK-1 AC-3: "Erste Liste anlegen" opens "Neue Liste" of MARK-2, and is locked while there is none', async () => {
    await open('/')
    expect(($('lists-first') as HTMLButtonElement).disabled).toBe(true)
    expect(($('sidebar-new-list') as HTMLButtonElement).disabled).toBe(true)
    act(() => root.unmount())
    root = createRoot(box)
    const opened = vi.fn()
    ACTIONS.newList = opened
    await open('/')
    expect(($('lists-first') as HTMLButtonElement).disabled).toBe(false)
    await act(async () => $('lists-first')!.click())
    await act(async () => $('sidebar-new-list')!.click())
    expect(opened).toHaveBeenCalledTimes(2)
  })

  it('MARK-1 AC-8: "+ Neuer Link" and "Ersten Link speichern" open "Link speichern" of MARK-3, and are locked while there is none (finding T4)', async () => {
    await open('/')
    expect(($('lists-first-link') as HTMLButtonElement).disabled).toBe(true)
    expect(($('sidebar-new-link') as HTMLButtonElement).disabled).toBe(true)
    act(() => root.unmount())
    root = createRoot(box)
    const saving = vi.fn()
    ACTIONS.newLink = saving
    await open('/')
    expect(($('lists-first-link') as HTMLButtonElement).disabled).toBe(false)
    await act(async () => $('lists-first-link')!.click())
    await act(async () => $('sidebar-new-link')!.click())
    // No list is open on the start: the dialog chooses (the inbox).
    expect(saving.mock.calls).toEqual([[null], [null]])
  })

  it('MARK-1 AC-3: in English too', async () => {
    await i18n.changeLanguage('en')
    await open('/')
    expect($('lists-empty')!.querySelector('h1')!.textContent).toBe('Collect links you keep an eye on')
    expect($('lists-first')!.textContent).toBe('Create your first list')
    expect($('lists-first-link')!.textContent).toBe('Save your first link')
    expect($('sidebar-new-link')!.textContent).toBe('New link')
    expect($('sidebar-new-list')!.getAttribute('aria-label')).toBe('New list')
    expect($('lists-extension-go')!.textContent).toBe('Get the extension')
    expect($('lists-import-go')!.textContent).toBe('Import')
  })
})

describe('MARK-1 the settings', () => {
  const groups = () => [...box.querySelectorAll('[data-testid="settings-nav"] [data-group]')].map((group) => group.getAttribute('data-group'))
  const order = (group: string) =>
    [...box.querySelectorAll(`[data-testid="settings-nav"] [data-group="${group}"] a[data-testid^="settings-nav-"]`)].map((link) => link.textContent)

  it('MARK-1 AC-6: "‹ Zurück zu nexmark" at the very top leads to the start', async () => {
    await open('/settings/profile')
    const back = $('settings-back')!
    expect(back.textContent).toBe('Zurück zu nexmark')
    expect(back.querySelector('svg')).not.toBeNull()
    const side = box.querySelector('[data-part="settings-side"]')!
    expect(side.firstElementChild).toBe(back)
    await act(async () => back.click())
    await settle()
    expect(where()).toBe('/')
    expect($('lists-empty')).not.toBeNull()
  })

  it('MARK-1 AC-6: a member sees MEIN KONTO in the plan\'s order with nexmark\'s own areas, and "Über nexmark", no SERVER', async () => {
    await open('/settings/profile')
    expect(groups()).toEqual(['account'])
    expect(order('account')).toEqual(['Profil', 'Sicherheit', 'Darstellung', 'Erweiterung und Lesezeichen', 'Import und Export', 'Benachrichtigungen', 'Verbindungen'])
    expect($('settings-nav-about')!.textContent).toBe('Über nexmark')
  })

  it('MARK-1 AC-6: the operator sees SERVER as well, with "Prüfen und Aufbewahren" after Speicher und Sicherung and "Verbindungen" (MARK-17) after Allgemein', async () => {
    role = 'operator'
    await open('/settings/profile')
    expect(groups()).toEqual(['account', 'server'])
    expect(order('server')).toEqual(['Allgemein', 'Verbindungen', 'Anmeldung', 'Mail', 'Speicher und Sicherung', 'Prüfen und Aufbewahren', 'Konten', 'Log'])
  })

  it('MARK-1 AC-6: a member who asks for a server area lands on the own settings, never in the area', async () => {
    for (const asked of ['/settings/storage', '/settings/check-keep']) {
      act(() => root.unmount())
      root = createRoot(box)
      await open(asked)
      expect(where()).toBe('/settings')
      expect($('settings-area-profile')).not.toBeNull()
      expect($('settings-area-storage')).toBeNull()
      expect($('settings-area-check-keep')).toBeNull()
    }
  })

  it('MARK-1 AC-6: an area whose features are not there yet says so honestly, and shows their cards once they dock', async () => {
    await open('/settings/import-export')
    expect(box.querySelector('h1')!.textContent).toBe('Import und Export')
    expect($('settings-coming')!.textContent).toContain('Das kommt mit einer der nächsten Versionen von nexmark.')
    act(() => root.unmount())
    root = createRoot(box)
    addSettingsCard('import-export', { key: 'bring-in', render: () => <p data-testid="bring-in">Lesezeichen übernehmen</p> })
    await open('/settings/import-export')
    expect($('bring-in')!.textContent).toBe('Lesezeichen übernehmen')
    expect($('settings-coming')).toBeNull()
  })
})

describe('MARK-1 sign-in', () => {
  it('MARK-1 AC-7: a visitor without a session lands at the sign-in, with the way back', async () => {
    signedIn = false
    await open('/settings/profile')
    expect(where()).toBe('/login?next=%2Fsettings%2Fprofile')
    expect($('lists-empty')).toBeNull()
  })

  it('MARK-1 AC-7: the start as well', async () => {
    signedIn = false
    await open('/')
    expect(where()).toBe('/login?next=%2F')
  })

  it('MARK-1 AC-7: the page of a public link opens without a session, without the shell, and asks nothing of accounts', async () => {
    signedIn = false
    GUEST_ROUTES.push({ path: 'g/:token', element: <p data-testid="guest-page">Wunschliste</p> })
    window.history.replaceState(null, '', '/g/abc')
    try {
      await open('/g/abc')
    } finally {
      window.history.replaceState(null, '', '/')
    }
    expect(where()).toBe('/g/abc')
    expect($('guest-page')!.textContent).toBe('Wunschliste')
    expect(box.querySelector('[data-testid="shell-sidebar"]')).toBeNull()
    const asked = vi.mocked(fetch).mock.calls.map(([input]) => String(input))
    expect(asked.filter((url) => url.startsWith('/api/setup') || url.startsWith('/api/auth/me'))).toEqual([])
  })

  it('MARK-1 EC-1: a session that ends during the work asks for the sign-in again on the page, nothing half done', async () => {
    await open('/')
    expect($('lists-empty')).not.toBeNull()
    await act(async () => {
      window.dispatchEvent(new CustomEvent(SIGNED_OUT_EVENT, { detail: { code: 'sign_in_required' } }))
    })
    await settle()
    // The page stays underneath, the place too; over it the sign-in of the module konten.
    const dialog = box.ownerDocument.querySelector('[role="dialog"]')!
    expect(dialog).not.toBeNull()
    expect(dialog.querySelector('input[type="password"]')).not.toBeNull()
    expect(where()).toBe('/')
    expect($('lists-empty')).not.toBeNull()
  })
})

describe('MARK-1 languages', () => {
  it('MARK-1 AC-6: the built-in languages are those of the module sprachen, German and English', async () => {
    expect(BUILT_IN.map((entry) => entry.code)).toEqual(['de', 'en'])
    expect(BUILT_IN.map((entry) => entry.name)).toEqual(['Deutsch', 'English'])
  })

  it('MARK-1 AC-6: the language choice where nexnotes has it lists them and switching works at once', async () => {
    await open('/settings/profile')
    const select = box.querySelector<HTMLSelectElement>('[data-testid="language-select"] select, select[data-testid="language-select"]')!
    const names = [...select.options].map((option) => option.textContent)
    expect(names).toContain('Deutsch')
    expect(names).toContain('English')
    expect(names).toHaveLength(3)
    await act(async () => {
      select.value = 'en'
      select.dispatchEvent(new Event('change', { bubbles: true }))
    })
    await settle()
    expect(language).toBe('en')
    expect(i18n.language).toBe('en')
    expect($('settings-back')!.textContent).toBe('Back to nexmark')
  })
})
