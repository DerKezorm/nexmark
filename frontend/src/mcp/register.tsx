/**
 * Docks the AI tools (MARK-17) into nexmark: the card "KI-Werkzeuge (MCP)" under Mein Konto › Verbindungen in place
 * of "Kommt bald" (the spec's "KI-Zugang", B6), "Schnittstellen" with "MCP-Zugang" under Server › Verbindungen (B39),
 * the page of a request, the consent page of a program that connects, and the bar of waiting requests over every page.
 */
import { addSettingsCard, FEATURE_ROUTES, PLAIN_ROUTES, SHELL_BANNERS } from '../extensions'
import { InterfacesCard, ToolsCard } from './cards'
import { McpConsentPage, McpRequestPage } from './pages'
import { WaitingBar } from './WaitingBar'

let done = false

function registerMcp(): void {
  if (done) return
  done = true
  addSettingsCard('connections', { key: 'ai-tools', render: () => <ToolsCard /> })
  addSettingsCard('server-connections', { key: 'interfaces', render: () => <InterfacesCard /> })
  FEATURE_ROUTES.push({ path: 'mcp/requests/:id', element: <McpRequestPage /> })
  PLAIN_ROUTES.push({ path: 'oauth/authorize', element: <McpConsentPage /> })
  SHELL_BANNERS.push({ key: 'mcp-waiting', render: () => <WaitingBar /> })
}

registerMcp()
