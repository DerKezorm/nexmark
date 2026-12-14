/**
 * "Back" to the same place of a list (MARK-34 AC-4): a click target inside nexmark (the details, the reading view)
 * opens with the place it came from in the history's state; the link back of that page then goes back in the history,
 * so the list draws again what it showed, as far as it was scrolled (`entries/EntryList.tsx`), instead of anew.
 */
import type { MouseEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

export type BackState = { back: string }

/** The state a click target inside nexmark carries: where it was opened. */
export function useBackState(): BackState {
  const location = useLocation()
  return { back: location.pathname + location.search }
}

/**
 * For the link back of a page: when the page was opened from `from` (any place when null), the click goes back in the
 * history; otherwise the link leads where it says.
 */
export function useBackClick(from: string | null): (event: MouseEvent) => void {
  const location = useLocation()
  const navigate = useNavigate()
  const back = (location.state as Partial<BackState> | null)?.back
  return (event) => {
    if (!back || (from !== null && back !== from) || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return
    event.preventDefault()
    navigate(-1)
  }
}
