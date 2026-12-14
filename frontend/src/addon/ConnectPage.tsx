/**
 * The page the extension opens to connect (MARK-13 AC-1, EC-15): signed in as always (the shell sends a visitor to the
 * sign-in and back), the account allows or not. "Erlauben" gives a code that only the extension which opened the tab
 * can use (PKCE); the next page carries it in its address, where the extension reads it. Nothing is signed in inside
 * the extension's popup.
 */
import { Plug } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { useMe } from '../state/auth'
import { Button, Buttons, Card, Notice } from '../vendor/nexui'
import { addonApi } from './api'

/** Where the page goes; a function so the tests can follow it. */
// eslint-disable-next-line react-refresh/only-export-components
export const NAVIGATE = { to: (path: string) => window.location.replace(path) }

export function ConnectPage() {
  const { t } = useTranslation()
  const me = useMe()
  const [params] = useSearchParams()
  const state = params.get('state') ?? ''
  const challenge = params.get('code_challenge') ?? ''
  const name = (params.get('name') ?? '').slice(0, 100) || 'Browser'
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const complete = /^[A-Za-z0-9_-]{16,200}$/.test(state) && /^[A-Za-z0-9_-]{43,128}$/.test(challenge)

  const allow = () => {
    setBusy(true)
    setProblem('')
    addonApi
      .allow(challenge, name)
      .then(({ code }) => NAVIGATE.to(`/extension/connected?${new URLSearchParams({ code, state }).toString()}`))
      .catch((error) => {
        setBusy(false)
        setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network'))
      })
  }
  const deny = () => NAVIGATE.to(`/extension/connected?${new URLSearchParams({ error: 'denied', state }).toString()}`)

  return (
    <div className="mx-auto flex w-full max-w-[560px] flex-col gap-4 p-4" data-testid="extension-connect">
      <Card id="extension-connect" title={t('addon.page.title')} icon={Plug}>
        {!complete ? (
          <Notice tone="warn" testId="connect-bad">
            {t('addon.page.bad')}
          </Notice>
        ) : (
          <div className="flex flex-col gap-3 text-sm">
            <p className="m-0" data-testid="connect-text">
              {t('addon.page.text', { name })}
            </p>
            {me && <p className="m-0 text-[var(--nexui-text-muted)]">{t('addon.page.account', { name: me.display_name || me.name })}</p>}
            {problem && <Notice tone="danger">{problem}</Notice>}
            <Buttons>
              <Button kind="primary" icon="Check" busy={busy} onClick={allow} testId="connect-allow">
                {t('addon.page.allow')}
              </Button>
              <Button kind="secondary" icon="X" disabled={busy} onClick={deny} testId="connect-deny">
                {t('addon.page.deny')}
              </Button>
            </Buttons>
          </div>
        )}
      </Card>
    </div>
  )
}

export function ConnectedPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const denied = params.get('error') !== null || !params.get('code')
  return (
    <div className="mx-auto flex w-full max-w-[560px] flex-col gap-4 p-4" data-testid="extension-connected">
      <Card id="extension-connected" title={denied ? t('addon.page.deniedTitle') : t('addon.page.doneTitle')} icon={Plug}>
        <p className="m-0 text-sm" data-testid={denied ? 'connect-denied' : 'connect-done'}>
          {denied ? t('addon.page.denied') : t('addon.page.done')}
        </p>
      </Card>
    </div>
  )
}
