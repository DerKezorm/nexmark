/**
 * Docks the dead pages (MARK-6) onto the pages, once, after the watchers (imported in `main.tsx`): a dead, back or
 * refused page speaks first on its card and gets its box on the entry's page; otherwise the watchers speak.
 */
import { ENTRY_SLOTS } from '../entries/slots'
import { aliveLine, aliveState } from './lines'
import { AliveBox, AliveRowState } from './parts'

let done = false

function registerAlive(): void {
  if (done) return
  done = true
  const side = ENTRY_SLOTS.detailSide
  const rowState = ENTRY_SLOTS.rowState
  const changeLine = ENTRY_SLOTS.changeLine
  ENTRY_SLOTS.detailSide = (entry) => (
    <>
      <AliveBox entry={entry} />
      {side?.(entry)}
    </>
  )
  ENTRY_SLOTS.rowState = (entry, options) => {
    const state = aliveState(entry)
    // "Wieder da" is news, no warning: with the field "Wächter-Status" off it stays away (MARK-33 EC-7).
    if (state && !(options?.warnOnly && state === 'back')) return <AliveRowState entry={entry} />
    return rowState?.(entry, options) ?? null
  }
  ENTRY_SLOTS.changeLine = (entry, t, language) => (aliveState(entry) ? aliveLine(entry, t, language) : (changeLine?.(entry, t, language) ?? null))
}

registerAlive()
