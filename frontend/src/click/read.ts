import { entriesApi } from '../entries/api'

/** Opening an entry from nexmark counts as reading it (MARK-29 EC-9, MARK-34 AC-10); a failure changes nothing for
 *  the page. */
export function markRead(id: number): void {
  entriesApi.read(id).catch(() => undefined)
}
