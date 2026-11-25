// @vitest-environment jsdom
/** Markdown 渲染安全回归：危险标签/属性/协议被 DOMPurify 剥离，正常格式保留。 */

import { describe, expect, it } from 'vitest'

import { renderMarkdown, renderSolutionMarkdown } from '@/api/markdown'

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

it('用户题解保留代码，禁用原始 HTML 和外部图片', () => {
  const host = document.createElement('div')
  host.innerHTML = renderSolutionMarkdown(
    '<iframe src="https://example.com"></iframe>\n\n![图](https://example.com/cover.png)\n\n```cpp\n#include <iostream>\n```',
  )
  expect(host.querySelector('iframe, img')).toBeNull()
  expect(host.querySelector('pre code')?.textContent).toContain('#include <iostream>')
})

/** 渲染为 DOM 并取文本，验证“显示出来的字符”而非 HTML 转义形式。 */
function renderText(source: string): string {
  const host = document.createElement('div')
  host.innerHTML = renderMarkdown(source)
  return host.textContent ?? ''
}

function renderDoc(source: string): HTMLDivElement {
  const host = document.createElement('div')
  host.innerHTML = renderMarkdown(source)
  return host
}

describe('renderMarkdown Markdown 保真（P2-R4）', () => {
  it('fenced C++ 头文件与比较符按原文显示', () => {
    const source = '```cpp\n#include <iostream>\n#include <bits/stdc++.h>\nif (1 < 2) {}\n```'
    const text = renderText(source)
    expect(text).toContain('#include <iostream>')
    expect(text).toContain('#include <bits/stdc++.h>')
    expect(text).toContain('if (1 < 2) {}')
  })

  it('行内代码中的尖括号与运算符显示为字符', () => {
    const source = '`vector<int>`、`a < b`、`x && y`'
    const host = renderDoc(source)
    const codes = Array.from(host.querySelectorAll('code')).map((c) => c.textContent)
    expect(codes).toEqual(['vector<int>', 'a < b', 'x && y'])
  })

  it('代码块内的攻击字符串作为代码文本保留，不生成元素', () => {
    const host = renderDoc('```html\n<script>alert(1)</script>\n<img onerror=x>\n```')
    expect(host.querySelectorAll('pre script').length).toBe(0)
    expect(host.querySelectorAll('pre img').length).toBe(0)
    expect(host.textContent).toContain('<script>alert(1)</script>')
  })

  it('列表、表格、引用与链接结构保留', () => {
    const host = renderDoc(
      '- a\n- b\n\n> 引用\n\n| x | y |\n| --- | --- |\n| 1 | 2 |\n\n[官网](https://example.com)'
    )
    expect(host.querySelectorAll('li').length).toBe(2)
    expect(host.querySelector('blockquote')).not.toBeNull()
    expect(host.querySelectorAll('table th').length).toBe(2)
    const link = host.querySelector('a')
    expect(link?.getAttribute('href')).toBe('https://example.com')
  })

  it('重复渲染同一源文得到稳定输出', () => {
    const source = '## 标题\n\n```cpp\n#include <iostream>\n```'
    expect(renderMarkdown(source)).toBe(renderMarkdown(source))
  })
})
