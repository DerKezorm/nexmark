/**
 * My account › Appearance › "Klick auf einen Eintrag" (MARK-34 AC-1, AC-13): four choices, the original page first and
 * chosen from the start, and a sentence on what happens where a target is missing (AC-7). The choice holds at once
 * and for the account on every device; a refusal puts it back and says why.
 */
import { MousePointerClick } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { problemText } from '../lib/errors'
import { Card, Notice } from '../vendor/nexui'
import { chooseClick, useClickChoice } from './store'
import { CLICK_CHOICES } from './target'

export function ClickCard() {
  const { t } = useTranslation()
  const choice = useClickChoice()
  const [problem, setProblem] = useState<string | null>(null)
  return (
    <Card id="click-target" icon={MousePointerClick} title={t('click.card.title')} testId="click-card">
      <div className="flex flex-col gap-3">
        <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={t('click.card.title')}>
          {CLICK_CHOICES.map((each) => (
            <label
              key={each}
              className={
                'flex cursor-pointer items-start gap-2.5 rounded-[10px] border px-3 py-2.5 ' +
                (choice === each ? 'border-accent-500 bg-accent-wash' : 'border-ink-700')
              }
            >
              <input
                type="radio"
                name="click-target"
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent-500)]"
                checked={choice === each}
                onChange={() => {
                  setProblem(null)
                  chooseClick(each).catch((failure: unknown) => setProblem(problemText(failure)))
                }}
                data-testid={`click-choice-${each}`}
              />
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-medium text-mist-100">{t(`click.choice.${each}`)}</span>
                <span className="text-[13px] leading-[1.45] text-mist-500">{t(`click.choiceHint.${each}`)}</span>
              </span>
            </label>
          ))}
        </div>
        <p className="m-0 text-[13px] leading-[1.55] text-mist-500" data-testid="click-fallback">
          {t('click.card.fallback')}
        </p>
        {problem && (
          <Notice tone="danger">
            <span data-testid="click-problem">{problem}</span>
          </Notice>
        )}
      </div>
    </Card>
  )
}
