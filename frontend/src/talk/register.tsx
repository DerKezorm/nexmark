/**
 * Docks voting and commenting (MARK-11) onto the entries, once, before the first render (imported in `main.tsx`): the
 * thumbs on every row and tile of a shared list, the votes and the history "Kommentare und Änderungen" above the note
 * of an entry.
 */
import { ENTRY_SLOTS } from '../entries/slots'
import { RowTalk, TalkBox } from './parts'

let done = false

function registerTalk(): void {
  if (done) return
  done = true
  ENTRY_SLOTS.rowExtra = (entry) => <RowTalk entry={entry} />
  const side = ENTRY_SLOTS.detailSide
  ENTRY_SLOTS.detailSide = (entry) => (
    <>
      {side?.(entry)}
      <TalkBox entry={entry} />
    </>
  )
}

registerTalk()
