/**
 * Docks "seeing what changed" (MARK-7) onto the frame, once, before the first render (imported in `main.tsx`):
 * "Letzte Änderungen" and the history as pages, the place at the top of the sidebar, the time zone, "Vergleichen" and
 * "Ganzen Verlauf zeigen" in the box "Fassungen", the short diff and "Verlauf ansehen" on a phone.
 */
import { ARCHIVE_SLOTS } from '../archive/slots'
import { ENTRY_SLOTS } from '../entries/slots'
import { FEATURE_ROUTES, SHELL_PARTS, SIDEBAR_PLACES } from '../extensions'
import { HistoryPage } from './HistoryPage'
import { CompareLink, HistoryLink, PhoneHistory, RecentPlace, ShortDiff, ZoneReporter } from './parts'
import { RecentPage } from './RecentPage'

let done = false

function registerChanges(): void {
  if (done) return
  done = true
  FEATURE_ROUTES.push({ path: 'changes', element: <RecentPage /> }, { path: 'entries/:entryId/history', element: <HistoryPage /> })
  // AC-8: at the very top, above "Alle Einträge".
  SIDEBAR_PLACES.unshift({ key: 'changes', render: () => <RecentPlace /> })
  SHELL_PARTS.push({ key: 'zone', render: () => <ZoneReporter /> })
  const action = ARCHIVE_SLOTS.versionAction
  ARCHIVE_SLOTS.versionAction = (entry, version, versions) => (
    <>
      {action?.(entry, version, versions)}
      <CompareLink entry={entry} version={version} versions={versions} />
    </>
  )
  ARCHIVE_SLOTS.historyLink = (entry, total) => <HistoryLink entry={entry} total={total} />
  ENTRY_SLOTS.shortDiff = (entry) => <ShortDiff entry={entry} />
  const main = ENTRY_SLOTS.detailMain
  ENTRY_SLOTS.detailMain = (entry) => (
    <>
      <PhoneHistory entry={entry} />
      {main?.(entry)}
    </>
  )
}

registerChanges()
