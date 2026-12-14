/**
 * The extension's words, in the browser's language where nexmark has it, else English (MARK-13 EC-19). They come from
 * nexmark's own texts (`frontend/src/i18n/{de,en}.json`, section ``extension``); the build writes them as the
 * browser's ``_locales`` with the dots of a key as ``_``. Placeholders are written ``{{name}}`` as in nexmark.
 */
import { api } from './browser'

let texts: Record<string, string> | undefined

/** For the tests: the words of one language, flat (``popup.title``), instead of the browser's. */
export function useTexts(given: Record<string, string> | undefined): void {
  texts = given
}

export function messageName(key: string): string {
  return key.replace(/\./g, '_')
}

export function t(key: string, values?: Record<string, string | number>): string {
  let text = texts ? (texts[key] ?? '') : api().i18n.getMessage(messageName(key))
  if (!text) text = key
  if (values) for (const [name, value] of Object.entries(values)) text = text.split(`{{${name}}}`).join(String(value))
  return text
}

export function language(): string {
  if (texts) return texts.__language ?? 'en'
  try {
    return api().i18n.getUILanguage() || 'en'
  } catch {
    return 'en'
  }
}

/** "12.12.2026" or "12/12/2026", in the browser's way. */
export function dateText(iso: string | null | undefined): string {
  if (!iso) return ''
  const when = new Date(iso)
  if (Number.isNaN(when.getTime())) return ''
  return when.toLocaleDateString(language(), { day: 'numeric', month: 'numeric', year: 'numeric' })
}
