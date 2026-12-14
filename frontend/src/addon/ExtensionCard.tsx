/**
 * Mein Konto › "Erweiterung und Lesezeichen" (drawing I-Lesezeichen, MARK-13 AC-15 to AC-18): the connected
 * browsers with "Trennen", the store of this browser, how to connect a new one, the keys with the way to the browser's
 * settings, where a click on the symbol saves, the bell, and the browser's bookmarks. MARK-14 (Lesezeichen-Skript)
 * docks its own card into the same area.
 */
import { Bookmark, Download, Keyboard, MonitorSmartphone, Plug } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'
import { Button, Card, CheckboxRow, Notice, Row, Rows, SelectField, formatDay, formatTime } from '../vendor/nexui'
import { addonApi, browserOf, STORES, type Connection, type Prefs } from './api'

function when(value: string, language: string): string {
  const moment = new Date(value)
  const today = new Date()
  const sameDay = moment.toDateString() === today.toDateString()
  return sameDay ? formatTime(value, language) : formatDay(value, language)
}

function Keys({ mac }: { mac: boolean }) {
  const { t } = useTranslation()
  return (
    <span className="inline-flex items-center gap-1">
      {[mac ? t('addon.keys.cmd') : t('addon.keys.ctrl'), t('addon.keys.shift')].map((part) => (
        <kbd key={part} className="rounded-[5px] border border-b-2 border-solid border-[var(--nexui-line)] px-1.5 text-xs">
          {part}
        </kbd>
      ))}
    </span>
  )
}

function KeyRow({ label, letter, mac }: { label: string; letter: string; mac: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <span>{label}</span>
      <span className="inline-flex items-center gap-1" data-testid={`key-${letter}`}>
        <Keys mac={mac} />
        <kbd className="rounded-[5px] border border-b-2 border-solid border-[var(--nexui-line)] px-1.5 text-xs">{letter}</kbd>
      </span>
    </div>
  )
}

export function ExtensionCard() {
  const { t, i18n } = useTranslation()
  const [connections, setConnections] = useState<Connection[] | null>(null)
  const [prefs, setPrefs] = useState<Prefs | null>(null)
  const [problem, setProblem] = useState('')
  const browser = browserOf(navigator.userAgent)
  const mac = /Mac/.test(navigator.platform || navigator.userAgent)

  const fail = useCallback((error: unknown) => setProblem(error instanceof ApiError ? errorText(error.code, error.values) : t('errors.network')), [t])

  useEffect(() => {
    let live = true
    Promise.all([addonApi.connections(), addonApi.prefs()])
      .then(([found, values]) => {
        if (!live) return
        setConnections(found.connections)
        setPrefs(values)
      })
      .catch((error) => live && fail(error))
    return () => {
      live = false
    }
  }, [fail])

  const change = (values: { target?: Prefs['target']; bell?: boolean }) => {
    setProblem('')
    addonApi.setPrefs(values).then(setPrefs).catch(fail)
  }
  const disconnect = (row: Connection) => {
    setProblem('')
    addonApi
      .disconnect(row.id)
      .then(() => setConnections((was) => (was ?? []).filter((each) => each.id !== row.id)))
      .catch(fail)
  }

  const place = browser === 'firefox' ? t('addon.keys.firefoxPlace') : browser === 'edge' ? 'edge://extensions/shortcuts' : 'chrome://extensions/shortcuts'
  const [before, after] = t('addon.keys.where', { place: '\u0000' }).split('\u0000')
  const targetValue = prefs ? String(prefs.target) : 'last'
  const options = [
    { value: 'last', label: t('addon.target.last') },
    ...(prefs?.lists ?? []).map((row) => ({ value: String(row.id), label: row.inbox ? t('addon.target.inbox') : row.owner ? `${row.name} · ${row.owner}` : row.name })),
    { value: 'ask', label: t('addon.target.ask') },
  ]

  return (
    <div className="flex flex-col gap-6" data-testid="extension-card">
      {problem && <Notice tone="danger">{problem}</Notice>}
      <Card id="extension-connections" title={t('addon.connections.title')} icon={MonitorSmartphone}>
        {connections === null ? null : connections.length === 0 ? (
          <p className="m-0 text-sm text-[var(--nexui-text-muted)]" data-testid="connections-none">
            {t('addon.connections.none')}
          </p>
        ) : (
          <Rows label={t('addon.connections.title')} testId="connections">
            {connections.map((row) => (
              <Row
                key={row.id}
                icon={Plug}
                name={row.name}
                sub={
                  row.last_used_at
                    ? t('addon.connections.line', { since: formatDay(row.created_at, i18n.language), last: when(row.last_used_at, i18n.language) })
                    : t('addon.connections.lineNever', { since: formatDay(row.created_at, i18n.language) })
                }
                action={
                  <Button kind="secondary" size="sm" icon="Unplug" onClick={() => disconnect(row)} aria-label={t('addon.connections.disconnectLabel', { name: row.name })} testId={`disconnect-${row.id}`}>
                    {t('addon.connections.disconnect')}
                  </Button>
                }
              />
            ))}
          </Rows>
        )}
      </Card>
      <Card id="extension-get" title={t('addon.get.title', { browser: STORES[browser].name })} icon={Download}>
        <div className="flex flex-col gap-3 text-sm">
          <p className="m-0 text-[var(--nexui-text-muted)]">{browser === 'firefox' ? t('addon.get.firefox') : t('addon.get.chromium')}</p>
          <div>
            <Button kind="primary" icon="ExternalLink" href={STORES[browser].url} testId="store-link">
              {t('addon.get.title', { browser: STORES[browser].name })}
            </Button>
          </div>
          <div className="border-t border-solid border-[var(--nexui-line)] pt-3">
            <p className="m-0 font-medium">{t('addon.connect.title')}</p>
            <p className="m-0 mt-1 text-[var(--nexui-text-muted)]" data-testid="connect-text">
              {t('addon.connect.text', { server: window.location.host })}
            </p>
          </div>
        </div>
      </Card>
      <Card id="extension-keys" title={t('addon.keys.title')} icon={Keyboard}>
        <div className="flex flex-col gap-3">
          <KeyRow label={t('addon.keys.list')} letter="S" mac={mac} />
          <KeyRow label={t('addon.keys.area')} letter="B" mac={mac} />
          <p className="m-0 text-[13px] text-[var(--nexui-text-muted)]" data-testid="keys-where">
            {before}
            <code>{place}</code>
            {after}
          </p>
          {prefs && (
            <>
              <SelectField
                label={t('addon.target.label')}
                hints={[t('addon.target.hint')]}
                aria-label={t('addon.target.aria')}
                options={options}
                value={targetValue}
                onChange={(event) => {
                  const value = event.target.value
                  change({ target: value === 'last' || value === 'ask' ? value : Number(value) })
                }}
                data-testid="target"
              />
              <CheckboxRow label={t('addon.bell')} checked={prefs.bell} onChange={(checked) => change({ bell: checked })} testId="bell" />
            </>
          )}
        </div>
      </Card>
      <Card id="extension-bookmarks" title={t('addon.bookmarks.title')} icon={Bookmark}>
        <div className="flex flex-col gap-2 text-sm">
          <p className="m-0" data-testid="bookmarks-import">
            {t('addon.bookmarks.before')}{' '}
            <Link to="/settings/import-export" className="text-accent-400 underline">
              {t('addon.bookmarks.link')}
            </Link>
            {t('addon.bookmarks.after').startsWith('.') ? '' : ' '}
            {t('addon.bookmarks.after')}
          </p>
          <p className="m-0 text-[var(--nexui-text-muted)]" data-testid="bookmarks-no-right">
            {t('addon.bookmarks.noRight')}
          </p>
        </div>
      </Card>
    </div>
  )
}
