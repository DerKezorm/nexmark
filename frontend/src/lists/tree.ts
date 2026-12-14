/**
 * The tree of the own lists (MARK-22): which list hangs below which, the rows the sidebar shows with the lists open
 * and closed, the branch of a list, and where over a row a dragged list lands. Open and closed are kept per browser
 * and account (`nexmark.tree.<account>`, AC-2, B395); the list open and those above it always stand open.
 */
import { useSyncExternalStore } from 'react'

import { onAccountChange } from '../state/account'
import type { ListRow } from './api'

/** At most five levels (the server's `DEPTH_MOST`, EC-2). */
export const DEPTH_MOST = 5

export type TreeRow = { list: ListRow; depth: number; hasChildren: boolean }

/** Each list's own lists below it, in the order of the listing; a list whose list above is not among the rows stands
 *  on top (`null`). The inbox never holds lists. */
export function childrenOf(rows: ListRow[]): Map<number | null, ListRow[]> {
  const ids = new Set(rows.filter((row) => !row.inbox).map((row) => row.id))
  const out = new Map<number | null, ListRow[]>()
  for (const row of rows) {
    const parent = !row.inbox && row.parent_id != null && ids.has(row.parent_id) ? row.parent_id : null
    out.set(parent, [...(out.get(parent) ?? []), row])
  }
  return out
}

/** The rows as the tree reads top to bottom; below a closed list nothing (`open` null: every list open). */
export function treeRows(rows: ListRow[], open: ReadonlySet<number> | null): TreeRow[] {
  const children = childrenOf(rows)
  const out: TreeRow[] = []
  const seen = new Set<number>()
  const walk = (parent: number | null, depth: number) => {
    for (const list of children.get(parent) ?? []) {
      if (seen.has(list.id)) continue
      seen.add(list.id)
      const below = children.get(list.id) ?? []
      out.push({ list, depth, hasChildren: below.length > 0 })
      if (open === null || open.has(list.id)) walk(list.id, depth + 1)
    }
  }
  walk(null, 0)
  return out
}

/** The list and every list below it. */
export function branchOf(rows: ListRow[], id: number): Set<number> {
  const children = childrenOf(rows)
  const out = new Set<number>()
  const walk = (at: number) => {
    if (out.has(at)) return
    out.add(at)
    for (const child of children.get(at) ?? []) walk(child.id)
  }
  walk(id)
  return out
}

/** The ids of the lists above, the top one first. */
export function aboveOf(rows: ListRow[], id: number): number[] {
  const byId = new Map(rows.map((row) => [row.id, row]))
  const out: number[] = []
  let at = byId.get(id)?.parent_id ?? null
  while (at != null && byId.has(at) && !out.includes(at)) {
    out.unshift(at)
    at = byId.get(at)?.parent_id ?? null
  }
  return out
}

/** The level of a list, 1 on top. */
export function levelOf(rows: ListRow[], id: number): number {
  return aboveOf(rows, id).length + 1
}

/** How many levels the branch of a list spans, 1 without lists below. */
export function heightOf(rows: ListRow[], id: number): number {
  const children = childrenOf(rows)
  const walk = (at: number, seen: Set<number>): number => {
    if (seen.has(at)) return 0
    seen.add(at)
    return 1 + Math.max(0, ...(children.get(at) ?? []).map((child) => walk(child.id, seen)))
  }
  return walk(id, new Set())
}

/** Whether `moving` may hang below `parent` (null: on top): never into itself or its branch, never into the inbox,
 *  never deeper than five levels (EC-1 to EC-3). */
export function mayHang(rows: ListRow[], moving: number, parent: number | null): boolean {
  const list = rows.find((row) => row.id === moving)
  if (!list || list.inbox) return false
  if (parent === null) return true
  const target = rows.find((row) => row.id === parent)
  if (!target || target.inbox || branchOf(rows, moving).has(parent)) return false
  return levelOf(rows, parent) + heightOf(rows, moving) <= DEPTH_MOST
}

export type Zone = 'before' | 'into' | 'after'

/** Where over a row the pointer is (as in nexnotes): the upper and lower quarter lie between the lists, the rest is
 *  the list (B395). */
export function zoneAt(clientY: number, box: { top: number; height: number }): Zone {
  if (box.height <= 0) return 'into'
  const y = clientY - box.top
  if (y < box.height * 0.25) return 'before'
  if (y > box.height * 0.75) return 'after'
  return 'into'
}

/** Where a list dropped on `target` in `zone` goes: below which list, before which sibling (null: last); null when
 *  that is no place for it. */
export function placeOf(rows: ListRow[], moving: number, target: ListRow, zone: Zone): { parent: number | null; before: number | null } | null {
  if (target.id === moving) return null
  if (zone === 'into') return mayHang(rows, moving, target.id) ? { parent: target.id, before: null } : null
  if (target.inbox) return zone === 'after' ? placeOf(rows, moving, firstTop(rows) ?? target, 'before') : null
  const parent = target.parent_id != null && rows.some((row) => row.id === target.parent_id) ? target.parent_id : null
  if (!mayHang(rows, moving, parent)) return null
  const siblings = (childrenOf(rows).get(parent) ?? []).filter((row) => !row.inbox && row.id !== moving)
  const at = siblings.findIndex((row) => row.id === target.id)
  const next = zone === 'before' ? siblings[at] : siblings[at + 1]
  return { parent, before: next?.id ?? null }
}

function firstTop(rows: ListRow[]): ListRow | undefined {
  return (childrenOf(rows).get(null) ?? []).find((row) => !row.inbox)
}

/** One step up or down among the siblings (Alt and the arrow keys): where the list goes, or null at the end. */
export function stepOf(rows: ListRow[], moving: number, by: -1 | 1): { parent: number | null; before: number | null } | null {
  const list = rows.find((row) => row.id === moving)
  if (!list || list.inbox) return null
  const parent = list.parent_id != null && rows.some((row) => row.id === list.parent_id) ? list.parent_id : null
  const siblings = (childrenOf(rows).get(parent) ?? []).filter((row) => !row.inbox)
  const at = siblings.findIndex((row) => row.id === moving)
  const to = at + by
  if (at < 0 || to < 0 || to >= siblings.length) return null
  const rest = siblings.filter((row) => row.id !== moving)
  return { parent, before: rest[to]?.id ?? null }
}

// ---- Open and closed, per browser and account (AC-2) ----------------------------------------------------------------

let account = 0
let open: ReadonlySet<number> = new Set()
const listeners = new Set<() => void>()

function keyOf(id: number): string {
  return `nexmark.tree.${id}`
}

function read(id: number): Set<number> {
  try {
    const raw = JSON.parse(localStorage.getItem(keyOf(id)) ?? '[]')
    return new Set(Array.isArray(raw) ? raw.filter((each): each is number => typeof each === 'number') : [])
  } catch {
    return new Set()
  }
}

function write(next: Set<number>): void {
  open = next
  try {
    localStorage.setItem(keyOf(account), JSON.stringify([...next]))
  } catch {
    // A browser that keeps nothing: open and closed hold until the page reloads.
  }
  for (const listener of [...listeners]) listener()
}

/** What this account left open, read the first time it is asked for. */
function openOf(accountId: number): ReadonlySet<number> {
  if (accountId !== account) {
    account = accountId
    open = read(accountId)
  }
  return open
}

/** The lists open in the sidebar for this account. */
export function useOpenLists(accountId: number): ReadonlySet<number> {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => openOf(accountId),
  )
}

export function setListOpen(id: number, value: boolean): void {
  if (open.has(id) === value) return
  const next = new Set(open)
  if (value) next.add(id)
  else next.delete(id)
  write(next)
}

/** Opens every list above these, so that they show (a new list below, one moved, the list open). */
export function revealLists(ids: number[]): void {
  const missing = ids.filter((id) => !open.has(id))
  if (missing.length) write(new Set([...open, ...missing]))
}

// Another account, or the same one signed in again: its own open and closed, read anew.
onAccountChange(() => {
  account = 0
  open = new Set()
})
