/**
 * One watcher as the dialog "Wächter" and the list's defaults edit it (drawing W-Waechter, MARK-5 AC-1, AC-3 to AC-6,
 * AC-8, EC-8): "Worauf soll nexmark achten?" with a short hint per kind, the price's choice with "Zielpreis", the
 * words, the area and the parts left out, the threshold and the beat with the list's default marked "(Vorgabe)".
 */
import { Plus, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { Every } from '../lists/api'
import { draftOf, everyOf, KINDS, problemsOf, type Draft, type PriceWhen } from './drafts'

const WHEN: readonly PriceWhen[] = ['changes', 'falls', 'below']
function Hint({ children, bad = false, testId }: { children: string; bad?: boolean; testId?: string }) {
  return (
    <span className={'mt-1 block text-[13px] ' + (bad ? 'text-bad-500' : 'text-mist-500')} role={bad ? 'alert' : undefined} data-testid={testId}>
      {children}
    </span>
  )
}

export function SpecEditor({
  draft,
  onChange,
  allowed,
  defaultEvery,
  fileOnly = false,
  withDead = true,
  withPage = false,
  showProblems = false,
  readOnly = false,
  onPick,
  priceNote,
  areaLater = false,
  index,
}: {
  draft: Draft
  onChange: (draft: Draft) => void
  allowed: readonly Every[]
  defaultEvery?: Every
  fileOnly?: boolean
  withDead?: boolean
  /** Area, exclusions and threshold: only at an entry, where there is a page. */
  withPage?: boolean
  showProblems?: boolean
  readOnly?: boolean
  onPick?: (mode: 'area' | 'exclude') => void
  priceNote?: string
  /** Before the link is saved ("Wächter für diesen Link"): the area row says where it is chosen. */
  areaLater?: boolean
  index: number
}) {
  const { t } = useTranslation()
  const problems = showProblems ? problemsOf(draft) : {}
  const kinds = KINDS.filter((kind) => (withDead || kind !== 'dead') && (!fileOnly || kind === 'any' || kind === 'dead'))
  const put = (change: Partial<Draft>) => onChange({ ...draft, ...change })
  const name = `watch-kind-${draft.key}`
  return (
    <div className="space-y-3" data-testid="spec-editor">
      <fieldset className="m-0 border-0 p-0">
        <legend className="mb-1.5 text-sm font-medium text-mist-100">{t('watchers.dialog.what')}</legend>
        <div className="grid gap-1.5">
          {kinds.map((kind) => (
            <label
              key={kind}
              className={'flex cursor-pointer items-start gap-2.5 rounded-[10px] border px-3 py-2 ' + (draft.kind === kind ? 'border-accent-500 bg-accent-wash' : 'border-ink-700')}
            >
              <input
                type="radio"
                name={name}
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent-500)]"
                checked={draft.kind === kind}
                disabled={readOnly}
                onChange={() => put({ kind })}
                data-testid={`spec-kind-${kind}-${index}`}
              />
              <span className="flex min-w-0 flex-col">
                <span className="text-sm font-medium text-mist-100">{t(`watchers.kind.${kind}`)}</span>
                <span className="text-[13px] text-mist-500">{t(`watchers.hint.${kind}`)}</span>
              </span>
            </label>
          ))}
        </div>
        {fileOnly && <Hint testId="spec-file-only">{t('watchers.fileOnly')}</Hint>}
      </fieldset>
      {draft.kind === 'price' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">
            <span className="font-medium text-mist-100">{t('watchers.priceWhen')}</span>
            <select className="nn-field mt-1 w-full" value={draft.price_when} disabled={readOnly} onChange={(event) => put({ price_when: event.target.value as PriceWhen })} data-testid={`spec-when-${index}`}>
              {WHEN.map((each) => (
                <option key={each} value={each}>
                  {t(`watchers.when.${each}`)}
                </option>
              ))}
            </select>
          </label>
          {draft.price_when === 'below' && (
            <label className="block text-sm">
              <span className="font-medium text-mist-100">{t('watchers.target')}</span>
              <input
                className={'nn-field mt-1 w-full' + (problems.target ? ' border-bad-500' : '')}
                value={draft.target}
                inputMode="decimal"
                maxLength={20}
                disabled={readOnly}
                aria-invalid={problems.target ?? false}
                onChange={(event) => put({ target: event.target.value })}
                data-testid={`spec-target-${index}`}
              />
              {problems.target && <Hint bad testId={`spec-target-problem-${index}`}>{t('watchers.targetBad')}</Hint>}
            </label>
          )}
          {priceNote && <p className="m-0 text-[13px] text-mist-400 sm:col-span-2" data-testid={`spec-price-note-${index}`}>{priceNote}</p>}
        </div>
      )}
      {(draft.kind === 'word_appears' || draft.kind === 'word_gone') && (
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('watch.words')}</span>
          <input
            className={'nn-field mt-1 w-full' + (problems.words ? ' border-bad-500' : '')}
            value={draft.words}
            maxLength={1000}
            disabled={readOnly}
            aria-invalid={problems.words ?? false}
            onChange={(event) => put({ words: event.target.value })}
            data-testid={`spec-words-${index}`}
          />
          {problems.words ? <Hint bad testId={`spec-words-problem-${index}`}>{t('watchers.wordsEmpty')}</Hint> : <Hint>{t('watchers.wordsHint')}</Hint>}
        </label>
      )}
      {draft.kind !== 'dead' && !withPage && areaLater && (
        <div className="space-y-1 rounded-[10px] border border-ink-700 px-3 py-2.5" data-testid={`spec-area-later-${index}`}>
          <span className="block text-sm text-mist-100">
            <span className="font-medium">{t('watchers.area.label')}: </span>
            {t('watchers.area.whole')}
          </span>
          <Hint>{t('watchers.area.later')}</Hint>
        </div>
      )}
      {draft.kind !== 'dead' && withPage && (
        <div className="space-y-2 rounded-[10px] border border-ink-700 px-3 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 text-sm text-mist-100" data-testid={`spec-area-${index}`}>
              <span className="font-medium">{t('watchers.area.label')}: </span>
              {draft.area ? `„${draft.area.name}“` : t('watchers.area.whole')}
            </span>
            {!readOnly && (
              <span className="flex flex-wrap gap-1.5">
                <button type="button" className="nn-btn nn-btn-quiet" onClick={() => onPick?.('area')} data-testid={`spec-pick-area-${index}`}>
                  {draft.area ? t('watchers.area.change') : t('watchers.area.choose')}
                </button>
                {draft.area && (
                  <button type="button" className="nn-btn nn-btn-ghost" onClick={() => put({ area: undefined })} data-testid={`spec-whole-${index}`}>
                    {t('watchers.area.whole')}
                  </button>
                )}
              </span>
            )}
          </div>
          {draft.kind === 'any' && (
            <div className="space-y-1.5">
              <span className="block text-sm font-medium text-mist-100">{t('watchers.exclusions.label')}</span>
              {draft.exclusions.map((part, at) => (
                <span key={`${part.selector}-${at}`} className="flex items-center justify-between gap-2 text-[13px] text-mist-300" data-testid={`spec-exclusion-${index}`}>
                  <span className="min-w-0 truncate">{part.name || t('watchers.exclusions.unnamed')}</span>
                  {!readOnly && (
                    <button type="button" className="nn-btn nn-btn-ghost h-7 w-7 px-0" aria-label={t('watchers.exclusions.remove')} title={t('watchers.exclusions.remove')} onClick={() => put({ exclusions: draft.exclusions.filter((_, each) => each !== at) })}>
                      <X className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  )}
                </span>
              ))}
              {!readOnly && (
                <button type="button" className="nn-btn nn-btn-ghost" onClick={() => onPick?.('exclude')} data-testid={`spec-pick-exclusion-${index}`}>
                  <Plus className="h-4 w-4" aria-hidden />
                  {t('watchers.exclusions.add')}
                </button>
              )}
            </div>
          )}
          {draft.kind === 'any' && (
            <label className="block text-sm">
              <span className="font-medium text-mist-100">{t('watchers.threshold.label')}</span>
              <span className="mt-1 flex items-center gap-2">
                <input
                  className={'nn-field w-20' + (problems.threshold ? ' border-bad-500' : '')}
                  value={draft.threshold}
                  inputMode="numeric"
                  maxLength={2}
                  disabled={readOnly}
                  aria-invalid={problems.threshold ?? false}
                  onChange={(event) => put({ threshold: event.target.value })}
                  data-testid={`spec-threshold-${index}`}
                />
                <span className="text-[13px] text-mist-400">{t('watchers.threshold.suffix')}</span>
              </span>
              {problems.threshold ? <Hint bad>{t('watchers.threshold.bad')}</Hint> : <Hint>{t('watchers.threshold.hint')}</Hint>}
            </label>
          )}
        </div>
      )}
      {draft.kind !== 'dead' && (
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('watch.check')}</span>
          <select className="nn-field mt-1 w-full" value={everyOf(allowed, draft.every)} disabled={readOnly} onChange={(event) => put({ every: event.target.value as Every })} data-testid={`spec-every-${index}`}>
            {allowed.map((each) => (
              <option key={each} value={each}>
                {each === defaultEvery ? t('watchers.defaultMark', { every: t(`watch.every.${each}`) }) : t(`watch.every.${each}`)}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  )
}

/** Several watchers, each in its card with "Wächter entfernen", and "Wächter hinzufügen" (AC-7, AC-11). */
export function SpecCards({
  drafts,
  onChange,
  allowed,
  defaultEvery,
  showProblems,
  readOnly = false,
  render,
}: {
  drafts: Draft[]
  onChange: (drafts: Draft[]) => void
  allowed: readonly Every[]
  defaultEvery?: (draft: Draft, index: number) => Every | undefined
  showProblems: boolean
  readOnly?: boolean
  render?: (draft: Draft, index: number, put: (draft: Draft) => void) => React.ReactNode
}) {
  const { t } = useTranslation()
  const put = (index: number, draft: Draft) => onChange(drafts.map((each, at) => (at === index ? draft : each)))
  return (
    <div className="space-y-3" data-testid="spec-cards">
      {drafts.map((draft, index) => (
        <div key={draft.key} className="nn-card space-y-3 p-3" data-testid="spec-card">
          <div className="flex items-center justify-between gap-2">
            <h3 className="m-0 text-sm font-semibold text-mist-100">{t('watchers.dialog.numbered', { n: index + 1 })}</h3>
            {!readOnly && (
              <button type="button" className="nn-btn nn-btn-ghost text-bad-500" onClick={() => onChange(drafts.filter((_, at) => at !== index))} data-testid={`spec-remove-${index}`}>
                {t('watchers.dialog.remove')}
              </button>
            )}
          </div>
          {render ? (
            render(draft, index, (next) => put(index, next))
          ) : (
            <SpecEditor draft={draft} onChange={(next) => put(index, next)} allowed={allowed} defaultEvery={defaultEvery?.(draft, index)} withDead={false} showProblems={showProblems} readOnly={readOnly} index={index} />
          )}
        </div>
      ))}
      {!readOnly && drafts.length < 10 && (
        <button type="button" className="nn-btn nn-btn-ghost" onClick={() => onChange([...drafts, { ...draftOf({ kind: 'any', every: everyOf(allowed, '6h') }) }])} data-testid="spec-add">
          <Plus className="h-4 w-4" aria-hidden />
          {t('watchers.dialog.add')}
        </button>
      )}
    </div>
  )
}
