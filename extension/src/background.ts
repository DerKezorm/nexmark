/** The extension's background (service worker in Chrome and Edge, event page in Firefox): it listens and hands
 * everything to `core`. */
import { api } from './browser'
import * as core from './core'
import { handle, type Message } from './messages'

const browser = api()

browser.runtime.onInstalled.addListener(() => void core.started())
browser.runtime.onStartup.addListener(() => void core.started())

browser.runtime.onMessage.addListener((message, sender, answer) => {
  if (!message || typeof message !== 'object' || !('type' in message)) return false
  // Only the extension's own pages and its scripts on pages talk to it.
  if (sender.id && sender.id !== browser.runtime.id) return false
  void handle(message as Message, sender).then(answer)
  return true
})

browser.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.url || change.status === 'complete') void core.tabChanged(tabId, change.url ?? tab.url)
})
browser.tabs.onActivated.addListener(({ tabId }) => {
  void browser.tabs.get(tabId).then((tab) => core.showTab(tabId, tab.url)).catch(() => undefined)
})
browser.contextMenus.onClicked.addListener((info, tab) => void core.menuClicked(info, tab))
browser.commands.onCommand.addListener((name, tab) => void core.commandRun(name, tab))
browser.alarms.onAlarm.addListener((alarm) => void core.alarmRang(alarm.name))
browser.permissions.onAdded.addListener(() => void core.showActiveTabs())
