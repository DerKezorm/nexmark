/**
 * The pieces the dialogs of the lists share (MARK-2): the mark of a list (its symbol in its colour, as nexnotes'
 * `FolderMark`), its colour and symbol as the kit's fields (as nexnotes' `LookFields`, finding T9), and the watchers'
 * defaults, once as one choice (the dialog "Neue Liste") and once as rows (the tab "Wächter").
 */
import { Plus, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useAccountId } from '../state/auth'
import { ColorField, Segment, SymbolMark, SymbolPicker } from '../vendor/nexui'
import type { Every, ListRow, WatchKind, WatchSpec } from './api'
import { EVERY } from './looks'
import { colorChoices, colorOf, fallbackOf, recentColorsKey } from './palette'

const KINDS: readonly WatchKind[] = ['any', 'price', 'word_appears', 'word_gone']
const MOST_WATCHERS = 10

/** The symbol of a list in its colour, drawn by the kit like nexnotes' `FolderMark`: without a colour in the dimmed
 *  text colour, a symbol the catalogue does not hold as the bookmark (the inbox: its own). */
export function ListMark({ list, size = 16 }: { list: Pick<ListRow, 'symbol' | 'color' | 'inbox'>; size?: number }) {
  return <SymbolMark name={list.symbol} color={colorOf(list.color, list.inbox)} size={size} fallback={fallbackOf(list)} />
}

export type Look = { symbol: string; color: string }

/** The colour and the symbol of a list in "Neue Liste" and "Allgemein": the kit's fields with the twelve colours of
 *  the palette, "Keine Farbe" and the own colours this browser used last for the account (as nexnotes' `LookFields`). */
export function LookFields({ look, onChange }: { look: Look; onChange: (change: Partial<Look>) => void }) {
  const { t } = useTranslation()
  const account = useAccountId()
  return (
    // Spaced like the kit's dialog (its fieldsets carry no margin of their own).
    <div className="flex flex-col gap-4">
      <ColorField value={look.color} onChange={(color) => onChange({ color })} colors={colorChoices(t)} none recentKey={recentColorsKey(account)} />
      <SymbolPicker value={look.symbol} onChange={(symbol) => onChange({ symbol })} color={look.color ? colorOf(look.color) : undefined} />
    </div>
  )
}

function everyOf(allowed: readonly Every[], wanted: Every): Every {
  return allowed.includes(wanted) ? wanted : (allowed.find((each) => EVERY.indexOf(each) >= EVERY.indexOf(wanted)) ?? allowed[allowed.length - 1] ?? '6h')
}

function wordsText(spec: WatchSpec | null): string {
  return (spec?.words ?? []).join(', ')
}

function wordsOf(text: string): string[] {
  return text.split(',').map((word) => word.trim()).filter(Boolean)
}

function EverySelect({ value, allowed, onChange, disabled = false, testId, label }: { value: Every; allowed: readonly Every[]; onChange: (value: Every) => void; disabled?: boolean; testId: string; label: string }) {
  const { t } = useTranslation()
  return (
    <label className="block text-sm">
      <span className="font-medium text-mist-100">{label}</span>
      <select className="nn-field mt-1 w-full" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value as Every)} data-testid={testId}>
        {allowed.map((each) => (
          <option key={each} value={each}>
            {t(`watch.every.${each}`)}
          </option>
        ))}
      </select>
    </label>
  )
}

/** The words as typed ("ausverkauft, sold out"); the watcher gets them without blanks and empty pieces. */
function WordsField({ words, onChange, testId }: { words: string[]; onChange: (words: string[]) => void; testId: string }) {
  const { t } = useTranslation()
  const [text, setText] = useState(() => words.join(', '))
  return (
    <label className="block text-sm">
      <span className="font-medium text-mist-100">{t('watch.words')}</span>
      <input
        className="nn-field mt-1 w-full"
        value={text}
        maxLength={1000}
        onChange={(event) => {
          setText(event.target.value)
          onChange(wordsOf(event.target.value))
        }}
        data-testid={testId}
      />
      <span className="mt-1 block text-[13px] text-mist-500">{t('watch.wordsHint')}</span>
    </label>
  )
}

/** "Preis melden, wenn er": changes, falls (the default) or falls under a target (MARK-5 AC-4, AC-7). */
function PriceWhenFields({ spec, onChange }: { spec: WatchSpec; onChange: (value: WatchSpec) => void }) {
  const { t } = useTranslation()
  const when = spec.price_when ?? 'falls'
  const [target, setTarget] = useState(spec.target !== undefined ? String(spec.target) : '')
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="block text-sm">
        <span className="font-medium text-mist-100">{t('watchers.priceWhen')}</span>
        <select
          className="nn-field mt-1 w-full"
          value={when}
          onChange={(event) => {
            const next = event.target.value as NonNullable<WatchSpec['price_when']>
            const { target: _old, ...rest } = spec
            onChange(next === 'below' ? { ...rest, price_when: next, ...(_old !== undefined ? { target: _old } : {}) } : { ...rest, price_when: next })
          }}
          data-testid="watch-price-when"
        >
          {(['changes', 'falls', 'below'] as const).map((each) => (
            <option key={each} value={each}>
              {t(`watchers.when.${each}`)}
            </option>
          ))}
        </select>
      </label>
      {when === 'below' && (
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('watchers.target')}</span>
          <input
            className="nn-field mt-1 w-full"
            value={target}
            inputMode="decimal"
            maxLength={20}
            onChange={(event) => {
              setTarget(event.target.value)
              const found = Number(event.target.value.trim().replace(/\./g, '').replace(',', '.'))
              const { target: _old, ...rest } = spec
              onChange(event.target.value.trim() && Number.isFinite(found) ? { ...rest, target: found } : rest)
            }}
            data-testid="watch-target"
          />
        </label>
      )}
    </div>
  )
}

/** The dialog "Neue Liste": one watcher or none, and its beat (AC-1; none by default). */
export function WatchPick({ value, onChange, allowed }: { value: WatchSpec | null; onChange: (value: WatchSpec | null) => void; allowed: readonly Every[] }) {
  const { t } = useTranslation()
  const kind = value?.kind ?? 'none'
  const every = everyOf(allowed, value?.every ?? '6h')
  const choose = (next: string) => {
    if (next === 'none') onChange(null)
    else onChange({ kind: next as WatchKind, every, ...(next === 'word_appears' || next === 'word_gone' ? { words: value?.words ?? [] } : {}) })
  }
  return (
    <div className="space-y-3">
      <Segment
        label={t('watch.label')}
        value={kind}
        onChange={choose}
        options={(['none', ...KINDS] as const).map((each) => ({ value: each, label: t(`watch.kind.${each}`), testId: `watch-kind-${each}` }))}
        testId="watch-kind"
      />
      {value && (value.kind === 'word_appears' || value.kind === 'word_gone') && (
        <WordsField words={value.words ?? []} onChange={(words) => onChange({ ...value, words })} testId="watch-words" />
      )}
      {value && value.kind === 'price' && (
        <PriceWhenFields spec={value} onChange={onChange} />
      )}
      <EverySelect label={t('watch.check')} value={every} allowed={allowed} disabled={!value} onChange={(next) => value && onChange({ ...value, every: next })} testId="watch-every" />
    </div>
  )
}

/** The tab "Wächter": the defaults of a list as rows, each with its kind and beat, "×" and "+ Wächter hinzufügen". */
export function WatchRows({ value, onChange, allowed, readOnly }: { value: WatchSpec[]; onChange: (value: WatchSpec[]) => void; allowed: readonly Every[]; readOnly: boolean }) {
  const { t } = useTranslation()
  const put = (index: number, spec: WatchSpec) => onChange(value.map((each, at) => (at === index ? spec : each)))
  return (
    <div className="space-y-2" data-testid="watch-rows">
      <h3 className="m-0 text-sm font-semibold text-mist-100">{t('lists.edit.watchersCount', { count: value.length })}</h3>
      {value.map((spec, index) => (
        // Keyed by place and count: after a removal every row starts from its own words again.
        <div key={`${index}-${value.length}`} className="nn-card grid gap-2 p-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" data-testid="watch-row">
          <label className="block text-sm">
            <span className="font-medium text-mist-100">{t('watch.kindLabel')}</span>
            <select
              className="nn-field mt-1 w-full"
              value={spec.kind}
              disabled={readOnly}
              onChange={(event) => {
                const kind = event.target.value as WatchKind
                put(index, { kind, every: spec.every, ...(kind === 'word_appears' || kind === 'word_gone' ? { words: spec.words ?? [] } : {}) })
              }}
              data-testid="watch-row-kind"
            >
              {KINDS.map((each) => (
                <option key={each} value={each}>
                  {t(`watch.kind.${each}`)}
                </option>
              ))}
            </select>
          </label>
          <EverySelect label={t('watch.check')} value={everyOf(allowed, spec.every)} allowed={allowed} disabled={readOnly} onChange={(every) => put(index, { ...spec, every })} testId="watch-row-every" />
          {!readOnly && (
            <button type="button" className="nn-btn nn-btn-quiet h-9 w-9 px-0" aria-label={t('lists.edit.removeWatcher')} title={t('lists.edit.removeWatcher')} onClick={() => onChange(value.filter((_, at) => at !== index))} data-testid="watch-row-remove">
              <X className="h-4 w-4" aria-hidden />
            </button>
          )}
          {(spec.kind === 'word_appears' || spec.kind === 'word_gone') && (
            <div className="sm:col-span-3">
              {readOnly ? (
                <p className="m-0 text-sm text-mist-300">{wordsText(spec)}</p>
              ) : (
                <WordsField words={spec.words ?? []} onChange={(words) => put(index, { ...spec, words })} testId="watch-row-words" />
              )}
            </div>
          )}
        </div>
      ))}
      {!readOnly && value.length < MOST_WATCHERS && (
        <button type="button" className="nn-btn nn-btn-ghost" onClick={() => onChange([...value, { kind: 'any', every: everyOf(allowed, '6h') }])} data-testid="watch-add">
          <Plus className="h-4 w-4" aria-hidden />
          {t('lists.edit.addWatcher')}
        </button>
      )}
    </div>
  )
}
