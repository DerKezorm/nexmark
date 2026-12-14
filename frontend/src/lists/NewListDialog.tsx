/**
 * "Neue Liste" (drawing S-NeueListe, MARK-2 AC-1): name, colour and symbol as nexnotes' "Neuer Ordner" has them (the
 * list as it will look beside its name, the kit's fields; finding T9), and the defaults for new entries (a watcher and its beat, none chosen by default) with the two sentences of the drawing. "Anlegen"
 * makes the list and opens it, "Abbrechen" closes without one. A second click while the first is under way does
 * nothing, and the key of this dialog makes the server give the same list to a request sent twice (EC-4).
 *
 * Opened by "Neue Unterliste …" it says "In: Reisen › Italien" and the new list hangs below that list (MARK-22 AC-1).
 */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { errorText } from '../lib/errors'
import { listsApi, type Every, type WatchSpec } from './api'
import { listPathName, watchersReady } from './looks'
import { DEFAULT_SYMBOL } from './palette'
import { ListMark, LookFields, WatchPick, type Look } from './parts'
import { LIST_SLOTS } from './slots'
import { setNewListOpen, useNewListOpen } from './newListState'
import { keepList, useLists } from './store'
import { aboveOf, revealLists } from './tree'

const NAME_MAX = 200

function newKey(): string {
  const bytes = new Uint8Array(12)
  crypto.getRandomValues(bytes)
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export function NewListDialog({ onClose, parent = null }: { onClose: () => void; parent?: number | null }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { listing } = useLists()
  const above = parent !== null ? listing?.own.find((row) => row.id === parent) : undefined
  const allowed: Every[] = listing?.allowed_every ?? ['15m', '1h', '6h', '1d', '7d']
  const [name, setName] = useState('')
  const [look, setLook] = useState<Look>({ symbol: DEFAULT_SYMBOL, color: '' })
  const [watch, setWatch] = useState<WatchSpec | null>(null)
  const [more, setMore] = useState<WatchSpec[]>([])
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [key] = useState(newKey)
  const defaults = watch ? [watch, ...more] : []
  const ready = name.trim() !== '' && watchersReady(defaults)

  const create = async () => {
    if (busy || !ready) return
    setBusy(true)
    setProblem('')
    try {
      const made = await listsApi.create({ name: name.trim(), color: look.color, symbol: look.symbol, watch_defaults: defaults, key, ...(above ? { parent_id: above.id } : {}) })
      if (above) revealLists([...aboveOf(listing?.own ?? [], above.id), above.id])
      keepList(made)
      navigate(`/lists/${made.id}`)
      onClose()
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      setBusy(false)
    }
  }

  return (
    <Dialog title={t(above ? 'lists.dialog.titleBelow' : 'lists.dialog.title')} onClose={onClose} medium>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void create()
        }}
        data-testid="new-list"
      >
        {above && (
          <p className="m-0 flex min-w-0 items-center gap-2 text-sm text-mist-400" data-testid="new-list-in">
            <span className="shrink-0">{t('lists.dialog.in')}</span>
            <ListMark list={above} />
            <span className="min-w-0 truncate text-mist-100">{listPathName(above, t)}</span>
          </p>
        )}
        <div className="flex items-center gap-2.5">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[9px] border border-ink-700" data-testid="new-list-preview">
            <ListMark list={{ ...look, inbox: false }} size={20} />
          </span>
          <input
            className="nn-field w-full"
            value={name}
            maxLength={NAME_MAX}
            aria-label={t('lists.dialog.name')}
            placeholder={t('lists.dialog.name')}
            onChange={(event) => setName(event.target.value)}
            data-testid="new-list-name"
          />
        </div>
        <LookFields look={look} onChange={(change) => setLook({ ...look, ...change })} />
        <section className="space-y-3 border-t border-ink-700 pt-4" aria-labelledby="new-list-defaults">
          <div>
            <h3 id="new-list-defaults" className="m-0 text-sm font-semibold text-mist-100">
              {t('lists.dialog.defaults')}
            </h3>
            <p className="m-0 mt-1 text-[13px] text-mist-500">{t('lists.dialog.defaultsLead')}</p>
          </div>
          <WatchPick value={watch} onChange={setWatch} allowed={allowed} />
          {watch && LIST_SLOTS.moreDefaults?.({ value: more, onChange: setMore, allowed })}
          <p className="m-0 text-[13px] text-mist-500" data-testid="new-list-later">
            {t('lists.dialog.later')}
          </p>
          <p className="m-0 text-[13px] text-mist-500" data-testid="new-list-dead">
            {t('lists.dialog.dead')}
          </p>
        </section>
        {problem && (
          <p role="alert" className="m-0 rounded-[9px] border border-bad-500/40 bg-bad-500/10 px-3 py-2 text-sm text-mist-100" data-testid="new-list-problem">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="new-list-cancel">
            {t('common.cancel')}
          </button>
          <button type="submit" className="nn-btn nn-btn-accent" disabled={busy || !ready} data-testid="new-list-create">
            {t('lists.dialog.create')}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

/** The dialog over the shell while it is open (`SHELL_PARTS`). */
export function NewListPart() {
  const shown = useNewListOpen()
  return shown ? <NewListDialog parent={shown.parent} onClose={() => setNewListOpen(false)} /> : null
}
