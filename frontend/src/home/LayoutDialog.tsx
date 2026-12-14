/**
 * "Startseite anpassen" (MARK-21 AC-9, EC-3, EC-6): every section with a tick in its order, "Nach oben"/"Nach unten"
 * on each row (and dragging), "Liste hinzufügen" with the lists the account sees, "Zurücksetzen" to the default;
 * "Speichern" keeps the ticked ones in this order on the server, "Abbrechen" nothing.
 */
import { ArrowDown, ArrowUp, GripVertical } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { problemText } from '../lib/errors'
import { listPathName } from '../lists/looks'
import { treeRows } from '../lists/tree'
import { useLists } from '../lists/store'
import { Button, Checkbox, Dialog } from '../vendor/nexui'
import { FIXED, homeApi, listOf, type HomePage, type SectionKey } from './api'

type Row = { key: SectionKey; on: boolean }

function rowsOf(chosen: SectionKey[]): Row[] {
  return [...chosen.map((key) => ({ key, on: true })), ...FIXED.filter((key) => !chosen.includes(key)).map((key) => ({ key, on: false }))]
}

export function LayoutDialog({ page, onClose, onSaved }: { page: HomePage; onClose: () => void; onSaved: (page: HomePage) => void }) {
  const { t } = useTranslation()
  const { listing } = useLists()
  const [rows, setRows] = useState<Row[]>(() => rowsOf(page.layout))
  const [dragged, setDragged] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const lists = useMemo(() => {
    const own = listing ? treeRows(listing.own, null).map((row) => row.list) : []
    return [...own, ...(listing?.shared ?? [])]
  }, [listing])
  const nameOf = (key: SectionKey): string => {
    const id = listOf(key)
    if (id === null) return t(`home.section.${key}`)
    const list = lists.find((each) => each.id === id)
    return list ? listPathName(list, t) : t('home.goneList')
  }
  const addable = lists.filter((list) => !rows.some((row) => listOf(row.key) === list.id))

  const move = (from: number, to: number) => {
    if (to < 0 || to >= rows.length || from === to) return
    const next = [...rows]
    const [row] = next.splice(from, 1)
    next.splice(to, 0, row)
    setRows(next)
  }

  const save = async () => {
    setBusy(true)
    setProblem('')
    try {
      onSaved(await homeApi.save(rows.filter((row) => row.on).map((row) => row.key)))
    } catch (failure) {
      setProblem(failure instanceof ApiError ? problemText(failure) : t('errors.network'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog title={t('home.adjust')} closeLabel={t('common.close')} onClose={onClose} testId="home-layout-dialog">
      <div className="flex flex-col gap-3">
        <ol className="m-0 flex list-none flex-col gap-1 p-0" data-testid="home-layout-rows">
          {rows.map((row, index) => (
            <li
              key={row.key}
              draggable
              onDragStart={() => setDragged(index)}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault()
                if (dragged !== null) move(dragged, index)
                setDragged(null)
              }}
              onDragEnd={() => setDragged(null)}
              className={'flex min-w-0 items-center gap-2 rounded-[10px] border border-ink-700 px-2 py-1.5 ' + (dragged === index ? 'opacity-50' : '')}
              data-testid="home-layout-row"
              data-key={row.key}
            >
              <GripVertical className="h-4 w-4 shrink-0 cursor-grab text-mist-600" aria-hidden />
              <div className="min-w-0 flex-1 truncate">
                <Checkbox
                  label={nameOf(row.key)}
                  checked={row.on}
                  onChange={(on) => setRows(rows.map((each, at) => (at === index ? { ...each, on } : each)))}
                  testId="home-layout-check"
                />
              </div>
              <button type="button" className="nn-btn nn-btn-ghost h-9 w-9 shrink-0 px-0" aria-label={t('home.up', { name: nameOf(row.key) })} disabled={index === 0} onClick={() => move(index, index - 1)} data-testid="home-layout-up">
                <ArrowUp className="h-4 w-4" aria-hidden />
              </button>
              <button type="button" className="nn-btn nn-btn-ghost h-9 w-9 shrink-0 px-0" aria-label={t('home.down', { name: nameOf(row.key) })} disabled={index === rows.length - 1} onClick={() => move(index, index + 1)} data-testid="home-layout-down">
                <ArrowDown className="h-4 w-4" aria-hidden />
              </button>
            </li>
          ))}
        </ol>
        {addable.length > 0 && (
          <label className="flex flex-col gap-1 text-[13px] text-mist-400">
            {t('home.addList')}
            <select
              className="nn-field"
              value=""
              onChange={(event) => {
                const id = Number(event.target.value)
                if (id) setRows([...rows, { key: `list:${id}`, on: true }])
              }}
              data-testid="home-layout-add"
            >
              <option value="">{t('home.chooseList')}</option>
              {addable.map((list) => (
                <option key={list.id} value={list.id}>
                  {listPathName(list, t)}
                </option>
              ))}
            </select>
          </label>
        )}
        {problem && (
          <p role="alert" className="m-0 text-[13px] text-bad-500" data-testid="home-layout-problem">
            {problem}
          </p>
        )}
        <div className="flex flex-wrap justify-between gap-2">
          <Button kind="secondary" icon="RotateCcw" onClick={() => setRows(rowsOf(page.default))} testId="home-layout-reset">
            {t('home.reset')}
          </Button>
          <div className="flex gap-2">
            <Button kind="secondary" icon="X" onClick={onClose} testId="home-layout-cancel">
              {t('common.cancel')}
            </Button>
            <Button kind="primary" icon="Check" busy={busy} onClick={() => void save()} testId="home-layout-save">
              {t('home.save')}
            </Button>
          </div>
        </div>
      </div>
    </Dialog>
  )
}
