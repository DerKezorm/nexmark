/**
 * Server › General, "Links für Gäste" (MARK-12, module teilen's switch for the operator): whether accounts may make
 * links for guests to their lists (EC-5; off, the dialog shows no such part, sharing with people goes on), and the
 * address for guests (EC-2): empty, links start with the normal address; another host answers only the guest pages.
 * Below the switch the links that work now, of lists and of entries (MARK-31 AC-7).
 */
import { Globe, Save } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { settingsApi, type ServerSettings } from '../api/client'
import { problemText } from '../lib/errors'
import { Button, Buttons, Card, CheckboxRow, Field, Notice } from '../vendor/nexui'

export function GuestLinksCard() {
  const { t } = useTranslation()
  const [view, setView] = useState<ServerSettings | null>(null)
  const [address, setAddress] = useState('')
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false)

  useEffect(() => {
    settingsApi.read().then((found) => {
      setView(found)
      setAddress(found.guest_url ?? '')
    }, (error: unknown) => setProblem(problemText(error)))
  }, [])

  const save = async (change: { guest_links?: boolean; guest_url?: string }) => {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    setProblem('')
    setSaved(false)
    try {
      const found = await settingsApi.save(change)
      setView(found)
      setAddress(found.guest_url ?? '')
      setSaved(true)
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  return (
    <Card icon={Globe} title={t('guestLinks.title')} subtitle={t('guestLinks.subtitle')} id="guest-links" testId="guest-links-card">
      {view && (
        <div className="flex flex-col gap-3">
          <CheckboxRow
            label={t('guestLinks.allow')}
            hint={t('guestLinks.allowHint')}
            checked={view.guest_links ?? true}
            disabled={busy}
            onChange={(on) => void save({ guest_links: on })}
            testId="guest-links-allow"
          />
          {view.guest_held && (
            <p className="m-0 text-sm text-mist-400" data-testid="guest-links-held">
              {t('guestLinks.held', { lists: view.guest_held.lists, entries: view.guest_held.entries })}
            </p>
          )}
          <Field
            label={t('guestLinks.address')}
            hints={[t('guestLinks.addressHint')]}
            value={address}
            placeholder="https://"
            onChange={(event) => {
              setAddress(event.target.value)
              setSaved(false)
            }}
            data-testid="guest-links-address"
          />
          <Buttons>
            <Button kind="primary" icon={Save} busy={busy} disabled={address.trim() === (view.guest_url ?? '')} onClick={() => void save({ guest_url: address.trim() })} testId="guest-links-save">
              {t('guestLinks.save')}
            </Button>
          </Buttons>
        </div>
      )}
      {saved && <Notice tone="ok" testId="guest-links-saved">{t('guestLinks.saved')}</Notice>}
      {problem && <Notice tone="danger">{problem}</Notice>}
    </Card>
  )
}
