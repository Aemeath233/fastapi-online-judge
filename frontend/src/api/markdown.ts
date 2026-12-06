/** V2 自由题面 Markdown 解析与渲染（markdown-it -> DOMPurify 双层安全清洗）。 */

import { katex } from '@mdit/plugin-katex'
import DOMPurify from 'dompurify'
import 'katex/dist/katex.min.css'
import MarkdownIt from 'markdown-it'

import type { ProblemDetail } from '@/api/problems'
import { attachmentName } from './attachments'

const mathOptions = { trust: false, throwOnError: false, maxExpand: 300, maxSize: 20 }
const md = new MarkdownIt({ html: true, linkify: true, breaks: true }).use(katex, mathOptions)
const solutionMarkdown = new MarkdownIt({ linkify: true, breaks: true }).use(katex, mathOptions)

const tableOpen = '<div class="markdown-table" tabindex="0" role="region" aria-label="表格"><table>'
for (const parser of [md, solutionMarkdown]) {
  parser.renderer.rules.table_open = () => tableOpen
  parser.renderer.rules.table_close = () => '</table></div>'
}

type Token = ReturnType<typeof md.parse>[number]
export type StatementSample = ProblemDetail['samples'][number]

const FENCE_RE = /^(input|output)([1-9][0-9]*)(?:\s+(.*))?$/
const DIRECTIVE_SCAN_RE = /::sample\[/
const DIRECTIVE_RE = /^::sample\[([A-Za-z0-9][A-Za-z0-9_.-]{0,63})(?:\s+(.*?))?\]$/
const MAX_SAMPLES = 20
const MAX_TITLE_LEN = 80

export type StatementBlock =
  | { kind: 'html'; html: string }
  | { kind: 'inline-pair'; ordinal: number; id: number; title: string | null; input: string; output: string }
  | { kind: 'inline-input'; ordinal: number; id: number; title: string | null; input: string }
  | { kind: 'inline-output'; ordinal: number; id: number; title: string | null; output: string }
  | { kind: 'ref-sample'; ordinal: number; ref: string; title: string | null }

interface RawFenceHit {
  tokenIndex: number
  kind: 'input' | 'output'
  id: number
  title: string | null
  body: string
  line: number
}

interface RawDirectiveHit {
  startToken: number
  endToken: number
  ref: string
  title: string | null
  line: number
}

function cleanTitle(raw: string | undefined, line: number): string | null {
  if (raw == null) return null
  const trimmed = raw.trim()
  if (!trimmed) return null
  if (trimmed.length > MAX_TITLE_LEN) {
    throw new Error(`第 ${line} 行：样例标题最长 ${MAX_TITLE_LEN} 字符`)
  }
  if (/[\u0000\uD800-\uDFFF]/u.test(trimmed)) {
    throw new Error('样例不可包含 NUL 或无效 Unicode 字符')
  }
  return trimmed
}

function readFenceBody(token: Token, lines: string[]): string {
  const [start, end] = token.map ?? [0, 0]
  const closer = new RegExp(`^ {0,3}${token.markup}${token.markup[0]}*[ \t]*$`)
  if (end - start < 2 || !closer.test(lines[end - 1])) {
    throw new Error(`第 ${start + 1} 行：样例代码块缺少结束围栏`)
  }
  const text = token.content.endsWith('\n') ? token.content.slice(0, -1) : token.content
  if (/[\u0000\uD800-\uDFFF]/u.test(text)) {
    throw new Error('样例不可包含 NUL 或无效 Unicode 字符')
  }
  return text
}

interface ParsedLayout {
  tokens: Token[]
  env: Record<string, unknown>
  fences: Map<number, RawFenceHit>
  directives: Map<number, RawDirectiveHit>
  ordered: Array<
    | { type: 'inline'; id: number; ordinal: number; title: string | null; input: string; output: string }
    | { type: 'directive'; ref: string; ordinal: number; title: string | null; line: number }
  >
}

function parseStatementAst(source: string): ParsedLayout {
  if (source.includes('\0')) throw new Error('题面不可包含 NUL 字符')
  const env: Record<string, unknown> = {}
  const tokens = md.parse(source, env)
  const lines = source.split(/\r\n?|\n/)

  const inputs = new Map<number, RawFenceHit>()
  const outputs = new Map<number, RawFenceHit>()
  const fences = new Map<number, RawFenceHit>()
  const directives = new Map<number, RawDirectiveHit>()
  const orderKeys: Array<
    | { type: 'inline'; id: number }
    | { type: 'directive'; hit: RawDirectiveHit }
  > = []
  const seenInline = new Set<number>()
  const seenRefs = new Set<string>()

  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index]
    if (token.type === 'fence') {
      const info = token.info.trim()
      const match = FENCE_RE.exec(info)
      if (!match) continue
      const line = (token.map?.[0] ?? 0) + 1
      if (token.level !== 0) {
        throw new Error(`第 ${line} 行：样例代码块需写在顶层，不能嵌套在引用或列表中`)
      }
      const kind = match[1] as 'input' | 'output'
      const id = Number(match[2])
      if (id > MAX_SAMPLES) {
        throw new Error(`第 ${line} 行：样例编号不可超过 ${MAX_SAMPLES}`)
      }
      const title = cleanTitle(match[3], line)
      const body = readFenceBody(token, lines)
      const hit: RawFenceHit = { tokenIndex: index, kind, id, title, body, line }
      if (kind === 'input') {
        if (inputs.has(id)) throw new Error(`第 ${line} 行：存在重复的 input${id} 样例块`)
        inputs.set(id, hit)
      } else {
        if (outputs.has(id)) throw new Error(`第 ${line} 行：存在重复的 output${id} 样例块`)
        outputs.set(id, hit)
      }
      fences.set(index, hit)
      if (!seenInline.has(id)) {
        seenInline.add(id)
        orderKeys.push({ type: 'inline', id })
      }
      continue
    }

    if (token.type === 'html_block' && DIRECTIVE_SCAN_RE.test(token.content)) {
      const line = (token.map?.[0] ?? 0) + 1
      throw new Error(`第 ${line} 行：样例引用指令必须放在独立 Markdown 段落中`)
    }

    if (token.type !== 'inline' || !DIRECTIVE_SCAN_RE.test(token.content)) continue
    if (!token.children?.some((child) => child.type === 'text' && DIRECTIVE_SCAN_RE.test(child.content))) {
      continue
    }
    const parent = tokens[index - 1]
    const line = (parent?.map?.[0] ?? 0) + 1
    if (parent?.type !== 'paragraph_open' || parent.level !== 0) {
      throw new Error(`第 ${line} 行：样例引用指令 ::sample[...] 必须写在顶层独立段落中`)
    }
    const dirMatch = DIRECTIVE_RE.exec(token.content.trim())
    if (!dirMatch) {
      throw new Error(`第 ${line} 行：样例引用语法应为 ::sample[编号] 或 ::sample[编号 标题]`)
    }
    const ref = dirMatch[1]
    const normRef = ref.toLowerCase()
    if (seenRefs.has(normRef)) {
      throw new Error(`第 ${line} 行：样例引用 ${ref} 重复`)
    }
    seenRefs.add(normRef)
    const title = cleanTitle(dirMatch[2], line)
    const hit: RawDirectiveHit = { startToken: index - 1, endToken: index + 2, ref, title, line }
    directives.set(hit.startToken, hit)
    orderKeys.push({ type: 'directive', hit })
  }

  for (const [id, hit] of inputs) {
    if (!outputs.has(id)) throw new Error(`第 ${hit.line} 行：input${id} 缺少对应的 output${id} 输出块`)
  }
  for (const [id, hit] of outputs) {
    if (!inputs.has(id)) throw new Error(`第 ${hit.line} 行：output${id} 缺少对应的 input${id} 输入块`)
  }

  const ordered: ParsedLayout['ordered'] = orderKeys.map((entry, idx) => {
    const ordinal = idx + 1
    if (entry.type === 'inline') {
      const inHit = inputs.get(entry.id)!
      const outHit = outputs.get(entry.id)!
      return {
        type: 'inline',
        id: entry.id,
        ordinal,
        title: inHit.title ?? outHit.title ?? null,
        input: inHit.body,
        output: outHit.body,
      }
    }
    return {
      type: 'directive',
      ref: entry.hit.ref,
      ordinal,
      title: entry.hit.title,
      line: entry.hit.line,
    }
  })

  if (ordered.length > MAX_SAMPLES) {
    throw new Error(`题面最多包含 ${MAX_SAMPLES} 组样例`)
  }

  return { tokens, env, fences, directives, ordered }
}

export function inspectStatementSamples(
  source: string,
  storedSamples: StatementSample[] = [],
  options: { requireResolvedRefs?: boolean } = {},
): { samples: StatementSample[]; error: string } {
  try {
    const layout = parseStatementAst(source)
    const byRef = new Map<string, StatementSample>()
    const byOrdinal = new Map<string, StatementSample>()
    for (const s of storedSamples) {
      if (s.ref) byRef.set(s.ref.toLowerCase(), s)
      else byOrdinal.set(String(s.ordinal), s)
    }
    const samples: StatementSample[] = []
    for (const item of layout.ordered) {
      if (item.type === 'inline') {
        samples.push({
          ordinal: item.ordinal,
          input: item.input,
          output: item.output,
          title: item.title,
          ref: null,
          explanation: null,
        })
      } else {
        const matched = byRef.get(item.ref.toLowerCase()) ??
          (/^\d+$/.test(item.ref) ? byOrdinal.get(item.ref) : undefined)
        if (!matched) {
          if (options.requireResolvedRefs) {
            throw new Error(`第 ${item.line} 行：题面引用的样例 ${item.ref} 尚未上传或不存在`)
          }
          continue
        }
        samples.push({
          ordinal: item.ordinal,
          input: matched.input,
          output: matched.output,
          title: item.title ?? matched.title ?? null,
          ref: item.ref,
          explanation: matched.explanation ?? null,
        })
      }
    }
    return { samples, error: '' }
  } catch (error) {
    if (!(error instanceof Error)) throw error
    return { samples: [], error: error.message }
  }
}

function resolveAttachmentLinks(tokens: Token[], attachmentUrl?: (filename: string) => string | undefined): void {
  for (const token of tokens) {
    for (const child of token.children ?? []) {
      const attribute = child.type === 'image' ? 'src' : child.type === 'link_open' ? 'href' : undefined
      if (!attribute) continue
      const url = child.attrGet(attribute)
      if (typeof url !== 'string' || !url.startsWith('attachment:')) continue
      const filename = url.slice('attachment:'.length)
      const resolved = attachmentName(filename) ? attachmentUrl?.(filename) : undefined
      if (resolved) child.attrSet(attribute, resolved)
    }
  }
}

export function renderProblemStatement(
  source: string,
  attachmentUrl?: (filename: string) => string | undefined,
): StatementBlock[] {
  let layout: ParsedLayout
  try {
    layout = parseStatementAst(source)
  } catch {
    const env: Record<string, unknown> = {}
    const tokens = md.parse(source, env)
    resolveAttachmentLinks(tokens, attachmentUrl)
    return [{ kind: 'html', html: DOMPurify.sanitize(md.renderer.render(tokens, md.options, env)) }]
  }

  const { tokens, env, fences, directives, ordered } = layout
  resolveAttachmentLinks(tokens, attachmentUrl)
  const render = (part: Token[]) => DOMPurify.sanitize(md.renderer.render(part, md.options, env))

  const inlineOrdinalById = new Map<number, { ordinal: number; title: string | null; input: string; output: string }>()
  const refOrdinalByKey = new Map<string, number>()
  for (const item of ordered) {
    if (item.type === 'inline') {
      inlineOrdinalById.set(item.id, item)
    } else {
      refOrdinalByKey.set(item.ref.toLowerCase(), item.ordinal)
    }
  }

  const blocks: StatementBlock[] = []
  let htmlStart = 0
  const flushHtml = (endIndex: number) => {
    if (htmlStart < endIndex) {
      const html = render(tokens.slice(htmlStart, endIndex))
      if (html) blocks.push({ kind: 'html', html })
    }
  }

  for (let index = 0; index < tokens.length; index += 1) {
    const dir = directives.get(index)
    if (dir) {
      flushHtml(dir.startToken)
      blocks.push({
        kind: 'ref-sample',
        ordinal: refOrdinalByKey.get(dir.ref.toLowerCase()) ?? ordered.length + 1,
        ref: dir.ref,
        title: dir.title,
      })
      index = dir.endToken - 1
      htmlStart = dir.endToken
      continue
    }

    const fence = fences.get(index)
    if (!fence) continue
    const meta = inlineOrdinalById.get(fence.id)!
    const nextFence = fences.get(index + 1)
    flushHtml(index)
    if (fence.kind === 'input' && nextFence?.kind === 'output' && nextFence.id === fence.id) {
      blocks.push({
        kind: 'inline-pair',
        ordinal: meta.ordinal,
        id: fence.id,
        title: meta.title,
        input: meta.input,
        output: meta.output,
      })
      index += 1
      htmlStart = index + 1
    } else if (fence.kind === 'input') {
      blocks.push({
        kind: 'inline-input',
        ordinal: meta.ordinal,
        id: fence.id,
        title: meta.title,
        input: meta.input,
      })
      htmlStart = index + 1
    } else {
      blocks.push({
        kind: 'inline-output',
        ordinal: meta.ordinal,
        id: fence.id,
        title: fence.title ?? meta.title,
        output: meta.output,
      })
      htmlStart = index + 1
    }
  }
  flushHtml(tokens.length)
  return blocks
}

export function nextSampleNumber(source: string): number {
  let max = 0
  for (const line of source.split(/\r\n?|\n/)) {
    const match = /^`{3,}(?:input|output)([1-9][0-9]*)\b/.exec(line.trim())
    if (match) max = Math.max(max, Number(match[1]))
  }
  return Math.min(MAX_SAMPLES, max + 1)
}

export function formatInlineSampleSnippet(ordinal: number): string {
  return [
    `\`\`\`input${ordinal}`,
    '',
    '```',
    '',
    `\`\`\`output${ordinal}`,
    '',
    '```',
  ].join('\n')
}

/**
 * 渲染题面 Markdown 为可安全插入的 HTML。
 * DOMPurify 默认策略剥离 script / 内联事件属性 / javascript:、data: 等危险协议。
 */
export function renderMarkdown(source: string | null | undefined): string {
  if (!source) return ''
  return DOMPurify.sanitize(md.render(source))
}

export function renderSolutionMarkdown(source: string): string {
  return DOMPurify.sanitize(solutionMarkdown.render(source), { FORBID_TAGS: ['img'] })
}
