/**
 * "Ein Programm wartet auf dein Ja" (MARK-17 AC-12): nexmark's bell for the requests of AI programs. A bar over every
 * page of the shell while a request waits, each with the module's row (`RequestBellRow`: who asks, what, "Erlauben"
 * and "Ablehnen"). It asks every 30 seconds while the page is visible and when one comes back to it, like the sidebar
 * (B18).
 */
import { BellRing } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { RequestBellRow, type ToolRequest } from '../vendor/nexmcp'
import { formatMoment } from '../vendor/nexui'
import { mcpRequest, useMcpWords } from './words'

const EVERY_MS = 30_000

export function WaitingBar() {
  const { t, i18n } = useTranslation()
  const words = useMcpWords()
  const [waiting, setWaiting] = useState<ToolRequest[]>([])

  const load = useCallback(() => {
    mcpRequest<ToolRequest[]>('/api/connections/mcp/requests?status=waiting')
      .then((found) => setWaiting(Array.isArray(found) ? found.filter((entry) => entry.status === 'waiting') : []))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    load()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load()
    }, EVERY_MS)
    const back = () => {
      if (document.visibilityState === 'visible') load()
    }
    document.addEventListener('visibilitychange', back)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', back)
    }
  }, [load])

  if (waiting.length === 0) return null
  return (
    <section
      aria-label={t('mcp.waiting.label')}
      className="border-b border-ink-700 bg-ink-900 px-4 py-2"
      data-testid="mcp-waiting"
    >
      <p className="m-0 flex items-center gap-2 text-sm font-semibold">
        <BellRing className="h-4 w-4 text-accent-500" aria-hidden />
        {t('mcp.waiting.title', { count: waiting.length })}
      </p>
      <div className="flex flex-col divide-y divide-ink-700">
        {waiting.map((entry) => (
          <RequestBellRow
            key={entry.id}
            request={mcpRequest}
            entry={entry}
            words={words.tools}
            language={i18n.language}
            when={(iso, language) => formatMoment(iso, language)}
            viewHref={(one) => `/mcp/requests/${one.id}`}
            onDecided={() => setWaiting((now) => now.filter((one) => one.id !== entry.id))}
          />
        ))}
      </div>
    </section>
  )
}
