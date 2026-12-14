/** Whether the dialog "Link speichern" is open and for which list (MARK-3 AC-1); null: closed. 0: no list chosen
 * (the inbox, or the first list one may edit). Files dropped on a list open it on "Datei" with them (MARK-27 AC-1). */
import { useSyncExternalStore } from 'react'

let open: number | null = null
let files: File[] = []
let opened = 0
const listeners = new Set<() => void>()

export function openSaveDialog(listId: number | null, dropped: File[] = []): void {
  open = listId ?? 0
  files = dropped
  opened += 1
  for (const listener of [...listeners]) listener()
}

export function closeSaveDialog(): void {
  open = null
  files = []
  for (const listener of [...listeners]) listener()
}

/** The files the dialog was opened with (read, not taken: a strict render reads twice). */
export function takeFiles(): File[] {
  return files
}

let shown: { listId: number; time: number } | null = null

/** The open dialog: its list and the how-manyth opening, so opening again (a new drop) makes a fresh one. */
export function useSaveDialog(): { listId: number; time: number } | null {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => {
      if (open === null) shown = null
      else if (!shown || shown.listId !== open || shown.time !== opened) shown = { listId: open, time: opened }
      return shown
    },
  )
}
