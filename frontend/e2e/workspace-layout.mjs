// Production assets + Chromium + synthetic API: no account, DB or remote service.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { extname, join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const chrome = process.argv[2]
if (!chrome) throw new Error('Usage: node frontend/e2e/workspace-layout.mjs <chromium executable>')
const dist = fileURLToPath(new URL('../dist/', import.meta.url))
const scratch = await mkdtemp(join(tmpdir(), 'oj-layout-'))
const host = '127.0.0.1'
const limits = { cpu_ms: 1000, wall_ms: 3000, memory_bytes: 67108864, output_bytes: 4096 }
const replies = {
  '/api/v1/languages': { items: [{
    language_key: 'python3', display_name: 'Python 3', enabled: true,
    environment_version: 'fixture', profile_version: '1', source_max_bytes: 65536, defaults: limits,
  }] },
  '/api/v1/problems/layout-demo': {
    id: '1', slug: 'layout-demo', title: '示例题：求和', difficulty: 'easy', tags: [],
    statement_md: Array(30).fill('给定两个整数，输出它们的和。').join('\n\n'),
    input_spec_md: '两个整数', output_spec_md: '两数之和', hint_md: null, checker: 'tokens',
    samples: [{ ordinal: 1, input: '2 3', output: '5', explanation: null }],
    limits, version: { id: '2', version_no: 1, published_at: '2026-12-01T00:00:00.000Z' },
    allowed_languages: ['python3'], visibility: 'public', context_info: null,
  },
}
const contentTypes = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2' }
const web = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname
  if (path.startsWith('/api/')) {
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    const value = replies[path]
    res.statusCode = value ? 200 : 401
    res.end(JSON.stringify(value || { code: 'AUTH_REQUIRED', message: '仅本地合成接口' }))
    return
  }
  const file = resolve(dist, path === '/' || path === '/problems/layout-demo' ? 'index.html' : '.' + path)
  if (!file.startsWith(resolve(dist) + sep)) { res.writeHead(404).end(); return }
  try {
    const data = await readFile(file)
    res.setHeader('Content-Type', contentTypes[extname(file)] ?? 'application/octet-stream')
    res.end(data)
  } catch { res.writeHead(404).end() }
})
web.listen(0, host)
await once(web, 'listening')
const page = `http://${host}:${web.address().port}/problems/layout-demo`
const proc = spawn(chrome, [
  '--headless', '--disable-gpu', '--disable-background-networking', '--disable-sync',
  '--no-first-run', '--remote-debugging-port=0', `--user-data-dir=${scratch}`, 'about:blank',
], { windowsHide: true, stdio: ['ignore', 'ignore', 'ignore'] })
let ws
try {
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms))
  let port
  for (let i = 0; i < 100 && !port; i++) {
    port = await readFile(join(scratch, 'DevToolsActivePort'), 'utf8').then(
      (body) => Number(body.split('\n')[0]), () => null,
    )
    if (!port) await sleep(100)
  }
  assert.ok(port, 'headless Chromium did not start')
  const tabs = await fetch(`http://${host}:${port}/json/list`).then((r) => r.json())
  ws = new WebSocket(tabs.find((tab) => tab.type === 'page').webSocketDebuggerUrl)
  await new Promise((ok, reject) => {
    ws.addEventListener('open', ok, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  let id = 0
  const pending = new Map()
  ws.addEventListener('message', ({ data }) => {
    const message = JSON.parse(data)
    pending.get(message.id)?.(message)
  })
  function send(method, params = {}) {
    const current = ++id
    return new Promise((ok, reject) => {
      const timeout = setTimeout(() => {
        pending.delete(current)
        reject(new Error('Chromium timeout: ' + method))
      }, 5000)
      pending.set(current, ({ result, error }) => {
        clearTimeout(timeout)
        pending.delete(current)
        if (error) reject(new Error(error.message))
        else ok(result)
      })
      ws.send(JSON.stringify({ id: current, method, params }))
    })
  }
  async function run(expression) {
    const answer = await send('Runtime.evaluate', { expression, returnByValue: true })
    if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.exception?.description ?? answer.exceptionDetails.text)
    return answer.result.value
  }
  async function ready(previous) {
    for (let i = 0; i < 100; i++) {
      const marker = await run("document.querySelector('.workspace-reading .problem-statement') && document.querySelector('.monaco-editor') ? performance.timeOrigin : null").catch(() => null)
      if (marker !== null && marker !== previous) return marker
      await sleep(100)
    }
    throw new Error('problem workspace not rendered')
  }
  async function size(width, height) {
    await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
  }
  let marker
  for (const width of [1440, 1920]) {
    await size(width, 900)
    await send('Page.navigate', { url: page })
    marker = await ready(marker)
    const boxes = await run(`(() => {
      const bounds = (s) => { const e = document.querySelector(s); return { x: e.offsetLeft, w: e.clientWidth, h: e.clientHeight, scroll: e.scrollHeight } }
      return { reading: bounds('.workspace-reading'), side: bounds('.workspace-side'), page: document.documentElement.scrollWidth }
    })()`)
    assert.equal(boxes.page, width)
    assert.ok(boxes.reading.w + boxes.side.w > width - 100)
    assert.ok(boxes.reading.scroll > boxes.reading.h, 'statement should scroll independently')
    assert.ok(boxes.side.w > 650)
    console.log(`PASS desktop ${width}px, widths ${boxes.reading.w}+${boxes.side.w}`)
  }
  const split = await run(`(() => {
    const box = document.querySelector('.workspace-resizer--columns').getBoundingClientRect()
    return { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2) }
  })()`)
  await run(`(() => {
    window.__layoutPointer = [];
    for (const type of ['pointerdown','pointermove','pointerup','gotpointercapture','lostpointercapture']) {
      document.addEventListener(type, (e) => window.__layoutPointer.push([type, e.target.className, e.clientX, e.clientY, e.button]), true)
    }
  })()`)
  await send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...split, button: 'none', buttons: 0 })
  await send('Input.dispatchMouseEvent', { type: 'mousePressed', ...split, button: 'left', buttons: 1, clickCount: 1 })
  await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: split.x + 140, y: split.y, button: 'none', buttons: 1 })
  await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: split.x + 140, y: split.y, button: 'left', buttons: 0, clickCount: 1 })
  const width = await run("Number(localStorage.getItem('oj:workspace-reading-width'))")
  assert.ok(width > 46 && width <= 68,
    `drag didn't persist; width=${width} at ${JSON.stringify(split)}, events=${JSON.stringify(await run('window.__layoutPointer'))}`)
  await send('Page.reload')
  marker = await ready(marker)
  assert.equal(await run(`Number(document.querySelector('.workspace-resizer--columns').getAttribute('aria-valuenow'))`), width)
  await run(`(() => { const e = document.querySelector('.theme-select'); e.value = 'dark'; e.dispatchEvent(new Event('change', { bubbles: true })) })()`)
  assert.equal(await run("document.documentElement.dataset.theme"), 'dark')
  await send('Page.reload')
  marker = await ready(marker)
  assert.equal(await run("document.documentElement.dataset.theme"), 'dark')
  console.log(`PASS pointer resize persisted at ${width}% and dark theme restored`)
  await size(390, 844)
  assert.equal(await run("window.innerWidth"), 390)
  assert.equal(
    await run("document.documentElement.scrollWidth"),
    await run("document.documentElement.clientWidth"),
    'the mobile layout must not scroll horizontally',
  )
  assert.equal(await run("getComputedStyle(document.querySelector('.workspace-reading')).display"), 'block')
  await run("document.querySelector('.workspace-mobile-controls button:nth-child(2)').click()")
  assert.notEqual(await run("getComputedStyle(document.querySelector('.workspace-editor')).display"), 'none')
  assert.equal(await run("getComputedStyle(document.querySelector('.workspace-reading')).display"), 'none')
  await run("document.querySelector('.workspace-mobile-controls button:nth-child(3)').click()")
  assert.notEqual(await run("getComputedStyle(document.querySelector('.workspace-result')).display"), 'none')
  assert.equal(await run("window.innerWidth"), 390)
  assert.equal(
    await run("document.documentElement.scrollWidth"),
    await run("document.documentElement.clientWidth"),
    'the mobile layout must not scroll horizontally',
  )
  console.log('PASS 390px mobile: statement, editor and result tabs without horizontal overflow')
} finally {
  ws?.close()
  if (proc.exitCode === null) {
    proc.kill()
    await Promise.race([once(proc, 'exit'), new Promise((done) => setTimeout(done, 2000))])
  }
  web.close()
  // Delete only this fresh isolated browser profile, never an existing browser directory.
  const disposable = resolve(scratch)
  if (disposable.startsWith(join(resolve(tmpdir()), 'oj-layout-'))) {
    await rm(disposable, { recursive: true, force: true, maxRetries: 2 }).catch(() => {})
  }
}
