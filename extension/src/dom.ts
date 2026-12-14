/** Building the extension's views from elements, never from HTML: names, titles and notes are always text (MARK-13
 * EC-12). */

type Child = Node | string | null | undefined | false
type Props = Record<string, string | number | boolean | ((event: Event) => void) | undefined | null>

export function h<K extends keyof HTMLElementTagNameMap>(tag: K, props: Props = {}, ...children: Child[]): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag)
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue
    if (typeof value === 'function') element.addEventListener(name.replace(/^on/, '').toLowerCase(), value as EventListener)
    else if (name === 'class') element.className = String(value)
    else if (name === 'value' && 'value' in element) (element as HTMLInputElement).value = String(value)
    else if (value === true) element.setAttribute(name, '')
    else element.setAttribute(name, String(value))
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue
    element.append(typeof child === 'string' ? document.createTextNode(child) : child)
  }
  return element
}

const SVG = 'http://www.w3.org/2000/svg'

export function svg(viewBox: string, paths: { d: string; fill?: string; stroke?: string; width?: number }[], size = 18): SVGSVGElement {
  const root = document.createElementNS(SVG, 'svg')
  root.setAttribute('viewBox', viewBox)
  root.setAttribute('width', String(size))
  root.setAttribute('height', String(size))
  root.setAttribute('aria-hidden', 'true')
  for (const part of paths) {
    const path = document.createElementNS(SVG, 'path')
    path.setAttribute('d', part.d)
    path.setAttribute('fill', part.fill ?? 'none')
    if (part.stroke) {
      path.setAttribute('stroke', part.stroke)
      path.setAttribute('stroke-width', String(part.width ?? 2))
      path.setAttribute('stroke-linejoin', 'round')
      path.setAttribute('stroke-linecap', 'round')
    }
    root.append(path)
  }
  return root
}

/** The simple mark (bookmark with bell), in the accent of the look. */
export function mark(size = 22): SVGSVGElement {
  return svg('0 0 64 64', [
    { d: 'M17 7h30a3 3 0 0 1 3 3v47l-18-12-18 12V10a3 3 0 0 1 3-3z', stroke: 'currentColor', width: 6.5 },
    { d: 'M24 33v-6a8 8 0 0 1 16 0v6l3 3H21z', fill: 'currentColor' },
  ], size)
}

export function fold(text: string): string {
  return text.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ß/g, 'ss').toLowerCase().trim()
}

/** The twelve colours of a list's palette (MARK-2, finding T9; `frontend/src/lists/palette.ts`), by key. */
export const LIST_COLORS: Record<string, string> = {
  honey: '#f2c14e',
  orange: '#fb923c',
  red: '#fb7185',
  berry: '#e36fd8',
  violet: '#a78bfa',
  blue: '#60a5fa',
  sky: '#38bdf8',
  teal: '#2dd4bf',
  green: '#4ade80',
  lime: '#a3e635',
  gray: '#9a9aa8',
  silver: '#d4d4d8',
}

/** Keys of the eight colours from before T9 that the palette names otherwise. */
const OLD_COLORS: Record<string, string> = { amber: 'honey', grey: 'gray' }

/** The colour of a list's swatch: a key of the palette, an own `#rrggbb`, an old key as the palette names it; no
 *  colour (and the inbox's old grey) in the dimmed text colour. */
export function listColor(key: string | null | undefined, inbox = false): string {
  const value = (key ?? '').trim()
  if (inbox && value === 'grey') return 'var(--muted)'
  if (/^#[0-9a-fA-F]{6}$/.test(value)) return value.toLowerCase()
  return LIST_COLORS[OLD_COLORS[value] ?? value] ?? 'var(--muted)'
}
