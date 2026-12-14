/**
 * Sharing a list with accounts of this server (MARK-10): the module's dialog talks to its routes under `/api/sharing`
 * through the app's client. The dialog's tick "Neuen Personen eine Mail schicken" is nexmark's own (the module has no
 * place for it): while it is off, every share the dialog makes carries `X-Nexmark-Share-Mail: off` and the server sends
 * no mail (`backend/app/services/sharing.py`).
 */
import { api } from '../api/client'
import type { ShareRequest } from '../vendor/nexteilen'

export const KIND = 'list'
export const MAIL_HEADER = 'X-Nexmark-Share-Mail'

let mailToNew = true
const listeners = new Set<() => void>()

/** The tick of the dialog, on whenever the dialog opens (AC-1: on from the start). */
export function mailToNewPeople(): boolean {
  return mailToNew
}

export function setMailToNewPeople(on: boolean): void {
  mailToNew = on
  for (const listener of [...listeners]) listener()
}

export function watchMailToNewPeople(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export const shareRequest: ShareRequest = <T>(path: string, init?: Parameters<ShareRequest>[1]) =>
  api<T>(path, {
    ...init,
    headers: init?.method === 'PUT' && !mailToNew ? { [MAIL_HEADER]: 'off' } : undefined,
  })

/** The module's dialog without its own part "Link für Gäste" (its buttons "Link erstellen"/"Link widerrufen"):
 * nexmark puts its own part with the box "Link für Gäste an" there (`GuestLink.tsx`, MARK-12 AC-1, AC-12). Every
 * answer the dialog reads says the part is not offered; the link itself stays the module's, on the same routes. */
export const dialogRequest: ShareRequest = async <T>(path: string, init?: Parameters<ShareRequest>[1]) => {
  const answer = await shareRequest<T>(path, init)
  if (answer && typeof answer === 'object' && 'guest' in answer) {
    const guest = (answer as { guest: unknown }).guest
    if (guest && typeof guest === 'object') return { ...answer, guest: { ...guest, offered: false } } as T
  }
  return answer
}

/** Per person with access: since when and how many entries it added (the dialog's line, AC-1). */
export type SharingExtra = { id: number; since: string; added: number }

export const sharingApi = {
  /** Leaving a list somebody shared: the module's way, the own person taken out (AC-7). */
  leave: (listId: number, me: number) => api<void>(`/api/sharing/${KIND}/${listId}/people/${me}`, { method: 'DELETE' }),
  extra: (listId: number) => api<{ people: SharingExtra[] }>(`/api/lists/${listId}/sharing-extra`),
}
