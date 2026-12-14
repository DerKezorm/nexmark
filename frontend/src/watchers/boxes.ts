/** The blocks of a screenshot and what a watcher's dialog sends (MARK-5 AC-8, EC-11). */
import type { Box, FullSpec } from './api'

const FIELDS: readonly (keyof FullSpec)[] = ['kind', 'every', 'price_when', 'target', 'words', 'area', 'exclusions', 'threshold']

/** The fields that differ, a field gone as null (EC-11: only these are sent). */
export function changedFields(before: FullSpec, after: FullSpec): Partial<Record<keyof FullSpec, unknown>> {
  const out: Partial<Record<keyof FullSpec, unknown>> = {}
  for (const field of FIELDS) {
    const was = before[field]
    const now = after[field]
    if (JSON.stringify(was ?? null) !== JSON.stringify(now ?? null)) out[field] = now ?? null
  }
  return out
}

export function smallestAt(boxes: Box[], x: number, y: number): Box | null {
  let best: Box | null = null
  for (const box of boxes) {
    const [left, top, width, height] = box
    if (x < left || y < top || x > left + width || y > top + height) continue
    if (!best || width * height < best[2] * best[3]) best = box
  }
  return best
}

const CURRENCY = /€|\$|£|\bEUR\b|\bUSD\b|\bGBP\b|\bCHF\b|\bFr\./i
/** A piece of a price: only digits and the marks between them ("749,", "1.299", "-"). */
const PIECE = /^[\d\s.,'’–-]*\d[\d\s.,'’–-]*$/

/**
 * For a price: a click that hit only a piece of a price written in pieces ("749," without "-" and "€") takes the
 * smallest block around it that holds the whole price with its currency, if one is short enough to be the price's
 * own (MARK-5 EC-12). Otherwise the block stays as it was.
 */
export function priceBlock(boxes: Box[], box: Box): Box {
  if (!PIECE.test(box[5].trim())) return box
  const [left, top, width, height] = box
  let best: Box | null = null
  for (const each of boxes) {
    if (each === box || each[2] * each[3] <= width * height) continue
    if (each[0] > left || each[1] > top || each[0] + each[2] < left + width || each[1] + each[3] < top + height) continue
    if (each[5].length > 120 || !CURRENCY.test(each[5])) continue
    if (!best || each[2] * each[3] < best[2] * best[3]) best = each
  }
  return best ?? box
}

/** Where a block lies in the screenshot, in per cent of its width and height. */
export function boxStyle(box: Box, size: [number, number]) {
  return {
    left: `${(box[0] / size[0]) * 100}%`,
    top: `${(box[1] / size[1]) * 100}%`,
    width: `${(box[2] / size[0]) * 100}%`,
    height: `${(box[3] / size[1]) * 100}%`,
  }
}
