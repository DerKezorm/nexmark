/**
 * The cards of the AI tools (MARK-17) in nexmark's places: "KI-Werkzeuge (MCP)" under Mein Konto › Verbindungen (the
 * spec's "KI-Zugang": MCP keys made by hand and programs connected by OAuth, each with "Rechte je Werkzeug", and the
 * requests waiting for the account's yes) and "Schnittstellen" under Server › Verbindungen with the checkbox
 * "MCP-Zugang" and below it the operator's settings of the module mcp. The cards come from the modules schluessel and
 * mcp; nexmark hands them its client, its words for its tools and the reader's own time.
 *
 * The key module asks every app for the switch "API" too; nexmark has no API keys, so the card "Schnittstellen" is
 * given its answers without it and shows only "MCP-Zugang" (no checkbox that does nothing).
 */
import { useTranslation } from 'react-i18next'

import { formatMoment } from '../vendor/nexui'
import { McpOperatorSettings, PendingRequests, ToolRights } from '../vendor/nexmcp'
import { InterfacesCard as SharedInterfaces, ToolsCard as SharedToolsCard } from '../vendor/nexschluessel'
import type { KeyRequest } from '../vendor/nexschluessel/schluessel'
import { keyRequest, mcpRequest, useMcpWords } from './words'

/** A moment in the one form of all nex apps (ui 1.1.2), in the reader's own time. */
const when = (iso: string, language: string) => formatMoment(iso, language)

/** The answers of `…/interfaces` without the switch "API" nexmark does not have. */
const withoutApi: KeyRequest = async <T,>(path: string, init: Parameters<KeyRequest>[1] = {}) => {
  const answer = await keyRequest<T>(path, init)
  if (path.endsWith('/interfaces') && answer && typeof answer === 'object') {
    const { api: _api, ...rest } = answer as Record<string, unknown>
    return rest as T
  }
  return answer
}

/** "KI-Werkzeuge (MCP)": programs and MCP keys, their rights per tool, the requests waiting. */
export function ToolsCard() {
  const { i18n } = useTranslation()
  const words = useMcpWords()
  return (
    <SharedToolsCard
      request={keyRequest}
      words={words.keys}
      language={i18n.language}
      when={when}
      extra={(key) => <ToolRights request={mcpRequest} keyId={key.id} words={words.tools} language={i18n.language} />}
    >
      <PendingRequests request={mcpRequest} words={words.tools} language={i18n.language} when={when} viewHref={(entry) => `/mcp/requests/${entry.id}`} />
    </SharedToolsCard>
  )
}

/** "Schnittstellen" with "MCP-Zugang" (MARK-17 AC-13, MARK-18 AC-15). */
export function InterfacesCard() {
  const { i18n } = useTranslation()
  const words = useMcpWords()
  return (
    <SharedInterfaces
      request={withoutApi}
      language={i18n.language}
      after={{ mcp: <McpOperatorSettings request={mcpRequest} words={words.tools} language={i18n.language} /> }}
    />
  )
}
