import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { ToolCallList } from './ToolCallList'

const calls = [
  { tool: 'search_notes', input: '防抖函数' },
  { tool: 'read_section', input: '' },
]

describe('ToolCallList', () => {
  it('没有工具调用时不渲染任何内容', () => {
    const { container } = render(<ToolCallList calls={[]} />)

    expect(container).toBeEmptyDOMElement()
  })

  it('默认折叠，点击后展开并显示每次调用的工具名和参数', async () => {
    const user = userEvent.setup()
    render(<ToolCallList calls={calls} />)
    const toggle = screen.getByRole('button', { name: /工具调用/ })

    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('检索笔记')).not.toBeInTheDocument()

    await user.click(toggle)

    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('检索笔记')).toBeInTheDocument()
    expect(screen.getByText('检索词')).toBeInTheDocument()
    expect(screen.getByText('防抖函数')).toBeInTheDocument()
    expect(screen.getByText('读取段落')).toBeInTheDocument()
    expect(screen.getByText('未提供文档和章节')).toBeInTheDocument()
  })

  it('标题显示调用次数', () => {
    render(<ToolCallList calls={calls} />)

    expect(screen.getByRole('button', { name: /工具调用/ })).toHaveTextContent('工具调用2')
  })
})
