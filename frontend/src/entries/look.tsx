/**
 * The symbol and the colour of an entry (MARK-35), as a list has them since finding T9: the same palette
 * (`lists/palette.ts`), the same catalogue and the kit's `SymbolColorDialog`, here with "Ohne Symbol" (`noSymbol`).
 *
 * - `EntryMark`: the mark before an entry's title wherever it shows (rows, tiles, the entry's page, the search, the
 *   home page, the guest pages; later the views of MARK-33). A symbol in its colour, readable on both looks like
 *   `ListMark`; a colour without a symbol as a round dot; a symbol without a colour in the colour of the text; nothing
 *   at all takes no room (AC-3, AC-4, AC-5). A symbol the catalogue no longer holds counts as none (EC-6).
 * - `EntryLookDialog`: the kit's dialog with the palette, "Keine Farbe", the own colours this browser used last for the
 *   account (shared with the lists) and "Ohne Symbol"; nothing is stored before "Speichern".
 * - `EntryLookPart`: "Symbol und Farbe …" in the menu "…" of a row, a tile and an entry's page (`openEntryLook` in
 *   `lookState.ts`) opens the dialog in the shell, which stores only what changed through `PATCH /api/entries/{id}`.
 */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { colorChoices, colorOf, recentColorsKey } from '../lists/palette'
import { useAccountId } from '../state/auth'
import { SymbolColorDialog, SymbolMark, type SymbolColor } from '../vendor/nexui'
import { entriesApi, type EntryChange } from './api'
import { entriesChanged } from './bus'
import { ENTRY_LOOK_OPEN, NO_SYMBOL_LOOK, lookOf, type EntryLook, type LookTarget } from './lookState'

/** The mark before an entry's title; nothing without a colour and a symbol. */
export function EntryMark({ entry, size = 16, className = '' }: { entry: EntryLook; size?: number; className?: string }) {
  const { color, symbol } = lookOf(entry)
  const paint = color ? colorOf(color) : null
  if (symbol) {
    return (
      <span className={'inline-flex shrink-0 items-center ' + className} data-testid="entry-look-mark" data-symbol={symbol} data-color={color}>
        <SymbolMark name={symbol} color={paint} size={size} />
      </span>
    )
  }
  if (!paint) return null
  const dot = Math.max(6, Math.round(size * 0.55))
  return (
    <span className={'inline-flex shrink-0 items-center justify-center ' + className} style={{ width: size, height: size }} data-testid="entry-look-mark" data-symbol="" data-color={color}>
      <span aria-hidden className="rounded-full" style={{ width: dot, height: dot, background: paint }} data-testid="entry-look-dot" />
    </span>
  )
}

/** The kit's dialog for one entry or several (`name` says which). */
export function EntryLookDialog({
  value,
  name,
  busy,
  problem,
  onSave,
  onClose,
  testId = 'entry-look',
}: {
  value: SymbolColor
  name: string
  busy: boolean
  problem: string
  onSave: (value: SymbolColor) => void
  onClose: () => void
  testId?: string
}) {
  const { t } = useTranslation()
  const account = useAccountId()
  return (
    <SymbolColorDialog
      value={value}
      colors={colorChoices(t)}
      none
      noSymbol
      recentKey={recentColorsKey(account)}
      title={t('entries.look.title')}
      name={name}
      fallback={NO_SYMBOL_LOOK}
      busy={busy}
      error={problem || undefined}
      onSave={onSave}
      onClose={onClose}
      testId={testId}
    />
  )
}

/** The dialog in the shell: stores only what changed, then every view loads again; a refusal stays in the dialog. */
export function EntryLookPart() {
  const { t } = useTranslation()
  const [target, setTarget] = useState<LookTarget | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    const open = (event: Event) => {
      setProblem('')
      setBusy(false)
      setTarget((event as CustomEvent<LookTarget>).detail)
    }
    window.addEventListener(ENTRY_LOOK_OPEN, open)
    return () => window.removeEventListener(ENTRY_LOOK_OPEN, open)
  }, [])
  if (!target) return null
  const start = lookOf(target)
  const save = async (chosen: SymbolColor) => {
    const change: EntryChange = {}
    if (chosen.color !== start.color) change.color = chosen.color
    if (chosen.symbol !== start.symbol) change.symbol = chosen.symbol
    if (Object.keys(change).length === 0) return setTarget(null)
    setBusy(true)
    setProblem('')
    try {
      await entriesApi.change(target.id, change)
      setTarget(null)
      entriesChanged()
    } catch (failure) {
      setProblem(failure instanceof ApiError ? errorText(failure.code, failure.values) : t('errors.network'))
    } finally {
      setBusy(false)
    }
  }
  return <EntryLookDialog key={target.id} value={start} name={target.title} busy={busy} problem={problem} onSave={(chosen) => void save(chosen)} onClose={() => setTarget(null)} />
}
