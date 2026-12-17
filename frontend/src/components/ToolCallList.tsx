import { Wrench } from 'lucide-react'
import type { ToolCall } from '../api/ask'
import { toolLabel } from '../lib/chat'
import { Collapsible } from './Collapsible'

function toolDetail(call: ToolCall): { label: string; detail: string } {
  if (call.tool === 'search_notes') {
    return { label: '检索词', detail: call.input || '未提供检索词' }
  }
  if (call.tool === 'read_section') {
    return { label: '读取范围', detail: call.input || '未提供文档和章节' }
  }
  if (call.tool === 'list_notes') {
    return { label: '范围', detail: '知识库文档列表' }
  }
  if (call.tool === 'list_agent_notes') {
    return { label: '范围', detail: '本地笔记目录' }
  }
  if (call.tool === 'create_note') {
    return { label: '目标', detail: call.input || '未提供目标笔记' }
  }
  if (call.tool === 'append_note') {
    return { label: '目标', detail: call.input || '未提供目标笔记' }
  }
  if (call.tool === 'overwrite_note') {
    return { label: '目标', detail: call.input || '未提供目标笔记' }
  }
  if (call.tool === 'delete_note') {
    return { label: '目标', detail: call.input || '未提供目标笔记' }
  }
  return { label: '参数', detail: call.input || '（无参数）' }
}

/** 这次问答里 Agent 调用了哪些工具、传了什么参数。工具返回的证据不展示，引用区已有原文。 */
export function ToolCallList({ calls }: { calls: ToolCall[] }) {
  if (calls.length === 0) return null
  return (
    <Collapsible icon={<Wrench aria-hidden="true" />} label="工具调用" count={calls.length}>
      <ol className="space-y-2">
        {calls.map((call, index) => (
          <li
            key={index}
            className="grid grid-cols-[1.5rem_5.25rem_minmax(0,1fr)] items-start gap-2 rounded-lg bg-canvas/70 px-3 py-2.5"
          >
            <span className="pt-0.5 text-right text-xs tabular-nums text-ink-muted">
              {index + 1}
            </span>
            <span className="text-sm font-medium text-ink">{toolLabel(call.tool)}</span>
            <span className="min-w-0 text-sm leading-5 text-ink-muted">
              <span className="mr-1.5 text-xs font-medium text-ink/70">
                {toolDetail(call).label}
              </span>
              <span className="break-words">{toolDetail(call).detail}</span>
            </span>
          </li>
        ))}
      </ol>
    </Collapsible>
  )
}
