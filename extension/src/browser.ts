/**
 * The part of the browser's extension interface nexmark uses, in one shape for Chrome, Edge and Firefox (``browser``
 * in Firefox, ``chrome`` elsewhere; both answer with promises in Manifest V3). Tests put a stand-in in with `useApi`.
 */

export interface Tab {
  id?: number
  url?: string
  title?: string
  active?: boolean
  windowId?: number
}

export interface Listener<A extends unknown[]> {
  addListener(fn: (...args: A) => unknown): void
}

export interface MessageSender {
  tab?: Tab
  id?: string
  url?: string
}

export interface StorageArea {
  get(keys?: string | string[] | null): Promise<Record<string, unknown>>
  set(items: Record<string, unknown>): Promise<void>
  remove(keys: string | string[]): Promise<void>
}

export interface MenuItem {
  id: string
  title: string
  contexts?: string[]
  parentId?: string
  visible?: boolean
}

export interface Api {
  runtime: {
    id?: string
    getURL(path: string): string
    sendMessage(message: unknown): Promise<unknown>
    onMessage: Listener<[unknown, MessageSender, (answer: unknown) => void]>
    onInstalled: Listener<[unknown]>
    onStartup: Listener<[]>
    getPlatformInfo(): Promise<{ os: string }>
    getManifest(): { version: string }
    getBrowserInfo?: () => Promise<{ name: string }>
  }
  storage: { local: StorageArea; session?: StorageArea }
  tabs: {
    query(info: { active?: boolean; currentWindow?: boolean; lastFocusedWindow?: boolean }): Promise<Tab[]>
    get(tabId: number): Promise<Tab>
    create(info: { url: string; active?: boolean; openerTabId?: number }): Promise<Tab>
    update(tabId: number, info: { active?: boolean }): Promise<Tab>
    remove(tabId: number): Promise<void>
    sendMessage(tabId: number, message: unknown): Promise<unknown>
    /** MARK-32: the visible part of the active tab of a window, after a click of the account (``activeTab``). */
    captureVisibleTab(windowId: number | undefined, options: { format: 'jpeg' | 'png'; quality?: number }): Promise<string>
    onUpdated: Listener<[number, { url?: string; status?: string }, Tab]>
    onActivated: Listener<[{ tabId: number; windowId: number }]>
    onRemoved: Listener<[number]>
  }
  windows?: {
    create(info: { url: string; type: string; width: number; height: number; focused?: boolean }): Promise<unknown>
    update(windowId: number, info: { focused: boolean }): Promise<unknown>
  }
  action: {
    setIcon(details: { tabId?: number; path: Record<string, string> }): Promise<void>
    setBadgeText(details: { tabId?: number; text: string }): Promise<void>
    setBadgeBackgroundColor(details: { tabId?: number; color: string }): Promise<void>
    setTitle(details: { tabId?: number; title: string }): Promise<void>
    openPopup?: () => Promise<void>
  }
  contextMenus: {
    create(item: MenuItem): unknown
    update(id: string, item: Partial<MenuItem>): Promise<void> | void
    removeAll(): Promise<void>
    onClicked: Listener<[{ menuItemId: string | number; linkUrl?: string; linkText?: string; pageUrl?: string }, Tab | undefined]>
  }
  commands: {
    getAll(): Promise<{ name?: string; shortcut?: string }[]>
    onCommand: Listener<[string, Tab | undefined]>
    openShortcutSettings?: () => Promise<void>
  }
  alarms: {
    create(name: string, info: { periodInMinutes?: number; delayInMinutes?: number }): Promise<void> | void
    clear(name: string): Promise<boolean>
    onAlarm: Listener<[{ name: string }]>
  }
  permissions: {
    contains(perms: { permissions?: string[]; origins?: string[] }): Promise<boolean>
    request(perms: { permissions?: string[]; origins?: string[] }): Promise<boolean>
    remove(perms: { permissions?: string[]; origins?: string[] }): Promise<boolean>
    onAdded: Listener<[{ permissions?: string[]; origins?: string[] }]>
  }
  scripting: {
    /** With ``func`` (MARK-30): the function runs in the page and each frame's answer comes back as ``result``. */
    executeScript(details: { target: { tabId: number; allFrames?: boolean }; files?: string[]; func?: () => unknown }): Promise<unknown>
    registerContentScripts(scripts: { id: string; matches: string[]; js: string[]; runAt?: string; persistAcrossSessions?: boolean }[]): Promise<void>
    unregisterContentScripts(filter?: { ids?: string[] }): Promise<void>
    getRegisteredContentScripts(filter?: { ids?: string[] }): Promise<{ id: string; matches?: string[] }[]>
  }
  i18n: {
    getMessage(name: string): string
    getUILanguage(): string
  }
}

let current: Api | undefined

/** The browser's interface (or the stand-in a test put in). */
export function api(): Api {
  if (current) return current
  const found = (globalThis as { browser?: Api; chrome?: Api }).browser ?? (globalThis as { chrome?: Api }).chrome
  if (!found) throw new Error('No extension interface')
  current = found
  return found
}

export function useApi(stand: Api | undefined): void {
  current = stand
}

/** Session storage where the browser has it (both do in their current versions), else local. */
export function sessionArea(): StorageArea {
  const storage = api().storage
  return storage.session ?? storage.local
}
