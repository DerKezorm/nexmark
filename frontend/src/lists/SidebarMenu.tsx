/**
 * The menu of a list in the sidebar (MARK-2 AC-14, AC-16, EC-13, EC-14), as nexnotes' menu of a folder: a right click
 * on the list, its "…", the menu key or Shift+F10 open it beside the list. "Umbenennen", "Farbe und Symbol …",
 * "Teilen …" (MARK-10), "Wächter-Vorgabe …" (the tab "Wächter" of "Liste bearbeiten"), what other features put into a
 * list's menu ("Meldungen …" MARK-8, "Liste verlassen" MARK-10) and "In den Papierkorb" (the question "Liste löschen?"
 * of AC-5). An entry the person may not use is not there (EC-3): renaming, the look, sharing and the trash are the
 * owner's; the inbox is never renamed, shared or deleted (AC-13). The owner's own lists also have "Neue Unterliste …"
 * (MARK-22 AC-1, not on the fifth level) and "Verschieben nach …" (AC-4, the dialog with the tree, `MoveListDialog`).
 *
 * Every entry takes nexmark's one way for it: the dialogs here store through `listsApi.change` like "Allgemein",
 * sharing and the rest run the feature's own entry of `LIST_SLOTS.menu`, the trash is `DeleteListDialog`.
 */
import { Bell, Eye, FolderInput, ListPlus, LogOut, Palette, Pencil, Share2, Trash2, type LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { Menu } from '../components/Menu'
import type { ListRow } from './api'
import { DeleteListDialog } from './DeleteListDialog'
import { listName } from './looks'
import { ListLookDialog, MoveListDialog, RenameListDialog } from './MenuDialogs'
import { setNewListOpen } from './newListState'
import { LIST_SLOTS } from './slots'
import { allLists } from './store'
import { DEPTH_MOST, levelOf } from './tree'

export type ListAction = 'rename' | 'look' | 'sublist' | 'move' | 'watchers' | 'trash'

type Entry = { key: string; label: string; icon?: LucideIcon; danger?: boolean; run: () => void }

/** The icons of the features' own entries; one without stays without. */
const SLOT_ICONS: Record<string, LucideIcon> = { share: Share2, notify: Bell, leave: LogOut }

const WIDTH = 236

/** Whether the person may use an action of the menu on the list (EC-3, AC-13). */
function mayDo(list: ListRow, action: ListAction): boolean {
  const owner = list.level === 'owner'
  if (action === 'watchers') return true
  if (action === 'look') return owner
  if (action === 'sublist') return owner && !list.inbox && levelOf(allLists().filter((row) => row.level === 'owner'), list.id) < DEPTH_MOST
  return owner && !list.inbox
}

// eslint-disable-next-line react-refresh/only-export-components -- the menu belongs to its hook below
function ListMenu({ list, anchor, align, onAction, onClose }: { list: ListRow; anchor: HTMLElement; align: 'start' | 'end'; onAction: (action: ListAction) => void; onClose: () => void }) {
  const { t } = useTranslation()
  const own = (key: ListAction, icon: LucideIcon, danger = false): Entry[] =>
    mayDo(list, key) ? [{ key, label: t(`lists.menu.${key}`), icon, danger, run: () => onAction(key) }] : []
  const slots = LIST_SLOTS.menu.filter((entry) => entry.shown?.(list) ?? true)
  const slot = (wanted: (key: string) => boolean): Entry[] =>
    slots.filter((entry) => wanted(entry.key)).map((entry) => ({ key: entry.key, label: entry.label(list), icon: SLOT_ICONS[entry.key], run: () => entry.run(list) }))
  const entries = [
    ...own('rename', Pencil),
    ...own('look', Palette),
    ...own('sublist', ListPlus),
    ...own('move', FolderInput),
    ...slot((key) => key === 'share'),
    ...own('watchers', Eye),
    ...slot((key) => key !== 'share'),
    ...own('trash', Trash2, true),
  ]
  return (
    <Menu anchor={anchor} onClose={onClose} label={t('lists.menu.label', { name: listName(list, t) })} align={align} width={WIDTH} testId="sidebar-list-menu">
      {entries.map((entry) => {
        const Icon = entry.icon
        return (
          <button
            key={entry.key}
            type="button"
            role="menuitem"
            className={'nn-menu-item ' + (entry.danger ? 'text-bad-500 not-disabled:hover:text-bad-500' : '')}
            onClick={() => {
              onClose()
              entry.run()
            }}
            data-testid={`sidebar-list-menu-${entry.key}`}
          >
            <span className="flex items-center gap-2.5">
              {Icon ? <Icon aria-hidden className="h-4 w-4" strokeWidth={1.8} /> : <span aria-hidden className="w-4" />}
              {entry.label}
            </span>
          </button>
        )
      })}
    </Menu>
  )
}

/**
 * The menu and its dialogs for one place (the sidebar's sections, the phone's overview): `open` shows the menu of a
 * list beside an element, `act` runs an action at once (F2, Delete), `current` names the list whose menu is open,
 * `node` renders what is open.
 */
export function useListMenu(onNavigate?: () => void): {
  open: (list: ListRow, anchor: HTMLElement, options?: { align?: 'start' | 'end'; toggle?: boolean }) => void
  act: (list: ListRow, action: ListAction) => void
  /** The list whose menu is open now: its "…" stays shown while the menu stands beside it. */
  current: number | null
  node: ReactNode
} {
  const navigate = useNavigate()
  const [menu, setMenu] = useState<{ list: ListRow; anchor: HTMLElement; align: 'start' | 'end' } | null>(null)
  const [dialog, setDialog] = useState<{ list: ListRow; action: 'rename' | 'look' | 'move' | 'trash' } | null>(null)
  const act = (list: ListRow, action: ListAction) => {
    if (!mayDo(list, action)) return
    if (action === 'watchers') {
      onNavigate?.()
      navigate(`/lists/${list.id}/edit/watchers`)
    } else if (action === 'sublist') {
      onNavigate?.()
      setNewListOpen(true, list.id)
    } else setDialog({ list, action })
  }
  const close = () => setDialog(null)
  const node = (
    <>
      {menu && <ListMenu list={menu.list} anchor={menu.anchor} align={menu.align} onClose={() => setMenu(null)} onAction={(action) => act(menu.list, action)} />}
      {dialog?.action === 'rename' && <RenameListDialog list={dialog.list} onClose={close} />}
      {dialog?.action === 'look' && <ListLookDialog list={dialog.list} onClose={close} />}
      {dialog?.action === 'move' && <MoveListDialog list={dialog.list} onClose={close} />}
      {dialog?.action === 'trash' && <DeleteListDialog list={dialog.list} onClose={close} />}
    </>
  )
  return {
    // "…" opens and closes its menu (the menu leaves a click on its own button to it); a right click always opens.
    open: (list, anchor, { align = 'start', toggle = false } = {}) =>
      setMenu((now) => (toggle && now && now.list.id === list.id && now.anchor === anchor ? null : { list, anchor, align })),
    act,
    current: menu?.list.id ?? null,
    node,
  }
}
