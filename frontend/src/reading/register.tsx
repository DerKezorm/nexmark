/**
 * Docks the reading view (MARK-26) onto the frame, once, before the first render (imported in `main.tsx`): the page
 * `/entries/:entryId/read/:versionId`, "Lesen" at every version and the box "Markierungen (n)" under the note.
 */
import { ARCHIVE_SLOTS } from '../archive/slots'
import { ENTRY_SLOTS } from '../entries/slots'
import { FEATURE_ROUTES } from '../extensions'
import { HighlightsBox, ReadLink } from './parts'
import { ReaderPage } from './ReaderPage'

let done = false

function registerReading(): void {
  if (done) return
  done = true
  FEATURE_ROUTES.push({ path: 'entries/:entryId/read/:versionId', element: <ReaderPage /> })
  const action = ARCHIVE_SLOTS.versionAction
  ARCHIVE_SLOTS.versionAction = (entry, version, versions) => (
    <>
      <ReadLink entry={entry} version={version} />
      {action?.(entry, version, versions)}
    </>
  )
  const after = ENTRY_SLOTS.detailAfter
  ENTRY_SLOTS.detailAfter = (entry) => (
    <>
      <HighlightsBox entry={entry} />
      {after?.(entry)}
    </>
  )
}

registerReading()
