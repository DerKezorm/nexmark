/**
 * The search field with operators (MARK-29): the field of the search page and of "In der Liste suchen".
 *
 * - Typing a value after `tag:`, `liste:`, `site:`, `ist:` or `hat:` (or the English words) opens up to eight
 *   suggestions under the field: the account's tags, its lists with their path, the websites of its entries, the
 *   values of `ist:`/`hat:` in the language of the key word (AC-7). Arrows move, Enter or Tab take one, Escape closes.
 * - "?" at the field opens "So suchst du": every operator with an example; a click puts the example into the field
 *   (AC-8).
 * - Under the field the operators found stand as marks, a wrong value in red with the reason; × takes one out of the
 *   line (AC-11, EC-2).
 *
 * The line is taken apart by `operators.ts`, as the server does it.
 */
import { CircleHelp, X } from 'lucide-react'
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { useTranslation } from 'react-i18next'

import { entriesApi } from '../entries/api'
import { listPathName } from '../lists/looks'
import { useLists } from '../lists/store'
import { SearchField } from '../vendor/nexui'
import { searchApi } from './api'
import { GERMAN_KEYS, HAS_VALUES, IS_VALUES, parse, putValue, typingAt, VALUE_WORDS, without, type Token, type Typing } from './operators'

const MOST = 8
const HELP_ROWS = ['phrase', 'not', 'tag', 'list', 'site', 'is', 'has', 'before', 'after'] as const

type Choice = { value: string; label: string }

const GERMAN: Record<string, string> = { ä: 'ae', ö: 'oe', ü: 'ue', ß: 'ss' }
const fold = (text: string) =>
  text
    .toLowerCase()
    .replace(/[äöüß]/g, (char) => GERMAN[char] ?? char)
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')

type Props = {
  value: string
  onValue: (value: string) => void
  label: string
  size?: 'md' | 'sm'
  shortcut?: boolean
  autoFocus?: boolean
  testId: string
}

/** What a mark says for a token (AC-11). */
function useMarkText() {
  const { t } = useTranslation()
  return (token: Token): string => {
    let label: string
    if (token.kind !== 'op') label = token.kind === 'phrase' ? `"${token.value}"` : token.value
    else if (token.key === 'is' && token.norm) label = t(`search.ops.is.${token.norm}`)
    else if (token.key === 'has' && token.norm) label = `${t('search.ops.key.has')}: ${t(`search.ops.has.${token.norm}`)}`
    else label = `${t(`search.ops.key.${token.key}`)}: ${token.value}`
    if (token.neg) label = t('search.ops.not', { label })
    return label
  }
}

export function OperatorField({ value, onValue, label, size = 'md', shortcut = false, autoFocus = false, testId }: Props) {
  const { t, i18n } = useTranslation()
  const { listing } = useLists()
  const field = useRef<HTMLInputElement | null>(null)
  const box = useRef<HTMLDivElement | null>(null)
  const listId = useId()
  const [caret, setCaret] = useState(0)
  const [focused, setFocused] = useState(false)
  const [choices, setChoices] = useState<Choice[]>([])
  const [active, setActive] = useState(0)
  const [closed, setClosed] = useState(false)
  const [help, setHelp] = useState(false)
  const pendingCaret = useRef<number | null>(null)
  const markText = useMarkText()

  const typing: Typing | null = focused && !closed ? typingAt(value, caret) : null
  const typingKey = typing ? `${typing.key}|${typing.word}|${typing.typed}` : ''

  useEffect(() => {
    if (!typing) {
      setChoices([])
      return
    }
    setActive(0)
    const typed = fold(typing.typed)
    if (typing.key === 'is' || typing.key === 'has') {
      const language = GERMAN_KEYS.includes(typing.word) ? 'de' : 'en'
      setChoices(
        VALUE_WORDS[typing.key][language]
          .filter((word) => fold(word).startsWith(typed))
          .map((word) => ({ value: word, label: t(`search.ops.${typing.key}.${(typing.key === 'is' ? IS_VALUES : HAS_VALUES)[word]}`) })),
      )
      return
    }
    if (typing.key === 'list') {
      const rows = [...(listing?.own ?? []), ...(listing?.shared ?? [])]
      const found = rows
        .filter((row) => !row.inbox && fold(row.name).includes(typed))
        .sort((one, other) => Number(!fold(one.name).startsWith(typed)) - Number(!fold(other.name).startsWith(typed)))
      setChoices(found.slice(0, MOST).map((row) => ({ value: row.name, label: listPathName(row, t) })))
      return
    }
    let live = true
    const ask = typing.key === 'tag' ? entriesApi.tags(typing.typed) : searchApi.sites(typing.typed)
    ask
      .then((names) => live && setChoices(names.slice(0, MOST).map((name) => ({ value: name, label: name }))))
      .catch(() => live && setChoices([]))
    return () => {
      live = false
    }
    // The suggestions follow what is typed, not every new object of the same typing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typingKey, listing, t])

  useLayoutEffect(() => {
    if (pendingCaret.current === null || !field.current) return
    field.current.setSelectionRange(pendingCaret.current, pendingCaret.current)
    setCaret(pendingCaret.current)
    pendingCaret.current = null
  }, [value])

  useEffect(() => {
    if (!help) return
    const away = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setHelp(false)
    }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [help])

  const open = typing !== null && choices.length > 0
  const follow = () => setCaret(field.current?.selectionStart ?? value.length)

  const take = (choice: Choice) => {
    if (!typing) return
    const next = putValue(value, typing, choice.value)
    pendingCaret.current = next.caret
    onValue(next.line)
    field.current?.focus()
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (!open) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const step = event.key === 'ArrowDown' ? 1 : -1
      setActive((at) => (at + step + choices.length) % choices.length)
    } else if (event.key === 'Enter' || event.key === 'Tab') {
      event.preventDefault()
      take(choices[Math.min(active, choices.length - 1)])
    } else if (event.key === 'Escape') {
      // Escape closes the suggestions here; the next one empties the field as everywhere.
      event.preventDefault()
      setClosed(true)
    }
  }

  const putExample = (example: string) => {
    const next = value.trim() ? `${value.trimEnd()} ${example}` : example
    pendingCaret.current = next.length
    onValue(next)
    setHelp(false)
    field.current?.focus()
  }

  const tokens = parse(value).filter((token) => token.kind === 'op' || token.neg)
  const optionId = (at: number) => `${listId}-${at}`
  const language = i18n.language?.startsWith('de') ? 'de' : 'en'

  return (
    <div ref={box} className="relative flex min-w-0 flex-col gap-1.5" data-testid={`${testId}-box`}>
      <SearchField
        value={value}
        onValue={(next) => {
          setClosed(false)
          onValue(next)
          follow()
        }}
        label={label}
        size={size}
        shortcut={shortcut}
        maxLength={500}
        autoFocus={autoFocus}
        testId={testId}
        inputRef={field}
        onKeyDown={onKeyDown}
        onKeyUp={follow}
        onClick={follow}
        onSelect={follow}
        onFocus={() => {
          setFocused(true)
          follow()
        }}
        onBlur={() => setFocused(false)}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open ? optionId(active) : undefined}
        end={
          <button
            type="button"
            className="ml-1 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-mist-500 hover:bg-ink-800 hover:text-mist-100"
            onClick={() => setHelp((was) => !was)}
            aria-label={help ? t('search.ops.helpClose') : t('search.ops.helpOpen')}
            aria-expanded={help}
            title={t('search.ops.help')}
            data-testid={`${testId}-help`}
          >
            <CircleHelp className="h-4 w-4" aria-hidden />
          </button>
        }
      />
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={t('search.ops.suggestions')}
          className="nn-card absolute left-0 right-0 top-full z-30 m-0 mt-1 flex list-none flex-col p-1 shadow-lg"
          data-testid={`${testId}-suggestions`}
        >
          {choices.map((choice, at) => (
            <li
              key={`${choice.value}-${at}`}
              id={optionId(at)}
              role="option"
              aria-selected={at === active}
              className={`cursor-pointer truncate rounded-[7px] px-2.5 py-1.5 text-[13px] ${at === active ? 'nn-chosen' : 'text-mist-200 hover:bg-ink-800'}`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => take(choice)}
              data-testid="search-suggestion"
            >
              {choice.label}
            </li>
          ))}
        </ul>
      )}
      {help && (
        <div
          role="dialog"
          aria-label={t('search.ops.help')}
          className="nn-card absolute right-0 top-full z-30 mt-1 flex w-full max-w-[420px] flex-col gap-2 p-3 shadow-lg"
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              event.stopPropagation()
              setHelp(false)
              field.current?.focus()
            }
          }}
          data-testid={`${testId}-helpbox`}
        >
          <p className="m-0 text-sm font-semibold text-mist-100">{t('search.ops.help')}</p>
          <p className="m-0 text-xs text-mist-500">{t('search.ops.helpIntro')}</p>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {HELP_ROWS.map((row) => {
              const other = t(`search.ops.rows.${row}.other`)
              return (
                <li key={row} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-[13px]" data-testid="search-help-row">
                  <button
                    type="button"
                    className="rounded-[5px] bg-ink-800 px-1.5 py-0.5 font-mono text-[12px] text-accent-400 hover:underline"
                    onClick={() => putExample(t(`search.ops.rows.${row}.example`))}
                    data-testid="search-help-example"
                  >
                    {t(`search.ops.rows.${row}.example`)}
                  </button>
                  <span className="min-w-0 flex-1 text-mist-300">{t(`search.ops.rows.${row}.text`)}</span>
                  {other && <span className="text-xs text-mist-600">{t('search.ops.also', { word: other })}</span>}
                </li>
              )
            })}
          </ul>
        </div>
      )}
      {tokens.length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label={t('search.ops.marks')} data-testid={`${testId}-marks`} lang={language}>
          {tokens.map((token) => {
            const text = markText(token)
            const problem = token.problem ? t(`search.ops.problem.${token.problem}`) : ''
            return (
              <li
                key={`${token.start}-${token.end}`}
                className={`inline-flex max-w-full items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs ${problem ? 'border-bad-500 text-bad-500' : 'border-ink-700 text-mist-100'}`}
                data-testid="search-mark"
                data-problem={token.problem || undefined}
              >
                <span className="truncate">{problem ? `${text} – ${problem}` : text}</span>
                <button
                  type="button"
                  className="inline-flex shrink-0 items-center rounded-full hover:text-mist-50"
                  onClick={() => {
                    const next = without(value, token)
                    pendingCaret.current = next.length
                    onValue(next)
                  }}
                  aria-label={t('search.ops.remove', { label: text })}
                  data-testid="search-mark-remove"
                >
                  <X className="h-3 w-3" aria-hidden />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
