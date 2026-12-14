/** Words and choices shared by the card and the dialog of the feeds (MARK-30). */
import { useMemo } from 'react'

import type { ListRow } from '../lists/api'
import { useLists } from '../lists/store'
import type { Every } from './api'

export function everyText(every: Every, t: (key: string) => string): string {
  return t(`feeds.every.${every}`)
}

/** The lists a feed may add to, the inbox first. */
export function useTargets(): ListRow[] {
  const { listing } = useLists()
  return useMemo(() => {
    if (!listing) return []
    const own = [...listing.own].sort((a, b) => Number(b.inbox) - Number(a.inbox))
    return [...own, ...listing.shared.filter((list) => list.level === 'edit')]
  }, [listing])
}
