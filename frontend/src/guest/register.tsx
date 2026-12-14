/**
 * MARK-12 Öffentlicher Link: the guest page under `/g/<token>` (outside the sign-in and the shell) and the card
 * "Links für Gäste" in Server › General. The globe of the sidebar stands in `lists/SidebarLists.tsx`.
 */
import { GUEST_ROUTES, addSettingsCard } from '../extensions'
import { GuestPage } from './GuestPage'
import { GuestLinksCard } from './SettingsCard'

GUEST_ROUTES.push({ path: 'g/:token', element: <GuestPage /> })
addSettingsCard('general', { key: 'guest-links', render: () => <GuestLinksCard /> })
