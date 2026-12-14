/**
 * The page as the account sees it, for a version from the browser (MARK-32). ``pageSnapshot`` runs in the page itself
 * (``scripting.executeScript`` after a click of the account, ``activeTab``), so it uses nothing from outside.
 *
 * What leaves the browser (EC-2): no script, no frame, no object; no value of an input, a box, a choice or a text area
 * (also hidden and password fields); no handler; addresses made whole so the copy names where a link led. Style sheets
 * the page may read go along as one ``<style>``; what it may not read (another site's) and every picture from the
 * network stay out: nothing is fetched a second time with the account's sign-in (Out of Scope).
 */

export interface Snapshot {
  html: string
  url: string
  title: string
}

export function pageSnapshot(): Snapshot {
  const doc = document
  const copy = doc.documentElement.cloneNode(true) as HTMLElement
  const css: string[] = []
  for (const sheet of Array.from(doc.styleSheets)) {
    let rules: CSSRuleList | null
    try {
      rules = sheet.cssRules
    } catch {
      // Another site's sheet: the page may not read it, the copy goes without.
      rules = null
    }
    if (!rules) continue
    const text = Array.from(rules)
      .map((rule) => rule.cssText)
      .join('\n')
    const media = sheet.media && sheet.media.mediaText ? sheet.media.mediaText : ''
    css.push(media && media !== 'all' ? `@media ${media} {\n${text}\n}` : text)
  }
  const gone = 'script, noscript, iframe, frame, frameset, object, embed, applet, template, portal, style, link, base, meta[http-equiv]'
  for (const node of Array.from(copy.querySelectorAll(gone))) node.remove()
  for (const field of Array.from(copy.querySelectorAll('input, textarea, select, option, button'))) {
    const tag = field.tagName.toLowerCase()
    if (tag !== 'option') field.removeAttribute('value')
    field.removeAttribute('checked')
    field.removeAttribute('selected')
    if (tag === 'textarea') field.textContent = ''
  }
  const base = doc.baseURI
  for (const element of Array.from(copy.querySelectorAll('*'))) {
    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase()
      if (name.startsWith('on') || name === 'srcdoc' || name === 'srcset' || name === 'nonce' || name === 'integrity' || name === 'ping') {
        element.removeAttribute(attribute.name)
      } else if (name === 'href' || name === 'src' || name === 'action' || name === 'poster' || name === 'formaction') {
        const value = attribute.value.trim()
        let whole: string
        try {
          whole = new URL(value, base).href
        } catch {
          whole = ''
        }
        if (!whole || /^(javascript|vbscript):/i.test(whole)) element.removeAttribute(attribute.name)
        else element.setAttribute(attribute.name, whole)
      }
    }
  }
  let head = copy.querySelector('head')
  if (!head) {
    head = doc.createElement('head')
    copy.insertBefore(head, copy.firstChild)
  }
  if (css.length) {
    const style = doc.createElement('style')
    style.textContent = css.join('\n')
    head.appendChild(style)
  }
  return { html: '<!DOCTYPE html>\n' + copy.outerHTML, url: location.href, title: doc.title }
}
