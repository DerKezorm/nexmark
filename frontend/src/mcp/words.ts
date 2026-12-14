/**
 * What nexmark hands the parts of the shared modules mcp and schluessel: its client for their routes and its words for
 * its AI tools (in the order of `backend/app/services/mcp_tools.py`).
 */
import { useTranslation } from 'react-i18next'

import { api, ApiError } from '../api/client'
import type { McpRequest, McpWords } from '../vendor/nexmcp'
import type { AppWords, KeyRequest } from '../vendor/nexschluessel/schluessel'

/** nexmark's client with a refusal as the modules read it: its code and values under `detail` (`key_code`, `max`). */
async function asked<T>(work: Promise<T>): Promise<T> {
  try {
    return await work
  } catch (error) {
    if (error instanceof ApiError) throw Object.assign(error, { detail: { ...error.values, code: error.code } })
    throw error
  }
}

export const mcpRequest: McpRequest = <T,>(path: string, init: Parameters<McpRequest>[1] = {}) => asked(api<T>(path, init))

export const keyRequest: KeyRequest = <T,>(path: string, init: Parameters<KeyRequest>[1] = {}) => asked(api<T>(path, init))

/** The tools of `backend/app/services/mcp_tools.py`, in its order. */
export const TOOL_NAMES: readonly string[] = [
  'list_lists', 'list_entries', 'read_entry', 'list_changes', 'search',
  'save_entry', 'update_entry', 'move_entry', 'copy_entry', 'set_watcher', 'create_list', 'trash_entry',
]

export function useMcpWords(): { tools: McpWords; keys: AppWords } {
  const { t } = useTranslation()
  return {
    tools: { tools: Object.fromEntries(TOOL_NAMES.map((name) => [name, t(`mcp.tools.${name}`)])) },
    keys: {},
  }
}
