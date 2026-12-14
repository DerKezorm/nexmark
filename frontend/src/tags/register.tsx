/**
 * Docks the page "Tags" (MARK-20) onto the frame, once, before the first render: the page `/tags` and the place
 * "Tags" in the sidebar right below "Alle Einträge" (the phone's overview shows it there as well).
 */
import { FEATURE_ROUTES, SIDEBAR_PLACES } from '../extensions'
import { TagsPage, TagsPlace } from './TagsPage'

let done = false

function registerTags(): void {
  if (done) return
  done = true
  FEATURE_ROUTES.push({ path: 'tags', element: <TagsPage /> })
  const all = SIDEBAR_PLACES.findIndex((place) => place.key === 'all')
  SIDEBAR_PLACES.splice(all < 0 ? SIDEBAR_PLACES.length : all + 1, 0, { key: 'tags', render: () => <TagsPlace /> })
}

registerTags()
