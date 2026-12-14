/**
 * How the account sees its entries (MARK-33): the view of "Alle Einträge", the columns of tiles and masonry per size of
 * the window, and the fields of a row or card. Asked once per account (`GET /api/me/display`), kept for every view of
 * entries; a change shows at once and goes to the server (`PUT`, only the part that changed), a refusal puts it back.
 * Until the server answered, and when it cannot, everything is as it always was: rows, automatic, the default fields.
 *
 * The sizes follow the width of the window, not the kind of device (EC-2): a phone below 640 px, a tablet up to
 * 1023 px, a desktop from 1024 px. "Automatisch" gives tiles 1 / 2 / 3 columns (2 on a desktop below 1280 px, as tiles
 * always had) and masonry 2 / 3 / 4 (5 from 1536 px, 1 below 360 px). No card gets narrower than 150 px (EC-1).
 */
import { useEffect, useState, useSyncExternalStore } from 'react'

import { api } from '../api/client'
import type { View } from '../lists/api'
import { onAccountChange } from '../state/account'

export type CardView = 'tiles' | 'masonry'
export type Size = 'phone' | 'tablet' | 'desktop'
export type Count = 'auto' | number
export type Columns = Record<CardView, Record<Size, Count>>
/** In the order the popover lists them; it never changes (out of scope: reordering). */
export const FIELD_NAMES = ['image', 'symbol', 'title', 'site', 'description', 'tags', 'list', 'date', 'watch'] as const
export type FieldName = (typeof FIELD_NAMES)[number]
export type Fields = Record<FieldName, boolean>
export type Display = { all_view: View; columns: Columns; fields: Fields }
export type DisplayChange = { all_view?: View; columns?: Partial<Record<CardView, Partial<Record<Size, Count>>>>; fields?: Partial<Fields> }

export const VIEWS: readonly View[] = ['rows', 'tiles', 'masonry']
export const SIZES: readonly Size[] = ['phone', 'tablet', 'desktop']
/** The most columns a size offers (AC-7). */
export const SIZE_MOST: Record<Size, number> = { phone: 2, tablet: 4, desktop: 6 }
/** No card narrower than this (EC-1). */
export const CARD_LEAST = 150
/** The room between cards, as `gap-3`. */
export const CARD_GAP = 12

const AUTO_SIZES: Record<Size, Count> = { phone: 'auto', tablet: 'auto', desktop: 'auto' }
export const DEFAULT_FIELDS: Fields = { image: true, symbol: true, title: true, site: true, description: false, tags: true, list: true, date: false, watch: true }
export const DEFAULT_DISPLAY: Display = { all_view: 'rows', columns: { tiles: AUTO_SIZES, masonry: AUTO_SIZES }, fields: DEFAULT_FIELDS }

/** A view the page knows; anything else shows as rows (EC-6). */
export function viewOf(raw: unknown): View {
  return VIEWS.includes(raw as View) ? (raw as View) : 'rows'
}

function countOf(raw: unknown, size: Size): Count {
  return typeof raw === 'number' && Number.isInteger(raw) && raw >= 1 && raw <= SIZE_MOST[size] ? raw : 'auto'
}

/** The server's answer as the page can use it: what it does not know reads as the default (EC-6). */
export function displayOf(raw: unknown): Display {
  const given = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const columnsIn = given.columns && typeof given.columns === 'object' ? (given.columns as Record<string, unknown>) : {}
  const columns = {} as Columns
  for (const view of ['tiles', 'masonry'] as const) {
    const own = columnsIn[view] && typeof columnsIn[view] === 'object' ? (columnsIn[view] as Record<string, unknown>) : {}
    columns[view] = { phone: countOf(own.phone, 'phone'), tablet: countOf(own.tablet, 'tablet'), desktop: countOf(own.desktop, 'desktop') }
  }
  const fieldsIn = given.fields && typeof given.fields === 'object' ? (given.fields as Record<string, unknown>) : {}
  const fields = { ...DEFAULT_FIELDS }
  for (const name of FIELD_NAMES) if (typeof fieldsIn[name] === 'boolean') fields[name] = fieldsIn[name] as boolean
  fields.title = true
  return { all_view: viewOf(given.all_view), columns, fields }
}

/** The size of a window `width` wide (EC-2). */
export function sizeOf(width: number): Size {
  return width < 640 ? 'phone' : width < 1024 ? 'tablet' : 'desktop'
}

/** "Automatisch" for a window `width` wide (AC-8). */
export function autoColumns(view: CardView, width: number): number {
  const size = sizeOf(width)
  if (view === 'tiles') return size === 'phone' ? 1 : size === 'tablet' || width < 1280 ? 2 : 3
  if (width < 360) return 1
  return size === 'phone' ? 2 : size === 'tablet' ? 3 : width >= 1536 ? 5 : 4
}

/** How many cards of at least 150 px fit into `room` px; 0 (not measured yet) leaves the count alone (EC-1). */
export function fitting(room: number): number {
  if (room <= 0) return Infinity
  return Math.max(1, Math.floor((room + CARD_GAP) / (CARD_LEAST + CARD_GAP)))
}

/** The columns a card view shows: the choice for the window's size (or "Automatisch"), as many as fit (EC-1). */
export function columnsFor(view: CardView, chosen: Columns, windowWidth: number, room: number): { wanted: number; shown: number; chosen: boolean } {
  const count = chosen[view][sizeOf(windowWidth)]
  const wanted = count === 'auto' ? autoColumns(view, windowWidth) : count
  return { wanted, shown: Math.min(wanted, fitting(room)), chosen: count !== 'auto' }
}

// --- The account's settings -----------------------------------------------------------------------------------------

let display: Display | null = null
let asked = false
const listeners = new Set<() => void>()

function set(value: Display | null): void {
  display = value
  for (const listener of [...listeners]) listener()
}

onAccountChange(() => {
  asked = false
  set(null)
})

function ask(): void {
  if (asked) return
  asked = true
  api<unknown>('/api/me/display').then(
    (answer) => {
      if (display === null) set(displayOf(answer))
    },
    () => undefined,
  )
}

/** The account's settings; the defaults until they are known. */
export function useDisplay(): Display {
  const value = useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => display,
  )
  useEffect(ask, [])
  return value ?? DEFAULT_DISPLAY
}

function merged(base: Display, change: DisplayChange): Display {
  const columns = { tiles: { ...base.columns.tiles }, masonry: { ...base.columns.masonry } }
  for (const view of ['tiles', 'masonry'] as const) Object.assign(columns[view], change.columns?.[view] ?? {})
  return { all_view: change.all_view ?? base.all_view, columns, fields: { ...base.fields, ...change.fields } }
}

/** Keeps a change for the account on every device: shown at once, put back when the server refuses it. */
export async function changeDisplay(change: DisplayChange): Promise<void> {
  const before = display
  set(merged(before ?? DEFAULT_DISPLAY, change))
  try {
    set(displayOf(await api<unknown>('/api/me/display', { method: 'PUT', body: change })))
  } catch (failure) {
    set(before)
    throw failure
  }
}

// --- The window and the room ----------------------------------------------------------------------------------------

/** The width of the window, again at every change of it (EC-2: no reload). */
export function useWindowWidth(): number {
  const [width, setWidth] = useState(() => window.innerWidth)
  useEffect(() => {
    const note = () => setWidth(window.innerWidth)
    window.addEventListener('resize', note)
    return () => window.removeEventListener('resize', note)
  }, [])
  return width
}

/** The width of an element, again whenever it changes; 0 until measured. */
export function useWidth(element: HTMLElement | null): number {
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!element) return
    const note = () => setWidth(element.clientWidth)
    note()
    window.addEventListener('resize', note)
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(note) : null
    observer?.observe(element)
    return () => {
      window.removeEventListener('resize', note)
      observer?.disconnect()
    }
  }, [element])
  return width
}

// --- What the card views show now, for "Passt gerade nur <n>." (EC-1) ----------------------------------------------

export type Fit = { view: CardView; wanted: number; shown: number; chosen: boolean } | null
let fit: Fit = null
const fitListeners = new Set<() => void>()

export function publishFit(next: Fit): void {
  if (fit === next || (fit && next && fit.view === next.view && fit.wanted === next.wanted && fit.shown === next.shown && fit.chosen === next.chosen)) return
  fit = next
  for (const listener of [...fitListeners]) listener()
}

export function useFit(): Fit {
  return useSyncExternalStore(
    (listener) => {
      fitListeners.add(listener)
      return () => fitListeners.delete(listener)
    },
    () => fit,
  )
}
