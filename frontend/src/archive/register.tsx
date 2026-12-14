/**
 * Docks the archive (MARK-4) onto an entry's page, once, before the first render (imported in `main.tsx`): the newest
 * version and the versions in the big column, the box "Archiv" beside the note.
 */
import { ENTRY_SLOTS } from '../entries/slots'
import { ArchiveMain, ArchiveSide } from './parts'

let done = false

function registerArchive(): void {
  if (done) return
  done = true
  ENTRY_SLOTS.detailMain = (entry) => <ArchiveMain entry={entry} />
  ENTRY_SLOTS.detailSide = (entry) => <ArchiveSide entry={entry} />
}

registerArchive()
