/**
 * Words and small rules of voting and commenting (MARK-11).
 */
import type { TFunction } from 'i18next'

import type { ListRow } from '../lists/api'
import type { Talk } from './api'

/** "3 dafür, 1 dagegen", "2 dafür"; empty without votes (H-Liste, AC-2). */
export function talkLine(talk: Pick<Talk, 'up' | 'down'>, t: TFunction): string {
  return [talk.up ? t('talk.forCount', { count: talk.up }) : '', talk.down ? t('talk.againstCount', { count: talk.down }) : ''].filter(Boolean).join(', ')
}

/** Whether others have the list: then votes and comments show (AC-11). */
export function isShared(list: ListRow): boolean {
  if (list.inbox) return false
  return list.shared ?? (list.level !== 'owner' || list.shared_with.length > 0)
}
