/**
 * Docks the lists (MARK-2) onto the frame, once, before the first render (imported in `main.tsx`): the pages, the
 * sidebar's lists, places and trash, and the dialog "Neue Liste" behind `ACTIONS.newList`.
 */
import { ACTIONS, FEATURE_ROUTES, SHELL_PARTS, SIDEBAR_LISTS, SIDEBAR_PLACES, SIDEBAR_SECTIONS } from '../extensions'
import { AllEntriesPage } from './AllEntriesPage'
import { EditList } from './EditList'
import { HomePage } from './HomePage'
import { ListPage } from './ListPage'
import { NewListPart } from './NewListDialog'
import { setNewListOpen } from './newListState'
import { AllEntriesPlace, OwnLists, SharedLists, TrashPlace } from './SidebarLists'
import { useLists } from './store'
import { TrashPage } from './TrashPage'

/** "MIT MIR GETEILT" only while there is a shared list (called on every render of the sidebar). */
function useSharedLists() {
  const { listing } = useLists()
  return listing && listing.shared.length > 0 ? <SharedLists /> : null
}

let done = false

function registerLists(): void {
  if (done) return
  done = true
  ACTIONS.newList = () => setNewListOpen(true)
  FEATURE_ROUTES.push(
    { path: '', element: <HomePage /> },
    { path: 'all', element: <AllEntriesPage /> },
    { path: 'trash', element: <TrashPage /> },
    { path: 'lists/:listId', element: <ListPage /> },
    { path: 'lists/:listId/edit/:tab', element: <EditList /> },
  )
  SIDEBAR_PLACES.push({ key: 'all', render: () => <AllEntriesPlace /> })
  SIDEBAR_LISTS.own = () => <OwnLists />
  SIDEBAR_LISTS.shared = useSharedLists
  SIDEBAR_SECTIONS.push({ key: 'trash', render: () => <TrashPlace /> })
  SHELL_PARTS.push({ key: 'new-list', render: () => <NewListPart /> })
}

registerLists()
