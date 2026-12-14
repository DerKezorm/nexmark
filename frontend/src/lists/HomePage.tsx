/**
 * The index `/`: the empty start of MARK-1 (drawing S-Leer) while the account has nothing but its empty inbox and no
 * shared list (MARK-1 AC-3, MARK-2 EC-5); otherwise the home page (MARK-21), without it "Alle Einträge" in its place (no redirect: a list just made and
 * opened must not race a redirect of the start).
 */
import { AllEntriesPage } from './AllEntriesPage'
import { ListsHome } from '../pages/ListsHome'
import { LIST_SLOTS } from './slots'
import { useLists } from './store'

export function HomePage() {
  const { listing, failed } = useLists()
  if (!listing) return failed ? <ListsHome /> : null
  const empty = listing.shared.length === 0 && listing.own.every((list) => list.inbox && list.entries === 0)
  if (empty) return <ListsHome />
  return LIST_SLOTS.start ? <>{LIST_SLOTS.start()}</> : <AllEntriesPage />
}
