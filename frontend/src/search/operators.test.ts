/** MARK-29: the page's parser answers like the server's (vectors from `backend/tests/test_mark29.py`). */
import { describe, expect, it } from 'vitest'

import { parse, putValue, typingAt, without } from './operators'
import vectors from './operators.vectors.json'

describe('MARK-29 the parser of the page', () => {
  it('MARK-29 AC-1 to AC-6, EC-1, EC-2, EC-5, EC-8: every line of the server comes apart the same', () => {
    expect(vectors.length).toBeGreaterThan(20)
    for (const one of vectors) {
      expect(parse(one.line), one.line).toEqual(one.tokens)
    }
  })

  it('MARK-29 AC-11: the × of a mark takes the operator out of the line', () => {
    const line = 'ferien -ist:tot  liste:"Reise 2027" see'
    const [, dead, list] = parse(line)
    expect(without(line, dead)).toBe('ferien liste:"Reise 2027" see')
    expect(without(line, list)).toBe('ferien -ist:tot see')
  })

  it('MARK-29 AC-7: the value being typed and putting a suggestion in', () => {
    const line = 'ferien tag:rei see'
    const typing = typingAt(line, 14)
    expect(typing).toEqual({ key: 'tag', word: 'tag', typed: 'rei', from: 11, to: 14 })
    expect(putValue(line, typing!, 'reise')).toEqual({ line: 'ferien tag:reise see', caret: 17 })
    const quoted = typingAt('-liste:"Rei', 11)!
    expect(quoted.typed).toBe('Rei')
    expect(putValue('-liste:"Rei', quoted, 'Reise 2027').line).toBe('-liste:"Reise 2027" ')
    expect(typingAt('ferien tag:rei', 3)).toBeNull()
    expect(typingAt('vor:2026', 8)).toBeNull()
    expect(typingAt('ist:', 4)).toEqual({ key: 'is', word: 'ist', typed: '', from: 4, to: 4 })
  })
})
