/**
 * The pieces of the entries (MARK-3): a row and a tile of a list (AC-5, AC-12), the marks "Neu geändert" and "Seite
 * tot", and the tag field with suggestions (AC-10, AC-15). Every text from a page or a person is shown as text (EC-5)
 * and cut or wrapped so marks, watcher and buttons keep their place (EC-8).
 */
import { Bell, FileCode2, FileText, Image as ImageIcon, Globe, MoreHorizontal, Pin, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'

import { Menu } from '../components/Menu'

import { fillOf } from '../lists/palette'
import { inkOn } from '../lib/color'
import { useAccountId } from '../state/auth'
import { EntryLink, TargetItems } from '../click/EntryLink'
import { entriesApi, type Entry } from './api'
import { EntryMark } from './look'
import { DEFAULT_FIELDS, type Fields } from './display'
import { initialOf, rowMeta, savedOn, watchRow } from './looks'
import { ENTRY_SLOTS } from './slots'

const TAG_MAX = 50

function sameTag(one: string, other: string): boolean {
  return one.localeCompare(other, undefined, { sensitivity: 'base' }) === 0
}

export function Marks({ entry }: { entry: Entry }) {
  const { t } = useTranslation()
  return (
    <>
      {entry.pinned && (
        <span className="inline-flex shrink-0 text-accent-400" title={t('home.pinned')} data-testid="entry-mark-pinned">
          <Pin className="h-3.5 w-3.5" aria-hidden />
          <span className="sr-only">{t('home.pinned')}</span>
        </span>
      )}
      {entry.guest && (
        <span className="inline-flex shrink-0 text-accent-400" title={t('entryGuest.shared')} data-testid="entry-mark-guest">
          <Globe className="h-3.5 w-3.5" aria-hidden />
          <span className="sr-only">{t('entryGuest.shared')}</span>
        </span>
      )}
      {entry.changed && (
        <span className="shrink-0 rounded-full bg-accent-wash px-2 py-0.5 text-[11px] font-semibold text-accent-400" data-testid="entry-mark-changed">
          {t('entries.row.changed')}
        </span>
      )}
      {entry.dead && (
        <span className="shrink-0 rounded-full bg-warn-500/10 px-2 py-0.5 text-[11px] font-semibold text-warn-500" data-testid="entry-mark-dead">
          {t('entries.row.dead')}
        </span>
      )}
    </>
  )
}

export function Thumb({ entry, big = false }: { entry: Entry; big?: boolean }) {
  // The entry's own copy of the page's picture (MARK-4), else its letter on the list's colour.
  if (entry.preview) {
    return (
      <img
        src={entry.preview}
        alt=""
        aria-hidden
        loading="lazy"
        className={(big ? 'h-36 w-full rounded-t-[12px] ' : 'h-14 w-[88px] shrink-0 rounded-[8px] ') + 'bg-ink-800 object-cover object-top'}
        data-testid="entry-thumb"
      />
    )
  }
  return (
    <div
      aria-hidden
      className={(big ? 'h-36 w-full rounded-t-[12px] text-3xl ' : 'h-14 w-[88px] shrink-0 rounded-[8px] text-sm ') + 'flex items-end p-2 font-bold'}
      style={{ background: fillOf(entry.list.color, entry.list.inbox), color: inkOn(fillOf(entry.list.color, entry.list.inbox)) }}
      data-testid="entry-thumb"
    >
      {entry.file ? <FileKind kind={entry.file.kind} className={big ? 'h-9 w-9' : 'h-5 w-5'} /> : initialOf(entry)}
    </div>
  )
}

/** The symbol of a file's kind (MARK-27 AC-8): PDF, picture, HTML. */
export function FileKind({ kind, className = 'h-3.5 w-3.5' }: { kind: 'pdf' | 'image' | 'html'; className?: string }) {
  const { t } = useTranslation()
  const Symbol = kind === 'pdf' ? FileText : kind === 'image' ? ImageIcon : FileCode2
  return <Symbol className={'shrink-0 ' + className} aria-label={t(`files.kind.${kind}`)} role="img" data-testid="entry-file-kind" data-kind={kind} />
}

function Tags({ entry, onTag }: { entry: Entry; onTag?: (tag: string) => void }) {
  if (entry.tags.length === 0) return null
  return (
    <div className="flex min-w-0 flex-wrap gap-1.5" data-testid="entry-tags">
      {entry.tags.map((tag) =>
        onTag ? (
          <button key={tag} type="button" className="max-w-[12rem] truncate rounded-[6px] bg-ink-800 px-1.5 text-[11px] text-mist-400 hover:text-mist-100" onClick={() => onTag(tag)} data-testid="entry-tag">
            {tag}
          </button>
        ) : (
          <span key={tag} className="max-w-[12rem] truncate rounded-[6px] bg-ink-800 px-1.5 text-[11px] text-mist-400" data-testid="entry-tag">
            {tag}
          </span>
        ),
      )}
    </div>
  )
}

function Votes({ entry }: { entry: Entry }) {
  const { t } = useTranslation()
  if (ENTRY_SLOTS.rowExtra && entry.talk !== undefined) return <>{ENTRY_SLOTS.rowExtra(entry)}</>
  if (!entry.votes) return null
  return <span data-testid="entry-votes">{t('entries.row.votes', { count: entry.votes })}</span>
}

/** What the watchers found under the title (MARK-5 docks on with `changeLine`), else the old line. Without the field
 * "Wächter-Status" (MARK-33 AC-10) only a warning stays: a dead page or a watcher that cannot do its work. */
function ChangeLine({ entry, small = false, status = true }: { entry: Entry; small?: boolean; status?: boolean }) {
  const { t, i18n } = useTranslation()
  const found = ENTRY_SLOTS.changeLine ? ENTRY_SLOTS.changeLine(entry, t, i18n.language) : entry.last_change ? { text: entry.last_change, tone: entry.changed ? 'accent' : 'quiet' } : null
  if (!found || !found.text) return null
  if (!status && !entry.dead && found.tone !== 'warn') return null
  const tone = entry.dead || found.tone === 'warn' ? 'text-warn-500' : found.tone === 'accent' || entry.changed ? 'text-accent-400' : small ? 'text-mist-400' : 'text-mist-500'
  const to = 'to' in found ? found.to : undefined
  return (
    <p className={'m-0 line-clamp-2 break-words ' + (small ? 'text-xs ' : 'font-medium ') + tone} data-testid="entry-change">
      {to ? (
        <Link to={to} className="underline decoration-dotted underline-offset-2 hover:decoration-solid" data-testid="entry-change-link">
          {found.text}
        </Link>
      ) : (
        found.text
      )}
    </p>
  )
}

/** The page's description, cut after `lines` lines (MARK-33, field "Beschreibung"). */
function Description({ entry, lines }: { entry: Entry; lines: 2 | 3 | 4 }) {
  if (!entry.description.trim()) return null
  const clamp = lines === 2 ? 'line-clamp-2' : lines === 3 ? 'line-clamp-3' : 'line-clamp-4'
  return (
    <p className={'m-0 break-words text-[13px] text-mist-400 ' + clamp} data-testid="entry-description">
      {entry.description}
    </p>
  )
}

/** The watchers in short ("Preis · 6 Std."), the field "Wächter-Status". */
function WatchShort({ entry, tile = false }: { entry: Entry; tile?: boolean }) {
  const { t } = useTranslation()
  return (
    <span className={'inline-flex items-center gap-1.5 ' + (tile ? 'min-w-0 truncate' : 'whitespace-nowrap')} data-testid="entry-watch">
      <Bell className={'h-3.5 w-3.5 ' + (tile ? 'shrink-0 ' : '') + (entry.watchers.length ? 'text-accent-500' : 'text-mist-600')} aria-hidden />
      {watchRow(entry.watchers, t)}
    </span>
  )
}

/**
 * One row of a list (drawing Main, AC-5): a click on the title or the picture opens the account's target (MARK-34),
 * "…" the details and the other targets. It shows the fields the account ticked (MARK-33 AC-9); the title, the marks,
 * the warnings and "…" always (AC-10). The start page keeps its own form (all fields as before).
 */
export function EntryRow({ entry, showList, onTag, fields = DEFAULT_FIELDS }: { entry: Entry; showList: boolean; onTag: (tag: string) => void; fields?: Fields }) {
  const { t, i18n } = useTranslation()
  const me = useAccountId()
  return (
    <div className="group/entry flex min-w-0 items-start gap-3.5 border-b border-ink-700 px-4 py-3.5 last:border-b-0 max-sm:flex-wrap" data-testid="entry-row" data-id={entry.id}>
      {fields.image && (
        <EntryLink entry={entry} className="shrink-0" testId="entry-picture" hidden>
          <Thumb entry={entry} />
        </EntryLink>
      )}
      <div className={'flex min-w-0 flex-1 flex-col gap-1 ' + (fields.image ? 'max-sm:basis-[calc(100%-102px)]' : 'max-sm:basis-full')}>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {/* MARK-35: the mark before the title, as wide as a list's symbol in the sidebar (EC-7). */}
          <span className="flex min-w-0 max-w-full items-center gap-1.5">
            {fields.symbol && <EntryMark entry={entry} className="text-mist-100" />}
            <EntryLink entry={entry} className="min-w-0 max-w-full truncate text-[15px] font-semibold text-mist-100 hover:underline" testId="entry-title">
              {entry.title}
            </EntryLink>
          </span>
          <Marks entry={entry} />
        </div>
        <ChangeLine entry={entry} status={fields.watch} />
        {fields.watch && ENTRY_SLOTS.shortDiff?.(entry)}
        {fields.description && <Description entry={entry} lines={2} />}
        <p className="m-0 truncate text-xs text-mist-500" data-testid="entry-meta">
          {entry.file && <FileKind kind={entry.file.kind} className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />}
          {showList && fields.list ? <span data-testid="entry-list">{`${entry.list.inbox ? t('lists.inbox') : entry.list.name} · `}</span> : ''}
          {rowMeta(entry, t, i18n.language, me, { site: fields.site, date: fields.date })}
          {entry.fetch_state === 'local' ? ` · ${t('entries.local')}` : ''}
        </p>
        {fields.tags && <Tags entry={entry} onTag={onTag} />}
      </div>
      {/* At phone width the watcher, its state and the menu go to their own line, so the title keeps the width. */}
      <div
        className={
          'flex shrink-0 flex-col items-end gap-1.5 text-xs text-mist-500 max-sm:w-full max-sm:flex-row max-sm:flex-wrap max-sm:items-center max-sm:justify-end max-sm:gap-x-3 ' +
          (fields.image ? 'max-sm:pl-[102px]' : '')
        }
        data-testid="entry-side"
      >
        {fields.watch && <WatchShort entry={entry} />}
        {ENTRY_SLOTS.rowState?.(entry, { warnOnly: !fields.watch })}
        <Votes entry={entry} />
        <RowMore entry={entry} />
      </div>
    </div>
  )
}

/**
 * The menu "…" of a row and a tile (MARK-3 AC-6, MARK-21 AC-1): "Details" first, which opens the entry's page, the
 * other targets of a click (MARK-34 AC-8), then what the features dock on (MARK-21: "Anheften"/"Lösen").
 */
function RowMore({ entry }: { entry: Entry }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const label = t('entries.row.details', { title: entry.title })
  return (
    <>
      <button
        type="button"
        className="nn-btn nn-btn-ghost h-7 w-7 shrink-0 px-0"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={anchor !== null}
        onClick={(event) => setAnchor(anchor ? null : event.currentTarget)}
        data-testid="entry-details"
      >
        <MoreHorizontal className="h-4 w-4" aria-hidden />
      </button>
      {anchor && (
        <Menu anchor={anchor} onClose={() => setAnchor(null)} label={label} testId="entry-row-menu">
          <button type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); navigate(`/entries/${entry.id}`) }} data-testid="entry-row-open">
            {t('entries.row.open')}
          </button>
          <TargetItems entry={entry} onDone={() => setAnchor(null)} />
          {ENTRY_SLOTS.rowMenu.filter((item) => item.shown?.(entry) ?? true).map((item) => (
            <button key={item.key} type="button" role="menuitem" className="nn-menu-item" onClick={() => { setAnchor(null); item.run(entry) }} data-testid={`entry-row-${item.key}`}>
              {item.label(entry)}
            </button>
          ))}
        </Menu>
      )}
    </>
  )
}

/** The highest picture of a masonry card: three times its width, cut below with a soft edge (MARK-33 EC-4). */
const TALLEST = 3
/** The shape of a preview that does not say its own (an older server): the tiles' 16 by 10. */
const PLAIN_RATIO = 0.625

/** The picture of a masonry card in its own shape; the room is fixed before it loads (MARK-33 AC-4, AC-5, EC-4). */
function MasonryPicture({ entry }: { entry: Entry }) {
  const ratio = entry.preview_ratio && entry.preview_ratio > 0 ? entry.preview_ratio : PLAIN_RATIO
  const cut = ratio > TALLEST
  return (
    <div className="relative w-full overflow-hidden rounded-t-[12px] bg-ink-800" style={{ aspectRatio: `1 / ${Math.min(ratio, TALLEST)}` }} data-testid="entry-masonry-picture" data-cut={cut || undefined}>
      <img src={entry.preview ?? ''} alt="" aria-hidden loading="lazy" decoding="async" className="absolute inset-0 h-full w-full object-cover object-top" data-testid="entry-thumb" />
      {cut && <span aria-hidden className="absolute inset-x-0 bottom-0 h-16 bg-gradient-to-b from-transparent to-ink-850" data-testid="entry-masonry-fade" />}
    </div>
  )
}

/**
 * One tile (drawing S-Kacheln, AC-12): the big picture, title, site, tags, watcher. As a masonry card (MARK-33) the
 * picture keeps its own shape and a card without one has no picture at all (EC-3); the title gets three lines there,
 * the description four (three on a tile). The fields the account ticked, the title, marks, warnings and "…" always.
 */
export function EntryTile({ entry, onTag, fields = DEFAULT_FIELDS, showList = false, masonry = false }: { entry: Entry; onTag: (tag: string) => void; fields?: Fields; showList?: boolean; masonry?: boolean }) {
  const { t, i18n } = useTranslation()
  const picture = fields.image && (!masonry || !!entry.preview)
  const siteLine = (fields.site && entry.host) || entry.file || entry.fetch_state === 'local'
  return (
    <div className="group/entry nn-card flex min-w-0 flex-col overflow-hidden" data-testid={masonry ? 'entry-card' : 'entry-tile'} data-id={entry.id}>
      {picture && (
        <EntryLink entry={entry} testId="entry-picture" hidden>
          {masonry ? <MasonryPicture entry={entry} /> : <Thumb entry={entry} big />}
        </EntryLink>
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 p-3">
        <div className={'flex min-w-0 flex-wrap items-center gap-2 ' + (masonry ? 'empty:hidden' : '')}>
          <Marks entry={entry} />
        </div>
        <div className="flex min-w-0 items-start gap-1.5">
          {fields.symbol && <EntryMark entry={entry} size={15} className="mt-[2px] text-mist-100" />}
          <EntryLink
            entry={entry}
            className={'min-w-0 break-words text-sm font-semibold text-mist-100 hover:underline ' + (masonry || !picture ? 'line-clamp-3' : 'line-clamp-2')}
            testId="entry-title"
          >
            {entry.title}
          </EntryLink>
        </div>
        <ChangeLine entry={entry} small status={fields.watch} />
        {ENTRY_SLOTS.rowState && <div className={'flex min-w-0 ' + (masonry ? 'empty:hidden' : '')}>{ENTRY_SLOTS.rowState(entry, { warnOnly: !fields.watch })}</div>}
        {fields.description && <Description entry={entry} lines={masonry ? 4 : 3} />}
        {siteLine && (
          <p className="m-0 flex min-w-0 items-center gap-1 text-xs text-mist-500" data-testid="entry-site">
            {entry.file && <FileKind kind={entry.file.kind} />}
            {fields.site && <span className="truncate">{entry.host}</span>}
            {entry.fetch_state === 'local' && <span className="shrink-0">{(fields.site && entry.host ? '· ' : '') + t('entries.local')}</span>}
          </p>
        )}
        {showList && fields.list && (
          <p className="m-0 truncate text-xs text-mist-500" data-testid="entry-list">
            {entry.list.inbox ? t('lists.inbox') : entry.list.name}
          </p>
        )}
        {fields.date && (
          <p className="m-0 text-xs text-mist-500" data-testid="entry-date">
            {savedOn(entry, t, i18n.language)}
          </p>
        )}
        {fields.tags && <Tags entry={entry} onTag={onTag} />}
        <div className="mt-auto flex items-center justify-between gap-2 pt-1 text-xs text-mist-500">
          {/* A card without a watcher leaves the place empty (MARK-33 EC-10); a row says "kein Wächter" (EC-9). */}
          {fields.watch && entry.watchers.length > 0 ? <WatchShort entry={entry} tile /> : <span />}
          <Votes entry={entry} />
          <RowMore entry={entry} />
        </div>
      </div>
    </div>
  )
}

/**
 * Tags of an entry: chips with ×, a field "Tag hinzufügen" with the tags the account sees as suggestions (AC-10);
 * "juli" next to "Juli" is the same tag (AC-15), so it is not added twice and a suggestion's spelling wins.
 */
export function TagField({ value, onChange, placeholder, disabled = false }: { value: string[]; onChange: (tags: string[]) => void; placeholder: string; disabled?: boolean }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const [suggestions, setSuggestions] = useState<string[]>([])
  const asked = useRef(0)

  useEffect(() => {
    const typed = text.trim()
    if (!typed) return
    const mine = ++asked.current
    entriesApi
      .tags(typed)
      .then((found) => {
        if (mine === asked.current) setSuggestions(found)
      })
      .catch(() => undefined)
  }, [text])

  const add = (raw: string) => {
    const name = raw.replace(/\s+/g, ' ').trim().slice(0, TAG_MAX)
    setText('')
    setSuggestions([])
    if (!name) return
    const known = suggestions.find((tag) => sameTag(tag, name)) ?? name
    if (value.some((tag) => sameTag(tag, known))) return
    onChange([...value, known])
  }
  const shown = text.trim() ? suggestions.filter((tag) => !value.some((own) => sameTag(own, tag))).slice(0, 8) : []

  return (
    <div className="relative">
      <div className="nn-field flex min-h-10 w-full flex-wrap items-center gap-1.5 py-1.5" data-testid="tag-field">
        {value.map((tag) => (
          <span key={tag} className="inline-flex max-w-full items-center gap-1 rounded-[6px] bg-ink-800 px-2 py-0.5 text-xs text-mist-100" data-testid="tag-chip">
            <span className="truncate">{tag}</span>
            {!disabled && (
              <button type="button" className="text-mist-500 hover:text-mist-100" aria-label={t('entries.tags.remove', { tag })} onClick={() => onChange(value.filter((each) => each !== tag))} data-testid="tag-remove">
                <X className="h-3 w-3" aria-hidden />
              </button>
            )}
          </span>
        ))}
        {!disabled && (
          <input
            className="min-w-[8rem] flex-1 bg-transparent text-sm outline-none"
            value={text}
            placeholder={placeholder}
            aria-label={placeholder}
            maxLength={TAG_MAX}
            onChange={(event) => {
              const next = event.target.value
              if (next.includes(',')) {
                for (const part of next.split(',')) add(part)
                return
              }
              setText(next)
              if (!next.trim()) setSuggestions([])
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && text.trim()) {
                event.preventDefault()
                add(text)
              } else if (event.key === 'Backspace' && !text && value.length > 0) onChange(value.slice(0, -1))
            }}
            onBlur={() => {
              if (text.trim()) add(text)
            }}
            data-testid="tag-input"
          />
        )}
      </div>
      {shown.length > 0 && (
        <div role="listbox" aria-label={t('entries.tags.suggestions')} className="absolute z-10 mt-1 w-full rounded-[9px] border border-ink-700 bg-ink-850 p-1 shadow-lg" data-testid="tag-suggestions">
          {shown.map((tag) => (
            <button
              key={tag}
              type="button"
              role="option"
              aria-selected={false}
              className="block w-full truncate rounded-[6px] px-2 py-1 text-left text-sm text-mist-100 hover:bg-ink-800"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => add(tag)}
              data-testid="tag-suggestion"
            >
              {tag}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
