// Types of what build.mjs exports, for the tests.
export function messagesOf(language: string): Record<string, { message: string }>
export function manifestFor(target: 'chromium' | 'firefox'): Record<string, unknown> & {
  background: { service_worker?: string; scripts?: string[]; type: string }
  browser_specific_settings?: { gecko: { id: string; strict_min_version: string; data_collection_permissions: { required: string[] } } }
}
