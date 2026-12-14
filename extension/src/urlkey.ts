/**
 * The form two addresses are compared in, exactly as nexmark's server makes it (`backend/app/services/urls.py`
 * ``key``): scheme and host in small letters, the default port gone, an empty path as ``/``, the anchor gone and every
 * ``utm_…`` parameter gone; the query parsed and written again like Python's ``parse_qsl``/``urlencode``. Both sides
 * are checked against the same vectors (`extension/test/url-keys.json`).
 */

const DEFAULT_PORTS: Record<string, number> = { http: 80, https: 443 }
const encoder = new TextEncoder()
const decoder = new TextDecoder('utf-8')

/** Python's ``unquote`` (UTF-8, unknown bytes replaced): ``%XX`` becomes the byte, the rest stays. */
function unquote(text: string): string {
  if (!text.includes('%')) return text
  const bytes: number[] = []
  for (let at = 0; at < text.length; ) {
    const hex = text.slice(at + 1, at + 3)
    if (text[at] === '%' && /^[0-9A-Fa-f]{2}$/.test(hex)) {
      bytes.push(parseInt(hex, 16))
      at += 3
      continue
    }
    const point = text.codePointAt(at) ?? 0
    const char = String.fromCodePoint(point)
    for (const byte of encoder.encode(char)) bytes.push(byte)
    at += char.length
  }
  return decoder.decode(new Uint8Array(bytes))
}

const SAFE = /[A-Za-z0-9_.\-~]/

/** Python's ``quote_plus`` with nothing extra safe. */
function quotePlus(text: string): string {
  let out = ''
  for (const char of text) {
    if (char === ' ') out += '+'
    else if (SAFE.test(char)) out += char
    else for (const byte of encoder.encode(char)) out += '%' + byte.toString(16).toUpperCase().padStart(2, '0')
  }
  return out
}

function parseQuery(query: string): [string, string][] {
  const out: [string, string][] = []
  for (const part of query.split('&')) {
    if (!part) continue
    const at = part.indexOf('=')
    const name = at < 0 ? part : part.slice(0, at)
    const value = at < 0 ? '' : part.slice(at + 1)
    out.push([unquote(name.replace(/\+/g, ' ')), unquote(value.replace(/\+/g, ' '))])
  }
  return out
}

function punycodeHost(host: string): string {
  // eslint-disable-next-line no-control-regex
  if (/^[\x00-\x7f]*$/.test(host)) return host
  try {
    return new URL('http://' + host + '/').hostname
  } catch {
    return host
  }
}

/** Splits like Python's ``urlsplit`` for http and https addresses. */
function split(url: string): { scheme: string; netloc: string; path: string; query: string } | null {
  const colon = url.indexOf(':')
  if (colon <= 0) return null
  const scheme = url.slice(0, colon)
  let rest = url.slice(colon + 1)
  const hash = rest.indexOf('#')
  if (hash >= 0) rest = rest.slice(0, hash)
  let netloc = ''
  if (rest.startsWith('//')) {
    rest = rest.slice(2)
    const end = rest.search(/[/?]/)
    netloc = end < 0 ? rest : rest.slice(0, end)
    rest = end < 0 ? '' : rest.slice(end)
  }
  const question = rest.indexOf('?')
  const path = question < 0 ? rest : rest.slice(0, question)
  const query = question < 0 ? '' : rest.slice(question + 1)
  return { scheme, netloc, path, query }
}

export function urlKey(url: string): string {
  const parts = split(url)
  if (!parts) return url
  const scheme = parts.scheme.toLowerCase()
  let hostPort = parts.netloc.slice(parts.netloc.lastIndexOf('@') + 1)
  let host: string
  let port: number | null = null
  if (hostPort.startsWith('[')) {
    const close = hostPort.indexOf(']')
    host = hostPort.slice(1, close < 0 ? undefined : close)
    hostPort = close < 0 ? '' : hostPort.slice(close + 1)
    if (hostPort.startsWith(':') && hostPort.length > 1) port = Number(hostPort.slice(1))
  } else {
    const at = hostPort.lastIndexOf(':')
    host = at < 0 ? hostPort : hostPort.slice(0, at)
    if (at >= 0 && at < hostPort.length - 1) port = Number(hostPort.slice(at + 1))
  }
  host = punycodeHost(host.toLowerCase())
  if (host.includes(':')) host = `[${host}]`
  const netloc = port === null || Number.isNaN(port) || port === DEFAULT_PORTS[scheme] ? host : `${host}:${port}`
  const query = parseQuery(parts.query)
    .filter(([name]) => !name.toLowerCase().startsWith('utm_'))
    .map(([name, value]) => `${quotePlus(name)}=${quotePlus(value)}`)
    .join('&')
  return `${scheme}://${netloc}${parts.path || '/'}${query ? '?' + query : ''}`
}
