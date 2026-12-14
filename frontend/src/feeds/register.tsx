/**
 * Docks the feeds (MARK-30) onto nexmark: the card "Feeds (RSS und Atom)" under Mein Konto › Import und Export and
 * "Feed abonnieren …" in the menu of a list one may add to, with that list chosen.
 */
import i18next from 'i18next'

import { addSettingsCard, SHELL_PARTS } from '../extensions'
import { LIST_SLOTS } from '../lists/slots'
import { FeedsCard } from './FeedsCard'
import { FEED_SUBSCRIBE } from './api'
import { ListFeedDialog } from './ListFeedDialog'

let done = false

function registerFeeds(): void {
  if (done) return
  done = true
  addSettingsCard('import-export', { key: 'feeds', render: () => <FeedsCard /> })
  LIST_SLOTS.menu.push({
    key: 'feed',
    label: () => i18next.t('feeds.add.open'),
    shown: (list) => list.level !== 'read',
    run: (list) => window.dispatchEvent(new CustomEvent(FEED_SUBSCRIBE, { detail: list.id })),
  })
  SHELL_PARTS.push({ key: 'feed-subscribe', render: () => <ListFeedDialog /> })
}

registerFeeds()
