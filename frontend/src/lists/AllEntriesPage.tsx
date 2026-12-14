/**
 * "Alle Einträge" (MARK-2 AC-11): the entries of every list the account sees, own and shared, in one view. The page
 * itself comes from MARK-3 (`LIST_SLOTS.allEntries`); here is its place and its heading.
 */
import { useTranslation } from 'react-i18next'

import { useTitle } from '../lib/title'
import { LIST_SLOTS } from './slots'
import { useLists } from './store'

export function AllEntriesPage() {
  const { t } = useTranslation()
  const { listing } = useLists()
  useTitle(t('lists.sidebar.all'))
  if (LIST_SLOTS.allEntries) return <>{LIST_SLOTS.allEntries()}</>
  return (
    <div className="p-4 md:p-8" data-testid="all-entries">
      <h1 className="m-0 text-lg font-semibold text-mist-100">{t('lists.sidebar.all')}</h1>
      <p className="m-0 mt-1 text-sm text-mist-500">{t('lists.all.count', { count: listing?.all_entries ?? 0 })}</p>
    </div>
  )
}
