// @vitest-environment jsdom
/** Markdown 渲染安全回归：危险标签/属性/协议被 DOMPurify 剥离，正常格式保留。 */

import { describe, expect, it } from 'vitest'

import { formatInlineSampleSnippet, inspectStatementSamples, nextSampleNumber, renderMarkdown, renderProblemStatement, renderSolutionMarkdown } from '@/api/markdown'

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

it('附件只解析正文的 Markdown 图片和链接，并使用当前版本路径', () => {
  const host = document.createElement('div')
  const html = renderProblemStatement([
    '![图](attachment:map.png)',
    '[下载](attachment:note.txt)',
    '[无效](attachment:../other.txt)',
    '<img src="attachment:other.png">',
    '`[文本](attachment:note.txt)`',
  ].join('\n\n'), (name) => `/api/v1/problems/sample/attachments/25/${name}`)
  host.innerHTML = html.map((block) => 'html' in block ? block.html : '').join('')
  expect(host.querySelector('img[alt="图"]')?.getAttribute('src')).toBe('/api/v1/problems/sample/attachments/25/map.png')
  expect([...host.querySelectorAll('a[href]')].map((link) => link.getAttribute('href'))).toEqual([
    '/api/v1/problems/sample/attachments/25/note.txt',
  ])
  expect(host.querySelector('img:not([alt])')?.hasAttribute('src')).toBe(false)
  expect(host.querySelector('code')?.textContent).toBe('[文本](attachment:note.txt)')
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

describe('题面公式与样例位置', () => {
  it('渲染紧邻中文的行内公式与独立公式，代码中的美元符号保持原样', () => {
    const source = [
      '可供$15$头牛吃$20$天。', '', '$$', String.raw`\frac{a}{b} \le 10^9`, '$$', '', '`price=$20`',
    ].join('\n')
    const host = renderDoc(source)
    expect(host.querySelectorAll('.katex')).toHaveLength(3)
    expect(host.querySelector('.katex-display math mfrac')).not.toBeNull()
    expect(host.querySelector('p')?.textContent).not.toContain('$15$')
    expect(host.querySelector('code')?.textContent).toBe('price=$20')
  })

  it('坏公式不会中断后续段落，也不会创建 LaTeX 指定的外部资源', () => {
    const host = renderDoc(String.raw`$\frac{$ $\includegraphics{https://example.com/image.png}$` + '\n\n后续正文')
    expect(host.querySelector('img')).toBeNull()
    expect(host.textContent).toContain('后续正文')
  })

  it('::sample[ref] 只认顶层独立指令，指令两侧共享 Markdown 链接定义', () => {
    const statement = [
      '```text', '::sample[1]', '```', '', '行内 `::sample[1]` 保持原文。', '',
      '[说明][link]', '', '::sample[1 基础示例]', '', '## 提示', '', '[link]: https://example.com',
    ].join('\n')
    const blocks = renderProblemStatement(statement)
    expect(blocks[0]).toMatchObject({ kind: 'html' })
    expect(blocks[0] && 'html' in blocks[0] && blocks[0].html).toContain('<code class="language-text">::sample[1]')
    expect(blocks[0] && 'html' in blocks[0] && blocks[0].html).toContain('<code>::sample[1]</code>')
    expect(blocks[0] && 'html' in blocks[0] && blocks[0].html).toContain('href="https://example.com"')
    expect(blocks[1]).toEqual({ kind: 'ref-sample', ordinal: 1, ref: '1', title: '基础示例' })
    expect(blocks[2]).toMatchObject({ kind: 'html' })
    expect(blocks[2] && 'html' in blocks[2] && blocks[2].html).toContain('<h2>提示</h2>')
  })
})

it('样例说明渲染公式并清洗不可信 HTML', () => {
  const host = document.createElement('div')
  host.innerHTML = renderSolutionMarkdown('**相加**得到 $a+b$。\n\n<img src=x onerror=x>')
  expect(host.querySelector('.katex')).not.toBeNull()
  expect(host.querySelector('strong')?.textContent).toBe('相加')
  expect(host.querySelector('img')).toBeNull()
})

it('相邻与分隔的 Hydro 编号围栏按原位置渲染，且可与 ::sample[ref] 混排', () => {
  const blankSnippet = formatInlineSampleSnippet(1)
  expect(blankSnippet).toContain('```input1')
  expect(blankSnippet).toContain('```output1')
  const statement = [
    '开头',
    '```input1 空输入\n\n```\n\n```output1\n10\n\n```',
    '## 数据范围',
    '```input2 分离样本\n  1 2\n```',
    '中间文字',
    '```output2\n3\n```',
    '::sample[edge 边界测试]',
    '结尾',
  ].join('\n\n')
  const inspected = inspectStatementSamples(statement, [
    { ordinal: 1, ref: 'edge', title: null, input: '100 200\n', output: '300\n', explanation: null },
  ])
  expect(inspected.error).toBe('')
  expect(inspected.samples).toEqual([
    { ordinal: 1, input: '', output: '10\n', title: '空输入', ref: null, explanation: null },
    { ordinal: 2, input: '  1 2', output: '3', title: '分离样本', ref: null, explanation: null },
    { ordinal: 3, input: '100 200\n', output: '300\n', title: '边界测试', ref: 'edge', explanation: null },
  ])
  expect(nextSampleNumber(statement)).toBe(3)

  const blocks = renderProblemStatement(statement)
  expect(blocks).toEqual([
    { kind: 'html', html: expect.stringContaining('开头') },
    { kind: 'inline-pair', ordinal: 1, id: 1, title: '空输入', input: '', output: '10\n' },
    { kind: 'html', html: expect.stringContaining('数据范围') },
    { kind: 'inline-input', ordinal: 2, id: 2, title: '分离样本', input: '  1 2' },
    { kind: 'html', html: expect.stringContaining('中间文字') },
    { kind: 'inline-output', ordinal: 2, id: 2, title: '分离样本', output: '3' },
    { kind: 'ref-sample', ordinal: 3, ref: 'edge', title: '边界测试' },
    { kind: 'html', html: expect.stringContaining('结尾') },
  ])
})

it('拒绝缺配对、未闭合、嵌套、编号超限、重复引用与缺失引用', () => {
  for (const source of [
    '```output1\n10\n```',
    '```input1\n1',
    '> ```input1\n> 1\n> ```\n\n> ```output1\n> 2\n> ```',
    '```input21\n1\n```\n\n```output21\n1\n```',
    '::sample[1]\n\n::sample[1]',
    '行内文字 ::sample[1]',
    '> ::sample[1]',
  ]) {
    expect(inspectStatementSamples(source).error).not.toBe('')
  }
  expect(inspectStatementSamples('::sample[missing]', [], { requireResolvedRefs: true }).error).toContain('missing')
  expect(inspectStatementSamples('::sample[missing]').error).toBe('')
})
