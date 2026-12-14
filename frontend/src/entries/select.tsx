/**
 * Several entries at once (MARK-19): "Auswählen" in the toolbar of a list, of "Alle Einträge" and of the search puts a
 * box before every row and on every tile; a click or the space bar picks instead of opening, Shift picks the stretch
 * from the last one (AC-2, EC-10). The bar at the foot says how many, takes "Alle auswählen" from the server (also the
 * entries not loaded yet, at most 1,000, AC-3) and runs "Verschieben …", "Tags …", "Symbol und Farbe …" (MARK-35
 * AC-6) and "In den Papierkorb" through `POST /api/entries/bulk` (AC-4 to AC-6); "Neu archivieren" opens the dialog of a job
 * (MARK-36 AC-2). The answer says what changed and what was skipped and
 * why (AC-8); the trash offers "Rückgängig" (AC-6). "Fertig", Escape or another page end it without a change (AC-9).
 */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import { FolderInput, Palette, Tag } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { Menu } from '../components/Menu'
import { problemText } from '../lib/errors'
import { listPathName } from '../lists/looks'
import { allLists } from '../lists/store'
import { Button, ConfirmDialog, Dialog, Segment, type IconLike } from '../vendor/nexui'
import type { Entry } from './api'
import { entriesChanged, newKey } from './bus'
import { RearchiveDialog } from '../rearchive/RearchiveDialog'
import { EntryLookDialog } from './look'
import { TagField } from './parts'
import { BULK_MOST, answerText, bulkApi, type AllIds, type Selection } from './selection'

/** "Auswählen" in the toolbar. */
export function SelectButton({ selection }: { selection: Selection }) {
  const { t } = useTranslation()
  if (selection.on) return null
  return (
    <button type="button" className="nn-btn nn-btn-ghost h-8 px-2.5 text-[13px]" onClick={selection.start} data-testid="entries-select">
      {t('entries.select.start')}
    </button>
  )
}

/** One row or tile while the selection is on: a box before it, and a click or the space bar picks instead of opening. */
export function Pickable({ selection, id, order, tile = false, children }: { selection: Selection; id: number; order: readonly number[]; tile?: boolean; children: ReactNode }) {
  const { t } = useTranslation()
  if (!selection.on) return <>{children}</>
  const chosen = selection.has(id)
  const take = (event: MouseEvent) => {
    event.preventDefault()
    event.stopPropagation()
    selection.pick(id, event.shiftKey, order)
  }
  // The middle button opens nothing either and counts nothing as read (MARK-34 EC-1, review B3).
  const middle = (event: MouseEvent) => {
    if (event.button !== 1) return
    event.preventDefault()
    event.stopPropagation()
  }
  const keys = (event: KeyboardEvent) => {
    if (event.key !== ' ' || event.target !== event.currentTarget) return
    event.preventDefault()
    selection.pick(id, event.shiftKey, order)
  }
  const box = (
    <span
      aria-hidden
      className={
        'flex h-5 w-5 shrink-0 items-center justify-center rounded-[5px] border text-[12px] font-bold ' +
        (chosen ? 'border-accent-500 bg-accent-500 text-white' : 'border-ink-600 bg-ink-900')
      }
      data-testid="entry-pick-box"
    >
      {chosen ? '✓' : ''}
    </span>
  )
  return (
    <div
      role="checkbox"
      aria-checked={chosen}
      aria-label={t('entries.select.pick')}
      tabIndex={0}
      className={(tile ? 'relative ' : 'flex items-center gap-1 pl-3 ') + 'cursor-pointer rounded-[10px] outline-offset-2 ' + (chosen ? 'bg-accent-wash' : '')}
      onClickCapture={take}
      onAuxClickCapture={middle}
      onKeyDown={keys}
      data-testid="entry-pick"
      data-id={id}
      data-chosen={chosen || undefined}
    >
      {tile ? <span className="absolute left-2.5 top-2.5 z-10">{box}</span> : box}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

type Open = null | 'move' | 'tags' | 'look' | 'archive' | 'trash' | 'more'

/** The server's refusal in words; without an answer "Keine Verbindung. Nichts geändert." (EC-6). */
function failText(failure: unknown, t: (key: string) => string): string {
  return failure instanceof ApiError ? problemText(failure) : t('entries.select.offline')
}

/** The bar at the foot while the selection is on (AC-1, AC-10, EC-8). */
export function SelectBar({ selection, entries, allIds }: { selection: Selection; entries: readonly Entry[]; allIds: () => Promise<AllIds> }) {
  const { t, i18n } = useTranslation()
  const [open, setOpen] = useState<Open>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<{ text: string; undo?: number[] } | null>(null)
  const [limit, setLimit] = useState(false)
  const [problem, setProblem] = useState('')
  const more = useRef<HTMLButtonElement>(null)
  const count = selection.ids.size
  const levels = useMemo(() => new Map(entries.map((entry) => [entry.id, entry.level])), [entries])
  // Read only: every chosen entry the page knows is "Lesen" (AC-10); ones it has not loaded count as maybe.
  const readOnly = count > 0 && [...selection.ids].every((id) => levels.get(id) === 'read')
  const locked = busy || count === 0 || readOnly

  useEffect(() => {
    if (!selection.on || open) return
    const away = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') selection.stop()
    }
    window.addEventListener('keydown', away)
    return () => window.removeEventListener('keydown', away)
  }, [selection, open])

  useEffect(() => {
    if (selection.on) {
      setNotice(null)
      setLimit(false)
      setProblem('')
    }
  }, [selection.on])

  const takeAll = async () => {
    setProblem('')
    try {
      const found = await allIds()
      selection.setAll(found.ids)
      setLimit(found.more)
    } catch (failure) {
      setProblem(failure instanceof ApiError ? problemText(failure) : t('errors.network'))
    }
  }

  const run = async (body: Parameters<typeof bulkApi.run>[0]) => {
    setBusy(true)
    setProblem('')
    try {
      const answer = await bulkApi.run(body)
      setOpen(null)
      selection.stop()
      setNotice({ text: answerText(answer, t), undo: answer.action === 'trash' && answer.done ? answer.ids : undefined })
      entriesChanged()
    } catch (failure) {
      // Nothing changed: the server answers each entry wholly or not at all (EC-6).
      setProblem(failText(failure, t))
    } finally {
      setBusy(false)
    }
  }
  const ids = () => [...selection.ids]

  const undo = async (back: number[]) => {
    setBusy(true)
    try {
      const answer = await bulkApi.run({ action: 'restore', ids: back, key: newKey() })
      setNotice({ text: answerText(answer, t) })
      entriesChanged()
    } catch (failure) {
      setNotice({ text: failText(failure, t) })
    } finally {
      setBusy(false)
    }
  }

  if (!selection.on)
    return notice ? (
      <div className="sticky bottom-0 z-20 flex flex-wrap items-center gap-3 rounded-[12px] border border-ink-700 bg-ink-900 px-4 py-2.5 text-sm shadow-lg" role="status" data-testid="bulk-notice">
        <span className="min-w-0 flex-1">{notice.text}</span>
        {notice.undo && (
          <Button kind="secondary" size="sm" icon="Undo2" busy={busy} onClick={() => void undo(notice.undo!)} testId="bulk-undo">
            {t('entries.select.undo')}
          </Button>
        )}
        <button type="button" className="nn-btn nn-btn-ghost h-8 w-8 px-0" aria-label={t('common.close')} onClick={() => setNotice(null)} data-testid="bulk-notice-close">
          ×
        </button>
      </div>
    ) : null

  const actions: { key: Exclude<Open, null | 'more'>; label: string; icon: IconLike; danger?: boolean }[] = [
    { key: 'move', label: t('entries.select.move'), icon: FolderInput },
    { key: 'tags', label: t('entries.select.tags'), icon: Tag },
    { key: 'look', label: t('entries.select.look'), icon: Palette },
    { key: 'archive', label: t('entries.select.archive'), icon: 'Archive' },
    { key: 'trash', label: t('entries.select.trash'), icon: 'Trash2', danger: true },
  ]
  const act = (key: (typeof actions)[number]['key']) => setOpen(key)

  return (
    <div className="sticky bottom-0 z-20 flex flex-col gap-1.5 rounded-[12px] border border-ink-700 bg-ink-900 px-3 py-2.5 shadow-lg" role="toolbar" aria-label={t('entries.select.bar')} data-testid="bulk-bar">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-mist-100" aria-live="polite" data-testid="bulk-count">
          {t('entries.select.count', { count })}
        </span>
        <button type="button" className="nn-btn nn-btn-ghost h-8 px-2.5 text-[13px]" onClick={() => void takeAll()} data-testid="bulk-all">
          {t('entries.select.all')}
        </button>
        <div className="flex-1" />
        {actions.map((action, index) => (
          <span key={action.key} className={index < 2 ? '' : 'max-md:hidden'}>
            <Button kind={action.danger ? 'danger' : 'secondary'} size="sm" icon={action.icon} disabled={locked} onClick={() => act(action.key)} testId={`bulk-${action.key}`}>
              {action.label}
            </Button>
          </span>
        ))}
        {/* On a phone the actions without room lie behind "…" (EC-8). */}
        <button
          ref={more}
          type="button"
          className="nn-btn nn-btn-ghost h-8 w-8 px-0 md:hidden"
          aria-label={t('entries.select.more')}
          aria-haspopup="menu"
          disabled={locked}
          onClick={() => setOpen('more')}
          data-testid="bulk-more"
        >
          …
        </button>
        <Button kind="primary" size="sm" icon="Check" onClick={selection.stop} testId="bulk-done">
          {t('entries.select.done')}
        </Button>
      </div>
      {readOnly && (
        <p className="m-0 text-[13px] text-mist-500" data-testid="bulk-read-only">
          {t('entries.select.readOnly')}
        </p>
      )}
      {limit && (
        <p className="m-0 text-[13px] text-mist-500" data-testid="bulk-limit">
          {t('entries.select.limit', { most: BULK_MOST.toLocaleString(i18n.language) })}
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500" data-testid="bulk-problem">
          {problem}
        </p>
      )}
      {open === 'more' && more.current && (
        <Menu anchor={more.current} label={t('entries.select.more')} onClose={() => setOpen(null)} testId="bulk-more-menu">
          {actions.slice(2).map((action) => (
            <button
              key={action.key}
              type="button"
              role="menuitem"
              className={'nn-menu-item ' + (action.danger ? 'text-bad-500' : '')}
              onClick={() => {
                setOpen(null)
                act(action.key)
              }}
              data-testid={`bulk-more-${action.key}`}
            >
              {action.label}
            </button>
          ))}
        </Menu>
      )}
      {open === 'move' && <MoveDialog count={count} busy={busy} problem={problem} onClose={() => setOpen(null)} onMove={(target, key) => void run({ action: 'move', ids: ids(), target, key })} />}
      {open === 'tags' && <TagsDialog count={count} busy={busy} problem={problem} onClose={() => setOpen(null)} onSet={(tags, mode, key) => void run({ action: 'tags', ids: ids(), tags, mode, key })} />}
      {open === 'archive' && (
        // MARK-36 AC-2: "Neu archivieren" is a job, with the dialog of "Archivkopien neu anlegen".
        <RearchiveDialog
          scope={{ kind: 'selection', ids: ids() }}
          onClose={() => setOpen(null)}
          onStarted={() => {
            setOpen(null)
            selection.stop()
          }}
        />
      )}
      {open === 'look' && <LookDialog count={count} busy={busy} problem={problem} onClose={() => setOpen(null)} onSet={(look, key) => void run({ action: 'look', ids: ids(), ...look, key })} />}
      {open === 'trash' && (
        <TrashQuestion count={count} busy={busy} problem={problem} onCancel={() => setOpen(null)} onConfirm={(key) => void run({ action: 'trash', ids: ids(), key })} />
      )}
    </div>
  )
}

function MoveDialog({ count, busy, problem, onClose, onMove }: { count: number; busy: boolean; problem: string; onClose: () => void; onMove: (target: number, key: string) => void }) {
  const { t } = useTranslation()
  // One key for the dialog: a second click is the same action (EC-5).
  const [key] = useState(newKey)
  // Own lists and those shared with "Bearbeiten" (AC-4, as MARK-3).
  const targets = allLists().filter((list) => list.level === 'owner' || list.level === 'edit')
  const [target, setTarget] = useState<number | null>(targets[0]?.id ?? null)
  return (
    <Dialog title={t('entries.select.moveTitle', { count })} closeLabel={t('common.close')} onClose={onClose} testId="bulk-move-dialog">
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-[13px] text-mist-400">
          {t('entries.select.moveTo')}
          <select className="nn-field" value={target ?? ''} onChange={(event) => setTarget(Number(event.target.value))} data-testid="bulk-move-target">
            {targets.map((list) => (
              <option key={list.id} value={list.id}>
                {listPathName(list, t)}
              </option>
            ))}
          </select>
        </label>
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button kind="secondary" icon="X" onClick={onClose} testId="bulk-move-cancel">
            {t('common.cancel')}
          </Button>
          <Button kind="primary" icon={FolderInput} busy={busy} disabled={target === null} onClick={() => target !== null && onMove(target, key)} testId="bulk-move-save">
            {t('entries.select.moveGo')}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

function TagsDialog({ count, busy, problem, onClose, onSet }: { count: number; busy: boolean; problem: string; onClose: () => void; onSet: (tags: string[], mode: 'add' | 'replace', key: string) => void }) {
  const { t } = useTranslation()
  const [key] = useState(newKey)
  const [tags, setTags] = useState<string[]>([])
  const [mode, setMode] = useState<'add' | 'replace'>('add')
  return (
    <Dialog title={t('entries.select.tagsTitle', { count })} closeLabel={t('common.close')} onClose={onClose} testId="bulk-tags-dialog">
      <div className="flex flex-col gap-3">
        <Segment
          label={t('entries.select.tagsMode')}
          value={mode}
          onChange={setMode}
          options={[
            { value: 'add', label: t('entries.select.add') },
            { value: 'replace', label: t('entries.select.replace') },
          ]}
          testId="bulk-tags-mode"
        />
        <TagField value={tags} onChange={setTags} placeholder={t('entries.save.addTag')} />
        {mode === 'replace' && tags.length === 0 && (
          <p className="m-0 text-[13px] text-mist-500" data-testid="bulk-tags-clear">
            {t('entries.select.clearAll')}
          </p>
        )}
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button kind="secondary" icon="X" onClick={onClose} testId="bulk-tags-cancel">
            {t('common.cancel')}
          </Button>
          <Button kind="primary" icon="Check" busy={busy} disabled={mode === 'add' && tags.length === 0} onClick={() => onSet(tags, mode, key)} testId="bulk-tags-save">
            {t('entries.select.apply')}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

/** MARK-35 AC-6: the kit's dialog for all chosen entries, starting from nothing; both values go to every entry. */
function LookDialog({ count, busy, problem, onClose, onSet }: { count: number; busy: boolean; problem: string; onClose: () => void; onSet: (look: { color: string; symbol: string }, key: string) => void }) {
  const { t } = useTranslation()
  // One key for the dialog: a second click is the same action (EC-5).
  const [key] = useState(newKey)
  return (
    <EntryLookDialog
      value={{ color: '', symbol: '' }}
      name={t('entries.select.lookName', { count })}
      busy={busy}
      problem={problem}
      onSave={(look) => onSet(look, key)}
      onClose={onClose}
      testId="bulk-look-dialog"
    />
  )
}

function TrashQuestion({ count, busy, problem, onCancel, onConfirm }: { count: number; busy: boolean; problem: string; onCancel: () => void; onConfirm: (key: string) => void }) {
  const { t } = useTranslation()
  // One key for the dialog: a second click is the same action (EC-5).
  const [key] = useState(newKey)
  return (
    <ConfirmDialog
      title={t('entries.select.trashTitle', { count })}
      text={t('entries.select.trashText')}
      confirm={{ label: t('entries.select.trash'), kind: 'danger', icon: 'Trash2' }}
      cancel={t('common.cancel')}
      closeLabel={t('common.close')}
      onConfirm={() => onConfirm(key)}
      onCancel={onCancel}
      busy={busy}
      error={problem || undefined}
      testId="bulk-trash-dialog"
    />
  )
}
