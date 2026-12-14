/**
 * The details of an entry (drawing S-Eintrag, MARK-3 AC-6, AC-11, AC-13): "‹ Name der Liste", the title with its marks,
 * the address with ↗, "Steht auch in X" (AC-11), the last change with its time, "Verschieben …" (owner of the list),
 * the menu "…" and "Seite öffnen"; beside it note, tags with "+ Tag", the list and "Hinzugefügt von Name, Datum
 * Uhrzeit". With "Lesen" nothing can be changed, copying into an own list stays (EC-6). Versions, screenshot and
 * watcher box dock on from MARK-4, MARK-5, MARK-7 (`ENTRY_SLOTS`). An entry gone meanwhile says so (EC-12).
 */
import { MoreHorizontal } from 'lucide-react'
import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { useBackClick } from '../click/back'

import { ApiError } from '../api/client'
import { Menu } from '../components/Menu'
import { errorText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { useAccountId } from '../state/auth'
import { formatMoment } from '../vendor/nexui'
import { entriesApi, FILE_ACCEPT, FILE_MOST, openOf, PICTURE_ACCEPT, PREVIEW_MOST, type EntryChange, type EntryDetail } from './api'
import { entriesChanged, useEntriesBeat } from './bus'
import { DeleteEntryDialog, MoveDialog, TitleDialog } from './EntryDialogs'
import { addedLine, viaName } from './looks'
import { EntryMark } from './look'
import { FileKind, Marks, TagField } from './parts'
import { ENTRY_SLOTS } from './slots'

type Open = 'move' | 'copy' | 'title' | 'delete' | null

function Gone() {
  const { t } = useTranslation()
  return (
    <div className="mx-auto max-w-[560px] p-6 md:p-12" data-testid="entry-gone">
      <div className="nn-card space-y-3 p-5">
        <h1 className="m-0 text-base font-semibold text-mist-100">{t('entries.page.goneTitle')}</h1>
        <p className="m-0 text-sm text-mist-400">{t('entries.page.goneText')}</p>
        <Link to="/all" className="nn-btn nn-btn-quiet">
          {t('lists.gone.toAll')}
        </Link>
      </div>
    </div>
  )
}

function AlsoIn({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation()
  if (entry.also_in.length === 0) return null
  const [before, after] = t('entries.page.alsoIn', { lists: '\u0000' }).split('\u0000')
  return (
    <p className="m-0 text-xs text-mist-500" data-testid="entry-also-in">
      {before}
      {entry.also_in.map((other, index) => (
        <Fragment key={other.entry_id}>
          {index > 0 && ', '}
          <Link to={`/entries/${other.entry_id}`} className="text-accent-400 hover:underline">
            {other.list.inbox ? t('lists.inbox') : other.list.name}
          </Link>
        </Fragment>
      ))}
      {after}
    </p>
  )
}

export function EntryPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const id = Number(useParams().entryId)
  const beat = useEntriesBeat()
  const me = useAccountId()
  const [entry, setEntry] = useState<EntryDetail | null>(null)
  const [gone, setGone] = useState(false)
  const [failed, setFailed] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const [open, setOpen] = useState<Open>(null)
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [sending, setSending] = useState(false)
  const versionInput = useRef<HTMLInputElement>(null)
  // Opened from its list by a click (MARK-34 AC-4): back to the same place of it.
  const backToList = useBackClick(entry ? `/lists/${entry.list.id}` : '')
  const pictureInput = useRef<HTMLInputElement>(null)
  useTitle(entry?.title ?? null)

  // The first load of an entry opens it (what is new there is seen); later loads only refresh it.
  const opened = useRef<number | null>(null)
  const load = useCallback(() => {
    const first = opened.current !== id
    opened.current = id
    entriesApi
      .get(id, first)
      .then((found) => {
        setEntry(found)
        setGone(false)
      })
      .catch((error) => {
        if (error instanceof ApiError && (error.code === 'entry_gone' || error.code === 'not_found')) setGone(true)
        else setFailed(true)
      })
  }, [id])
  useEffect(load, [load, beat])

  if (gone) return <Gone />
  if (!entry) return failed ? <p className="p-6 text-sm text-mist-500">{t('errors.network')}</p> : null

  const editable = entry.level === 'owner' || entry.level === 'edit'
  const change = async (body: EntryChange) => {
    setProblem('')
    try {
      // MARK-10 EC-13: sent with the state the page knew; changed meanwhile, the page shows the new state.
      setEntry(await entriesApi.change(entry.id, { ...body, seen: entry.updated_at }))
      entriesChanged()
    } catch (error) {
      if (error instanceof ApiError && error.code === 'entry_changed') {
        setNote(null)
        load()
        setProblem(errorText(error.code))
      } else if (error instanceof ApiError && (error.code === 'entry_gone' || error.code === 'not_found')) setGone(true)
      else setProblem(error instanceof ApiError && error.status > 0 ? errorText(error.code, error.values) : t('errors.network'))
    }
  }
  // MARK-27 AC-5, AC-6: a file as the newest version, an own picture, the page's picture back.
  const send = async (call: () => Promise<EntryDetail>) => {
    setProblem('')
    setSending(true)
    try {
      setEntry(await call())
      entriesChanged()
    } catch (error) {
      if (error instanceof ApiError && (error.code === 'entry_gone' || error.code === 'not_found')) setGone(true)
      else setProblem(error instanceof ApiError && error.status > 0 ? errorText(error.code, error.values) : t('files.lost'))
    } finally {
      setSending(false)
    }
  }
  const picked = (input: HTMLInputElement | null, most: number, call: (file: File) => Promise<EntryDetail>) => {
    const file = input?.files?.[0]
    if (input) input.value = ''
    if (!file) return
    if (file.size > most) setProblem(errorText('file_too_big', { most: most / 1024 / 1024 }))
    else void send(() => call(file))
  }
  const listLabel = entry.list.inbox ? t('lists.inbox') : entry.list.name
  const extra = ENTRY_SLOTS.menu.filter((item) => item.shown?.(entry) ?? true)

  return (
    <div className="mx-auto flex w-full max-w-[1100px] flex-col gap-4 px-4 py-5 md:px-9" data-testid="entry-page">
      <Link to={`/lists/${entry.list.id}`} onClick={backToList} className="self-start text-[13px] text-accent-400 hover:underline" data-testid="entry-back">
        ‹ {listLabel}
      </Link>
      {ENTRY_SLOTS.detailTop?.(entry)}
      <div className="flex flex-wrap items-start justify-between gap-3">
        {/* A basis of its own: on a phone the buttons wrap below instead of squeezing the title. */}
        <div className="flex min-w-0 flex-[1_1_20rem] flex-col gap-1.5">
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <h1 className="m-0 min-w-0 break-words text-2xl font-bold text-mist-100" data-testid="entry-page-title">
              {/* Inside the heading's line, so a long title wraps as before (MARK-35). */}
              <EntryMark entry={entry} size={22} className="mr-2 align-[-3px]" />
              {entry.title}
            </h1>
            <Marks entry={entry} />
          </div>
          {entry.file ? (
            <a href={entry.file.open} target="_blank" rel="noopener noreferrer" className="inline-flex min-w-0 items-center gap-1.5 break-all text-[13px] text-accent-400 hover:underline" data-testid="entry-file">
              <FileKind kind={entry.file.kind} />
              {entry.file.name} ↗
            </a>
          ) : (
            <a href={entry.url} target="_blank" rel="noopener noreferrer" className="min-w-0 break-all text-[13px] text-accent-400 hover:underline" data-testid="entry-url">
              {entry.url.replace(/^https?:\/\//i, '')} ↗
            </a>
          )}
          <AlsoIn entry={entry} />
          {entry.last_change && (
            <p className="m-0 break-words font-semibold text-accent-400" data-testid="entry-page-change">
              {entry.last_change}
              {entry.last_change_at ? ` · ${formatMoment(entry.last_change_at, i18n.language)}` : ''}
            </p>
          )}
          {entry.fetch_state === 'failed' && <p className="m-0 text-[13px] text-warn-500" data-testid="entry-no-answer">{t('entries.save.noAnswer')}</p>}
          {entry.fetch_state === 'local' && <p className="m-0 text-[13px] text-mist-500" data-testid="entry-local">{t('entries.local')}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {entry.level === 'owner' && (
            <button type="button" className="nn-btn nn-btn-quiet" onClick={() => setOpen('move')} data-testid="entry-move">
              {t('entries.page.move')}
            </button>
          )}
          <button type="button" className="nn-btn nn-btn-quiet w-10 px-0" aria-label={t('entries.page.more')} aria-haspopup="menu" aria-expanded={anchor !== null} onClick={(event) => setAnchor(anchor ? null : event.currentTarget)} data-testid="entry-more">
            <MoreHorizontal className="h-4 w-4" aria-hidden />
          </button>
          <input ref={versionInput} type="file" accept={FILE_ACCEPT} hidden onChange={(event) => picked(event.currentTarget, FILE_MOST, (file) => entriesApi.addVersion(entry.id, file))} data-testid="entry-version-input" />
          <input ref={pictureInput} type="file" accept={PICTURE_ACCEPT} hidden onChange={(event) => picked(event.currentTarget, PREVIEW_MOST, (file) => entriesApi.setPreview(entry.id, file))} data-testid="entry-picture-input" />
          <a href={openOf(entry)} target="_blank" rel="noopener noreferrer" className="nn-btn nn-btn-accent" data-testid="entry-open">
            {t('entries.page.open')}
          </a>
          {anchor && (
            <Menu anchor={anchor} onClose={() => setAnchor(null)} label={t('entries.page.more')} testId="entry-menu">
              {editable && (
                <button type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); setOpen('title') }} data-testid="entry-menu-title">
                  {t('entries.rename.title')}
                </button>
              )}
              <button type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); setOpen('copy') }} data-testid="entry-menu-copy">
                {t('entries.page.copy')}
              </button>
              {editable && (
                <button type="button" role="menuitem" className="nn-menu-item" disabled={sending} onClick={() => { setAnchor(null); versionInput.current?.click() }} data-testid="entry-menu-add-file">
                  {t('files.addVersion')}
                </button>
              )}
              {editable && (
                <button type="button" role="menuitem" className="nn-menu-item" disabled={sending} onClick={() => { setAnchor(null); pictureInput.current?.click() }} data-testid="entry-menu-own-picture">
                  {t('files.ownPicture')}
                </button>
              )}
              {editable && entry.preview_own && (
                <button type="button" role="menuitem" className="nn-menu-item" disabled={sending} onClick={() => { setAnchor(null); void send(() => entriesApi.pagePreview(entry.id)) }} data-testid="entry-menu-page-picture">
                  {t('files.pagePicture')}
                </button>
              )}
              {extra.map((item) => (
                <button key={item.key} type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); item.run(entry) }} data-testid={`entry-menu-${item.key}`}>
                  {item.label(entry)}
                </button>
              ))}
              {editable && (
                <button type="button" role="menuitem" className="nn-menu-item text-bad-500" onClick={() => { setAnchor(null); setOpen('delete') }} data-testid="entry-menu-delete">
                  {t('entries.remove.title')}
                </button>
              )}
            </Menu>
          )}
        </div>
      </div>
      {sending && (
        <p role="status" className="m-0 text-sm text-mist-500" data-testid="entry-sending">
          {t('files.sending')}
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500" data-testid="entry-problem">
          {problem}
        </p>
      )}

      <div className="flex flex-wrap items-start gap-5">
        {ENTRY_SLOTS.detailMain && <div className="flex min-w-0 flex-[3_1_420px] flex-col gap-4">{ENTRY_SLOTS.detailMain(entry)}</div>}
        <div className="flex min-w-0 flex-[2_1_300px] flex-col gap-4">
          {ENTRY_SLOTS.detailSide?.(entry)}
          <div className="nn-card flex flex-col gap-3 p-3.5">
            <label className="block text-[13px]">
              <span className="font-semibold text-mist-100">{t('entries.save.note')}</span>
              {editable ? (
                <textarea
                  className="nn-field mt-1.5 h-[70px] w-full resize-y py-2"
                  value={note ?? entry.note}
                  maxLength={20000}
                  onChange={(event) => setNote(event.target.value)}
                  onBlur={() => {
                    if (note !== null && note !== entry.note) void change({ note })
                    setNote(null)
                  }}
                  data-testid="entry-note"
                />
              ) : (
                <p className="m-0 mt-1.5 whitespace-pre-wrap break-words text-sm text-mist-300" data-testid="entry-note-read">
                  {entry.note}
                </p>
              )}
            </label>
            <div className="text-[13px]">
              <span className="font-semibold text-mist-100">{t('entries.save.tags')}</span>
              <div className="mt-1.5" data-testid="entry-page-tags">
                <TagField value={entry.tags} onChange={(tags) => void change({ tags })} placeholder={t('entries.page.addTag')} disabled={!editable} />
              </div>
            </div>
            <dl className="m-0 grid grid-cols-[110px_1fr] gap-y-1.5 border-t border-ink-700 pt-3 text-[13px]">
              <dt className="text-mist-500">{t('entries.save.list')}</dt>
              <dd className="m-0 min-w-0 truncate text-mist-100" data-testid="entry-page-list">
                {listLabel}
              </dd>
              <dt className="text-mist-500">{t('entries.page.added')}</dt>
              <dd className="m-0 min-w-0 text-mist-100" data-testid="entry-added">
                {addedLine(entry, t, i18n.language, me)}
              </dd>
              {entry.changed_via ? (
                <>
                  <dt className="text-mist-500">{t('mcp.changed')}</dt>
                  <dd className="m-0 min-w-0 text-mist-100" data-testid="entry-changed-via">
                    {`${viaName(entry.changed_via, t)} · ${formatMoment(entry.changed_via.at, i18n.language)}`}
                  </dd>
                </>
              ) : null}
              {entry.votes && entry.talk === undefined ? (
                <>
                  <dt className="text-mist-500">{t('entries.page.votes')}</dt>
                  <dd className="m-0 text-mist-100">{t('entries.row.votes', { count: entry.votes })}</dd>
                </>
              ) : null}
            </dl>
          </div>
          {ENTRY_SLOTS.detailAfter?.(entry)}
        </div>
      </div>

      {(open === 'move' || open === 'copy') && (
        <MoveDialog
          entry={entry}
          mode={open}
          onClose={() => setOpen(null)}
          onDone={(made) => {
            setOpen(null)
            if (open === 'copy') navigate(`/entries/${made.id}`)
            else setEntry(made)
          }}
        />
      )}
      {open === 'title' && (
        <TitleDialog
          entry={entry}
          onClose={() => setOpen(null)}
          onDone={(changed) => {
            setEntry(changed)
            setOpen(null)
          }}
        />
      )}
      {open === 'delete' && (
        <DeleteEntryDialog
          entry={entry}
          onClose={() => setOpen(null)}
          onDone={() => {
            navigate(`/lists/${entry.list.id}`)
            setOpen(null)
          }}
        />
      )}
    </div>
  )
}
