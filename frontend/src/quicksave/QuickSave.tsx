/**
 * "In nexmark speichern" (drawing H-Teilen, MARK-14 AC-2 to AC-4, AC-6): one page for the bookmarklet's small window
 * (`/save?url&title&via`) and the share target of the installed web app (`/share?title&text&url`). It stands outside the
 * shell (no sidebar, no bar): the address, the title, the list (used last, the inbox, own and shared ones one may edit,
 * "+ Neue"), the note and the watcher ("Keiner", "Wie die Liste: …", "Jede Änderung"); no area here (AC-4).
 *
 * Several links in a shared text: the first is chosen, the others are offered (EC-5). Without a link nothing is made
 * (EC-4). Without the server: "nexmark ist gerade nicht erreichbar" with "Nochmal", every input stays, nothing waits
 * to be sent later (EC-9). Twice "Sichern" saves once (EC-8, one key per page). A link already in the list opens that
 * entry (EC-6); one in another list is saved and names it (EC-7).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Logo } from '../components/Logo'
import { newKey } from '../entries/bus'
import { errorText } from '../lib/errors'
import { listsApi, type WatchSpec } from '../lists/api'
import { listPathName, watchShort } from '../lists/looks'
import { DEFAULT_SYMBOL } from '../lists/palette'
import { ListMark } from '../lists/parts'
import { refreshLists } from '../lists/store'
import { quicksaveApi, unreachable, type Choices, type QuickList, type Saved } from './api'
import { findLinks, wordsWithout } from './links'

type Via = 'popup' | 'tab' | 'here' | 'share'
type Watch = 'none' | 'list' | 'any'

const EVERY_CHANGE: WatchSpec[] = [{ kind: 'any', every: '6h' }]

/** The lists in the order of the choice: used last first, then the inbox, the own and the shared ones. */
function ordered(choices: Choices): QuickList[] {
  const recent = choices.recent.map((id) => choices.lists.find((list) => list.id === id)).filter((list): list is QuickList => Boolean(list))
  return [...recent, ...choices.lists.filter((list) => !recent.includes(list))]
}

export function QuickSavePage({ share = false }: { share?: boolean }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const via: Via = share ? 'share' : ((['popup', 'tab', 'here'] as const).find((value) => value === params.get('via')) ?? 'tab')
  const links = useMemo(() => findLinks(params.get('url'), params.get('text'), params.get('title')), [params])
  const title = useMemo(() => {
    const given = (params.get('title') ?? '').trim()
    if (given && !findLinks(given).includes(given)) return given
    return wordsWithout(params.get('text'), links)
  }, [params, links])

  const [choices, setChoices] = useState<Choices | null>(null)
  const [link, setLink] = useState(links[0] ?? '')
  const [listId, setListId] = useState<number | null>(null)
  const [watch, setWatch] = useState<Watch | null>(null)
  const [note, setNote] = useState('')
  const [naming, setNaming] = useState(false)
  const [newName, setNewName] = useState('')
  const [newKeyOfList] = useState(newKey)
  const [key] = useState(newKey)
  const [busy, setBusy] = useState(false)
  const [offline, setOffline] = useState(false)
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState<Saved | null>(null)

  const load = useCallback(async () => {
    setOffline(false)
    try {
      const found = await quicksaveApi.choices()
      setChoices(found)
      setListId((current) => current ?? ordered(found)[0]?.id ?? null)
    } catch (error) {
      if (unreachable(error)) setOffline(true)
      else setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('quicksave.offline'))
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  const lists = choices ? ordered(choices) : []
  const target = lists.find((list) => list.id === listId)
  const defaults = target?.watch_defaults ?? []
  // Without a choice of its own: the list's default, "Keiner" when the list has none (EC-10).
  const shownWatch: Watch = watch === 'list' && defaults.length === 0 ? 'none' : (watch ?? (defaults.length > 0 ? 'list' : 'none'))

  const finish = () => {
    if (via === 'popup' || via === 'tab') {
      window.close()
      // A window the browser does not let the page close stays: the page then shows the lists.
      setTimeout(() => navigate('/', { replace: true }), 300)
    } else if (via === 'here' && link) window.location.href = link
    else navigate('/', { replace: true })
  }

  const save = async () => {
    if (busy || !link || !target) return
    setBusy(true)
    setProblem('')
    setOffline(false)
    try {
      const answer = await quicksaveApi.save({
        url: link,
        list_id: target.id,
        ...(title ? { page_title: title } : {}),
        note,
        watchers: shownWatch === 'list' ? null : shownWatch === 'any' ? EVERY_CHANGE : [],
        key,
      })
      void refreshLists()
      if (answer.state === 'already') {
        navigate(`/entries/${answer.entry.id}`, { replace: true })
        return
      }
      setSaved(answer)
    } catch (error) {
      if (unreachable(error)) setOffline(true)
      else if (error instanceof ApiError) setProblem(errorText(error.code, error.values))
    } finally {
      setBusy(false)
    }
  }

  const makeList = async () => {
    const name = newName.trim()
    if (!name || busy) return
    setBusy(true)
    setProblem('')
    setOffline(false)
    try {
      const made = await listsApi.create({ name, color: '', symbol: DEFAULT_SYMBOL, watch_defaults: [], key: newKeyOfList })
      const found = await quicksaveApi.choices()
      setChoices(found)
      setListId(made.id)
      setWatch(null)
      setNaming(false)
      setNewName('')
      void refreshLists()
    } catch (error) {
      if (unreachable(error)) setOffline(true)
      else if (error instanceof ApiError) setProblem(errorText(error.code, error.values))
    } finally {
      setBusy(false)
    }
  }

  const shownName = (list: QuickList) => (list.owner ? t('quicksave.sharedList', { list: list.name, name: list.owner }) : listPathName(list, t))

  return (
    <div className="min-h-dvh bg-ink-950 px-4 py-5 text-mist-100 sm:py-10" data-testid="quicksave">
      <div className="mx-auto flex w-full max-w-md flex-col gap-4">
        <div className="flex items-center justify-between gap-3">
          <Logo size={24} withWordmark />
        </div>
        <h1 className="m-0 text-lg font-semibold">{t('quicksave.title')}</h1>

        {saved ? (
          <div className="flex flex-col gap-3" data-testid="quicksave-done">
            <p className="m-0 rounded-[10px] bg-accent-wash px-3 py-2.5 text-sm" role="status" data-testid="quicksave-done-text">
              {t('quicksave.done', { list: saved.entry.list.inbox ? t('lists.inbox') : saved.entry.list.name })}
            </p>
            {saved.entry.also_in.length > 0 && (
              <p className="m-0 text-[13px] text-mist-400" data-testid="quicksave-also-in">
                {t('quicksave.alsoIn', { lists: saved.entry.also_in.map((row) => (row.list.inbox ? t('lists.inbox') : row.list.name)).join(', ') })}
              </p>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="nn-btn nn-btn-quiet" onClick={() => navigate(`/entries/${saved.entry.id}`, { replace: true })} data-testid="quicksave-open">
                {t('quicksave.open')}
              </button>
              <button type="button" className="nn-btn nn-btn-accent" onClick={finish} data-testid="quicksave-finish">
                {t('quicksave.finish')}
              </button>
            </div>
          </div>
        ) : links.length === 0 ? (
          <div className="flex flex-col gap-3" data-testid="quicksave-no-link">
            <p className="m-0 rounded-[10px] bg-warn-500/10 px-3 py-2.5 text-sm text-warn-500" role="alert">
              {t('quicksave.noLink')}
            </p>
            {(params.get('text') || params.get('title')) && (
              <p className="m-0 break-words text-[13px] text-mist-400" data-testid="quicksave-shared-text">
                {params.get('text') || params.get('title')}
              </p>
            )}
            <div className="flex justify-end">
              <button type="button" className="nn-btn nn-btn-quiet" onClick={finish} data-testid="quicksave-cancel">
                {t('common.close')}
              </button>
            </div>
          </div>
        ) : (
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
            data-testid="quicksave-form"
          >
            <div className="flex min-w-0 flex-col gap-0.5 rounded-[10px] bg-ink-800 px-3 py-2.5">
              {title && (
                <span className="break-words font-semibold" data-testid="quicksave-title">
                  {title}
                </span>
              )}
              <span className="truncate text-xs text-mist-500" data-testid="quicksave-url">
                {link}
              </span>
            </div>

            {links.length > 1 && (
              <fieldset className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0" data-testid="quicksave-links">
                <legend className="mb-1 p-0 text-sm font-medium">{t('quicksave.links', { count: links.length })}</legend>
                {links.map((each) => (
                  <label key={each} className="flex min-w-0 items-center gap-2 text-[13px]">
                    <input type="radio" name="quicksave-link" checked={each === link} onChange={() => setLink(each)} data-testid="quicksave-link" />
                    <span className="truncate">{each}</span>
                  </label>
                ))}
              </fieldset>
            )}

            <div className="flex min-w-0 flex-col gap-1.5">
              <span className="text-sm font-medium" id="quicksave-list-label">
                {t('quicksave.list')}
              </span>
              <div className="flex max-h-44 flex-wrap gap-1.5 overflow-y-auto" role="radiogroup" aria-labelledby="quicksave-list-label" data-testid="quicksave-lists">
                {choices === null && !offline && <span className="text-xs text-mist-500">{t('quicksave.loading')}</span>}
                {lists.map((list) => (
                  <button
                    key={list.id}
                    type="button"
                    role="radio"
                    aria-checked={list.id === listId}
                    className={
                      'inline-flex max-w-[15rem] items-center gap-1.5 rounded-full border px-3 py-1.5 text-[13px] ' +
                      (list.id === listId ? 'border-accent-500 bg-accent-wash text-mist-100' : 'border-ink-700 text-mist-300')
                    }
                    title={shownName(list)}
                    onClick={() => {
                      setListId(list.id)
                      setWatch(null)
                    }}
                    data-testid="quicksave-list"
                    data-list={list.id}
                  >
                    <ListMark list={list} size={14} />
                    <span className="truncate">{shownName(list)}</span>
                  </button>
                ))}
                {choices !== null && !naming && (
                  <button
                    type="button"
                    className="rounded-full border border-dashed border-ink-700 px-3 py-1.5 text-[13px] text-mist-300"
                    onClick={() => setNaming(true)}
                    data-testid="quicksave-new-list"
                  >
                    {t('quicksave.newList')}
                  </button>
                )}
              </div>
              {naming && (
                <div className="flex min-w-0 gap-2" data-testid="quicksave-new-list-form">
                  <input
                    className="nn-field min-w-0 flex-1"
                    value={newName}
                    maxLength={100}
                    autoFocus
                    placeholder={t('quicksave.newListName')}
                    aria-label={t('quicksave.newListName')}
                    onChange={(event) => setNewName(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault()
                        void makeList()
                      }
                    }}
                    data-testid="quicksave-new-list-name"
                  />
                  <button type="button" className="nn-btn nn-btn-quiet" disabled={!newName.trim() || busy} onClick={() => void makeList()} data-testid="quicksave-new-list-make">
                    {t('quicksave.newListMake')}
                  </button>
                </div>
              )}
            </div>

            <label className="block text-sm">
              <span className="font-medium">{t('quicksave.note')}</span>
              <textarea
                className="nn-field mt-1 h-20 w-full resize-none py-2"
                value={note}
                maxLength={20000}
                onChange={(event) => setNote(event.target.value)}
                data-testid="quicksave-note"
              />
            </label>

            {target && (
              <fieldset className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0" data-testid="quicksave-watch">
                <legend className="mb-1 p-0 text-sm font-medium">{t('quicksave.watch.title')}</legend>
                <WatchChoice value="none" shown={shownWatch} label={t('quicksave.watch.none')} onChange={setWatch} />
                {defaults.length > 0 && (
                  <WatchChoice
                    value="list"
                    shown={shownWatch}
                    label={t('quicksave.watch.list', { what: defaults.map((spec) => watchShort(spec, t)).join(', ') })}
                    onChange={setWatch}
                  />
                )}
                <WatchChoice value="any" shown={shownWatch} label={t('quicksave.watch.any')} onChange={setWatch} />
                <p className="m-0 text-xs text-mist-500" data-testid="quicksave-area-hint">
                  {t('quicksave.watch.areaHint')}
                </p>
              </fieldset>
            )}

            {offline && (
              <div
                className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-bad-500/40 bg-bad-500/10 px-3 py-2.5"
                role="alert"
                data-testid="quicksave-offline"
              >
                <span className="text-sm">{t('quicksave.offline')}</span>
                <button type="button" className="nn-btn nn-btn-quiet" disabled={busy} onClick={() => void (choices ? save() : load())} data-testid="quicksave-retry">
                  {t('quicksave.retry')}
                </button>
              </div>
            )}
            {problem && (
              <p role="alert" className="m-0 rounded-[9px] border border-bad-500/40 bg-bad-500/10 px-3 py-2 text-sm" data-testid="quicksave-problem">
                {problem}
              </p>
            )}

            <div className="flex justify-end gap-2">
              <button type="button" className="nn-btn nn-btn-quiet" onClick={finish} data-testid="quicksave-cancel">
                {t('common.cancel')}
              </button>
              <button type="submit" className="nn-btn nn-btn-accent" disabled={busy || !target || !link} data-testid="quicksave-go">
                {t('quicksave.go')}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}

function WatchChoice({ value, shown, label, onChange }: { value: Watch; shown: Watch; label: string; onChange: (value: Watch) => void }) {
  return (
    <label className="flex min-w-0 items-center gap-2 text-[13px]">
      <input type="radio" name="quicksave-watch" checked={shown === value} onChange={() => onChange(value)} data-testid={`quicksave-watch-${value}`} />
      <span className="min-w-0 break-words">{label}</span>
    </label>
  )
}
