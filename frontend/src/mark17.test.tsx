// @vitest-environment jsdom
/**
 * MARK-17 KI-Zugang as the pages show it: the card "KI-Werkzeuge (MCP)" under Mein Konto › Verbindungen instead of
 * "Kommt bald" (AC-1), "Schnittstellen" with only "MCP-Zugang" under Server › Verbindungen (AC-13), the bar of
 * requests waiting for a yes over every page and the page of one request (AC-12), and the origin of what a program
 * did on the entry and in the trash (AC-11). The cards themselves are the modules' (`nexschluessel.test.tsx`,
 * `nexmcp.test.tsx`); the server's side is `backend/tests/test_mark17.py`.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { makePage, type Page } from './lists/harness'
import './mcp/register'
import type { ToolRequest } from './vendor/nexmcp'
import type { KeyListing } from './vendor/nexschluessel/schluessel'

let page: Page
let waiting: ToolRequest[]
let switches: Record<string, boolean>
let decided: string[]

const listing: KeyListing = {
  app: 'nexmark',
  api: true,
  mcp: true,
  programs: true,
  api_path: '/api/v1',
  mcp_path: '/api/mcp',
  keys_wait: false,
  warn_days: 7,
  address: 'https://nexmark.example.com',
  kinds: [
    {
      id: 'mcp',
      prefix: 'nmk_',
      creatable: true,
      editable: true,
      rights: ['read', 'write'],
      default_right: 'read',
      options: [],
      areas: null,
      areas_required: false,
      expiry_days: null,
      default_days: null,
      default_days_by_right: {},
      max_keys: 20,
      count: 0,
      name_max: 100,
    },
  ],
  keys: [],
}

function request(id: number): ToolRequest {
  return {
    id,
    key_id: 3,
    key_name: 'Notebook',
    tool: 'save_entry',
    arguments: { url: 'https://shop.example.com/haus' },
    summary: 'Einen Link speichern: https://shop.example.com/haus',
    dangerous: false,
    status: 'waiting',
    created_at: '2026-12-12T13:41:00+00:00',
    expires_at: '2026-12-13T13:41:00+00:00',
    decided_at: null,
    decided_by: null,
    result: null,
  }
}

beforeEach(async () => {
  page = await makePage()
  waiting = []
  decided = []
  switches = { api: true, mcp: false }
  page.server.extra.unshift((method, path, body) => {
    if (path === '/api/connections/keys' && method === 'GET') return [200, listing]
    if (path === '/api/connections/interfaces' && method === 'GET') return [200, switches]
    if (path === '/api/connections/interfaces' && method === 'PUT') {
      switches = { ...switches, ...(body as Record<string, boolean>) }
      return [200, switches]
    }
    if (path === '/api/connections/mcp/admin' && method === 'GET')
      return [200, { programs: true, levels: ['read', 'write'], max_level: 'write', blocked_tools: [], tools: [] }]
    if (path === '/api/connections/mcp/requests' && method === 'GET') return [200, waiting]
    const one = path.match(/^\/api\/connections\/mcp\/requests\/(\d+)(\/approve|\/decline)?$/)
    if (one) {
      const found = waiting.find((entry) => entry.id === Number(one[1])) ?? request(Number(one[1]))
      if (!one[2]) return [200, found]
      decided.push(`${one[1]}${one[2]}`)
      waiting = waiting.filter((entry) => entry.id !== found.id)
      return [200, { ...found, status: one[2] === '/approve' ? 'done' : 'declined', decided_at: '2026-12-12T13:45:00+00:00', decided_by: 'tester' }]
    }
    return null
  })
})

afterEach(() => page.close())

function text(testId: string): string {
  return page.$(testId)?.textContent ?? ''
}

describe('MARK-17 KI-Zugang', () => {
  it('AC-1: Mein Konto › Verbindungen shows "KI-Werkzeuge (MCP)" instead of "Kommt bald"', async () => {
    await page.open('/settings/connections')
    expect(page.$('settings-coming')).toBeNull()
    expect(page.$('tools-card')).not.toBeNull()
    expect(page.server.calls.some((call) => call.path === '/api/connections/keys')).toBe(true)
  })

  it('AC-13: Server › Verbindungen has "Schnittstellen" with only "MCP-Zugang", a checkbox, off by default', async () => {
    page.server.role = 'operator'
    await page.open('/settings/server-connections')
    expect(page.$('settings-coming')).toBeNull()
    const box = page.$('interfaces-mcp') as HTMLInputElement
    expect(box).not.toBeNull()
    expect(box.type).toBe('checkbox')
    expect(box.checked).toBe(false)
    expect(page.$('interfaces-api')).toBeNull()
    expect(text('interfaces-card')).toContain('MCP-Zugang')
    await page.click(box)
    expect(page.server.calls.find((call) => call.method === 'PUT' && call.path === '/api/connections/interfaces')?.body).toEqual({ mcp: true })
    expect(page.$('mcp-operator')).not.toBeNull()
  })

  it('AC-13: a member sees no server area "Verbindungen"', async () => {
    await page.open('/settings/connections')
    expect(page.$('settings-nav-server-connections')).toBeNull()
  })

  it('AC-12: a waiting request shows in the bar over every page; "Erlauben" runs it and the bar goes', async () => {
    waiting = [request(7)]
    await page.open('/')
    expect(page.$('mcp-waiting')).not.toBeNull()
    expect(text('mcp-waiting')).toContain('Ein Programm wartet auf dein Ja')
    expect(text('request-program')).toBe('Notebook')
    expect(text('request-tool')).toContain('Link speichern')
    await page.click(page.$('request-approve'))
    expect(decided).toEqual(['7/approve'])
    expect(page.$('mcp-waiting')).toBeNull()
  })

  it('AC-12: without waiting requests there is no bar', async () => {
    await page.open('/')
    expect(page.$('mcp-waiting')).toBeNull()
  })

  it('AC-12: the page of one request, as the mail links it, allows or declines', async () => {
    waiting = [request(8)]
    await page.open('/mcp/requests/8')
    expect(page.$('request-page')).not.toBeNull()
    expect(text('request-page')).toContain('Notebook')
    await page.click(page.$('request-decline'))
    expect(decided).toEqual(['8/decline'])
  })

  it('AC-11: the entry names "<key> (MCP)" as who saved it and, after a yes, who allowed the change', async () => {
    const entry = page.entries.add({ url: 'https://shop.example.com/haus', listId: page.server.inbox.id, title: 'Ferienhaus' })
    Object.assign(entry, {
      added_via: { key: 'Notebook', approved_by: '', at: '2026-12-12T13:41:00+00:00' },
      changed_via: { key: 'Notebook', approved_by: 'Tester', at: '2026-12-12T14:00:00+00:00' },
    })
    await page.open(`/entries/${entry.id}`)
    expect(text('entry-added')).toContain('Notebook (MCP)')
    expect(text('entry-changed-via')).toContain('Notebook (MCP), erlaubt von Tester')
  })

  it('AC-11: the trash names the program that put an entry there', async () => {
    const entry = page.entries.add({ url: 'https://example.com/weg', listId: page.server.inbox.id, title: 'Weg' })
    Object.assign(entry, {
      deleted_at: new Date().toISOString(),
      deleted_by: { id: 1, name: 'Tester' },
      deleted_via: { key: 'Notebook', approved_by: '', at: new Date().toISOString() },
    })
    await page.open('/trash')
    expect(text('trash-entry')).toContain('gelöscht von Notebook (MCP)')
  })
})
