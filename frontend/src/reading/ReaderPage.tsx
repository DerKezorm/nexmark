/**
 * The reading view of a version (MARK-26 AC-1 to AC-5, EC-1 to EC-3, EC-6, EC-10): "‹ Zurück", title, website and the
 * version's date, "A−"/"A+" and "Breite" (kept per account in this browser), the text in one column. Choosing text
 * shows a small bar with the four colours and "Notiz"; a click on a highlight shows its colours, "Notiz" and
 * "Entfernen". Who may only read sees the highlights and their notes, never the bar. Links open in a new tab without
 * telling the page where they came from; the text is only text, never the page's HTML.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { useBackClick } from '../click/back'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { entriesChanged } from '../entries/bus'
import { problemText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { useAccountId } from '../state/auth'
import { formatMoment } from '../vendor/nexui'
import { COLORS, readingApi, starts, type Block, type Highlight, type HighlightColor, type ReaderView } from './api'
import { MARK_BACKGROUND, MARK_DOT } from './colors'

const SIZES = [15, 17, 19, 21, 24]
const NOTE_MOST = 2000

type Look = { size: number; wide: boolean }
type Bar = { kind: 'new'; start: number; end: number; top: number; left: number } | { kind: 'mark'; id: number; top: number; left: number }

function lookKey(accountId: number | null): string {
  return `nexmark.reader.${accountId ?? 'anyone'}`
}

/** AC-3: the size and the width stay for this account in this browser. */
function readLook(accountId: number | null): Look {
  try {
    const stored = JSON.parse(window.localStorage.getItem(lookKey(accountId)) ?? '{}') as Partial<Look>
    const size = typeof stored.size === 'number' && stored.size >= 0 && stored.size < SIZES.length ? stored.size : 1
    return { size, wide: stored.wide === true }
  } catch {
    return { size: 1, wide: false }
  }
}

/** Only web links open; everything else stays text (EC-6). */
function webLink(href: string): boolean {
  return /^https?:\/\//i.test(href)
}

/** One block cut at its links and highlights: each piece has at most one of each. */
function pieces(block: Block, start: number, marks: Highlight[], first: Set<number>, flash: number | null): ReactNode[] {
  const end = start + block.x.length
  const inside = marks.filter((mark) => mark.start < end && mark.end > start)
  const links = (block.a ?? []).filter((link) => webLink(link[2]))
  const cuts = new Set<number>([0, block.x.length])
  for (const mark of inside) {
    cuts.add(Math.max(0, mark.start - start))
    cuts.add(Math.min(block.x.length, mark.end - start))
  }
  for (const [from, to] of links) {
    cuts.add(Math.max(0, Math.min(block.x.length, from)))
    cuts.add(Math.max(0, Math.min(block.x.length, to)))
  }
  const sorted = [...cuts].sort((a, b) => a - b)
  const out: ReactNode[] = []
  for (let index = 0; index < sorted.length - 1; index++) {
    const from = sorted[index]!
    const to = sorted[index + 1]!
    if (to <= from) continue
    const text = block.x.slice(from, to)
    const link = links.find(([a, b]) => a <= from && b >= to)
    const mark = inside.find((one) => one.start <= start + from && one.end >= start + to)
    let node: ReactNode = text
    if (link)
      node = (
        <a href={link[2]} target="_blank" rel="noopener noreferrer" className="text-accent-400 underline decoration-accent-400/40 underline-offset-2 hover:decoration-accent-400">
          {text}
        </a>
      )
    if (mark) {
      const opening = !first.has(mark.id)
      if (opening) first.add(mark.id)
      node = (
        <mark
          data-hid={mark.id}
          data-color={mark.color}
          role="button"
          tabIndex={opening ? 0 : -1}
          className={`cursor-pointer rounded-[2px] px-[1px] text-inherit ${flash === mark.id ? 'outline outline-2 outline-accent-500' : ''}`}
          style={{ background: MARK_BACKGROUND[mark.color] }}
          title={mark.note || undefined}
          data-testid="reader-mark"
        >
          {node}
        </mark>
      )
    }
    out.push(<span key={from}>{node}</span>)
  }
  return out
}

const BLOCK_CLASS: Record<Block['k'], string> = {
  h2: 'mt-8 mb-3 text-[1.45em] font-bold leading-tight text-mist-100 first:mt-0',
  h3: 'mt-6 mb-2 text-[1.2em] font-bold leading-snug text-mist-100',
  h4: 'mt-5 mb-2 text-[1.05em] font-semibold text-mist-100',
  p: 'my-4 text-mist-200',
  li: 'my-1.5 text-mist-200',
  quote: 'my-5 border-l-[3px] border-ink-600 pl-4 italic text-mist-300',
  pre: 'my-4 overflow-x-auto whitespace-pre-wrap rounded-lg bg-ink-800 p-3 font-mono text-[0.85em] text-mist-200',
}

function Article({ view, flash }: { view: ReaderView; flash: number | null }) {
  const begins = useMemo(() => starts(view.blocks), [view.blocks])
  const first = new Set<number>()
  const out: ReactNode[] = []
  let points: ReactNode[] = []
  const closeList = (key: number) => {
    if (points.length) out.push(<ul key={`ul-${key}`} className="my-4 list-disc pl-6">{points}</ul>)
    points = []
  }
  view.blocks.forEach((block, index) => {
    const start = begins[index]!
    const content = pieces(block, start, view.highlights, first, flash)
    const props = { 'data-start': start, className: BLOCK_CLASS[block.k], key: index }
    if (block.k === 'li') {
      points.push(<li {...props}>{content}</li>)
      return
    }
    closeList(index)
    if (block.k === 'h2') out.push(<h2 {...props}>{content}</h2>)
    else if (block.k === 'h3') out.push(<h3 {...props}>{content}</h3>)
    else if (block.k === 'h4') out.push(<h4 {...props}>{content}</h4>)
    else if (block.k === 'quote') out.push(<blockquote {...props}>{content}</blockquote>)
    else if (block.k === 'pre') out.push(<pre {...props}>{content}</pre>)
    else out.push(<p {...props}>{content}</p>)
  })
  closeList(view.blocks.length)
  return <>{out}</>
}

/** The note of a highlight, up to 2,000 characters (AC-5). */
function NoteDialog({ mark, onClose, onSave }: { mark: Highlight; onClose: () => void; onSave: (note: string) => Promise<boolean> }) {
  const { t, i18n } = useTranslation()
  const [text, setText] = useState(mark.note)
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    const done = await onSave(text.trim())
    setBusy(false)
    if (done) onClose()
  }
  return (
    <Dialog title={t('reader.noteTitle')} onClose={onClose}>
      <div className="flex flex-col gap-3" data-testid="reader-note-dialog">
        <p className="m-0 line-clamp-3 border-l-[3px] pl-3 text-[13px] italic text-mist-300" style={{ borderColor: MARK_DOT[mark.color] }}>
          {mark.quote}
        </p>
        <label className="block text-[13px]">
          <span className="sr-only">{t('reader.note')}</span>
          <textarea
            className="nn-field h-28 w-full resize-y py-2"
            value={text}
            maxLength={NOTE_MOST}
            onChange={(event) => setText(event.target.value)}
            data-testid="reader-note-text"
          />
        </label>
        <span className="text-xs text-mist-500">{t('reader.noteCount', { count: text.length, most: NOTE_MOST.toLocaleString(i18n.language) })}</span>
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-quiet" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="button" className="nn-btn nn-btn-accent" disabled={busy} onClick={() => void save()} data-testid="reader-note-save">
            {t('reader.save')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}

export function ReaderPage() {
  const { t, i18n } = useTranslation()
  const { entryId, versionId } = useParams()
  const [params] = useSearchParams()
  const entry = Number(entryId)
  const version = Number(versionId)
  const jump = Number(params.get('h')) || null
  const me = useAccountId()
  // Opened by a click on the entry in a list (MARK-34 AC-4): back to the same place of it.
  const backToWhere = useBackClick(null)
  const [view, setView] = useState<ReaderView | null>(null)
  const [state, setState] = useState<'loading' | 'ok' | 'gone' | 'failed'>('loading')
  const [look, setLook] = useState<Look>(() => readLook(me))
  const [bar, setBar] = useState<Bar | null>(null)
  const [noteFor, setNoteFor] = useState<Highlight | null>(null)
  const [problem, setProblem] = useState('')
  const [flash, setFlash] = useState<number | null>(null)
  const page = useRef<HTMLDivElement>(null)
  const text = useRef<HTMLDivElement>(null)
  const barNode = useRef<HTMLDivElement>(null)
  useTitle(view?.title ?? null)

  useEffect(() => setLook(readLook(me)), [me])
  const keepLook = (next: Look) => {
    setLook(next)
    try {
      window.localStorage.setItem(lookKey(me), JSON.stringify(next))
    } catch {
      // A full or locked store only forgets the choice.
    }
  }

  useEffect(() => {
    let live = true
    setState('loading')
    readingApi
      .view(entry, version)
      .then((answer) => {
        if (!live) return
        setView(answer)
        setState('ok')
      })
      .catch((error) => {
        if (live) setState(error instanceof ApiError && (error.status === 404 || error.status === 403) ? 'gone' : 'failed')
      })
    return () => {
      live = false
    }
  }, [entry, version])

  // AC-6: opened from the box "Markierungen", the page goes to the highlight and shows it for a moment.
  useEffect(() => {
    if (state !== 'ok' || !jump) return
    const node = text.current?.querySelector<HTMLElement>(`[data-hid="${jump}"]`)
    if (!node) return
    node.scrollIntoView?.({ block: 'center' })
    setFlash(jump)
    const timer = window.setTimeout(() => setFlash(null), 2500)
    return () => window.clearTimeout(timer)
  }, [state, jump])

  const whole = useMemo(() => (view ? view.blocks.map((block) => block.x).join('\n') : ''), [view])

  /** The global place of a point of the selection in the text of all blocks, or null outside it. */
  const placeOf = useCallback(
    (node: Node, offset: number): number | null => {
      const root = text.current
      if (!root || !root.contains(node)) return null
      const element = node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement
      const block = element?.closest('[data-start]')
      if (block && root.contains(block)) {
        const range = document.createRange()
        range.setStart(block, 0)
        range.setEnd(node, offset)
        return Number(block.getAttribute('data-start')) + range.toString().length
      }
      // Between blocks: the start of the next one, or the end.
      const child = node.childNodes[offset]
      if (!child) return whole.length
      const next = child instanceof Element ? (child.matches('[data-start]') ? child : child.querySelector('[data-start]')) : null
      return next ? Number(next.getAttribute('data-start')) : null
    },
    [whole],
  )

  const spot = (of: Range | Element): { top: number; left: number } => {
    // A test's page (jsdom) has no layout: no rectangles, the bar then stands at the top.
    const rect = typeof of.getBoundingClientRect === 'function' ? of.getBoundingClientRect() : { top: 0, bottom: 0, left: 0, width: 0 }
    const box = page.current?.getBoundingClientRect()
    const top = rect.top - (box?.top ?? 0) - 52
    const left = rect.left + rect.width / 2 - (box?.left ?? 0)
    return { top: top < 0 ? rect.bottom - (box?.top ?? 0) + 8 : top, left }
  }

  // Choosing text shows the bar (AC-4); on a phone the selection comes without a mouseup, so its change is followed.
  useEffect(() => {
    if (!view?.may_mark) return
    let timer = 0
    const look = () => {
      const chosen = window.getSelection()
      if (!chosen || chosen.isCollapsed || chosen.rangeCount === 0) {
        setBar((current) => (current?.kind === 'new' ? null : current))
        return
      }
      const range = chosen.getRangeAt(0)
      let start = placeOf(range.startContainer, range.startOffset)
      let end = placeOf(range.endContainer, range.endOffset)
      if (start === null || end === null) return
      while (start < end && /\s/.test(whole[start] ?? '')) start++
      while (end > start && /\s/.test(whole[end - 1] ?? '')) end--
      if (end <= start) return
      setProblem('')
      setBar({ kind: 'new', start, end, ...spot(range) })
    }
    const changed = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(look, 250)
    }
    document.addEventListener('selectionchange', changed)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('selectionchange', changed)
    }
  }, [view?.may_mark, placeOf, whole])

  useEffect(() => {
    if (!bar) return
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setBar(null)
    }
    const down = (event: MouseEvent) => {
      const target = event.target as Element | null
      if (barNode.current?.contains(target) || target?.closest?.('[data-hid]')) return
      if (bar.kind === 'mark') setBar(null)
    }
    window.addEventListener('keydown', key)
    document.addEventListener('mousedown', down)
    return () => {
      window.removeEventListener('keydown', key)
      document.removeEventListener('mousedown', down)
    }
  }, [bar])

  const openMark = (target: EventTarget | null) => {
    const node = (target as Element | null)?.closest?.('[data-hid]') as HTMLElement | null
    if (!node || !view) return
    const chosen = window.getSelection()
    if (chosen && !chosen.isCollapsed) return
    const id = Number(node.getAttribute('data-hid'))
    const mark = view.highlights.find((one) => one.id === id)
    if (!mark || (!view.may_mark && !mark.note)) return
    setProblem('')
    setBar({ kind: 'mark', id, ...spot(node) })
  }

  const failed = (error: unknown) => {
    setProblem(error instanceof ApiError && error.status > 0 ? problemText(error) : t('errors.network'))
  }

  const put = (mark: Highlight) =>
    setView((current) =>
      current ? { ...current, highlights: [...current.highlights.filter((one) => one.id !== mark.id), mark].sort((a, b) => a.start - b.start) } : current,
    )

  const make = async (color: HighlightColor, thenNote = false) => {
    if (bar?.kind !== 'new') return
    try {
      const made = await readingApi.add(entry, version, { start: bar.start, end: bar.end, color })
      put(made)
      window.getSelection()?.removeAllRanges()
      setBar(null)
      entriesChanged()
      if (thenNote) setNoteFor(made)
    } catch (error) {
      failed(error)
    }
  }

  const recolor = async (mark: Highlight, color: HighlightColor) => {
    try {
      put(await readingApi.change(mark.id, { color }))
    } catch (error) {
      failed(error)
    }
  }

  const drop = async (mark: Highlight) => {
    try {
      await readingApi.remove(mark.id)
      setView((current) => (current ? { ...current, highlights: current.highlights.filter((one) => one.id !== mark.id) } : current))
      setBar(null)
      entriesChanged()
    } catch (error) {
      failed(error)
    }
  }

  const saveNote = async (mark: Highlight, note: string): Promise<boolean> => {
    try {
      put(await readingApi.change(mark.id, { note }))
      return true
    } catch (error) {
      failed(error)
      return false
    }
  }

  const article = useMemo(() => (view ? <Article view={view} flash={flash} /> : null), [view, flash])

  const back = (
    <Link to={`/entries/${entry}`} onClick={backToWhere} className="self-start text-[13px] text-accent-400 hover:underline" data-testid="reader-back">
      ‹ {t('reader.back')}
    </Link>
  )
  if (state === 'loading')
    return (
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 py-5 md:px-9" data-testid="reader-page">
        {back}
        <p className="m-0 text-sm text-mist-500">{t('reader.loading')}</p>
      </div>
    )
  if (state !== 'ok' || !view)
    return (
      <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 py-5 md:px-9" data-testid="reader-page">
        {back}
        <p role="alert" className="m-0 text-sm text-mist-300" data-testid="reader-gone">
          {state === 'gone' ? t('reader.gone') : t('errors.network')}
        </p>
      </div>
    )

  const current = bar?.kind === 'mark' ? view.highlights.find((one) => one.id === bar.id) ?? null : null
  return (
    <div ref={page} className="relative mx-auto flex w-full flex-col gap-4 px-4 py-5 md:px-9" style={{ maxWidth: look.wide ? 1000 : 780 }} data-testid="reader-page">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {back}
        <div className="flex items-center gap-1.5" role="group" aria-label={t('reader.look')}>
          <button
            type="button"
            className="nn-btn nn-btn-quiet min-w-10 px-2"
            disabled={look.size === 0}
            aria-label={t('reader.smaller')}
            onClick={() => keepLook({ ...look, size: look.size - 1 })}
            data-testid="reader-smaller"
          >
            {t('reader.smallerShort')}
          </button>
          <button
            type="button"
            className="nn-btn nn-btn-quiet min-w-10 px-2"
            disabled={look.size === SIZES.length - 1}
            aria-label={t('reader.larger')}
            onClick={() => keepLook({ ...look, size: look.size + 1 })}
            data-testid="reader-larger"
          >
            {t('reader.largerShort')}
          </button>
          <button type="button" className="nn-btn nn-btn-quiet max-sm:hidden" aria-pressed={look.wide} onClick={() => keepLook({ ...look, wide: !look.wide })} data-testid="reader-width">
            {t('reader.width')}
          </button>
        </div>
      </div>
      <header className="flex flex-col gap-1 border-b border-ink-700 pb-4">
        <h1 className="m-0 break-words text-2xl font-bold leading-tight text-mist-100" data-testid="reader-title">
          {view.title}
        </h1>
        <p className="m-0 flex flex-wrap gap-x-2 text-[13px] text-mist-500" data-testid="reader-meta">
          <a href={webLink(view.url) ? view.url : undefined} target="_blank" rel="noopener noreferrer" className="text-accent-400 hover:underline">
            {view.host}
          </a>
          <span aria-hidden>·</span>
          <span>{t('reader.version', { when: formatMoment(view.version.created_at, i18n.language) })}</span>
        </p>
        {view.blocks.length > 0 && !view.may_mark && (
          <p className="m-0 text-xs text-mist-500" data-testid="reader-read-only">
            {t('reader.readOnly')}
          </p>
        )}
        {view.blocks.length > 0 && view.may_mark && view.highlights.length === 0 && (
          <p className="m-0 text-xs text-mist-500" data-testid="reader-hint">
            {t('reader.hint')}
          </p>
        )}
      </header>
      {problem && (
        <p role="alert" className="m-0 text-sm text-bad-500" data-testid="reader-problem">
          {problem}
        </p>
      )}
      {view.blocks.length === 0 ? (
        <p className="m-0 text-sm text-mist-300" data-testid="reader-empty">
          {t('reader.empty')}
        </p>
      ) : (
        <div
          ref={text}
          className="break-words leading-[1.7] [overflow-wrap:anywhere]"
          style={{ fontSize: SIZES[look.size] }}
          onClick={(event) => openMark(event.target)}
          onKeyDown={(event) => {
            if ((event.key === 'Enter' || event.key === ' ') && (event.target as Element).closest?.('[data-hid]')) {
              event.preventDefault()
              openMark(event.target)
            }
          }}
          data-testid="reader-text"
        >
          {article}
        </div>
      )}
      {bar && (bar.kind === 'new' || current) && (
        <div
          ref={barNode}
          role="toolbar"
          aria-label={t('reader.toolbar')}
          className="nn-card absolute z-20 flex -translate-x-1/2 flex-col gap-1.5 p-1.5 shadow-lg"
          style={{ top: bar.top, left: Math.max(110, Math.min(bar.left, (page.current?.clientWidth ?? 400) - 110)) }}
          data-testid="reader-bar"
        >
          {(bar.kind === 'new' || view.may_mark) && (
            <div className="flex items-center gap-1">
              {COLORS.map((color) => (
                <button
                  key={color}
                  type="button"
                  className="flex h-8 w-8 items-center justify-center rounded-full hover:bg-ink-700"
                  aria-label={t('reader.mark', { color: t(`reader.colors.${color}`) })}
                  aria-pressed={current ? current.color === color : undefined}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => void (current ? recolor(current, color) : make(color))}
                  data-testid={`reader-color-${color}`}
                >
                  <span
                    className={`block h-5 w-5 rounded-full ${current?.color === color ? 'ring-2 ring-mist-100 ring-offset-2 ring-offset-ink-900' : ''}`}
                    style={{ background: MARK_DOT[color] }}
                    aria-hidden
                  />
                </button>
              ))}
              <span className="mx-0.5 h-5 w-px bg-ink-700" aria-hidden />
              <button
                type="button"
                className="nn-btn nn-btn-quiet h-8 px-2.5 text-[13px]"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => (current ? setNoteFor(current) : void make('yellow', true))}
                data-testid="reader-note"
              >
                {t('reader.note')}
              </button>
              {current && (
                <button type="button" className="nn-btn nn-btn-quiet h-8 px-2.5 text-[13px] text-bad-500" onClick={() => void drop(current)} data-testid="reader-remove">
                  {t('reader.remove')}
                </button>
              )}
            </div>
          )}
          {current?.note && (
            <p className="m-0 max-w-[280px] whitespace-pre-wrap break-words px-1.5 pb-1 text-[13px] text-mist-200" data-testid="reader-bar-note">
              {current.note}
            </p>
          )}
        </div>
      )}
      {noteFor && <NoteDialog mark={noteFor} onClose={() => setNoteFor(null)} onSave={(note) => saveNote(noteFor, note)} />}
    </div>
  )
}
