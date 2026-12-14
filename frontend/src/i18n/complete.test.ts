/** The two shipped languages have the same keys, the same placeholders, and no dashes as pauses. */

import { NEXUI_TEXTS } from '../vendor/nexui'
import deOwn from './de.json'
import enOwn from './en.json'

// nexmark's own texts, as the app ships them.
const de = deOwn
const en = enOwn

function flat(tree: Record<string, unknown>, prefix = ''): Map<string, string> {
  const out = new Map<string, string>()
  for (const [key, value] of Object.entries(tree)) {
    if (value && typeof value === 'object') for (const [k, v] of flat(value as Record<string, unknown>, `${prefix}${key}.`)) out.set(k, v)
    else out.set(prefix + key, String(value))
  }
  return out
}

const german = flat(de)
const english = flat(en)

describe('shipped languages', () => {
  it('have exactly the same keys', () => {
    expect([...german.keys()].filter((key) => !english.has(key))).toEqual([])
    expect([...english.keys()].filter((key) => !german.has(key))).toEqual([])
  })

  it('use the same placeholders for each key', () => {
    const holes = (text: string) => [...text.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort()
    const different = [...german].filter(([key, text]) => JSON.stringify(holes(text)) !== JSON.stringify(holes(english.get(key) ?? '')))
    expect(different.map(([key]) => key)).toEqual([])
  })

  it('never pause with a dash', () => {
    const dashed = [...german, ...english].filter(([, text]) => /[–—]/.test(text))
    expect(dashed.map(([key]) => key)).toEqual([])
  })

  it('say trash in English, never bin', () => {
    expect([...english].filter(([, text]) => /\bbins?\b/i.test(text)).map(([key, text]) => `${key}: ${text}`)).toEqual([])
    // nexmark has no trash of its own in section 1; the rule waits for the first sentence that needs it.
  })

  it('count with figures throughout the backup line, never a figure next to a word', () => {
    for (const key of ['server.countAccounts_one']) {
      expect(german.get(key), key).toContain('{{count}}')
      expect(english.get(key), key).toContain('{{count}}')
    }
  })

  it('call the program version Version in German', () => {
    // The page "Über nexmark" speaks with the ui kit's words (AboutPage); nexmark's own say the same.
    expect(NEXUI_TEXTS.de.aboutVersion).toBe('Version')
    expect(NEXUI_TEXTS.de.updatesCurrent).toBe('Das ist die neueste Version.')
    expect(german.get('about.version')).toBe('Version')
    // "Fassung" is nexmark's word for a version of a page (MARK-4: "Fassungen mit Text und Bildschirmfoto"), never for
    // the program's: the program's version is "Version", and no text calls nexmark's own a "Fassung".
    expect([...german].filter(([, text]) => /Fassungen? (von|der) nexmark|nexmark-Fassung/.test(text))).toEqual([])
  })

  it('never speak of boards, spaces or another app', () => {
    // nexmark has no areas of its own; nextasks' areas ("Bereiche und Listen" in its card) are nextasks' word. A
    // "Bereich" of a watcher is a part of a page (MARK-5 AC-8: "Name des Bereichs"), never a space of an app; the
    // changes (MARK-7), the notices (MARK-8) and the extension's area picker (MARK-13 AC-6) and the phone's
    // hint that the area is chosen later (MARK-14 AC-4) speak of the same part.
    const pageArea = ['nextasks.', 'watchers.', 'changes.', 'notify.', 'extension.', 'addon.', 'quicksave.watch.']
    const foreign = [...german, ...english].filter(([key, text]) => /\bboards?\b|Whiteboard|nexcanvas/i.test(text) || (/\bBereich/i.test(text) && !pageArea.some((start) => key.startsWith(start))))
    expect(foreign.map(([key, text]) => `${key}: ${text}`)).toEqual([])
  })
})
