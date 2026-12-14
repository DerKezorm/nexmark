/**
 * "Link speichern" (drawing S-Speichern, MARK-3 AC-1): the address, what nexmark fetched from the page ("Von der Seite
 * geholt"), the list (own ones and shared ones one may edit, "(von Name)"), title, note, tags and the watcher line with
 * the list's default. Four states as drawn: normal; the page is already in the list (EC-2, with "Eintrag öffnen");
 * no web address (EC-1, "Speichern" stays off); the page does not answer (EC-4, saving still works). A click twice
 * saves once (EC-10, the dialog's key); a lost connection keeps every input and says so (EC-11). The tab "Datei"
 * (MARK-27 AC-1) takes PDFs, pictures and HTML files, dropped or chosen, one after another into the same list.
 */
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { errorText } from '../lib/errors'
import type { ListRow, WatchSpec } from '../lists/api'
import { listName, listPathName, watchShort } from '../lists/looks'
import { useLists } from '../lists/store'
import { formatDay } from '../vendor/nexui'
import { entriesApi, FILE_ACCEPT, FILE_MOST, type Duplicate, type Preview } from './api'
import { entriesChanged, newKey } from './bus'
import { TagField } from './parts'
import { closeSaveDialog, takeFiles, useSaveDialog } from './saveState'
import { ENTRY_SLOTS } from './slots'

const WAIT_MS = 600

function looksLikeAddress(text: string): boolean {
  return /^https?:\/\/[^\s/?#]+/i.test(text.trim())
}

export function SaveDialog({ listId, onClose }: { listId: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const { listing } = useLists()
  const editable: ListRow[] = listing ? [...listing.own, ...listing.shared.filter((list) => list.level === 'edit')] : []
  const fallback = editable.find((list) => list.inbox) ?? editable[0]
  const [chosen, setChosen] = useState<number>(listId || 0)
  const target = editable.find((list) => list.id === chosen) ?? (chosen ? undefined : fallback)
  const [url, setUrl] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [checking, setChecking] = useState(false)
  const [invalid, setInvalid] = useState(false)
  const [duplicate, setDuplicate] = useState<Duplicate | null>(null)
  const [title, setTitle] = useState('')
  const [note, setNote] = useState('')
  const [tags, setTags] = useState<string[]>([])
  const [watchers, setWatchers] = useState<WatchSpec[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [key] = useState(newKey)
  const [files, setFiles] = useState<File[]>(takeFiles)
  const [mode, setMode] = useState<'link' | 'file'>(files.length ? 'file' : 'link')
  const [failures, setFailures] = useState<{ name: string; text: string }[]>([])
  const [progress, setProgress] = useState<[number, number] | null>(null)
  const fileKeys = useRef(new Map<File, string>())
  const chooser = useRef<HTMLInputElement>(null)
  const asked = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const check = async (address: string, list: number | undefined) => {
    if (timer.current) clearTimeout(timer.current)
    const typed = address.trim()
    const mine = ++asked.current
    if (!typed) {
      setPreview(null)
      setInvalid(false)
      setDuplicate(null)
      return
    }
    if (!looksLikeAddress(typed)) {
      setPreview(null)
      setDuplicate(null)
      setInvalid(true)
      return
    }
    setChecking(true)
    try {
      const found = await entriesApi.preview(typed, list ?? null)
      if (mine !== asked.current) return
      setInvalid(false)
      setPreview(found)
      setDuplicate(found.duplicate)
    } catch (error) {
      if (mine !== asked.current) return
      if (error instanceof ApiError && error.code === 'not_web_address') {
        setInvalid(true)
        setPreview(null)
      }
    } finally {
      if (mine === asked.current) setChecking(false)
    }
  }

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
    },
    [],
  )

  const typed = (value: string) => {
    setUrl(value)
    setProblem('')
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => void check(value, target?.id), WAIT_MS)
  }

  const save = async () => {
    if (busy || invalid || !url.trim() || !target) return
    setBusy(true)
    setProblem('')
    try {
      await entriesApi.create({
        url: url.trim(),
        list_id: target.id,
        ...(title.trim() ? { title: title.trim() } : {}),
        note,
        tags,
        ...(watchers ? { watchers } : {}),
        key,
      })
      entriesChanged()
      onClose()
    } catch (error) {
      setBusy(false)
      if (error instanceof ApiError && error.code === 'duplicate') setDuplicate(error.values.entry as Duplicate)
      else if (error instanceof ApiError && error.code === 'not_web_address') setInvalid(true)
      else if (error instanceof ApiError && error.status > 0) setProblem(errorText(error.code, error.values))
      else setProblem(t('entries.save.lost'))
    }
  }

  const addFiles = (more: File[]) => {
    setFailures([])
    setProblem('')
    setFiles((now) => [...now, ...more.filter((file) => !now.includes(file))])
  }

  // MARK-27 AC-1: each file its own entry, one after another; what failed stays with its reason (EC-1, EC-2, EC-3).
  const saveFiles = async () => {
    if (busy || files.length === 0 || !target) return
    setBusy(true)
    setProblem('')
    setFailures([])
    const left: File[] = []
    const failed: { name: string; text: string }[] = []
    for (const [index, file] of files.entries()) {
      setProgress([index + 1, files.length])
      if (file.size > FILE_MOST) {
        left.push(file)
        failed.push({ name: file.name, text: errorText('file_too_big', { most: FILE_MOST / 1024 / 1024 }) })
        continue
      }
      if (!fileKeys.current.has(file)) fileKeys.current.set(file, newKey())
      try {
        await entriesApi.upload(file, { list_id: target.id, title: files.length === 1 ? title.trim() : '', note, tags, key: fileKeys.current.get(file) ?? '' })
      } catch (error) {
        left.push(file)
        failed.push({ name: file.name, text: error instanceof ApiError && error.status > 0 ? errorText(error.code, error.values) : t('files.lost') })
      }
    }
    setProgress(null)
    setBusy(false)
    if (left.length < files.length) entriesChanged()
    if (left.length === 0) onClose()
    else {
      setFiles(left)
      setFailures(failed)
    }
  }

  const defaults = target?.watch_defaults ?? []
  const shownWatchers = watchers ?? defaults
  const price = preview && ENTRY_SLOTS.foundPrice?.(preview, t, i18n.language)

  if (duplicate) {
    return (
      <Dialog title={t('entries.save.title')} onClose={onClose} medium>
        <div className="space-y-4" data-testid="save-duplicate">
          <label className="block text-sm">
            <span className="font-medium text-mist-100">{t('entries.save.url')}</span>
            <input className="nn-field mt-1 w-full" value={url} readOnly />
          </label>
          <p className="m-0 rounded-[10px] bg-accent-wash px-3 py-2.5 text-[13px] text-mist-100" data-testid="save-duplicate-text">
            {t('entries.save.duplicate', {
              list: duplicate.list_inbox ? t('lists.inbox') : duplicate.list_name,
              title: duplicate.title,
              name: duplicate.added_by?.name ?? t('entries.save.someone'),
              day: formatDay(duplicate.created_at, i18n.language),
            })}
          </p>
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="save-cancel">
              {t('common.cancel')}
            </button>
            <button
              type="button"
              className="nn-btn nn-btn-accent"
              onClick={() => {
                navigate(`/entries/${duplicate.id}`)
                onClose()
              }}
              data-testid="save-open-existing"
            >
              {t('entries.save.openExisting')}
            </button>
          </div>
        </div>
      </Dialog>
    )
  }

  return (
    <Dialog title={t('entries.save.title')} onClose={onClose} medium>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void (mode === 'file' ? saveFiles() : save())
        }}
        data-testid="save-dialog"
      >
        <div role="tablist" aria-label={t('files.tabs')} className="flex gap-1 rounded-[10px] bg-ink-800 p-1 text-sm">
          {(['link', 'file'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={mode === tab}
              className={'flex-1 rounded-[8px] px-3 py-1.5 font-medium ' + (mode === tab ? 'bg-ink-900 text-mist-100 shadow-sm' : 'text-mist-400 hover:text-mist-100')}
              onClick={() => {
                setMode(tab)
                setProblem('')
              }}
              data-testid={`save-tab-${tab}`}
            >
              {t(`files.tab.${tab}`)}
            </button>
          ))}
        </div>
        {mode === 'file' && (
          <div className="space-y-2" data-testid="save-files">
            <div
              className="flex flex-col items-center gap-2 rounded-[10px] border border-dashed border-ink-600 px-4 py-5 text-center text-[13px] text-mist-400"
              onDragOver={(event) => {
                if (event.dataTransfer.types.includes('Files')) event.preventDefault()
              }}
              onDrop={(event) => {
                event.preventDefault()
                addFiles([...event.dataTransfer.files])
              }}
              data-testid="save-drop"
            >
              <span>{t('files.drop')}</span>
              <button type="button" className="nn-btn nn-btn-quiet" onClick={() => chooser.current?.click()} data-testid="save-choose">
                {t('files.choose')}
              </button>
              <span className="text-xs text-mist-500">{t('files.kinds')}</span>
              <input
                ref={chooser}
                type="file"
                multiple
                accept={FILE_ACCEPT}
                hidden
                onChange={(event) => {
                  addFiles([...(event.currentTarget.files ?? [])])
                  event.currentTarget.value = ''
                }}
                data-testid="save-file-input"
              />
            </div>
            {files.length > 0 && (
              <ul className="m-0 list-none space-y-1 p-0" data-testid="save-file-list">
                {files.map((file) => {
                  const failure = failures.find((one) => one.name === file.name)
                  return (
                    <li key={`${file.name}-${file.size}-${file.lastModified}`} className="flex min-w-0 flex-col rounded-[8px] bg-ink-800 px-3 py-1.5 text-[13px]" data-testid="save-file">
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="min-w-0 flex-1 truncate text-mist-100">{file.name}</span>
                        <span className="shrink-0 text-xs text-mist-500">{t('files.size', { size: (file.size / 1024 / 1024).toLocaleString(i18n.language, { maximumFractionDigits: 1 }) })}</span>
                        <button type="button" className="shrink-0 text-mist-500 hover:text-mist-100" aria-label={t('files.remove', { name: file.name })} disabled={busy} onClick={() => setFiles((now) => now.filter((one) => one !== file))} data-testid="save-file-remove">
                          ×
                        </button>
                      </div>
                      {failure && (
                        <span role="alert" className="text-xs text-bad-500" data-testid="save-file-problem">
                          {failure.text}
                        </span>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
            {progress && (
              <p role="status" className="m-0 text-xs text-mist-500" data-testid="save-progress">
                {t('files.progress', { at: progress[0], of: progress[1] })}
              </p>
            )}
          </div>
        )}
        {mode === 'link' && (
        <>
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('entries.save.url')}</span>
          <input
            className={'nn-field mt-1 w-full' + (invalid ? ' border-bad-500' : '')}
            value={url}
            inputMode="url"
            aria-invalid={invalid}
            onChange={(event) => typed(event.target.value)}
            onBlur={() => void check(url, target?.id)}
            data-testid="save-url"
          />
        </label>
        {invalid && (
          <p className="m-0 text-[13px] text-bad-500" role="alert" data-testid="save-invalid">
            {t('errors.not_web_address')}
          </p>
        )}
        {!invalid && preview?.state === 'ok' && (
          <div className="flex min-w-0 items-center gap-3 rounded-[10px] bg-ink-800 px-3 py-2.5" data-testid="save-fetched">
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-xs text-mist-500">{t('entries.save.fetched')}</span>
              <span className="truncate font-semibold text-mist-100" data-testid="save-fetched-title">
                {preview.title || preview.host}
              </span>
              {price && <span className="text-xs text-mist-500">{price}</span>}
            </div>
          </div>
        )}
        {!invalid && preview?.state === 'failed' && (
          <p className="m-0 rounded-[10px] bg-warn-500/10 px-3 py-2.5 text-[13px] text-warn-500" data-testid="save-no-answer">
            {t('entries.save.noAnswer')}
          </p>
        )}
        {!invalid && preview?.state === 'local' && (
          <p className="m-0 rounded-[10px] bg-ink-800 px-3 py-2.5 text-[13px] text-mist-400" data-testid="save-local">
            {t('entries.local')}
          </p>
        )}
        {checking && !preview && <p className="m-0 text-xs text-mist-500">{t('entries.save.checking')}</p>}
        </>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block min-w-0 text-sm">
            <span className="font-medium text-mist-100">{t('entries.save.list')}</span>
            <select
              className="nn-field mt-1 w-full"
              value={target?.id ?? ''}
              onChange={(event) => {
                const next = Number(event.target.value)
                setChosen(next)
                setWatchers(null)
                if (url.trim()) void check(url, next)
              }}
              data-testid="save-list"
            >
              {editable.map((list) => (
                <option key={list.id} value={list.id}>
                  {list.level === 'owner' ? listPathName(list, t) : t('entries.save.sharedList', { list: list.name, name: list.owner?.name ?? '' })}
                </option>
              ))}
            </select>
          </label>
          <label className="block min-w-0 text-sm">
            <span className="font-medium text-mist-100">{t('entries.save.titleField')}</span>
            <input className="nn-field mt-1 w-full" value={title} maxLength={500} placeholder={mode === 'file' ? (files.length === 1 ? files[0].name.replace(/\.[^.]+$/, '') : '') : (preview?.title ?? '')} disabled={mode === 'file' && files.length > 1} onChange={(event) => setTitle(event.target.value)} data-testid="save-title" />
          </label>
        </div>
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('entries.save.note')}</span>
          <textarea className="nn-field mt-1 h-16 w-full resize-none py-2" value={note} maxLength={20000} onChange={(event) => setNote(event.target.value)} data-testid="save-note" />
        </label>
        <div className="text-sm">
          <span className="font-medium text-mist-100">{t('entries.save.tags')}</span>
          <div className="mt-1">
            <TagField value={tags} onChange={setTags} placeholder={t('entries.save.addTag')} />
          </div>
        </div>
        {target && mode === 'link' && (
          <div className="flex items-center justify-between gap-3 rounded-[10px] border border-ink-700 px-3 py-2.5" data-testid="save-watchers">
            <div className="flex min-w-0 flex-col gap-0.5 text-[13px]">
              <span className="font-semibold text-mist-100" data-testid="save-watch-line">
                {shownWatchers.length > 0 ? t('entries.save.watchers', { count: shownWatchers.length, what: shownWatchers.map((spec) => watchShort(spec, t)).join(', ') }) : t('entries.save.noWatcher')}
              </span>
              <span className="text-xs text-mist-500">{watchers ? t('entries.save.ownWatchers') : t('entries.save.listDefault', { list: listName(target, t) })}</span>
            </div>
            {ENTRY_SLOTS.adjustWatchers?.({ defaults, value: watchers, onChange: setWatchers })}
          </div>
        )}
        {problem && (
          <p role="alert" className="m-0 rounded-[9px] border border-bad-500/40 bg-bad-500/10 px-3 py-2 text-sm text-mist-100" data-testid="save-problem">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="save-cancel">
            {t('common.cancel')}
          </button>
          <button type="submit" className="nn-btn nn-btn-accent" disabled={busy || !target || (mode === 'file' ? files.length === 0 : invalid || !url.trim())} data-testid="save-go">
            {mode === 'file' ? t('files.go', { count: Math.max(files.length, 1) }) : t('entries.save.go')}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

/** The dialog over the shell while it is open (`SHELL_PARTS`). */
export function SavePart() {
  const open = useSaveDialog()
  return open === null ? null : <SaveDialog key={open.time} listId={open.listId} onClose={closeSaveDialog} />
}
