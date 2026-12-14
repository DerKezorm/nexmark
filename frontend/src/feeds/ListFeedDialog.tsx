/** "Feed abonnieren …" from the menu of a list (MARK-30 AC-1): the dialog with that list chosen. */
import { useEffect, useState } from 'react'

import { entriesChanged } from '../entries/bus'
import { FEED_SUBSCRIBE, FEEDS_CHANGED } from './api'
import { FeedDialog } from './FeedDialog'

export function ListFeedDialog() {
  const [listId, setListId] = useState<number | null>(null)
  useEffect(() => {
    const open = (event: Event) => setListId((event as CustomEvent<number>).detail)
    window.addEventListener(FEED_SUBSCRIBE, open)
    return () => window.removeEventListener(FEED_SUBSCRIBE, open)
  }, [])
  if (listId === null) return null
  return (
    <FeedDialog
      listId={listId}
      onClose={() => setListId(null)}
      onDone={() => {
        window.dispatchEvent(new Event(FEEDS_CHANGED))
        entriesChanged()
      }}
    />
  )
}
