/**
 * A watcher as the forms hold it while it is being edited (MARK-5): kinds, the price as people type it, the checks of
 * EC-8 and the spec the server gets.
 */
import type { Every, WatchKind, WatchSpec } from '../lists/api'
import { EVERY } from '../lists/looks'
import type { FullSpec, Part } from './api'

export type Kind = WatchKind | 'dead'
export type PriceWhen = 'changes' | 'falls' | 'below'

export type Draft = {
  key: string
  id?: number
  kind: Kind
  every: Every
  price_when: PriceWhen
  target: string
  words: string
  area?: Part
  exclusions: Part[]
  threshold: string
}

export const KINDS: readonly Kind[] = ['any', 'price', 'word_appears', 'word_gone', 'dead']
let counter = 0

export function everyOf(allowed: readonly Every[], wanted: Every): Every {
  return allowed.includes(wanted) ? wanted : (allowed.find((each) => EVERY.indexOf(each) >= EVERY.indexOf(wanted)) ?? allowed[allowed.length - 1] ?? '6h')
}

export function draftOf(spec: FullSpec | null, id?: number): Draft {
  counter += 1
  return {
    key: `d${counter}`,
    id,
    kind: spec?.kind ?? 'dead',
    every: spec?.every ?? '6h',
    price_when: spec?.price_when ?? 'falls',
    target: spec?.target !== undefined ? String(spec.target).replace('.', ',') : '',
    words: (spec?.words ?? []).join(', '),
    area: spec?.area,
    exclusions: spec?.exclusions ?? [],
    threshold: spec?.threshold ? String(spec.threshold) : '',
  }
}

/** A price as people type it: "1090", "1.090", "1.090,50", "1090.50" (EC-8: anything else is no number). */
export function amountOf(text: string): number | null {
  let value = text.trim().replace(/\s/g, '').replace(/[€$£]/g, '')
  if (!value) return null
  if (value.includes(',')) value = value.replace(/\./g, '').replace(',', '.')
  else if (/^\d{1,3}(\.\d{3})+$/.test(value)) value = value.replace(/\./g, '')
  if (!/^\d+(\.\d+)?$/.test(value)) return null
  const found = Number(value)
  return Number.isFinite(found) ? found : null
}

export function wordsOf(text: string): string[] {
  return text.split(',').map((word) => word.trim()).filter(Boolean)
}

export type Problems = { target?: boolean; words?: boolean; threshold?: boolean }

export function problemsOf(draft: Draft): Problems {
  const out: Problems = {}
  if (draft.kind === 'price' && draft.price_when === 'below' && amountOf(draft.target) === null) out.target = true
  if ((draft.kind === 'word_appears' || draft.kind === 'word_gone') && wordsOf(draft.words).length === 0) out.words = true
  if (draft.kind === 'any' && draft.threshold.trim()) {
    const value = Number(draft.threshold.trim())
    if (!Number.isInteger(value) || value < 1 || value > 99) out.threshold = true
  }
  return out
}

export function ready(drafts: Draft[]): boolean {
  return drafts.every((draft) => Object.keys(problemsOf(draft)).length === 0)
}

/** The spec the server gets; null for "Nur Seite tot" (no watcher). */
export function specOf(draft: Draft): FullSpec | null {
  if (draft.kind === 'dead') return null
  const spec: FullSpec = { kind: draft.kind, every: draft.every }
  if (draft.kind === 'price') {
    spec.price_when = draft.price_when
    if (draft.price_when === 'below') spec.target = amountOf(draft.target) ?? undefined
  }
  if (draft.kind === 'word_appears' || draft.kind === 'word_gone') spec.words = wordsOf(draft.words)
  if (draft.area) spec.area = draft.area
  if (draft.exclusions.length) spec.exclusions = draft.exclusions
  if (draft.kind === 'any' && draft.threshold.trim()) spec.threshold = Number(draft.threshold.trim())
  return spec
}

/** A list's default as it is stored (no area: that belongs to one page). */
export function plainSpec(draft: Draft): WatchSpec | null {
  const spec = specOf({ ...draft, area: undefined, exclusions: [], threshold: '' })
  return spec
}

