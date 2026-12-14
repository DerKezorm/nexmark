/**
 * The small dialogs of an entry (MARK-3): "Verschieben …" into another list one may edit, out of an own list only
 * (AC-3); "In eigene Liste kopieren …" (AC-14, also with "Lesen"); "Titel ändern" (AC-2, empty: the page's title);
 * "Löschen" into the trash for 30 days (AC-4).
 */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { errorText } from '../lib/errors'
import { listPathName } from '../lists/looks'
import { useLists } from '../lists/store'
import { formatDay } from '../vendor/nexui'
import { entriesApi, type Duplicate, type EntryDetail } from './api'
import { entriesChanged, newKey } from './bus'

function problemOf(error: unknown, t: (key: string, values?: Record<string, unknown>) => string, language: string): string {
  if (error instanceof ApiError && error.code === 'duplicate') {
    const found = error.values.entry as Duplicate
    return t('entries.save.duplicate', {
      list: found.list_inbox ? t('lists.inbox') : found.list_name,
      title: found.title,
      name: found.added_by?.name ?? t('entries.save.someone'),
      day: formatDay(found.created_at, language),
    })
  }
  return error instanceof ApiError && error.status > 0 ? errorText(error.code, error.values) : t('errors.network')
}

export function MoveDialog({ entry, mode, onDone, onClose }: { entry: EntryDetail; mode: 'move' | 'copy'; onDone: (made: EntryDetail) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const { listing } = useLists()
  // Copies go into own lists (AC-14); moving goes into any list one may edit (AC-3).
  const targets = listing ? [...listing.own, ...(mode === 'move' ? listing.shared.filter((list) => list.level === 'edit') : [])].filter((list) => list.id !== entry.list.id) : []
  const [chosen, setChosen] = useState<number | null>(null)
  const target = targets.find((list) => list.id === chosen) ?? targets[0]
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [key] = useState(newKey)

  const go = async () => {
    if (!target || busy) return
    setBusy(true)
    setProblem('')
    try {
      const made = mode === 'move' ? await entriesApi.move(entry.id, target.id) : await entriesApi.copy(entry.id, target.id, key)
      entriesChanged()
      onDone(made)
    } catch (error) {
      setProblem(problemOf(error, t, i18n.language))
      setBusy(false)
    }
  }

  return (
    <Dialog title={mode === 'move' ? t('entries.move.title') : t('entries.copy.title')} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void go()
        }}
        data-testid={mode === 'move' ? 'move-dialog' : 'copy-dialog'}
      >
        <p className="m-0 text-[13px] text-mist-500">{mode === 'move' ? t('entries.move.lead') : t('entries.copy.lead')}</p>
        {targets.length === 0 ? (
          <p className="m-0 text-sm text-mist-500" data-testid="move-no-target">
            {t('entries.move.none')}
          </p>
        ) : (
          <label className="block text-sm">
            <span className="font-medium text-mist-100">{t('entries.move.target')}</span>
            <select className="nn-field mt-1 w-full" value={target?.id ?? ''} onChange={(event) => setChosen(Number(event.target.value))} data-testid="move-target">
              {targets.map((list) => (
                <option key={list.id} value={list.id}>
                  {list.level === 'owner' ? listPathName(list, t) : t('entries.save.sharedList', { list: list.name, name: list.owner?.name ?? '' })}
                </option>
              ))}
            </select>
          </label>
        )}
        {problem && (
          <p role="alert" className="m-0 text-sm text-bad-500" data-testid="move-problem">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="nn-btn nn-btn-accent" disabled={busy || !target} data-testid="move-go">
            {mode === 'move' ? t('entries.move.go') : t('entries.copy.go')}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function TitleDialog({ entry, onDone, onClose }: { entry: EntryDetail; onDone: (changed: EntryDetail) => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const [title, setTitle] = useState(entry.own_title ?? '')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const go = async () => {
    setBusy(true)
    try {
      onDone(await entriesApi.change(entry.id, { title: title.trim() }))
      entriesChanged()
    } catch (error) {
      setProblem(problemOf(error, t, i18n.language))
      setBusy(false)
    }
  }
  return (
    <Dialog title={t('entries.rename.title')} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void go()
        }}
        data-testid="title-dialog"
      >
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('entries.save.titleField')}</span>
          <input className="nn-field mt-1 w-full" value={title} maxLength={500} placeholder={entry.page_title || entry.url} onChange={(event) => setTitle(event.target.value)} data-testid="title-input" />
        </label>
        <p className="m-0 text-[13px] text-mist-500">{t('entries.rename.hint')}</p>
        {problem && (
          <p role="alert" className="m-0 text-sm text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="nn-btn nn-btn-accent" disabled={busy} data-testid="title-go">
            {t('entries.rename.go')}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function DeleteEntryDialog({ entry, onDone, onClose }: { entry: EntryDetail; onDone: () => void; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const go = async () => {
    setBusy(true)
    try {
      await entriesApi.remove(entry.id)
      entriesChanged()
      onDone()
    } catch (error) {
      setProblem(problemOf(error, t, i18n.language))
      setBusy(false)
    }
  }
  return (
    <Dialog title={t('entries.remove.title')} onClose={onClose}>
      <div className="space-y-4" data-testid="delete-entry">
        <p className="m-0 break-words text-sm text-mist-300">{t('entries.remove.text', { title: entry.title })}</p>
        {problem && (
          <p role="alert" className="m-0 text-sm text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="button" className="nn-btn nn-btn-danger" disabled={busy} onClick={() => void go()} data-testid="delete-entry-confirm">
            {t('entries.remove.go')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}
