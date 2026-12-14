/**
 * "Archivkopien neu anlegen" (MARK-36 AC-4): how many entries get a new version, the box "Unterlisten einschließen"
 * (only when the list has some the person may edit), which are left out and why, about how much room it takes, and
 * the sentence that older versions go by the list's keeping (EC-11: an unchanged page gets one too). The same dialog
 * for a list's menu, the selection's "Neu archivieren" (MARK-19) and the operator's "Alle Einträge neu archivieren".
 */
import { Archive, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Dialog } from '../components/Dialog'
import { newKey } from '../entries/bus'
import { bytes } from '../lib/format'
import { Button, Buttons, CheckboxRow, Notice } from '../vendor/nexui'
import { REARCHIVE_OPEN, REASONS, rearchiveApi, rearchiveChanged, type Job, type Plan, type Scope } from './api'
import { failText } from './words'

export function RearchiveDialog({ scope, onClose, onStarted }: { scope: Scope; onClose: () => void; onStarted?: (job: Job | null) => void }) {
  const { t, i18n } = useTranslation()
  const [sublists, setSublists] = useState(scope.kind === 'list' && Boolean(scope.sublists))
  const [plan, setPlan] = useState<Plan | null>(null)
  const [problem, setProblem] = useState('')
  const [loadFailure, setLoadFailure] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [key] = useState(newKey)
  const asked: Scope = scope.kind === 'list' ? { ...scope, sublists } : scope
  const askedKey = JSON.stringify(asked)

  useEffect(() => {
    let live = true
    // The old answer stays until the new one is there, so the box under the pointer does not jump away.
    setLoading(true)
    setLoadFailure(null)
    rearchiveApi
      .plan(JSON.parse(askedKey) as Scope)
      .then((found) => {
        if (live) setPlan({ count: found.count ?? 0, skipped: found.skipped ?? {}, has_sublists: Boolean(found.has_sublists), bytes: found.bytes ?? 0 })
      })
      .catch((failure: unknown) => {
        if (live) setLoadFailure(failure)
      })
      .finally(() => {
        if (live) setLoading(false)
      })
    return () => {
      live = false
    }
  }, [askedKey])

  const start = async () => {
    if (busy || loading || !plan || plan.count === 0) return
    setBusy(true)
    setProblem('')
    try {
      const answer = await rearchiveApi.start(asked, key)
      rearchiveChanged()
      onStarted?.(answer.job)
      onClose()
    } catch (failure) {
      setProblem(failText(failure, t, 'rearchive.dialog.offline'))
      setBusy(false)
    }
  }

  const shownProblem = problem || (loadFailure ? failText(loadFailure, t) : '')
  const left = plan ? REASONS.filter((reason) => (plan.skipped[reason] ?? 0) > 0) : []
  return (
    <Dialog title={scope.kind === 'all' ? t('rearchive.dialog.titleAll') : t('rearchive.dialog.title')} onClose={onClose} lead={<Archive className="h-4 w-4 text-accent-500" aria-hidden />}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          void start()
        }}
        data-testid="rearchive-dialog"
      >
        {plan === null && !shownProblem && (
          <p className="m-0 text-sm text-mist-500" role="status" data-testid="rearchive-loading">
            {t('rearchive.dialog.loading')}
          </p>
        )}
        {plan && (
          <>
            <p className="m-0 text-[15px] font-semibold text-mist-100" data-testid="rearchive-question">
              {plan.count > 0 ? t('rearchive.dialog.question', { count: plan.count }) : t('rearchive.dialog.nothing')}
            </p>
            {scope.kind === 'list' && (plan.has_sublists || sublists) && (
              <CheckboxRow label={t('rearchive.dialog.sublists')} checked={sublists} onChange={setSublists} testId="rearchive-sublists" />
            )}
            {left.length > 0 && (
              <p className="m-0 text-sm text-mist-400" data-testid="rearchive-skipped">
                {t('rearchive.dialog.skipped', { list: left.map((reason) => t(`rearchive.reason.${reason}`, { count: plan.skipped[reason] })).join(', ') })}
              </p>
            )}
            {plan.count > 0 && (
              <>
                <p className="m-0 text-sm text-mist-400" data-testid="rearchive-size">
                  {t('rearchive.dialog.size', { size: bytes(plan.bytes, i18n.language) })}
                </p>
                <p className="m-0 text-xs text-mist-500" data-testid="rearchive-keep">
                  {t('rearchive.dialog.keep')}
                </p>
              </>
            )}
          </>
        )}
        {shownProblem && <Notice tone="danger" testId="rearchive-problem">{shownProblem}</Notice>}
        <Buttons>
          <Button kind="secondary" icon={X} onClick={onClose} testId="rearchive-cancel">
            {t('common.cancel')}
          </Button>
          <Button kind="primary" icon={Archive} type="submit" busy={busy} disabled={loading || !plan || plan.count === 0} testId="rearchive-start">
            {t('rearchive.dialog.start')}
          </Button>
        </Buttons>
      </form>
    </Dialog>
  )
}

/** Over every page: the dialog when a list's menu or the operator's card asks for it (`REARCHIVE_OPEN`). */
export function RearchivePart() {
  const [scope, setScope] = useState<Scope | null>(null)
  useEffect(() => {
    const open = (event: Event) => setScope((event as CustomEvent<Scope>).detail)
    window.addEventListener(REARCHIVE_OPEN, open)
    return () => window.removeEventListener(REARCHIVE_OPEN, open)
  }, [])
  if (scope === null) return null
  return <RearchiveDialog key={JSON.stringify(scope)} scope={scope} onClose={() => setScope(null)} />
}
