import type { ComponentProps } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { remarkCitationMarkers } from '../lib/remarkCitationMarkers'

function MarkdownLink({ href, children, title }: ComponentProps<'a'>) {
  if (href?.startsWith('#citation-')) {
    return (
      <a href={href} className="citation-marker" title="跳到这条引用">
        {children}
      </a>
    )
  }
  // 回答里的外部链接在新标签页打开
  if (href?.startsWith('http')) {
    return (
      <a
        href={href}
        title={title}
        target="_blank"
        rel="noopener noreferrer"
        className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
      >
        {children}
      </a>
    )
  }
  return (
    <a href={href} title={title} className="text-accent underline underline-offset-2">
      {children}
    </a>
  )
}

const remarkPlugins = [remarkGfm, remarkCitationMarkers]

/** 渲染回答正文：支持 GFM 表格、列表、代码块；[n] 引用标记变成可点击的小标签 */
export function MarkdownAnswer({
  content,
  compact = false,
}: {
  content: string
  compact?: boolean
}) {
  return (
    <div
      className={`markdown prose prose-slate max-w-none prose-pre:bg-slate-900 prose-pre:p-4 prose-code:before:content-none prose-code:after:content-none ${compact ? 'text-sm prose-h1:text-base prose-h2:text-sm prose-h3:text-sm prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-pre:my-2 prose-pre:p-3 prose-pre:text-xs' : ''}`}
    >
      <ReactMarkdown remarkPlugins={remarkPlugins} components={{ a: MarkdownLink }}>
        {content}
      </ReactMarkdown>
    </div>
  )
}
