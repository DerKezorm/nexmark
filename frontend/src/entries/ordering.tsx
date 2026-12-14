/**
 * Dragging entries and the list's own order (MARK-28). An entry of an own list (or the selection, MARK-19) goes onto a
 * list in the sidebar like "Verschieben nach …" (AC-1, AC-2; the sidebar's part is `lists/entryDrag.ts`). With
 * "Eigene Reihenfolge" whoever may change the list puts entries elsewhere by dragging (AC-5), with Alt and the arrow
 * keys, Home and End (AC-6), and on a touch screen after a long press (AC-7). Escape, letting go elsewhere or the
 * window losing the focus leave everything as it was (EC-4); what the server refuses is said and undone (EC-5).
 */
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type DragEvent, type KeyboardEvent, type ReactNode, type TouchEvent } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { problemText } from '../lib/errors'
import { currentEntryDrag, dropOnList, endEntryDrag, ENTRY_DROP, setDropOver, startEntryDrag, takesEntries, type EntryDrag } from '../lists/entryDrag'
import { listName } from '../lists/looks'
import { allLists, refreshLists } from '../lists/store'
import { entriesApi, type Entry } from './api'
import { entriesChanged, newKey } from './bus'
import { answerText, bulkApi, type Selection } from './selection'

/** How long a finger rests on an entry before it lifts (AC-7). */
export const LONG_PRESS = 500
/** A finger moving further than this before then scrolls instead. */
const SLOP = 10
const TYPE = 'application/x-nexmark-entries'

type Half = 'before' | 'after'
type Mark = { id: number; half: Half }
type After = number | null | 'end'
/** "Rückgängig" of a drop on a list: the entries back home, each again right below the one it stood under. */
type Back = { homes: Map<number, number[]>; places: { list: number; id: number; after: number | null }[] }
type Notice = { text: string; back?: Back }

// The last word of a drag, kept outside the list: refreshing the lists after a move draws the list anew.
let notice: Notice | null = null
let noticeGone: ReturnType<typeof setTimeout> | null = null
const noticeListeners = new Set<() => void>()

function setNotice(next: Notice | null): void {
  notice = next
  if (noticeGone) clearTimeout(noticeGone)
  noticeGone = next ? setTimeout(() => setNotice(null), 10000) : null
  for (const listener of [...noticeListeners]) listener()
}

function useNotice(): Notice | null {
  return useSyncExternalStore(
    (listener) => {
      noticeListeners.add(listener)
      return () => noticeListeners.delete(listener)
    },
    () => notice,
  )
}

export type Ordering = {
  /** The account may reorder here: "Eigene Reihenfolge" and owner or "Bearbeiten". */
  reorder: boolean
  mark: Mark | null
  lifted: number | null
  draggable: (entry: Entry) => boolean
  item: (entry: Entry, tile: boolean) => {
    onDragStart: (event: DragEvent) => void
    onDragEnd: () => void
    onDragOver: (event: DragEvent) => void
    onDragLeave: () => void
    onDrop: (event: DragEvent) => void
    onKeyDown: (event: KeyboardEvent) => void
    onTouchStart: (event: TouchEvent) => void
  }
  parts: ReactNode
}

function halfOf(rect: DOMRect, x: number, y: number, tile: boolean): Half {
  return tile ? (x > rect.left + rect.width / 2 ? 'after' : 'before') : y > rect.top + rect.height / 2 ? 'after' : 'before'
}

export function useOrdering({
  listId,
  items,
  setItems,
  custom,
  total,
  hasMore,
  selection,
  reload,
}: {
  listId?: number
  items: Entry[]
  setItems: (items: Entry[]) => void
  custom: boolean
  total: number
  hasMore: boolean
  selection: Selection
  reload: () => void
}): Ordering {
  const { t } = useTranslation()
  const editable = listId !== undefined && items.length > 0 && items[0].level !== null && items[0].level !== 'read'
  const reorder = custom && editable
  const [mark, setMark] = useState<Mark | null>(null)
  const [hint, setHint] = useState(false)
  const [live, setLive] = useState('')
  const shownNotice = useNotice()
  const [lifted, setLifted] = useState<number | null>(null)
  const [ghost, setGhost] = useState<{ x: number; y: number; text: string } | null>(null)
  const focused = useRef<HTMLElement | null>(null)
  const order = useMemo(() => items.map((entry) => entry.id), [items])
  const byId = useMemo(() => new Map(items.map((entry) => [entry.id, entry])), [items])

  const failed = useCallback(
    (failure: unknown) => setNotice({ text: failure instanceof ApiError ? problemText(failure) : t('entries.select.offline') }),
    [t],
  )

  // The focused entry keeps the focus while it moves (AC-6): once, right after the move, never later.
  useEffect(() => {
    const element = focused.current
    if (!element) return
    focused.current = null
    if (element.isConnected && document.activeElement !== element) element.focus()
  }, [items])

  // Another list: the word of the last drag goes.
  useEffect(() => () => setNotice(null), [listId])

  /** The entries a drag of `entry` takes: the selection when it is part of it (AC-2), else the one. */
  const dragOf = useCallback(
    (entry: Entry): EntryDrag => {
      const chosen = selection.on && selection.has(entry.id)
      const ids = chosen ? [...order.filter((id) => selection.has(id)), ...[...selection.ids].filter((id) => !byId.has(id))] : [entry.id]
      const known = ids.map((id) => byId.get(id)).filter((each): each is Entry => !!each)
      const from = [...new Set(known.map((each) => each.list.id))]
      return { ids, from: from.length ? from : listId !== undefined ? [listId] : [], toLists: known.length > 0 && known.every((each) => each.level === 'owner') }
    },
    [selection, order, byId, listId],
  )

  /** Puts `ids` right below `after` here at once, then tells the server; refused, the list comes back (EC-5). */
  const place = useCallback(
    async (ids: number[], after: After, at?: number) => {
      if (listId === undefined) return
      const moving = ids.filter((id) => byId.has(id))
      const rest = items.filter((entry) => !ids.includes(entry.id))
      const index = after === null ? 0 : after === 'end' ? rest.length : rest.findIndex((entry) => entry.id === after) + 1
      // To the end while more are still to load: it goes below them, out of what is shown (AC-6).
      if (after === 'end' && hasMore) setItems(rest)
      else setItems([...rest.slice(0, index), ...moving.map((id) => byId.get(id) as Entry), ...rest.slice(index)])
      try {
        await entriesApi.place(listId, ids, after)
        if (at !== undefined) setLive(t('entries.order.position', { at: at + 1, total }))
        // The pages are counted from the top: below the loaded ones, the next page would skip one (AC-6).
        if (after === 'end' && hasMore) reload()
      } catch (failure) {
        failed(failure)
        reload()
      }
    },
    [listId, items, byId, setItems, t, total, failed, reload, hasMore],
  )

  const afterFor = useCallback(
    (moving: number[], target: number, half: Half): After => {
      if (half === 'after') return target
      const rest = order.filter((id) => !moving.includes(id))
      const at = rest.indexOf(target)
      return at > 0 ? rest[at - 1] : null
    },
    [order],
  )

  /** Into another list (AC-1, AC-2): as "Verschieben" of the bar, with "Rückgängig". */
  useEffect(() => {
    const onList = async (target: number, drag: EntryDrag) => {
      const list = allLists().find((each) => each.id === target)
      // Where each stood: the one above it in this list (its own list), for "Rückgängig".
      const above = new Map(order.map((id, at) => [id, at > 0 ? order[at - 1] : null] as const))
      try {
        const answer = await bulkApi.run({ action: 'move', ids: drag.ids, target, key: newKey() })
        const homes = new Map<number, number[]>()
        const places: Back['places'] = []
        for (const id of answer.ids) {
          const home = byId.get(id)?.list.id ?? listId
          if (home === undefined) continue
          homes.set(home, [...(homes.get(home) ?? []), id])
          if (above.has(id)) places.push({ list: home, id, after: above.get(id) ?? null })
        }
        places.sort((one, other) => order.indexOf(one.id) - order.indexOf(other.id))
        const text = answer.done === drag.ids.length && list ? t('entries.order.movedTo', { name: listName(list, t) }) : answerText(answer, t)
        setNotice({ text, back: answer.done ? { homes, places } : undefined })
        if (answer.done && selection.on) selection.stop()
      } catch (failure) {
        failed(failure)
      } finally {
        entriesChanged()
        void refreshLists()
      }
    }
    const mine = (target: number, drag: EntryDrag) => void onList(target, drag)
    ENTRY_DROP.onList = mine
    return () => {
      if (ENTRY_DROP.onList === mine) ENTRY_DROP.onList = undefined
    }
  }, [byId, listId, t, failed, selection, order])

  const undo = async (back: Back) => {
    setNotice(null)
    try {
      for (const [home, ids] of back.homes) await bulkApi.run({ action: 'move', ids, target: home, key: newKey() })
      // Top to bottom, so the one above is back already; a neighbour gone since leaves the entry on top.
      for (const spot of back.places) {
        try {
          await entriesApi.place(spot.list, [spot.id], spot.after)
        } catch {
          // stays where the move put it
        }
      }
    } catch (failure) {
      failed(failure)
    } finally {
      entriesChanged()
      void refreshLists()
    }
  }

  const draggable = useCallback((entry: Entry) => entry.level === 'owner' || (reorder && entry.level !== 'read'), [reorder])

  /** A drag that may reorder here: of entries of this list while "Eigene Reihenfolge" is on. */
  const reorders = (drag: EntryDrag | null) => !!drag && reorder && drag.from.every((id) => id === listId)

  const finish = () => {
    endEntryDrag()
    setMark(null)
    setHint(false)
    setLifted(null)
    setGhost(null)
  }

  // --- The finger (AC-7) -----------------------------------------------------------------------------------------
  /** What lies under the finger: a list that takes the entries, or the place among the entries; the mark back. */
  const touchAt = (x: number, y: number, tile: boolean): Mark | null => {
    const drag = currentEntryDrag()
    const under = document.elementFromPoint(x, y) as HTMLElement | null
    const listRow = under?.closest<HTMLElement>('[data-list]')
    if (listRow) {
      const list = allLists().find((each) => each.id === Number(listRow.dataset.list))
      setDropOver(list && takesEntries(list, drag) ? list.id : null)
      setMark(null)
      return null
    }
    setDropOver(null)
    const row = under?.closest<HTMLElement>('[data-order-id]')
    const id = row ? Number(row.dataset.orderId) : NaN
    const found = !row || !reorders(drag) || drag?.ids.includes(id) ? null : { id, half: halfOf(row.getBoundingClientRect(), x, y, tile) }
    setMark(found)
    return found
  }

  const touchStart = (entry: Entry, tile: boolean) => (event: TouchEvent) => {
    if (!reorder || !draggable(entry) || event.touches.length !== 1) return
    const start = { x: event.touches[0].clientX, y: event.touches[0].clientY }
    let up = false
    let last = start
    let markNow: Mark | null = null
    const lift = () => {
      up = true
      const drag = dragOf(entry)
      startEntryDrag(drag)
      setLifted(entry.id)
      setGhost({ ...start, text: drag.ids.length > 1 ? t('entries.order.count', { count: drag.ids.length }) : entry.title })
      navigator.vibrate?.(20)
    }
    const timer = setTimeout(lift, LONG_PRESS)
    const move = (moved: globalThis.TouchEvent) => {
      const touch = moved.touches[0]
      last = { x: touch.clientX, y: touch.clientY }
      if (!up) {
        if (Math.hypot(last.x - start.x, last.y - start.y) > SLOP) stop()
        return
      }
      moved.preventDefault()
      setGhost((before) => (before ? { ...before, ...last } : before))
      markNow = touchAt(last.x, last.y, tile)
    }
    const swallowClick = (click: MouseEvent) => {
      click.preventDefault()
      click.stopPropagation()
    }
    const end = (ended: globalThis.TouchEvent) => {
      if (!up) return stop()
      ended.preventDefault()
      const drag = currentEntryDrag()
      const under = document.elementFromPoint(last.x, last.y) as HTMLElement | null
      const listRow = under?.closest<HTMLElement>('[data-list]')
      const list = listRow ? allLists().find((each) => each.id === Number(listRow.dataset.list)) : undefined
      document.addEventListener('click', swallowClick, { capture: true, once: true })
      setTimeout(() => document.removeEventListener('click', swallowClick, { capture: true }), 400)
      if (list) dropOnList(list)
      else if (drag && markNow && reorders(drag)) void place(drag.ids, afterFor(drag.ids, markNow.id, markNow.half))
      stop()
    }
    const menu = (opened: Event) => opened.preventDefault()
    const stop = () => {
      clearTimeout(timer)
      document.removeEventListener('touchmove', move)
      document.removeEventListener('touchend', end)
      document.removeEventListener('touchcancel', stop)
      document.removeEventListener('contextmenu', menu)
      window.removeEventListener('blur', stop)
      if (up) finish()
    }
    document.addEventListener('touchmove', move, { passive: false })
    document.addEventListener('touchend', end)
    document.addEventListener('touchcancel', stop)
    document.addEventListener('contextmenu', menu)
    window.addEventListener('blur', stop)
  }

  // --- The mouse and the keyboard ---------------------------------------------------------------------------------
  const item = (entry: Entry, tile: boolean) => ({
    onDragStart: (event: DragEvent) => {
      if (!draggable(entry)) return
      const drag = dragOf(entry)
      const transfer = event.dataTransfer
      if (transfer) {
        transfer.effectAllowed = 'move'
        transfer.setData(TYPE, JSON.stringify(drag.ids))
        // "3 Einträge" at the pointer while several go.
        if (drag.ids.length > 1 && typeof transfer.setDragImage === 'function') {
          const label = document.createElement('div')
          label.textContent = t('entries.order.count', { count: drag.ids.length })
          label.className = 'fixed -left-[9999px] top-0 rounded-full bg-accent-500 px-3 py-1 text-xs font-semibold text-white'
          document.body.appendChild(label)
          transfer.setDragImage(label, 12, 12)
          setTimeout(() => label.remove(), 0)
        }
      }
      startEntryDrag(drag)
    },
    onDragEnd: finish,
    onDragOver: (event: DragEvent) => {
      const drag = currentEntryDrag()
      if (!drag) return
      if (!reorders(drag)) {
        // EC-2: only onto a list; the hint says where reordering goes.
        if (!custom) setHint(true)
        return
      }
      event.preventDefault()
      if (drag.ids.includes(entry.id)) return setMark(null)
      const half = halfOf(event.currentTarget.getBoundingClientRect(), event.clientX, event.clientY, tile)
      if (mark?.id !== entry.id || mark.half !== half) setMark({ id: entry.id, half })
    },
    onDragLeave: () => {
      if (mark?.id === entry.id) setMark(null)
    },
    onDrop: (event: DragEvent) => {
      const drag = currentEntryDrag()
      if (!drag || !reorders(drag)) return
      event.preventDefault()
      const half = mark?.id === entry.id ? mark.half : halfOf(event.currentTarget.getBoundingClientRect(), event.clientX, event.clientY, tile)
      finish()
      if (!drag.ids.includes(entry.id)) void place(drag.ids, afterFor(drag.ids, entry.id, half))
    },
    onKeyDown: (event: KeyboardEvent) => {
      if (!event.altKey || !['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
      if (!reorder || entry.level === 'read') return
      event.preventDefault()
      const at = order.indexOf(entry.id)
      const last = order.length - 1
      let after: After
      let to: number
      if (event.key === 'ArrowUp') {
        if (at <= 0) return
        after = at >= 2 ? order[at - 2] : null
        to = at - 1
      } else if (event.key === 'ArrowDown') {
        if (at >= last) return
        after = order[at + 1]
        to = at + 1
      } else if (event.key === 'Home') {
        if (at <= 0) return
        after = null
        to = 0
      } else {
        if (at >= last && !hasMore) return
        after = 'end'
        to = total - 1
      }
      focused.current = event.target as HTMLElement
      void place([entry.id], after, to)
    },
    onTouchStart: touchStart(entry, tile),
  })

  const parts = (
    <>
      <p className="sr-only" role="status" aria-live="polite" data-testid="entries-order-live">
        {live}
      </p>
      {hint && (
        <p className="m-0 text-xs text-mist-400" role="status" data-testid="entries-order-hint">
          {t('entries.order.hint')}
        </p>
      )}
      {ghost && (
        <div
          aria-hidden
          className="pointer-events-none fixed z-50 max-w-[240px] -translate-y-full truncate rounded-full bg-accent-500 px-3 py-1 text-xs font-semibold text-white shadow-lg"
          style={{ left: ghost.x + 12, top: ghost.y - 8 }}
          data-testid="entries-order-ghost"
        >
          {ghost.text}
        </div>
      )}
      {shownNotice && (
        <div
          className="fixed bottom-20 left-1/2 z-40 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-3 rounded-xl border border-ink-700 bg-ink-900 px-4 py-2.5 text-sm text-mist-100 shadow-lg"
          role="status"
          data-testid="entries-order-notice"
        >
          <span className="min-w-0">{shownNotice.text}</span>
          {shownNotice.back && (
            <button type="button" className="nn-btn nn-btn-ghost h-7 shrink-0 px-2 text-[13px]" onClick={() => void undo(shownNotice.back as Back)} data-testid="entries-order-undo">
              {t('entries.select.undo')}
            </button>
          )}
        </div>
      )}
    </>
  )

  return { reorder, mark, lifted, draggable, item, parts }
}
