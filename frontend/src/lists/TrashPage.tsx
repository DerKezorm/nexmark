/**
 * "Papierkorb" (MARK-2 AC-5, AC-6): the own lists deleted within 30 days, each with the day it goes for good and
 * "Wiederherstellen"; only the owner sees them. Deleted entries follow from MARK-3 (`LIST_SLOTS.trashEntries`). A list
 * that took lists below it along names how many; they come back with it (MARK-22 AC-7).
 */
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { formatDay } from '../vendor/nexui'
import { listsApi, type TrashedList } from './api'
import { ListMark } from './parts'
import { keepList } from './store'
import { LIST_SLOTS } from './slots'

export function TrashPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  useTitle(t('lists.trash.title'))
  const [rows, setRows] = useState<TrashedList[] | null>(null)
  const [problem, setProblem] = useState('')
  const load = useCallback(() => {
    listsApi
      .trash()
      .then(setRows)
      .catch(() => setProblem(t('errors.network')))
  }, [t])
  useEffect(load, [load])

  const restore = async (row: TrashedList) => {
    try {
      const back = await listsApi.restore(row.id)
      keepList(back)
      navigate(`/lists/${back.id}`)
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      load()
    }
  }

  return (
    <div className="mx-auto w-full max-w-[760px] space-y-5 p-4 md:p-8" data-testid="trash-page">
      <div>
        <h1 className="m-0 text-lg font-semibold text-mist-100">{t('lists.trash.title')}</h1>
        <p className="m-0 mt-1 text-sm text-mist-500">{t('lists.trash.lead')}</p>
      </div>
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500">
          {problem}
        </p>
      )}
      <section className="space-y-2" aria-labelledby="trash-lists">
        <h2 id="trash-lists" className="m-0 text-[11px] font-semibold tracking-[0.07em] uppercase text-mist-500">
          {t('lists.trash.lists')}
        </h2>
        {rows !== null && rows.length === 0 && (
          <p className="m-0 text-sm text-mist-500" data-testid="trash-lists-empty">
            {t('lists.trash.noLists')}
          </p>
        )}
        {rows?.map((row) => (
          <div key={row.id} className="nn-card flex min-w-0 items-center gap-3 p-3" data-testid="trash-list">
            <ListMark list={{ ...row, inbox: false }} />
            <div className="min-w-0 flex-1">
              <p className="m-0 truncate text-sm font-medium text-mist-100">{row.name}</p>
              <p className="m-0 text-[13px] text-mist-500">
                {row.sublists ? <span data-testid="trash-list-sublists">{t('lists.trash.sublists', { count: row.sublists })} · </span> : null}
                {t('lists.trash.entries', { count: row.entries })} · {t('lists.trash.until', { day: formatDay(row.until, i18n.language) })}
              </p>
            </div>
            <button type="button" className="nn-btn nn-btn-quiet shrink-0" onClick={() => void restore(row)} data-testid="trash-list-restore">
              {t('lists.trash.restore')}
            </button>
          </div>
        ))}
      </section>
      {LIST_SLOTS.trashEntries?.()}
    </div>
  )
}
