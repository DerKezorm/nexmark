/**
 * Everything the extension does, in one place the background, the popup and the tests share (MARK-13): connecting
 * with a code from a browser tab, saving with a click or into a chosen list, the queue for a server that does not
 * answer, the symbol's three states from a list of saved addresses the extension keeps itself, the menu on links, and
 * watching an area of a page.
 *
 * What the browser visits never leaves it: the symbol compares the address of a tab with the saved addresses it holds
 * (``/api/extension/saved``); only what the account saves goes to its server (AC-14).
 *
 * The demo (`demo.ts`) stands in for the server: while it runs, every call goes to the example lists the browser keeps,
 * and nothing goes to the network.
 *
 * The page from the browser (MARK-32): after a click of the account (the symbol, its key, the popup's own buttons) the
 * visible part and the cleaned HTML of the active tab go along as a version; never from the queue, an alarm, a link's
 * menu or "Alle Tabs" (AC-2), and never queued without a server (EC-6).
 */
import { api, sessionArea, type Tab } from './browser'
import { DEMO_FEED, DEMO_SERVER, DEMO_TOKEN, demoCall, demoData, setDown, type DemoData } from './demo'
import { dateText, t } from './i18n'
import { savable } from './savable'
import { pageSnapshot, type Snapshot } from './snapshot'
import {
  call as serverCall,
  hello,
  Problem,
  redeem,
  serverOrigin,
  type Account,
  type CaptureAnswer,
  type Connection,
  type Entry,
  type ListRow,
  type SaveAnswer,
  type State,
  type WatchSpec,
} from './server'
import { urlKey } from './urlkey'

// --- What the extension keeps -------------------------------------------------------------------------------------

export interface Queued {
  id: string
  url: string
  title: string
  list_id: number | null
  list_name: string | null
  watchers?: WatchSpec[]
  at: string
}

export interface Stored {
  server?: string
  token?: string
  account?: Account
  connection?: Connection
  ended?: boolean
  state?: State
  saved?: { tag: string; items: [string, number, number, number][] }
  queue?: Queued[]
  notice?: { list: string } | null
  lastServer?: string
  /** The demo's example lists and entries, while it runs. */
  demo?: DemoData
  /** Pages that waited for a server before the demo started; they come back when it ends. */
  queueBeforeDemo?: Queued[]
}

interface Pending {
  server: string
  verifier: string
  state: string
}

export async function stored(): Promise<Stored> {
  return (await api().storage.local.get(null)) as Stored
}

async function keep(values: Partial<Stored>): Promise<void> {
  await api().storage.local.set(values as Record<string, unknown>)
}

/** Every call to nexmark: to the server, or to the demo's stand-in while the demo runs. */
function call<T = unknown>(server: string, token: string, method: string, path: string, payload?: unknown, headers: Record<string, string> = {}) {
  return server === DEMO_SERVER ? demoCall<T>(method, path, payload, headers) : serverCall<T>(server, token, method, path, payload, headers)
}

export async function inDemo(): Promise<boolean> {
  return !!(await stored()).demo
}

async function connection(): Promise<{ server: string; token: string } | null> {
  const found = await stored()
  return found.server && found.token ? { server: found.server, token: found.token } : null
}

// --- The saved addresses ------------------------------------------------------------------------------------------

let index: { tag: string; map: Map<string, [number, number, number][]> } | null = null

function indexFrom(saved: Stored['saved']): Map<string, [number, number, number][]> {
  const map = new Map<string, [number, number, number][]>()
  for (const [key, entry, list, changed] of saved?.items ?? []) {
    const rows = map.get(key)
    if (rows) rows.push([entry, list, changed])
    else map.set(key, [[entry, list, changed]])
  }
  return map
}

async function savedIndex(): Promise<Map<string, [number, number, number][]>> {
  const found = await stored()
  const tag = found.saved?.tag ?? ''
  if (!index || index.tag !== tag) index = { tag, map: indexFrom(found.saved) }
  return index.map
}

/** Changes the kept index by hand after an own action (the next sync brings the server's). */
async function changeIndex(change: (items: [string, number, number, number][]) => [string, number, number, number][]): Promise<void> {
  const found = await stored()
  const items = change([...(found.saved?.items ?? [])])
  const tag = `own-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  index = null
  await keep({ saved: { tag, items } })
}

async function addToIndex(entry: Entry): Promise<void> {
  const key = urlKey(entry.url)
  await changeIndex((items) => [...items.filter((row) => row[1] !== entry.id), [key, entry.id, entry.list.id, entry.changed ? 1 : 0]])
}

async function dropFromIndex(entryId: number): Promise<void> {
  await changeIndex((items) => items.filter((row) => row[1] !== entryId))
}

export type Look = 'none' | 'saved' | 'changed'

/** The symbol's state for an address (AC-5): "geändert" only while the bell is on (AC-17). */
export async function lookOf(url: string | undefined): Promise<Look> {
  if (!url || !savable(url)) return 'none'
  const found = await stored()
  if (!found.token || found.ended) return 'none'
  const rows = (await savedIndex()).get(urlKey(url))
  if (!rows?.length) return 'none'
  const bell = found.state?.prefs.bell ?? true
  return bell && rows.some((row) => row[2]) ? 'changed' : 'saved'
}

const LOOK_TITLES: Record<Look, string> = { none: 'icon.none', saved: 'icon.saved', changed: 'icon.changed' }

export async function showTab(tabId: number, url: string | undefined): Promise<void> {
  const look = await lookOf(url)
  const path = { '16': `icons/state-${look}-16.png`, '32': `icons/state-${look}-32.png` }
  try {
    await api().action.setIcon({ tabId, path })
    await api().action.setTitle({ tabId, title: t(LOOK_TITLES[look]) })
  } catch {
    // The tab is gone.
  }
}

export async function showActiveTabs(): Promise<void> {
  const tabs = await api().tabs.query({ active: true }).catch(() => [] as Tab[])
  for (const tab of tabs) if (tab.id !== undefined) await showTab(tab.id, tab.url)
}

/** The badge: the number of pages waiting, "!" for a page that went into the inbox (EC-7), else nothing. */
export async function showBadge(): Promise<void> {
  const found = await stored()
  const waiting = found.queue?.length ?? 0
  const action = api().action
  if (found.notice) {
    await action.setBadgeBackgroundColor({ color: '#b45309' })
    await action.setBadgeText({ text: '!' })
    await action.setTitle({ title: t('problem.fallback', { list: found.notice.list }) })
  } else if (waiting) {
    await action.setBadgeBackgroundColor({ color: '#61616f' })
    await action.setBadgeText({ text: String(waiting) })
  } else {
    await action.setBadgeText({ text: '' })
  }
}

/** A short sign at the symbol of a tab (AC-4: a link saved from the menu). */
export async function flash(tabId: number | undefined, text = '✓'): Promise<void> {
  if (tabId === undefined) return
  const action = api().action
  await action.setBadgeBackgroundColor({ tabId, color: '#2346c8' }).catch(() => undefined)
  await action.setBadgeText({ tabId, text }).catch(() => undefined)
  setTimeout(() => {
    void action.setBadgeText({ tabId, text: '' }).catch(() => undefined).then(() => showBadge())
  }, 2500)
}

// --- Talking to the server ------------------------------------------------------------------------------------------

/** Marks the connection ended when nexmark says so (EC-2); passes every problem on. */
async function guarded<T>(work: (server: string, token: string) => Promise<T>): Promise<T> {
  const found = await connection()
  if (!found) throw new Problem('ended', 'not_connected')
  try {
    return await work(found.server, found.token)
  } catch (problem) {
    if (problem instanceof Problem && problem.kind === 'ended') {
      await keep({ ended: true })
      await showActiveTabs()
    }
    throw problem
  }
}

export async function refreshState(): Promise<State | undefined> {
  try {
    const answer = await guarded((server, token) => call<State>(server, token, 'GET', '/api/extension/state'))
    await keep({ state: answer.data, account: answer.data.account, ...(answer.data.connection ? { connection: answer.data.connection } : {}) })
    await buildMenus()
    return answer.data
  } catch {
    return (await stored()).state
  }
}

/** The saved addresses again, if they changed (EC-10); every few minutes and after own actions. */
export async function syncSaved(): Promise<void> {
  const found = await stored()
  const tag = found.saved?.tag
  const headers: Record<string, string> = tag && !tag.startsWith('own-') ? { 'If-None-Match': `"${tag}"` } : {}
  try {
    const answer = await guarded((server, token) => call<{ tag: string; items: [string, number, number, number][] }>(server, token, 'GET', '/api/extension/saved', undefined, headers))
    if (answer.status !== 304 && answer.data) {
      index = null
      await keep({ saved: answer.data })
    }
  } catch {
    return
  }
  await showActiveTabs()
}

// --- Saving -----------------------------------------------------------------------------------------------------

export type View =
  | { view: 'setup'; server: string; problem?: string }
  | { view: 'ended'; server: string; queued: Queued[] }
  | { view: 'connected'; blocked: boolean; info: ConnectedInfo }
  | { view: 'saved'; answer: SaveAnswer; lists: ListRow[]; tabId?: number; capture?: CaptureOffer }
  | { view: 'pick'; target: { url: string; title: string; tabId?: number }; lists: ListRow[]; recent: number[]; capture?: boolean }
  | { view: 'offline'; server: string; list: string; queued: Queued[]; captureDropped?: boolean }
  | { view: 'old'; which: 'server' | 'extension'; server: string }
  | { view: 'problem'; text: string }
  | { view: 'tabs'; pages: TabPage[]; lists: ListRow[]; recent: number[] }
  | { view: 'tabsDone'; result: TabsResult }

export interface ConnectedInfo {
  account: string
  server: string
  target: string
  since: string
  pickKey: string
  /** Only in the demo: its example lists with their numbers of entries, and whether the server pretends to be away. */
  demo?: { lists: { name: string; owner: string | null; count: number }[]; down: boolean }
}

const recentSaves = new Map<string, { at: number; work: Promise<View> }>()
const DOUBLE_MS = 10000

function newKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

function listName(list: { name: string; inbox: boolean } | undefined | null): string {
  if (!list) return ''
  return list.inbox ? t('pick.inbox') : list.name
}

function queue(item: Omit<Queued, 'id' | 'at'>): Promise<Queued[]> {
  return queueAll([item])
}

async function queueAll(wanted: Omit<Queued, 'id' | 'at'>[]): Promise<Queued[]> {
  const found = await stored()
  const items = [...(found.queue ?? [])]
  for (const item of wanted) {
    if (!items.some((each) => urlKey(each.url) === urlKey(item.url) && each.list_id === item.list_id && !item.watchers)) {
      items.push({ ...item, id: newKey(), at: new Date().toISOString() })
    }
  }
  await keep({ queue: items })
  await api().alarms.create('nm-retry', { periodInMinutes: 1 })
  await showBadge()
  return items
}

function problemView(problem: unknown, server: string): View {
  if (problem instanceof Problem) {
    if (problem.kind === 'server_old') return { view: 'old', which: 'server', server }
    if (problem.kind === 'extension_old') return { view: 'old', which: 'extension', server }
    return { view: 'problem', text: problemText(problem) }
  }
  return { view: 'problem', text: t('problem.generic') }
}

export function problemText(problem: Problem): string {
  const known: Record<string, string> = {
    not_web_address: 'problem.notWeb',
    read_only: 'problem.readOnly',
    name_taken: 'problem.nameTaken',
    list_gone: 'problem.listGone',
    owner_only: 'problem.ownerOnly',
    feed_no_answer: 'feed.problem.noAnswer',
    feed_not_feed: 'feed.problem.notFeed',
    feed_home: 'feed.problem.home',
    feed_too_big: 'feed.problem.tooBig',
    feed_exists: 'feed.problem.exists',
    feeds_full: 'feed.problem.full',
    no_right: 'problem.readOnly',
  }
  return t(known[problem.code] ?? 'problem.generic')
}

/** Whether the page goes along with saving (MARK-32): ``auto`` as the account set it for the list (AC-3), ``true`` and
 * ``false`` as the box in the popup says. Without it (a link's menu, a watcher, the queue) never (AC-2). */
export type CaptureWish = 'auto' | boolean

export interface SaveExtra {
  watchers?: WatchSpec[]
  capture?: CaptureWish
}

/** Saves a page (AC-2, AC-4, AC-12): into ``listId`` or, without one, where a click saves (AC-17). Twice within a few
 * seconds gives the first answer (EC-9). */
export function save(target: { url: string; title: string; tabId?: number }, listId: number | null, extra: SaveExtra = {}): Promise<View> {
  const twice = `${urlKey(target.url)}|${listId ?? ''}|${extra.watchers ? JSON.stringify(extra.watchers) : ''}`
  const before = recentSaves.get(twice)
  if (before && Date.now() - before.at < DOUBLE_MS) return before.work
  const work = saveNow(target, listId, extra)
  recentSaves.set(twice, { at: Date.now(), work })
  work.then((view) => {
    if (view.view !== 'saved') recentSaves.delete(twice)
  }, () => recentSaves.delete(twice))
  return work
}

async function saveNow(target: { url: string; title: string; tabId?: number }, listId: number | null, extra: SaveExtra): Promise<View> {
  const found = await stored()
  const server = found.server ?? ''
  const lists = found.state?.lists ?? []
  const wanted = listId ?? found.state?.default_list ?? null
  const name = listName(lists.find((row) => row.id === wanted)) || t('offline.defaultList')
  const later = { url: target.url, title: target.title, list_id: listId, list_name: listId === null ? null : name, watchers: extra.watchers }
  // MARK-32: the page goes along only from a click on this very tab, and only to a server that takes it (EC-11).
  const capture = target.tabId !== undefined && canCapture(found.state) && (extra.capture === true || (extra.capture === 'auto' && capturesInto(found.state, wanted)))
  if (found.ended) {
    const queued = await queue(later)
    return { view: 'ended', server, queued }
  }
  try {
    const answer = await guarded((origin, token) =>
      call<SaveAnswer>(origin, token, 'POST', '/api/extension/save', {
        url: target.url,
        page_title: target.title,
        list_id: listId,
        watchers: extra.watchers,
        key: newKey(),
        ...(capture ? { capture: true } : {}),
      }),
    )
    await addToIndex(answer.data.entry)
    if (target.tabId !== undefined) await showTab(target.tabId, target.url)
    void refreshState()
    const entry = answer.data.entry
    // A page saved before gets a version from the settings only when it is new; the box or the button asks for it.
    const started = capture && (extra.capture === true || answer.data.state === 'saved') && editable(entry.level)
    if (started && target.tabId !== undefined) startCapture(entry.id, target.tabId)
    const offer: CaptureOffer | undefined =
      canCapture(found.state) && target.tabId !== undefined ? { can: editable(entry.level), started } : undefined
    return { view: 'saved', answer: answer.data, lists: (await stored()).state?.lists ?? lists, tabId: target.tabId, capture: offer }
  } catch (problem) {
    if (problem instanceof Problem && problem.kind === 'unreachable') {
      const queued = await queue(later)
      // EC-6: the link waits, the screenshot and the page do not.
      return { view: 'offline', server, list: name, queued, ...(capture ? { captureDropped: true } : {}) }
    }
    if (problem instanceof Problem && problem.kind === 'ended') {
      const queued = await queue(later)
      return { view: 'ended', server, queued }
    }
    return problemView(problem, server)
  }
}

let replaying: Promise<void> | null = null

/** Sends what waits (EC-1, EC-2, EC-8), in order; stops at the first page the server cannot take now. A list that is
 * no longer writable puts the page into the inbox and leaves the "!" at the symbol (EC-7). */
export function replay(): Promise<void> {
  if (!replaying) replaying = replayNow().finally(() => (replaying = null))
  return replaying
}

async function replayNow(): Promise<void> {
  for (;;) {
    const found = await stored()
    const next = found.queue?.[0]
    if (!next || !found.token || found.ended) break
    try {
      const answer = await guarded((server, token) =>
        call<SaveAnswer>(server, token, 'POST', '/api/extension/save', { url: next.url, page_title: next.title, list_id: next.list_id, watchers: next.watchers, key: next.id }),
      )
      await addToIndex(answer.data.entry)
      if (answer.data.fallback) await keep({ notice: { list: listName(answer.data.fallback) || answer.data.fallback.name } })
    } catch (problem) {
      if (!(problem instanceof Problem) || problem.kind === 'unreachable' || problem.kind === 'ended' || problem.kind === 'server_old') break
      // nexmark will never take this one (no web address any more): it goes.
    }
    const now = await stored()
    await keep({ queue: (now.queue ?? []).filter((item) => item.id !== next.id) })
  }
  const after = await stored()
  if (!after.queue?.length) await api().alarms.clear('nm-retry')
  await showBadge()
  await showActiveTabs()
}

// --- All tabs of the window (MARK-25) ----------------------------------------------------------------------------

/** The most tabs saved at once (EC-3), as nexmark takes them. */
export const TABS_MOST = 100

export interface TabPage {
  url: string
  title: string
}

export interface TabsResult {
  saved: number
  already: number
  failed: { url: string; title: string; reason: string }[]
  list: { id: number; name: string; inbox: boolean }
}

/** The tabs that count (AC-2): web pages only (no browser pages, no stores), each page once by its address key. */
export function tabPages(tabs: Tab[]): TabPage[] {
  const seen = new Set<string>()
  const pages: TabPage[] = []
  for (const tab of tabs) {
    if (!tab.url || !savable(tab.url)) continue
    const key = urlKey(tab.url)
    if (seen.has(key)) continue
    seen.add(key)
    pages.push({ url: tab.url, title: tab.title ?? '' })
  }
  return pages
}

/** "Alle Tabs speichern …" (AC-2): the pages of the window and the list choice as saving offers it. */
export async function tabsView(tabs: Tab[]): Promise<View> {
  const found = await stored()
  if (!found.token) return { view: 'setup', server: found.lastServer ?? '' }
  const state = (await refreshState()) ?? found.state
  return { view: 'tabs', pages: tabPages(tabs), lists: state?.lists ?? [], recent: state?.recent ?? [] }
}

const recentTabSaves = new Map<string, { at: number; work: Promise<View> }>()

/** Saves the pages into one list (AC-3); the same click twice gives the first answer and creates nothing twice
 * (EC-7). A list gone or only to be read is said, not replaced by the inbox, and nothing is saved (EC-4). */
export function saveTabs(pages: TabPage[], listId: number): Promise<View> {
  const taken = pages.slice(0, TABS_MOST)
  const twice = `${listId}|${taken.map((page) => urlKey(page.url)).join(' ')}`
  const before = recentTabSaves.get(twice)
  if (before && Date.now() - before.at < DOUBLE_MS) return before.work
  const work = saveTabsNow(taken, listId, newKey())
  recentTabSaves.set(twice, { at: Date.now(), work })
  work.then((view) => {
    if (view.view !== 'tabsDone') recentTabSaves.delete(twice)
  }, () => recentTabSaves.delete(twice))
  return work
}

async function saveTabsNow(pages: TabPage[], listId: number, key: string): Promise<View> {
  const found = await stored()
  const server = found.server ?? ''
  const name = listName((found.state?.lists ?? []).find((row) => row.id === listId)) || t('offline.defaultList')
  const later = pages.map((page) => ({ url: page.url, title: page.title, list_id: listId, list_name: name }))
  if (found.ended) return { view: 'ended', server, queued: await queueAll(later) }
  try {
    const answer = await guarded((origin, token) => call<TabsResult>(origin, token, 'POST', '/api/extension/save-tabs', { list_id: listId, tabs: pages, key }))
    await syncSaved()
    void refreshState()
    return { view: 'tabsDone', result: answer.data }
  } catch (problem) {
    // Without an answer every page waits, as a single page would (EC-1).
    if (problem instanceof Problem && problem.kind === 'unreachable') return { view: 'offline', server, list: name, queued: await queueAll(later) }
    if (problem instanceof Problem && problem.kind === 'ended') return { view: 'ended', server, queued: await queueAll(later) }
    throw problem
  }
}

export async function discardQueue(): Promise<void> {
  await keep({ queue: [] })
  await api().alarms.clear('nm-retry')
  await showBadge()
}

// --- The popup ------------------------------------------------------------------------------------------------------

async function shortcut(name: string): Promise<string> {
  const all = await api().commands.getAll().catch(() => [])
  return all.find((each) => each.name === name)?.shortcut ?? ''
}

export async function connectedInfo(): Promise<ConnectedInfo> {
  const found = await stored()
  const state = found.state
  let target = t('connected.lastList')
  if (state?.prefs.target === 'ask') target = t('connected.askAlways')
  else if (typeof state?.prefs.target === 'number') target = listName(state.lists.find((row) => row.id === state.prefs.target)) || t('pick.inbox')
  const demo = found.demo
  return {
    account: found.account?.display_name || found.account?.name || '',
    server: demo ? t('demo.server') : (found.server ?? '').replace(/^https?:\/\//, ''),
    target,
    since: dateText(found.connection?.created_at),
    pickKey: await shortcut('pick-list'),
    ...(demo
      ? { demo: { lists: demo.lists.map((row) => ({ name: listName(row), owner: row.owner, count: demo.entries.filter((entry) => entry.list === row.id).length })), down: demo.down } }
      : {}),
  }
}

/** What the popup shows when it opens (AC-1, AC-2, AC-3, AC-8, EC-1, EC-2, EC-3). Opening it is the click on the
 * symbol: a web page is saved at once unless the account wants to be asked. */
export async function opened(tab: Tab | undefined, mode?: string): Promise<View> {
  const found = await stored()
  if (!found.token) return { view: 'setup', server: found.lastServer ?? '' }
  if (found.notice) {
    await keep({ notice: null })
    await showBadge()
  }
  const session = sessionArea()
  const asked = ((await session.get('pickFor')).pickFor ?? null) as { url: string; title: string; tabId?: number } | null
  if (asked) await session.remove('pickFor')
  if (mode === 'connected') return { view: 'connected', blocked: false, info: await connectedInfo() }
  const state = (await refreshState()) ?? found.state
  if (found.ended || (await stored()).ended) {
    if (tab?.url && savable(tab.url) && !asked) await queue({ url: tab.url, title: tab.title ?? '', list_id: null, list_name: null })
    return { view: 'ended', server: found.server ?? '', queued: (await stored()).queue ?? [] }
  }
  if (found.queue?.length) void replay()
  const lists = state?.lists ?? []
  if (asked || mode === 'pick') {
    const target = asked ?? { url: tab?.url ?? '', title: tab?.title ?? '', tabId: tab?.id }
    if (!savable(target.url)) return { view: 'connected', blocked: true, info: await connectedInfo() }
    return { view: 'pick', target, lists, recent: state?.recent ?? [], capture: canCapture(state) && target.tabId !== undefined }
  }
  if (!tab?.url || !savable(tab.url)) return { view: 'connected', blocked: !!tab?.url, info: await connectedInfo() }
  // nexmark's own connect pages (the tab after "Erlauben"): the connection, nothing to save.
  if (found.server && tab.url.startsWith(`${found.server}/extension/`)) return { view: 'connected', blocked: false, info: await connectedInfo() }
  const target = { url: tab.url, title: tab.title ?? '', tabId: tab.id }
  if (state && state.prefs.target === 'ask') return { view: 'pick', target, lists, recent: state.recent, capture: canCapture(state) }
  // The click on the symbol: the page goes along where the account set it (MARK-32 AC-3).
  const view = await save(target, null, { capture: 'auto' })
  if (view.view === 'saved' && view.answer.entry.changed) void markSeen(view.answer.entry.id)
  return view
}

/** The popup showed a changed entry: it counts as seen (MARK-7 "Neu geändert"), the symbol drops the dot. */
export async function markSeen(entryId: number): Promise<void> {
  try {
    await guarded((server, token) => call(server, token, 'GET', `/api/entries/${entryId}?opened=true`))
    await changeIndex((items) => items.map((row) => (row[1] === entryId ? [row[0], row[1], row[2], 0] : row)))
    await showActiveTabs()
  } catch {
    // Seen next time.
  }
}

export async function edit(entryId: number, fields: { title?: string | null; note?: string; tags?: string[] }): Promise<Entry> {
  const answer = await guarded((server, token) => call<Entry>(server, token, 'PATCH', `/api/entries/${entryId}`, fields))
  return answer.data
}

/** "Gespeichert in <Liste ▾>": another list for the entry just saved (AC-2, EC-7). */
export async function move(entryId: number, listId: number): Promise<Entry> {
  const answer = await guarded((server, token) => call<Entry>(server, token, 'POST', `/api/extension/entries/${entryId}/list`, { list_id: listId }))
  await dropFromIndex(entryId)
  await addToIndex(answer.data)
  void refreshState()
  return answer.data
}

/** "Entfernen": the entry goes into nexmark's trash, the symbol says "nicht gespeichert" again (AC-11). */
export async function remove(entryId: number): Promise<void> {
  await guarded((server, token) => call(server, token, 'DELETE', `/api/entries/${entryId}`))
  await dropFromIndex(entryId)
  await showActiveTabs()
}

/** "+ Neue Liste „…“" (AC-12): the list, then the page into it. */
export async function createList(name: string): Promise<ListRow> {
  const answer = await guarded((server, token) => call<ListRow>(server, token, 'POST', '/api/lists', { name }))
  await refreshState()
  return answer.data
}

export async function openPath(path: string): Promise<void> {
  const found = await stored()
  // The demo has no nexmark to open (and opens no address at all).
  if (found.server && !found.demo) await api().tabs.create({ url: found.server + path })
}

/** "Wächter einrichten" (AC-20): the dialog of the entry in nexmark; it knows the tab of the page to come back to. In
 * the demo there is no dialog to open: the area picker starts on the page itself. */
export async function openWatch(entryId: number, tabId: number | undefined): Promise<void> {
  if (await inDemo()) {
    const page = tabId === undefined ? undefined : await api().tabs.get(tabId).catch(() => undefined)
    await startArea(page, entryId)
    return
  }
  const tab = tabId === undefined ? '' : `&tab=${tabId}`
  await openPath(`/entries/${entryId}?watch=1&from=extension${tab}`)
}

/** "Tastenkürzel ändern" (AC-15): the browser's own page for the keys. */
export async function openShortcuts(): Promise<void> {
  const commands = api().commands
  if (commands.openShortcutSettings) {
    await commands.openShortcutSettings()
    return
  }
  const edge = typeof navigator !== 'undefined' && /\bEdg\//.test(navigator.userAgent)
  await api().tabs.create({ url: edge ? 'edge://extensions/shortcuts' : 'chrome://extensions/shortcuts' })
}

// --- Connecting -----------------------------------------------------------------------------------------------------

function base64url(bytes: Uint8Array): string {
  let text = ''
  for (const byte of bytes) text += String.fromCharCode(byte)
  return btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function randomText(): string {
  const bytes = new Uint8Array(32)
  crypto.getRandomValues(bytes)
  return base64url(bytes)
}

export async function challengeOf(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
  return base64url(new Uint8Array(digest))
}

/** "Chrome auf Linux": the name the connection gets in "Verbundene Browser" (AC-16). */
export async function deviceName(): Promise<string> {
  const browserApi = api()
  let browser = 'Chrome'
  const agent = typeof navigator !== 'undefined' ? navigator.userAgent : ''
  if (browserApi.runtime.getBrowserInfo) browser = (await browserApi.runtime.getBrowserInfo().catch(() => ({ name: 'Firefox' }))).name || 'Firefox'
  else if (/\bEdg\//.test(agent)) browser = 'Edge'
  else if (/\bOPR\//.test(agent)) browser = 'Opera'
  else if ((navigator as { brave?: unknown }).brave) browser = 'Brave'
  else if (/\bVivaldi\//.test(agent)) browser = 'Vivaldi'
  const os = (await browserApi.runtime.getPlatformInfo().catch(() => ({ os: '' }))).os
  const platforms: Record<string, string> = { win: 'Windows', mac: 'macOS', linux: 'Linux', cros: 'ChromeOS', android: 'Android', openbsd: 'OpenBSD' }
  return t('device', { browser, platform: platforms[os] ?? t('deviceOther') })
}

/** "Im Browser bestätigen" (AC-1): checks the address (EC-13, EC-14), then opens nexmark's connect page in a tab. The
 * popup asked the browser for the right to the server first (its click). */
export async function connect(typed: string): Promise<{ ok: true } | { ok: false; problem: string }> {
  if (await inDemo()) await endDemo()
  let server: string
  try {
    server = serverOrigin(typed)
    await hello(server)
  } catch (problem) {
    const kind = problem instanceof Problem ? problem.kind : 'not_nexmark'
    if (kind === 'server_old') return { ok: false, problem: t('old.server', { server: typed.trim() }) }
    if (kind === 'extension_old') return { ok: false, problem: t('old.extension') }
    return { ok: false, problem: problem instanceof Problem && problem.code === 'empty' ? t('setup.noAddress') : t('setup.notNexmark') }
  }
  const verifier = randomText()
  const state = randomText()
  const pending: Pending = { server, verifier, state }
  await sessionArea().set({ pending })
  await keep({ lastServer: server.replace(/^https:\/\//, '') })
  const params = new URLSearchParams({ state, code_challenge: await challengeOf(verifier), name: await deviceName() })
  await api().tabs.create({ url: `${server}/extension/connect?${params.toString()}` })
  return { ok: true }
}

/** Watches the tabs for nexmark's page after "Erlauben" (or "Nicht erlauben"): the code from its address becomes the
 * key; anything else leaves the extension at the first start, with no half connection (EC-15). */
export async function tabChanged(tabId: number, url: string | undefined): Promise<void> {
  if (!url) return
  const pending = ((await sessionArea().get('pending')).pending ?? null) as Pending | null
  if (pending && url.startsWith(`${pending.server}/extension/connected?`)) {
    const params = new URL(url).searchParams
    if (params.get('state') !== pending.state) return
    await sessionArea().remove('pending')
    const code = params.get('code')
    if (!code) return
    try {
      const made = await redeem(pending.server, code, pending.verifier)
      forgetMemory()
      await api().storage.local.remove(['demo', 'queueBeforeDemo'])
      await keep({ server: pending.server, token: made.token, account: made.account, connection: made.connection, ended: false, saved: undefined, lastServer: pending.server.replace(/^https:\/\//, '') })
      await registerBridge()
      await refreshState()
      await syncSaved()
      await replay()
    } catch {
      // The code ran out or the server went away: still the first start.
    }
    return
  }
  await showTab(tabId, url)
}

async function forget(): Promise<void> {
  const found = await stored()
  forgetMemory()
  await api().storage.local.remove(['token', 'account', 'connection', 'ended', 'state', 'saved', 'server', 'notice'])
  await unregisterBridge()
  if (found.server) await api().permissions.remove({ origins: [found.server + '/*'] }).catch(() => false)
  await buildMenus()
  await showBadge()
  await showActiveTabs()
}

/** "Trennen" in the popup (AC-9): the server ends the key; the extension is at the first start again. */
export async function disconnect(): Promise<void> {
  if (await inDemo()) {
    await endDemo()
    return
  }
  await guarded((server, token) => call(server, token, 'DELETE', '/api/extension/connection')).catch(() => undefined)
  await forget()
}

/** "Anderen Server eintragen" (EC-2): the old connection is forgotten; the queue stays for the next. */
export async function otherServer(): Promise<void> {
  await forget()
  await keep({ lastServer: '' })
}

// --- The bridge to nexmark's page (AC-20) -----------------------------------------------------------------------------

export async function registerBridge(): Promise<void> {
  const found = await stored()
  if (!found.server || found.demo) return
  const scripting = api().scripting
  await unregisterBridge()
  await scripting
    .registerContentScripts([{ id: 'nm-bridge', matches: [found.server + '/*'], js: ['bridge.js'], runAt: 'document_start', persistAcrossSessions: false }])
    .catch(() => undefined)
}

async function unregisterBridge(): Promise<void> {
  const scripting = api().scripting
  const there = await scripting.getRegisteredContentScripts({ ids: ['nm-bridge'] }).catch(() => [])
  if (there.length) await scripting.unregisterContentScripts({ ids: ['nm-bridge'] }).catch(() => undefined)
}

// --- Watching an area (AC-6, AC-20) -----------------------------------------------------------------------------------

export interface AreaConfig {
  url: string
  lists: { id: number; name: string; owner: string | null }[]
  listId: number | null
  entryId: number | null
  entryList: string | null
  allowed: string[]
  every: string
}

/** The block picked on the page: its selector and name for the watcher, its text, the page's address and title. */
export interface AreaPick {
  selector: string
  name: string
  text: string
  url: string
  title: string
  /** The texts shown struck through in the block (a recommended price; MARK-5 EC-13). */
  struck?: string[]
}

/** One run of the area picker on a tab. The page only ever gets the run's number: the lists, their owners and the
 * bar live in the extension (``area.html`` in a frame of the extension), so a foreign page can neither read nor click
 * them (Prüfung 2, C2). */
interface AreaRun {
  tabId: number
  config: AreaConfig
  pick?: AreaPick
}

/** What the bar "Bereich beobachten" shows (``area.ts``). */
export interface AreaBar {
  config: AreaConfig
  pick: AreaPick
  price: { value: number; currency: string; text: string } | null
}

let areaReturn: { entryId: number; tabId: number } | null = null

/** Forgets what the extension holds in memory only (the index of saved addresses, recent saves, a pending area): for
 * a new connection, and between tests. */
export function forgetMemory(): void {
  index = null
  recentSaves.clear()
  recentTabSaves.clear()
  areaReturn = null
  taken.clear()
  capturing.clear()
  results.clear()
}

function runNumber(): string {
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

async function areaRuns(): Promise<Record<string, AreaRun>> {
  return ((await sessionArea().get('areaRuns')).areaRuns ?? {}) as Record<string, AreaRun>
}

async function keepAreaRuns(runs: Record<string, AreaRun>): Promise<void> {
  await sessionArea().set({ areaRuns: runs })
}

async function areaRun(run: string): Promise<AreaRun> {
  const found = (await areaRuns())[run]
  if (!found) throw new Problem('refused', 'area_gone')
  return found
}

/** Strg+Umschalt+B or "Bereich auf dieser Seite wählen": the picker on the page (EC-3: never on the browser's own). */
export async function startArea(tab: Tab | undefined, entryId: number | null = null): Promise<{ ok: boolean; problem?: string }> {
  if (!tab?.id || !savable(tab.url)) return { ok: false, problem: t('blocked.title') }
  const found = await stored()
  if (!found.token) return { ok: false, problem: t('setup.title') }
  const state = (await refreshState()) ?? found.state
  const lists = (state?.lists ?? []).map((row) => ({ id: row.id, name: listName(row), owner: row.owner }))
  let entryList: string | null = null
  let knownEntry = entryId
  if (knownEntry === null && tab.url) {
    const rows = (await savedIndex()).get(urlKey(tab.url))
    if (rows?.length) knownEntry = rows[0][0]
  }
  if (knownEntry !== null) {
    const listOf = (await savedIndex()).get(urlKey(tab.url ?? ''))?.find((row) => row[0] === knownEntry)?.[1]
    entryList = listName(state?.lists.find((row) => row.id === listOf)) || null
  }
  const allowed = state?.allowed_every ?? ['15m', '1h', '6h', '1d', '7d']
  const every = allowed.includes('6h') ? '6h' : (allowed.find((each) => ['1d', '7d'].includes(each)) ?? allowed[0])
  const config: AreaConfig = { url: tab.url ?? '', lists, listId: state?.default_list ?? state?.recent[0] ?? null, entryId: knownEntry, entryList, allowed, every }
  const run = runNumber()
  // One run per tab: a new one on the same tab replaces the one before.
  const runs = Object.fromEntries(Object.entries(await areaRuns()).filter(([, each]) => each.tabId !== tab.id))
  await keepAreaRuns({ ...runs, [run]: { tabId: tab.id, config } })
  try {
    await api().scripting.executeScript({ target: { tabId: tab.id }, files: ['picker.js'] })
    await api().tabs.sendMessage(tab.id, { type: 'nm-area-start', run })
    return { ok: true }
  } catch {
    return { ok: false, problem: t('blocked.title') }
  }
}

/** The picker on the page picked a block: kept for the bar, which the picker then opens in its frame. Only the
 * picker in the run's own tab may hand one in. */
export async function areaPicked(run: string, pick: AreaPick, tabId: number | undefined): Promise<{ ok: boolean }> {
  const runs = await areaRuns()
  const found = runs[run]
  if (!found || found.tabId !== tabId) return { ok: false }
  const clean = (text: unknown, most: number) => String(text ?? '').slice(0, most)
  const struck = Array.isArray(pick.struck) ? pick.struck.slice(0, 20).map((each) => clean(each, 200)) : []
  found.pick = { selector: clean(pick.selector, 2000), name: clean(pick.name, 60), text: clean(pick.text, 2000), url: clean(pick.url, 4096), title: clean(pick.title, 2000), struck }
  await keepAreaRuns(runs)
  return { ok: true }
}

/** What the bar shows: the lists, the beats, the picked block and, if its text holds one, the price in it. */
export async function areaBar(run: string): Promise<AreaBar> {
  const found = await areaRun(run)
  if (!found.pick) throw new Problem('refused', 'area_gone')
  const price = found.pick.text ? await priceIn(found.pick.text, found.pick.struck ?? []) : null
  return { config: found.config, pick: found.pick, price }
}

/** "Beobachten" in the bar: the watcher for the picked block, on the page the run belongs to. */
export async function areaWatch(run: string, listId: number | null, spec: WatchSpec): Promise<{ ok: boolean; problem?: string }> {
  const found = await areaRun(run)
  if (!found.pick) return { ok: false, problem: t('problem.generic') }
  return watch({ url: found.pick.url, title: found.pick.title, listId, entryId: found.config.entryId, spec }, found.tabId)
}

/** "Abbrechen", Esc or done in the bar (``again``: "Anderen Bereich wählen"): the picker on the page hears it. */
export async function areaEnd(run: string, again = false): Promise<void> {
  const runs = await areaRuns()
  const found = runs[run]
  if (!found) return
  if (!again) {
    delete runs[run]
    await keepAreaRuns(runs)
  }
  await api().tabs.sendMessage(found.tabId, { type: again ? 'nm-area-again' : 'nm-area-stop', run }).catch(() => undefined)
}

/** The bar's height, so its frame on the page fits it. */
export async function areaSize(run: string, height: number): Promise<void> {
  const found = (await areaRuns())[run]
  if (!found) return
  await api().tabs.sendMessage(found.tabId, { type: 'nm-area-size', run, height: Math.max(80, Math.min(600, Math.round(height))) }).catch(() => undefined)
}

/** From nexmark's watcher dialog (AC-20): back to the page's tab, the picker for this entry there. */
export async function pickFromPage(entryId: number, tabId: number, bridgeTab: number | undefined): Promise<{ ok: boolean; problem?: string }> {
  const tab = await api().tabs.get(tabId).catch(() => undefined)
  if (!tab?.id) return { ok: false, problem: 'tab_gone' }
  await api().tabs.update(tab.id, { active: true })
  if (tab.windowId !== undefined) await api().windows?.update(tab.windowId, { focused: true }).catch(() => undefined)
  if (bridgeTab !== undefined) areaReturn = { entryId, tabId: bridgeTab }
  const started = await startArea(tab, entryId)
  return started.ok ? started : { ok: false, problem: 'tab_gone' }
}

export async function priceIn(text: string, struck: string[] = []): Promise<{ value: number; currency: string; text: string } | null> {
  try {
    const answer = await guarded((server, token) => call<{ price: { value: number; currency: string; text: string } | null }>(server, token, 'POST', '/api/watch/price', { text: text.slice(0, 2000), struck }))
    return answer.data.price
  } catch {
    return null
  }
}

/** "Beobachten" (AC-6): the watcher with the area; a page not saved yet is saved with it. */
export async function watch(request: { url: string; title: string; listId: number | null; entryId: number | null; spec: WatchSpec }, tabId?: number): Promise<{ ok: boolean; problem?: string }> {
  try {
    let entryId = request.entryId
    if (entryId !== null) {
      await guarded((server, token) => call(server, token, 'POST', `/api/entries/${entryId}/watchers`, request.spec))
    } else {
      const view = await save({ url: request.url, title: request.title, tabId }, request.listId, { watchers: [request.spec] })
      if (view.view === 'offline' || view.view === 'ended') return { ok: true }
      if (view.view !== 'saved') return { ok: false, problem: view.view === 'problem' ? view.text : t('problem.generic') }
      entryId = view.answer.entry.id
      if (view.answer.state === 'already') await guarded((server, token) => call(server, token, 'POST', `/api/entries/${entryId}/watchers`, request.spec))
    }
    if (areaReturn && areaReturn.entryId === entryId) {
      await api().tabs.sendMessage(areaReturn.tabId, { type: 'nm-watched', entryId }).catch(() => undefined)
      areaReturn = null
    }
    if (tabId !== undefined) await showTab(tabId, request.url)
    return { ok: true }
  } catch (problem) {
    return { ok: false, problem: problem instanceof Problem ? problemText(problem) : t('problem.generic') }
  }
}

// --- The menu on links (AC-4) ----------------------------------------------------------------------------------

export async function buildMenus(): Promise<void> {
  const menus = api().contextMenus
  await menus.removeAll()
  const found = await stored()
  const state = found.state
  menus.create({ id: 'nm-link', title: t('menu.save'), contexts: ['link'] })
  const last = state?.lists.find((row) => row.id === state.recent[0])
  if (found.token && last && !last.inbox) menus.create({ id: `nm-link-list-${last.id}`, parentId: 'nm-link', title: last.name.slice(0, 60), contexts: ['link'] })
  menus.create({ id: 'nm-link-inbox', parentId: 'nm-link', title: t('menu.inbox'), contexts: ['link'] })
  menus.create({ id: 'nm-link-choose', parentId: 'nm-link', title: t('menu.choose'), contexts: ['link'] })
}

/** Opens the popup for the list choice; where the browser does not allow it, a small window with the same page. */
export async function openPicker(target: { url: string; title: string; tabId?: number }): Promise<void> {
  await sessionArea().set({ pickFor: target })
  const action = api().action
  try {
    if (!action.openPopup) throw new Error('no popup')
    await action.openPopup()
  } catch {
    await api().windows?.create({ url: api().runtime.getURL('popup.html?window=1'), type: 'popup', width: 400, height: 580, focused: true })
  }
}

export async function menuClicked(info: { menuItemId: string | number; linkUrl?: string; linkText?: string }, tab: Tab | undefined): Promise<void> {
  const id = String(info.menuItemId)
  if (!info.linkUrl || !id.startsWith('nm-link')) return
  const found = await stored()
  const target = { url: info.linkUrl, title: info.linkText ?? '' }
  if (!found.token || !savable(info.linkUrl)) {
    await openPicker(target)
    return
  }
  if (id === 'nm-link-choose') {
    await openPicker(target)
    return
  }
  let listId: number | null = null
  if (id === 'nm-link-inbox') listId = found.state?.lists.find((row) => row.inbox)?.id ?? null
  else if (id.startsWith('nm-link-list-')) listId = Number(id.slice('nm-link-list-'.length))
  else if (id === 'nm-link') listId = found.state?.recent[0] ?? null
  const view = await save(target, listId)
  if (view.view === 'saved') {
    if (view.answer.fallback) await keep({ notice: { list: listName(view.answer.fallback) || view.answer.fallback.name } })
    await flash(tab?.id, view.answer.fallback ? '!' : '✓')
  } else await showBadge()
}

export async function commandRun(name: string, tab: Tab | undefined): Promise<void> {
  const active = tab ?? (await api().tabs.query({ active: true, currentWindow: true }))[0]
  if (name === 'pick-list') {
    await openPicker({ url: active?.url ?? '', title: active?.title ?? '', tabId: active?.id })
    return
  }
  if (name === 'pick-area') {
    const started = await startArea(active)
    if (!started.ok) await openPicker({ url: active?.url ?? '', title: active?.title ?? '', tabId: active?.id })
  }
}

// --- Start ------------------------------------------------------------------------------------------------------

export async function started(): Promise<void> {
  await api().alarms.create('nm-sync', { periodInMinutes: 5 })
  await buildMenus()
  const found = await stored()
  if (found.token) {
    await registerBridge()
    if (found.queue?.length) await api().alarms.create('nm-retry', { periodInMinutes: 1 })
  }
  await showBadge()
  await showActiveTabs()
}

export async function alarmRang(name: string): Promise<void> {
  if (name === 'nm-sync') {
    await syncSaved()
    await replay()
  } else if (name === 'nm-retry') await replay()
}

// --- The page from the browser (MARK-32) ------------------------------------------------------------------------

/** What the saved view offers: the box and "Nochmal senden" (``can``: the account may add versions), and whether the
 * page is on its way already (``started``). Missing on a server without MARK-32 (EC-11). */
export interface CaptureOffer {
  can: boolean
  started: boolean
}

export type CaptureProblem =
  | 'not_capturable'
  | 'no_shot'
  | 'no_page'
  | 'html_too_big'
  | 'shot_too_big'
  | 'too_many'
  | 'no_room'
  | 'unreachable'
  | 'read_only'
  | 'failed'

/** What came of sending the page: the sizes that went (AC-1), each problem (AC-8, EC-3, EC-4, EC-9), and whether
 * "Nochmal senden" may help. In the demo the small picture it keeps (AC-12). */
export interface CaptureResult {
  entryId: number
  sent: { shot: number; html: number } | null
  problems: CaptureProblem[]
  again: boolean
  demo: boolean
  thumb?: string | null
}

interface Taken {
  shot: Blob | null
  html: Blob | null
  url: string
  title: string
  key: string
  problems: CaptureProblem[]
}

/** The last page taken per entry, while the popup is open, for "Nochmal senden" with the same key (EC-4). Only in
 * memory, never in storage (EC-6). */
const taken = new Map<number, Taken>()
const capturing = new Map<number, Promise<CaptureResult>>()
const results = new Map<number, CaptureResult>()

/** The server takes the page from the browser (EC-11). */
export function canCapture(state: State | undefined): boolean {
  return !!state?.capture
}

/** Saving into the list sends the page along by itself (AC-3); the server worked it out from the account's setting. */
export function capturesInto(state: State | undefined, listId: number | null): boolean {
  if (!state?.capture || listId === null) return false
  return !!state.lists.find((row) => row.id === listId)?.capture
}

function editable(level: string | undefined): boolean {
  return level === undefined || level === 'owner' || level === 'edit'
}

function dataBlob(dataUrl: string): Blob | null {
  const comma = dataUrl.indexOf(',')
  if (!dataUrl.startsWith('data:image/jpeg;base64,') || comma < 0) return null
  const text = atob(dataUrl.slice(comma + 1))
  const bytes = new Uint8Array(text.length)
  for (let at = 0; at < text.length; at++) bytes[at] = text.charCodeAt(at)
  return new Blob([bytes], { type: 'image/jpeg' })
}

/** Takes the visible part and the HTML of the tab (AC-1, EC-2); a page the browser keeps the extension out of is
 * ``not_capturable`` (EC-3); a part over its limit stays home and is said (AC-8). */
async function takePage(tabId: number): Promise<Omit<Taken, 'key'>> {
  const found = await stored()
  const limits = found.state?.capture ?? { html_most: 15 * 1024 * 1024, shot_most: 10 * 1024 * 1024 }
  const nothing = { shot: null, html: null, url: '', title: '', problems: ['not_capturable' as CaptureProblem] }
  const tab = await api().tabs.get(tabId).catch(() => undefined)
  if (!tab?.url || !savable(tab.url) || tab.active === false) return nothing
  let shot: Blob | null
  let page: Snapshot | null = null
  try {
    shot = dataBlob(await api().tabs.captureVisibleTab(tab.windowId, { format: 'jpeg', quality: 85 }))
  } catch {
    shot = null
  }
  try {
    const results = await api().scripting.executeScript({ target: { tabId }, func: pageSnapshot })
    const first = Array.isArray(results) ? (results[0] as { result?: unknown } | undefined)?.result : undefined
    if (first && typeof first === 'object' && typeof (first as Snapshot).html === 'string') page = first as Snapshot
  } catch {
    page = null
  }
  if (!shot && !page) return nothing
  // One part the browser would not give goes unsaid nowhere: the other goes, and the popup names the missing one.
  const problems: CaptureProblem[] = [...(shot ? [] : ['no_shot' as const]), ...(page ? [] : ['no_page' as const])]
  let html = page ? new Blob([page.html], { type: 'text/html' }) : null
  if (shot && shot.size > limits.shot_most) {
    problems.push('shot_too_big')
    shot = null
  }
  if (html && html.size > limits.html_most) {
    problems.push('html_too_big')
    html = null
  }
  const url = page && savable(page.url) ? page.url.slice(0, 4096) : tab.url
  return { shot, html, url, title: (page?.title ?? tab.title ?? '').slice(0, 2000), problems }
}

function captureProblem(problem: unknown): { code: CaptureProblem; again: boolean } {
  if (!(problem instanceof Problem)) return { code: 'failed', again: true }
  if (problem.kind === 'unreachable' && problem.status === 507) return { code: 'no_room', again: true }
  if (problem.kind === 'unreachable') return { code: 'unreachable', again: true }
  if (problem.status === 429) return { code: 'too_many', again: true }
  if (problem.code === 'shot_too_big' || problem.code === 'html_too_big') return { code: problem.code, again: false }
  if (problem.status === 403 || problem.status === 404) return { code: 'read_only', again: false }
  return { code: 'failed', again: problem.kind !== 'ended' }
}

async function sendTaken(entryId: number, page: Taken): Promise<CaptureResult> {
  const demo = await inDemo()
  if (!page.shot && !page.html) return { entryId, sent: null, problems: page.problems, again: false, demo }
  const form = new FormData()
  if (page.shot) form.append('shot', page.shot, 'shot.jpg')
  if (page.html) form.append('html', page.html, 'page.html')
  form.append('url', page.url)
  form.append('title', page.title)
  form.append('key', page.key)
  try {
    const answer = await guarded((server, token) => call<CaptureAnswer>(server, token, 'POST', `/api/extension/entries/${entryId}/capture`, form))
    taken.delete(entryId)
    return { entryId, sent: { shot: page.shot?.size ?? 0, html: page.html?.size ?? 0 }, problems: page.problems, again: false, demo, ...(demo ? { thumb: answer.data.thumb ?? null } : {}) }
  } catch (problem) {
    const { code, again } = captureProblem(problem)
    if (!again) taken.delete(entryId)
    return { entryId, sent: null, problems: [...page.problems, code], again, demo }
  }
}

/** Sends the page of the tab as a version of the entry (AC-1, AC-4); ``again`` sends what was taken before with the
 * same key (EC-4, "Nochmal senden"). */
export function capture(entryId: number, tabId: number | undefined, again = false): Promise<CaptureResult> {
  const running = capturing.get(entryId)
  if (running) return running
  const work = (async () => {
    const before = again ? taken.get(entryId) : undefined
    if (before) return sendTaken(entryId, before)
    // "Nochmal senden" once it went: the version is there, nothing twice (EC-4).
    const done = again ? results.get(entryId) : undefined
    if (done?.sent) return done
    if (tabId === undefined) return { entryId, sent: null, problems: ['not_capturable' as CaptureProblem], again: false, demo: await inDemo() }
    const page: Taken = { ...(await takePage(tabId)), key: newKey() }
    if (page.shot || page.html) taken.set(entryId, page)
    return sendTaken(entryId, page)
  })()
  capturing.set(entryId, work)
  void work
    .then((result) => void results.set(entryId, result))
    .finally(() => capturing.delete(entryId))
  return work
}

function startCapture(entryId: number, tabId: number): void {
  void capture(entryId, tabId)
}

/** What came of the sending the save started (the popup asks once it shows "Gespeichert"). */
export function captured(entryId: number): Promise<CaptureResult | null> {
  return capturing.get(entryId) ?? Promise.resolve(results.get(entryId) ?? null)
}

// --- The demo -------------------------------------------------------------------------------------------------------

/** "Demo ausprobieren": the extension works against example lists in the browser, without a server. Pages that wait
 * for a server stay aside and come back when the demo ends. */
export async function startDemo(): Promise<View> {
  const found = await stored()
  if (found.token) return { view: 'connected', blocked: false, info: await connectedInfo() }
  forgetMemory()
  await sessionArea().remove('pending')
  await api().storage.local.remove(['ended', 'state', 'saved', 'connection', 'account'])
  await keep({ demo: demoData(), server: DEMO_SERVER, token: DEMO_TOKEN, queueBeforeDemo: found.queue ?? [], queue: [], notice: null })
  await api().alarms.clear('nm-retry')
  await refreshState()
  await syncSaved()
  await showBadge()
  return { view: 'connected', blocked: false, info: await connectedInfo() }
}

/** "Demo beenden": the example lists, entries, watchers and pages waiting in the demo go; the first start again. */
export async function endDemo(): Promise<View> {
  const found = await stored()
  if (!found.demo) return { view: 'setup', server: found.lastServer ?? '' }
  const before = found.queueBeforeDemo ?? []
  forgetMemory()
  await api().storage.local.remove(['demo', 'queueBeforeDemo', 'token', 'account', 'connection', 'ended', 'state', 'saved', 'server', 'notice', 'queue'])
  if (before.length) await keep({ queue: before })
  else await api().alarms.clear('nm-retry')
  await buildMenus()
  await showBadge()
  await showActiveTabs()
  return { view: 'setup', server: found.lastServer ?? '' }
}

/** The demo's box "Server nicht erreichbar spielen": with it, saving queues as with a server away; without it, what
 * waits goes into the example lists. */
export async function demoDown(down: boolean): Promise<ConnectedInfo> {
  await setDown(down)
  if (!down) await replay()
  return connectedInfo()
}

// --- Feeds of the page (MARK-30 AC-7) -------------------------------------------------------------------------------

export interface PageFeed {
  url: string
  title: string
}

export interface FeedFound {
  url: string
  title: string
  count: number
}

export interface Subscribed {
  name: string
  list: { id: number; name: string; inbox: boolean } | null
}

const FEEDS_SHOWN = 10

/** Runs in the page (and nowhere else, so it uses nothing from outside): the feeds its head names. */
function feedsInPage(): { url: string; title: string }[] {
  const out: { url: string; title: string }[] = []
  for (const link of Array.from(document.querySelectorAll<HTMLLinkElement>('link[href]'))) {
    const rel = (link.getAttribute('rel') ?? '').toLowerCase().split(/\s+/)
    const type = (link.getAttribute('type') ?? '').toLowerCase().split(';')[0].trim()
    if (!rel.includes('alternate') || (type !== 'application/rss+xml' && type !== 'application/atom+xml')) continue
    out.push({ url: link.href, title: link.getAttribute('title') ?? '' })
  }
  return out
}

/** What the page said, as data: web addresses only, each once, the first ten. */
function cleanFeeds(raw: unknown): PageFeed[] {
  if (!Array.isArray(raw)) return []
  const out: PageFeed[] = []
  for (const item of raw as { url?: unknown; title?: unknown }[]) {
    if (!item || typeof item.url !== 'string' || !savable(item.url) || out.some((each) => each.url === item.url)) continue
    out.push({ url: item.url, title: typeof item.title === 'string' ? item.title.replace(/\s+/g, ' ').trim().slice(0, 200) : '' })
    if (out.length >= FEEDS_SHOWN) break
  }
  return out
}

/** The feeds the open page names in its head. The demo offers its example feed on a page without one (AC-7). */
export async function pageFeeds(tabId: number | undefined): Promise<PageFeed[]> {
  let found: PageFeed[] = []
  if (tabId !== undefined) {
    try {
      const results = await api().scripting.executeScript({ target: { tabId }, func: feedsInPage })
      found = cleanFeeds(Array.isArray(results) ? (results[0] as { result?: unknown } | undefined)?.result : undefined)
    } catch {
      // A page the browser keeps the extension out of: no feeds.
    }
  }
  if (!found.length && (await stored()).demo) found = [{ url: DEMO_FEED, title: t('demo.feedTitle') }]
  return found
}

/** The lists a feed may add to, those the click saves into first. */
export async function feedLists(): Promise<{ lists: ListRow[]; recent: number[] }> {
  const state = (await refreshState()) ?? (await stored()).state
  return { lists: state?.lists ?? [], recent: state?.recent ?? [] }
}

export async function checkFeed(url: string): Promise<FeedFound> {
  const answer = await guarded((server, token) => call<FeedFound>(server, token, 'POST', '/api/feeds/check', { url }))
  return answer.data
}

export async function subscribeFeed(url: string, listId: number, every: number, name: string): Promise<Subscribed> {
  const answer = await guarded((server, token) => call<Subscribed>(server, token, 'POST', '/api/feeds', { url, list_id: listId, every, name }))
  return { name: answer.data.name, list: answer.data.list }
}
