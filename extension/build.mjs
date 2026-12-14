// Builds the browser extension (MARK-13) for Chromium browsers (Chrome, Edge, Brave) and Firefox from one code:
// bundles the sources with esbuild, writes the browser's _locales from nexmark's own texts (section "extension" of
// frontend/src/i18n/{de,en}.json), adds what each browser wants in its manifest, and packs one ZIP per browser into
// dist/. Run: node extension/build.mjs (esbuild comes from frontend/node_modules).
import { createRequire } from 'node:module'
import { copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { deflateRawSync } from 'node:zlib'

const here = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(here, '..', 'frontend', 'package.json'))
// Loaded when building only: the tests read the manifest and the messages without it.
const esbuild = () => require('esbuild')

const LANGUAGES = ['en', 'de']
const GECKO_ID = '{3f2f41ca-a566-4219-a24e-5bdaa3d0626d}'
const base = JSON.parse(readFileSync(join(here, 'manifest.json'), 'utf8'))

function flat(tree, prefix = '') {
  const out = {}
  for (const [key, value] of Object.entries(tree)) {
    if (value && typeof value === 'object') Object.assign(out, flat(value, `${prefix}${key}.`))
    else out[prefix + key] = String(value)
  }
  return out
}

/** nexmark's texts as the browser's messages: "popup.title" becomes "popup_title"; "$" is written "$$". */
export function messagesOf(language) {
  const all = JSON.parse(readFileSync(join(here, '..', 'frontend', 'src', 'i18n', `${language}.json`), 'utf8'))
  const texts = flat(all.extension ?? {})
  const out = {}
  for (const [key, message] of Object.entries(texts)) out[key.replace(/\./g, '_')] = { message: message.replace(/\$/g, '$$$$') }
  return out
}

export function manifestFor(target) {
  const manifest = structuredClone(base)
  if (target === 'chromium') {
    manifest.background = { service_worker: 'background.js', type: 'module' }
    manifest.minimum_chrome_version = '127'
  } else {
    manifest.background = { scripts: ['background.js'], type: 'module' }
    manifest.browser_specific_settings = {
      gecko: { id: GECKO_ID, strict_min_version: '128.0', data_collection_permissions: { required: ['none'] } },
    }
  }
  return manifest
}

// --- A small ZIP writer (stored names, deflated data) ------------------------------------------------------------
const CRC = new Uint32Array(256).map((_, n) => {
  let c = n
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
  return c >>> 0
})
function crc32(buffer) {
  let c = 0xffffffff
  for (const byte of buffer) c = CRC[(c ^ byte) & 0xff] ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}
function files(folder) {
  const out = []
  for (const name of readdirSync(folder).sort()) {
    const path = join(folder, name)
    if (statSync(path).isDirectory()) out.push(...files(path))
    else out.push(path)
  }
  return out
}
export function zip(folder, target) {
  const locals = []
  const centrals = []
  let offset = 0
  // A fixed time (1.1.2026) so the same sources give the same ZIP.
  const time = 0
  const date = ((2026 - 1980) << 9) | (1 << 5) | 1
  for (const path of files(folder)) {
    const name = Buffer.from(relative(folder, path).split('\\').join('/'))
    const data = readFileSync(path)
    const packed = deflateRawSync(data, { level: 9 })
    const crc = crc32(data)
    const local = Buffer.alloc(30)
    local.writeUInt32LE(0x04034b50, 0)
    local.writeUInt16LE(20, 4)
    local.writeUInt16LE(0x0800, 6)
    local.writeUInt16LE(8, 8)
    local.writeUInt16LE(time, 10)
    local.writeUInt16LE(date, 12)
    local.writeUInt32LE(crc, 14)
    local.writeUInt32LE(packed.length, 18)
    local.writeUInt32LE(data.length, 22)
    local.writeUInt16LE(name.length, 26)
    locals.push(local, name, packed)
    const central = Buffer.alloc(46)
    central.writeUInt32LE(0x02014b50, 0)
    central.writeUInt16LE(20, 4)
    central.writeUInt16LE(20, 6)
    central.writeUInt16LE(0x0800, 8)
    central.writeUInt16LE(8, 10)
    central.writeUInt16LE(time, 12)
    central.writeUInt16LE(date, 14)
    central.writeUInt32LE(crc, 16)
    central.writeUInt32LE(packed.length, 20)
    central.writeUInt32LE(data.length, 24)
    central.writeUInt16LE(name.length, 28)
    central.writeUInt32LE((0o100644 * 65536) >>> 0, 38)
    central.writeUInt32LE(offset, 42)
    centrals.push(central, name)
    offset += local.length + name.length + packed.length
  }
  const centralSize = centrals.reduce((sum, part) => sum + part.length, 0)
  const end = Buffer.alloc(22)
  end.writeUInt32LE(0x06054b50, 0)
  end.writeUInt16LE(centrals.length / 2, 8)
  end.writeUInt16LE(centrals.length / 2, 10)
  end.writeUInt32LE(centralSize, 12)
  end.writeUInt32LE(offset, 16)
  writeFileSync(target, Buffer.concat([...locals, ...centrals, end]))
}

async function build(target) {
  const out = join(here, 'dist', target)
  rmSync(out, { recursive: true, force: true })
  mkdirSync(join(out, 'icons'), { recursive: true })
  const browsers = target === 'chromium' ? ['chrome127'] : ['firefox128']
  const common = { bundle: true, minify: false, sourcemap: false, target: browsers, legalComments: 'none', logLevel: 'warning' }
  await esbuild().build({ ...common, entryPoints: [join(here, 'src', 'background.ts'), join(here, 'src', 'popup.ts'), join(here, 'src', 'area.ts')], outdir: out, format: 'esm' })
  await esbuild().build({ ...common, entryPoints: [join(here, 'src', 'picker.ts'), join(here, 'src', 'bridge.ts')], outdir: out, format: 'iife' })
  for (const name of ['popup.html', 'popup.css', 'area.html', 'area.css']) copyFileSync(join(here, 'src', name), join(out, name))
  for (const name of readdirSync(join(here, 'icons'))) if (name.endsWith('.png')) copyFileSync(join(here, 'icons', name), join(out, 'icons', name))
  for (const language of LANGUAGES) {
    mkdirSync(join(out, '_locales', language), { recursive: true })
    writeFileSync(join(out, '_locales', language, 'messages.json'), JSON.stringify(messagesOf(language), null, 1) + '\n')
  }
  writeFileSync(join(out, 'manifest.json'), JSON.stringify(manifestFor(target), null, 2) + '\n')
  const archive = join(here, 'dist', `nexmark-${target}-${base.version}.zip`)
  zip(out, archive)
  console.log(`${target}: ${relative(join(here, '..'), archive)}`)
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  for (const target of process.argv.slice(2).length ? process.argv.slice(2) : ['chromium', 'firefox']) await build(target)
}
