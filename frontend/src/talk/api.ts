/**
 * Votes and comments on the entries of shared lists (`backend/app/routers/talk.py`, MARK-11).
 */
import { api } from '../api/client'
import type { Sentence } from '../archive/api'
import type { EventKind } from '../changes/api'
import type { Person } from '../lists/api'

/** One person's vote: 1 "Dafür", -1 "Dagegen", 0 none. */
export type Vote = 1 | -1 | 0

/** The numbers on a row of a shared list (null in a list nobody else has, AC-11). */
export type Talk = { up: number; down: number; mine: Vote; comments: number }

/** The votes of an entry with who voted how; null stands for a former account (EC-3). */
export type Votes = { up: number; down: number; mine: Vote; up_people: (Person | null)[]; down_people: (Person | null)[] }

export type Comment = {
  type: 'comment'
  id: number
  author: Person | null
  text: string
  created_at: string
  edited_at: string | null
  mine: boolean
  may_edit: boolean
  may_delete: boolean
}

export type ChangeEvent = { type: 'event'; id: number; kind: EventKind; sentence: Sentence | null; created_at: string }

export type HistoryItem = Comment | ChangeEvent

export type TalkState = { shared: boolean; votes: Votes | null; items: HistoryItem[]; owner: boolean }

export type Mentionable = Person & { handle: string }

export const talkApi = {
  vote: (entryId: number, value: Vote) => api<Votes>(`/api/entries/${entryId}/vote`, { method: 'PUT', body: { value } }),
  load: (entryId: number) => api<TalkState>(`/api/entries/${entryId}/talk`),
  mentions: (entryId: number) => api<{ people: Mentionable[] }>(`/api/entries/${entryId}/mentions`),
  say: (entryId: number, text: string, key: string) => api<Comment>(`/api/entries/${entryId}/comments`, { method: 'POST', body: { text, key } }),
  change: (commentId: number, text: string) => api<Comment>(`/api/comments/${commentId}`, { method: 'PATCH', body: { text } }),
  remove: (commentId: number) => api<void>(`/api/comments/${commentId}`, { method: 'DELETE' }),
}
