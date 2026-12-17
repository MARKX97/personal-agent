import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { CitationList } from './CitationList'

const citation = {
  chunk_id: 101,
  title: 'JS',
  source_path: 'yuque_docs/JS.md',
  heading_path: 'JS > 函数 > 防抖',
  content: '防抖：在事件被触发 n 秒后再执行回调，如果在这 n 秒内又被触发，则重新计时。',
  summary: 'JS · 防抖：在事件被触发 n 秒后再执行回调。',
  distance: 0.12,
}

describe('CitationList', () => {
  it('展示文档标题、标题路径、来源路径和原文', () => {
    render(<CitationList citations={[citation]} />)

    expect(screen.getByRole('heading', { name: 'JS' })).toBeInTheDocument()
    expect(screen.getByText('JS > 函数 > 防抖')).toBeInTheDocument()
    expect(screen.getByText('yuque_docs/JS.md')).toBeInTheDocument()
    expect(
      screen.getByText(
        '防抖：在事件被触发 n 秒后再执行回调，如果在这 n 秒内又被触发，则重新计时。',
      ),
    ).toBeInTheDocument()
  })

  it('每条引用有稳定的锚点，正文里的 [n] 靠它跳转', () => {
    const { container } = render(
      <CitationList citations={[citation, { ...citation, chunk_id: 202 }]} />,
    )

    expect(container.querySelector('#citation-1')).toBeInTheDocument()
    expect(container.querySelector('#citation-2')).toBeInTheDocument()
  })

  it('标题显示引用条数', () => {
    render(<CitationList citations={[citation]} />)

    expect(screen.getByRole('heading', { name: /引用/ })).toHaveTextContent('引用1')
  })

  it('同一文件的引用合并在一个来源下并保留章节和锚点', () => {
    const { container } = render(
      <CitationList
        citations={[
          citation,
          {
            ...citation,
            chunk_id: 202,
            heading_path: 'JS > 函数 > 防抖进阶',
            content: '防抖进阶可以使用 requestAnimationFrame。',
          },
        ]}
      />,
    )

    expect(screen.getAllByRole('heading', { name: 'JS' })).toHaveLength(1)
    expect(screen.getByText('JS > 函数 > 防抖')).toBeInTheDocument()
    expect(screen.getByText('JS > 函数 > 防抖进阶')).toBeInTheDocument()
    expect(container.querySelector('#citation-1')).toBeInTheDocument()
    expect(container.querySelector('#citation-2')).toBeInTheDocument()
  })

  it('标题路径里残留的 HTML 标签不显示，来源路径只显示可信源目录开始的部分', () => {
    render(
      <CitationList
        citations={[
          {
            ...citation,
            heading_path: '手写题 / <font style="color:red;">手写防抖</font>',
            source_path: '/Users/me/project/yuque_docs/JS.md',
          },
        ]}
      />,
    )

    expect(screen.getByText('手写题 / 手写防抖')).toBeInTheDocument()
    expect(screen.queryByText(/<font/)).not.toBeInTheDocument()
    expect(screen.getByText('yuque_docs/JS.md')).toHaveAttribute(
      'title',
      '/Users/me/project/yuque_docs/JS.md',
    )
  })

  it('原文默认只显示两行，点击后展开，再点收起', async () => {
    const user = userEvent.setup()
    render(<CitationList citations={[citation]} />)
    const toggle = screen.getByRole('button', { name: /展开原文/ })

    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    await user.click(toggle)
    expect(screen.getByRole('button', { name: /收起原文/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    )
    await user.click(screen.getByRole('button', { name: /收起原文/ }))
    expect(screen.getByRole('button', { name: /展开原文/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
  })

  it('原文中的 Markdown 和代码块会按可读格式渲染', () => {
    render(
      <CitationList
        citations={[
          {
            ...citation,
            content: '```javascript\nclass Database {\n  constructor() {}\n}\n```',
          },
        ]}
      />,
    )

    expect(screen.getByText(/class Database/)).toBeInTheDocument()
    expect(document.querySelector('pre code')).toBeInTheDocument()
  })

  it('引用卡片在原文前展示关键信息摘要', () => {
    render(
      <CitationList
        citations={[
          {
            ...citation,
            summary: 'JS · 防抖：事件触发后延迟执行。',
          },
        ]}
      />,
    )

    expect(screen.getByText('关键信息')).toBeInTheDocument()
    expect(screen.getByText('JS · 防抖：事件触发后延迟执行。')).toBeInTheDocument()
  })
})
