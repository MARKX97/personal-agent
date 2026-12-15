import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MarkdownAnswer } from './MarkdownAnswer'

function renderMarkdown(content: string) {
  return render(<MarkdownAnswer content={content} />)
}

function citationLinks(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll('a.citation-marker')).map(
    (a) => a.getAttribute('href') ?? '',
  )
}

describe('MarkdownAnswer', () => {
  it('把正文里的 [n] 变成指向对应引用卡片的链接', () => {
    const { container } = renderMarkdown('防抖用定时器实现 [1]，节流也是 [2]。')

    expect(citationLinks(container)).toEqual(['#citation-1', '#citation-2'])
  })

  it('保留引用编号的文字', () => {
    const { getByText } = renderMarkdown('见 [3]。')

    expect(getByText('[3]')).toHaveAttribute('href', '#citation-3')
  })

  it('不处理代码里的方括号', () => {
    const { container, getByText } = renderMarkdown('取第一项 `arr[1]`。')

    expect(citationLinks(container)).toEqual([])
    expect(getByText('arr[1]')).toBeInTheDocument()
  })

  it('不把 Markdown 链接的编号当成引用', () => {
    const { container, getByText } = renderMarkdown('[文档](https://example.com)')

    expect(citationLinks(container)).toEqual([])
    expect(getByText('文档')).toHaveAttribute('href', 'https://example.com')
  })

  it('外部链接在新标签页打开', () => {
    const { getByText } = renderMarkdown('[官网](https://example.com)')

    const link = getByText('官网')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('渲染 GFM 表格', () => {
    const { getByRole } = renderMarkdown(
      '| 方法 | 作用 |\n| --- | --- |\n| 防抖 | 停止触发后执行 |',
    )

    expect(getByRole('table')).toBeInTheDocument()
    expect(getByRole('cell', { name: '停止触发后执行' })).toBeInTheDocument()
  })

  it('渲染代码块并保留原样内容', () => {
    const { container } = renderMarkdown('```js\nconst a = arr[1]\n```')

    expect(container.querySelector('pre code')?.textContent).toBe('const a = arr[1]\n')
  })
})
