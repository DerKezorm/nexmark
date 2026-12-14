/**
 * Which pages the extension may save or pick an area on (MARK-13 EC-3): web pages only. The browser's own pages (new
 * tab, settings, extension pages) and the stores, where browsers forbid extensions, are not.
 */

const STORES = [
  /^https:\/\/chromewebstore\.google\.com\//,
  /^https:\/\/chrome\.google\.com\/webstore/,
  /^https:\/\/addons\.mozilla\.org\//,
  /^https:\/\/microsoftedge\.microsoft\.com\/addons/,
]

export function savable(url: string | undefined): boolean {
  if (!url) return false
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return false
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false
  if (!parsed.hostname) return false
  return !STORES.some((store) => store.test(url))
}
