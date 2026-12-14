/**
 * The four colours of a highlight (MARK-26 AC-4): see-through, so the text stays readable in light and dark; the dot
 * of the bar is the same colour, solid.
 */
import type { HighlightColor } from './api'

export const MARK_BACKGROUND: Record<HighlightColor, string> = {
  yellow: 'rgba(250, 204, 21, 0.38)',
  green: 'rgba(34, 197, 94, 0.30)',
  blue: 'rgba(59, 130, 246, 0.30)',
  pink: 'rgba(236, 72, 153, 0.28)',
}

export const MARK_DOT: Record<HighlightColor, string> = {
  yellow: '#eab308',
  green: '#22c55e',
  blue: '#3b82f6',
  pink: '#ec4899',
}
