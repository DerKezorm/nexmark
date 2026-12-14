/**
 * Server › Storage and backups: the cards "Speicher" and "Sicherung" of the shared module sicherung
 * (`vendor/nexsicherung`) over its routes (`/api/server/storage`). nexmark hands the module its sentence of what a
 * backup holds (MARK-1 AC-4: everything, the screenshots of the page archive too), the name of its part "archive" in
 * the card "Speicher", the count of an entry (its accounts and archived files; lists, entries and watchers once their
 * features count them) and its way of writing a moment (the reader's own time, as everywhere in nexmark).
 */
import { useTranslation } from 'react-i18next'

import { tabId } from '../../api/client'
import { useAuth } from '../../state/auth'
import { BackupCard, StorageCard } from '../../vendor/nexsicherung/StorageArea'
import { makeSicherungApi, type Entry } from '../../vendor/nexsicherung/sicherung'
import { formatMoment, languageOf } from '../../vendor/nexui'

/** nexmark's own client for the module: every request names its tab (changes are refused without it). */
const api = makeSicherungApi((path, init) => {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  headers.set('X-Nexmark-Client', tabId())
  return fetch(path, { ...init, headers })
}, '/api/server/storage')

const number = (value: unknown) => (typeof value === 'number' ? value : 0)

export function StorageArea() {
  const { t, i18n } = useTranslation()
  const { me } = useAuth()
  const facts = (entry: Entry) =>
    entry.facts && 'accounts' in entry.facts
      ? [t('server.countAccounts', { count: number(entry.facts.accounts) }), t('server.countFiles', { count: number(entry.facts.files) })].join(', ')
      : null
  const props = {
    app: 'nexmark',
    things: t('settings.things'),
    holds: t('server.backupHolds'),
    api,
    password: me?.sign_in === 'password',
    facts,
    partLabel: (key: string) => (key === 'archive' ? t('server.partArchive') : undefined),
    language: languageOf(i18n.language),
    when: (iso: string, language: string) => formatMoment(iso, language),
  }
  return (
    <>
      <StorageCard {...props} />
      <BackupCard {...props} />
    </>
  )
}
