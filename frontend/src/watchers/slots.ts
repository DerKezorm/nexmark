/**
 * Places in the watcher dialog other features fill (MARK-13 AC-20: "Bereich auf dieser Seite wählen" from the browser
 * extension). Each part gets the entry and the dialog's close.
 */
import type { ComponentType } from 'react'

export type DialogPart = ComponentType<{ entryId: number; onClose: () => void }>

export const WATCHER_DIALOG_PARTS: DialogPart[] = []
