/**
 * The text comparison of two versions (drawing A-Verlauf, MARK-7 AC-4, EC-2, EC-3, EC-9, EC-12): removed lines red,
 * struck and with "−", new lines green, underlined and with "+"; lines that stayed folded as "… N gleiche Zeilen
 * zeigen"; above 200 lines "Alles zeigen (N Zeilen)". The text is React text, never HTML (EC-9).
 */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { formatDay } from '../vendor/nexui'
import type { Comparison, DiffRow } from './api'

/** Lines shown before "Alles zeigen" (EC-2). */
export const SHOWN_LINES = 200

function Line({ kind, text }: { kind: 'same' | 'del' | 'add'; text: string }) {
  const look = kind === 'del' ? 'bg-bad-500/10 text-bad-500 line-through decoration-bad-500/60' : kind === 'add' ? 'bg-ok-500/10 text-ok-500 underline decoration-ok-500/50' : 'text-mist-400'
  const sign = kind === 'del' ? '−' : kind === 'add' ? '+' : ' '
  return (
    <div className={'flex gap-2 px-2 py-0.5 ' + look} data-testid={`diff-${kind}`}>
      <span className="w-3 shrink-0 select-none text-center no-underline" aria-hidden>
        {sign}
      </span>
      <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">{text}</span>
    </div>
  )
}

function Skip({ lines }: { lines: string[] }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  if (open) return <>{lines.map((line, index) => <Line key={index} kind="same" text={line} />)}</>
  return (
    <button type="button" className="block w-full px-2 py-1 text-left text-xs text-accent-400 hover:underline" onClick={() => setOpen(true)} data-testid="diff-skip">
      {t('changes.compare.sameLines', { count: lines.length })}
    </button>
  )
}

function Rows({ rows }: { rows: DiffRow[] }) {
  return (
    <>
      {rows.map((row, index) => (row.t === 'skip' ? <Skip key={index} lines={row.lines} /> : <Line key={index} kind={row.t} text={row.x} />))}
    </>
  )
}

export function TextCompare({ comparison }: { comparison: Comparison }) {
  const { t, i18n } = useTranslation()
  const [all, setAll] = useState(false)
  if (comparison.file)
    return (
      <p className="m-0 text-sm text-mist-300" data-testid="compare-file">
        {comparison.same ? t('changes.compare.fileSame') : t('watchers.sentence.file_changed')}
      </p>
    )
  if (comparison.dropped)
    return (
      <p className="m-0 text-sm text-mist-500" data-testid="compare-dropped">
        {t('changes.compare.dropped')}
      </p>
    )
  if (comparison.split) {
    const split = comparison.split
    return (
      <div className="flex flex-col gap-2" data-testid="compare-split">
        <p className="m-0 rounded-[8px] bg-warn-500/10 px-3 py-2 text-[13px] text-warn-500" data-testid="compare-split-hint">
          {t('changes.compare.split', { day: split.set_at ? formatDay(split.set_at, i18n.language) : '', from: split.from || t('changes.compare.wholePage'), area: split.area })}
        </p>
        <div className="flex flex-col gap-3 md:flex-row">
          {(['before', 'after'] as const).map((side) => (
            <div key={side} className="min-w-0 flex-1 overflow-hidden rounded-[8px] border border-ink-700 font-mono text-[12.5px]">
              <p className="m-0 border-b border-ink-700 px-2 py-1 font-sans text-xs text-mist-500">
                {side === 'before' ? t('changes.compare.splitBefore', { area: split.from || t('changes.compare.wholePage') }) : t('changes.compare.splitAfter', { area: split.area })}
              </p>
              {split[side].map((line, index) => (
                <Line key={index} kind="same" text={line} />
              ))}
            </div>
          ))}
        </div>
      </div>
    )
  }
  if (comparison.same)
    return (
      <p className="m-0 text-sm text-mist-500" data-testid="compare-same">
        {t('changes.compare.same')}
      </p>
    )
  // Rows count as their lines; a folded piece as one row (EC-2).
  const rows = all ? comparison.rows : comparison.rows.slice(0, SHOWN_LINES)
  return (
    <div className="flex flex-col gap-2">
      {comparison.area_fallback && (
        <p className="m-0 text-xs text-mist-500" data-testid="compare-fallback">
          {t('changes.compare.fallback')}
        </p>
      )}
      <div className="overflow-hidden rounded-[8px] border border-ink-700 font-mono text-[12.5px] leading-relaxed" data-testid="compare-lines">
        <Rows rows={rows} />
      </div>
      {!all && comparison.rows.length > SHOWN_LINES && (
        <button type="button" className="self-start text-[13px] text-accent-400 hover:underline" onClick={() => setAll(true)} data-testid="compare-all">
          {t('changes.compare.all', { count: comparison.lines })}
        </button>
      )}
    </div>
  )
}
