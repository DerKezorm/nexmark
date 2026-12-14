/**
 * "Link für Gäste …" of an entry (MARK-31 AC-1, AC-5, AC-6): the part of the list's dialog "Teilen" in a dialog of its
 * own, on the module's routes of the kind `entry`; with "Archivkopie zeigen", "Notiz zeigen" and "Neue Adresse".
 */
import { Globe } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Dialog } from '../components/Dialog'
import { entriesChanged } from '../entries/bus'
import { GuestLinkSection } from '../sharing/GuestLink'
import { ENTRY_GUEST_OPEN, ENTRY_KIND, type EntryGuestTarget } from './api'

export function EntryGuestDialog() {
  const { t } = useTranslation()
  const [target, setTarget] = useState<EntryGuestTarget | null>(null)
  useEffect(() => {
    const open = (event: Event) => setTarget((event as CustomEvent<EntryGuestTarget>).detail)
    window.addEventListener(ENTRY_GUEST_OPEN, open)
    return () => window.removeEventListener(ENTRY_GUEST_OPEN, open)
  }, [])
  if (!target) return null
  return (
    <Dialog title={t('entryGuest.title', { title: target.title })} onClose={() => setTarget(null)} lead={<Globe className="h-4 w-4 text-accent-500" aria-hidden />}>
      <div data-testid="entry-guest-dialog">
        <GuestLinkSection kind={ENTRY_KIND} thingId={target.id} text={t('entryGuest.text')} onChange={entriesChanged} bare />
      </div>
    </Dialog>
  )
}
