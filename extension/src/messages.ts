/**
 * The messages the popup, the area picker, its bar (``area.html``) and the bridge on nexmark's page send to the
 * background, and how it answers them. The background does the work, so that a popup closed early loses nothing (AC-11).
 */
import { api, type MessageSender, type Tab } from './browser'
import * as core from './core'
import { t } from './i18n'
import { Problem } from './server'

export type Message =
  | { type: 'open'; mode?: string; tab?: Tab }
  | { type: 'save'; target: { url: string; title: string; tabId?: number }; listId: number | null; capture?: core.CaptureWish }
  | { type: 'capture'; entryId: number; tabId?: number; again?: boolean }
  | { type: 'captured'; entryId: number }
  | { type: 'edit'; entryId: number; fields: { title?: string | null; note?: string; tags?: string[] } }
  | { type: 'move'; entryId: number; listId: number }
  | { type: 'remove'; entryId: number }
  | { type: 'createList'; name: string; target: { url: string; title: string; tabId?: number }; capture?: core.CaptureWish }
  | { type: 'openEntry'; entryId: number }
  | { type: 'openWatch'; entryId: number; tabId?: number }
  | { type: 'openNexmark' }
  | { type: 'openShortcuts' }
  | { type: 'connect'; server: string }
  | { type: 'disconnect' }
  | { type: 'otherServer' }
  | { type: 'retry' }
  | { type: 'discard' }
  | { type: 'areaPicked'; run: string; pick: core.AreaPick }
  | { type: 'areaBar'; run: string }
  | { type: 'areaWatch'; run: string; listId: number | null; spec: import('./server').WatchSpec }
  | { type: 'areaEnd'; run: string; again?: boolean }
  | { type: 'areaSize'; run: string; height: number }
  | { type: 'pick-area'; entryId: number; tab: number }
  | { type: 'demoStart' }
  | { type: 'demoEnd' }
  | { type: 'demoDown'; down: boolean }
  | { type: 'tabs'; tabs: Tab[] }
  | { type: 'saveTabs'; pages: core.TabPage[]; listId: number }
  | { type: 'createListTabs'; name: string; pages: core.TabPage[] }
  | { type: 'pageFeeds'; tabId?: number }
  | { type: 'feedLists' }
  | { type: 'checkFeed'; url: string }
  | { type: 'subscribeFeed'; url: string; listId: number; every: number; name: string }

export type Reply = { ok: true; value?: unknown } | { ok: false; problem: string; code?: string }

export async function handle(message: Message, sender: MessageSender): Promise<Reply> {
  try {
    return { ok: true, value: await run(message, sender) }
  } catch (problem) {
    if (problem instanceof Problem) {
      if (problem.kind === 'unreachable') return { ok: false, problem: t('offline.title'), code: 'unreachable' }
      if (problem.kind === 'ended') return { ok: false, problem: t('ended.title'), code: 'ended' }
      return { ok: false, problem: core.problemText(problem), code: problem.code }
    }
    return { ok: false, problem: t('problem.generic') }
  }
}

/** The popup (also in its own window), not a script of the extension on a page: only it sends a page along
 * (MARK-32 AC-2). */
function fromPopup(sender: MessageSender): boolean {
  if (!sender.tab) return true
  return (sender.url ?? '').startsWith(api().runtime.getURL('popup.html'))
}

async function run(message: Message, sender: MessageSender): Promise<unknown> {
  if ((message.type === 'capture' || message.type === 'captured' || 'capture' in message) && !fromPopup(sender)) {
    throw new Problem('refused', 'no_right', 403)
  }
  switch (message.type) {
    case 'open':
      return core.opened(message.tab, message.mode)
    case 'save':
      return core.save(message.target, message.listId, message.capture === undefined ? {} : { capture: message.capture })
    case 'capture':
      return core.capture(message.entryId, message.tabId, message.again)
    case 'captured':
      return core.captured(message.entryId)
    case 'edit':
      return core.edit(message.entryId, message.fields)
    case 'move':
      return core.move(message.entryId, message.listId)
    case 'remove':
      return core.remove(message.entryId)
    case 'createList': {
      const made = await core.createList(message.name)
      return core.save(message.target, made.id, message.capture === undefined ? {} : { capture: message.capture })
    }
    case 'openEntry':
      return core.openPath(`/entries/${message.entryId}`)
    case 'openWatch':
      return core.openWatch(message.entryId, message.tabId)
    case 'openNexmark':
      return core.openPath('/')
    case 'openShortcuts':
      return core.openShortcuts()
    case 'connect':
      return core.connect(message.server)
    case 'disconnect':
      return core.disconnect()
    case 'otherServer':
      return core.otherServer()
    case 'retry':
      await core.replay()
      return (await core.stored()).queue ?? []
    case 'discard':
      return core.discardQueue()
    case 'areaPicked':
      return core.areaPicked(message.run, message.pick, sender.tab?.id)
    case 'areaBar':
      return core.areaBar(message.run)
    case 'areaWatch':
      return core.areaWatch(message.run, message.listId, message.spec)
    case 'areaEnd':
      return core.areaEnd(message.run, message.again)
    case 'areaSize':
      return core.areaSize(message.run, message.height)
    case 'pick-area':
      return core.pickFromPage(message.entryId, message.tab, sender.tab?.id)
    case 'demoStart':
      return core.startDemo()
    case 'demoEnd':
      return core.endDemo()
    case 'demoDown':
      return core.demoDown(message.down)
    case 'tabs':
      return core.tabsView(message.tabs)
    case 'saveTabs':
      return core.saveTabs(message.pages, message.listId)
    case 'createListTabs': {
      const made = await core.createList(message.name)
      return core.saveTabs(message.pages, made.id)
    }
    case 'pageFeeds':
      return core.pageFeeds(message.tabId)
    case 'feedLists':
      return core.feedLists()
    case 'checkFeed':
      return core.checkFeed(message.url)
    case 'subscribeFeed':
      return core.subscribeFeed(message.url, message.listId, message.every, message.name)
  }
}
