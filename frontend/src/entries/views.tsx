/**
 * The views of entries beside rows (MARK-33): the choice "Zeilen | Kacheln | Mauerwerk" with "Darstellung …" in the head
 * of a list and of "Alle Einträge", the tiles in the account's number of columns, and the masonry.
 *
 * - `ViewSwitch`: one of three, as radio buttons (the arrow keys move the choice); on a phone only the symbols, the
 *   name stays for readers and as the hint under the pointer.
 * - `DisplayButton`: "Darstellung …" opens a popover (from below on a phone): "Spalten" with "Automatisch" and 1 up to
 *   the most of the window's size (not for rows), "Passt gerade nur <n>." when fewer fit (EC-1), then a box per field
 *   (the title ticked and locked, AC-10). Escape and a click outside close it, the focus goes back to the button.
 * - `CardGrid`: tiles in as many columns as chosen for the window's size and as fit (AC-6, AC-8, EC-1).
 * - `Masonry`: the cards placed in the order of the list row by row, left to right (AC-4): the n-th card in column
 *   n mod columns, right below the card above it. The page lays them out itself so the order of the page (and of
 *   Tab, AC-12) is the order of the list; each card's room is known before its picture loads (the shape comes with the
 *   row), and a card placed never moves when more are loaded (AC-5, EC-5). Pictures load only near the window (EC-8).
 */
import { LayoutDashboard, LayoutGrid, Rows3, SlidersHorizontal } from 'lucide-react'
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import type { View } from '../lists/api'
import { Checkbox, Segment } from '../vendor/nexui'
import { SEGMENT_ITEM, SEGMENT_STATE } from '../vendor/nexui/styles'
import {
  CARD_GAP,
  FIELD_NAMES,
  SIZE_MOST,
  changeDisplay,
  columnsFor,
  publishFit,
  sizeOf,
  useDisplay,
  useFit,
  useWidth,
  useWindowWidth,
  type CardView,
  type Count,
} from './display'

const ICONS = { rows: Rows3, tiles: LayoutGrid, masonry: LayoutDashboard } as const

/** "Zeilen | Kacheln | Mauerwerk" (AC-1, AC-3). */
export function ViewSwitch({ value, onChange, testId }: { value: View; onChange: (view: View) => void; testId: string }) {
  const { t } = useTranslation()
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const views: View[] = ['rows', 'tiles', 'masonry']
  const key = (event: KeyboardEvent, index: number) => {
    const step = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 0
    if (!step) return
    event.preventDefault()
    const next = (index + step + views.length) % views.length
    buttons.current[next]?.focus()
    onChange(views[next])
  }
  return (
    <div role="radiogroup" aria-label={t('lists.view.label')} className="flex items-center gap-1.5" data-testid={testId}>
      {views.map((view, index) => {
        const Icon = ICONS[view]
        const on = value === view
        return (
          <button
            key={view}
            ref={(element) => {
              buttons.current[index] = element
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            title={t(`lists.view.${view}`)}
            className={`${SEGMENT_ITEM} ${on ? SEGMENT_STATE.chosen : SEGMENT_STATE.open} max-sm:px-2.5`}
            onClick={() => {
              if (!on) onChange(view)
            }}
            onKeyDown={(event) => key(event, index)}
            data-value={view}
            data-testid={`${testId}-${view}`}
          >
            <Icon aria-hidden className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />
            <span className="min-w-0 max-sm:sr-only">{t(`lists.view.${view}`)}</span>
          </button>
        )
      })}
    </div>
  )
}

/** The popover's place: below the button, kept in the window; on a phone a sheet from below. */
function usePlace(anchor: HTMLElement | null, panel: HTMLElement | null, phone: boolean): { left: number; top: number } | null {
  const [place, setPlace] = useState<{ left: number; top: number } | null>(null)
  useLayoutEffect(() => {
    if (!anchor || !panel || phone) return
    const measure = () => {
      const box = anchor.getBoundingClientRect()
      const width = panel.offsetWidth
      const left = Math.max(8, Math.min(box.right - width, window.innerWidth - width - 8))
      setPlace({ left, top: box.bottom + 4 })
    }
    measure()
    window.addEventListener('resize', measure)
    window.addEventListener('scroll', measure, true)
    return () => {
      window.removeEventListener('resize', measure)
      window.removeEventListener('scroll', measure, true)
    }
  }, [anchor, panel, phone])
  return place
}

/** "Darstellung …" and its popover (AC-6, AC-7, AC-9, AC-12, EC-1, EC-2). */
export function DisplayButton({ view, testId = 'display' }: { view: View; testId?: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  return (
    <>
      <button
        ref={button}
        type="button"
        className="nn-btn nn-btn-ghost h-8 gap-1.5 px-2.5 text-[13px]"
        aria-haspopup="dialog"
        aria-expanded={open}
        title={t('entries.display.button')}
        onClick={() => setOpen(!open)}
        data-testid={`${testId}-button`}
      >
        <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden />
        <span className="max-sm:sr-only">{t('entries.display.button')}</span>
      </button>
      {open && <DisplayPopover view={view} anchor={button.current} onClose={close} testId={testId} />}
    </>
  )
}

function DisplayPopover({ view, anchor, onClose, testId }: { view: View; anchor: HTMLElement | null; onClose: () => void; testId: string }) {
  const { t } = useTranslation()
  const display = useDisplay()
  const width = useWindowWidth()
  const fit = useFit()
  const phone = sizeOf(width) === 'phone'
  const [panel, setPanel] = useState<HTMLDivElement | null>(null)
  const place = usePlace(anchor, panel, phone)
  const [problem, setProblem] = useState('')
  const title = useId()
  const closer = useRef(onClose)
  useEffect(() => {
    closer.current = onClose
  }, [onClose])

  // The first control takes the focus once the popover stands (AC-12); a click outside closes it.
  const shown = phone || place !== null
  useEffect(() => {
    if (shown) panel?.querySelector<HTMLElement>('button[tabindex="0"], input:not(:disabled)')?.focus()
  }, [shown, panel])
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      const target = event.target as Node
      if (panel?.contains(target) || anchor?.contains(target)) return
      closer.current()
    }
    window.addEventListener('pointerdown', outside, true)
    return () => window.removeEventListener('pointerdown', outside, true)
  }, [panel, anchor])

  const save = (change: Parameters<typeof changeDisplay>[0]) => {
    setProblem('')
    changeDisplay(change).catch((failure: unknown) => setProblem(failure instanceof ApiError && failure.status > 0 ? errorText(failure.code, failure.values) : t('errors.network')))
  }

  const size = sizeOf(width)
  const cards = view === 'tiles' || view === 'masonry' ? (view as CardView) : null
  const counts: Count[] = ['auto', ...Array.from({ length: SIZE_MOST[size] }, (_, index) => index + 1)]
  const current = cards ? display.columns[cards][size] : 'auto'
  const limited = cards && fit && fit.view === cards && fit.chosen && fit.shown < fit.wanted ? fit.shown : null

  return createPortal(
    <div
      ref={setPanel}
      role="dialog"
      aria-labelledby={title}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return
        event.preventDefault()
        event.stopPropagation()
        onClose()
      }}
      className={
        'nn-menu fixed z-[60] flex max-h-[calc(100dvh-16px)] flex-col gap-4 overflow-y-auto p-4 ' +
        (phone ? 'inset-x-0 bottom-0 rounded-b-none pb-[calc(1rem+env(safe-area-inset-bottom))]' : 'w-[320px]')
      }
      style={phone ? undefined : { left: place?.left ?? 0, top: place?.top ?? 0, visibility: place ? 'visible' : 'hidden' }}
      data-testid={`${testId}-popover`}
      data-size={size}
    >
      <h2 id={title} className="m-0 text-sm font-semibold text-mist-100">
        {t('entries.display.title')}
      </h2>
      {cards && (
        <div className="flex flex-col gap-1.5" data-testid={`${testId}-columns`}>
          <Segment
            label={t('entries.display.columns')}
            value={String(current)}
            onChange={(value) => save({ columns: { [cards]: { [size]: value === 'auto' ? 'auto' : Number(value) } } })}
            options={counts.map((count) => ({ value: String(count), label: count === 'auto' ? t('entries.display.auto') : String(count), testId: `${testId}-columns-${count}` }))}
            hints={[t(`entries.display.applies.${cards}.${size}`)]}
          />
          {limited !== null && (
            <p className="m-0 text-xs text-warn-500" role="status" data-testid={`${testId}-fits`}>
              {t('entries.display.fits', { count: limited })}
            </p>
          )}
        </div>
      )}
      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0" data-testid={`${testId}-fields`}>
        <legend className="mb-1 p-0 text-sm font-medium text-mist-100">{t('entries.display.fields')}</legend>
        {FIELD_NAMES.map((name) => (
          <Checkbox
            key={name}
            label={t(`entries.display.field.${name}`)}
            checked={display.fields[name]}
            disabled={name === 'title'}
            onChange={(checked) => save({ fields: { [name]: checked } })}
            testId={`${testId}-field-${name}`}
          />
        ))}
        <p className="m-0 mt-1 text-xs text-mist-500">{t('entries.display.fieldsHint')}</p>
      </fieldset>
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500" data-testid={`${testId}-problem`}>
          {problem}
        </p>
      )}
    </div>,
    document.body,
  )
}

/** The columns a card view shows here and now, told to "Darstellung …" (EC-1). */
function useColumns(view: CardView, element: HTMLElement | null): number {
  const display = useDisplay()
  const windowWidth = useWindowWidth()
  const room = useWidth(element)
  const columns = columnsFor(view, display.columns, windowWidth, room)
  useEffect(() => {
    publishFit({ view, ...columns })
  }, [view, columns.wanted, columns.shown, columns.chosen]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => publishFit(null), [])
  return columns.shown
}

/** Tiles in the chosen number of columns (AC-6, AC-8). */
export function CardGrid({ testId, children }: { testId: string; children: ReactNode }) {
  const [element, setElement] = useState<HTMLDivElement | null>(null)
  const columns = useColumns('tiles', element)
  return (
    <div ref={setElement} className="grid gap-3" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }} data-testid={testId} data-columns={columns}>
      {children}
    </div>
  )
}

export type MasonryItem = { key: number; node: ReactNode }

/** The masonry (AC-4, AC-5, EC-5, EC-8): column n mod columns, each card right below the one above it. */
export function Masonry({ items, testId }: { items: MasonryItem[]; testId: string }) {
  const [element, setElement] = useState<HTMLDivElement | null>(null)
  const columns = useColumns('masonry', element)
  const [heights, setHeights] = useState<Map<number, number>>(() => new Map())
  const cells = useRef(new Map<number, HTMLDivElement>())
  const [again, setAgain] = useState(0)
  const keys = items.map((item) => item.key).join(',')

  // Every card's height before the page is painted, so no card stands on another even for a moment.
  useLayoutEffect(() => {
    let changed = false
    const next = new Map<number, number>()
    for (const item of items) {
      const cell = cells.current.get(item.key)
      const height = cell ? cell.offsetHeight : 0
      next.set(item.key, height)
      if (heights.get(item.key) !== height) changed = true
    }
    if (changed || next.size !== heights.size) setHeights(next)
  }, [items, columns, again, heights])
  // A card that changes later (its words wrap anew, a font arrives) is measured again.
  useEffect(() => {
    if (typeof ResizeObserver !== 'function') return
    const observer = new ResizeObserver(() => setAgain((count) => count + 1))
    for (const cell of cells.current.values()) observer.observe(cell)
    return () => observer.disconnect()
  }, [keys, columns])

  const tops: number[] = []
  const bottoms = Array.from({ length: columns }, () => 0)
  items.forEach((item, index) => {
    const column = index % columns
    tops.push(bottoms[column])
    bottoms[column] += (heights.get(item.key) ?? 0) + CARD_GAP
  })
  const height = Math.max(0, ...bottoms.map((bottom) => bottom - CARD_GAP))
  const width = `((100% - ${(columns - 1) * CARD_GAP}px) / ${columns})`

  return (
    <div ref={setElement} className="relative" style={{ height }} data-testid={testId} data-columns={columns}>
      {items.map((item, index) => {
        const column = index % columns
        return (
          <div
            key={item.key}
            ref={(cell) => {
              if (cell) cells.current.set(item.key, cell)
              else cells.current.delete(item.key)
            }}
            className="absolute"
            style={{ top: tops[index], left: `calc(${width} * ${column} + ${column * CARD_GAP}px)`, width: `calc(${width})` }}
            data-testid="masonry-cell"
            data-column={column}
            data-key={item.key}
          >
            {item.node}
          </div>
        )
      })}
    </div>
  )
}
