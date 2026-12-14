/**
 * The page "Tags" (MARK-20): every tag on entries the account sees with how many, searchable and sortable by name or
 * number (AC-1, AC-2); a click on a name searches it over every list (AC-3); "…" renames, merges or deletes on the
 * entries the account may change (AC-4 to AC-8). Names are text only (EC-6).
 */
import { Merge, MoreHorizontal, Pencil, Tag as TagIcon, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Menu } from '../components/Menu'
import { useEntriesBeat, entriesChanged } from '../entries/bus'
import { problemText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { holds } from '../lib/fold'
import { Button, ConfirmDialog, Dialog, SearchField } from '../vendor/nexui'
import { tagsApi, type Done, type TagRow } from './api'

const ENTRY = 'group flex min-w-0 items-center gap-2.5 rounded-[9px] px-2.5 py-2 text-sm transition-colors '
const look = ({ isActive }: { isActive: boolean }) => ENTRY + (isActive ? 'nn-chosen' : 'text-mist-300 hover:bg-ink-800 hover:text-mist-100')

/** "Tags" in the sidebar below "Alle Einträge", and in the phone's overview. */
export function TagsPlace() {
  const { t } = useTranslation()
  return (
    <NavLink to="/tags" className={look} data-testid="sidebar-tags">
      <TagIcon className="h-4 w-4 shrink-0" strokeWidth={1.8} aria-hidden />
      <span className="min-w-0 flex-1 truncate">{t('tags.title')}</span>
    </NavLink>
  )
}

type Sort = 'name' | 'count'
type Open = { kind: 'menu'; row: TagRow; anchor: HTMLElement } | { kind: 'rename' | 'merge' | 'delete'; row: TagRow } | { kind: 'join'; row: TagRow; to: string } | null

export function TagsPage() {
  const { t, i18n } = useTranslation()
  useTitle(t('tags.title'))
  const navigate = useNavigate()
  const beat = useEntriesBeat()
  const [rows, setRows] = useState<TagRow[] | null>(null)
  const [problem, setProblem] = useState('')
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<Sort>('name')
  const [open, setOpen] = useState<Open>(null)
  const [notice, setNotice] = useState('')
  const load = useCallback(() => {
    tagsApi.overview().then(
      (found) => {
        setRows(found)
        setProblem('')
      },
      () => setProblem(t('errors.network')),
    )
  }, [t])
  useEffect(load, [load, beat])

  const shown = useMemo(() => {
    const typed = query.trim()
    const found = (rows ?? []).filter((row) => !typed || holds(row.name, typed))
    if (sort === 'count') return [...found].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, i18n.language))
    return found
  }, [rows, query, sort, i18n.language])

  const finished = (done: Done) => {
    setOpen(null)
    setNotice(done.kept ? `${t('tags.changed', { count: done.changed })} ${t('tags.keptAfter', { count: done.kept })}` : t('tags.changed', { count: done.changed }))
    entriesChanged()
    load()
  }

  return (
    <div className="mx-auto w-full max-w-[760px] space-y-4 p-4 md:p-8" data-testid="tags-page">
      <div>
        <h1 className="m-0 text-lg font-semibold text-mist-100">{t('tags.title')}</h1>
        <p className="m-0 mt-1 text-sm text-mist-500">{t('tags.lead')}</p>
      </div>
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500">
          {problem}
        </p>
      )}
      {notice && (
        <p role="status" className="m-0 text-sm text-mist-300" data-testid="tags-notice">
          {notice}
        </p>
      )}
      {rows !== null && rows.length === 0 && (
        <p className="m-0 text-sm text-mist-500" data-testid="tags-empty">
          {t('tags.empty')}
        </p>
      )}
      {rows !== null && rows.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <div className="min-w-0 basis-full sm:max-w-72 sm:flex-1 sm:basis-0">
              <SearchField value={query} onValue={setQuery} label={t('tags.search')} size="sm" maxLength={100} testId="tags-search" />
            </div>
            <div className="flex-1" />
            <label className="inline-flex items-center gap-2 text-xs text-mist-500">
              {t('entries.sort.label')}
              <select className="nn-field h-8 py-0 text-[13px]" value={sort} onChange={(event) => setSort(event.target.value as Sort)} data-testid="tags-sort">
                <option value="name">{t('tags.sort.name')}</option>
                <option value="count">{t('tags.sort.count')}</option>
              </select>
            </label>
          </div>
          {shown.length === 0 && <p className="m-0 text-sm text-mist-500">{t('tags.noneFound')}</p>}
          <div className="nn-card overflow-hidden p-0" data-testid="tags-rows">
            {shown.map((row) => (
              <div key={row.name} className="flex min-w-0 items-center gap-3 border-b border-ink-700 px-4 py-2.5 last:border-b-0" data-testid="tag-row">
                <button
                  type="button"
                  className="min-w-0 flex-1 truncate text-left text-sm font-medium text-mist-100 hover:underline"
                  onClick={() => navigate(`/search?tag=${encodeURIComponent(row.name)}`)}
                  data-testid="tag-name"
                >
                  {row.name}
                </button>
                <span className="shrink-0 text-xs tabular-nums text-mist-500" data-testid="tag-count">
                  {t('tags.entries', { count: row.count })}
                </span>
                <button
                  type="button"
                  className="nn-btn nn-btn-ghost h-9 w-9 shrink-0 px-0"
                  aria-label={t('tags.menu', { name: row.name })}
                  aria-haspopup="menu"
                  onClick={(event) => setOpen({ kind: 'menu', row, anchor: event.currentTarget })}
                  data-testid="tag-more"
                >
                  <MoreHorizontal className="h-4 w-4" aria-hidden />
                </button>
              </div>
            ))}
          </div>
        </>
      )}
      {open?.kind === 'menu' && (
        <Menu anchor={open.anchor} label={t('tags.menu', { name: open.row.name })} onClose={() => setOpen(null)} testId="tag-menu">
          {(
            [
              ['rename', Pencil],
              ['merge', Merge],
              ['delete', Trash2],
            ] as const
          ).map(([kind, Icon]) => (
            <button
              key={kind}
              type="button"
              role="menuitem"
              className={'nn-menu-item ' + (kind === 'delete' ? 'text-bad-500 not-disabled:hover:text-bad-500' : '')}
              disabled={kind === 'merge' && (rows?.length ?? 0) < 2}
              onClick={() => setOpen({ kind, row: open.row })}
              data-testid={`tag-menu-${kind}`}
            >
              <Icon className="h-4 w-4" aria-hidden />
              {t(`tags.action.${kind}`)}
            </button>
          ))}
        </Menu>
      )}
      {open?.kind === 'rename' && <RenameDialog row={open.row} onClose={() => setOpen(null)} onDone={finished} onExists={(to) => setOpen({ kind: 'join', row: open.row, to })} />}
      {open?.kind === 'join' && <JoinQuestion row={open.row} to={open.to} onClose={() => setOpen(null)} onDone={finished} />}
      {open?.kind === 'merge' && <MergeDialog row={open.row} others={(rows ?? []).filter((row) => row.name !== open.row.name)} onClose={() => setOpen(null)} onDone={finished} />}
      {open?.kind === 'delete' && <DeleteQuestion row={open.row} onClose={() => setOpen(null)} onDone={finished} />}
    </div>
  )
}

/** "<k> Einträge in Listen, die du nur lesen kannst, behalten den Tag." (AC-8). */
function KeptHint({ row }: { row: TagRow }) {
  const { t } = useTranslation()
  if (!row.read_only) return null
  return (
    <p className="m-0 text-[13px] text-mist-500" data-testid="tag-kept">
      {t('tags.kept', { count: row.read_only })}
    </p>
  )
}

function failText(failure: unknown, t: (key: string) => string): string {
  return failure instanceof ApiError ? problemText(failure) : t('errors.network')
}

function RenameDialog({ row, onClose, onDone, onExists }: { row: TagRow; onClose: () => void; onDone: (done: Done) => void; onExists: (to: string) => void }) {
  const { t } = useTranslation()
  const [name, setName] = useState(row.name)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => field.current?.select(), [])
  const save = async () => {
    setBusy(true)
    setProblem('')
    try {
      onDone(await tagsApi.rename(row.name, name))
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'tag_exists') onExists(String(failure.values?.name ?? name.trim()))
      else setProblem(failText(failure, t))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog title={t('tags.renameTitle')} closeLabel={t('common.close')} onClose={onClose} testId="tag-rename-dialog">
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        <label className="flex flex-col gap-1 text-[13px] text-mist-400">
          {t('tags.name')}
          <input ref={field} className="nn-field" value={name} maxLength={200} onChange={(event) => setName(event.target.value)} data-testid="tag-rename-name" />
        </label>
        <KeptHint row={row} />
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500" data-testid="tag-problem">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button kind="secondary" icon="X" onClick={onClose} testId="tag-rename-cancel">
            {t('common.cancel')}
          </Button>
          <Button kind="primary" icon="Check" type="submit" busy={busy} disabled={!name.trim()} testId="tag-rename-save">
            {t('tags.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function JoinQuestion({ row, to, onClose, onDone }: { row: TagRow; to: string; onClose: () => void; onDone: (done: Done) => void }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  return (
    <ConfirmDialog
      title={t('tags.existsTitle', { name: to })}
      text={row.read_only ? t('tags.kept', { count: row.read_only }) : undefined}
      confirm={{ label: t('tags.join'), kind: 'primary', icon: Merge }}
      cancel={t('common.cancel')}
      closeLabel={t('common.close')}
      busy={busy}
      error={problem || undefined}
      onCancel={onClose}
      onConfirm={async () => {
        setBusy(true)
        try {
          onDone(await tagsApi.rename(row.name, to, true))
        } catch (failure) {
          setProblem(failText(failure, t))
        } finally {
          setBusy(false)
        }
      }}
      testId="tag-join-dialog"
    />
  )
}

function MergeDialog({ row, others, onClose, onDone }: { row: TagRow; others: TagRow[]; onClose: () => void; onDone: (done: Done) => void }) {
  const { t } = useTranslation()
  const [to, setTo] = useState(others[0]?.name ?? '')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const save = async () => {
    setBusy(true)
    setProblem('')
    try {
      onDone(await tagsApi.merge(row.name, to))
    } catch (failure) {
      setProblem(failText(failure, t))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog title={t('tags.mergeTitle', { name: row.name })} closeLabel={t('common.close')} onClose={onClose} testId="tag-merge-dialog">
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-[13px] text-mist-400">
          {t('tags.mergeWith')}
          <select className="nn-field" value={to} onChange={(event) => setTo(event.target.value)} data-testid="tag-merge-target">
            {others.map((other) => (
              <option key={other.name} value={other.name}>
                {other.name}
              </option>
            ))}
          </select>
        </label>
        <p className="m-0 text-[13px] text-mist-500">{t('tags.mergeText', { from: row.name, to })}</p>
        <KeptHint row={row} />
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500" data-testid="tag-problem">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button kind="secondary" icon="X" onClick={onClose} testId="tag-merge-cancel">
            {t('common.cancel')}
          </Button>
          <Button kind="primary" icon={Merge} busy={busy} disabled={!to} onClick={() => void save()} testId="tag-merge-save">
            {t('tags.join')}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

function DeleteQuestion({ row, onClose, onDone }: { row: TagRow; onClose: () => void; onDone: (done: Done) => void }) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const mine = row.count - row.read_only
  return (
    <ConfirmDialog
      title={t('tags.deleteTitle', { name: row.name, count: mine })}
      text={row.read_only ? `${t('tags.deleteText')} ${t('tags.kept', { count: row.read_only })}` : t('tags.deleteText')}
      confirm={{ label: t('tags.action.deleteGo'), kind: 'danger', icon: 'Trash2' }}
      cancel={t('common.cancel')}
      closeLabel={t('common.close')}
      busy={busy}
      error={problem || undefined}
      onCancel={onClose}
      onConfirm={async () => {
        setBusy(true)
        try {
          onDone(await tagsApi.remove(row.name))
        } catch (failure) {
          setProblem(failText(failure, t))
        } finally {
          setBusy(false)
        }
      }}
      testId="tag-delete-dialog"
    />
  )
}
