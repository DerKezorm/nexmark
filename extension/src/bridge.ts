/**
 * Runs on the pages of the connected nexmark only (MARK-13 AC-20): tells the page that the extension is there, and
 * carries "Bereich auf dieser Seite wählen" from the watcher dialog to the background and the answer back.
 */
import { api } from './browser'

const ORIGIN = location.origin
document.documentElement.dataset.nexmarkExtension = '1'

window.addEventListener('message', (event: MessageEvent) => {
  if (event.source !== window || event.origin !== ORIGIN) return
  const data = event.data as { source?: string; type?: string; entryId?: unknown; tab?: unknown } | null
  if (!data || data.source !== 'nexmark-page' || data.type !== 'pick-area') return
  const entryId = Number(data.entryId)
  const tab = Number(data.tab)
  if (!Number.isInteger(entryId) || !Number.isInteger(tab)) return
  void api()
    .runtime.sendMessage({ type: 'pick-area', entryId, tab })
    .then((reply) => {
      const answer = reply as { ok?: boolean; value?: { ok?: boolean; problem?: string } } | undefined
      const ok = !!answer?.ok && !!answer.value?.ok
      window.postMessage({ source: 'nexmark-extension', type: 'pick-area-result', entryId, ok, problem: ok ? '' : (answer?.value?.problem ?? 'failed') }, ORIGIN)
    })
    .catch(() => window.postMessage({ source: 'nexmark-extension', type: 'pick-area-result', entryId, ok: false, problem: 'failed' }, ORIGIN))
})

api().runtime.onMessage.addListener((message) => {
  const data = message as { type?: string; entryId?: number } | null
  if (data?.type === 'nm-watched') window.postMessage({ source: 'nexmark-extension', type: 'watched', entryId: data.entryId }, ORIGIN)
  return false
})
