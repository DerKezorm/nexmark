/**
 * "Bereich auf dieser Seite wählen" in the watcher dialog (MARK-13 AC-20): only when the dialog was opened from the
 * extension's popup ("Wächter einrichten") and the extension's bridge is on this page. The click goes back to the tab
 * of the page and starts the area picker there, as Strg+Umschalt+B does; "Beobachten" there adds the watcher to this
 * entry.
 */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { EXTENSION_SOURCE, extensionHere, PAGE_SOURCE } from './api'

export function PickOnPage({ entryId, onClose }: { entryId: number; onClose: () => void }) {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const [problem, setProblem] = useState('')
  const tab = Number(params.get('tab'))
  const shown = params.get('from') === 'extension' && Number.isInteger(tab) && params.get('tab') !== null && extensionHere()

  useEffect(() => {
    if (!shown) return
    const heard = (event: MessageEvent) => {
      if (event.source !== window || event.origin !== window.location.origin) return
      const data = event.data as { source?: string; type?: string; entryId?: number; ok?: boolean } | null
      if (!data || data.source !== EXTENSION_SOURCE || data.type !== 'pick-area-result' || data.entryId !== entryId) return
      if (data.ok) onClose()
      else setProblem(t('addon.pickOnPage.noTab'))
    }
    window.addEventListener('message', heard)
    return () => window.removeEventListener('message', heard)
  }, [shown, entryId, onClose, t])

  if (!shown) return null
  return (
    <div className="flex flex-col gap-1" data-testid="pick-on-page">
      <button
        type="button"
        className="nn-btn nn-btn-quiet self-start"
        onClick={() => {
          setProblem('')
          window.postMessage({ source: PAGE_SOURCE, type: 'pick-area', entryId, tab }, window.location.origin)
        }}
        data-testid="pick-on-page-button"
      >
        {t('addon.pickOnPage.button')}
      </button>
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-warn-500" data-testid="pick-on-page-problem">
          {problem}
        </p>
      )}
    </div>
  )
}
