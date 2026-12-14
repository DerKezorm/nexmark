/**
 * The areas of the settings, each with its own address (`/settings/<slug>`, plan "Einstellungen", as nexnotes; MARK-1
 * AC-6), in the plan's order:
 *
 * - "Mein Konto" for every account: Profile, Security, Appearance, then nexmark's own areas "Erweiterung und
 *   Lesezeichen" (MARK-13, MARK-14) and "Import und Export" (MARK-15, MARK-16), then the plan's Benachrichtigungen
 *   (the spec's "Meldungen", MARK-8) and Verbindungen (where the plan puts "KI-Werkzeuge (MCP)", the spec's
 *   "KI-Zugang", MARK-17).
 * - "Server" for the operator only: General, Connections ("Schnittstellen" with "MCP-Zugang", MARK-17), Sign-in, Mail,
 *   Storage and backups, nexmark's own "Prüfen und Aufbewahren" (MARK-18), Accounts, Log.
 * - "Über nexmark" (`/settings/about`) for everyone, set apart at the end (updates and "What's new" live there, the
 *   language under Appearance, the log under Server, as in nexnotes).
 *
 * Every area stands from the first round on, so the navigation does not move under people as features arrive; an
 * area whose features are not there yet says so (`SettingsAreas.tsx`). Titles and lines of the shared areas come from
 * the ui kit (`areaText`); nexmark's own keep theirs (`own`, under `settings.areas.<slug>`). `/settings` alone is the
 * list on a phone and the profile beside it on a wider page.
 */
import { ArrowDownUp, Puzzle, Timer } from 'lucide-react'

import type { GeneralPart, IconLike } from '../../vendor/nexui'
import type { Me } from '../../api/client'

type Role = Me['role']

/** The cards of Server › General, in their order (`SettingsAreas.tsx`); its line names only these (ui 1.1.3, U-3). */
export const GENERAL_PARTS: readonly GeneralPart[] = ['languages']

export type AreaSlug =
  | 'profile' | 'security' | 'appearance' | 'extension' | 'import-export' | 'notifications' | 'connections'
  | 'general' | 'server-connections' | 'sign-in' | 'mail' | 'storage' | 'check-keep' | 'accounts' | 'log' | 'about'
export type AreaGroup = 'account' | 'server'

/** `own`: an area of nexmark alone, its title and line under `settings.areas.<slug>` of nexmark's words. */
export type Area = { slug: AreaSlug; group: AreaGroup; icon: IconLike; own?: boolean }

/** In the order of the navigation (plan "Einstellungen", "Reihenfolge Mein Konto" and "Reihenfolge Server"). */
export const AREAS: Area[] = [
  { slug: 'profile', group: 'account', icon: 'UserRound' },
  { slug: 'security', group: 'account', icon: 'ShieldCheck' },
  { slug: 'appearance', group: 'account', icon: 'Palette' },
  { slug: 'extension', group: 'account', icon: Puzzle, own: true },
  { slug: 'import-export', group: 'account', icon: ArrowDownUp, own: true },
  { slug: 'notifications', group: 'account', icon: 'Bell' },
  { slug: 'connections', group: 'account', icon: 'Plug' },
  { slug: 'general', group: 'server', icon: 'SlidersHorizontal' },
  { slug: 'server-connections', group: 'server', icon: 'Plug' },
  { slug: 'sign-in', group: 'server', icon: 'KeyRound' },
  { slug: 'mail', group: 'server', icon: 'Mail' },
  { slug: 'storage', group: 'server', icon: 'HardDrive' },
  { slug: 'check-keep', group: 'server', icon: Timer, own: true },
  { slug: 'accounts', group: 'server', icon: 'Users' },
  { slug: 'log', group: 'server', icon: 'ScrollText' },
]

export const GROUPS: AreaGroup[] = ['account', 'server']

/** "Über nexmark": an area of every account, below the groups (its `group` only says who may open it). */
export const ABOUT_AREA: Area = { slug: 'about', group: 'account', icon: 'Info' }

/** The area of an address, the groups' and "Über nexmark". */
export function findArea(slug: AreaSlug): Area | undefined {
  return slug === ABOUT_AREA.slug ? ABOUT_AREA : AREAS.find((area) => area.slug === slug)
}

/** The areas an account may open: the operator all, a member those of its own account. */
export function areasFor(role: Role | undefined): Area[] {
  return role === 'operator' ? AREAS : AREAS.filter((area) => area.group === 'account')
}

export function areaPath(slug: AreaSlug): string {
  return `/settings/${slug}`
}

/**
 * Where an address of the settings leads: the area itself, or the address to go to instead (an area the account may
 * not open goes to the settings' start). `/settings` alone shows the profile (and on a phone the list). The answer of
 * a provider after linking (`?linked=`, `?error=`) comes to `/settings` and belongs to Security, where the providers
 * are.
 */
export function resolveArea(asked: string | undefined, role: Role | undefined, search: string): { area: AreaSlug } | { redirect: string } {
  const allowed = areasFor(role)
  if (asked === undefined) {
    const params = new URLSearchParams(search)
    if (params.has('linked') || params.has('error')) return { redirect: areaPath('security') + search }
    return { area: 'profile' }
  }
  if (asked === ABOUT_AREA.slug || allowed.some((area) => area.slug === asked)) return { area: asked as AreaSlug }
  return { redirect: '/settings' }
}
