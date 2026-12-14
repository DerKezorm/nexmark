/**
 * Docks the click target (MARK-34) onto nexmark, once, before the first render (imported in `main.tsx`): the card
 * "Klick auf einen Eintrag" under Mein Konto › Darstellung. Rows, tiles and the home page take `EntryLink` and
 * `TargetItems` themselves (`entries/parts.tsx`).
 */
import { addSettingsCard } from '../extensions'
import { ClickCard } from './ClickCard'

let done = false

function registerClick(): void {
  if (done) return
  done = true
  addSettingsCard('appearance', { key: 'click-target', render: () => <ClickCard /> })
}

registerClick()
