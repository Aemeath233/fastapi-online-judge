/** Markdown 渲染（双层 XSS 防护的前端一侧）：markdown-it 渲染 -> DOMPurify 清洗。 */

import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

// html: true —— 允许原始 HTML 通过，最终由 DOMPurify 统一清洗（后端写入侧已用 bleach 预清洗）
const md = new MarkdownIt({
  html: true,
  linkify: true,
  breaks: true,
})
const solutionMarkdown = new MarkdownIt({ linkify: true, breaks: true })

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
