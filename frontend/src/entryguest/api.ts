/** The link for guests of one entry (MARK-31): the module teilen's kind `entry`, the event that opens its dialog. */
export const ENTRY_KIND = 'entry'
export const ENTRY_GUEST_OPEN = 'nexmark:entry-guest-open'

export type EntryGuestTarget = { id: number; title: string }

export function openEntryGuest(target: EntryGuestTarget): void {
  window.dispatchEvent(new CustomEvent<EntryGuestTarget>(ENTRY_GUEST_OPEN, { detail: target }))
}
