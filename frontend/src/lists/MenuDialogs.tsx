/**
 * The small dialogs of a list's menu in the sidebar (MARK-2 AC-14, AC-15), as nexnotes has them for its folders:
 * "Liste umbenennen" (the name alone) and "Symbol und Farbe" (the kit's `SymbolColorDialog`, as nexnotes' `StyleDialog`;
 * finding T9). Both store through the same call as "Liste bearbeiten" › "Allgemein"
 * (`listsApi.change`), only what changed, nothing before "Speichern"; the owner's alone (EC-3, the server says so too).
 * "Verschieben nach …" (MARK-22 AC-4) is nexnotes' `MoveDialog` for a folder: a search, "Oberste Ebene" and the own
 * lists as a tree (the list itself and the lists below it greyed, as a too deep place), arrows and Enter without a mouse.
 */
import { Search } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { errorText } from '../lib/errors'
import { listsApi, type ListChange, type ListRow } from './api'
import { useAccountId } from '../state/auth'
import { SymbolColorDialog } from '../vendor/nexui'
import { listName, listPathName } from './looks'
import { colorChoices, fallbackOf, lookOf, recentColorsKey } from './palette'
import { ListMark } from './parts'
import { hangList } from './hang'
import { keepList, markGone, useLists } from './store'
import { branchOf, DEPTH_MOST, heightOf, levelOf, treeRows } from './tree'

const NAME_MAX = 200

function Problem({ text }: { text: string }) {
  if (!text) return null
  return (
    <p role="alert" className="m-0 rounded-[9px] border border-bad-500/40 bg-bad-500/10 px-3 py-2 text-sm text-mist-100" data-testid="list-dialog-problem">
      {text}
    </p>
  )
}

/** Stores a change of the list and closes; nothing changed closes at once. A list gone meanwhile says so (EC-8). */
function useChange(list: ListRow, onClose: () => void) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const save = async (change: ListChange) => {
    if (busy) return
    if (Object.keys(change).length === 0) return onClose()
    setBusy(true)
    setProblem('')
    try {
      keepList(await listsApi.change(list.id, change))
      onClose()
    } catch (error) {
      if (error instanceof ApiError && error.code === 'list_gone') markGone(list.id)
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      setBusy(false)
    }
  }
  return { busy, problem, save }
}

function SaveButton({ busy, ready = true, testId }: { busy: boolean; ready?: boolean; testId: string }) {
  const { t } = useTranslation()
  return (
    <button type="submit" className="nn-btn nn-btn-accent" disabled={busy || !ready} data-testid={`${testId}-save`}>
      {t('lists.edit.save')}
    </button>
  )
}

/** "Liste umbenennen": blanks at the ends go, an empty name cannot be stored (EC-1). */
export function RenameListDialog({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t } = useTranslation()
  const [name, setName] = useState(list.name)
  const { busy, problem, save } = useChange(list, onClose)
  const trimmed = name.trim()
  return (
    <Dialog title={t('lists.rename.title')} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (trimmed) void save(trimmed === list.name ? {} : { name: trimmed })
        }}
        data-testid="list-rename"
      >
        <input
          className="nn-field w-full"
          value={name}
          maxLength={NAME_MAX}
          aria-label={t('lists.dialog.name')}
          onChange={(event) => setName(event.target.value)}
          onFocus={(event) => event.target.select()}
          data-testid="list-rename-name"
        />
        <Problem text={problem} />
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="list-rename-cancel">
            {t('common.cancel')}
          </button>
          <SaveButton busy={busy} ready={trimmed !== ''} testId="list-rename" />
        </div>
      </form>
    </Dialog>
  )
}

/** "Symbol und Farbe" (finding T9): the kit's dialog as nexnotes' `StyleDialog` for its folders, with the twelve colours
 *  of the palette, "Keine Farbe", the own colours this browser used last for the account, any own `#rrggbb` and every
 *  symbol of the catalogue with its search and groups. Nothing is stored before "Speichern", and only what changed. */
export function ListLookDialog({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t } = useTranslation()
  const account = useAccountId()
  const { busy, problem, save } = useChange(list, onClose)
  const start = lookOf(list)
  return (
    <SymbolColorDialog
      value={start}
      colors={colorChoices(t)}
      none
      recentKey={recentColorsKey(account)}
      title={t('lists.look.title')}
      name={listName(list, t)}
      fallback={fallbackOf(list)}
      busy={busy}
      error={problem || undefined}
      onSave={({ symbol, color }) => {
        const change: ListChange = {}
        if (symbol !== start.symbol) change.symbol = symbol
        if (color !== start.color) change.color = color
        void save(change)
      }}
      onClose={onClose}
      testId="list-look"
    />
  )
}

type Target = { id: number | null; name: string; depth: number; list?: ListRow; off?: string; hint?: string }

/** "Verschieben nach …" (MARK-22 AC-4, EC-1, EC-2): where the list goes; "Verschieben" hangs it there, last. */
export function MoveListDialog({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t } = useTranslation()
  const { listing } = useLists()
  const [query, setQuery] = useState('')
  const [chosen, setChosen] = useState<number | null | undefined>(undefined)
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const rows = useMemo(() => listing?.own ?? [], [listing])
  const here = list.parent_id != null && rows.some((row) => row.id === list.parent_id) ? list.parent_id : null

  const targets = useMemo<Target[]>(() => {
    const inside = branchOf(rows, list.id)
    const height = heightOf(rows, list.id)
    const all: Target[] = [{ id: null, name: t('lists.move.top'), depth: 0, hint: here === null ? t('lists.move.here') : undefined }]
    for (const { list: row, depth } of treeRows(rows, null)) {
      // Without the list itself, its sublists and the inbox (AC-4).
      if (row.inbox || row.id === list.id || inside.has(row.id)) continue
      const entry: Target = { id: row.id, name: row.name, depth, list: row }
      if (levelOf(rows, row.id) + height > DEPTH_MOST) entry.off = t('lists.move.deep')
      else if (row.id === here) entry.hint = t('lists.move.here')
      all.push(entry)
    }
    const needle = query.trim().toLocaleLowerCase()
    if (!needle) return all
    // A match shows with the lists above it, so that two lists of the same name can be told apart.
    const keep = new Set<number | null>()
    const byId = new Map(rows.map((row) => [row.id, row]))
    for (const entry of all) {
      if (!entry.name.toLocaleLowerCase().includes(needle)) continue
      keep.add(entry.id)
      let parent = entry.list?.parent_id ?? null
      while (parent != null && byId.has(parent) && !keep.has(parent)) {
        keep.add(parent)
        parent = byId.get(parent)?.parent_id ?? null
      }
    }
    return all.filter((entry) => keep.has(entry.id))
  }, [rows, list.id, here, query, t])

  const usable = targets.filter((entry) => !entry.off)
  const picked = chosen === undefined ? undefined : usable.find((entry) => entry.id === chosen)

  const step = (by: number) => {
    if (!usable.length) return
    const at = usable.findIndex((entry) => entry.id === chosen)
    const next = usable[Math.max(0, Math.min(usable.length - 1, at < 0 ? (by > 0 ? 0 : usable.length - 1) : at + by))]
    setChosen(next.id)
    box.current?.querySelector(`[data-target="${next.id ?? 'top'}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }

  const move = async () => {
    if (!picked || busy) return
    if (picked.id === here) return onClose()
    setBusy(true)
    if (await hangList(list.id, { parent: picked.id, before: null }, t('errors.network'))) onClose()
    else setBusy(false)
  }

  return (
    <Dialog title={t('lists.move.title', { name: listName(list, t) })} onClose={onClose} medium>
      <div className="space-y-3" data-testid="list-move">
        <label className="flex h-10 items-center gap-2 rounded-[9px] border border-ink-700 bg-ink-900 px-3 focus-within:border-accent-700">
          <Search aria-hidden className="h-4 w-4 text-mist-500" />
          <input
            className="min-w-0 flex-1 bg-transparent text-sm text-mist-100 outline-none placeholder:text-mist-600"
            placeholder={t('lists.move.search')}
            aria-label={t('lists.move.search')}
            aria-controls="list-move-targets"
            aria-activedescendant={picked ? `list-target-${picked.id ?? 'top'}` : undefined}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown') step(1)
              else if (event.key === 'ArrowUp') step(-1)
              else if (event.key === 'Enter') void move()
              else return
              event.preventDefault()
            }}
            data-testid="list-move-search"
          />
        </label>
        <div ref={box} id="list-move-targets" role="listbox" aria-label={t('lists.move.targets')} className="nn-scroll max-h-80 space-y-0.5 overflow-y-auto">
          {targets.map((entry) => {
            const on = picked !== undefined && entry.id === picked.id
            return (
              <div
                key={entry.id ?? 'top'}
                id={`list-target-${entry.id ?? 'top'}`}
                data-target={entry.id ?? 'top'}
                role="option"
                aria-selected={on}
                aria-disabled={entry.off ? true : undefined}
                title={entry.list ? listPathName(entry.list, t) : entry.name}
                onClick={() => !entry.off && setChosen(entry.id)}
                onDoubleClick={() => !entry.off && void move()}
                className={
                  'flex h-9 cursor-pointer items-center justify-between gap-2 rounded-lg pr-2.5 text-sm ' +
                  (entry.off ? 'cursor-not-allowed text-mist-600' : on ? 'nn-chosen' : 'text-mist-100 hover:bg-ink-800')
                }
                style={{ paddingLeft: 10 + Math.min(entry.depth, 5) * 18 }}
                data-testid="list-move-target"
              >
                <span className={'flex min-w-0 items-center gap-2 ' + (entry.off ? 'opacity-50' : '')}>
                  {entry.list ? <ListMark list={entry.list} /> : <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-[3px] bg-mist-500" />}
                  <span className="truncate">{entry.name}</span>
                </span>
                <span className="shrink-0 text-xs text-mist-500">{entry.off ?? entry.hint ?? ''}</span>
              </div>
            )
          })}
          {targets.length === 0 && <p className="m-0 px-2 py-3 text-sm text-mist-500">{t('lists.move.none')}</p>}
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="list-move-cancel">
            {t('common.cancel')}
          </button>
          <button type="button" className="nn-btn nn-btn-accent" disabled={!picked || busy} onClick={() => void move()} data-testid="list-move-save">
            {t('lists.move.confirm')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}
