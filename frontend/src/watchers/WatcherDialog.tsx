/**
 * The dialog "Wächter" of an entry (drawing W-Waechter, MARK-5 AC-1, AC-6, AC-8, AC-11, AC-16, EC-8, EC-11): every
 * watcher in its card, "Wächter hinzufügen", "Abbrechen" and "Speichern"; the step "Bereich wählen" by a click into
 * the newest screenshot. Saving sends only what changed, field by field, so two people changing different fields both
 * keep theirs. Below the watchers, once per entry: "Fassungen aufbewahren" and the hint about the browser (MARK-4
 * AC-2, AC-5); a lower choice asks first (EC-6).
 */
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { archiveApi, shotUrl, type Version } from '../archive/api'
import { AskKeep, KeepPart } from '../archive/parts'
import { Dialog } from '../components/Dialog'
import type { EntryDetail, Keep } from '../entries/api'
import { entriesChanged } from '../entries/bus'
import { errorText } from '../lib/errors'
import type { Every } from '../lists/api'
import { watchersApi, type Box, type FoundPrice, type Overview, type Part } from './api'
import { boxStyle, changedFields, priceBlock, smallestAt } from './boxes'
import { draftOf, ready, specOf, type Draft } from './drafts'
import { SpecCards, SpecEditor } from './editor'
import { priceText } from './sentence'
import { WATCHER_DIALOG_PARTS } from './slots'

/** "Bereich wählen": a click into the screenshot picks the smallest block there; a name, then "Bereich übernehmen". */
export function AreaPicker({ entryId, mode, price, onTake, onCancel }: { entryId: number; mode: 'area' | 'exclude'; price: boolean; onTake: (part: Part, note?: string) => void; onCancel: () => void }) {
  const { t, i18n } = useTranslation()
  const [version, setVersion] = useState<Version | null | undefined>(undefined)
  const [boxes, setBoxes] = useState<Box[]>([])
  const [size, setSize] = useState<[number, number]>([1280, 900])
  const [picked, setPicked] = useState<Box | null>(null)
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [tried, setTried] = useState(false)

  useEffect(() => {
    let live = true
    archiveApi
      .versions(entryId, 5)
      .then(async (answer) => {
        const found = answer.versions.find((each) => each.shot) ?? null
        if (!live) return
        setVersion(found)
        if (found) {
          const got = await watchersApi.boxes(entryId, found.id)
          if (!live) return
          setBoxes(got.boxes)
          if (got.size?.[0]) setSize(got.size)
        }
      })
      .catch(() => live && setVersion(null))
    return () => {
      live = false
    }
  }, [entryId])

  const pick = (clicked: Box | null) => {
    // A price written in pieces: the block that holds all of it (EC-12).
    const box = clicked && price && mode === 'area' ? priceBlock(boxes, clicked) : clicked
    setPicked(box)
    setNote('')
    if (box && mode === 'exclude' && !name) setName(box[5].slice(0, 60))
    if (box && price && mode === 'area') {
      // Read on the newest version as the watcher will read it (its currency, struck prices left out; AC-20, EC-14).
      const say = (found: FoundPrice | null) => setNote(found ? t('watchers.pricePage.area', { price: priceText(found, i18n.language) }) : t('watchers.pricePage.areaNone'))
      watchersApi
        .pagePrice(entryId, box[4])
        .then(async (answer) => say(answer.known === false ? (await watchersApi.textPrice(box[5])).price : answer.price))
        .catch(() => undefined)
    }
  }

  const take = () => {
    setTried(true)
    if (!picked || (mode === 'area' && !name.trim())) return
    onTake({ selector: picked[4], name: name.trim() }, note || undefined)
  }

  return (
    <div className="space-y-3" data-testid="area-picker">
      <p className="m-0 text-sm text-mist-300">{mode === 'area' ? t('watchers.area.pickLead') : t('watchers.exclusions.lead')}</p>
      {version === null && (
        <p className="m-0 text-[13px] text-mist-500" data-testid="area-no-shot">
          {t('watchers.area.noShot')}
        </p>
      )}
      {version && (
        <div className="max-h-[50vh] overflow-auto rounded-[8px] border border-ink-700 bg-white">
          <div className="relative">
            <img
              src={shotUrl(entryId, version)}
              alt={t('watchers.area.shotAlt')}
              className="block w-full cursor-crosshair"
              onClick={(event) => {
                const rect = event.currentTarget.getBoundingClientRect()
                const factor = size[0] / (rect.width || size[0])
                pick(smallestAt(boxes, (event.clientX - rect.left) * factor, (event.clientY - rect.top) * factor))
              }}
              data-testid="area-shot"
            />
            {picked && (
              <span
                className="pointer-events-none absolute border-2 border-dashed border-accent-500 bg-accent-500/10"
                style={boxStyle(picked, size)}
                data-testid="area-picked-mark"
              />
            )}
          </div>
        </div>
      )}
      {boxes.length > 0 && (
        <label className="block text-sm">
          <span className="font-medium text-mist-100">{t('watchers.area.list')}</span>
          <select className="nn-field mt-1 w-full" value={picked ? boxes.indexOf(picked) : -1} onChange={(event) => pick(boxes[Number(event.target.value)] ?? null)} data-testid="area-list">
            <option value={-1}>{t('watchers.area.listNone')}</option>
            {boxes.map((box, at) => (
              <option key={`${box[4]}-${at}`} value={at}>
                {box[5].slice(0, 60)}
              </option>
            ))}
          </select>
        </label>
      )}
      {picked && (
        <p className="m-0 text-[13px] text-mist-400" data-testid="area-picked">
          {t('watchers.area.picked', { text: picked[5].slice(0, 80) })}
        </p>
      )}
      {note && (
        <p className="m-0 text-[13px] text-mist-300" data-testid="area-price">
          {note}
        </p>
      )}
      <label className="block text-sm">
        <span className="font-medium text-mist-100">{mode === 'area' ? t('watchers.area.name') : t('watchers.exclusions.name')}</span>
        <input className="nn-field mt-1 w-full" value={name} maxLength={60} onChange={(event) => setName(event.target.value)} data-testid="area-name" />
        {tried && mode === 'area' && !name.trim() && (
          <span className="mt-1 block text-[13px] text-bad-500" role="alert" data-testid="area-name-problem">
            {t('watchers.area.nameNeeded')}
          </span>
        )}
      </label>
      <div className="flex justify-end gap-2">
        <button type="button" className="nn-btn nn-btn-quiet" onClick={onCancel} data-testid="area-cancel">
          {t('common.cancel')}
        </button>
        <button type="button" className="nn-btn nn-btn-accent" disabled={!picked} onClick={take} data-testid="area-take">
          {mode === 'area' ? t('watchers.area.take') : t('watchers.exclusions.take')}
        </button>
      </div>
    </div>
  )
}

export function WatcherDialog({ entryId, entry, startArea, onClose }: { entryId: number; entry?: EntryDetail; startArea?: number; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const [keepChoice, setKeepChoice] = useState<Keep | null>(entry?.keep ?? null)
  const [askKeep, setAskKeep] = useState<number | null>(null)
  const [overview, setOverview] = useState<Overview | null>(null)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [picking, setPicking] = useState<{ index: number; mode: 'area' | 'exclude' } | null>(null)
  const [notes, setNotes] = useState<Record<string, string>>({})
  const [tried, setTried] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    let live = true
    watchersApi
      .get(entryId)
      .then((answer) => {
        if (!live) return
        setOverview(answer)
        const made = answer.watchers.length ? answer.watchers.map((row) => draftOf(row.spec, row.id)) : [draftOf(null)]
        setDrafts(made)
        const at = startArea !== undefined ? answer.watchers.findIndex((row) => row.id === startArea) : -1
        if (at >= 0) setPicking({ index: at, mode: 'area' })
        answer.watchers.forEach((row, index) => {
          if (row.found_price) setNotes((was) => ({ ...was, [made[index].key]: t(row.spec.area ? 'watchers.pricePage.area' : 'watchers.pricePage.found', { price: priceText(row.found_price!, i18n.language) }) }))
          else if (row.state === 'no_price' && row.spec.area) setNotes((was) => ({ ...was, [made[index].key]: t('watchers.pricePage.areaNone') }))
        })
      })
      .catch(() => live && setProblem(t('errors.network')))
    return () => {
      live = false
    }
  }, [entryId, startArea, t, i18n.language])

  const pagePrice = useRef(false)
  const askPrice = (draft: Draft) => {
    if (pagePrice.current || draft.kind !== 'price' || notes[draft.key]) return
    pagePrice.current = true
    watchersApi
      .pagePrice(entryId)
      .then((answer) =>
        setNotes((was) => ({ ...was, [draft.key]: answer.price ? t('watchers.pricePage.found', { price: priceText(answer.price, i18n.language) }) : t('watchers.pricePage.none') })),
      )
      .catch(() => undefined)
  }

  const save = async (keepConfirmed = false) => {
    setTried(true)
    if (!overview || !ready(drafts) || busy) return
    setBusy(true)
    setProblem('')
    try {
      if (entry && keepChoice !== (entry.keep ?? null)) {
        try {
          await archiveApi.change(entryId, { keep: keepChoice, confirm: keepConfirmed })
        } catch (error) {
          if (error instanceof ApiError && error.code === 'keep_less') {
            setAskKeep(Number(error.values.versions ?? 0))
            setBusy(false)
            return
          }
          throw error
        }
      }
      const keep = new Set(drafts.filter((draft) => draft.id !== undefined && draft.kind !== 'dead').map((draft) => draft.id))
      for (const row of overview.watchers) if (!keep.has(row.id)) await watchersApi.remove(entryId, row.id)
      for (const draft of drafts) {
        const spec = specOf(draft)
        if (!spec) continue
        const row = overview.watchers.find((each) => each.id === draft.id)
        if (!row) await watchersApi.add(entryId, spec)
        else {
          const fields = changedFields(row.spec, spec)
          if (Object.keys(fields).length) await watchersApi.change(entryId, row.id, fields)
        }
      }
      entriesChanged()
      onClose()
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      setBusy(false)
    }
  }

  const listEvery = (draft: Draft): Every | undefined => {
    const own = overview?.list_defaults.find((spec) => spec.kind === draft.kind)
    return own?.every ?? overview?.list_defaults[0]?.every
  }

  return (
    <Dialog title={t('watchers.dialog.title')} onClose={onClose} medium>
      {!overview ? (
        <p className="m-0 text-sm text-mist-500">{problem || t('watchers.loading')}</p>
      ) : picking ? (
        <AreaPicker
          entryId={entryId}
          mode={picking.mode}
          price={drafts[picking.index]?.kind === 'price'}
          onCancel={() => setPicking(null)}
          onTake={(part, note) => {
            const draft = drafts[picking.index]
            const next = picking.mode === 'area' ? { ...draft, area: part } : { ...draft, exclusions: [...draft.exclusions, part] }
            setDrafts(drafts.map((each, at) => (at === picking.index ? next : each)))
            if (note) setNotes((was) => ({ ...was, [draft.key]: note }))
            setPicking(null)
          }}
        />
      ) : (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            void save()
          }}
          data-testid="watcher-dialog"
        >
          <SpecCards
            drafts={drafts}
            onChange={setDrafts}
            allowed={overview.allowed_every}
            showProblems={tried}
            render={(draft, index, put) => (
              <SpecEditor
                draft={draft}
                onChange={(next) => {
                  put(next)
                  askPrice(next)
                }}
                allowed={overview.allowed_every}
                defaultEvery={listEvery(draft)}
                fileOnly={overview.file_only}
                withPage
                showProblems={tried}
                onPick={(mode) => setPicking({ index, mode })}
                priceNote={notes[draft.key]}
                index={index}
              />
            )}
          />
          {WATCHER_DIALOG_PARTS.map((Part, at) => (
            <Part key={at} entryId={entryId} onClose={onClose} />
          ))}
          {entry && <KeepPart entry={entry} value={keepChoice} onChange={setKeepChoice} disabled={busy} />}
          {problem && (
            <p role="alert" className="m-0 rounded-[9px] border border-bad-500/40 bg-bad-500/10 px-3 py-2 text-sm text-mist-100" data-testid="watcher-problem">
              {problem}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose} data-testid="watcher-cancel">
              {t('common.cancel')}
            </button>
            <button type="submit" className="nn-btn nn-btn-accent" disabled={busy} data-testid="watcher-save">
              {t('watchers.dialog.save')}
            </button>
          </div>
        </form>
      )}
      {askKeep !== null && (
        <AskKeep
          count={askKeep}
          busy={busy}
          onYes={() => {
            setAskKeep(null)
            void save(true)
          }}
          onNo={() => setAskKeep(null)}
        />
      )}
    </Dialog>
  )
}
