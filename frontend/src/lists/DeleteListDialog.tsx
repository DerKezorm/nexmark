/**
 * "Liste löschen?" (MARK-2 AC-5): names the list and the number of its entries, says that it rests 30 days in the
 * trash and that everybody it is shared with loses it. "Löschen" puts it into the trash and, when the list was the page
 * open (its own page or "Liste bearbeiten"), goes to "Alle Einträge"; from the sidebar's menu the page open stays (EC-14).
 * A list with lists below names them and all their entries: they go into the trash with it (MARK-22 AC-7).
 */
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { errorText } from '../lib/errors'
import { listsApi, type ListRow } from './api'
import { forgetList, useLists } from './store'
import { branchOf } from './tree'

export function DeleteListDialog({ list, onClose }: { list: ListRow; onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const { listing } = useLists()
  const own = listing?.own ?? []
  const branch = [...branchOf(own, list.id)].filter((id) => id !== list.id)
  const entries = list.entries + own.filter((row) => branch.includes(row.id)).reduce((sum, row) => sum + row.entries, 0)
  const remove = async () => {
    if (busy) return
    setBusy(true)
    try {
      await listsApi.remove(list.id)
      for (const id of branch) forgetList(id)
      forgetList(list.id)
      if ([list.id, ...branch].some((id) => pathname === `/lists/${id}` || pathname.startsWith(`/lists/${id}/`))) navigate('/all')
      onClose()
    } catch (error) {
      setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      setBusy(false)
    }
  }
  return (
    <Dialog
      title={branch.length > 0 ? t('lists.delete.titleBelow', { name: list.name, lists: t('lists.delete.sublists', { count: branch.length }), entries: t('lists.delete.entries', { count: entries }) }) : t('lists.delete.title')}
      onClose={onClose}
    >
      <div className="space-y-3" data-testid="delete-list">
        <p className="m-0 text-sm text-mist-200" data-testid="delete-list-text">
          {branch.length > 0 ? t('lists.delete.textBelow') : t('lists.delete.text', { name: list.name, count: list.entries })}
        </p>
        {list.shared_with.length > 0 && <p className="m-0 text-sm text-mist-400">{t('lists.delete.shared')}</p>}
        {problem && (
          <p role="alert" className="m-0 text-sm text-bad-500">
            {problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="button" className="nn-btn nn-btn-danger" disabled={busy} onClick={() => void remove()} data-testid="delete-list-confirm">
            {t('lists.delete.confirm')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}
