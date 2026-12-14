/**
 * MARK-10 docks onto the lists and the shell, once, before the first render (`main.tsx`): "Teilen" in the head of an
 * own list, "Teilen …" and "Liste verlassen" in the list's menu "…", the tab "Teilen" of "Liste bearbeiten", over every
 * page the dialogs "Teilen" and "Verlassen", and the notice after an open list went away for this person (EC-4).
 */
import { SHELL_BANNERS, SHELL_PARTS } from '../extensions'
import i18n from '../i18n'
import { LIST_SLOTS } from '../lists/slots'
import { LIST_LOST } from '../lists/store'
import { SHARE_TEXTS } from '../vendor/nexteilen'
import { kitLanguageOf, ownTexts } from '../vendor/nexui'
import { LostGuide, LostNotice, ShareButton, SharingHost, ShareTab } from './Share'
import { askLeave, askShare, showLost } from './state'

let done = false

export function registerSharing(): void {
  if (done) return
  done = true
  LIST_SLOTS.share = (list) => <ShareButton list={list} />
  LIST_SLOTS.editTabs.share = (list) => <ShareTab list={list} />
  LIST_SLOTS.menu.push(
    {
      key: 'share',
      shown: (list) => list.level === 'owner' && !list.inbox,
      label: () => ownTexts('teilen', SHARE_TEXTS[kitLanguageOf(i18n.language)], i18n.language).terms.shareMenu,
      run: (list) => askShare(list),
    },
    {
      key: 'leave',
      shown: (list) => list.level !== 'owner',
      label: () => i18n.t('sharing.leaveMenu'),
      run: (list) => askLeave(list),
    },
  )
  LIST_LOST.push((list) => showLost({ id: list.id, name: list.name }))
  SHELL_PARTS.push({ key: 'sharing', render: () => <SharingHost /> }, { key: 'sharing-lost', render: () => <LostGuide /> })
  SHELL_BANNERS.push({ key: 'sharing-lost', render: () => <LostNotice /> })
}

registerSharing()
