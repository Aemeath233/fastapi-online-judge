/** Markdown 渲染（双层 XSS 防护的前端一侧）：markdown-it 渲染 -> DOMPurify 清洗。 */

import { katex } from '@mdit/plugin-katex'
import DOMPurify from 'dompurify'
import 'katex/dist/katex.min.css'
import MarkdownIt from 'markdown-it'

const mathOptions = { trust: false, throwOnError: false, maxExpand: 300, maxSize: 20 }
const md = new MarkdownIt({ html: true, linkify: true, breaks: true }).use(katex, mathOptions)
const solutionMarkdown = new MarkdownIt({ linkify: true, breaks: true }).use(katex, mathOptions)

export const SAMPLE_MARKER = '[[samples]]'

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
    hint?.trim() && !hasSampleMarker(statement) && SAMPLE_MARKER,
    hint?.trim() && `## 提示\n\n${hint}`,
  ].filter(Boolean).join('\n\n')
}

export function renderProblemStatement(source: string): { beforeSamples: string; afterSamples: string } {
  if (!source.includes(SAMPLE_MARKER)) {
    return { beforeSamples: renderMarkdown(source), afterSamples: '' }
  }
  const env = {}
  const tokens = md.parse(source, env)
  const marker = sampleMarkerIndex(tokens)
  const render = (part: typeof tokens) => DOMPurify.sanitize(md.renderer.render(part, md.options, env))
  return marker === -1
    ? { beforeSamples: render(tokens), afterSamples: '' }
    : { beforeSamples: render(tokens.slice(0, marker)), afterSamples: render(tokens.slice(marker + 3)) }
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
