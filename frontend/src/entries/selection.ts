/**
 * The state and the server's way of the selection of several entries (MARK-19); the parts that draw it are in
 * `select.tsx`.
 */
import { useCallback, useMemo, useRef, useState } from 'react'

import { api } from '../api/client'

export const BULK_MOST = 1000

export type BulkAction = 'move' | 'tags' | 'trash' | 'restore' | 'archive' | 'look'
export type BulkAnswer = { action: BulkAction; done: number; ids: number[]; skipped: Partial<Record<string, number[]>> }
export type AllIds = { ids: number[]; more: boolean }

export const bulkApi = {
  run: (body: { action: BulkAction; ids: number[]; target?: number; tags?: string[]; mode?: 'add' | 'replace'; color?: string; symbol?: string; key?: string }) =>
    api<BulkAnswer>('/api/entries/bulk', { method: 'POST', body }),
}

export type Selection = {
  on: boolean
  ids: ReadonlySet<number>
  start: () => void
  stop: () => void
  has: (id: number) => boolean
  /** Picks or drops one; with `stretch` everything between the last one and this one in `order` is picked. */
  pick: (id: number, stretch: boolean, order: readonly number[]) => void
  setAll: (ids: number[]) => void
}

/** The selection of one view; a new `reset` (another list, another search) ends it. */
export function useSelection(reset: unknown): Selection {
  const [on, setOn] = useState(false)
  const [ids, setIds] = useState<ReadonlySet<number>>(new Set())
  const last = useRef<number | null>(null)
  const [seen, setSeen] = useState(reset)
  if (seen !== reset) {
    // Another view: the selection ends without a change (AC-9).
    setSeen(reset)
    setOn(false)
    setIds(new Set())
  }
  const stop = useCallback(() => {
    setOn(false)
    setIds(new Set())
    last.current = null
  }, [])
  const start = useCallback(() => {
    setOn(true)
    setIds(new Set())
    last.current = null
  }, [])
  const pick = useCallback((id: number, stretch: boolean, order: readonly number[]) => {
    setIds((before) => {
      const next = new Set(before)
      const from = last.current === null ? -1 : order.indexOf(last.current)
      const to = order.indexOf(id)
      if (stretch && from >= 0 && to >= 0) {
        for (const each of order.slice(Math.min(from, to), Math.max(from, to) + 1)) next.add(each)
      } else if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
    last.current = id
  }, [])
  const setAll = useCallback((found: number[]) => setIds(new Set(found)), [])
  return useMemo(() => ({ on, ids, start, stop, has: (id: number) => ids.has(id), pick, setAll }), [on, ids, start, stop, pick, setAll])
}

const REASONS = ['read_only', 'not_own', 'in_target', 'too_many_tags', 'gone', 'home_network', 'duplicate'] as const

/** "3 Einträge verschoben · 2 übersprungen: 1 nur Lesen, 1 liegt schon in der Ziel-Liste" (AC-8). */
export function answerText(answer: BulkAnswer, t: (key: string, values?: Record<string, unknown>) => string): string {
  const done = t(`entries.select.did.${answer.action}`, { count: answer.done })
  const found = REASONS.map((reason) => [reason, answer.skipped[reason]?.length ?? 0] as const).filter(([, count]) => count > 0)
  if (!found.length) return done
  const skipped = found.reduce((sum, [, count]) => sum + count, 0)
  const reasons = found.map(([reason, count]) => t(`entries.select.reason.${reason}`, { count })).join(', ')
  return `${done} · ${t('entries.select.skipped', { count: skipped, reasons })}`
}
