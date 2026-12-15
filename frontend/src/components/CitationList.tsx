import { BookOpen, ChevronDown } from 'lucide-react'
import { useId, useState } from 'react'
import type { Citation } from '../api/ask'
import { plainText, shortSourcePath } from '../lib/chat'

function CitationCard({ citation, index }: { citation: Citation; index: number }) {
  const [expanded, setExpanded] = useState(false)
  const contentId = useId()
  return (
    <li
      id={`citation-${index + 1}`}
      // 点击正文里的 [n] 跳过来时，给顶部留出空间，不被吸顶的标题栏挡住
      className="scroll-mt-24 rounded-xl border border-line bg-canvas/60 p-3"
    >
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className="mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-semibold tabular-nums text-accent-strong"
        >
          {index + 1}
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-ink">{citation.title}</h3>
          {citation.heading_path && (
            <p className="mt-0.5 text-sm text-ink-muted">{plainText(citation.heading_path)}</p>
          )}
          <p
            className="mt-1 truncate font-mono text-xs text-ink-muted"
            title={citation.source_path}
          >
            {shortSourcePath(citation.source_path)}
          </p>
        </div>
      </div>
      <p
        id={contentId}
        className={`mt-2 text-sm leading-6 text-ink ${expanded ? '' : 'line-clamp-2'}`}
      >
        {citation.content}
      </p>
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={expanded}
        aria-controls={contentId}
        className="mt-1 inline-flex min-h-9 cursor-pointer items-center gap-1 rounded-md px-1 text-sm text-accent transition-colors duration-150 hover:text-accent-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        {expanded ? '收起原文' : '展开原文'}
        <ChevronDown
          aria-hidden="true"
          className={`size-4 transition-transform duration-200 motion-reduce:transition-none ${expanded ? 'rotate-180' : ''}`}
        />
      </button>
    </li>
  )
}

export function CitationList({ citations }: { citations: Citation[] }) {
  return (
    <section className="border-t border-line pt-2">
      <h2 className="flex min-h-11 items-center gap-2 px-2 text-sm font-medium text-ink">
        <BookOpen aria-hidden="true" className="size-4 text-ink-muted" />
        引用
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs tabular-nums text-ink-muted">
          {citations.length}
        </span>
      </h2>
      <ol className="space-y-2 px-2 pt-1">
        {citations.map((citation, index) => (
          <CitationCard key={citation.chunk_id} citation={citation} index={index} />
        ))}
      </ol>
    </section>
  )
}
