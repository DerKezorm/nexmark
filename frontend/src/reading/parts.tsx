/**
 * The reading view's pieces on other pages (MARK-26): "Lesen" at every version in the box "Fassungen" (AC-1) and the
 * box "Markierungen (n)" under the note of an entry (AC-6, AC-7, EC-8).
 */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import type { Version } from '../archive/api'
import type { EntryDetail } from '../entries/api'
import { useEntriesBeat } from '../entries/bus'
import { formatMoment } from '../vendor/nexui'
import { readerPath, readingApi, type Highlight } from './api'
import { MARK_BACKGROUND, MARK_DOT } from './colors'

/** "Lesen" beside a version (AC-1). */
export function ReadLink({ entry, version }: { entry: EntryDetail; version: Version }) {
  const { t, i18n } = useTranslation()
  return (
    <Link
      to={readerPath(entry.id, version.id)}
      className="text-[13px] text-accent-400 hover:underline"
      aria-label={t('reader.actionFor', { when: formatMoment(version.created_at, i18n.language) })}
      data-testid="archive-read"
    >
      {t('reader.action')}
    </Link>
  )
}

/** "Markierungen (n)": every highlight of the entry, newest version first; a click opens it in the reading view. */
export function HighlightsBox({ entry }: { entry: EntryDetail }) {
  const { t, i18n } = useTranslation()
  const beat = useEntriesBeat()
  const [marks, setMarks] = useState<Highlight[] | null>(null)

  useEffect(() => {
    let live = true
    readingApi
      .ofEntry(entry.id)
      .then((answer) => {
        if (live) setMarks(answer.highlights)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [entry.id, entry.updated_at, beat])

  if (!marks || marks.length === 0) return null
  return (
    <section className="nn-card flex flex-col gap-2 p-3.5" data-testid="highlights-box">
      <h2 className="m-0 text-sm font-semibold text-mist-100">{t('reader.box', { count: marks.length })}</h2>
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        {marks.map((mark) => (
          <li key={mark.id}>
            <Link
              to={readerPath(entry.id, mark.version_id, mark.id)}
              className="flex flex-col gap-1 rounded-lg border-l-[3px] py-1.5 pl-2.5 pr-1 hover:bg-ink-800"
              style={{ borderColor: MARK_DOT[mark.color] }}
              data-testid="highlights-item"
            >
              <span className="line-clamp-3 break-words text-[13px] text-mist-100">
                <span className="rounded-[2px] px-[1px]" style={{ background: MARK_BACKGROUND[mark.color] }}>
                  {mark.quote}
                </span>
              </span>
              {mark.note && <span className="line-clamp-3 whitespace-pre-wrap break-words text-[13px] text-mist-300" data-testid="highlights-note">{mark.note}</span>}
              <span className="text-xs text-mist-500" data-testid="highlights-by">
                {t('reader.by', {
                  name: mark.by ? mark.by.name : t('reader.former'),
                  when: formatMoment(mark.version_at ?? mark.created_at, i18n.language),
                })}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}
