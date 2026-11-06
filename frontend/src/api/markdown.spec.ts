// @vitest-environment jsdom
/** Markdown 渲染安全回归：危险标签/属性/协议被 DOMPurify 剥离，正常格式保留。 */

import { describe, expect, it } from 'vitest'

import { renderMarkdown } from '@/api/markdown'

describe('renderMarkdown XSS 清洗', () => {
  it('剥离 script / 内联事件 / 危险协议', () => {
    const html = renderMarkdown(
      [
        '<script>alert(1)</script>',
        '',
        '<img src="x" onerror="alert(2)">',
        '',
        '[点我](javascript:alert(3))',
        '',
        '[数据](data:text/html;base64,PHNjcmlwdD4=)',
      ].join('\n'),
    )
    expect(html).not.toContain('<script')
    expect(html).not.toContain('onerror')
    // markdown-it 不对危险协议建链，DOMPurify 再兜底：输出中不得出现可点击的危险 href
    expect(html).not.toMatch(/<a[^>]+href="(?:javascript|vbscript|data):/i)
  })

  it('保留合法 https 链接', () => {
    const html = renderMarkdown('[官网](https://example.com/docs)')
    expect(html).toContain('href="https://example.com/docs"')
  })

  it('保留标题、列表与代码块', () => {
    const html = renderMarkdown('## 标题\n\n- 第一项\n- 第二项\n\n```cpp\nint main() {}\n```')
    expect(html).toContain('<h2>标题</h2>')
    expect(html).toContain('<li>第一项</li>')
    expect(html).toContain('<code')
    expect(html).toContain('int main() {}')
  })

  it('空值返回空字符串', () => {
    expect(renderMarkdown(null)).toBe('')
    expect(renderMarkdown('')).toBe('')
  })
})
