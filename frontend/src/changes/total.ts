import { useLists } from '../lists/store'

/** Every change not seen yet in every list the account sees (the sidebar, and the phone's bar with MARK-14). */
export function useUnseenTotal(): number {
  const { listing } = useLists()
  return [...(listing?.own ?? []), ...(listing?.shared ?? [])].reduce((sum, list) => sum + (list.unseen || 0), 0)
}
