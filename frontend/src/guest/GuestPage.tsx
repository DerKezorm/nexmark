/**
 * The page of a list's link for guests (MARK-12, drawings G-Gast, G-Gast-Zustaende, H-Gast), without an account:
 * "Ansicht für Gäste · ohne Anmeldung", the list's name with its owner, the number of entries and the last change,
 * a search in what the guest sees (AC-9), per entry the title, the site, the preview, the current price where a price
 * watcher keeps one, "Seite antwortet nicht mehr", the note only with "Notizen zeigen", "Öffnen ↗" (AC-2, AC-6); the
 * states "geschützt" (AC-5), "Zu viele Versuche" (EC-1), "Dieser Link gilt nicht mehr" (AC-4, EC-6) and the empty list
 * (EC-4). Always light (AC-8), in the browser's language where nexmark has it, else English (AC-13). Everything the
 * owner wrote is text; only http and https links open (EC-7). One column on a phone (EC-10).
 */
import { BookOpen, ExternalLink, FileText, Globe, ImageOff, Lock, LockOpen, RotateCw, Rss, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Logo } from '../components/Logo'
import { changeLanguage } from '../i18n'
import { holdLight } from '../lib/theme'
import { useTitle } from '../lib/title'
import { EntryMark } from '../entries/look'
import { ListMark } from '../lists/parts'
import { Button, Field, SearchField, formatDay, formatTime } from '../vendor/nexui'
import { guestApi, type GuestArchive, type GuestEntry, type GuestEntryPage, type GuestPage as Page, type GuestReading } from './api'
import { matches, openable } from './words'
import { MARK_DOT } from '../reading/colors'
import { FileKind } from '../entries/parts'

type Shown = Page | { state: 'gone' } | { state: 'problem' } | null

/** The browser's languages in order, the first nexmark has (also one the operator added), else English (AC-13). */
async function browserLanguage(): Promise<void> {
  const wanted = navigator.languages?.length ? navigator.languages : [navigator.language]
  for (const language of wanted) {
    const code = (language ?? '').toLowerCase().split(/[-_]/)[0]
    if (code && (await changeLanguage(code, false))) return
  }
  await changeLanguage('en', false)
}

function Frame({ children }: { children: ReactNode }) {
  const { t } = useTranslation()
  return (
    <main className="min-h-dvh bg-ink-900 px-4 py-6 text-mist-100 sm:py-10" data-testid="guest-page">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <Logo size={26} />
          <span className="inline-flex items-center gap-1.5 rounded-full border border-solid border-ink-600 px-3 py-1 text-xs text-mist-400" data-testid="guest-badge">
            <Globe aria-hidden className="h-3.5 w-3.5" />
            {t('guest.badge')}
          </span>
        </header>
        {children}
      </div>
    </main>
  )
}

function State({ title, text, icon, children, testId }: { title: string; text: ReactNode; icon?: ReactNode; children?: ReactNode; testId: string }) {
  return (
    <section className="nn-card mx-auto flex w-full max-w-md flex-col gap-3 p-6" data-testid={testId}>
      {icon}
      <h1 className="m-0 text-lg font-semibold text-mist-100 nn-wrap">{title}</h1>
      <p className="m-0 text-sm text-mist-300 nn-wrap">{text}</p>
      {children}
    </section>
  )
}

function Price({ entry }: { entry: Pick<GuestEntry, 'price' | 'price_text'> }) {
  const { i18n } = useTranslation()
  if (entry.price === null) return null
  const text = entry.price_text || new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2 }).format(entry.price)
  return (
    <span className="text-sm font-semibold text-mist-100" data-testid="guest-price">
      {text}
    </span>
  )
}

/** "Öffnen ↗" in a new tab: beside the entry on a wide screen, under its facts on a phone (EC-10). */
function OpenLink({ url, className }: { url: string; className: string }) {
  const { t } = useTranslation()
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className={`${className} shrink-0 items-center gap-1 self-start whitespace-nowrap rounded-lg px-2 py-1 text-sm text-accent-400 hover:bg-ink-800 max-sm:-ml-2`}
      data-testid="guest-open"
    >
      {t('guest.open')}
      <ExternalLink aria-hidden className="h-3.5 w-3.5" />
    </a>
  )
}

function Row({ entry, notes }: { entry: GuestEntry; notes: boolean }) {
  const { t } = useTranslation()
  const [broken, setBroken] = useState(false)
  return (
    <li className="nn-card flex min-w-0 gap-3 p-3" data-testid="guest-entry">
      <div className="flex h-12 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-ink-800 sm:h-16 sm:w-24">
        {entry.preview && !broken ? (
          <img src={entry.preview} alt="" loading="lazy" className="h-full w-full object-cover" onError={() => setBroken(true)} data-testid="guest-preview" />
        ) : (
          <ImageOff aria-hidden className="h-5 w-5 text-mist-500" />
        )}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex min-w-0 items-start gap-1.5">
          <EntryMark entry={entry} size={15} className="mt-[2px] text-mist-100" />
          <span className="line-clamp-2 min-w-0 break-words text-sm font-medium text-mist-100" data-testid="guest-title">
            {entry.title}
          </span>
        </span>
        <span className="flex min-w-0 items-center gap-1 text-xs text-mist-400" data-testid="guest-host">
          {entry.file && <FileKind kind={entry.file} />}
          <span className="truncate">{entry.host}</span>
        </span>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Price entry={entry} />
          {entry.dead && (
            <span className="text-xs font-medium text-bad-500" data-testid="guest-dead">
              {t('guest.dead')}
            </span>
          )}
        </div>
        {openable(entry.url) && <OpenLink url={entry.url} className="inline-flex self-start sm:hidden" />}
        {notes && entry.note && (
          <p className="m-0 line-clamp-4 whitespace-pre-line break-words text-xs text-mist-300" data-testid="guest-note">
            {t('guest.note', { note: entry.note })}
          </p>
        )}
        {notes && entry.highlights && <Highlights marks={entry.highlights} />}
      </div>
      {openable(entry.url) && <OpenLink url={entry.url} className="hidden sm:inline-flex" />}
    </li>
  )
}

function Open({ page }: { page: Extract<Page, { state: 'open'; kind?: undefined }> }) {
  const { t, i18n } = useTranslation()
  const [words, setWords] = useState('')
  // "Neueste zuerst" as the server sends them, or the list's own order (MARK-28 AC-9).
  const [sort, setSort] = useState<'newest' | 'custom'>('newest')
  const found = useMemo(() => {
    const shown = page.entries.filter((entry) => matches(entry, words))
    if (sort !== 'custom' || !page.order) return shown
    const place = new Map(page.order.map((id, index) => [id, index]))
    return [...shown].sort((one, other) => (place.get(one.id) ?? 0) - (place.get(other.id) ?? 0))
  }, [page.entries, page.order, words, sort])
  return (
    <>
      <section className="flex flex-col gap-1">
        <h1 className="m-0 flex min-w-0 items-center gap-2 text-xl font-semibold text-mist-100 sm:text-2xl" data-testid="guest-heading">
          <span className="shrink-0" data-testid="guest-mark">
            <ListMark list={{ color: page.list.color, symbol: page.list.symbol, inbox: false }} size={22} />
          </span>
          <span className="min-w-0 nn-wrap">{t('guest.heading', { list: page.list.name, owner: page.list.owner })}</span>
        </h1>
        <p className="m-0 text-sm text-mist-400" data-testid="guest-facts">
          {t('guest.count', { count: page.list.count })} · {t('guest.changed', { day: formatDay(page.list.changed_at, i18n.language) })}
        </p>
      </section>
      {page.entries.length === 0 ? (
        <p className="nn-card m-0 p-6 text-sm text-mist-300" data-testid="guest-empty">
          {t('guest.empty')}
        </p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <div className="min-w-0 flex-1">
              <SearchField value={words} onValue={setWords} label={t('guest.search')} placeholder={t('guest.search')} testId="guest-search" />
            </div>
            {page.order && (
              <label className="inline-flex items-center gap-2 text-xs text-mist-500">
                {t('guest.sort.label')}
                <select className="nn-field h-8 py-0 text-[13px]" value={sort} onChange={(event) => setSort(event.target.value as 'newest' | 'custom')} data-testid="guest-sort">
                  <option value="newest">{t('guest.sort.newest')}</option>
                  <option value="custom">{t('guest.sort.custom')}</option>
                </select>
              </label>
            )}
          </div>
          {found.length === 0 ? (
            <p className="m-0 text-sm text-mist-400" data-testid="guest-nothing">
              {t('guest.nothing')}
            </p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-2 p-0" data-testid="guest-entries">
              {found.map((entry) => (
                <Row key={entry.id} entry={entry} notes={page.list.show_notes} />
              ))}
            </ul>
          )}
        </>
      )}
      {page.feeds && (
        <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-mist-400" data-testid="guest-feeds">
          <Rss aria-hidden className="h-3.5 w-3.5" />
          <span>{t('guest.feeds')}</span>
          <a className="underline underline-offset-2 hover:text-mist-100" href={page.feeds.rss} type="application/rss+xml" data-testid="guest-feed-rss">
            RSS
          </a>
          <a className="underline underline-offset-2 hover:text-mist-100" href={page.feeds.atom} type="application/atom+xml" data-testid="guest-feed-atom">
            Atom
          </a>
        </p>
      )}
      <p className="m-0 text-xs text-mist-500" data-testid="guest-footer">
        {t('guest.footer')}
      </p>
    </>
  )
}

function Highlights({ marks }: { marks: NonNullable<GuestEntry['highlights']> }) {
  const { t } = useTranslation()
  if (marks.length === 0) return null
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={t('guest.highlights')} data-testid="guest-highlights">
      {marks.map((mark, index) => (
        <li key={index} className="border-l-[3px] pl-2 text-xs" style={{ borderColor: MARK_DOT[mark.color] ?? MARK_DOT.yellow }}>
          <span className="line-clamp-3 break-words text-mist-200">„{mark.text}“</span>
          {mark.note && <span className="line-clamp-2 break-words text-mist-400">{mark.note}</span>}
        </li>
      ))}
    </ul>
  )
}

const READ_CLASS: Record<string, string> = {
  h2: 'text-lg font-semibold',
  h3: 'text-base font-semibold',
  h4: 'text-sm font-semibold',
  li: 'pl-4',
  quote: 'border-l-2 border-ink-600 pl-3 italic',
  pre: 'whitespace-pre-wrap font-mono text-xs',
}

/** "Lesen" (MARK-31 AC-4): the reading text of the newest version, plain, nothing to mark. */
function Reading({ token, onClose }: { token: string; onClose: () => void }) {
  const { t } = useTranslation()
  const [read, setRead] = useState<GuestReading | null | 'problem'>(null)
  useEffect(() => {
    guestApi.read(token).then(setRead, () => setRead('problem'))
  }, [token])
  return (
    <section className="nn-card flex flex-col gap-3 p-4 sm:p-6" data-testid="guest-reading">
      <div className="flex items-center justify-between gap-2">
        <h2 className="m-0 text-sm font-semibold text-mist-300">{t('guest.entry.read')}</h2>
        <Button kind="secondary" size="sm" icon={X} onClick={onClose} testId="guest-reading-close">
          {t('guest.entry.readClose')}
        </Button>
      </div>
      {read === 'problem' && <p className="m-0 text-sm text-mist-300">{t('guest.problem')}</p>}
      {read && read !== 'problem' && read.blocks.length === 0 && <p className="m-0 text-sm text-mist-300">{t('guest.entry.noText')}</p>}
      {read && read !== 'problem' && (
        <article className="flex flex-col gap-3 text-[15px] leading-7 text-mist-100">
          {read.blocks.map((block, index) => (
            <p key={index} className={'m-0 break-words ' + (READ_CLASS[block.k] ?? '')}>
              {block.x}
            </p>
          ))}
        </article>
      )}
    </section>
  )
}

function Archive({ token, archive }: { token: string; archive: GuestArchive | null }) {
  const { t, i18n } = useTranslation()
  const [reading, setReading] = useState(false)
  if (!archive) {
    return (
      <p className="nn-card m-0 p-4 text-sm text-mist-300" data-testid="guest-no-archive">
        {t('guest.entry.noArchive')}
      </p>
    )
  }
  const opens = archive.copy ?? archive.file
  return (
    <section className="flex flex-col gap-3" data-testid="guest-archive">
      <h2 className="m-0 text-sm font-semibold text-mist-300" data-testid="guest-archive-at">
        {t('guest.entry.archiveAt', { day: formatDay(archive.at, i18n.language) })}
        {archive.from_browser && (
          <span className="ml-2 text-xs font-normal text-mist-500" data-testid="guest-from-browser">
            {`${t('archive.fromBrowser.mark')}${archive.shot ? ` · ${t('archive.fromBrowser.visible')}` : ''}`}
          </span>
        )}
      </h2>
      {archive.shot && (
        <a href={opens ?? archive.shot} target="_blank" rel="noopener noreferrer" className="block overflow-hidden rounded-lg border border-solid border-ink-700">
          <img src={archive.shot} alt={t('guest.entry.shot')} loading="lazy" className="block max-h-[28rem] w-full object-cover object-top" data-testid="guest-shot" />
        </a>
      )}
      <div className="flex flex-wrap gap-2">
        {archive.copy && (
          <a href={archive.copy} target="_blank" rel="noopener noreferrer" className="nn-btn nn-btn-secondary" data-testid="guest-copy">
            <ExternalLink aria-hidden className="h-4 w-4" />
            {t('guest.entry.openCopy')}
          </a>
        )}
        {archive.file && (
          <a href={archive.file} target="_blank" rel="noopener noreferrer" className="nn-btn nn-btn-secondary" data-testid="guest-file">
            <FileText aria-hidden className="h-4 w-4" />
            {t('guest.entry.openFile')}
          </a>
        )}
        {archive.read && !reading && (
          <Button kind="secondary" icon={BookOpen} onClick={() => setReading(true)} testId="guest-read">
            {t('guest.entry.read')}
          </Button>
        )}
      </div>
      {reading && <Reading token={token} onClose={() => setReading(false)} />}
    </section>
  )
}

/** The page of one entry behind its own link (MARK-31 AC-2 to AC-4, EC-6): no list, no owner, no other entry. */
function EntryOpen({ token, page }: { token: string; page: GuestEntryPage }) {
  const { t } = useTranslation()
  const [broken, setBroken] = useState(false)
  const entry = page.entry
  return (
    <>
      <section className="nn-card flex min-w-0 flex-col gap-4 p-4 sm:flex-row sm:p-5" data-testid="guest-entry-alone">
        <div className="flex aspect-[4/3] w-full shrink-0 items-center justify-center overflow-hidden rounded-lg bg-ink-800 sm:w-48">
          {entry.preview && !broken ? (
            <img src={entry.preview} alt="" className="h-full w-full object-cover" onError={() => setBroken(true)} data-testid="guest-preview" />
          ) : (
            <ImageOff aria-hidden className="h-6 w-6 text-mist-500" />
          )}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <h1 className="m-0 text-xl font-semibold text-mist-100 nn-wrap" data-testid="guest-title">
            <EntryMark entry={entry} size={20} className="mr-2 align-[-3px]" />
            {entry.title}
          </h1>
          {entry.host && (
            <span className="truncate text-sm text-mist-400" data-testid="guest-host">
              {entry.host}
            </span>
          )}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Price entry={entry} />
            {entry.dead && (
              <span className="text-xs font-medium text-bad-500" data-testid="guest-dead">
                {t('guest.dead')}
              </span>
            )}
          </div>
          {openable(entry.url) && <OpenLink url={entry.url} className="inline-flex" />}
          {page.show_notes && entry.note && (
            <p className="m-0 whitespace-pre-line break-words text-sm text-mist-300" data-testid="guest-note">
              {t('guest.note', { note: entry.note })}
            </p>
          )}
          {page.show_notes && entry.highlights && <Highlights marks={entry.highlights} />}
        </div>
      </section>
      {page.show_archive && page.archive !== undefined && <Archive token={token} archive={page.archive} />}
      <p className="m-0 text-xs text-mist-500" data-testid="guest-footer">
        {t('guest.entry.footer')}
      </p>
    </>
  )
}

function Password({ token, page, onOpen, onLocked }: { token: string; page: Extract<Page, { state: 'password' }>; onOpen: () => void; onLocked: (until: string) => void }) {
  const { t } = useTranslation()
  const [password, setPassword] = useState('')
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const sending = useRef(false)
  const send = async (event: FormEvent) => {
    event.preventDefault()
    if (sending.current) return
    sending.current = true
    setBusy(true)
    setProblem('')
    try {
      await guestApi.password(token, password)
      onOpen()
    } catch (error) {
      if (error instanceof ApiError && error.code === 'guest_locked') onLocked(String(error.values.until ?? ''))
      else if (error instanceof ApiError && error.code === 'guest_password_wrong') setProblem(t('guest.password.wrong'))
      else if (error instanceof ApiError && error.code === 'guest_link_gone') onOpen()
      else setProblem(t('guest.problem'))
    } finally {
      sending.current = false
      setBusy(false)
    }
  }
  return (
    <State
      testId="guest-password"
      icon={<Lock aria-hidden className="h-6 w-6 text-accent-400" />}
      title={t('guest.password.title', { list: page.kind === 'entry' ? page.entry.title : page.list.name })}
      text={page.kind === 'entry' ? t('guest.entry.password') : t('guest.password.text', { owner: page.list.owner })}
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => void send(event)}>
        <Field
          label={t('guest.password.field')}
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          error={problem || undefined}
          data-testid="guest-password-field"
        />
        <Button kind="primary" icon={LockOpen} type="submit" busy={busy} disabled={!password} testId="guest-password-open">
          {page.kind === 'entry' ? t('guest.entry.open') : t('guest.password.open')}
        </Button>
      </form>
    </State>
  )
}

export function GuestPage() {
  const { t, i18n } = useTranslation()
  const { token = '' } = useParams()
  const [shown, setShown] = useState<Shown>(null)
  const [ready, setReady] = useState(false)

  useEffect(() => holdLight(), [])
  useEffect(() => {
    void browserLanguage().finally(() => setReady(true))
  }, [])

  const load = useCallback(() => {
    guestApi.page(token).then(setShown, (error: unknown) => {
      setShown(error instanceof ApiError && error.status === 404 ? { state: 'gone' } : { state: 'problem' })
    })
  }, [token])
  useEffect(load, [load])

  const title = !shown
    ? ''
    : shown.state === 'open'
      ? shown.kind === 'entry'
        ? shown.entry.title
        : t('guest.heading', { list: shown.list.name, owner: shown.list.owner })
      : shown.state === 'gone'
        ? t('guest.gone.title')
        : ''
  useTitle(title || null)

  if (!ready || !shown) return <Frame>{null}</Frame>
  return (
    <Frame>
      {shown.state === 'open' && (shown.kind === 'entry' ? <EntryOpen token={token} page={shown} /> : <Open page={shown} />)}
      {shown.state === 'password' && <Password token={token} page={shown} onOpen={load} onLocked={(until) => setShown({ ...shown, state: 'locked', until })} />}
      {shown.state === 'locked' && (
        <State testId="guest-locked" icon={<Lock aria-hidden className="h-6 w-6 text-bad-500" />} title={t('guest.locked.title')} text={t('guest.locked.text')}>
          {shown.until && (
            <p className="m-0 text-sm font-medium text-mist-100" data-testid="guest-locked-until">
              {t('guest.locked.until', { time: formatTime(shown.until, i18n.language) })}
            </p>
          )}
          <Button kind="secondary" icon={RotateCw} onClick={load} testId="guest-again">
            {t('guest.again')}
          </Button>
        </State>
      )}
      {shown.state === 'gone' && <State testId="guest-gone" title={t('guest.gone.title')} text={t('guest.gone.text')} />}
      {shown.state === 'problem' && (
        <State testId="guest-problem" title={t('guest.problemTitle')} text={t('guest.problem')}>
          <Button kind="secondary" icon={RotateCw} onClick={load} testId="guest-retry">
            {t('guest.again')}
          </Button>
        </State>
      )}
    </Frame>
  )
}
