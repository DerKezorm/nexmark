/**
 * The links in what was shared (MARK-14 EC-2, EC-4, EC-5): Android hands the share target a title, a text and maybe a
 * url; the link may stand anywhere in the text ("Schau mal: https://…"). The first one found is the one chosen.
 */

/** More are not offered: a text with dozens of links is not what one shares to save one page. */
export const LINKS_MOST = 10

const LINK = /https?:\/\/[^\s<>"'`«»„“”]+/gi
const TRAILING = /[.,;:!?'"’)\]}>]+$/

function tidy(found: string): string {
  let link = found.replace(TRAILING, '')
  // A closing bracket that belongs to the address stays ("…/Seite_(Begriff)").
  const opened = (found.match(/\(/g) ?? []).length
  if (opened > 0 && found.endsWith(')') && !link.endsWith(')') && (link.match(/\)/g) ?? []).length < opened) link += ')'
  return link
}

function valid(link: string): boolean {
  try {
    const parsed = new URL(link)
    return (parsed.protocol === 'http:' || parsed.protocol === 'https:') && parsed.hostname.length > 0
  } catch {
    return false
  }
}

/** Every link in the parts in their order (the url first, then the text, then the title), each once. */
export function findLinks(...parts: (string | null | undefined)[]): string[] {
  const out: string[] = []
  for (const part of parts) {
    for (const match of (part ?? '').matchAll(LINK)) {
      const link = tidy(match[0])
      if (valid(link) && !out.includes(link)) out.push(link)
      if (out.length >= LINKS_MOST) return out
    }
  }
  return out
}

/** The words of a shared text without its links, as a title when the sharing app sent none. */
export function wordsWithout(text: string | null | undefined, links: string[]): string {
  // The links as they stood (with the punctuation after them) go first, then any other the sharing app sent.
  let rest = (text ?? '').replace(LINK, ' ')
  for (const link of links) rest = rest.split(link).join(' ')
  return rest
    .replace(/\s+/g, ' ')
    .replace(/^[\s:–—-]+|[\s:–—-]+$/g, '')
    .trim()
}
