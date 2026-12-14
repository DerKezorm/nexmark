/**
 * "Letzte Änderungen" (drawing A-Letzte, MARK-7 AC-2, AC-6, AC-7, AC-10, AC-13, EC-5 to EC-8, EC-16): every change of
 * every list the account sees, newest first, grouped by days in the person's time zone; filters kind, list, "Nur neue";
 * "Alles als gesehen markieren" for all lists or the one filtered. A row opens the history with this change compared.
 */
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { Check } from '../components/Check'
import { problemText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { listName, listPathName } from '../lists/looks'
import { colorOf } from '../lists/palette'
import { refreshLists, useLists } from '../lists/store'
import { formatTime, Segment, SelectField } from '../vendor/nexui'
import { changesApi, type ChangeItem, type Recent, type Topic } from './api'
import { archiveHint, dayLabel, eventText, watchKindText } from './words'

const TOPICS: readonly ('' | Topic)[] = ['', 'price', 'word', 'any', 'dead']

function Row({ item }: { item: ChangeItem }) {
  const { t, i18n } = useTranslation()
  const list = listName(item.list, t)
  const hint =
    item.kind === 'dead' ? archiveHint(item.archived_at, t, i18n.language) : item.kind === 'area_missing' ? t('changes.rechoose') : watchKindText(item.watch_kind, t)
  const meta = [hint, item.host, item.owner ? t('changes.listOf', { name: item.owner.name }) : ''].filter(Boolean).join(' · ')
  const warn = item.kind === 'dead' || item.kind === 'area_missing'
  return (
    <li className="border-t border-ink-800 first:border-t-0">
      <Link
        to={`/entries/${item.entry_id}/history?event=${item.id}`}
        className="flex min-w-0 items-start gap-3 px-4 py-3 hover:bg-ink-800/60"
        data-testid="change-row"
        data-new={item.new ? 'true' : 'false'}
      >
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <span className="min-w-0 break-words text-[14px] font-semibold text-mist-100" data-testid="change-title">
              {item.title}
            </span>
            <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-mist-500">
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: colorOf(item.list.color, item.list.inbox) }} aria-hidden />
              <span className="break-words">{list}</span>
            </span>
          </div>
          <p className={'m-0 break-words text-[13px] ' + (warn ? 'text-warn-500' : 'text-mist-200')} data-testid="change-sentence">
            {eventText(item.kind, item.sentence, t, i18n.language, item.created_at)}
          </p>
          <p className="m-0 break-words text-xs text-mist-500" data-testid="change-meta">
            {meta}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <span className="text-xs tabular-nums text-mist-500">{formatTime(item.created_at, i18n.language)}</span>
          {item.new && (
            <span className="rounded-full bg-accent-wash px-2 py-0.5 text-[11px] font-semibold text-accent-400" data-testid="change-new">
              {t('changes.new')}
            </span>
          )}
        </div>
      </Link>
    </li>
  )
}

function names(list: string[], language: string): string {
  try {
    return new Intl.ListFormat(language, { style: 'long', type: 'conjunction' }).format(list)
  } catch {
    return list.join(', ')
  }
}

export function RecentPage() {
  const { t, i18n } = useTranslation()
  const { listing } = useLists()
  useTitle(t('changes.title'))
  const [topic, setTopic] = useState<'' | Topic>('')
  const [listId, setListId] = useState('')
  const [onlyNew, setOnlyNew] = useState(false)
  const [found, setFound] = useState<Recent | null>(null)
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [beat, setBeat] = useState(0)
  const marking = useRef(false)
  const query = { topic, list_id: listId ? Number(listId) : undefined, only_new: onlyNew }

  useEffect(() => {
    let live = true
    changesApi
      .recent({ topic, list_id: listId ? Number(listId) : undefined, only_new: onlyNew })
      .then((answer) => {
        if (live) setFound(answer)
      })
      .catch(() => {
        if (live) setProblem(t('errors.network'))
      })
    return () => {
      live = false
    }
  }, [topic, listId, onlyNew, beat, t])

  const lists = [...(listing?.own ?? []), ...(listing?.shared ?? [])]
  const filtered = topic !== '' || listId !== '' || onlyNew
  const items = found?.items ?? []

  const older = async () => {
    if (!found?.next) return
    setMore(true)
    try {
      const answer = await changesApi.recent({ ...query, before: found.next })
      setFound({ ...answer, items: [...found.items, ...answer.items] })
    } catch {
      setProblem(t('errors.network'))
    } finally {
      setMore(false)
    }
  }

  // A double click marks once (EC-10): the second click finds the first one running.
  const markAll = async () => {
    if (marking.current) return
    marking.current = true
    setBusy(true)
    setProblem('')
    try {
      await changesApi.seen(listId ? { list_id: Number(listId) } : {})
      setBeat((value) => value + 1)
      void refreshLists()
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      marking.current = false
      setBusy(false)
    }
  }

  const days: { day: string; items: ChangeItem[] }[] = []
  for (const item of items) {
    const last = days[days.length - 1]
    if (last && last.day === item.day) last.items.push(item)
    else days.push({ day: item.day, items: [item] })
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 p-4 md:p-8" data-testid="changes-page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="m-0 text-lg font-semibold text-mist-100">{t('changes.title')}</h1>
          <p className="m-0 mt-1 text-sm text-mist-500" data-testid="changes-lead">
            {found && found.new_total > 0 ? t('changes.leadNew', { count: found.new_total }) : t('changes.lead')}
          </p>
        </div>
        <button type="button" className="nn-btn nn-btn-quiet" disabled={busy || !found || found.new_total === 0} onClick={() => void markAll()} data-testid="changes-seen-all">
          {t('changes.seenAll')}
        </button>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Segment<'' | Topic>
          label={t('changes.filter.kind')}
          hideLabel
          value={topic}
          onChange={setTopic}
          options={TOPICS.map((value) => ({ value, label: t(`changes.topic.${value || 'all'}`), testId: `changes-topic-${value || 'all'}` }))}
          testId="changes-topic"
        />
        <div className="min-w-[10rem]">
          <SelectField
            label={t('changes.filter.list')}
            value={listId}
            onChange={(event) => setListId(event.target.value)}
            options={[{ value: '', label: t('changes.allLists') }, ...lists.map((list) => ({ value: String(list.id), label: listPathName(list, t) }))]}
            data-testid="changes-list"
          />
        </div>
        <label className="inline-flex items-center gap-2 pb-2 text-sm text-mist-300">
          <Check checked={onlyNew} onChange={setOnlyNew} data-testid="changes-only-new" />
          {t('changes.onlyNew')}
        </label>
      </div>
      {problem && (
        <p role="alert" className="m-0 text-[13px] text-bad-500">
          {problem}
        </p>
      )}
      {found && items.length === 0 && (
        <div className="nn-card p-6 text-center" data-testid={filtered ? 'changes-no-match' : 'changes-empty'}>
          <p className="m-0 text-sm text-mist-300">{filtered ? t('changes.noMatch') : t('changes.empty')}</p>
          {filtered && (
            <button
              type="button"
              className="mt-3 text-[13px] text-accent-400 hover:underline"
              onClick={() => {
                setTopic('')
                setListId('')
                setOnlyNew(false)
              }}
              data-testid="changes-reset"
            >
              {t('changes.reset')}
            </button>
          )}
        </div>
      )}
      {days.map((group) => (
        <section key={group.day} className="flex flex-col gap-1.5" data-testid="changes-day">
          <h2 className="m-0 px-1 text-[11px] font-semibold uppercase tracking-wide text-mist-500" data-testid="changes-day-label">
            {dayLabel(group.day, found?.today ?? group.day, t, i18n.language)}
          </h2>
          <ul className="nn-card m-0 list-none overflow-hidden p-0">
            {group.items.map((item) => (
              <Row key={item.id} item={item} />
            ))}
          </ul>
        </section>
      ))}
      {found?.next && (
        <button type="button" className="nn-btn nn-btn-quiet self-center" disabled={more} onClick={() => void older()} data-testid="changes-more">
          {t('changes.more')}
        </button>
      )}
      {found?.others && items.length > 0 && (
        <p className="m-0 text-xs text-mist-500" data-testid="changes-others">
          {t('changes.others', { count: found.others.names.length, names: names(found.others.names, i18n.language), list: listName(found.others.list, t) })}
        </p>
      )}
    </div>
  )
}
