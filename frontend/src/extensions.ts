/**
 * Where the features dock onto the frame. The frame shows no lists; a feature adds itself here once, from its own
 * module (imported in `main.tsx` before the first render), and the frame draws it in its place:
 *
 * - `FEATURE_ROUTES`: pages inside the signed-in shell (`/` stays the empty start `ListsHome` until a feature puts
 *   its own element at `''`, the index; MARK-2 shows the empty start itself while an account has only its empty
 *   "Eingang", MARK-1 AC-3).
 * - `GUEST_ROUTES`: pages outside the sign-in and outside the shell, for visitors of a public link (MARK-12, under
 *   `/g/<token>`). They show only what belongs to their link (MARK-1 AC-7, EC-3).
 * - `PLAIN_ROUTES`: pages behind the sign-in but outside the shell, without sidebar or bar (MARK-14: the bookmarklet's
 *   small window `/save` and the phone's share target `/share`).
 * - `ACTIONS.newList`: opens the dialog "Neue Liste" (MARK-2 AC-1). The sidebar's "+" beside "MEINE LISTEN" and the
 *   empty start's "Erste Liste anlegen" call it; while nobody set it, both are locked.
 * - `ACTIONS.newLink`: opens the dialog "Link speichern" (MARK-3 AC-1), for the list open now if one is (null: none).
 *   The sidebar's main button "+ Neuer Link" and the empty start's "Ersten Link speichern" call it (MARK-1 AC-8);
 *   while nobody set it, both are locked.
 * - `SIDEBAR_PLACES`: the places above the lists ("Letzte Änderungen" MARK-7, "Alle Einträge" MARK-3).
 * - `SIDEBAR_LISTS`: what stands under "MEINE LISTEN" (`own`, MARK-2 with the fixed "Eingang") and under "MIT MIR
 *   GETEILT" (`shared`, MARK-2). Until MARK-2 the frame says "Noch keine eigenen Listen" under the first; the second
 *   heading shows only while `shared` gives something (it is called on every render of the sidebar, so it may read a
 *   store; null: no heading). `ownDrop`: the heading "MEINE LISTEN" takes a dragged list onto the top level when
 *   `accepts` says so (MARK-22 AC-3).
 * - `SIDEBAR_SECTIONS`: more entries of the sidebar below the lists.
 * - `SETTINGS_CARDS`: cards of an area of the settings, by its slug, after the frame's own cards: `extension` (MARK-13,
 *   MARK-14), `import-export` (MARK-15, MARK-16), `notifications` (MARK-8), `connections` (KI-Zugang MARK-17),
 *   `check-keep` (MARK-18), `general` (MARK-18), `profile`. An area of nexmark's own without any card says honestly
 *   that its content comes with a later version.
 * - `SHELL_BANNERS`: bars over every page of the signed-in shell.
 * - `SHELL_PARTS`: things over every page of the signed-in app, beside the page itself (the dialog "Neue Liste").
 * - `PHONE_BAR`: the bar at the bottom of a phone's screen (MARK-14, four destinations); none until then.
 */
import type { ReactNode } from 'react'

export type FeatureRoute = { path: string; element: ReactNode }
export type Section = { key: string; render: () => ReactNode }
export type SidebarLists = {
  own?: () => ReactNode
  shared?: () => ReactNode
  ownDrop?: { accepts: () => boolean; drop: () => void }
}
export type Actions = { newList?: () => void; newLink?: (listId: number | null) => void }
export type PhoneBar = { render?: () => ReactNode }

export const FEATURE_ROUTES: FeatureRoute[] = []
export const GUEST_ROUTES: FeatureRoute[] = []
export const PLAIN_ROUTES: FeatureRoute[] = []
export const ACTIONS: Actions = {}
export const SIDEBAR_PLACES: Section[] = []
export const SIDEBAR_LISTS: SidebarLists = {}
export const SIDEBAR_SECTIONS: Section[] = []
export const SETTINGS_CARDS: Partial<Record<string, Section[]>> = {}
export const SHELL_BANNERS: Section[] = []
export const SHELL_PARTS: Section[] = []
export const PHONE_BAR: PhoneBar = {}

/** Adds a card to an area of the settings (`SETTINGS_CARDS`). */
export function addSettingsCard(slug: string, card: Section): void {
  ;(SETTINGS_CARDS[slug] ??= []).push(card)
}
