import type { AskResponse, Turn } from '../api/ask'

/** 与后端 AskRequest 的限制保持一致 */
export const MAX_QUESTION_LENGTH = 4000
export const MAX_HISTORY_TURNS = 50

export type ChatMessage =
  | { id: string; role: 'user'; question: string }
  | { id: string; role: 'assistant'; question: string; response: AskResponse }
  | { id: string; role: 'streaming'; question: string; answer: string }
  | { id: string; role: 'confirmation'; question: string; response: AskResponse }
  | { id: string; role: 'error'; question: string; message: string }

/** 从已完成的消息里拼出下一轮要带的历史（出错的轮次没有回答，不带入） */
export function buildHistory(messages: ChatMessage[]): Turn[] {
  return messages
    .filter((message) => message.role === 'assistant')
    .slice(-MAX_HISTORY_TURNS)
    .map((message) => ({ question: message.question, answer: message.response.answer }))
}

export function formatTokens(count: number): string {
  return count.toLocaleString('zh-CN')
}

/** 单次问答的费用通常只有几分钱，保留 4 位小数 */
export function formatCost(cost: number): string {
  return `¥${cost.toFixed(4)}`
}

const TOOL_LABELS: Record<string, string> = {
  search_notes: '检索笔记',
  list_notes: '列出文档',
  read_section: '读取段落',
  list_agent_notes: '列出本地笔记',
  create_note: '新建笔记',
  append_note: '追加笔记',
  overwrite_note: '覆盖笔记',
  delete_note: '删除笔记',
}

/** 工具名显示成中文；遇到没登记的工具名就原样显示 */
export function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? tool
}

/** 去掉文本里残留的 HTML 标签并合并空白。语雀导出的标题带有 `<font>` 等样式标签，只用于显示，不改后端数据 */
export function plainText(value: string): string {
  return value
    .replace(/<[^>]*>/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

/** 来源路径只显示从可信源目录开始的部分（例如 `yuque_docs/JS.md`）；完整路径通过 title 提供 */
export function shortSourcePath(path: string): string {
  const match = /(?:yuque_docs|project_docs)\/[^/]+$/.exec(path)
  return match ? match[0] : path
}
