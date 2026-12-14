/**
 * One list (drawing Main, MARK-2 AC-8, AC-10, EC-8): the head with the list's name, who else has it and with which
 * level ("Anna: Bearbeiten"), the watchers' default ("Preis · alle 6 Std."), the own notification beat (MARK-8),
 * "Teilen" (MARK-10) and the menu "…" ("Liste bearbeiten", "Liste löschen" for the owner, never for the inbox); on a
 * phone the line in short ("mit Anna · Preis · alle 6 Std."). Below, "Zeilen | Kacheln | Mauerwerk" (MARK-33): the
 * person's own view, kept by the server, beside "Darstellung …"; the entries themselves come from MARK-3 (`LIST_SLOTS.body`). A list that went away while open says so
 * (EC-8).
 *
 * A list below another shows the lists above it as links over its name ("Reisen ›"), a list with lists below shows
 * them under the head as chips with symbol, name and number of entries (MARK-22 AC-5); only the owner's lists form a
 * tree, a shared list stands alone (AC-8).
 */
import { MoreHorizontal } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Menu } from '../components/Menu'
import { useTitle } from '../lib/title'
import { viewOf } from '../entries/display'
import { DisplayButton, ViewSwitch } from '../entries/views'
import { listsApi, type ListRow, type View } from './api'
import { DeleteListDialog } from './DeleteListDialog'
import { listName, watchLine, watchShort } from './looks'
import { ListMark } from './parts'
import { LIST_SLOTS } from './slots'
import { keepList, markGone, useList, useLists } from './store'
import { aboveOf, childrenOf } from './tree'

/** The list went away (EC-8) or was never there for this account. */
export function ListGone({ gone }: { gone: boolean }) {
  const { t } = useTranslation()
  return (
    <div className="mx-auto max-w-[560px] p-6 md:p-12" data-testid={gone ? 'list-gone' : 'list-missing'}>
      <div className="nn-card space-y-3 p-5">
        <h1 className="m-0 text-base font-semibold text-mist-100">{gone ? t('lists.gone.title') : t('lists.gone.missingTitle')}</h1>
        <p className="m-0 text-sm text-mist-400">{gone ? t('lists.gone.text') : t('lists.gone.missingText')}</p>
        <Link to="/all" className="nn-btn nn-btn-quiet" data-testid="list-gone-all">
          {t('lists.gone.toAll')}
        </Link>
      </div>
    </div>
  )
}

/** The line under the name (AC-10): for the owner who else has the list ("Clara: Bearbeiten", MARK-10 AC-8), for the
 * others whose it is and their own level ("Von Anna · du: Bearbeiten", MARK-10 AC-9); then the default watcher and
 * the own notification beat. On a phone in short ("mit Clara"). */
function HeadLine({ list }: { list: ListRow }) {
  const { t } = useTranslation()
  const owner = list.level === 'owner'
  const from = !owner ? t('lists.head.fromOwner', { name: list.owner?.name ?? t('sharing.former'), level: t(`lists.level.${list.level}`) }) : null
  return (
    <>
      <div className="hidden flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-mist-500 md:flex" data-testid="list-head-line">
        {from && <span data-testid="list-head-from">{from}</span>}
        {list.shared_with.map((person) => (
          <span key={person.id} data-testid="list-head-share">
            {t('lists.head.sharedLine', { name: person.name, level: t(`lists.level.${person.level}`) })}
          </span>
        ))}
        <span data-testid="list-head-watch">{watchLine(list.watch_defaults, t)}</span>
        {LIST_SLOTS.notify?.(list)}
      </div>
      <p className="m-0 truncate text-[13px] text-mist-500 md:hidden" data-testid="list-head-phone">
        {[
          from,
          list.shared_with.length > 0 ? t('lists.head.phoneWith', { names: list.shared_with.map((person) => person.name).join(', ') }) : null,
          list.watch_defaults.length > 0 ? watchShort(list.watch_defaults[0], t) : null,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
    </>
  )
}

/** The lists above as links ("Reisen › Italien ›"), over the name (AC-5). */
function PathLine({ list, rows }: { list: ListRow; rows: ListRow[] }) {
  const { t } = useTranslation()
  const above = aboveOf(rows, list.id)
    .map((id) => rows.find((row) => row.id === id))
    .filter((row): row is ListRow => !!row)
  if (above.length === 0) return null
  return (
    <nav aria-label={t('lists.tree.path')} className="flex min-w-0 flex-wrap items-center gap-x-1 text-[13px] text-mist-500" data-testid="list-path">
      {above.map((row) => (
        <span key={row.id} className="flex min-w-0 items-center gap-1">
          <Link to={`/lists/${row.id}`} className="max-w-[16rem] truncate hover:text-mist-100" data-testid="list-path-link">
            {row.name}
          </Link>
          <span aria-hidden>›</span>
        </span>
      ))}
    </nav>
  )
}

/** The lists below as chips under the head (AC-5): symbol, name, number of entries; a click opens one. */
function SublistChips({ list, rows }: { list: ListRow; rows: ListRow[] }) {
  const { t } = useTranslation()
  const below = childrenOf(rows).get(list.id) ?? []
  if (below.length === 0) return null
  return (
    <div className="flex flex-wrap items-center gap-1.5" aria-label={t('lists.tree.sublists')} role="group" data-testid="list-sublists">
      {below.map((row) => (
        <Link
          key={row.id}
          to={`/lists/${row.id}`}
          className="flex max-w-[16rem] min-w-0 items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-1 text-[13px] text-mist-200 hover:bg-ink-800 hover:text-mist-100"
          data-testid="list-sublist"
        >
          <ListMark list={row} />
          <span className="min-w-0 truncate">{row.name}</span>
          <span className="shrink-0 tabular-nums text-mist-500">{row.entries}</span>
        </Link>
      ))}
    </div>
  )
}

function ListMenu({ list, onDelete }: { list: ListRow; onDelete: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const open = anchor !== null
  const setOpen = (value: boolean) => setAnchor(value ? anchor : null)
  const extra = LIST_SLOTS.menu.filter((entry) => entry.shown?.(list) ?? true)
  return (
    <>
      <button type="button" className="nn-btn nn-btn-ghost w-9 px-0" aria-label={t('lists.head.more')} aria-haspopup="menu" aria-expanded={open} onClick={(event) => setAnchor(open ? null : event.currentTarget)} data-testid="list-more">
        <MoreHorizontal className="h-4 w-4" aria-hidden />
      </button>
      {anchor && (
        <Menu anchor={anchor} onClose={() => setOpen(false)} label={t('lists.head.more')} testId="list-menu">
          <button type="button" role="menuitem" className="nn-menu-item" onClick={() => navigate(`/lists/${list.id}/edit/general`)} data-testid="list-menu-edit">
            {t('lists.head.edit')}
          </button>
          {extra.map((entry) => (
            <button
              key={entry.key}
              type="button"
              role="menuitem"
              className="nn-menu-item"
              onClick={() => {
                setOpen(false)
                entry.run(list)
              }}
              data-testid={`list-menu-${entry.key}`}
            >
              {entry.label(list)}
            </button>
          ))}
          {/* EC-3: deleting is the owner's; the inbox never goes (AC-13). */}
          {list.level === 'owner' && !list.inbox && (
            <button
              type="button"
              role="menuitem"
              className="nn-menu-item text-bad-500"
              onClick={() => {
                setOpen(false)
                onDelete()
              }}
              data-testid="list-menu-delete"
            >
              {t('lists.head.delete')}
            </button>
          )}
        </Menu>
      )}
    </>
  )
}

export function ListPage() {
  const { t } = useTranslation()
  const id = Number(useParams().listId)
  const { list, gone, missing, failed } = useList(id)
  const { listing } = useLists()
  const own = listing?.own ?? []
  const [deleting, setDeleting] = useState(false)
  useTitle(list ? listName(list, t) : null)
  if (gone || missing) return <ListGone gone={gone} />
  if (!list) return failed ? <p className="p-6 text-sm text-mist-500">{t('errors.network')}</p> : null
  // A view this page does not know shows as rows (MARK-33 EC-6).
  const view = viewOf(list.view)

  const choose = async (view: View) => {
    keepList({ ...list, own_view: view, view })
    try {
      keepList(await listsApi.setView(list.id, view))
    } catch (error) {
      if (error instanceof ApiError && error.code === 'list_gone') markGone(list.id)
    }
  }

  return (
    <div className="flex min-h-full flex-col" data-testid="list-page" data-view={view}>
      <header className="flex flex-col gap-2 border-b border-ink-700 px-4 py-4 md:px-6">
        {list.level === 'owner' && <PathLine list={list} rows={own} />}
        <div className="flex min-w-0 items-center gap-2.5">
          <ListMark list={list} size={20} />
          {/* EC-2: the name is text, whatever it holds; EC-6: a long one is cut, the buttons stay. */}
          <h1 className="m-0 min-w-0 flex-1 truncate text-lg font-semibold text-mist-100" data-testid="list-name">
            {listName(list, t)}
          </h1>
          <div className="flex shrink-0 items-center gap-2">
            {LIST_SLOTS.headActions?.(list)}
            {LIST_SLOTS.share?.(list)}
            <ListMenu list={list} onDelete={() => setDeleting(true)} />
          </div>
        </div>
        <HeadLine list={list} />
        {list.level === 'owner' && <SublistChips list={list} rows={own} />}
      </header>
      <div className="flex items-center justify-end gap-2 px-4 pt-3 md:px-6">
        <ViewSwitch value={view} onChange={(next) => void choose(next)} testId="list-view" />
        <DisplayButton view={view} />
      </div>
      <div className="min-h-0 flex-1">{LIST_SLOTS.body?.(list, view)}</div>
      {deleting && <DeleteListDialog list={list} onClose={() => setDeleting(false)} />}
    </div>
  )
}
