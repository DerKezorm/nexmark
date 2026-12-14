/**
 * Docks "Archiv verwalten" (MARK-36) onto nexmark: "Archivkopien neu anlegen …" in the menu of a list one may edit, the
 * dialog over every page, the bar of one's jobs over every page, and the cards "Archiv verwalten" and "Warteschlange"
 * under Server › Prüfen und Aufbewahren (the operator; the frame shows the server's areas to operators only).
 */
import i18next from 'i18next'

import { addSettingsCard, SHELL_BANNERS, SHELL_PARTS } from '../extensions'
import { LIST_SLOTS } from '../lists/slots'
import { openRearchive } from './api'
import { ManageCard, QueueCard } from './cards'
import { JobBar } from './JobBar'
import { RearchivePart } from './RearchiveDialog'

let done = false

function registerRearchive(): void {
  if (done) return
  done = true
  LIST_SLOTS.menu.push({
    key: 'rearchive',
    label: () => i18next.t('rearchive.menu'),
    shown: (list) => list.level !== 'read',
    run: (list) => openRearchive({ kind: 'list', listId: list.id }),
  })
  SHELL_PARTS.push({ key: 'rearchive-dialog', render: () => <RearchivePart /> })
  SHELL_BANNERS.push({ key: 'rearchive-jobs', render: () => <JobBar /> })
  addSettingsCard('check-keep', { key: 'rearchive-manage', render: () => <ManageCard /> })
  addSettingsCard('check-keep', { key: 'rearchive-queue', render: () => <QueueCard /> })
}

registerRearchive()
