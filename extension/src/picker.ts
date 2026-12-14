/**
 * Choosing an area of the page to watch (drawing E-Bereich, MARK-13 AC-6, AC-20, EC-17, EC-18): the hint, a frame
 * around the block under the pointer, a click picks it; then the bar "Bereich beobachten" with list, kind, threshold
 * and beat.
 *
 * The page is foreign: what lands in its document it can read and click. So only the hint and the frame live here (in
 * a closed shadow root, so the page's styles do not reach them), and the bar is a page of the extension
 * (``area.html``) in a frame: the lists, their owners and the buttons stay in the extension, and the page gets no more
 * than the number of this run. Esc or "Abbrechen" leaves nothing behind.
 */
import { api } from './browser'
import { h } from './dom'
import { t } from './i18n'
import { priceBlockOf, selectorOf, struckIn, textOf } from './selector'

const CSS_TEXT = `
:host { all: initial; }
* { box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
.frame { position: fixed; pointer-events: none; border: 2px solid #2346c8; background: rgba(35,70,200,0.10); border-radius: 4px; z-index: 2147483646; display: none; }
.frame.picked { border-style: dashed; display: block; }
.hint { position: fixed; left: 50%; transform: translateX(-50%); z-index: 2147483647; background: #ffffff; color: #14141a; border: 1px solid #dcdce4; border-radius: 12px; box-shadow: 0 16px 40px rgba(20,20,26,0.18); font-size: 13px; line-height: 1.4; top: 14px; padding: 10px 14px; font-weight: 600; max-width: calc(100vw - 24px); }
.bar { position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 2147483647; width: min(560px, calc(100vw - 24px)); height: 320px; border: 0; padding: 0; margin: 0; border-radius: 12px; box-shadow: 0 16px 40px rgba(20,20,26,0.18); background: transparent; color-scheme: normal; display: block; }
@media (prefers-color-scheme: dark) {
  .hint { background: #16161d; color: #ececf1; border-color: #2c2c38; }
  .frame { border-color: #8aa4ff; background: rgba(138,164,255,0.14); }
}
`

export interface PickerRun {
  stop(): void
  pickElement(element: Element): Promise<void>
  /** "Anderen Bereich wählen" in the bar: the frame goes, picking starts again. */
  again(): void
  resize(height: number): void
  /** The closed shadow root, for the tests (the page never gets it). */
  shadow: ShadowRoot
}

type Ask = (message: unknown) => Promise<unknown>

/** Starts the picker for the run ``run`` on this page. ``ask`` talks to the background (tests give their own). */
export function runPicker(run: string, ask: Ask = (message) => api().runtime.sendMessage(message)): PickerRun {
  const host = document.createElement('nexmark-area-picker')
  host.style.setProperty('all', 'initial')
  const shadow = host.attachShadow({ mode: 'closed' })
  try {
    const sheet = new CSSStyleSheet()
    sheet.replaceSync(CSS_TEXT)
    shadow.adoptedStyleSheets = [sheet]
  } catch {
    const style = document.createElement('style')
    style.textContent = CSS_TEXT
    shadow.append(style)
  }
  const frame = h('div', { class: 'frame' })
  const hint = h('div', { class: 'hint', role: 'status', 'data-testid': 'area-hint' }, t('area.lead'))
  shadow.append(frame, hint)
  document.documentElement.append(host)

  let picking = true
  let picked: Element | null = null
  let bar: HTMLIFrameElement | null = null
  let stopped = false

  const place = (element: Element) => {
    const box = element.getBoundingClientRect()
    frame.style.left = `${box.left - 2}px`
    frame.style.top = `${box.top - 2}px`
    frame.style.width = `${box.width + 4}px`
    frame.style.height = `${box.height + 4}px`
    frame.style.display = 'block'
  }
  const own = (target: EventTarget | null) => target === host || (target instanceof Node && host.contains(target))
  const onMove = (event: MouseEvent) => {
    if (!picking || own(event.target) || !(event.target instanceof Element)) return
    place(event.target)
  }
  const onClick = (event: MouseEvent) => {
    if (!picking || own(event.target)) return
    event.preventDefault()
    event.stopPropagation()
    if (event.target instanceof Element) void pickElement(event.target)
  }
  const swallow = (event: Event) => {
    if (picking && !own(event.target)) {
      event.preventDefault()
      event.stopPropagation()
    }
  }
  const onKey = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      void ask({ type: 'areaEnd', run }).catch(() => undefined)
      stop()
    }
  }
  const onScroll = () => picked && !picking && place(picked)
  document.addEventListener('mousemove', onMove, true)
  document.addEventListener('click', onClick, true)
  document.addEventListener('mousedown', swallow, true)
  document.addEventListener('mouseup', swallow, true)
  document.addEventListener('keydown', onKey, true)
  window.addEventListener('scroll', onScroll, true)

  function stop() {
    if (stopped) return
    stopped = true
    document.removeEventListener('mousemove', onMove, true)
    document.removeEventListener('click', onClick, true)
    document.removeEventListener('mousedown', swallow, true)
    document.removeEventListener('mouseup', swallow, true)
    document.removeEventListener('keydown', onKey, true)
    window.removeEventListener('scroll', onScroll, true)
    host.remove()
    const marker = window as { __nexmarkPicker?: PickerRun }
    if (marker.__nexmarkPicker === picker) marker.__nexmarkPicker = undefined
  }

  async function pickElement(clicked: Element) {
    picking = false
    // A piece of a price written in pieces: the block that holds all of it (MARK-5 EC-12).
    const element = priceBlockOf(clicked)
    picked = element
    frame.classList.add('picked')
    place(element)
    hint.style.display = 'none'
    const text = textOf(element).slice(0, 2000)
    const name = (text.slice(0, 40) || element.tagName.toLowerCase()).slice(0, 60)
    const pick = { selector: selectorOf(element), name, text, url: location.href, title: document.title, struck: struckIn(element) }
    const reply = (await ask({ type: 'areaPicked', run, pick }).catch(() => null)) as { ok?: boolean; value?: { ok?: boolean } } | null
    if (stopped) return
    if (!reply?.ok || !reply.value?.ok) {
      stop()
      return
    }
    bar?.remove()
    // Only the run's number goes into the address; the bar asks the background for the rest.
    bar = h('iframe', { class: 'bar', src: `${api().runtime.getURL('area.html')}#${run}`, title: t('area.title'), 'data-testid': 'area-frame' })
    bar.addEventListener('load', () => bar?.focus())
    shadow.append(bar)
  }

  function again() {
    bar?.remove()
    bar = null
    picked = null
    picking = true
    frame.classList.remove('picked')
    frame.style.display = 'none'
    hint.style.display = ''
  }

  function resize(height: number) {
    if (bar) bar.style.height = `${height}px`
  }

  const picker: PickerRun = { stop, pickElement, again, resize, shadow }
  ;(window as { __nexmarkPicker?: PickerRun }).__nexmarkPicker = picker
  ;(window as { __nexmarkPickerRun?: string }).__nexmarkPickerRun = run
  return picker
}

/** What the background tells the picker on this page (start, and what the bar asked for). */
export function onPickerMessage(message: unknown): void {
  const data = message as { type?: string; run?: string; height?: number } | null
  if (!data?.type || typeof data.run !== 'string') return
  const marker = window as { __nexmarkPicker?: PickerRun; __nexmarkPickerRun?: string }
  if (data.type === 'nm-area-start') {
    marker.__nexmarkPicker?.stop()
    runPicker(data.run)
    return
  }
  if (!marker.__nexmarkPicker || marker.__nexmarkPickerRun !== data.run) return
  if (data.type === 'nm-area-stop') marker.__nexmarkPicker.stop()
  else if (data.type === 'nm-area-again') marker.__nexmarkPicker.again()
  else if (data.type === 'nm-area-size' && typeof data.height === 'number') marker.__nexmarkPicker.resize(data.height)
}

if (!(globalThis as { __nexmarkTest?: boolean }).__nexmarkTest) {
  const marker = window as { __nexmarkPickerListening?: boolean }
  if (!marker.__nexmarkPickerListening) {
    marker.__nexmarkPickerListening = true
    api().runtime.onMessage.addListener((message) => {
      onPickerMessage(message)
      return false
    })
  }
}
