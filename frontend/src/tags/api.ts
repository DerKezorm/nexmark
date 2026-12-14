/** The server's `/api/tags/…` for the page "Tags" (MARK-20), as `services/tag_admin.py` answers. */
import { api } from '../api/client'

export type TagRow = { name: string; count: number; read_only: number }
export type Done = { changed: number; kept: number; name?: string }

export const tagsApi = {
  overview: () => api<TagRow[]>('/api/tags/overview'),
  rename: (from: string, to: string, merge = false) => api<Done>('/api/tags/rename', { method: 'POST', body: { from, to, merge } }),
  merge: (from: string, to: string) => api<Done>('/api/tags/merge', { method: 'POST', body: { from, to } }),
  remove: (name: string) => api<Done>('/api/tags/delete', { method: 'POST', body: { name } }),
}
