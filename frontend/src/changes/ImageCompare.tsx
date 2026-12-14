/**
 * The picture comparison of two versions (drawing A-Bild, MARK-7 AC-5, AC-9, EC-4, EC-13, EC-17): the screenshots
 * "Nebeneinander" (on a phone one under the other) or "Übereinander mit Schieber"; the slider moves with the mouse or
 * the arrow keys (a range input); "Beobachteten Bereich zeigen" frames the chosen area in both pictures.
 */
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { SHOT_MOST } from '../archive/api'
import { Check } from '../components/Check'
import { boxStyle } from '../watchers/boxes'
import { watchersApi } from '../watchers/api'
import type { Box } from '../watchers/api'
import { formatMoment, Segment } from '../vendor/nexui'
import type { Area, Brief, Comparison } from './api'

type Layout = 'side' | 'over'

const shot = (entryId: number, brief: Brief) => `/api/entries/${entryId}/versions/${brief.id}/shot`

/** The block of the area in a version's screenshot, and the size the boxes are measured in. */
function useFrame(entryId: number, brief: Brief, area: Area | null, wanted: boolean): { box: Box; size: [number, number] } | null {
  const [found, setFound] = useState<{ box: Box; size: [number, number] } | null>(null)
  useEffect(() => {
    if (!wanted || !area || !brief.shot) {
      setFound(null)
      return
    }
    let live = true
    watchersApi
      .boxes(entryId, brief.id)
      .then((answer) => {
        if (!live) return
        const box = answer.boxes.find((each) => each[4] === area.selector)
        const size: [number, number] = answer.size?.[0] ? answer.size : [brief.shot_width || 1280, brief.shot_height || 900]
        setFound(box ? { box, size } : null)
      })
      .catch(() => {
        if (live) setFound(null)
      })
    return () => {
      live = false
    }
  }, [entryId, brief.id, brief.shot, brief.shot_width, brief.shot_height, area, wanted])
  return found
}

function Frame({ frame, name }: { frame: { box: Box; size: [number, number] } | null; name: string }) {
  if (!frame) return null
  return (
    <span className="pointer-events-none absolute border-2 border-dashed border-accent-500" style={boxStyle(frame.box, frame.size)} data-testid="compare-frame">
      <span className="absolute -top-5 left-0 whitespace-nowrap rounded-[4px] bg-accent-500 px-1 text-[11px] text-white">{name}</span>
    </span>
  )
}

function Picture({ entryId, brief, label, frame, name }: { entryId: number; brief: Brief; label: string; frame: { box: Box; size: [number, number] } | null; name: string }) {
  const { t, i18n } = useTranslation()
  return (
    <figure className="m-0 flex min-w-0 flex-1 flex-col gap-1" data-testid="compare-picture">
      <figcaption className="text-xs text-mist-500">
        {label}
        {brief.reason === 'browser' && <span data-testid="compare-from-browser">{` · ${t('archive.fromBrowser.mark')} · ${t('archive.fromBrowser.visible')}`}</span>}
      </figcaption>
      {brief.shot ? (
        <div className="relative overflow-hidden rounded-[8px] border border-ink-700">
          <img src={shot(entryId, brief)} alt={label} className="block h-auto w-full" />
          <Frame frame={frame} name={name} />
        </div>
      ) : (
        <p className="m-0 text-[13px] text-mist-500" data-testid="compare-no-shot">
          {t('changes.compare.noShot')}
        </p>
      )}
      {brief.shot_cut && (
        <p className="m-0 text-xs text-warn-500" data-testid="compare-cut">
          {t('archive.shotCut', { most: SHOT_MOST.toLocaleString(i18n.language) })}
        </p>
      )}
    </figure>
  )
}

export function ImageCompare({ entryId, comparison, area }: { entryId: number; comparison: Comparison; area: Area | null }) {
  const { t, i18n } = useTranslation()
  const [layout, setLayout] = useState<Layout>('side')
  const [framed, setFramed] = useState(false)
  const [at, setAt] = useState(50)
  const { before, after } = comparison
  const beforeFrame = useFrame(entryId, before, area, framed)
  const afterFrame = useFrame(entryId, after, area, framed)
  const name = area?.name ? t('changes.compare.areaName', { area: area.name }) : ''
  const beforeLabel = t('changes.compare.before', { when: formatMoment(before.created_at, i18n.language) })
  const afterLabel = t('changes.compare.after', { when: formatMoment(after.created_at, i18n.language) })
  return (
    <div className="flex flex-col gap-3" data-testid="compare-images">
      <div className="flex flex-wrap items-center gap-3">
        <Segment<Layout>
          label={t('changes.compare.layout')}
          hideLabel
          value={layout}
          onChange={setLayout}
          options={[
            { value: 'side', label: t('changes.compare.side'), testId: 'compare-side' },
            { value: 'over', label: t('changes.compare.over'), testId: 'compare-over' },
          ]}
        />
        {area && (
          <label className="inline-flex items-center gap-2 text-sm text-mist-300">
            <Check checked={framed} onChange={setFramed} data-testid="compare-show-area" />
            {t('changes.compare.showArea')}
          </label>
        )}
      </div>
      {layout === 'side' ? (
        <div className="flex flex-col gap-3 sm:flex-row">
          <Picture entryId={entryId} brief={before} label={beforeLabel} frame={beforeFrame} name={name} />
          <Picture entryId={entryId} brief={after} label={afterLabel} frame={afterFrame} name={name} />
        </div>
      ) : before.shot && after.shot ? (
        <div className="flex flex-col gap-2">
          <div className="flex justify-between text-xs text-mist-500">
            <span>{beforeLabel}</span>
            <span>{afterLabel}</span>
          </div>
          <div className="relative overflow-hidden rounded-[8px] border border-ink-700" data-testid="compare-overlay">
            <img src={shot(entryId, after)} alt={afterLabel} className="block h-auto w-full" />
            <Frame frame={afterFrame} name={name} />
            <div className="absolute inset-0" style={{ clipPath: `inset(0 ${100 - at}% 0 0)` }} data-testid="compare-before-layer">
              <img src={shot(entryId, before)} alt={beforeLabel} className="block h-auto w-full" />
              <Frame frame={beforeFrame} name={name} />
            </div>
            <span className="pointer-events-none absolute inset-y-0 w-0.5 bg-accent-500" style={{ left: `${at}%` }} aria-hidden />
          </div>
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={at}
            onChange={(event) => setAt(Number(event.target.value))}
            aria-label={t('changes.compare.slider')}
            className="w-full accent-[var(--color-accent-500)]"
            data-testid="compare-slider"
          />
          {(before.shot_cut || after.shot_cut) && (
            <p className="m-0 text-xs text-warn-500" data-testid="compare-cut">
              {t('archive.shotCut', { most: SHOT_MOST.toLocaleString(i18n.language) })}
            </p>
          )}
          {(before.reason === 'browser' || after.reason === 'browser') && (
            <p className="m-0 text-xs text-mist-500" data-testid="compare-from-browser">
              {[before, after]
                .filter((each) => each.reason === 'browser')
                .map((each) => (each === before ? beforeLabel : afterLabel))
                .join(', ')}
              {`: ${t('archive.fromBrowser.mark')} · ${t('archive.fromBrowser.visible')}`}
            </p>
          )}
        </div>
      ) : (
        <p className="m-0 text-[13px] text-mist-500" data-testid="compare-no-shot">
          {t('changes.compare.noShot')}
        </p>
      )}
      <p className="m-0 text-xs text-mist-500">{t('changes.compare.sliderHint')}</p>
    </div>
  )
}
