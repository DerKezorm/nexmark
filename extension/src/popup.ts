/**
 * The popup (drawings E-Verbinden, E-Gespeichert, E-Listenwahl, E-Fehler): first start, connected, saved with title,
 * note and tags, the list choice, the queue while nexmark does not answer, and the browser's own pages. Opening it is
 * the click on the symbol; the background does the work. While the demo runs, a hint with "Demo beenden" stands on top
 * of every view, and what only nexmark could open is left out.
 */
import { api, type Tab } from './browser'
import type { CaptureOffer, CaptureResult, CaptureWish, ConnectedInfo, FeedFound, PageFeed, Queued, Subscribed, TabPage, TabsResult, View } from './core'
import { fold, h, listColor, mark, svg } from './dom'
import { DEMO_SERVER } from './demo'
import { dateText, language, t } from './i18n'
import type { Message, Reply } from './messages'
import { serverOrigin, type Entry, type ListRow, type SaveAnswer, type WatchSpec } from './server'

class PopupProblem extends Error {
  code: string
  constructor(text: string, code = '') {
    super(text)
    this.code = code
  }
}

export async function send<T = unknown>(message: Message): Promise<T> {
  const reply = (await api().runtime.sendMessage(message)) as Reply | undefined
  if (!reply || !reply.ok) throw new PopupProblem(reply && !reply.ok ? reply.problem : t('problem.generic'), reply && !reply.ok ? reply.code : '')
  return reply.value as T
}

let root: HTMLElement
let flushEdits: () => Promise<void> = async () => undefined
/** Whether the demo runs: the hint on top of every view, nothing to open in nexmark. */
let demo = false
/** The tab the popup opened over, for the feeds of its page (MARK-30). */
let openTab: number | undefined

function close(): void {
  void flushEdits().finally(() => window.close())
}

function paint(...children: (Node | null | false)[]): void {
  root.replaceChildren(...(demo ? [demoBanner()] : []), ...children.filter((child): child is Node => !!child))
  const focus = root.querySelector<HTMLElement>('[data-autofocus]')
  focus?.focus()
}

function header(extra?: Node): HTMLElement {
  return h('div', { class: 'head' }, h('span', { class: 'brand', 'aria-label': 'nexmark' }, mark(20), h('span', { class: 'word' }, h('span', {}, 'NEX'), h('span', { class: 'accent' }, 'MARK'))), extra ?? null)
}

function pill(text: string, tone: 'ok' | 'warn'): HTMLElement {
  return h('span', { class: `pill ${tone}` }, h('span', { class: 'dot', 'aria-hidden': 'true' }), text)
}

function problemLine(text: string): HTMLElement {
  return h('p', { class: 'problem', role: 'alert', 'data-testid': 'problem' }, text)
}

function keycaps(shortcut: string): HTMLElement {
  const parts = shortcut
    .split('+')
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => (part === 'Ctrl' ? t('key.ctrl') : part === 'Shift' ? t('key.shift') : part === 'Alt' ? t('key.alt') : part))
  const out = h('span', { class: 'keys' })
  parts.forEach((part, at) => {
    if (at) out.append(h('span', { class: 'plus' }, '+'))
    out.append(h('kbd', {}, part))
  })
  if (!parts.length) out.append(h('span', { class: 'muted' }, t('connected.noKey')))
  return out
}

/** A list with the names above it, "Reisen › Italien", so lists of the same name stay apart (MARK-22 AC-6). */
function listDisplayName(row: { name: string; inbox: boolean; path?: string[] }): string {
  return row.inbox ? t('pick.inbox') : [...(row.path ?? []), row.name].join(' › ')
}

/** The server as the views name it: the demo's is "Beispiel-Server". */
function serverName(server: string): string {
  return server === DEMO_SERVER ? t('demo.server') : server.replace(/^https?:\/\//, '')
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** Asks the browser for the right to the server (and to read the address of tabs, for the symbol), inside the click. */
function allowServer(typed: string): Promise<string | null> {
  // Synchronous up to the request: the browser only asks inside the click.
  const origin = serverOrigin(typed)
  return api()
    .permissions.request({ permissions: ['tabs'], origins: [origin + '/*'] })
    .then((granted) => (granted ? origin : null))
}

// --- First start (AC-1, EC-13, EC-15) ---------------------------------------------------------------------------------

export function showSetup(server: string, problem = ''): void {
  const input = h('input', { id: 'server', type: 'url', class: 'field', value: server, placeholder: t('setup.placeholder'), autocomplete: 'url', spellcheck: 'false', 'data-autofocus': true, 'data-testid': 'server' })
  const problemBox = h('div', {}, problem ? problemLine(problem) : null)
  const button = h('button', { type: 'submit', class: 'btn primary wide', 'data-testid': 'connect' }, t('setup.confirm'))
  const form = h(
    'form',
    {
      class: 'stack',
      onsubmit: (event: Event) => {
        event.preventDefault()
        problemBox.replaceChildren()
        let asked: Promise<string | null>
        try {
          asked = allowServer(input.value)
        } catch {
          problemBox.replaceChildren(problemLine(input.value.trim() ? t('setup.notNexmark') : t('setup.noAddress')))
          return
        }
        button.disabled = true
        void asked
          .then(async (origin) => {
            if (!origin) {
              problemBox.replaceChildren(problemLine(t('setup.permission', { server: input.value.trim() })))
              return
            }
            const answer = await send<{ ok: boolean; problem?: string }>({ type: 'connect', server: input.value })
            if (answer.ok) window.close()
            else problemBox.replaceChildren(problemLine(answer.problem ?? t('setup.notNexmark')))
          })
          .catch((error: unknown) => problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic'))))
          .finally(() => (button.disabled = false))
      },
    },
    h('label', { class: 'label', for: 'server' }, t('setup.address')),
    input,
    problemBox,
    button,
  )
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'setup' },
      header(),
      h('h1', {}, t('setup.title')),
      form,
      h('p', { class: 'text' }, t('setup.how')),
      h('p', { class: 'small muted' }, t('setup.privacy')),
      h(
        'section',
        { class: 'demo-offer' },
        h('p', { class: 'small muted' }, t('demo.offer')),
        h('button', { type: 'button', class: 'btn quiet wide', 'data-testid': 'try-demo', onclick: () => startDemo() }, t('demo.try')),
      ),
    ),
  )
}

// --- The demo (AC-21 to AC-24) ------------------------------------------------------------------------------------------

/** "Demo ausprobieren": asks for the right to read the address of tabs (for the symbol, inside the click, like
 * connecting does; no server to ask for), then starts the demo whatever the answer. */
function startDemo(): void {
  const asked = api()
    .permissions.request({ permissions: ['tabs'] })
    .catch(() => false)
  void asked
    .then(() => send<View>({ type: 'demoStart' }))
    .then((view) => {
      demo = true
      show(view)
    })
    .catch((error: unknown) => showProblem(error instanceof Error ? error.message : t('problem.generic')))
}

function endDemo(): void {
  void flushEdits()
    .then(() => send<View>({ type: 'demoEnd' }))
    .then((view) => {
      demo = false
      show(view)
    })
    .catch((error: unknown) => showProblem(error instanceof Error ? error.message : t('problem.generic')))
}

function demoBanner(): HTMLElement {
  return h(
    'section',
    { class: 'demo-banner', role: 'note', 'data-testid': 'demo-banner' },
    h('span', { class: 'demo-text' }, t('demo.banner')),
    h('button', { type: 'button', class: 'btn quiet slim', 'data-testid': 'end-demo', onclick: endDemo }, t('demo.end')),
  )
}

function demoBox(info: NonNullable<ConnectedInfo['demo']>): HTMLElement {
  const box = h('input', {
    type: 'checkbox',
    id: 'demo-down',
    'data-testid': 'demo-down',
    checked: info.down,
    onchange: (event: Event) => {
      const down = (event.target as HTMLInputElement).checked
      void send<ConnectedInfo>({ type: 'demoDown', down }).then((next) => showConnected(next, false))
    },
  })
  return h(
    'section',
    { class: 'demo-lists', 'data-testid': 'demo-lists' },
    h('span', { class: 'label' }, t('demo.lists')),
    h(
      'ul',
      { class: 'plain' },
      ...info.lists.map((row) =>
        h(
          'li',
          { class: 'demo-list' },
          h('span', { class: 'cut' }, row.name + (row.owner ? ` · ${t('pick.from', { name: row.owner })}` : '')),
          h('span', { class: 'muted small' }, t(row.count === 1 ? 'demo.entries_one' : 'demo.entries_other', { count: row.count })),
        ),
      ),
    ),
    h('label', { class: 'check', for: 'demo-down' }, box, h('span', {}, t('demo.down'))),
    h('p', { class: 'small muted' }, t('demo.downHint')),
  )
}

// --- Not connected any more (EC-2) -------------------------------------------------------------------------------------

function showEnded(server: string, queued: Queued[]): void {
  const shown = serverName(server)
  const problemBox = h('div')
  const sentence = t('ended.text', { server: '\u0000' }).split('\u0000')
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'ended' },
      header(pill(t('ended.title'), 'warn')),
      h('p', { class: 'text' }, sentence[0] ?? '', h('strong', {}, shown), sentence[1] ?? ''),
      queued.length ? h('p', { class: 'small muted', 'data-testid': 'ended-queued' }, t('ended.queued')) : null,
      problemBox,
      h(
        'div',
        { class: 'row' },
        h(
          'button',
          {
            type: 'button',
            class: 'btn primary',
            'data-testid': 'reconnect',
            'data-autofocus': true,
            onclick: () => {
              let asked: Promise<string | null>
              try {
                asked = allowServer(server)
              } catch {
                showSetup(shown, t('setup.notNexmark'))
                return
              }
              void asked
                .then(async (origin) => {
                  if (!origin) return problemBox.replaceChildren(problemLine(t('setup.permission', { server: shown })))
                  const answer = await send<{ ok: boolean; problem?: string }>({ type: 'connect', server })
                  if (answer.ok) window.close()
                  else problemBox.replaceChildren(problemLine(answer.problem ?? t('setup.notNexmark')))
                })
                .catch((error: unknown) => problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic'))))
            },
          },
          t('ended.reconnect'),
        ),
        h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'other-server', onclick: () => void send({ type: 'otherServer' }).then(() => showSetup('')) }, t('ended.other')),
      ),
    ),
  )
}

// --- Connected (AC-8, AC-9, EC-3) -----------------------------------------------------------------------------------

function showConnected(info: ConnectedInfo, blocked: boolean): void {
  const initial = (info.account || '?').slice(0, 1).toUpperCase()
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'connected' },
      blocked ? blockedBox() : null,
      header(pill(info.demo ? t('demo.badge') : t('connected.badge'), 'ok')),
      h('div', { class: 'who' }, h('span', { class: 'avatar', 'aria-hidden': 'true' }, initial), h('span', { class: 'who-text' }, h('strong', { class: 'cut' }, info.account), h('span', { class: 'muted cut' }, info.server))),
      h(
        'dl',
        { class: 'facts' },
        h('dt', {}, t('connected.saveIn')),
        h('dd', { class: 'cut', 'data-testid': 'target' }, info.target),
        h('dt', {}, t('connected.pickKey')),
        h('dd', {}, keycaps(info.pickKey)),
        h('dt', {}, t('connected.since')),
        h('dd', {}, info.since),
      ),
      info.demo ? demoBox(info.demo) : null,
      allTabsButton(),
      blocked && !info.demo ? null : feedSlot(),
      h(
        'div',
        { class: 'row' },
        h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'shortcuts', onclick: () => void send({ type: 'openShortcuts' }).then(() => window.close()) }, t('connected.shortcuts')),
        // In the demo, "Demo beenden" on top takes the place of "Trennen".
        info.demo
          ? null
          : h(
              'button',
              {
                type: 'button',
                class: 'btn danger',
                'data-testid': 'disconnect',
                onclick: () => void send({ type: 'disconnect' }).then(() => showSetup(info.server)),
              },
              t('connected.disconnect'),
            ),
      ),
    ),
  )
}

function blockedBox(): HTMLElement {
  return h(
    'section',
    { class: 'blocked', 'data-testid': 'blocked' },
    h('strong', {}, t('blocked.title')),
    h('p', { class: 'small' }, t('blocked.text')),
    demo ? null : h('button', { type: 'button', class: 'btn quiet', onclick: () => void send({ type: 'openNexmark' }).then(() => window.close()) }, t('blocked.open')),
  )
}

// --- Saved (AC-2, AC-10, AC-11, AC-20, EC-5, EC-6, EC-7) ------------------------------------------------------------

const KIND_WATCHER: Record<string, string> = { any: 'watcher.any', price: 'watcher.price', word_appears: 'watcher.word', word_gone: 'watcher.word', dead: 'watcher.dead' }

export function watcherLine(specs: WatchSpec[]): string {
  return specs.map((spec) => [t(KIND_WATCHER[spec.kind] ?? 'watcher.any'), spec.every ? t(`every.${spec.every}`) : ''].filter(Boolean).join(', ')).join(' · ')
}

// --- The page from the browser (MARK-32) ----------------------------------------------------------------------------

/** "1,2 MB": what went, in the browser's way, never "0". */
export function megabytes(bytes: number): string {
  const value = Math.max(0.1, Math.round((bytes / (1024 * 1024)) * 10) / 10)
  return t('capture.megabytes', { n: value.toLocaleString(language(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) })
}

/** The lines after sending: the sizes (AC-1, AC-12 with the small picture), each problem, "Nochmal senden" (EC-4). */
function captureLines(result: CaptureResult, again: () => void): HTMLElement[] {
  const out: HTMLElement[] = []
  if (result.sent) {
    const parts = [result.sent.shot ? t('capture.shotSize', { size: megabytes(result.sent.shot) }) : '', result.sent.html ? t('capture.pageSize', { size: megabytes(result.sent.html) }) : '']
      .filter(Boolean)
      .join(', ')
    out.push(h('p', { class: 'note', role: 'status', 'data-testid': 'capture-sent' }, t(result.demo ? 'capture.sentDemo' : 'capture.sent', { parts })))
    if (result.thumb) out.push(h('img', { class: 'capture-thumb', src: result.thumb, alt: t('capture.thumb'), 'data-testid': 'capture-thumb' }))
  }
  for (const problem of result.problems) out.push(h('p', { class: 'note warn', 'data-testid': 'capture-problem', 'data-problem': problem }, t(`capture.problem.${problem}`)))
  if (result.again) out.push(h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'capture-again', onclick: again }, t('capture.again')))
  return out
}

/** The box "Bildschirmfoto und Seite mitschicken" with the hint for a list others see (EC-7). */
function captureCheck(id: string, checked: boolean, onchange: (on: boolean) => void): HTMLInputElement {
  return h('input', {
    id,
    type: 'checkbox',
    checked,
    'data-testid': 'capture-box',
    onchange: (event: Event) => onchange((event.target as HTMLInputElement).checked),
  }) as HTMLInputElement
}

function sharedHint(list: { name: string; inbox: boolean; path?: string[] } | undefined): HTMLElement | null {
  return list ? h('p', { class: 'note muted', 'data-testid': 'capture-shared' }, t('capture.sharedHint', { list: listDisplayName(list) })) : null
}

/** In the saved view (AC-1, AC-4): the box for a page just saved, "Neue Fassung aus dem Browser" for one saved
 * before; the result once it is there. A list others see says so under both before anything goes (EC-7), also after
 * the entry moved to another list (``redraw``). */
function captureArea(offer: CaptureOffer, entryOf: () => Entry, lists: ListRow[], state: SaveAnswer['state'], tabId: number | undefined): HTMLElement & { redraw?: () => void } {
  const area: HTMLElement & { redraw?: () => void } = h('div', { class: 'capture', 'data-testid': 'capture' })
  const listRow = () => lists.find((row) => row.id === entryOf().list.id)
  const hint = h('div')
  const drawHint = () => hint.replaceChildren(...(listRow()?.shared ? [sharedHint(listRow())!] : []))
  area.redraw = drawHint
  drawHint()
  const status = h('div', { 'aria-live': 'polite' })
  let box: HTMLInputElement | null = null
  const showResult = (result: CaptureResult | null) => {
    if (!result) {
      status.replaceChildren()
      if (box) box.disabled = false
      return
    }
    status.replaceChildren(...captureLines(result, () => run(true)))
    if (box) box.disabled = !!result.sent || !result.again
  }
  const run = (again = false) => {
    status.replaceChildren(h('p', { class: 'note muted', 'data-testid': 'capture-sending' }, t('capture.sending')))
    if (box) box.disabled = true
    void send<CaptureResult>({ type: 'capture', entryId: entryOf().id, tabId, again })
      .then(showResult)
      .catch((error: unknown) => status.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic'))))
  }
  if (state === 'already' && !offer.started) {
    area.append(h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'capture-new', onclick: () => run() }, t('capture.newVersion')), hint, status)
    return area
  }
  box = captureCheck('capture-box', offer.started, (on) => {
    if (on) run()
  })
  if (offer.started) box.disabled = true
  area.append(h('label', { class: 'check', for: 'capture-box' }, box, h('span', {}, t('capture.send'))), hint, status)
  if (offer.started) {
    status.replaceChildren(h('p', { class: 'note muted', 'data-testid': 'capture-sending' }, t('capture.sending')))
    void send<CaptureResult | null>({ type: 'captured', entryId: entryOf().id }).then(showResult).catch(() => showResult(null))
  } else {
    // Opened again right after (a double click on the symbol): what went already shows, nothing goes twice.
    void send<CaptureResult | null>({ type: 'captured', entryId: entryOf().id })
      .then((result) => {
        if (!result?.sent || !box) return
        box.checked = true
        showResult(result)
      })
      .catch(() => undefined)
  }
  return area
}

function showSaved(answer: SaveAnswer, lists: ListRow[], tabId: number | undefined, offer?: CaptureOffer): void {
  let entry: Entry = answer.entry
  const pending: { title?: string | null; note?: string; tags?: string[] } = {}
  let timer: ReturnType<typeof setTimeout> | undefined
  let sending: Promise<unknown> = Promise.resolve()
  const problemBox = h('div')

  const flush = async () => {
    if (timer) clearTimeout(timer)
    timer = undefined
    const fields = { ...pending }
    for (const key of Object.keys(pending)) delete pending[key as keyof typeof pending]
    if (!Object.keys(fields).length) return sending
    sending = sending
      .then(() => send<Entry>({ type: 'edit', entryId: entry.id, fields }))
      .then((changed) => (entry = { ...entry, ...changed }))
      .catch((error: unknown) => problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic'))))
    return sending
  }
  flushEdits = async () => {
    await flush()
  }
  const later = (fields: typeof pending) => {
    Object.assign(pending, fields)
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => void flush(), 400)
  }

  const listChoice = h(
    'select',
    {
      class: 'list-select',
      'aria-label': t('saved.in'),
      'data-testid': 'list-select',
      onchange: (event: Event) => {
        const wanted = Number((event.target as HTMLSelectElement).value)
        if (wanted === entry.list.id) return
        void flush()
          .then(() => send<Entry>({ type: 'move', entryId: entry.id, listId: wanted }))
          .then((moved) => {
            entry = moved
            notices.replaceChildren(...noticeLines(null, null))
            capture?.redraw?.()
            dot.style.background = listColor(moved.list.color, moved.list.inbox)
          })
          .catch((error: unknown) => {
            listChoice.value = String(entry.list.id)
            problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic')))
          })
      },
    },
    ...(lists.some((row) => row.id === entry.list.id) ? lists : [{ ...entry.list, owner: null } as ListRow, ...lists]).map((row) =>
      h('option', { value: row.id, selected: row.id === entry.list.id }, listDisplayName(row) + (row.owner ? ` · ${t('pick.from', { name: row.owner })}` : '')),
    ),
  )
  const dot = h('span', { class: 'swatch', 'aria-hidden': 'true' })
  dot.style.background = listColor(entry.list.color, entry.list.inbox)

  const noticeLines = (already: SaveAnswer['state'] | null, fallback: SaveAnswer['fallback']): HTMLElement[] => {
    const out: HTMLElement[] = []
    if (fallback) out.push(h('p', { class: 'note warn', 'data-testid': 'fallback' }, t('saved.fallback', { list: fallback.name })))
    if (already === 'already') out.push(h('p', { class: 'note', 'data-testid': 'already' }, t('saved.already', { list: listDisplayName(entry.list), date: dateText(entry.created_at) })))
    const others = entry.also_in.filter((row) => row.list.id !== entry.list.id)
    if (others.length) out.push(h('p', { class: 'note muted', 'data-testid': 'also-in' }, t('saved.alsoIn', { lists: others.map((row) => listDisplayName(row.list)).join(', ') })))
    return out
  }
  const notices = h('div', { class: 'notices' }, ...noticeLines(answer.state, answer.fallback))

  const title = h('input', {
    id: 'title',
    class: 'field',
    value: entry.own_title ?? entry.title,
    maxlength: 500,
    'data-testid': 'title',
    oninput: (event: Event) => {
      const text = (event.target as HTMLInputElement).value.trim()
      later({ title: text || null })
    },
    onblur: () => void flush(),
  })
  const note = h('textarea', {
    id: 'note',
    class: 'field',
    rows: 2,
    maxlength: 10000,
    'data-testid': 'note',
    oninput: (event: Event) => later({ note: (event.target as HTMLTextAreaElement).value }),
    onblur: () => void flush(),
  })
  note.value = entry.note ?? ''

  let tags = [...entry.tags]
  const tagRow = h('div', { class: 'tags', 'data-testid': 'tags' })
  const drawTags = () => {
    const adding = h('input', {
      class: 'tag-input',
      maxlength: 50,
      placeholder: t('saved.tagPlaceholder'),
      'aria-label': t('saved.addTag'),
      'data-testid': 'tag-input',
      onkeydown: (event: Event) => {
        const key = (event as KeyboardEvent).key
        const field = event.target as HTMLInputElement
        if ((key === 'Enter' || key === ',') && field.value.trim()) {
          event.preventDefault()
          const name = field.value.trim()
          if (!tags.some((each) => fold(each) === fold(name))) tags = [...tags, name]
          later({ tags })
          drawTags()
          tagRow.querySelector<HTMLInputElement>('.tag-input')?.focus()
        } else if (key === 'Escape') {
          event.stopPropagation()
          drawTags()
        }
      },
      onblur: () => void flush(),
    })
    adding.hidden = true
    const plus = h(
      'button',
      {
        type: 'button',
        class: 'tag add',
        'data-testid': 'add-tag',
        onclick: () => {
          plus.hidden = true
          adding.hidden = false
          adding.focus()
        },
      },
      t('saved.addTag'),
    )
    tagRow.replaceChildren(
      ...tags.map((name) =>
        h(
          'span',
          { class: 'tag' },
          h('span', { class: 'cut' }, name),
          h('button', { type: 'button', class: 'x', 'aria-label': t('saved.removeTag', { tag: name }), onclick: () => ((tags = tags.filter((each) => each !== name)), later({ tags }), drawTags()) }, '×'),
        ),
      ),
      plus,
      adding,
    )
  }
  drawTags()

  const defaults = entry.follows_default && entry.watchers.length ? entry.watchers : []
  const capture = offer?.can ? captureArea(offer, () => entry, lists, answer.state, tabId) : null
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'saved' },
      h(
        'div',
        { class: 'saved-head' },
        h('span', { class: 'ok-badge', 'aria-hidden': 'true' }, svg('0 0 24 24', [{ d: 'M5 12l5 5 9-10', stroke: 'currentColor', width: 3 }], 13)),
        h('span', { class: 'saved-in' }, t('saved.in')),
        h('span', { class: 'select-wrap' }, dot, listChoice),
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': t('saved.connection'), title: t('saved.connection'), 'data-testid': 'gear', onclick: () => void flush().then(() => send<View>({ type: 'open', mode: 'connected' })).then(show) }, gear()),
      ),
      notices,
      capture,
      h('label', { class: 'label', for: 'title' }, t('saved.title')),
      title,
      h('label', { class: 'label', for: 'note' }, t('saved.note')),
      note,
      h('span', { class: 'label' }, t('saved.tags')),
      tagRow,
      h(
        'div',
        { class: 'watch-box' },
        defaults.length ? h('p', { class: 'small', 'data-testid': 'from-list' }, t('saved.fromList', { watchers: watcherLine(defaults) })) : null,
        h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'set-up-watcher', onclick: () => void flush().then(() => send({ type: 'openWatch', entryId: entry.id, tabId })).then(() => window.close()) }, t('saved.setUp')),
      ),
      allTabsButton(() => flush()),
      feedSlot(() => flush()),
      problemBox,
      h(
        'div',
        { class: 'foot' },
        demo ? null : h('a', { href: '#', class: 'link', 'data-testid': 'open-entry', onclick: (event: Event) => (event.preventDefault(), void flush().then(() => send({ type: 'openEntry', entryId: entry.id })).then(() => window.close())) }, t('saved.open')),
        h('span', { class: 'grow' }),
        h(
          'button',
          {
            type: 'button',
            class: 'btn quiet',
            'data-testid': 'remove',
            onclick: () => {
              if (timer) clearTimeout(timer)
              for (const key of Object.keys(pending)) delete pending[key as keyof typeof pending]
              void send({ type: 'remove', entryId: entry.id })
                .then(() => window.close())
                .catch((error: unknown) => problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic'))))
            },
          },
          t('saved.remove'),
        ),
        h('button', { type: 'button', class: 'btn primary', 'data-testid': 'done', onclick: close }, t('saved.done')),
      ),
    ),
  )
}

function gear(): SVGSVGElement {
  return svg('0 0 24 24', [
    { d: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', stroke: 'currentColor', width: 1.8 },
    { d: 'M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z', stroke: 'currentColor', width: 1.8 },
  ], 16)
}

// --- The list choice (AC-3, AC-12, AC-13, EC-9, EC-11) ----------------------------------------------------------------

interface Choice {
  kind: 'list' | 'new'
  list?: ListRow
  name?: string
}

export function choices(lists: ListRow[], recent: number[], search: string): { recent: Choice[]; all: Choice[]; fresh: Choice | null } {
  const wanted = fold(search)
  const fits = (row: ListRow) => !wanted || fold(listDisplayName(row)).includes(wanted)
  const inbox = lists.find((row) => row.inbox)
  const firstIds = [...recent.filter((id) => lists.some((row) => row.id === id))]
  if (inbox && !firstIds.includes(inbox.id)) firstIds.push(inbox.id)
  const first = firstIds.map((id) => lists.find((row) => row.id === id)!).filter(fits)
  const rest = lists.filter((row) => !firstIds.includes(row.id) && fits(row))
  const exact = lists.some((row) => fold(listDisplayName(row)) === wanted || (!row.inbox && fold(row.name) === wanted))
  return {
    recent: first.map((list) => ({ kind: 'list', list })),
    all: rest.map((list) => ({ kind: 'list', list })),
    fresh: search.trim() && !exact ? { kind: 'new', name: search.trim().slice(0, 100) } : null,
  }
}

function showPick(target: { url: string; title: string; tabId?: number }, lists: ListRow[], recent: number[], pickKey: string, capture = false): void {
  let active = 0
  let busy = false
  // MARK-32 AC-3: the box follows the list under the cursor until the account sets it itself.
  let wish: CaptureWish = 'auto'
  const captureHint = h('div')
  const box = capture
    ? captureCheck('capture-box', false, (on) => {
        wish = on
        drawCapture()
      })
    : null
  const activeList = (): ListRow | undefined => flat[active]?.list
  const drawCapture = () => {
    if (!box) return
    const row = activeList()
    if (wish === 'auto') box.checked = !!row?.capture
    captureHint.replaceChildren(...(box.checked && row?.shared ? [sharedHint(row)!] : []))
  }
  const search = h('input', { class: 'field search', type: 'search', placeholder: t('pick.search'), 'aria-label': t('pick.search'), 'data-autofocus': true, 'data-testid': 'search', autocomplete: 'off', role: 'combobox', 'aria-controls': 'choices', 'aria-expanded': 'true' })
  const choiceBox = h('div', { id: 'choices', class: 'choices', role: 'listbox', 'aria-label': t('pick.title'), 'data-testid': 'choices' })
  const problemBox = h('div')
  let flat: Choice[] = []

  const pick = async (choice: Choice | undefined) => {
    if (!choice || busy) return
    busy = true
    choiceBox.setAttribute('aria-busy', 'true')
    try {
      const sending = capture ? { capture: wish } : {}
      const view =
        choice.kind === 'new'
          ? await send<View>({ type: 'createList', name: choice.name ?? '', target, ...sending })
          : await send<View>({ type: 'save', target, listId: choice.list!.id, ...sending })
      show(view)
    } catch (error) {
      busy = false
      choiceBox.removeAttribute('aria-busy')
      problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic')))
    }
  }

  const option = (choice: Choice, at: number): HTMLElement => {
    const selected = at === active
    if (choice.kind === 'new')
      return h('div', { id: `choice-${at}`, role: 'option', class: `choice${selected ? ' on' : ''}`, 'aria-selected': String(selected), 'data-testid': 'new-list', onclick: () => void pick(choice) }, h('span', { class: 'plus-mark', 'aria-hidden': 'true' }, '+'), h('span', { class: 'cut' }, t('pick.newList', { name: choice.name ?? '' })))
    const row = choice.list!
    const swatch = h('span', { class: 'swatch', 'aria-hidden': 'true' })
    swatch.style.background = listColor(row.color, row.inbox)
    const side = row.inbox ? h('span', { class: 'chip' }, t('pick.fixed')) : row.owner ? h('span', { class: 'muted small cut owner' }, t('pick.from', { name: row.owner })) : null
    return h(
      'div',
      { id: `choice-${at}`, role: 'option', class: `choice${selected ? ' on' : ''}`, 'aria-selected': String(selected), 'data-testid': 'choice', 'data-list': row.id, onclick: () => void pick(choice) },
      swatch,
      h('span', { class: 'cut name' }, listDisplayName(row)),
      side,
      selected ? h('kbd', { class: 'enter' }, 'Enter') : null,
    )
  }

  const draw = () => {
    const found = choices(lists, recent, search.value)
    flat = [...found.recent, ...found.all, ...(found.fresh ? [found.fresh] : [])]
    if (active >= flat.length) active = Math.max(0, flat.length - 1)
    const parts: HTMLElement[] = []
    let at = 0
    if (found.recent.length) parts.push(h('div', { class: 'group', role: 'presentation' }, t('pick.recent')), ...found.recent.map((choice) => option(choice, at++)))
    if (found.all.length) parts.push(h('div', { class: 'group', role: 'presentation' }, t('pick.all')), ...found.all.map((choice) => option(choice, at++)))
    if (!found.recent.length && !found.all.length && search.value.trim()) parts.push(h('p', { class: 'small muted', 'data-testid': 'no-match' }, t('pick.noMatch', { text: search.value.trim() })))
    if (found.fresh) parts.push(option(found.fresh, at++))
    choiceBox.replaceChildren(...parts)
    search.setAttribute('aria-activedescendant', flat.length ? `choice-${active}` : '')
    drawCapture()
    choiceBox.querySelector('.on')?.scrollIntoView?.({ block: 'nearest' })
  }

  search.addEventListener('input', () => {
    active = 0
    draw()
  })
  search.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      active = Math.min(flat.length - 1, active + 1)
      draw()
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      active = Math.max(0, active - 1)
      draw()
    } else if (event.key === 'Enter') {
      event.preventDefault()
      void pick(flat[active])
    }
  })
  draw()
  paint(
    h(
      'main',
      { class: 'card pick', 'data-view': 'pick' },
      h('h1', {}, t('pick.title')),
      h('p', { class: 'small muted cut' }, target.title || hostOf(target.url)),
      search,
      box ? h('label', { class: 'check', for: 'capture-box' }, box, h('span', {}, t('capture.send'))) : null,
      captureHint,
      choiceBox,
      h('p', { class: 'small muted' }, t('pick.readOnly')),
      problemBox,
      h('div', { class: 'foot small muted' }, h('span', {}, t('pick.keys')), h('span', { class: 'grow' }), pickKey ? keycaps(pickKey) : null),
    ),
  )
}

// --- All tabs of the window (MARK-25) -----------------------------------------------------------------------------

/** The most tabs saved at once (EC-3); the background's ``TABS_MOST``, kept here so the popup does not load it. */
const TABS_MOST = 100

/** "Alle Tabs speichern …" (AC-1): asks for the right to read the tabs inside the click, only now that it is needed. */
function allTabsButton(before: () => Promise<unknown> = async () => undefined): HTMLElement {
  return h('button', { type: 'button', class: 'link all-tabs', 'data-testid': 'all-tabs', onclick: () => startAllTabs(before) }, t('tabs.open'))
}

function startAllTabs(before: () => Promise<unknown> = async () => undefined): void {
  // Synchronous up to the request: the browser only asks inside the click.
  const asked = api().permissions.request({ permissions: ['tabs'] })
  void asked
    .then(async (granted) => {
      await before()
      if (!granted) return showTabsDenied()
      const tabs = await api().tabs.query({ currentWindow: true })
      show(await send<View>({ type: 'tabs', tabs: tabs.map((tab) => ({ id: tab.id, url: tab.url, title: tab.title })) }))
    })
    .catch((error: unknown) => showProblem(error instanceof Error ? error.message : t('problem.generic')))
}

/** AC-4: without the right nothing can be read, and the popup says so. */
function showTabsDenied(): void {
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'tabs-denied' },
      header(),
      h('h1', {}, t('tabs.title')),
      problemLine(t('tabs.denied')),
      h('div', { class: 'row' }, h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'tabs-again', onclick: () => startAllTabs() }, t('tabs.again'))),
    ),
  )
}

function tabCountText(count: number): string {
  return count === 1 ? t('tabs.count_one') : t('tabs.count_other', { count })
}

function showTabs(pages: TabPage[], lists: ListRow[], recent: number[]): void {
  const taken = Math.min(pages.length, TABS_MOST)
  let chosen: Choice | undefined
  let busy = false
  const search = h('input', { class: 'field search', type: 'search', placeholder: t('pick.search'), 'aria-label': t('pick.search'), 'data-testid': 'tabs-search', autocomplete: 'off' })
  const box = h('div', { class: 'choices', role: 'listbox', 'aria-label': t('pick.title'), 'data-testid': 'tabs-choices' })
  const problemBox = h('div')
  const button = h('button', { type: 'button', class: 'btn primary wide', 'data-testid': 'tabs-save', 'data-autofocus': true }, taken === 1 ? t('tabs.save_one') : t('tabs.save_other', { count: taken }))
  button.disabled = !taken

  const same = (one: Choice | undefined, other: Choice) => !!one && one.kind === other.kind && (one.kind === 'new' ? one.name === other.name : one.list?.id === other.list?.id)

  const option = (choice: Choice): HTMLElement => {
    const selected = same(chosen, choice)
    const select = () => {
      chosen = choice
      draw()
    }
    if (choice.kind === 'new')
      return h('div', { role: 'option', class: `choice${selected ? ' on' : ''}`, 'aria-selected': String(selected), 'data-testid': 'tabs-new-list', onclick: select }, h('span', { class: 'plus-mark', 'aria-hidden': 'true' }, '+'), h('span', { class: 'cut' }, t('pick.newList', { name: choice.name ?? '' })))
    const row = choice.list!
    const swatch = h('span', { class: 'swatch', 'aria-hidden': 'true' })
    swatch.style.background = listColor(row.color, row.inbox)
    return h(
      'div',
      { role: 'option', class: `choice${selected ? ' on' : ''}`, 'aria-selected': String(selected), 'data-testid': 'tabs-choice', 'data-list': row.id, onclick: select },
      swatch,
      h('span', { class: 'cut name' }, listDisplayName(row)),
      row.inbox ? h('span', { class: 'chip' }, t('pick.fixed')) : row.owner ? h('span', { class: 'muted small cut owner' }, t('pick.from', { name: row.owner })) : null,
    )
  }

  const draw = () => {
    const found = choices(lists, recent, search.value)
    const flat = [...found.recent, ...found.all, ...(found.fresh ? [found.fresh] : [])]
    // What the search hides is no longer chosen: the first list shown, else the new one.
    if (!chosen || !flat.some((each) => same(chosen, each))) chosen = flat.find((each) => each.kind === 'list') ?? found.fresh ?? undefined
    const parts: HTMLElement[] = []
    if (found.recent.length) parts.push(h('div', { class: 'group', role: 'presentation' }, t('pick.recent')), ...found.recent.map(option))
    if (found.all.length) parts.push(h('div', { class: 'group', role: 'presentation' }, t('pick.all')), ...found.all.map(option))
    if (!found.recent.length && !found.all.length && search.value.trim()) parts.push(h('p', { class: 'small muted' }, t('pick.noMatch', { text: search.value.trim() })))
    if (found.fresh) parts.push(option(found.fresh))
    box.replaceChildren(...parts)
    button.disabled = !taken || !chosen || busy
  }

  const save = async () => {
    if (busy || !chosen || !taken) return
    busy = true
    button.disabled = true
    problemBox.replaceChildren()
    try {
      const view = chosen.kind === 'new' ? await send<View>({ type: 'createListTabs', name: chosen.name ?? '', pages }) : await send<View>({ type: 'saveTabs', pages, listId: chosen.list!.id })
      show(view)
    } catch (error) {
      busy = false
      draw()
      problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic')))
    }
  }
  button.addEventListener('click', () => void save())
  search.addEventListener('input', draw)
  search.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      void save()
    }
  })
  draw()
  paint(
    h(
      'main',
      { class: 'card pick', 'data-view': 'tabs' },
      h('h1', {}, t('tabs.title')),
      pages.length ? h('p', { class: 'small muted', 'data-testid': 'tabs-count' }, tabCountText(pages.length)) : h('p', { class: 'problem', role: 'status', 'data-testid': 'tabs-none' }, t('tabs.none')),
      pages.length > TABS_MOST ? h('p', { class: 'small', 'data-testid': 'tabs-most' }, t('tabs.most', { count: TABS_MOST })) : null,
      search,
      box,
      problemBox,
      button,
    ),
  )
}

function showTabsDone(result: TabsResult): void {
  const list = listDisplayName({ name: result.list.name, inbox: result.list.inbox })
  const reasons = (code: string) => t(code === 'not_web_address' ? 'problem.notWeb' : 'tabs.notSaved')
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'tabs-done' },
      h(
        'div',
        { class: 'saved-head' },
        h('span', { class: 'ok-badge', 'aria-hidden': 'true' }, svg('0 0 24 24', [{ d: 'M5 12l5 5 9-10', stroke: 'currentColor', width: 3 }], 13)),
        h('span', { class: 'saved-in cut' }, t('tabs.doneIn', { list })),
      ),
      h('p', { class: 'text', role: 'status', 'data-testid': 'tabs-result' }, t('tabs.done', { saved: result.saved, already: result.already })),
      result.failed.length
        ? h(
            'section',
            { 'data-testid': 'tabs-failed' },
            h('div', { class: 'group' }, t('tabs.failed', { count: result.failed.length })),
            h('ul', { class: 'queue' }, ...result.failed.map((row) => h('li', { class: 'cut' }, `${row.title || hostOf(row.url)} · ${reasons(row.reason)}`))),
          )
        : null,
      h('div', { class: 'foot' }, h('span', { class: 'grow' }), h('button', { type: 'button', class: 'btn primary', 'data-testid': 'done', 'data-autofocus': true, onclick: close }, t('saved.done'))),
    ),
  )
}

// --- Feeds of the page (MARK-30 AC-7) ---------------------------------------------------------------------------

/** "Feed dieser Seite abonnieren …", once the page turns out to name a feed (in the demo: always, its example). */
function feedSlot(before: () => Promise<unknown> = async () => undefined): HTMLElement {
  const slot = h('div', { class: 'feed-slot' })
  if (openTab === undefined && !demo) return slot
  void send<PageFeed[]>({ type: 'pageFeeds', tabId: openTab })
    .then((feeds) => {
      if (!feeds.length) return
      slot.replaceChildren(
        h('button', { type: 'button', class: 'link all-tabs', 'data-testid': 'feed-offer', onclick: () => void before().then(() => showFeed(feeds)) }, t('feed.offer')),
      )
    })
    .catch(() => undefined)
  return slot
}

const FEED_EVERY = [1, 6, 24]

async function showFeed(feeds: PageFeed[]): Promise<void> {
  flushEdits = async () => undefined
  let chosen = feeds[0]
  let checked: FeedFound | null = null
  let known: { lists: ListRow[]; recent: number[] }
  try {
    known = await send<{ lists: ListRow[]; recent: number[] }>({ type: 'feedLists' })
  } catch (error) {
    return showProblem(error instanceof Error ? error.message : t('problem.generic'))
  }
  const { lists, recent } = known
  const inbox = lists.find((row) => row.inbox)
  const first = recent.find((id) => lists.some((row) => row.id === id)) ?? inbox?.id ?? lists[0]?.id
  const found = h('p', { class: 'note', role: 'status', 'data-testid': 'feed-found' }, t('feed.checking'))
  const problemBox = h('div', {})
  const name = h('input', { id: 'feed-name', class: 'field', maxlength: 200, 'data-testid': 'feed-name' }) as HTMLInputElement
  const listChoice = h(
    'select',
    { id: 'feed-list', class: 'field', 'data-testid': 'feed-list' },
    ...lists.map((row) => h('option', { value: row.id, selected: row.id === first }, listDisplayName(row) + (row.owner ? ` · ${t('pick.from', { name: row.owner })}` : ''))),
  ) as HTMLSelectElement
  const everyChoice = h(
    'select',
    { id: 'feed-every', class: 'field', 'data-testid': 'feed-every' },
    ...FEED_EVERY.map((hours) => h('option', { value: hours, selected: hours === 6 }, t(`feed.every${hours}`))),
  ) as HTMLSelectElement
  const subscribe = h('button', { type: 'submit', class: 'btn primary', 'data-testid': 'feed-subscribe', disabled: true }, t('feed.subscribe')) as HTMLButtonElement

  const check = () => {
    const asked = chosen
    checked = null
    subscribe.disabled = true
    found.textContent = t('feed.checking')
    problemBox.replaceChildren()
    send<FeedFound>({ type: 'checkFeed', url: asked.url })
      .then((answer) => {
        if (asked !== chosen) return
        checked = answer
        const title = answer.title || hostOf(answer.url)
        found.textContent = answer.count === 1 ? t('feed.found_one', { title }) : t('feed.found_other', { title, count: answer.count })
        if (!name.value.trim()) name.value = answer.title
        subscribe.disabled = lists.length === 0
      })
      .catch((error: unknown) => {
        if (asked !== chosen) return
        found.textContent = ''
        problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic')))
      })
  }

  const feedChoice =
    feeds.length > 1
      ? h(
          'select',
          {
            id: 'feed-choice',
            class: 'field',
            'data-testid': 'feed-choice',
            onchange: (event: Event) => {
              chosen = feeds[Number((event.target as HTMLSelectElement).value)]
              name.value = chosen.title
              check()
            },
          },
          ...feeds.map((feed, index) => h('option', { value: index }, feed.title || feed.url)),
        )
      : null
  name.value = chosen.title

  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'feed' },
      header(),
      h('h1', {}, t('feed.title')),
      feedChoice ? h('label', { class: 'label', for: 'feed-choice' }, t('feed.which')) : null,
      feedChoice,
      found,
      h(
        'form',
        {
          class: 'stack',
          onsubmit: (event: Event) => {
            event.preventDefault()
            if (!checked || subscribe.disabled) return
            subscribe.disabled = true
            problemBox.replaceChildren()
            send<Subscribed>({ type: 'subscribeFeed', url: checked.url, listId: Number(listChoice.value), every: Number(everyChoice.value), name: name.value.trim() })
              .then(showFeedDone)
              .catch((error: unknown) => {
                subscribe.disabled = false
                problemBox.replaceChildren(problemLine(error instanceof Error ? error.message : t('problem.generic')))
              })
          },
        },
        h('label', { class: 'label', for: 'feed-name' }, t('feed.name')),
        name,
        h('label', { class: 'label', for: 'feed-list' }, t('feed.list')),
        listChoice,
        h('label', { class: 'label', for: 'feed-every' }, t('feed.every')),
        everyChoice,
        h('p', { class: 'muted small' }, t('feed.first')),
        problemBox,
        h('div', { class: 'foot' }, h('span', { class: 'grow' }), h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'feed-cancel', onclick: close }, t('feed.cancel')), subscribe),
      ),
    ),
  )
  check()
}

function showFeedDone(done: Subscribed): void {
  const list = done.list ? listDisplayName(done.list) : ''
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'feed-done' },
      h(
        'div',
        { class: 'saved-head' },
        h('span', { class: 'ok-badge', 'aria-hidden': 'true' }, svg('0 0 24 24', [{ d: 'M5 12l5 5 9-10', stroke: 'currentColor', width: 3 }], 13)),
        h('span', { class: 'saved-in cut', 'data-testid': 'feed-done' }, t('feed.done', { name: done.name, list })),
      ),
      h('p', { class: 'muted small' }, t('feed.doneHint')),
      h('div', { class: 'foot' }, h('span', { class: 'grow' }), h('button', { type: 'button', class: 'btn primary', 'data-testid': 'done', 'data-autofocus': true, onclick: close }, t('saved.done'))),
    ),
  )
}

// --- Not answering, too old, a problem (EC-1, EC-14) -------------------------------------------------------------

function showOffline(server: string, list: string, queued: Queued[], problem = '', captureDropped = false): void {
  const shown = serverName(server)
  const sentence = t('offline.text', { server: '{{server}}', list: '{{list}}' })
  const pieces = sentence.split(/(\{\{server\}\}|\{\{list\}\})/).map((part) => (part === '{{server}}' ? h('strong', {}, shown) : part === '{{list}}' ? h('strong', {}, list) : part))
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'offline' },
      header(pill(t('offline.title'), 'warn')),
      h('p', { class: 'text' }, ...pieces),
      h('div', { class: 'group' }, t('offline.queued', { count: queued.length })),
      h('ul', { class: 'queue', 'data-testid': 'queue' }, ...queued.map((item) => h('li', { class: 'cut' }, `${item.title || hostOf(item.url)} · ${hostOf(item.url)}`))),
      captureDropped ? h('p', { class: 'note warn', 'data-testid': 'capture-not-queued' }, t('capture.notQueued')) : null,
      problem ? problemLine(problem) : null,
      h(
        'div',
        { class: 'row' },
        h(
          'button',
          {
            type: 'button',
            class: 'btn primary',
            'data-testid': 'retry',
            'data-autofocus': true,
            onclick: () =>
              void send<Queued[]>({ type: 'retry' }).then((left) => {
                if (!left.length) window.close()
                else showOffline(server, list, left, t('offline.still'))
              }),
          },
          t('offline.retry'),
        ),
        h('button', { type: 'button', class: 'btn quiet', 'data-testid': 'discard', onclick: () => void send({ type: 'discard' }).then(() => window.close()) }, t('offline.discard')),
      ),
      h('p', { class: 'small muted' }, t('offline.hint')),
    ),
  )
}

function showOld(which: 'server' | 'extension', server: string): void {
  paint(
    h(
      'main',
      { class: 'card', 'data-view': 'old' },
      header(pill(t(which === 'server' ? 'old.serverShort' : 'old.extensionShort'), 'warn')),
      h('p', { class: 'text', 'data-testid': 'old' }, which === 'server' ? t('old.server', { server: server.replace(/^https?:\/\//, '') }) : t('old.extension')),
    ),
  )
}

function showProblem(text: string): void {
  paint(h('main', { class: 'card', 'data-view': 'problem' }, header(), problemLine(text), demo ? null : h('button', { type: 'button', class: 'btn quiet', onclick: () => void send({ type: 'openNexmark' }).then(() => window.close()) }, t('blocked.open'))))
}

let pickKey = ''

export function show(view: View): void {
  flushEdits = async () => undefined
  switch (view.view) {
    case 'setup':
      return showSetup(view.server, view.problem)
    case 'ended':
      return showEnded(view.server, view.queued)
    case 'connected':
      pickKey = view.info.pickKey
      return showConnected(view.info, view.blocked)
    case 'saved':
      return showSaved(view.answer, view.lists, view.tabId, view.capture)
    case 'pick':
      return showPick(view.target, view.lists, view.recent, pickKey, view.capture)
    case 'offline':
      return showOffline(view.server, view.list, view.queued, '', view.captureDropped)
    case 'old':
      return showOld(view.which, view.server)
    case 'problem':
      return showProblem(view.text)
    case 'tabs':
      return showTabs(view.pages, view.lists, view.recent)
    case 'tabsDone':
      return showTabsDone(view.result)
  }
}

export async function start(element: HTMLElement): Promise<void> {
  root = element
  demo = !!(await api().storage.local.get('demo').catch(() => ({} as Record<string, unknown>))).demo
  document.documentElement.lang = t('lang')
  document.title = 'nexmark'
  paint(h('main', { class: 'card', 'data-view': 'loading' }, header(), h('p', { class: 'muted' }, t('saved.saving'))))
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') close()
  })
  window.addEventListener('pagehide', () => void flushEdits())
  const ownWindow = new URLSearchParams(location.search).get('window') === '1'
  const tab: Tab | undefined = ownWindow ? undefined : (await api().tabs.query({ active: true, currentWindow: true }).catch(() => []))[0]
  openTab = tab?.id
  const commands = await api().commands.getAll().catch(() => [])
  pickKey = commands.find((each) => each.name === 'pick-list')?.shortcut ?? ''
  try {
    show(await send<View>({ type: 'open', tab: tab ? { id: tab.id, url: tab.url, title: tab.title } : undefined }))
  } catch (error) {
    showProblem(error instanceof Error ? error.message : t('problem.generic'))
  }
}

if (typeof document !== 'undefined' && document.getElementById('app') && !(globalThis as { __nexmarkTest?: boolean }).__nexmarkTest) {
  void start(document.getElementById('app')!)
}
