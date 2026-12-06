// @vitest-environment jsdom
/** Markdown 渲染安全回归：危险标签/属性/协议被 DOMPurify 剥离，正常格式保留。 */

import { describe, expect, it } from 'vitest'

import { editableStatementSource, formatStatementSample, inspectStatementSamples, problemStatementSource, renderMarkdown, renderProblemStatement, renderSolutionMarkdown, sampleMarkerError } from '@/api/markdown'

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

  it('样例只认顶层独立标记，标记两侧共享 Markdown 链接定义', () => {
    const statement = [
      '```text', '[[samples]]', '```', '', '> [[samples]]', '',
      '[说明][link]', '', '[[samples]]', '', '## 提示', '', '[link]: https://example.com',
    ].join('\n')
    const blocks = renderProblemStatement(statement)
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('<code class="language-text">[[samples]]')
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('<blockquote>')
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('href="https://example.com"')
    expect(blocks[2] && "html" in blocks[2] && blocks[2].html).toContain('<h2>提示</h2>')
  })

  it('旧字段合并时保留输入输出，将提示放在样例下面', () => {
    const source = problemStatementSource({
      statement_md: '## 描述\n\n已有题面', input_spec_md: '无', output_spec_md: '输出整数', hint_md: '提示文本',
    })
    const blocks = renderProblemStatement(source)
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('<h2>描述</h2>')
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('输入格式')
    expect(blocks[0] && "html" in blocks[0] && blocks[0].html).toContain('输出整数')
    expect(blocks[2] && "html" in blocks[2] && blocks[2].html).toContain('提示文本')
  })
})


it('作者保存时识别重复、嵌套或行内的标记，代码中的标记为字面值', () => {
  for (const source of ['[[samples]]\n\n[[samples]]', '> [[samples]]', '- [[samples]]', '文字 [[samples]]']) {
    expect(sampleMarkerError(source)).not.toBe('')
  }
  expect(sampleMarkerError('正文\n\n[[samples]]\n\n`[[samples]]`')).toBe('')
})

it('样例说明渲染公式并清洗不可信 HTML', () => {
  const host = document.createElement('div')
  host.innerHTML = renderSolutionMarkdown('**相加**得到 $a+b$。\n\n<img src=x onerror=x>')
  expect(host.querySelector('.katex')).not.toBeNull()
  expect(host.querySelector('strong')?.textContent).toBe('相加')
  expect(host.querySelector('img')).toBeNull()
})

it('多组正文样例按原位置显示，保留空输入、空行和说明', () => {
  const first = formatStatementSample({ input: '', output: '10\n', explanation: '说明 $n$' })
  const second = formatStatementSample({ input: '  1 2', output: '3' })
  const statement = ['开头', first, '## 补充说明', second, '结尾'].join('\n\n')
  expect(inspectStatementSamples(statement)).toEqual({
    error: '',
    samples: [
      { ordinal: 1, input: '', output: '10\n', explanation: '说明 $n$' },
      { ordinal: 2, input: '  1 2', output: '3', explanation: null },
    ],
  })
  expect(renderProblemStatement(statement)).toEqual([
    { html: expect.stringContaining('开头') },
    { sampleOrdinal: 1 },
    { html: expect.stringContaining('补充说明') },
    { sampleOrdinal: 2 },
    { html: expect.stringContaining('结尾') },
  ])
})

it('转换旧样例时保留原位置、回车和反引号', () => {
  const original = [{ ordinal: 1, input: '1\r\n', output: '', explanation: null },
    { ordinal: 2, input: '```', output: '2', explanation: null }]
  const source = editableStatementSource({
    statement_md: '正文\n\n[[samples]]\n\n提示',
    input_spec_md: '', output_spec_md: '', hint_md: null,
  }, original)
  expect(inspectStatementSamples(source).samples).toEqual(original)
  expect(renderProblemStatement(source)).toEqual([
    { html: expect.stringContaining('正文') },
    { sampleOrdinal: 1 },
    { sampleOrdinal: 2 },
    { html: expect.stringContaining('提示') },
  ])
})

it('拒绝落单输出、未闭合围栏、嵌套样例和混用旧标记', () => {
  const sample = formatStatementSample({ input: '', output: '10' })
  for (const source of [
    '~~~oj-sample-output\n10\n~~~',
    '~~~oj-sample-input\n1',
    sample.split('\n').map((line) => '> ' + line).join('\n'),
    sample + '\n\n[[samples]]',
  ]) expect(inspectStatementSamples(source).error).toContain('样例')
})
