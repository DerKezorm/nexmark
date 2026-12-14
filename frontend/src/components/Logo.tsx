import { useId } from 'react'
import { useTheme } from '../lib/useTheme'

/** The two looks of the mark „Lesezeichen mit Glocke“ (Kobaltblau): the tile with its fine border, the bookmark in a
 * gradient, and the bell inside it in the accent as text. */
// eslint-disable-next-line react-refresh/only-export-components
export const LOGO_COLORS = {
  light: { tile: '#ffffff', border: '#2346c8', borderOpacity: 0.35, from: '#9db0f5', mid: '#2346c8', to: '#14287a', bell: '#1f3fb3', small: '#2346c8' },
  dark: { tile: '#0c0f1a', border: '#8aa4ff', borderOpacity: 0.45, from: '#dbe3ff', mid: '#8aa4ff', to: '#4a67e0', bell: '#a9bcff', small: '#8aa4ff' },
} as const

const BOOKMARK = 'M19 10h26a3 3 0 0 1 3 3v41l-16-11-16 11V13a3 3 0 0 1 3-3z'
const BELL = 'M25.5 33v-5.5a6.5 6.5 0 0 1 13 0V33l2.5 2.8h-18z'
/** Below 24 px: no tile, a bolder bookmark and a fuller bell, in the accent alone (as `favicon.svg`). */
const SMALL_BOOKMARK = 'M17 7h30a3 3 0 0 1 3 3v47l-18-12-18 12V10a3 3 0 0 1 3-3z'
const SMALL_BELL = 'M24 33v-6a8 8 0 0 1 16 0v6l3 3H21z'

/** A bookmark with a bell: the mark of nexmark, in the look of the app (light or dark). From 24 px the whole mark,
 * below it the simple form. */
export function LogoMark({ size = 32, title }: { size?: number; title?: string }) {
  const theme = useTheme()
  const look = LOGO_COLORS[theme]
  const gradient = 'mk-bookmark-' + useId().replace(/:/g, '')
  const label = { role: title ? 'img' : undefined, 'aria-label': title, 'aria-hidden': title ? undefined : true } as const
  if (size < 24) {
    return (
      <svg width={size} height={size} viewBox="0 0 64 64" {...label} data-testid="logo-mark" data-look={theme} data-form="small">
        <path d={SMALL_BOOKMARK} fill="none" stroke={look.small} strokeWidth="6.5" strokeLinejoin="round" />
        <path d={SMALL_BELL} fill={look.small} />
      </svg>
    )
  }
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" {...label} data-testid="logo-mark" data-look={theme} data-form="full">
      <defs>
        <linearGradient id={gradient} x1="10" y1="10" x2="54" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor={look.from} />
          <stop offset="0.5" stopColor={look.mid} />
          <stop offset="1" stopColor={look.to} />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="60" height="60" rx="16" fill={look.tile} />
      <rect x="2.75" y="2.75" width="58.5" height="58.5" rx="15.3" fill="none" stroke={look.border} strokeOpacity={look.borderOpacity} strokeWidth="1.5" />
      <path d={BOOKMARK} fill={look.tile} stroke={`url(#${gradient})`} strokeWidth="4.2" strokeLinejoin="round" />
      <path d={BELL} fill={look.bell} stroke={look.bell} strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx="32" cy="39.3" r="2.3" fill={look.bell} />
    </svg>
  )
}

/** The mark with the name, written as the family writes it: NEX in the text's color, MARK in the accent as text. */
export function Logo({ size = 32, withWordmark = false }: { size?: number; withWordmark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <LogoMark size={size} title={withWordmark ? undefined : 'nexmark'} />
      {withWordmark && <Wordmark />}
    </span>
  )
}

export function Wordmark({ className = 'text-base' }: { className?: string }) {
  return (
    <span className={className + ' font-extrabold tracking-[-0.01em] text-mist-100'} data-testid="wordmark" aria-label="nexmark">
      <span aria-hidden>NEX</span>
      <span aria-hidden className="nn-wordmark-accent">
        MARK
      </span>
    </span>
  )
}
