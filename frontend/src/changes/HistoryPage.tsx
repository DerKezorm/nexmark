/**
 * The history of an entry (drawings A-Verlauf and A-Bild, MARK-7 AC-3, AC-4, AC-5, AC-9, AC-12, EC-1 to EC-4, EC-7,
 * EC-9, EC-11 to EC-14, EC-17): its versions newest first, each with what changed, two of them ticked to compare
 * (ab Werk the newest and the one before, or the change it was opened at), the comparison as text or as picture,
 * "Nur Bereich" or "Ganze Seite".
 */
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { FromBrowser } from '../archive/parts'
import { reasonText } from '../archive/slots'
import { Check } from '../components/Check'
import { problemText } from '../lib/errors'
import { useTitle } from '../lib/title'
import { listName } from '../lists/looks'
import { colorOf } from '../lists/palette'
import { refreshLists } from '../lists/store'
import { formatMoment, Segment, SelectField } from '../vendor/nexui'
import { changesApi, type Area, type Comparison, type History, type HistoryItem, type HistoryVersion } from './api'
import { ImageCompare } from './ImageCompare'
import { TextCompare } from './TextCompare'
import { eventText } from './words'

type Mode = 'text' | 'image'
type Scope = 'area' | 'page'

function isVersion(item: HistoryItem): item is HistoryVersion {
  return item.item === 'version'
}

/** The areas to choose from: every watcher's, then the ones set before (D15). */
function areasOf(history: History): Area[] {
  const out: Area[] = []
  for (const watcher of history.watchers) if (watcher.area && !out.some((area) => area.selector === watcher.area!.selector)) out.push(watcher.area)
  for (const change of history.area_changes)
    if (change.selector && !out.some((area) => area.selector === change.selector)) out.push({ selector: change.selector, name: change.area })
  return out
}

function VersionLine({ version, chosen, onChoose, single }: { version: HistoryVersion; chosen: boolean; onChoose: (on: boolean) => void; single: boolean }) {
  const { t, i18n } = useTranslation()
  const when = formatMoment(version.created_at, i18n.language)
  const lines = version.events.length ? version.events.map((event) => eventText(event.kind, event.sentence, t, i18n.language, event.created_at)) : [reasonText(version, t)]
  return (
    <li className="flex items-start gap-2.5 border-t border-ink-800 py-2 first:border-t-0" data-testid="history-version" data-id={version.id}>
      {!single && <Check checked={chosen} onChange={onChoose} aria-label={t('changes.history.choose', { when })} data-testid="history-pick" />}
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="flex flex-wrap items-center gap-2 text-xs text-mist-500">
          {when}
          {version.reason === 'browser' && <FromBrowser />}
          {version.new && (
            <span className="rounded-full bg-accent-wash px-1.5 py-px text-[10px] font-semibold text-accent-400" data-testid="history-new">
              {t('changes.new')}
            </span>
          )}
        </span>
        {lines.map((line, index) => (
          <span key={index} className="break-words text-[13px] text-mist-200" data-testid="history-sentence">
            {line}
          </span>
        ))}
      </div>
    </li>
  )
}

export function HistoryPage() {
  const { t, i18n } = useTranslation()
  const { entryId } = useParams()
  const [search] = useSearchParams()
  const id = Number(entryId)
  const event = Number(search.get('event')) || undefined
  const wantedAfter = Number(search.get('b')) || undefined
  const [history, setHistory] = useState<History | null>(null)
  const [problem, setProblem] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const [mode, setMode] = useState<Mode>('text')
  const [scope, setScope] = useState<Scope>('area')
  const [area, setArea] = useState('')
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [compareProblem, setCompareProblem] = useState('')
  const [more, setMore] = useState(false)
  useTitle(history?.entry.title ?? t('changes.history.title'))

  useEffect(() => {
    let live = true
    changesApi
      .history(id, { event })
      .then((answer) => {
        if (!live) return
        setHistory(answer)
        const versions = answer.items.filter(isVersion)
        const opened = event ? answer.items.flatMap((item) => (isVersion(item) ? item.events : item.item === 'event' ? [item] : [])).find((each) => each.id === event) : undefined
        let start: number[] = versions.slice(0, 2).map((version) => version.id)
        if (opened?.version_before && opened.version_after) start = [opened.version_after, opened.version_before]
        else if (wantedAfter) {
          const at = versions.findIndex((version) => version.id === wantedAfter)
          if (at >= 0) start = versions.slice(at, at + 2).map((version) => version.id)
        }
        setPicked(start)
        // The area of the watcher whose change is looked at (AC-9, D15).
        const watcher = answer.watchers.find((row) => row.id === opened?.watcher_id && row.area) ?? answer.watchers.find((row) => row.area)
        const areas = areasOf(answer)
        setArea(watcher?.area?.selector ?? areas[0]?.selector ?? '')
        if (event) void refreshLists()
      })
      .catch((error) => {
        if (live) setProblem(problemText(error))
      })
    return () => {
      live = false
    }
  }, [id, event, wantedAfter])

  const areas = useMemo(() => (history ? areasOf(history) : []), [history])
  const versions = useMemo(() => (history ? history.items.filter(isVersion) : []), [history])
  const pair = picked.length === 2 ? [...picked].sort((one, two) => one - two) : null
  const useScope: Scope = areas.length && area ? scope : 'page'

  useEffect(() => {
    if (!pair) {
      setComparison(null)
      return
    }
    let live = true
    setCompareProblem('')
    changesApi
      .compare(id, { a: pair[0], b: pair[1], scope: useScope, area: useScope === 'area' ? area : undefined })
      .then((answer) => {
        if (live) setComparison(answer)
      })
      .catch((error) => {
        if (!live) return
        setComparison(null)
        setCompareProblem(problemText(error))
      })
    return () => {
      live = false
    }
    // `pair` is read through its two numbers.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, pair?.[0], pair?.[1], useScope, area])

  const choose = (versionId: number, on: boolean) => {
    setPicked((now) => {
      if (!on) return now.filter((each) => each !== versionId)
      const next = [...now.filter((each) => each !== versionId), versionId]
      return next.slice(-2)
    })
  }

  const older = async () => {
    if (!history?.next) return
    setMore(true)
    try {
      const answer = await changesApi.history(id, { before: history.next })
      setHistory({ ...answer, items: [...history.items, ...answer.items] })
    } catch (error) {
      setProblem(problemText(error))
    } finally {
      setMore(false)
    }
  }

  if (problem && !history)
    return (
      <p role="alert" className="m-4 text-[13px] text-bad-500 md:m-8">
        {problem}
      </p>
    )
  if (!history) return null
  const entry = history.entry
  const file = !!comparison?.file
  const shownMode: Mode = file ? 'image' : mode
  const single = history.total < 2
  const keep = history.keep ?? history.keep_list
  const after = versions.find((version) => version.id === pair?.[1])
  const watcherKinds = [...new Set(history.watchers.map((row) => t(`watchers.kind.${row.kind}`, { defaultValue: '' })).filter(Boolean))]

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4 md:p-8" data-testid="history-page">
      <nav className="flex min-w-0 flex-wrap items-center gap-1.5 text-sm text-mist-500">
        <Link to={`/lists/${entry.list.id}`} className="inline-flex items-center gap-1.5 hover:underline" data-testid="history-list">
          ‹ <span className="h-2 w-2 rounded-full" style={{ background: colorOf(entry.list.color, entry.list.inbox) }} aria-hidden />
          {listName(entry.list, t)}
        </Link>
        <span aria-hidden>/</span>
        <Link to={`/entries/${entry.id}`} className="min-w-0 break-words font-semibold text-mist-100 hover:underline" data-testid="history-entry">
          {entry.title}
        </Link>
      </nav>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="m-0 min-w-0 break-words text-xs text-mist-500" data-testid="history-line">
          {[entry.host, watcherKinds.length ? t('changes.watcher', { kind: watcherKinds.join(', ') }) : '', t('changes.history.count', { count: history.total })].filter(Boolean).join(' · ')}
        </p>
        <a href={entry.url} target="_blank" rel="noopener noreferrer" className="nn-btn nn-btn-quiet" data-testid="history-open">
          {t('changes.history.open')}
        </a>
      </div>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
        <section className="nn-card flex flex-col gap-1 p-3.5 lg:w-[22rem] lg:shrink-0" data-testid="history-versions">
          <h2 className="m-0 text-[11px] font-semibold uppercase tracking-wide text-mist-500">
            {single ? t('changes.history.versions') : t('changes.history.versionsPick')}
          </h2>
          <ul className="m-0 flex list-none flex-col p-0">
            {history.items.map((item) =>
              isVersion(item) ? (
                <VersionLine key={`v${item.id}`} version={item} single={single} chosen={picked.includes(item.id)} onChoose={(on) => choose(item.id, on)} />
              ) : (
                <li key={`e${item.id}`} className="flex flex-col gap-0.5 border-t border-ink-800 py-2 pl-[1.875rem] first:border-t-0" data-testid="history-event" data-kind={item.kind}>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-mist-500">
                    {formatMoment(item.created_at, i18n.language)}
                    {item.new && <span className="rounded-full bg-accent-wash px-1.5 py-px text-[10px] font-semibold text-accent-400">{t('changes.new')}</span>}
                  </span>
                  <span className={'break-words text-[13px] ' + (item.kind === 'dead' || item.kind === 'area_missing' ? 'text-warn-500' : 'text-mist-300')}>
                    {eventText(item.kind, item.sentence, t, i18n.language, item.created_at)}
                  </span>
                </li>
              ),
            )}
          </ul>
          {history.next && (
            <button type="button" className="nn-btn nn-btn-quiet mt-1 self-start" disabled={more} onClick={() => void older()} data-testid="history-more">
              {t('changes.history.more')}
            </button>
          )}
          <p className="m-0 mt-1 text-xs text-mist-500" data-testid="history-keep">
            {t('changes.history.keep', { what: t(`archive.keep.${keep}`) })}
            {history.keep === null ? ` ${t('changes.history.keepFromList')}` : ''}
          </p>
        </section>
        <section className="nn-card flex min-w-0 flex-1 flex-col gap-3 p-3.5" data-testid="history-compare">
          {single ? (
            <p className="m-0 text-sm text-mist-500" data-testid="history-single">
              {t('changes.history.single')}
            </p>
          ) : !pair ? (
            <p className="m-0 text-sm text-mist-500" data-testid="history-pick-two">
              {t('changes.history.pickTwo')}
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-end gap-3">
                {!file && (
                  <Segment<Mode>
                    label={t('changes.compare.mode')}
                    hideLabel
                    value={shownMode}
                    onChange={setMode}
                    options={[
                      { value: 'text', label: t('changes.compare.text'), testId: 'compare-text' },
                      { value: 'image', label: t('changes.compare.image'), testId: 'compare-image' },
                    ]}
                  />
                )}
                {areas.length > 0 && (
                  <Segment<Scope>
                    label={t('changes.compare.scope')}
                    hideLabel
                    value={useScope}
                    onChange={setScope}
                    options={[
                      { value: 'area', label: t('changes.compare.area'), testId: 'compare-area' },
                      { value: 'page', label: t('changes.compare.page'), testId: 'compare-page' },
                    ]}
                  />
                )}
                {areas.length > 1 && useScope === 'area' && (
                  <div className="min-w-[10rem]">
                    <SelectField
                      label={t('changes.compare.whichArea')}
                      value={area}
                      onChange={(change) => setArea(change.target.value)}
                      options={areas.map((each) => ({ value: each.selector, label: each.name || each.selector }))}
                      data-testid="compare-which-area"
                    />
                  </div>
                )}
              </div>
              {comparison && (
                <p className="m-0 break-words text-xs text-mist-500" data-testid="compare-head">
                  {t('changes.compare.between', { before: formatMoment(comparison.before.created_at, i18n.language), after: formatMoment(comparison.after.created_at, i18n.language) })}
                  {after && after.events.length > 0 && (
                    <span className="text-mist-300"> · {after.events.map((each) => eventText(each.kind, each.sentence, t, i18n.language, each.created_at)).join(' · ')}</span>
                  )}
                </p>
              )}
              {compareProblem && (
                <p role="alert" className="m-0 text-[13px] text-warn-500" data-testid="compare-problem">
                  {compareProblem}
                </p>
              )}
              {comparison && shownMode === 'text' && <TextCompare comparison={comparison} />}
              {comparison && shownMode === 'image' && (
                <ImageCompare entryId={entry.id} comparison={comparison} area={areas.find((each) => each.selector === area) ?? null} />
              )}
            </>
          )}
        </section>
      </div>
    </div>
  )
}
