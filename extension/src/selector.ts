/**
 * The CSS selector of a chosen block, made exactly as nexmark's page browser makes it for the blocks of a screenshot
 * (`backend/app/services/browser.py`, ``BOXES``): a plain, unique id ends the way up, else ``tag:nth-of-type(n)`` up to
 * ``body``. So the server finds the same block again when it checks (MARK-5).
 */

export function selectorOf(start: Element): string {
  const parts: string[] = []
  let element: Element | null = start
  const root = start.ownerDocument
  while (element && element.nodeType === 1 && element !== root.body && element !== root.documentElement) {
    const id = element.id
    const plain = !!id && /^[A-Za-z][\w-]{0,63}$/.test(id) && !/\d{4,}/.test(id)
    if (plain && root.querySelectorAll('#' + CSS.escape(id)).length === 1) {
      parts.unshift('#' + id)
      return parts.join(' > ')
    }
    let n = 1
    for (let sibling = element.previousElementSibling; sibling; sibling = sibling.previousElementSibling) if (sibling.tagName === element.tagName) n++
    parts.unshift(element.tagName.toLowerCase() + ':nth-of-type(' + n + ')')
    element = element.parentElement
  }
  parts.unshift('body')
  return parts.join(' > ')
}

const CURRENCY = /€|\$|£|\bEUR\b|\bUSD\b|\bGBP\b|\bCHF\b|\bFr\./i
/** A piece of a price: only digits and the marks between them ("749,", "1.299", "-"). */
const PIECE = /^[\d\s.,'’–-]*\d[\d\s.,'’–-]*$/

/** A click on a piece of a price written in pieces ("749," without "-" and "€"): the nearest block around it, at most
 * three up, that holds the whole price with its currency (MARK-5 EC-12). Otherwise the block clicked. */
export function priceBlockOf(start: Element): Element {
  if (!PIECE.test(textOf(start))) return start
  let element = start.parentElement
  for (let up = 0; up < 3 && element && element !== start.ownerDocument.body; up++, element = element.parentElement) {
    const text = textOf(element)
    if (text.length > 120) break
    if (CURRENCY.test(text)) return element
  }
  return start
}

/** The texts shown struck through inside a block (``del``, ``s``, ``strike``, ``line-through``): the server passes
 * their prices over, a recommended price is no price (MARK-5 EC-13). */
export function struckIn(block: Element): string[] {
  const out: string[] = []
  const view = block.ownerDocument.defaultView
  for (const each of [block, ...block.querySelectorAll('*')]) {
    if (out.length >= 20) break
    const tag = each.tagName
    const line = tag === 'DEL' || tag === 'S' || tag === 'STRIKE' || (view?.getComputedStyle(each).textDecorationLine ?? '').includes('line-through')
    if (!line) continue
    const text = textOf(each)
    if (text && text.length <= 100) out.push(text)
  }
  return out
}

/** The text of a block as the server reads it (``innerText``, trimmed). */
export function textOf(element: Element): string {
  const html = element as HTMLElement
  return ((html.innerText ?? html.textContent ?? '') as string).replace(/\s+/g, ' ').trim()
}
