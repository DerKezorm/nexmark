/**
 * Docks the search (MARK-9) onto the frame, once, before the first render (imported in `main.tsx`): the page
 * `/search`, the place "Suche" at the top of the sidebar below "Letzte Änderungen", Ctrl/⌘+K, "In der Liste suchen" as this search, and the
 * box of the version a hit opened at the top of an entry's page.
 */
import { ENTRY_SLOTS } from '../entries/slots'
import { FEATURE_ROUTES, SHELL_PARTS, SIDEBAR_PLACES } from '../extensions'
import { FoundInVersion, ListSearch, SearchPlace, SearchShortcut } from './parts'
import { OperatorField } from './OperatorField'
import { SearchPage } from './SearchPage'

let done = false

function registerSearch(): void {
  if (done) return
  done = true
  FEATURE_ROUTES.push({ path: 'search', element: <SearchPage /> })
  // Right below "Letzte Änderungen", which stays at the very top (MARK-7 AC-8), whichever registers first.
  const changes = SIDEBAR_PLACES.findIndex((place) => place.key === 'changes')
  SIDEBAR_PLACES.splice(changes + 1, 0, { key: 'search', render: () => <SearchPlace /> })
  SHELL_PARTS.push({
    key: 'search-shortcut',
    render: () => <SearchShortcut />,
  })
  ENTRY_SLOTS.listSearch = (props) => <ListSearch {...props} />
  // MARK-29: operators, suggestions and marks in "In der Liste suchen" too.
  ENTRY_SLOTS.listSearchField = (props) => <OperatorField {...props} size="sm" testId="entries-search" />
  ENTRY_SLOTS.detailTop = (entry) => <FoundInVersion entry={entry} />
}

registerSearch()
