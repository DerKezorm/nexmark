/**
 * The bar "Bereich beobachten" (drawing E-Bereich, MARK-13 AC-6, AC-13, EC-17, EC-18): a page of the extension that
 * the area picker puts into a frame on the page. Here, out of the page's reach, are the picked block, the lists the
 * account may write into (with "von <Name>"), the kind, the threshold, the beat, "Anderen Bereich wählen", "Abbrechen"
 * and "Beobachten". The address carries only the number of the run (``area.html#<run>``); everything else comes from
 * the background. Names are shown only as text.
 */
import { api } from './browser'
import type { AreaBar } from './core'
import { h } from './dom'
import { t } from './i18n'
import type { Message, Reply } from './messages'
import type { WatchSpec } from './server'

type Kind = 'any' | 'price' | 'word'
type Ask = (message: Message) => Promise<unknown>

const askBackground: Ask = (message) => api().runtime.sendMessage(message)

async function ask<T>(send: Ask, message: Message): Promise<T> {
  const reply = (await send(message)) as Reply | undefined
  if (!reply || !reply.ok) throw new Error(reply && !reply.ok ? reply.problem : t('problem.generic'))
  return reply.value as T
}

/** Builds the bar for ``run`` into ``root`` (the frame's body; tests give their own element and ``send``). */
export async function startBar(run: string, root: HTMLElement, send: Ask = askBackground): Promise<void> {
  const end = (again = false) => void send({ type: 'areaEnd', run, again }).catch(() => undefined)
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      end()
    }
  })
  let data: AreaBar
  try {
    data = await ask<AreaBar>(send, { type: 'areaBar', run })
  } catch {
    end()
    return
  }
  const { config, pick, price } = data
  let kind: Kind = price ? 'price' : 'any'
  const area = { selector: pick.selector, name: (price ? t('area.priceBlock') : pick.name).slice(0, 60) }
  const shown = price ? price.text : pick.text.slice(0, 60)

  const listSelect = config.entryId === null
    ? h(
        'select',
        { 'aria-label': t('area.inList'), 'data-testid': 'area-list' },
        ...config.lists.map((row) => h('option', { value: row.id, selected: row.id === config.listId }, row.name + (row.owner ? ` · ${t('pick.from', { name: row.owner })}` : ''))),
      )
    : null
  const every = h('select', { 'data-testid': 'area-every' }, ...config.allowed.map((each) => h('option', { value: each, selected: each === config.every }, t(`every.${each}`))))
  const target = h('input', { type: 'number', min: 0, step: 'any', inputmode: 'decimal', 'data-testid': 'area-target' })
  const word = h('input', { type: 'text', maxlength: 100, placeholder: t('area.wordPlaceholder'), 'data-testid': 'area-word' })
  const problem = h('p', { class: 'problem', role: 'alert' })
  const priceRow = h('label', {}, t('area.atMost'), h('span', { class: 'money' }, target, h('span', { class: 'muted' }, t('area.currency'))))
  const wordRow = h('label', {}, t('area.word'), word)
  const show = () => {
    priceRow.style.display = kind === 'price' ? '' : 'none'
    wordRow.style.display = kind === 'word' ? '' : 'none'
  }
  const kindButtons = (['any', 'price', 'word'] as Kind[]).map((each) =>
    h(
      'button',
      {
        type: 'button',
        'aria-pressed': String(each === kind),
        'data-kind': each,
        onclick: () => {
          kind = each
          for (const button of kindButtons) button.setAttribute('aria-pressed', String(button.dataset.kind === kind))
          show()
        },
      },
      t(each === 'any' ? 'area.kindAny' : each === 'price' ? 'area.kindPrice' : 'area.kindWord'),
    ),
  )
  show()
  const watchButton = h('button', { type: 'button', class: 'btn primary', 'data-testid': 'area-watch' }, t('area.watch'))
  watchButton.addEventListener('click', () => {
    problem.textContent = ''
    const spec: WatchSpec = { kind: kind === 'word' ? 'word_appears' : kind, every: every.value, area }
    if (kind === 'price' && target.value.trim()) {
      const value = Number(target.value.replace(',', '.'))
      if (!Number.isFinite(value) || value < 0) {
        problem.textContent = t('area.targetBad')
        return
      }
      spec.price_when = 'below'
      spec.target = value
    }
    if (kind === 'word') {
      if (!word.value.trim()) {
        problem.textContent = t('area.wordNeeded')
        word.focus()
        return
      }
      spec.words = [word.value.trim()]
    }
    watchButton.disabled = true
    const listId = listSelect ? Number(listSelect.value) : config.listId
    ask<{ ok?: boolean; problem?: string }>(send, { type: 'areaWatch', run, listId, spec })
      .then((answer) => {
        if (answer?.ok) {
          bar.replaceChildren(h('p', { class: 'title', role: 'status', 'data-testid': 'area-done' }, t('area.done')))
          setTimeout(() => end(), 1600)
        } else {
          watchButton.disabled = false
          problem.textContent = answer?.problem ?? t('problem.generic')
        }
      })
      .catch((failed: Error) => {
        watchButton.disabled = false
        problem.textContent = failed.message || t('problem.generic')
      })
  })
  const bar = h(
    'div',
    { class: 'bar', role: 'dialog', 'aria-label': t('area.title'), 'data-testid': 'area-bar' },
    h('p', { class: 'title' }, t('area.title')),
    h(
      'div',
      { class: 'picked-line', 'data-testid': 'area-picked' },
      h('span', { class: 'cut' }, t('area.picked', { name: area.name, text: shown })),
      h('span', { class: 'muted' }, '·'),
      h('span', { class: 'muted' }, t('area.inList')),
      listSelect ?? h('strong', { class: 'cut' }, config.entryList ?? ''),
    ),
    h('button', { type: 'button', class: 'btn link', 'data-testid': 'area-again', onclick: () => end(true) }, t('area.again')),
    h('div', { class: 'row' }, h('span', { class: 'muted' }, t('area.kind')), h('span', { class: 'seg', role: 'group', 'aria-label': t('area.kind') }, ...kindButtons)),
    priceRow,
    wordRow,
    h('label', {}, t('area.every'), every),
    problem,
    h('div', { class: 'row end' }, h('button', { type: 'button', class: 'btn', 'data-testid': 'area-cancel', onclick: () => end() }, t('area.cancel')), watchButton),
  )
  root.replaceChildren(bar)
  // The frame on the page takes the bar's height.
  const tell = () => void send({ type: 'areaSize', run, height: Math.ceil(bar.getBoundingClientRect().height) + 2 }).catch(() => undefined)
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(tell).observe(bar)
  tell()
  ;(listSelect ?? kindButtons[0]).focus()
}

if (!(globalThis as { __nexmarkTest?: boolean }).__nexmarkTest) {
  const root = document.getElementById('bar')
  const run = location.hash.slice(1)
  if (root && /^[0-9a-f]{32}$/.test(run)) {
    document.documentElement.lang = t('lang')
    void startBar(run, root)
  }
}
