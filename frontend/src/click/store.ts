/**
 * The account's choice what a click on an entry opens (MARK-34 AC-1), asked once per account (`GET /api/me/click`)
 * and kept for every view of entries; a change shows at once and goes to the server (`PUT`), a refusal puts it back.
 * Until the server answered, and when it cannot, the click opens the original page (what it always did).
 */
import { useEffect, useSyncExternalStore } from 'react'

import { api } from '../api/client'
import { onAccountChange } from '../state/account'
import { isClickChoice, type ClickChoice } from './target'

let choice: ClickChoice | null = null
let asked = false
const listeners = new Set<() => void>()

function set(value: ClickChoice | null): void {
  choice = value
  for (const listener of listeners) listener()
}

onAccountChange(() => {
  asked = false
  set(null)
})

function ask(): void {
  if (asked) return
  asked = true
  api<{ target?: unknown }>('/api/me/click').then(
    (answer) => {
      if (choice === null) set(isClickChoice(answer?.target) ? answer.target : 'original')
    },
    () => undefined,
  )
}

/** The account's choice; `original` until it is known. */
export function useClickChoice(): ClickChoice {
  const value = useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => choice,
  )
  useEffect(ask, [])
  return value ?? 'original'
}

/** Keeps a new choice for the account on every device: shown at once, put back when the server refuses it. */
export async function chooseClick(value: ClickChoice): Promise<void> {
  const before = choice
  set(value)
  try {
    const answer = await api<{ target: unknown }>('/api/me/click', { method: 'PUT', body: { target: value } })
    if (isClickChoice(answer?.target)) set(answer.target)
  } catch (failure) {
    set(before)
    throw failure
  }
}
