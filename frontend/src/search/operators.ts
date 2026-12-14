/**
 * The search line with operators (MARK-29), taken apart as the server does it (`backend/app/services/search_ops.py`):
 * words, "word groups", a minus in front of anything, `key:value` in German and English. `operators.test.ts` checks
 * this parser against the answers of the server's (`operators.vectors.json`, written by `tests/test_mark29.py`).
 *
 * The page uses it for the marks under the field (AC-11), the suggestions while typing (AC-7) and the help (AC-8).
 * Places count in UTF-16 units here and in characters on the server: they differ only after characters outside the
 * basic plane, which the vector file leaves out.
 */

export const LINE_MOST = 500
export const OPERATORS_MOST = 20
export const TERMS_MOST = 20

export type OperatorKey = 'tag' | 'list' | 'site' | 'is' | 'has' | 'before' | 'after'

export const KEYS: Record<string, OperatorKey> = {
  tag: 'tag',
  liste: 'list',
  list: 'list',
  site: 'site',
  ist: 'is',
  is: 'is',
  hat: 'has',
  has: 'has',
  vor: 'before',
  before: 'before',
  nach: 'after',
  after: 'after',
}
export const GERMAN_KEYS = ['liste', 'ist', 'hat', 'vor', 'nach']

export const IS_VALUES: Record<string, string> = {
  tot: 'dead',
  dead: 'dead',
  angeheftet: 'pinned',
  pinned: 'pinned',
  ungelesen: 'unread',
  unread: 'unread',
  beobachtet: 'watched',
  watched: 'watched',
  geändert: 'changed',
  geaendert: 'changed',
  geandert: 'changed',
  changed: 'changed',
  datei: 'file',
  file: 'file',
}
export const HAS_VALUES: Record<string, string> = {
  preis: 'price',
  price: 'price',
  notiz: 'note',
  note: 'note',
  markierung: 'highlight',
  highlight: 'highlight',
  tag: 'tag',
}
/** The values offered for `ist:`/`hat:`, in each language (AC-7). */
export const VALUE_WORDS: Record<'is' | 'has', Record<'de' | 'en', string[]>> = {
  is: { de: ['tot', 'angeheftet', 'ungelesen', 'beobachtet', 'geändert', 'datei'], en: ['dead', 'pinned', 'unread', 'watched', 'changed', 'file'] },
  has: { de: ['preis', 'notiz', 'markierung', 'tag'], en: ['price', 'note', 'highlight', 'tag'] },
}

export interface Token {
  kind: 'word' | 'phrase' | 'op'
  value: string
  neg: boolean
  start: number
  end: number
  key: OperatorKey | ''
  word: string
  norm: string
  problem: '' | 'value' | 'date'
}

/** Python's `str.isspace` for the characters a search line may hold. */
export function isSpace(char: string): boolean {
  const code = char.charCodeAt(0)
  if (code === 0xfeff) return false
  return (code >= 0x1c && code <= 0x1f) || code === 0x85 || /\s/.test(char)
}

function readQuoted(line: string, at: number): [string, number] {
  const close = line.indexOf('"', at + 1)
  if (close < 0) return [line.slice(at + 1), line.length]
  return [line.slice(at + 1, close), close + 1]
}

function validDay(year: number, month: number, day: number): string {
  if (year < 1 || month < 1 || month > 12 || day < 1) return ''
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate()
  if (day > days) return ''
  return `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`
}

/** The first day of `2026-12-13`, `13.12.2026`, `2026-12` or `2026` as `YYYY-MM-DD`; '' for anything else (AC-5). */
export function firstDay(raw: string): string {
  const value = raw.trim()
  let found = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(value)
  if (found) return validDay(Number(found[1]), Number(found[2]), Number(found[3]))
  found = /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/.exec(value)
  if (found) return validDay(Number(found[3]), Number(found[2]), Number(found[1]))
  found = /^(\d{4})-(\d{1,2})$/.exec(value)
  if (found) return validDay(Number(found[1]), Number(found[2]), 1)
  found = /^(\d{4})$/.exec(value)
  if (found) return validDay(Number(found[1]), 1, 1)
  return ''
}

function judge(token: Token) {
  const value = token.value.trim()
  if (token.key === 'tag' || token.key === 'list' || token.key === 'site') {
    token.problem = value ? '' : 'value'
  } else if (token.key === 'is' || token.key === 'has') {
    const table = token.key === 'is' ? IS_VALUES : HAS_VALUES
    token.norm = Object.prototype.hasOwnProperty.call(table, value.toLowerCase()) ? table[value.toLowerCase()] : ''
    token.problem = token.norm ? '' : 'value'
  } else {
    token.norm = firstDay(value)
    token.problem = token.norm ? '' : 'date'
  }
}

/** The tokens of the line, in order (AC-1 to AC-6, EC-1, EC-2, EC-5, EC-8). */
export function parse(raw: string): Token[] {
  const line = (raw ?? '').slice(0, LINE_MOST)
  const tokens: Token[] = []
  let operators = 0
  let terms = 0
  let at = 0
  while (at < line.length) {
    if (isSpace(line[at])) {
      at += 1
      continue
    }
    const start = at
    const neg = line[at] === '-' && at + 1 < line.length && !isSpace(line[at + 1])
    if (neg) at += 1
    let token: Token | null = null
    if (line[at] === '"') {
      const [value, end] = readQuoted(line, at)
      at = end
      if (value.trim()) token = { kind: 'phrase', value, neg, start, end: at, key: '', word: '', norm: '', problem: '' }
    } else {
      let end = at
      while (end < line.length && !isSpace(line[end])) end += 1
      const word = line.slice(at, end)
      const colon = word.indexOf(':')
      const front = colon > 0 ? word.slice(0, colon).toLowerCase() : ''
      if (Object.prototype.hasOwnProperty.call(KEYS, front)) {
        const valueAt = at + colon + 1
        let value: string
        if (valueAt < line.length && line[valueAt] === '"') {
          ;[value, end] = readQuoted(line, valueAt)
        } else {
          value = line.slice(valueAt, end)
        }
        token = { kind: 'op', value, neg, start, end, key: KEYS[front], word: front, norm: '', problem: '' }
        judge(token)
      } else if (word !== '-') {
        token = { kind: 'word', value: word, neg, start, end, key: '', word: '', norm: '', problem: '' }
      }
      at = end
    }
    if (!token) continue
    if (token.kind === 'op') {
      operators += 1
      if (operators > OPERATORS_MOST) continue
    } else {
      terms += 1
      if (terms > TERMS_MOST) continue
    }
    tokens.push(token)
  }
  return tokens
}

/** The line without one token, blanks tidied (the × of a mark, AC-11). */
export function without(line: string, token: Token): string {
  return (line.slice(0, token.start) + ' ' + line.slice(token.end)).replace(/\s+/g, ' ').trim()
}

/** The operator whose value the caret is in, for the suggestions (AC-7): its key, the key word, what is typed so far,
 * and the part of the line the chosen value replaces. */
export interface Typing {
  key: 'tag' | 'list' | 'site' | 'is' | 'has'
  word: string
  typed: string
  from: number
  to: number
}

const SUGGESTED = new Set(['tag', 'list', 'site', 'is', 'has'])

export function typingAt(line: string, caret: number): Typing | null {
  for (const token of parse(line)) {
    if (token.kind !== 'op' || !SUGGESTED.has(token.key)) continue
    const from = token.start + (token.neg ? 1 : 0) + token.word.length + 1
    if (caret < from || caret > token.end) continue
    const quoted = line[from] === '"'
    const typed = line.slice(quoted ? from + 1 : from, caret).replace(/"$/, '')
    return { key: token.key as Typing['key'], word: token.word, typed, from, to: token.end }
  }
  return null
}

/** The line with a value put in for the operator being typed, quoted when it holds a blank, and the caret after it. */
export function putValue(line: string, typing: Typing, value: string): { line: string; caret: number } {
  const written = /\s/.test(value) ? `"${value}"` : value
  const before = line.slice(0, typing.from) + written
  const after = line.slice(typing.to).replace(/^\s*/, ' ')
  return { line: before + after, caret: before.length + 1 }
}

/** The first word or word group searched for (not negated): the places of a hit are shown for it. */
export function firstText(line: string): string {
  return parse(line).find((token) => token.kind !== 'op' && !token.neg)?.value ?? ''
}
