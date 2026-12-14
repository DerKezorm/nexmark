/**
 * Docks import and export (MARK-15, MARK-16) into Settings › Mein Konto › "Import und Export" in place of "Kommt bald".
 */
import { addSettingsCard } from '../extensions'
import { ExportPanel } from './ExportPanel'
import { ImportPanel } from './ImportPanel'
import { TRANSFER_TABS } from './tabs'
import { TransferCard } from './TransferCard'

let done = false

function registerTransfer(): void {
  if (done) return
  done = true
  TRANSFER_TABS.push({ key: 'import', render: () => <ImportPanel /> }, { key: 'export', render: () => <ExportPanel /> })
  addSettingsCard('import-export', { key: 'transfer', render: () => <TransferCard /> })
}

registerTransfer()
