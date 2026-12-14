/**
 * The entries in the places MARK-2 left for them: under the head of a list (with "+ Link speichern" beside "Teilen",
 * never with "Lesen", EC-6), "Alle Einträge" (MARK-2 AC-11) and the deleted entries in the trash (AC-4: of the lists
 * one owns or may edit, whoever deleted them; with "Lesen" none).
 */
import { useCallback, useEffect, useState, type DragEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import type { ListRow, View } from '../lists/api'
import { useLists } from '../lists/store'
import { SharedNote } from '../talk/parts'
import { isShared } from '../talk/words'
import { formatDay } from '../vendor/nexui'
import { entriesApi, type TrashedEntry } from './api'
import { viaName } from './looks'
import { entriesChanged, useEntriesBeat } from './bus'
import { changeDisplay, useDisplay } from './display'
import { EntryList } from './EntryList'
import { openSaveDialog } from './saveState'
import { DisplayButton, ViewSwitch } from './views'

export function SaveButton({ list }: { list: ListRow | null }) {
  const { t } = useTranslation()
  if (list && list.level === 'read') return null
  return (
    <button type="button" className="nn-btn nn-btn-accent" onClick={() => openSaveDialog(list?.id ?? null)} data-testid="save-link">
      {t('entries.saveLink')}
    </button>
  )
}

export function ListEntries({ list, view }: { list: ListRow; view: View }) {
  const { t } = useTranslation()
  const shared = isShared(list)
  const [dragging, setDragging] = useState(false)
  // MARK-27 AC-1: files dropped on the open list open "Datei" with them; with "Lesen" nothing is taken.
  const takes = list.level !== 'read'
  const hasFiles = (event: DragEvent) => takes && event.dataTransfer.types.includes('Files')
  return (
    <div
      className="contents"
      onDragOver={(event) => {
        if (!hasFiles(event)) return
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false)
      }}
      onDrop={(event) => {
        if (!hasFiles(event)) return
        event.preventDefault()
        setDragging(false)
        if (event.dataTransfer.files.length) openSaveDialog(list.id, [...event.dataTransfer.files])
      }}
      data-testid="list-drop"
    >
      {dragging && (
        <p className="m-3 rounded-[10px] border border-dashed border-accent-500 bg-accent-wash px-4 py-3 text-center text-sm text-mist-100" data-testid="list-drop-hint">
          {t('files.dropOnList', { list: list.inbox ? t('lists.inbox') : list.name })}
        </p>
      )}
      <EntryList key={list.id} listId={list.id} view={view} searchable shared={shared} empty={list.level === 'read' ? t('entries.emptyRead') : t('entries.empty')} />
      {shared && <SharedNote />}
    </div>
  )
}

/** "Alle Einträge" in the account's own view (MARK-33 AC-3, rows by default), with "Darstellung …" as in a list. */
export function AllEntries() {
  const { t } = useTranslation()
  const { listing } = useLists()
  const { all_view: view } = useDisplay()
  return (
    <div className="flex min-h-full flex-col" data-testid="all-entries" data-view={view}>
      <header className="flex items-center gap-3 border-b border-ink-700 px-4 py-4 md:px-6">
        <div className="min-w-0 flex-1">
          <h1 className="m-0 text-lg font-semibold text-mist-100">{t('lists.sidebar.all')}</h1>
          <p className="m-0 text-[13px] text-mist-500">{t('lists.all.count', { count: listing?.all_entries ?? 0 })}</p>
        </div>
        <SaveButton list={null} />
      </header>
      <div className="flex items-center justify-end gap-2 px-4 pt-3 md:px-6">
        <ViewSwitch value={view} onChange={(next) => void changeDisplay({ all_view: next }).catch(() => undefined)} testId="all-view" />
        <DisplayButton view={view} />
      </div>
      <EntryList view={view} searchable={false} showList empty={t('entries.empty')} />
    </div>
  )
}

export function TrashEntries() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const beat = useEntriesBeat()
  const [rows, setRows] = useState<TrashedEntry[] | null>(null)
  const [problem, setProblem] = useState('')
  const load = useCallback(() => {
    entriesApi
      .trash()
      .then(setRows)
      .catch(() => setProblem(t('errors.network')))
  }, [t])
  useEffect(load, [load, beat])

  const restore = async (row: TrashedEntry) => {
    setProblem('')
    try {
      const back = await entriesApi.restore(row.id)
      entriesChanged()
      navigate(`/entries/${back.id}`)
    } catch (error) {
      setProblem(error instanceof ApiError && error.status > 0 ? errorText(error.code, error.values) : t('errors.network'))
      load()
    }
  }

  return (
    <section className="space-y-2" aria-labelledby="trash-entries" data-testid="trash-entries">
      <h2 id="trash-entries" className="m-0 text-[11px] font-semibold tracking-[0.07em] uppercase text-mist-500">
        {t('entries.trash.title')}
      </h2>
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500" data-testid="trash-entries-problem">
          {problem}
        </p>
      )}
      {rows !== null && rows.length === 0 && (
        <p className="m-0 text-sm text-mist-500" data-testid="trash-entries-empty">
          {t('entries.trash.none')}
        </p>
      )}
      {rows?.map((row) => (
        <div key={row.id} className="nn-card flex min-w-0 items-center gap-3 p-3" data-testid="trash-entry">
          <div className="min-w-0 flex-1">
            <p className="m-0 truncate text-sm font-medium text-mist-100">{row.title}</p>
            <p className="m-0 truncate text-[13px] text-mist-500">
              {[
                row.list.inbox ? t('lists.inbox') : row.list.name,
                row.deleted_via
                  ? t('entries.trash.by', { name: viaName(row.deleted_via, t) })
                  : row.deleted_by
                    ? t('entries.trash.by', { name: row.deleted_by.name })
                    : null,
                t('lists.trash.until', { day: formatDay(row.until, i18n.language) }),
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </div>
          <button type="button" className="nn-btn nn-btn-quiet shrink-0" onClick={() => void restore(row)} data-testid="trash-entry-restore">
            {t('lists.trash.restore')}
          </button>
        </div>
      ))}
    </section>
  )
}
