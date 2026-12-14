/** The words of the import that are no component. */
import i18next from '../i18n'
import { errorText } from '../lib/errors'

/** The sentence for a failed import or upload: the import's own words, else the general ones. */
export function importErrorText(code: string, values: Record<string, unknown> = {}): string {
  const own = `transfer.import.error.${code}`
  return i18next.exists(own) ? i18next.t(own, values) : errorText(code, values)
}
