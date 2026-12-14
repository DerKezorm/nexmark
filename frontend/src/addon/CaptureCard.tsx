/**
 * Mein Konto › "Erweiterung und Lesezeichen" › "Seite aus dem Browser mitschicken" (MARK-32 AC-3): sent always into
 * the own lists nobody else sees, and besides into the lists ticked here. Sent only when the extension is clicked.
 */
import { Camera } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { listPathName } from '../lists/looks'
import { Card, CheckboxRow, Notice } from '../vendor/nexui'
import { addonApi, type Prefs } from './api'

export function CaptureCard() {
  const { t } = useTranslation()
  const [prefs, setPrefs] = useState<Prefs | null>(null)
  const [problem, setProblem] = useState('')
  const fail = useCallback((error: unknown) => setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network')), [t])

  useEffect(() => {
    let live = true
    addonApi
      .prefs()
      .then((values) => live && setPrefs(values))
      .catch((error) => live && fail(error))
    return () => {
      live = false
    }
  }, [fail])

  // An older server says nothing about it (EC-11): no card.
  if (!prefs || prefs.capture_always === undefined) return problem ? <Notice tone="danger">{problem}</Notice> : null
  const chosen = prefs.capture_lists ?? []
  const change = (values: { capture_always?: boolean; capture_lists?: number[] }) => {
    setProblem('')
    setPrefs({ ...prefs, ...values })
    addonApi.setPrefs(values).then(setPrefs).catch(fail)
  }
  return (
    <Card id="extension-capture" title={t('addon.capture.title')} icon={Camera}>
      <div className="flex flex-col gap-3" data-testid="capture-card">
        {problem && <Notice tone="danger">{problem}</Notice>}
        <CheckboxRow label={t('addon.capture.always')} checked={prefs.capture_always} onChange={(checked) => change({ capture_always: checked })} testId="capture-always" />
        <p className="m-0 text-sm font-medium">{t('addon.capture.lists')}</p>
        <div className="flex flex-col gap-2" data-testid="capture-lists">
          {prefs.lists.map((row) => (
            <CheckboxRow
              key={row.id}
              label={row.owner ? `${listPathName(row, t)} · ${row.owner}` : listPathName(row, t)}
              hint={row.shared ? t('addon.capture.shared') : undefined}
              checked={chosen.includes(row.id)}
              onChange={(checked) => change({ capture_lists: checked ? [...chosen, row.id] : chosen.filter((each) => each !== row.id) })}
              testId={`capture-list-${row.id}`}
            />
          ))}
        </div>
        <p className="m-0 text-[13px] text-[var(--nexui-text-muted)]" data-testid="capture-note">
          {t('addon.capture.note')}
        </p>
      </div>
    </Card>
  )
}
