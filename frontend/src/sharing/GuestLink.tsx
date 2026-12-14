/**
 * The part "Link für Gäste" of the dialog "Teilen" (MARK-12 AC-1, AC-6, AC-7, AC-12, EC-5, EC-8, EC-11; drawing
 * G-Teilen): the box "Link für Gäste an", the address with "Kopieren", "Mit Passwort" with its field, "Läuft ab" (nie,
 * in 1, 7 or 30 days, on a day), "Notizen zeigen", the sentence of what guests see and "Link widerrufen".
 *
 * nexmark's own, in place of the module's part with its buttons "Link erstellen" and "Link widerrufen" (the module's
 * dialog gets its sharing with the part for guests switched off, ``dialogRequest``). It talks to the module's routes
 * through the module's client (``makeShareApi``), so the link, its password, the lock after five tries and the switch
 * "Notizen zeigen" stay the module's: off is revoking, on again is a new address. Without the operator's leave the part
 * is not there at all (EC-5).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Badge, Button, Buttons, Checkbox, ConfirmDialog, CopyRow, Field, Notice, SelectField, useNexuiTexts } from '../vendor/nexui'
import { makeShareApi, optionWord, problemCode, useShareTexts, type Sharing } from '../vendor/nexteilen'
import { KIND, shareRequest } from './api'
import { dayIn } from './days'

type Expiry = 'never' | '1' | '7' | '30' | 'day'

/**
 * `kind` the module's kind: `list` (MARK-12) or `entry` (MARK-31, the dialog "Link für Gäste …" of an entry); `text`
 * what guests see. The part looks the same for both.
 */
export function GuestLinkSection({ kind = KIND, thingId, text, onChange, bare = false }: { kind?: string; thingId: number; text: string; onChange: () => void; bare?: boolean }) {
  const { t, i18n } = useTranslation()
  const texts = useShareTexts()
  const kit = useNexuiTexts()
  const shareApi = useMemo(() => makeShareApi(shareRequest), [])
  const [sharing, setSharing] = useState<Sharing | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [revoking, setRevoking] = useState(false)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [passwordProblem, setPasswordProblem] = useState('')
  const [onDay, setOnDay] = useState(false)
  const running = useRef(false)

  const said = useCallback((error: unknown) => (texts.error as Record<string, string>)[problemCode(error)] ?? texts.error.unknown, [texts])

  useEffect(() => {
    let live = true
    shareApi.sharing(kind, thingId).then(
      (answer) => live && setSharing(answer),
      (error: unknown) => live && setProblem(said(error)),
    )
    return () => {
      live = false
    }
  }, [shareApi, kind, thingId, said])

  // One change at a time (EC-11: a double click makes at most one link); what stands is what the server holds.
  const act = async (action: () => Promise<Sharing>): Promise<boolean> => {
    if (running.current) return false
    running.current = true
    setBusy(true)
    setProblem('')
    try {
      setSharing(await action())
      onChange()
      return true
    } catch (error) {
      setProblem(said(error))
      shareApi.sharing(kind, thingId).then(setSharing, () => undefined)
      return false
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  if (!sharing) {
    return bare && problem ? (
      <Notice tone="danger" testId="share-guest-problem">
        {problem}
      </Notice>
    ) : null
  }
  if (!sharing.guest.offered || !sharing.guest.allowed) {
    // MARK-31: the dialog of an entry says why it is empty; the list's dialog simply has no such part (MARK-12 EC-5).
    return bare ? (
      <Notice tone="warn" testId="share-guest-off">
        {t('entryGuest.off')}
      </Notice>
    ) : null
  }
  const link = sharing.guest.link
  const hasPassword = link?.has_password === true
  const lastDay = link?.expires_on ?? null
  const expiry: Expiry = onDay || lastDay ? 'day' : 'never'

  const savePassword = () => {
    if (!password.trim()) {
      setPasswordProblem(texts.guestPasswordEmpty)
      return
    }
    setPasswordProblem('')
    void act(() => shareApi.setLink(kind, thingId, lastDay, { password })).then((taken) => {
      if (!taken) return
      setPassword('')
      setPasswordOpen(false)
    })
  }

  const chooseExpiry = (value: Expiry) => {
    if (value === 'day') {
      setOnDay(true)
      return
    }
    setOnDay(false)
    const wanted = value === 'never' ? null : dayIn(Number(value))
    if (wanted !== lastDay) void act(() => shareApi.setLink(kind, thingId, wanted))
  }

  return (
    <section className={'flex flex-col gap-3' + (bare ? '' : ' border-0 border-t border-solid border-[var(--nexui-line)] pt-4')} aria-label={texts.guestTitle} data-testid="share-guest">
      {!bare && <h3 className="m-0 text-xs leading-4 font-semibold tracking-[0.08em] text-[var(--nexui-text-muted)] uppercase">{texts.guestTitle}</h3>}
      {problem && (
        <Notice tone="danger" testId="share-guest-problem">
          {problem}
        </Notice>
      )}
      <Checkbox
        label={t('sharing.guestOn')}
        checked={link !== null}
        disabled={busy}
        onChange={(on) => {
          if (on) void act(() => shareApi.setLink(kind, thingId, null))
          else setRevoking(true)
        }}
        testId="share-guest-on"
      />
      {link && (
        <>
          {link.url ? (
            <CopyRow label={texts.guestAddress} value={link.url} testId="share-guest-url" />
          ) : (
            <>
              <Notice tone="warn" testId="share-guest-unreadable">
                {texts.guestUnreadable}
              </Notice>
              <Buttons>
                <Button kind="secondary" icon="RefreshCw" disabled={busy} onClick={() => void act(() => shareApi.renewLink(kind, thingId))} testId="share-guest-renew">
                  {texts.guestRenew}
                </Button>
              </Buttons>
            </>
          )}
          {!link.holds && (
            <span>
              <Badge tone="warn">{texts.guestRunOut}</Badge>
            </span>
          )}
          {sharing.guest.password && (
            <div className="flex flex-col gap-2" data-testid="share-guest-password">
              <Checkbox
                label={texts.guestPassword}
                checked={hasPassword || passwordOpen}
                disabled={busy}
                onChange={(on) => {
                  setPasswordProblem('')
                  setPassword('')
                  setPasswordOpen(on)
                  if (!on && hasPassword) void act(() => shareApi.setLink(kind, thingId, lastDay, { password: null }))
                }}
                testId="share-guest-password-on"
              />
              {(hasPassword || passwordOpen) && (
                <Field
                  label={hasPassword ? texts.guestPasswordNew : texts.guestPasswordField}
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  hints={[hasPassword ? texts.guestPasswordIsSet : texts.guestPasswordHint]}
                  error={passwordProblem || undefined}
                  onChange={(event) => setPassword(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') savePassword()
                  }}
                  action={
                    <Button kind="secondary" size="sm" icon="KeyRound" disabled={busy} onClick={savePassword} testId="share-guest-password-save">
                      {hasPassword ? texts.guestPasswordChange : texts.guestPasswordSave}
                    </Button>
                  }
                  data-testid="share-guest-password-field"
                />
              )}
            </div>
          )}
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-[12rem]">
              <SelectField
                label={t('sharing.expires')}
                value={expiry}
                disabled={busy}
                options={(['never', '1', '7', '30', 'day'] as Expiry[]).map((value) => ({ value, label: t(`sharing.expiresIn.${value}`) }))}
                onChange={(event) => chooseExpiry(event.target.value as Expiry)}
                data-testid="share-guest-expires"
              />
            </div>
            {expiry === 'day' && (
              <div className="w-[12rem]">
                <Field
                  label={texts.guestLastDay}
                  type="date"
                  min={dayIn(0)}
                  defaultValue={lastDay ?? ''}
                  key={lastDay ?? 'none'}
                  lang={i18n.language}
                  onBlur={(event) => {
                    const value = event.target.value
                    if (value && value !== lastDay) void act(() => shareApi.setLink(kind, thingId, value))
                  }}
                  data-testid="share-guest-last-day"
                />
              </div>
            )}
          </div>
          {(sharing.guest.options ?? []).length > 0 && (
            <span role="group" aria-label={texts.guestOptions} className="flex flex-wrap gap-x-5 gap-y-1" data-testid="share-guest-options">
              {(sharing.guest.options ?? []).map((option) => (
                <Checkbox
                  key={option.key}
                  label={optionWord(option, i18n.language)}
                  checked={link.options?.[option.key] ?? option.default}
                  disabled={busy}
                  onChange={(on) => void act(() => shareApi.setLink(kind, thingId, lastDay, { options: { [option.key]: on } }))}
                  testId={`share-guest-option-${option.key}`}
                />
              ))}
            </span>
          )}
        </>
      )}
      <p className="m-0 text-xs leading-5 text-[var(--nexui-text-muted)]" data-testid="share-guest-text">
        {text}
      </p>
      {link && (
        <div className="flex flex-wrap gap-2">
          {/* MARK-31 AC-6: an entry's link gets a new address here; the old one is gone at once. */}
          {bare && link.url && (
            <Button kind="secondary" size="sm" icon="RefreshCw" disabled={busy} onClick={() => void act(() => shareApi.renewLink(kind, thingId))} testId="share-guest-new-address">
              {texts.guestRenew}
            </Button>
          )}
          <Button kind="danger" size="sm" icon="Unlink" disabled={busy} onClick={() => setRevoking(true)} testId="share-guest-revoke">
            {texts.guestRevoke}
          </Button>
        </div>
      )}
      {revoking && (
        <ConfirmDialog
          title={texts.guestRevokeAsk}
          text={texts.guestRevokeText}
          confirm={{ label: texts.guestRevoke, kind: 'danger', icon: 'Unlink' }}
          cancel={texts.cancel}
          closeLabel={kit.close}
          busy={busy}
          onCancel={() => setRevoking(false)}
          onConfirm={() => {
            setRevoking(false)
            setOnDay(false)
            void act(() => shareApi.revokeLink(kind, thingId))
          }}
          testId="share-guest-revoke-ask"
        />
      )}
    </section>
  )
}
