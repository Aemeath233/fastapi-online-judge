// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ProblemWorkspace from './ProblemWorkspace.vue'

describe('做题工作台', () => {
  beforeEach(() => localStorage.clear())
  afterEach(() => vi.unstubAllGlobals())

  it('键盘调整、保存并恢复题面分栏，可折叠和重置', async () => {
    const view = mount(ProblemWorkspace)
    const separator = view.get('[aria-label="调整题面宽度"]')
    expect(separator.attributes('aria-valuenow')).toBe('46')
    await separator.trigger('keydown', { key: 'End' })
    expect(separator.attributes('aria-valuenow')).toBe('68')
    await separator.trigger('keydown', { key: 'ArrowLeft' })
    expect(localStorage.getItem('oj:workspace-reading-width')).toBe('66')
    await view.get('.workspace-focus-toggle').trigger('click')
    expect(view.get('.problem-workspace').attributes('data-reading-hidden')).toBe('true')
    expect(view.find('[aria-label="调整题面宽度"]').exists()).toBe(false)
    view.unmount()

    const next = mount(ProblemWorkspace)
    const restored = next.get('[aria-label="调整题面宽度"]')
    expect(restored.attributes('aria-valuenow')).toBe('66')
    await restored.trigger('dblclick')
    expect(restored.attributes('aria-valuenow')).toBe('46')
    next.unmount()
  })

  it('可打开测试控制台，正式提交后自动切换至结果，保留已填的内容', async () => {
    const view = mount(ProblemWorkspace, { slots: { trial: '<textarea/>', result: '评测内容' } })
    expect(view.get('.workspace-side').attributes('data-console-open')).toBe('false')
    await view.get('.workspace-console-bar button').trigger('click')
    expect(view.get('.workspace-side').attributes('data-console-open')).toBe('true')
    const trial = view.get('textarea')
    await trial.setValue('保留这份输入')
    await view.setProps({ submissionId: '3' })
    expect(view.get('[aria-label="控制台"]').text()).toContain('评测内容')
    expect((trial.element as HTMLTextAreaElement).value).toBe('保留这份输入')
    expect(view.find('[aria-label="调整控制台高度"]').exists()).toBe(true)
    view.unmount()
  })

  it('移动端提交后切到结果，继续作答返回编辑器', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }))
    const view = mount(ProblemWorkspace)
    await view.get('.workspace-mobile-controls button:nth-child(2)').trigger('click')
    expect(view.get('.problem-workspace').attributes('data-pane')).toBe('editor')
    await view.setProps({ submissionId: '9' })
    expect(view.get('.problem-workspace').attributes('data-pane')).toBe('result')
    await view.get('.workspace-continue button').trigger('click')
    expect(view.get('.problem-workspace').attributes('data-pane')).toBe('editor')
    view.unmount()
  })
})
