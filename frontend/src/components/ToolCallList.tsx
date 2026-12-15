import { Wrench } from 'lucide-react'
import type { ToolCall } from '../api/ask'
import { toolLabel } from '../lib/chat'
import { Collapsible } from './Collapsible'

/** 这次问答里 Agent 调用了哪些工具、传了什么参数。工具返回的证据不展示，引用区已有原文。 */
export function ToolCallList({ calls }: { calls: ToolCall[] }) {
  if (calls.length === 0) return null
  return (
    <Collapsible icon={<Wrench aria-hidden="true" />} label="工具调用" count={calls.length}>
      <ol className="space-y-2">
        {calls.map((call, index) => (
          <li key={index} className="flex items-start gap-2 text-sm">
            <span className="w-5 shrink-0 text-right tabular-nums text-ink-muted">{index + 1}</span>
            <span className="shrink-0 rounded-md bg-slate-100 px-1.5 py-0.5 text-xs font-medium text-ink">
              {toolLabel(call.tool)}
            </span>
            <span className="min-w-0 break-all font-mono text-xs leading-6 text-ink-muted">
              {call.input || <span className="italic">（无参数）</span>}
            </span>
          </li>
        ))}
      </ol>
    </Collapsible>
  )
}
