/** The server's home page and pins (MARK-21), as `routers/home.py` answers. */
import { api } from '../api/client'
import type { Entry, ListBrief } from '../entries/api'

export type SectionKey = 'pinned' | 'changed' | 'recent' | `list:${number}`
export type Section = { key: SectionKey; items: Entry[]; total: number; list?: ListBrief }
export type HomePage = { layout: SectionKey[]; default: SectionKey[]; sections: Section[] }

export const FIXED: readonly SectionKey[] = ['pinned', 'changed', 'recent']

export const homeApi = {
  page: () => api<HomePage>('/api/home'),
  save: (sections: SectionKey[]) => api<HomePage>('/api/home/layout', { method: 'PUT', body: { sections } }),
  pin: (id: number) => api<{ pinned: boolean }>(`/api/entries/${id}/pin`, { method: 'PUT' }),
  unpin: (id: number) => api<{ pinned: boolean }>(`/api/entries/${id}/pin`, { method: 'DELETE' }),
}

export function listOf(key: SectionKey): number | null {
  return key.startsWith('list:') ? Number(key.slice(5)) : null
}
