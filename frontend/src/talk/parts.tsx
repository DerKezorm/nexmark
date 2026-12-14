/**
 * Voting and commenting in shared lists (drawings G-Geteilt, G-Kommentare, H-Liste, H-Eintrag; MARK-11): the thumbs
 * with their numbers on every row, the box of an entry with "Dafür"/"Dagegen" and who voted how, the history
 * "Kommentare und Änderungen" with the own comments to change and delete, the field with @ to mention someone, and the
 * sentence under a shared list. In a list nobody else has none of it shows (AC-11).
 */
import { MessageSquare, ThumbsDown, ThumbsUp } from 'lucide-react'
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import type { TFunction } from 'i18next'

import { Avatar } from '../components/Avatar'
import { eventText } from '../changes/words'
import type { Entry, EntryDetail } from '../entries/api'
import { problemText } from '../lib/errors'
import type { Person } from '../lists/api'
import { ConfirmDialog, formatMoment } from '../vendor/nexui'
import { talkApi, type Comment, type HistoryItem, type Mentionable, type Talk, type TalkState, type Vote, type Votes } from './api'
import { talkLine } from './words'

function newKey(): string {
  return Math.random().toString(36).slice(2, 12)
}

/** One vote at a time and only the last answer counts: a double click or two quick clicks end in what the server has
 * (EC-7). */
function useVoting(entryId: number, apply: (votes: Votes) => void) {
  const asked = useRef(0)
  const [problem, setProblem] = useState('')
  const vote = useCallback(
    async (value: Vote) => {
      const mine = ++asked.current
      try {
        const votes = await talkApi.vote(entryId, value)
        if (mine === asked.current) {
          apply(votes)
          setProblem('')
        }
      } catch (error) {
        if (mine === asked.current) setProblem(problemText(error))
      }
    },
    [entryId, apply],
  )
  return { vote, problem }
}

function thumbClass(on: boolean): string {
  return 'inline-flex h-7 items-center gap-1 rounded-full border px-2 text-xs ' + (on ? 'border-accent-500 bg-accent-wash font-semibold text-accent-400' : 'border-ink-700 text-mist-400 hover:text-mist-100')
}

/** The thumbs and the number of comments on a row (G-Geteilt, AC-1, AC-2); at phone width "3 dafür, 1 dagegen". */
export function RowTalk({ entry }: { entry: Entry }) {
  const { t } = useTranslation()
  const [talk, setShown] = useState<Talk | null>(entry.talk ?? null)
  // The state as the last click left it, also before the page drew it (two clicks in a row, EC-7).
  const current = useRef<Talk | null>(entry.talk ?? null)
  const setTalk = useCallback((next: Talk | null) => {
    current.current = next
    setShown(next)
  }, [])
  useEffect(() => setTalk(entry.talk ?? null), [entry.talk, setTalk])
  const apply = useCallback((votes: Votes) => {
    if (current.current) setTalk({ ...current.current, up: votes.up, down: votes.down, mine: votes.mine })
  }, [setTalk])
  const { vote } = useVoting(entry.id, apply)
  if (!talk) return null
  const press = (value: 1 | -1) => {
    const now = current.current ?? talk
    const next: Vote = now.mine === value ? 0 : value
    // At once on the page; the server's answer then says how it stands.
    setTalk({ ...now, mine: next, up: now.up - (now.mine === 1 ? 1 : 0) + (next === 1 ? 1 : 0), down: now.down - (now.mine === -1 ? 1 : 0) + (next === -1 ? 1 : 0) })
    void vote(next)
  }
  const line = talkLine(talk, t)
  return (
    <span className="inline-flex items-center gap-1.5" data-testid="row-talk">
      <span className="inline-flex items-center gap-1.5 max-sm:hidden">
        <button type="button" className={thumbClass(talk.mine === 1)} aria-pressed={talk.mine === 1} aria-label={t('talk.voteUp')} title={t('talk.voteUp')} onClick={() => press(1)} data-testid="row-vote-up">
          <ThumbsUp className="h-3.5 w-3.5" aria-hidden />
          <span data-testid="row-up">{talk.up}</span>
        </button>
        <button type="button" className={thumbClass(talk.mine === -1)} aria-pressed={talk.mine === -1} aria-label={t('talk.voteDown')} title={t('talk.voteDown')} onClick={() => press(-1)} data-testid="row-vote-down">
          <ThumbsDown className="h-3.5 w-3.5" aria-hidden />
          <span data-testid="row-down">{talk.down}</span>
        </button>
      </span>
      {line && (
        <span className="whitespace-nowrap sm:hidden" data-testid="row-talk-line">
          {line}
        </span>
      )}
      <Link to={`/entries/${entry.id}`} className="inline-flex items-center gap-1 whitespace-nowrap hover:text-mist-100" aria-label={t('talk.comments', { count: talk.comments })} title={t('talk.comments', { count: talk.comments })} data-testid="row-comments">
        <MessageSquare className="h-3.5 w-3.5" aria-hidden />
        {talk.comments}
      </Link>
    </span>
  )
}

/** Text with its http and https addresses as links; everything else stays text, HTML too (EC-2). */
export function Linked({ text }: { text: string }) {
  const parts = text.split(/(https?:\/\/[^\s<>"']+)/g)
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <a key={index} href={part} target="_blank" rel="noopener noreferrer nofollow" className="text-accent-400 underline break-all">
            {part}
          </a>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  )
}

function names(people: (Person | null)[], t: TFunction): string {
  return people.map((person) => person?.name ?? t('talk.former')).join(', ')
}

function VotesCard({ entryId, votes, onVotes }: { entryId: number; votes: Votes; onVotes: (votes: Votes) => void }) {
  const { t } = useTranslation()
  const { vote, problem } = useVoting(entryId, onVotes)
  const press = (value: 1 | -1) => void vote(votes.mine === value ? 0 : value)
  return (
    <div className="nn-card flex flex-col gap-2.5 p-3.5" data-testid="talk-votes">
      <span className="text-[13px] font-semibold text-mist-100">{t('talk.votes')}</span>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={thumbClass(votes.mine === 1) + ' h-8 px-3 text-[13px]'} aria-pressed={votes.mine === 1} onClick={() => press(1)} data-testid="talk-up">
          <ThumbsUp className="h-4 w-4" aria-hidden />
          {t('talk.upCount', { count: votes.up })}
        </button>
        <button type="button" className={thumbClass(votes.mine === -1) + ' h-8 px-3 text-[13px]'} aria-pressed={votes.mine === -1} onClick={() => press(-1)} data-testid="talk-down">
          <ThumbsDown className="h-4 w-4" aria-hidden />
          {t('talk.downCount', { count: votes.down })}
        </button>
      </div>
      {votes.up_people.length > 0 && (
        <p className="m-0 break-words text-xs text-mist-400" data-testid="talk-up-names">
          {t('talk.upNames', { names: names(votes.up_people, t) })}
        </p>
      )}
      {votes.down_people.length > 0 && (
        <p className="m-0 break-words text-xs text-mist-400" data-testid="talk-down-names">
          {t('talk.downNames', { names: names(votes.down_people, t) })}
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-xs text-bad-500">
          {problem}
        </p>
      )}
    </div>
  )
}

function CommentRow({ comment, onChanged, onDelete }: { comment: Comment; onChanged: (comment: Comment) => void; onDelete: (comment: Comment) => void }) {
  const { t, i18n } = useTranslation()
  const [draft, setDraft] = useState<string | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const name = comment.author?.name ?? t('talk.former')
  const save = async () => {
    if (draft === null || !draft.trim() || busy) return
    setBusy(true)
    try {
      onChanged(await talkApi.change(comment.id, draft))
      setDraft(null)
      setProblem('')
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <li className="flex min-w-0 gap-2.5 border-t border-ink-800 py-2.5 first:border-t-0" data-testid="talk-comment" data-id={comment.id}>
      {comment.author ? <Avatar accountId={comment.author.id} name={comment.author.name} stamp={comment.author.avatar} size={28} /> : <Avatar accountId={0} name="?" size={28} />}
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-xs">
          <span className="font-semibold text-mist-100" data-testid="talk-comment-author">
            {name}
          </span>
          <span className="text-mist-500" data-testid="talk-comment-time">
            {formatMoment(comment.created_at, i18n.language)}
            {comment.edited_at ? ` · ${t('talk.edited')}` : ''}
          </span>
        </div>
        {draft === null ? (
          <p className="m-0 whitespace-pre-wrap break-words text-sm text-mist-200" data-testid="talk-comment-text">
            <Linked text={comment.text} />
          </p>
        ) : (
          <div className="flex flex-col gap-1.5">
            <textarea className="nn-field min-h-[70px] w-full resize-y py-2 text-sm" value={draft} maxLength={5000} aria-label={t('talk.field')} onChange={(event) => setDraft(event.target.value)} data-testid="talk-edit-field" />
            <div className="flex gap-2">
              <button type="button" className="nn-btn nn-btn-accent h-8" disabled={busy || !draft.trim()} onClick={() => void save()} data-testid="talk-edit-save">
                {t('talk.save')}
              </button>
              <button type="button" className="nn-btn nn-btn-quiet h-8" onClick={() => { setDraft(null); setProblem('') }}>
                {t('talk.cancel')}
              </button>
            </div>
          </div>
        )}
        {problem && (
          <p role="alert" className="m-0 text-xs text-bad-500">
            {problem}
          </p>
        )}
        {draft === null && (comment.may_edit || comment.may_delete) && (
          <div className="flex gap-3 text-xs">
            {comment.may_edit && (
              <button type="button" className="text-mist-500 hover:text-mist-100" onClick={() => setDraft(comment.text)} data-testid="talk-comment-edit">
                {t('talk.edit')}
              </button>
            )}
            {comment.may_delete && (
              <button type="button" className="text-mist-500 hover:text-bad-500" onClick={() => onDelete(comment)} data-testid="talk-comment-delete">
                {t('talk.delete')}
              </button>
            )}
          </div>
        )}
      </div>
    </li>
  )
}

function EventRow({ entryId, item }: { entryId: number; item: Extract<HistoryItem, { type: 'event' }> }) {
  const { t, i18n } = useTranslation()
  return (
    <li className="flex min-w-0 items-start gap-2.5 border-t border-ink-800 py-2.5 text-xs first:border-t-0" data-testid="talk-event" data-id={item.id}>
      <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-accent-500" aria-hidden />
      <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
        <span className="break-words text-mist-200" data-testid="talk-event-sentence">
          {eventText(item.kind, item.sentence, t, i18n.language, item.created_at)}
        </span>
        <span className="text-mist-500">{formatMoment(item.created_at, i18n.language)}</span>
        <Link to={`/entries/${entryId}/history?event=${item.id}`} className="text-accent-400 hover:underline" data-testid="talk-event-view">
          {t('talk.view')}
        </Link>
      </div>
    </li>
  )
}

/** The "@name" the caret stands in, or null. */
function mentionAt(text: string, caret: number): { start: number; typed: string } | null {
  const found = /(^|\s)@([\p{L}\p{N}_.-]*)$/u.exec(text.slice(0, caret))
  return found ? { start: caret - found[2]!.length - 1, typed: found[2]! } : null
}

function CommentField({ entryId, onSent }: { entryId: number; onSent: () => void }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const [caret, setCaret] = useState(0)
  const [people, setPeople] = useState<Mentionable[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const key = useRef(newKey())
  const field = useRef<HTMLTextAreaElement>(null)

  const loadPeople = () => {
    if (people === null) talkApi.mentions(entryId).then((found) => setPeople(found.people)).catch(() => setPeople([]))
  }
  const at = mentionAt(text, caret)
  const typed = at?.typed.toLocaleLowerCase() ?? ''
  const shown = at && people ? people.filter((person) => person.name.toLocaleLowerCase().startsWith(typed) || person.handle.toLocaleLowerCase().startsWith(typed)).slice(0, 6) : []

  const pick = (person: Mentionable) => {
    if (!at) return
    const before = text.slice(0, at.start)
    const after = text.slice(caret)
    const next = `${before}@${person.name} ${after}`
    setText(next)
    const place = before.length + person.name.length + 2
    setCaret(place)
    requestAnimationFrame(() => {
      field.current?.focus()
      field.current?.setSelectionRange(place, place)
    })
  }

  const send = async () => {
    if (!text.trim() || busy) return
    setBusy(true)
    try {
      await talkApi.say(entryId, text, key.current)
      setText('')
      setProblem('')
      key.current = newKey()
      onSent()
    } catch (error) {
      // EC-8: not arrived, the text stays in the field; the same key again makes it once.
      setProblem(problemText(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <div className="relative">
        <textarea
          ref={field}
          className="nn-field min-h-[70px] w-full resize-y py-2 text-sm"
          value={text}
          maxLength={5000}
          placeholder={t('talk.placeholder')}
          aria-label={t('talk.field')}
          onFocus={loadPeople}
          onChange={(event) => {
            setText(event.target.value)
            setCaret(event.target.selectionStart ?? event.target.value.length)
          }}
          onSelect={(event) => setCaret(event.currentTarget.selectionStart ?? 0)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && shown.length > 0) {
              event.preventDefault()
              pick(shown[0]!)
            }
          }}
          data-testid="talk-field"
        />
        {shown.length > 0 && (
          <ul role="listbox" aria-label={t('talk.mentions')} className="nn-card absolute left-0 right-0 top-full z-20 m-0 mt-1 list-none p-1" data-testid="talk-mentions">
            {shown.map((person) => (
              <li key={person.id}>
                <button type="button" role="option" aria-selected={false} className="nn-menu-item flex w-full items-center gap-2" onMouseDown={(event) => event.preventDefault()} onClick={() => pick(person)} data-testid="talk-mention">
                  <Avatar accountId={person.id} name={person.name} stamp={person.avatar} size={22} />
                  <span className="truncate" data-testid="talk-mention-name">{person.name}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="m-0 text-xs text-mist-500" data-testid="talk-hint">
        {t('talk.hint')}
      </p>
      {problem && (
        <p role="alert" className="m-0 text-xs text-bad-500" data-testid="talk-problem">
          {problem}
        </p>
      )}
      <div className="flex justify-end">
        <button type="button" className="nn-btn nn-btn-accent h-8" disabled={busy || !text.trim()} onClick={() => void send()} data-testid="talk-send">
          {t('talk.send')}
        </button>
      </div>
    </div>
  )
}

/** The box of an entry in a shared list (G-Kommentare, H-Eintrag): votes with names, the history, the field. */
export function TalkBox({ entry }: { entry: EntryDetail }) {
  const { t } = useTranslation()
  const [state, setState] = useState<TalkState | null>(null)
  const [deleting, setDeleting] = useState<Comment | null>(null)
  const [problem, setProblem] = useState('')
  const asked = useRef(0)
  // Only in a shared list; an answer without `talk` (an older server) has none either.
  const hidden = !entry.talk
  const load = useCallback(() => {
    if (hidden) return
    const mine = ++asked.current
    talkApi
      .load(entry.id)
      .then((found) => {
        if (mine === asked.current) setState(found)
      })
      .catch(() => undefined)
  }, [entry.id, hidden])
  useEffect(load, [load])
  const onVotes = useCallback((votes: Votes) => setState((before) => (before ? { ...before, votes } : before)), [])

  if (hidden || !state?.shared || !state.votes) return null
  const remove = async () => {
    if (!deleting) return
    try {
      await talkApi.remove(deleting.id)
      setDeleting(null)
      setProblem('')
      load()
    } catch (error) {
      setProblem(problemText(error))
    }
  }
  const items: ReactNode[] = state.items.map((item) =>
    item.type === 'comment' ? (
      <CommentRow key={`c${item.id}`} comment={item} onDelete={setDeleting} onChanged={(changed) => setState({ ...state, items: state.items.map((each) => (each.type === 'comment' && each.id === changed.id ? changed : each)) })} />
    ) : (
      <EventRow key={`e${item.id}`} entryId={entry.id} item={item} />
    ),
  )
  return (
    <>
      <VotesCard entryId={entry.id} votes={state.votes} onVotes={onVotes} />
      <div className="nn-card flex flex-col gap-2 p-3.5" data-testid="talk-history">
        <span className="text-[13px] font-semibold text-mist-100">{t('talk.history')}</span>
        {items.length === 0 ? (
          <p className="m-0 text-xs text-mist-500" data-testid="talk-empty">
            {t('talk.empty')}
          </p>
        ) : (
          <ul className="m-0 max-h-[32rem] list-none overflow-y-auto p-0">{items}</ul>
        )}
        <CommentField entryId={entry.id} onSent={load} />
      </div>
      {deleting && (
        <ConfirmDialog
          title={t('talk.deleteTitle')}
          text={t('talk.deleteText')}
          confirm={{ label: t('talk.delete'), kind: 'danger', icon: 'Trash2' }}
          cancel={t('talk.cancel')}
          closeLabel={t('common.close')}
          error={problem || undefined}
          onConfirm={() => void remove()}
          onCancel={() => { setDeleting(null); setProblem('') }}
          testId="talk-delete-dialog"
        />
      )}
    </>
  )
}

/** The sentence under a shared list (AC-12). */
export function SharedNote() {
  const { t } = useTranslation()
  return (
    <p className="m-0 px-4 pb-4 text-xs text-mist-500 md:px-6" data-testid="talk-shared-note">
      {t('talk.shared')}
    </p>
  )
}
