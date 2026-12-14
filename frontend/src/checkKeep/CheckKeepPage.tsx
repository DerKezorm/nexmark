/**
 * Server › "Prüfen und Aufbewahren" (MARK-18): the numbers on top (watchers, checks, errors, the page browser), then
 * Prüfen, Höflich abrufen, Heimnetz and Aufbewahren with the room on the disk, "Speichern" and "Verwerfen" for the
 * whole set. Lower limits that delete versions ask first, with how many and how much room (EC-1). Only operators see
 * the area (AC-4; the frame hides the server's areas from members, the server answers them 403).
 */
import { Archive, Gauge, Hand, House } from 'lucide-react'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { ApiError } from '../api/client'
import { bytes } from '../lib/format'
import { problemText } from '../lib/errors'
import { Button, Buttons, Card, CheckboxRow, ConfirmDialog, Field, Notice, SelectField, formatTime } from '../vendor/nexui'
import { BOUNDS, EVERY, KEEP_AGE, KEEP_VERSIONS, checkKeepApi, type CheckKeepView, type NumberKey, type Values } from './api'

type Draft = Omit<Values, NumberKey> & Record<NumberKey, string>

const NUMBERS: NumberKey[] = ['dead_after', 'fetch_parallel', 'site_gap']

function draftOf(values: Values): Draft {
  return { ...values, dead_after: String(values.dead_after), fetch_parallel: String(values.fetch_parallel), site_gap: String(values.site_gap) }
}

/** The number a field holds, or null when it is empty, not a whole number or out of its bounds (EC-5). */
function numberOf(key: NumberKey, text: string): number | null {
  if (!/^\d+$/.test(text.trim())) return null
  const value = Number(text.trim())
  const [low, high] = BOUNDS[key]
  return value >= low && value <= high ? value : null
}

function valuesOf(draft: Draft): Values | null {
  const numbers = NUMBERS.map((key) => numberOf(key, draft[key]))
  if (numbers.some((value) => value === null)) return null
  const [deadAfter, parallel, gap] = numbers as number[]
  return { ...draft, dead_after: deadAfter, fetch_parallel: parallel, site_gap: gap }
}

function same(a: Draft, b: Draft): boolean {
  return (Object.keys(a) as (keyof Draft)[]).every((key) => a[key] === b[key])
}

export function CheckKeepPage() {
  const { t, i18n } = useTranslation()
  const [view, setView] = useState<CheckKeepView | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [touched, setTouched] = useState<Partial<Record<NumberKey, boolean>>>({})
  const [fieldError, setFieldError] = useState<{ field: string } | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [asking, setAsking] = useState<{ versions: number; size: number } | null>(null)

  const take = useCallback((found: CheckKeepView) => {
    setView(found)
    setDraft(draftOf(found.values))
    setTouched({})
    setFieldError(null)
  }, [])

  useEffect(() => {
    let live = true
    checkKeepApi
      .read()
      .then((found) => live && take(found))
      .catch((error: unknown) => live && setProblem(problemText(error)))
    return () => {
      live = false
    }
  }, [take])

  if (!view || !draft) {
    return problem ? <Notice tone="danger">{problem}</Notice> : null
  }

  const stored = draftOf(view.values)
  const dirty = !same(draft, stored)
  const ready = valuesOf(draft)
  const change = (part: Partial<Draft>) => {
    setDraft({ ...draft, ...part })
    setSaved(false)
    setProblem('')
    setFieldError(null)
  }
  const numberError = (key: NumberKey) =>
    (touched[key] && numberOf(key, draft[key]) === null) || fieldError?.field === key ? t(`checkKeep.invalid.${key}`) : undefined
  const choiceError = (key: keyof Values) => (fieldError?.field === key ? t('errors.invalid_setting') : undefined)

  const save = async (confirm: boolean) => {
    if (!ready) {
      setTouched({ dead_after: true, fetch_parallel: true, site_gap: true })
      return
    }
    setBusy(true)
    setProblem('')
    try {
      take(await checkKeepApi.save(ready, confirm))
      setAsking(null)
      setSaved(true)
    } catch (error) {
      if (error instanceof ApiError && error.code === 'keep_less') {
        setAsking({ versions: Number(error.values.versions ?? 0), size: Number(error.values.bytes ?? 0) })
      } else if (error instanceof ApiError && error.code === 'invalid_setting') {
        setAsking(null)
        setFieldError({ field: String(error.values.field ?? '') })
      } else {
        setAsking(null)
        setProblem(problemText(error))
      }
    } finally {
      setBusy(false)
    }
  }

  const discard = () => {
    setDraft(stored)
    setTouched({})
    setFieldError(null)
    setProblem('')
    setSaved(false)
  }

  const numberField = (key: NumberKey, label: string, unit: string, hint?: string) => (
    <div className="flex flex-col gap-1">
      <div className="flex items-start gap-3">
        <div className="w-48 shrink-0">
          <Field
            label={label}
            inputMode="numeric"
            value={draft[key]}
            error={numberError(key)}
            aria-describedby={hint ? `check-keep-${key}-hint` : undefined}
            onChange={(event) => change({ [key]: event.target.value } as Partial<Draft>)}
            onBlur={() => setTouched({ ...touched, [key]: true })}
            data-testid={`check-keep-${key}`}
          />
        </div>
        <span className="pt-[34px] text-sm leading-5 text-mist-500">{unit}</span>
      </div>
      {hint && (
        <p id={`check-keep-${key}-hint`} className="m-0 text-xs leading-4 text-mist-500">
          {hint}
        </p>
      )}
    </div>
  )

  return (
    <div className="flex flex-col gap-6" data-testid="check-keep">
      <Numbers view={view} />
      {view.space.full && (
        <Notice tone="warn" title={t('checkKeep.full.title')} testId="check-keep-full">
          {t('checkKeep.full.text')}
        </Notice>
      )}

      <Card id="check-keep-check" title={t('checkKeep.check.title')} icon={Gauge}>
        <div className="flex flex-col gap-4">
          <SelectField
            label={t('checkKeep.check.shortest')}
            hints={[t('checkKeep.check.shortestHint')]}
            error={choiceError('shortest_interval')}
            value={draft.shortest_interval}
            options={EVERY.map((every) => ({ value: every, label: t(`checkKeep.every.${every}`) }))}
            onChange={(event) => change({ shortest_interval: event.target.value as Values['shortest_interval'] })}
            data-testid="check-keep-shortest"
          />
          {numberField('dead_after', t('checkKeep.check.deadAfter'), t('checkKeep.check.deadAfterUnit'), t('checkKeep.check.deadAfterHint'))}
          <CheckboxRow
            label={t('checkKeep.check.browser')}
            hint={t('checkKeep.check.browserHint')}
            checked={draft.page_browser}
            onChange={(checked) => change({ page_browser: checked })}
            testId="check-keep-browser"
          />
        </div>
      </Card>

      <Card id="check-keep-polite" title={t('checkKeep.polite.title')} icon={Hand}>
        <div className="flex flex-col gap-4">
          <p className="m-0 text-sm leading-[1.55] text-mist-500" data-testid="check-keep-polite-text">
            {t('checkKeep.polite.text')}
          </p>
          {numberField('fetch_parallel', t('checkKeep.polite.parallel'), t('checkKeep.polite.parallelUnit'))}
          {numberField('site_gap', t('checkKeep.polite.gap'), t('checkKeep.polite.gapUnit'), t('checkKeep.polite.gapHint'))}
        </div>
      </Card>

      <Card id="check-keep-home" title={t('checkKeep.home.title')} icon={House}>
        <CheckboxRow
          label={t('checkKeep.home.allow')}
          hint={t('checkKeep.home.hint')}
          checked={draft.home_network}
          onChange={(checked) => change({ home_network: checked })}
          testId="check-keep-home"
        />
      </Card>

      <Card id="check-keep-keep" title={t('checkKeep.keep.title')} icon={Archive}>
        <div className="flex flex-col gap-4">
          <Room view={view} language={i18n.language} />
          <SelectField
            label={t('checkKeep.keep.versions')}
            hints={[t('checkKeep.keep.versionsHint')]}
            error={choiceError('keep_versions')}
            value={draft.keep_versions}
            options={KEEP_VERSIONS.map((keep) => ({ value: keep, label: t(`checkKeep.versions.${keep}`) }))}
            onChange={(event) => change({ keep_versions: event.target.value as Values['keep_versions'] })}
            data-testid="check-keep-versions"
          />
          <SelectField
            label={t('checkKeep.keep.text')}
            hints={[t('checkKeep.keep.textHint')]}
            error={choiceError('keep_text')}
            value={draft.keep_text}
            options={KEEP_AGE.map((age) => ({ value: age, label: t(`checkKeep.age.${age}`) }))}
            onChange={(event) => change({ keep_text: event.target.value as Values['keep_text'] })}
            data-testid="check-keep-text"
          />
          <SelectField
            label={t('checkKeep.keep.shots')}
            hints={[t('checkKeep.keep.shotsHint')]}
            error={choiceError('keep_shots')}
            value={draft.keep_shots}
            options={KEEP_AGE.map((age) => ({ value: age, label: t(`checkKeep.age.${age}`) }))}
            onChange={(event) => change({ keep_shots: event.target.value as Values['keep_shots'] })}
            data-testid="check-keep-shots"
          />
          <CheckboxRow
            label={t('checkKeep.keep.pdf')}
            hint={t('checkKeep.keep.copyHint')}
            checked={draft.page_pdf}
            onChange={(checked) => change({ page_pdf: checked })}
            testId="check-keep-pdf"
          />
          <CheckboxRow
            label={t('checkKeep.keep.html')}
            hint={t('checkKeep.keep.copyHint')}
            checked={draft.page_html}
            onChange={(checked) => change({ page_html: checked })}
            testId="check-keep-html"
          />
          <CheckboxRow
            label={t('checkKeep.keep.dead')}
            hint={t('checkKeep.keep.deadHint')}
            checked={draft.keep_dead}
            onChange={(checked) => change({ keep_dead: checked })}
            testId="check-keep-dead"
          />
          <p className="m-0 text-xs leading-5 text-mist-500">{t('checkKeep.keep.fullHint')}</p>
          <p className="m-0 text-xs leading-5 text-mist-500" data-testid="check-keep-no-limits">
            {t('checkKeep.keep.noLimits')}
          </p>
        </div>
      </Card>

      {problem && <Notice tone="danger">{problem}</Notice>}
      <div className="flex flex-wrap items-center justify-end gap-3">
        {saved && !dirty && (
          <span role="status" className="text-sm text-mist-500" data-testid="check-keep-saved">
            {t('settings.saved')}
          </span>
        )}
        <Buttons end>
          <Button kind="secondary" icon="Undo2" disabled={!dirty || busy} onClick={discard} testId="check-keep-discard">
            {t('checkKeep.discard')}
          </Button>
          <Button kind="primary" icon="Check" busy={busy} disabled={!dirty} onClick={() => void save(false)} testId="check-keep-save">
            {t('checkKeep.save')}
          </Button>
        </Buttons>
      </div>

      {asking && (
        <ConfirmDialog
          title={t('checkKeep.confirm.title')}
          text={t('checkKeep.confirm.text', { count: asking.versions, size: bytes(asking.size, i18n.language) })}
          confirm={{ label: t('checkKeep.confirm.go'), kind: 'danger', icon: 'Trash2' }}
          cancel={t('common.cancel')}
          closeLabel={t('common.close')}
          busy={busy}
          onConfirm={() => void save(true)}
          onCancel={() => setAsking(null)}
          testId="check-keep-confirm"
        />
      )}
    </div>
  )
}

/** The four numbers on top (AC-5, EC-6). */
function Numbers({ view }: { view: CheckKeepView }) {
  const { t, i18n } = useTranslation()
  const { metrics } = view
  const tile = (testId: string, label: string, value: string, below: ReactNode, tone = '') => (
    <div className="nn-card flex min-w-[150px] flex-[1_1_150px] flex-col gap-1 px-4 py-3" data-testid={testId}>
      <span className="text-xs text-mist-500">{label}</span>
      <span className={`text-[22px] leading-7 font-bold ${tone}`}>{value}</span>
      <span className="text-xs text-mist-500">{below}</span>
    </div>
  )
  const browserTone = metrics.browser === 'running' ? 'text-ok-500' : metrics.browser === 'stopped' ? 'text-bad-500' : ''
  return (
    <div role="status" className="flex flex-wrap gap-2.5" data-testid="check-keep-numbers">
      {tile('check-keep-watchers', t('checkKeep.numbers.watchers'), String(metrics.watchers), t('checkKeep.numbers.accounts', { count: metrics.accounts }))}
      {tile(
        'check-keep-checks',
        t('checkKeep.numbers.checks'),
        String(metrics.checks_today),
        metrics.next_check ? t('checkKeep.numbers.next', { time: formatTime(metrics.next_check, i18n.language) }) : t('checkKeep.numbers.noNext'),
      )}
      {tile(
        'check-keep-errors',
        t('checkKeep.numbers.errors'),
        String(metrics.errors_today),
        <Link to="/settings/log" className="text-accent-400" data-testid="check-keep-log">
          {t('checkKeep.numbers.log')}
        </Link>,
        metrics.errors_today > 0 ? 'text-warn-500' : '',
      )}
      {tile('check-keep-browser-state', t('checkKeep.numbers.browser'), t(`checkKeep.browser.${metrics.browser}`), t(`checkKeep.browserLine.${metrics.browser}`), browserTone)}
    </div>
  )
}

/** Taken, free, and the parts as a bar (AC-3). */
function Room({ view, language }: { view: CheckKeepView; language: string }) {
  const { t } = useTranslation()
  const { space } = view
  const whole = Math.max(1, space.used + space.free)
  const parts = [
    { key: 'archives', size: space.archives, color: 'bg-accent-500' },
    { key: 'screenshots', size: space.screenshots, color: 'bg-accent-500/55' },
    { key: 'database', size: space.database, color: 'bg-accent-500/25' },
  ] as const
  const words = parts.map((part) => t(`checkKeep.keep.${part.key}`, { size: bytes(part.size, language) }))
  return (
    <div className="flex flex-col gap-2" data-testid="check-keep-room">
      <div className="flex flex-wrap justify-between gap-2 text-[13px]">
        <span className="font-semibold" data-testid="check-keep-used">
          {t('checkKeep.keep.used', { size: bytes(space.used, language) })}
        </span>
        <span className="text-mist-500" data-testid="check-keep-free">
          {t('checkKeep.keep.free', { size: bytes(space.free, language) })}
        </span>
      </div>
      <div role="img" aria-label={words.join(', ')} className="flex h-3 overflow-hidden rounded-full bg-ink-700">
        {parts.map((part) => (
          <span key={part.key} className={part.color} style={{ width: `${(part.size / whole) * 100}%` }} />
        ))}
      </div>
      <div className="flex flex-wrap gap-4 text-xs text-mist-500">
        {parts.map((part, index) => (
          <span key={part.key} className="inline-flex items-center gap-1.5" data-testid={`check-keep-part-${part.key}`}>
            <span aria-hidden className={`h-2.5 w-2.5 rounded-[3px] ${part.color}`} />
            {words[index]}
          </span>
        ))}
      </div>
    </div>
  )
}
