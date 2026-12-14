/**
 * Docks the watchers (MARK-5) onto the pages, once, before the first render (imported in `main.tsx`): the box
 * "Wächter" above the archive's box, the state on every row and tile, the area in the screenshot, the sentence of a
 * version, "Anpassen" and "Preis erkannt" in "Link speichern", the tab "Wächter" of "Liste bearbeiten" and more
 * watchers in "Neue Liste".
 */
import i18next from 'i18next'

import { ArchiveSide } from '../archive/parts'
import { ARCHIVE_SLOTS } from '../archive/slots'
import { ENTRY_SLOTS } from '../entries/slots'
import { LIST_SLOTS } from '../lists/slots'
import { AdjustWatchers, MoreDefaults, RowState, ShotOverlay, WatchBox, WatchersTab } from './parts'
import { foundPrice, stateLine } from './state'
import { sentenceText } from './sentence'

let done = false

function registerWatchers(): void {
  if (done) return
  done = true
  ENTRY_SLOTS.detailSide = (entry) => (
    <>
      <WatchBox entry={entry} />
      <ArchiveSide entry={entry} />
    </>
  )
  ENTRY_SLOTS.rowState = (entry, options) => <RowState entry={entry} warnOnly={options?.warnOnly} />
  ENTRY_SLOTS.changeLine = stateLine
  ENTRY_SLOTS.foundPrice = foundPrice
  ENTRY_SLOTS.adjustWatchers = (props) => <AdjustWatchers {...props} />
  ARCHIVE_SLOTS.shotOverlay = (entry, version) => <ShotOverlay entry={entry} version={version} />
  ARCHIVE_SLOTS.sentence = (sentence, t) => sentenceText(sentence, t, i18next.language)
  LIST_SLOTS.editTabs.watchers = (list) => <WatchersTab list={list} />
  LIST_SLOTS.moreDefaults = (props) => <MoreDefaults {...props} />
}

registerWatchers()
