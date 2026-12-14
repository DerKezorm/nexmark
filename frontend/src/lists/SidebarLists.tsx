/**
 * The lists in the sidebar (drawing Main, MARK-2 AC-2, AC-3, AC-7, AC-11, AC-13, EC-5): "Alle Einträge" with its
 * number among the places; under "MEINE LISTEN" the inbox first, then the own lists in the account's order, each with
 * its symbol in its colour and the number of changes not seen yet; "Noch keine eigenen Listen" under the inbox while
 * there is no other (as drawn, EC-5); under "MIT MIR GETEILT" the shared lists with their owner's picture. The account
 * orders a section by dragging a list, or with Alt and the arrow keys; the inbox stays on top. "Papierkorb" below the
 * lists.
 *
 * The own lists stand as a tree (MARK-22 AC-2, AC-3, EC-8, as nexnotes' `FolderTree`): an arrow before a list with
 * lists below opens and closes it (kept per browser, `tree.ts`; the list open and those above it always stand open),
 * the lists below are indented up to the fifth level. A list dragged onto the middle of another goes below it, onto
 * its upper or lower quarter before or after it on its level, onto "MEINE LISTEN" to the top; Alt and the arrow keys
 * move it among its siblings, the arrow keys alone open and close it.
 *
 * Each list has its menu (`SidebarMenu.tsx`, MARK-2 AC-14): a right click, "…" at its end (AC-16: shown while the
 * pointer is over the list or the list has the focus, always on a touch screen; the number moves aside, it never
 * hides), or on the focused list the menu key or Shift+F10; F2 renames and Delete asks before the trash, where the
 * person may (as in nexnotes' folders).
 *
 * While entries are dragged (MARK-28 AC-1, AC-3), the lists that take them are marked, the others dimmed; dropping
 * them on a list moves them there (`entryDrag.ts`).
 */
import { ChevronDown, ChevronRight, Globe, Layers, MoreHorizontal, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState, type DragEvent, type KeyboardEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, useMatch } from 'react-router-dom'

import { Avatar } from '../components/Avatar'
import { SIDEBAR_LISTS } from '../extensions'
import { useAccountId } from '../state/auth'
import { listsApi, type ListRow } from './api'
import { dropOnList, setDropOver, takesEntries, useEntryDrag } from './entryDrag'
import { hangList, useHangProblem } from './hang'
import { listName } from './looks'
import { ListMark } from './parts'
import { useListMenu, type ListAction } from './SidebarMenu'
import { refreshLists, showOrder, useLists } from './store'
import { aboveOf, mayHang, placeOf, revealLists, setListOpen, stepOf, treeRows, useOpenLists, zoneAt, type Zone } from './tree'

const ENTRY = 'group flex min-w-0 items-center gap-2.5 rounded-[9px] px-2.5 py-2 text-sm transition-colors '
const look = ({ isActive }: { isActive: boolean }) => ENTRY + (isActive ? 'nn-chosen' : 'text-mist-300 hover:bg-ink-800 hover:text-mist-100')

/** How far a list stands in (EC-8: the indentation grows up to the fifth level). */
function indent(depth: number): number {
  return Math.min(depth, 4) * 14
}

function Count({ value, testId }: { value: number; testId?: string }) {
  if (value <= 0) return null
  return (
    <span className="shrink-0 text-xs tabular-nums text-mist-500" data-testid={testId}>
      {value}
    </span>
  )
}

/** The list being dragged: one at a time in the whole page. */
let dragged: { section: 'own' | 'shared'; id: number } | null = null

function ordered(rows: ListRow[], moving: number, before: number | null): number[] {
  const ids = rows.filter((row) => !row.inbox).map((row) => row.id).filter((id) => id !== moving)
  const at = before === null ? ids.length : ids.indexOf(before)
  ids.splice(at < 0 ? ids.length : at, 0, moving)
  return ids
}

async function saveOrder(section: 'own' | 'shared', ids: number[]): Promise<void> {
  showOrder(section, ids)
  try {
    await listsApi.order(section, ids)
  } finally {
    void refreshLists()
  }
}

/** The tree's part of a row: its level, whether it has lists below and stands open, and the way to open it. */
type TreeWays = { depth: number; hasChildren: boolean; isOpen: boolean; toggle: () => void }

type MenuWays = {
  open: (list: ListRow, anchor: HTMLElement, options?: { align?: 'start' | 'end'; toggle?: boolean }) => void
  act: (list: ListRow, action: ListAction) => void
  current: number | null
}

function ListLink({ list, section, rows, menu, tree, onNavigate }: { list: ListRow; section: 'own' | 'shared'; rows: ListRow[]; menu: MenuWays; tree?: TreeWays; onNavigate?: () => void }) {
  const { t } = useTranslation()
  const [over, setOver] = useState<Zone | null>(null)
  const movable = !list.inbox
  const name = listName(list, t)
  const menuOpen = menu.current === list.id
  // Entries being dragged (MARK-28): this list takes them or stands dimmed.
  const entryDrag = useEntryDrag()
  const takes = takesEntries(list, entryDrag.drag)
  const entryLook = !entryDrag.drag
    ? ''
    : takes
      ? entryDrag.over === list.id
        ? ' ring-2 ring-accent-500 bg-accent-wash'
        : ' outline-dashed outline-1 -outline-offset-1 outline-accent-500/60'
      : ' opacity-40'

  /** Where the dragged list lands over this row: in the tree by the zone, among the shared lists before it. */
  const zoneOf = (event: DragEvent): Zone | null => {
    if (!dragged || dragged.section !== section || dragged.id === list.id) return null
    if (!tree) return 'into'
    const zone = zoneAt(event.clientY, event.currentTarget.getBoundingClientRect())
    return placeOf(rows, dragged.id, list, zone) ? zone : null
  }

  const drop = (event: DragEvent) => {
    event.preventDefault()
    const zone = zoneOf(event) ?? over
    setOver(null)
    if (!dragged || dragged.section !== section || dragged.id === list.id || !zone) return
    const moving = dragged.id
    dragged = null
    if (tree) {
      const place = placeOf(rows, moving, list, zone)
      if (place) void hangList(moving, place, t('errors.network'))
      return
    }
    void saveOrder(section, ordered(rows, moving, list.inbox ? (rows.find((row) => !row.inbox)?.id ?? null) : list.id))
  }

  const keys = (event: KeyboardEvent) => {
    const menuKey = event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)
    if (menuKey || event.key === 'F2' || event.key === 'Delete') {
      event.preventDefault()
      if (menuKey) menu.open(list, event.currentTarget as HTMLElement)
      else menu.act(list, event.key === 'F2' ? 'rename' : 'trash')
      return
    }
    if (tree && !event.altKey && (event.key === 'ArrowRight' || event.key === 'ArrowLeft')) {
      // The arrows open and close a list with lists below, as nexnotes' folders.
      if (tree.hasChildren && tree.isOpen === (event.key === 'ArrowLeft')) {
        event.preventDefault()
        tree.toggle()
      }
      return
    }
    if (!movable || !event.altKey || (event.key !== 'ArrowUp' && event.key !== 'ArrowDown')) return
    event.preventDefault()
    if (tree) {
      const place = stepOf(rows, list.id, event.key === 'ArrowUp' ? -1 : 1)
      if (place) void hangList(list.id, place, t('errors.network'))
      return
    }
    const ids = rows.filter((row) => !row.inbox).map((row) => row.id)
    const at = ids.indexOf(list.id)
    const to = event.key === 'ArrowUp' ? at - 1 : at + 1
    if (to < 0 || to >= ids.length) return
    ids.splice(at, 1)
    ids.splice(to, 0, list.id)
    void saveOrder(section, ids)
  }

  // Room for the arrow before every list once the tree has a level below (the names stay in one column).
  const arrowRoom = tree && rows.some((row) => !row.inbox && row.parent_id != null && rows.some((each) => each.id === row.parent_id))
  const ring = over === 'into' ? ' ring-1 ring-accent-500' : ''

  return (
    <div className="group/row relative" data-testid="sidebar-list-row" data-depth={tree?.depth ?? 0}>
      {over === 'before' && <span aria-hidden className="absolute inset-x-1 top-0 z-10 h-0.5 rounded bg-accent-500" data-testid="sidebar-drop-before" />}
      {over === 'after' && <span aria-hidden className="absolute inset-x-1 bottom-0 z-10 h-0.5 rounded bg-accent-500" data-testid="sidebar-drop-after" />}
      {tree?.hasChildren && (
        <button
          type="button"
          // As in nexnotes: the keyboard opens and closes on the list itself (the arrows), the button is for the pointer.
          tabIndex={-1}
          aria-label={t(tree.isOpen ? 'lists.tree.collapse' : 'lists.tree.expand', { name })}
          title={t(tree.isOpen ? 'lists.tree.collapse' : 'lists.tree.expand', { name })}
          aria-expanded={tree.isOpen}
          onClick={tree.toggle}
          className="absolute top-1/2 z-10 flex h-6 w-4 -translate-y-1/2 items-center justify-center rounded text-mist-500 hover:text-mist-100 pointer-coarse:h-9 pointer-coarse:w-6"
          style={{ left: 2 + indent(tree.depth) }}
          data-testid="sidebar-list-toggle"
        >
          {tree.isOpen ? <ChevronDown aria-hidden className="h-3 w-3" strokeWidth={3} /> : <ChevronRight aria-hidden className="h-3 w-3" strokeWidth={3} />}
        </button>
      )}
      <NavLink
        to={`/lists/${list.id}`}
        onClick={onNavigate}
        // Room for "…" while it shows, so the number and the globe stay beside it (AC-3).
        className={(state) => look(state) + ' group-hover/row:pr-9 group-focus-within/row:pr-9 pointer-coarse:pr-9' + (menuOpen ? ' pr-9' : '') + ring + entryLook}
        style={tree ? { paddingLeft: 10 + indent(tree.depth) + (arrowRoom ? 10 : 0) } : undefined}
        role={tree ? 'treeitem' : undefined}
        aria-level={tree ? tree.depth + 1 : undefined}
        aria-expanded={tree?.hasChildren ? tree.isOpen : undefined}
        draggable={movable}
        onDragStart={(event) => {
          dragged = { section, id: list.id }
          event.dataTransfer?.setData('text/plain', String(list.id))
        }}
        onDragEnd={() => {
          dragged = null
          setOver(null)
        }}
        onDragOver={(event) => {
          if (entryDrag.drag) {
            if (takes) {
              event.preventDefault()
              setDropOver(list.id)
            }
            return
          }
          const zone = zoneOf(event)
          if (zone) {
            event.preventDefault()
            if (zone !== over) setOver(zone)
          } else if (over) setOver(null)
        }}
        onDragLeave={() => {
          setOver(null)
          if (entryDrag.over === list.id) setDropOver(null)
        }}
        onDrop={(event) => {
          if (!entryDrag.drag) return drop(event)
          event.preventDefault()
          dropOnList(list)
        }}
        onKeyDown={keys}
        onContextMenu={(event) => {
          event.preventDefault()
          menu.open(list, event.currentTarget)
        }}
        aria-keyshortcuts={(movable ? 'Alt+ArrowUp Alt+ArrowDown ' : '') + (tree?.hasChildren ? 'ArrowRight ArrowLeft ' : '') + 'Shift+F10 ContextMenu'}
        title={movable ? `${name} · ${t(tree ? 'lists.sidebar.treeHint' : 'lists.sidebar.moveHint')}` : name}
        data-testid={list.inbox ? 'sidebar-inbox' : 'sidebar-list'}
        data-list={list.id}
        data-takes={entryDrag.drag ? String(takes) : undefined}
      >
        {section === 'shared' && list.owner ? <Avatar accountId={list.owner.id} name={list.owner.name} stamp={list.owner.avatar} size={18} /> : <ListMark list={list} />}
        <span className="min-w-0 flex-1 truncate" data-testid="sidebar-list-name">
          {name}
        </span>
        {section === 'own' && list.guest_link && (
          // The list has a link for guests (MARK-12 AC-11); the screen reader says so.
          <Globe role="img" aria-label={t('lists.sidebar.guestLink')} className="h-3.5 w-3.5 shrink-0 text-mist-400" strokeWidth={2} data-testid="sidebar-list-globe" />
        )}
        <Count value={list.unseen} testId="sidebar-list-unseen" />
      </NavLink>
      <button
        type="button"
        // As in nexnotes: the keyboard opens the menu on the list itself (menu key, Shift+F10), "…" is for the pointer.
        tabIndex={-1}
        aria-label={t('lists.menu.label', { name })}
        title={t('lists.menu.label', { name })}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        onClick={(event) => menu.open(list, event.currentTarget, { align: 'end', toggle: true })}
        onContextMenu={(event) => {
          event.preventDefault()
          menu.open(list, event.currentTarget, { align: 'end' })
        }}
        className={
          'absolute top-1/2 right-1.5 -translate-y-1/2 rounded p-1 text-mist-400 group-hover/row:flex group-focus-within/row:flex hover:bg-ink-700 hover:text-mist-100 pointer-coarse:flex ' +
          (menuOpen ? 'flex' : 'hidden')
        }
        data-testid="sidebar-list-more"
      >
        <MoreHorizontal aria-hidden className="h-4 w-4" />
      </button>
    </div>
  )
}

/** The list open now: its page or one of its tabs. */
function useOpenListId(): number | null {
  const found = useMatch('/lists/:listId/*')?.params.listId
  return found && /^\d+$/.test(found) ? Number(found) : null
}

/** The own lists as a tree with its rows open and closed (AC-2): the sidebar's and the phone's overview's. */
function useListTree(rows: ListRow[]) {
  const account = useAccountId() ?? 0
  const open = useOpenLists(account)
  const current = useOpenListId()
  // The list open and those above it always stand open.
  const shownOpen: ReadonlySet<number> = current !== null ? new Set([...open, ...aboveOf(rows, current)]) : open
  return treeRows(rows, shownOpen).map(({ list, depth, hasChildren }) => ({
    list,
    tree: {
      depth,
      hasChildren,
      isOpen: shownOpen.has(list.id),
      toggle: () => {
        const value = !shownOpen.has(list.id)
        if (value) revealLists(aboveOf(rows, list.id))
        setListOpen(list.id, value)
      },
    } satisfies TreeWays,
  }))
}

export function OwnLists({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation()
  const { listing } = useLists()
  const menu = useListMenu(onNavigate)
  const problem = useHangProblem()
  const rows = useMemo(() => listing?.own ?? [], [listing])
  const tree = useListTree(rows)
  // "MEINE LISTEN" takes a dragged own list to the top (AC-3).
  useEffect(() => {
    const ways = {
      accepts: () => !!dragged && dragged.section === 'own' && mayHang(rows, dragged.id, null),
      drop: () => {
        if (!dragged) return
        const moving = dragged.id
        dragged = null
        void hangList(moving, { parent: null, before: null }, t('errors.network'))
      },
    }
    SIDEBAR_LISTS.ownDrop = ways
    return () => {
      if (SIDEBAR_LISTS.ownDrop === ways) SIDEBAR_LISTS.ownDrop = undefined
    }
  }, [rows, t])
  if (!listing) return null
  const others = rows.filter((row) => !row.inbox)
  return (
    <div className="flex flex-col gap-0.5" role="tree" aria-label={t('lists.own')} data-testid="sidebar-own-lists">
      {tree.map(({ list, tree: ways }) => (
        <ListLink key={list.id} list={list} section="own" rows={rows} menu={menu} tree={ways} onNavigate={onNavigate} />
      ))}
      {problem && (
        <p role="alert" className="m-0 px-2.5 py-1 text-[13px] text-bad-500" data-testid="sidebar-tree-problem">
          {problem}
        </p>
      )}
      {others.length === 0 && (
        <p className="m-0 px-2.5 py-1 text-[13px] leading-[1.45] text-mist-500" data-testid="sidebar-no-lists">
          {t('lists.sidebar.noLists')}
        </p>
      )}
      {menu.node}
    </div>
  )
}

export function SharedLists({ onNavigate }: { onNavigate?: () => void }) {
  const { listing } = useLists()
  const menu = useListMenu(onNavigate)
  if (!listing) return null
  return (
    <div className="flex flex-col gap-0.5" data-testid="sidebar-shared-lists">
      {listing.shared.map((list) => (
        <ListLink key={list.id} list={list} section="shared" rows={listing.shared} menu={menu} onNavigate={onNavigate} />
      ))}
      {menu.node}
    </div>
  )
}

export function AllEntriesPlace() {
  const { t } = useTranslation()
  const { listing } = useLists()
  return (
    <NavLink to="/all" className={look} data-testid="sidebar-all">
      <Layers className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden />
      <span className="min-w-0 flex-1 truncate">{t('lists.sidebar.all')}</span>
      {/* AC-11: the number stands beside it, also 0 (EC-5). */}
      <span className="shrink-0 text-xs tabular-nums text-mist-500" data-testid="sidebar-all-count">
        {listing?.all_entries ?? 0}
      </span>
    </NavLink>
  )
}

export function TrashPlace() {
  const { t } = useTranslation()
  return (
    <div className="pt-2">
      <NavLink to="/trash" className={look} data-testid="sidebar-trash">
        <Trash2 className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden />
        <span className="min-w-0 flex-1 truncate">{t('lists.trash.title')}</span>
      </NavLink>
    </div>
  )
}
