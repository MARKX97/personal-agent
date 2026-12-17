import { BookOpen, ChevronDown } from 'lucide-react'
import { useId, useState } from 'react'
import type { Citation } from '../api/ask'
import { plainText, shortSourcePath } from '../lib/chat'
import { MarkdownAnswer } from './MarkdownAnswer'

function CitationCard({
  citation,
  index,
  grouped = false,
}: {
  citation: Citation
  index: number
  grouped?: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const contentId = useId()
  const Wrapper = grouped ? 'div' : 'li'
  return (
    <Wrapper
      id={grouped ? undefined : `citation-${index + 1}`}
      // 点击正文里的 [n] 跳过来时，给顶部留出空间，不被吸顶的标题栏挡住
      className="scroll-mt-24 rounded-xl border border-line bg-canvas/60 p-3"
    >
      {grouped ? <div id={`citation-${index + 1}`} className="scroll-mt-24" /> : null}
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className="mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-semibold tabular-nums text-accent-strong"
        >
          {index + 1}
        </span>
        <div className="min-w-0 flex-1">
          {!grouped ? (
            <>
              <p className="text-[11px] font-medium tracking-wide text-ink-muted">引用来源</p>
              <h3 className="mt-0.5 text-sm font-semibold text-ink">{citation.title}</h3>
              <p className="mt-1 text-xs leading-5 text-ink-muted" title={citation.source_path}>
                <span className="mr-1.5 font-medium text-ink/70">文件</span>
                <span className="break-all font-mono" title={citation.source_path}>
                  {shortSourcePath(citation.source_path)}
                </span>
              </p>
            </>
          ) : null}
          {citation.heading_path && (
            <p className="mt-1 flex items-start gap-1.5 text-xs leading-5 text-ink-muted">
              <span className="shrink-0 font-medium text-ink/70">章节</span>
              <span className="min-w-0 break-words">{plainText(citation.heading_path)}</span>
            </p>
          )}
        </div>
      </div>
      <div className="mt-3 border-t border-line/70 pt-2.5">
        {citation.summary && (
          <div className="mb-3 rounded-lg border border-accent/20 bg-blue-50/70 px-3 py-2.5">
            <p className="mb-1 text-[11px] font-medium tracking-wide text-accent-strong">
              关键信息
            </p>
            <p className="text-sm leading-6 text-ink">{citation.summary}</p>
          </div>
        )}
        <p className="mb-1 text-[11px] font-medium tracking-wide text-ink-muted">原文片段</p>
        <div id={contentId} className={expanded ? '' : 'relative max-h-64 overflow-hidden'}>
          <MarkdownAnswer content={citation.content} compact />
          {!expanded && (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-canvas/60 to-transparent"
            />
          )}
        </div>
      </div>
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
    </Wrapper>
  )
}

export function CitationList({ citations }: { citations: Citation[] }) {
  const groups = new Map<string, Array<{ citation: Citation; index: number }>>()
  citations.forEach((citation, index) => {
    const key = citation.source_path || `${citation.title}:${citation.chunk_id}`
    const group = groups.get(key) ?? []
    group.push({ citation, index })
    groups.set(key, group)
  })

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
        {Array.from(groups.entries()).map(([sourcePath, sections]) => {
          if (sections.length === 1) {
            const single = sections[0]
            if (!single) return null
            const { citation, index } = single
            return <CitationCard key={citation.chunk_id} citation={citation} index={index} />
          }
          const firstSection = sections[0]
          if (!firstSection) return null
          const first = firstSection.citation
          return (
            <li
              key={sourcePath}
              className="scroll-mt-24 rounded-xl border border-line bg-canvas/60 p-3"
            >
              <p className="text-[11px] font-medium tracking-wide text-ink-muted">引用来源</p>
              <h3 className="mt-0.5 text-sm font-semibold text-ink">{first.title}</h3>
              <p className="mt-1 text-xs leading-5 text-ink-muted" title={first.source_path}>
                <span className="mr-1.5 font-medium text-ink/70">文件</span>
                <span className="break-all font-mono" title={first.source_path}>
                  {shortSourcePath(first.source_path)}
                </span>
              </p>
              <div className="mt-3 space-y-2 border-t border-line/70 pt-2.5">
                {sections.map(({ citation, index }) => (
                  <CitationCard key={citation.chunk_id} citation={citation} index={index} grouped />
                ))}
              </div>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
