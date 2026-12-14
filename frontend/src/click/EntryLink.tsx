/**
 * The click on an entry (MARK-34) for every view of entries: rows and tiles (MARK-3), the home page (MARK-21) and the
 * masonry of MARK-33 take `EntryLink` for the title and the picture and `TargetItems` for the menu "…".
 *
 * Title and picture are real links with the target's address (AC-9): the middle button, Ctrl/Cmd and "Open in new
 * tab" of the browser open exactly that target. A page of nexmark opens in this tab through the router, so "Back"
 * returns to the same place of the list (AC-4); the original page and the copy open in a new tab (AC-3, AC-6).
 * Every click counts as read (AC-10, MARK-29 EC-9): the server learns it at once for a new tab; the details and the
 * reading view count when they open. While several are being chosen, the click chooses (EC-1, `entries/select.tsx`).
 */
import type { MouseEvent, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import type { Entry } from '../entries/api'
import { useBackState } from './back'
import { markRead } from './read'
import { useClickChoice } from './store'
import { copyOf, originalOf, readerOf, targetOf } from './target'

/** The middle button opens a new tab without a click event. */
function middle(event: MouseEvent, id: number): void {
  if (event.button === 1) markRead(id)
}

export function EntryLink({
  entry,
  className,
  children,
  testId,
  hidden = false,
}: {
  entry: Entry
  className?: string
  children: ReactNode
  testId?: string
  /** The picture beside the title: out of the tab order and hidden from readers (the title leads to the same). */
  hidden?: boolean
}) {
  const { t } = useTranslation()
  const target = targetOf(entry, useClickChoice())
  const back = useBackState()
  const shared = {
    className,
    title: t(`click.hint.${target.hint}`),
    'data-testid': testId,
    'data-target': target.to,
    tabIndex: hidden ? -1 : undefined,
    'aria-hidden': hidden || undefined,
    onClick: () => markRead(entry.id),
    onAuxClick: (event: MouseEvent) => middle(event, entry.id),
  }
  if (target.inApp) {
    return (
      <Link to={target.href} state={back} {...shared}>
        {children}
      </Link>
    )
  }
  return (
    <a href={target.href} target="_blank" rel="noopener noreferrer" {...shared}>
      {children}
    </a>
  )
}

/**
 * The other targets in the menu "…" after "Details" (AC-8), each only where the entry has it, so every target stays
 * two clicks away: "Originalseite öffnen" (or the file), "Lesemodus", "Archivkopie öffnen".
 */
export function TargetItems({ entry, onDone }: { entry: Entry; onDone: () => void }) {
  const { t } = useTranslation()
  const original = originalOf(entry)
  const reader = readerOf(entry)
  const copy = copyOf(entry)
  const back = useBackState()
  const away = (href: string, key: string, label: string) => (
    <a
      key={key}
      role="menuitem"
      className="nn-menu-item"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      onClick={() => {
        markRead(entry.id)
        onDone()
      }}
      onAuxClick={(event) => middle(event, entry.id)}
      data-testid={`entry-row-${key}`}
    >
      {label}
    </a>
  )
  return (
    <>
      {original && away(original, 'original', t(entry.file ? 'click.menu.file' : 'click.menu.original'))}
      {reader && (
        <Link role="menuitem" className="nn-menu-item" to={reader} state={back} onClick={onDone} data-testid="entry-row-reader">
          {t('click.menu.reader')}
        </Link>
      )}
      {copy && away(copy, 'copy', t('click.menu.copy'))}
    </>
  )
}
