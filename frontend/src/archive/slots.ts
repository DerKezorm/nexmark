/**
 * Where later features dock onto the archive (MARK-4): the sentence of a change (MARK-5), "Vergleichen" beside a
 * version (MARK-7). And the words for why a fetch made no version.
 */
import type { TFunction } from 'i18next'
import type { ReactNode } from 'react'

import type { EntryDetail } from '../entries/api'
import type { Sentence, Version } from './api'

/** Where later features dock onto the archive: the sentence of a change (MARK-5), "Vergleichen" (MARK-7). */
export const ARCHIVE_SLOTS: {
  sentence?: (sentence: Sentence, t: TFunction) => string
  versionAction?: (entry: EntryDetail, version: Version, versions: Version[]) => ReactNode
  /** Over the newest screenshot: the watchers' areas, dashed (MARK-5 AC-8). */
  shotOverlay?: (entry: EntryDetail, version: Version) => ReactNode
  /** Under the versions instead of unfolding them: "Ganzen Verlauf zeigen (N)" to the history (MARK-7 AC-14). */
  historyLink?: (entry: EntryDetail, total: number) => ReactNode
} = {}

export function errorReason(code: string, t: TFunction): string {
  const http = /^http_(\d{3})$/.exec(code)
  if (http) return t('archive.error.http', { code: http[1] })
  return t(`archive.error.${code}`, { defaultValue: t('archive.error.no_answer') })
}


/** Why a version was made, or the sentence of its change (MARK-5). */
export function reasonText(version: Pick<Version, 'reason' | 'sentence'>, t: TFunction): string {
  if (version.sentence && ARCHIVE_SLOTS.sentence) return ARCHIVE_SLOTS.sentence(version.sentence, t)
  return t(`archive.reason.${version.reason}`)
}
