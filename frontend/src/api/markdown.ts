/** Markdown 渲染（双层 XSS 防护的前端一侧）：markdown-it 渲染 -> DOMPurify 清洗。 */

import { katex } from '@mdit/plugin-katex'
import DOMPurify from 'dompurify'
import 'katex/dist/katex.min.css'
import MarkdownIt from 'markdown-it'

import type { ProblemDetail, SampleInput } from '@/api/problems'
import { attachmentName } from './attachments'

const mathOptions = { trust: false, throwOnError: false, maxExpand: 300, maxSize: 20 }
const md = new MarkdownIt({ html: true, linkify: true, breaks: true }).use(katex, mathOptions)
const solutionMarkdown = new MarkdownIt({ linkify: true, breaks: true }).use(katex, mathOptions)

const tableOpen = '<div class="markdown-table" tabindex="0" role="region" aria-label="表格"><table>'
for (const parser of [md, solutionMarkdown]) {
  parser.renderer.rules.table_open = () => tableOpen
  parser.renderer.rules.table_close = () => '</table></div>'
}

const SAMPLE_MARKER = '[[samples]]'
const SAMPLE_PREFIX = 'oj-sample-'
type Token = ReturnType<typeof md.parse>[number]
type StatementSample = ProblemDetail['samples'][number]

interface StatementFields {
  statement_md: string
  input_spec_md: string
  output_spec_md: string
  hint_md: string | null
}

function sampleMarkerIndex(tokens: ReturnType<typeof md.parse>): number {
  return tokens.findIndex((token, index) => token.type === 'paragraph_open' && token.level === 0 &&
    tokens[index + 1]?.content === SAMPLE_MARKER)
}

export function sampleMarkerError(source: string): string {
  if (!source.includes(SAMPLE_MARKER)) return ''
  const tokens = md.parse(source, {})
  const placement = '样例标记必须放在正文的独立段落中'
  let count = 0
  for (const [index, token] of tokens.entries()) {
    if (token.type === 'html_block' && token.content.includes(SAMPLE_MARKER)) return placement
    if (token.type !== 'inline' || !token.content.includes(SAMPLE_MARKER) ||
      !token.children?.some((child) => child.type === 'text' && child.content.includes(SAMPLE_MARKER))) continue
    const parent = tokens[index - 1]
    if (parent?.type !== 'paragraph_open' || parent.level !== 0 || token.content !== SAMPLE_MARKER) return placement
    if (++count > 1) return '题面只能包含一个样例标记'
  }
  return ''
}

export function hasSampleMarker(source: string): boolean {
  return source.includes(SAMPLE_MARKER) && sampleMarkerIndex(md.parse(source, {})) !== -1
}

/** 将旧版分栏题面合并为正文，保留样例在提示之前的阅读顺序。 */
export function problemStatementSource(fields: StatementFields): string {
  const { statement_md: statement, input_spec_md: input, output_spec_md: output, hint_md: hint } = fields
  if (!input.trim() && !output.trim() && !hint?.trim()) return statement
  return [
    statement.trim() && (/^\s*#{1,6}\s/.test(statement) ? statement : `## 题目描述\n\n${statement}`),
    input.trim() && `## 输入格式\n\n${input}`,
    output.trim() && `## 输出格式\n\n${output}`,
    hint?.trim() && !hasSampleMarker(statement) && !md.parse(statement, {}).some(fenceKind) && SAMPLE_MARKER,
    hint?.trim() && `## 提示\n\n${hint}`,
  ].filter(Boolean).join('\n\n')
}

interface SampleBlock {
  start: number
  end: number
  sample: StatementSample
}

function fenceKind(token: Token): string {
  if (token.type !== 'fence') return ''
  const name = token.info.trim().split(/\s+/, 1)[0]
  return /^oj-sample-(input|output|note|json)$/.test(name) ? name.slice(SAMPLE_PREFIX.length) : ''
}

function fenceBody(token: Token, kind: string, lines: string[]): string {
  const [start, end] = token.map ?? [0, 0]
  if (token.level !== 0 || token.info.trim() !== SAMPLE_PREFIX + kind) {
    throw new Error(`第 ${start + 1} 行：样例需使用独立的围栏代码块`)
  }
  const closer = new RegExp(`^ {0,3}${token.markup}${token.markup[0]}*[ \t]*$`)
  if (end - start < 2 || !closer.test(lines[end - 1])) {
    throw new Error(`第 ${start + 1} 行：样例代码块缺少结束围栏`)
  }
  return token.content.endsWith('\n') ? token.content.slice(0, -1) : token.content
}

function sampleJson(text: string): SampleInput {
  const message = '样例 JSON 需要字符串 input、output 和可选 explanation'
  let value: unknown
  try {
    value = JSON.parse(text)
  } catch {
    throw new Error(message)
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(message)
  const { input, output, explanation, ...rest } = value as Record<string, unknown>
  if (typeof input !== 'string' || typeof output !== 'string' ||
    (explanation != null && typeof explanation !== 'string') || Object.keys(rest).length) {
    throw new Error(message)
  }
  return { input, output, explanation: explanation ?? null }
}

function statementSamples(tokens: Token[], source: string): SampleBlock[] {
  if (!source.includes(SAMPLE_PREFIX)) return []
  if (source.includes('\0')) throw new Error('样例题面不可包含 NUL 字符')
  const lines = source.split(/\r\n?|\n/)
  const blocks: SampleBlock[] = []
  for (let index = 0; index < tokens.length; index += 1) {
    const kind = fenceKind(tokens[index])
    if (!kind) continue
    const start = index
    const value = fenceBody(tokens[index], kind, lines)
    let sample: SampleInput
    if (kind === 'json') {
      sample = sampleJson(value)
    } else if (kind === 'input') {
      if (!tokens[index + 1] || fenceKind(tokens[index + 1]) !== 'output') {
        throw new Error('每个样例输入块后须紧跟样例输出块')
      }
      const output = fenceBody(tokens[++index], 'output', lines)
      const explanation = tokens[index + 1] && fenceKind(tokens[index + 1]) === 'note'
        ? fenceBody(tokens[++index], 'note', lines)
        : null
      sample = { input: value, output, explanation }
    } else {
      throw new Error('样例输出或说明须放在同组输入之后')
    }
    if ([sample.input, sample.output, sample.explanation ?? ''].some(
      (value) => /[\u0000\uD800-\uDFFF]/u.test(value),
    )) throw new Error('样例不可包含 NUL 或无效 Unicode 字符')
    blocks.push({
      start, end: index + 1,
      sample: { ...sample, explanation: sample.explanation ?? null, ordinal: blocks.length + 1 },
    })
    if (blocks.length > 20) throw new Error('题面最多包含 20 组样例')
  }
  if (blocks.length && sampleMarkerIndex(tokens) !== -1) {
    throw new Error('题面样例不可与 [[samples]] 标记同时使用')
  }
  return blocks
}

export function inspectStatementSamples(source: string): { samples: StatementSample[]; error: string } {
  if (!source.includes(SAMPLE_PREFIX)) return { samples: [], error: '' }
  try {
    return { samples: statementSamples(md.parse(source, {}), source).map(({ sample }) => sample), error: '' }
  } catch (error) {
    if (!(error instanceof Error)) throw error
    return { samples: [], error: error.message }
  }
}

function sampleFence(kind: string, value: string): string {
  const width = (value.match(/`+/g) ?? []).reduce((max, run) => Math.max(max, run.length + 1), 3)
  const fence = '`'.repeat(width)
  return [fence + SAMPLE_PREFIX + kind, value, fence].join('\n')
}

export function formatStatementSample(sample: SampleInput): string {
  const { input, output, explanation } = sample
  if ([input, output, explanation].some((text) => text?.includes('\r'))) {
    return sampleFence('json', JSON.stringify({ input, output, explanation }))
  }
  return [
    sampleFence('input', input),
    sampleFence('output', output),
    ...(explanation == null ? [] : [sampleFence('note', explanation)]),
  ].join('\n\n')
}

/** Legacy samples become editable source only when the administrator opens the form. */
export function editableStatementSource(fields: StatementFields, samples: StatementSample[]): string {
  const source = problemStatementSource(fields)
  const tokens = md.parse(source, {})
  if (tokens.some(fenceKind)) return source
  const sampleSource = samples.map(formatStatementSample).join('\n\n')
  const marker = tokens[sampleMarkerIndex(tokens)]
  if (!marker?.map) return [source, sampleSource].filter(Boolean).join('\n\n')
  const lines = source.split(/\r\n?|\n/)
  const [start, end] = marker.map
  lines.splice(start, end - start, sampleSource)
  return lines.join('\n')
}

type StatementBlock = { html: string } | { sampleOrdinal: number | null }

export function renderProblemStatement(
  source: string, attachmentUrl?: (filename: string) => string | undefined,
): StatementBlock[] {
  const env = {}
  const tokens = md.parse(source, env)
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
  const render = (part: Token[]) => DOMPurify.sanitize(md.renderer.render(part, md.options, env))
  let samples: SampleBlock[]
  try {
    samples = statementSamples(tokens, source)
  } catch {
    samples = []
  }
  if (!samples.length) {
    const marker = sampleMarkerIndex(tokens)
    return marker === -1
      ? [{ html: render(tokens) }, { sampleOrdinal: null }]
      : [{ html: render(tokens.slice(0, marker)) }, { sampleOrdinal: null }, { html: render(tokens.slice(marker + 3)) }]
  }
  const result: StatementBlock[] = []
  let offset = 0
  for (const block of samples) {
    if (offset < block.start) result.push({ html: render(tokens.slice(offset, block.start)) })
    result.push({ sampleOrdinal: block.sample.ordinal })
    offset = block.end
  }
  if (offset < tokens.length) result.push({ html: render(tokens.slice(offset)) })
  return result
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
