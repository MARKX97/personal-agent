import { describe, expect, it } from 'vitest'
import {
  buildHistory,
  formatCost,
  formatTokens,
  plainText,
  shortSourcePath,
  toolLabel,
  type ChatMessage,
} from './chat'

function assistant(id: string, question: string): ChatMessage {
  return {
    id,
    role: 'assistant',
    question,
    response: {
      status: 'completed',
      confirmation: null,
      answer: `${question}的回答`,
      citations: [],
      tool_calls: [],
      run_id: null,
      usage: {
        input_tokens: 0,
        cached_input_tokens: 0,
        output_tokens: 0,
        embedding_tokens: 0,
        total_tokens: 0,
        cost: 0,
      },
      max_input_tokens: 0,
      trimmed_calls: 0,
    },
  }
}

describe('buildHistory', () => {
  it('只保留已完成的问答，出错的轮次和未回答的问题不计入', () => {
    const messages: ChatMessage[] = [
      { id: 'u1', role: 'user', question: '第一问' },
      assistant('a1', '第一问'),
      { id: 'u2', role: 'user', question: '第二问' },
      { id: 'e2', role: 'error', question: '第二问', message: '超时' },
    ]

    expect(buildHistory(messages)).toEqual([{ question: '第一问', answer: '第一问的回答' }])
  })

  it('最多带 50 轮，超出时保留最近的轮次', () => {
    const messages = Array.from({ length: 60 }, (_, i) => assistant(`a${i}`, `问题${i}`))
    const history = buildHistory(messages)

    expect(history).toHaveLength(50)
    expect(history[0]?.question).toBe('问题10')
    expect(history.at(-1)?.question).toBe('问题59')
  })
})

describe('格式化', () => {
  it('token 数带千位分隔符', () => {
    expect(formatTokens(12345)).toBe('12,345')
  })

  it('费用保留 4 位小数并带人民币符号', () => {
    expect(formatCost(0.5)).toBe('¥0.5000')
  })

  it('工具名显示成中文，未登记的工具名原样显示', () => {
    expect(toolLabel('search_notes')).toBe('检索笔记')
    expect(toolLabel('read_section')).toBe('读取段落')
    expect(toolLabel('unknown_tool')).toBe('unknown_tool')
  })

  it('plainText 去掉标题里残留的 HTML 标签并合并空白', () => {
    expect(plainText('手写题 / <font style="color:red;">手写防抖</font>')).toBe('手写题 / 手写防抖')
    expect(plainText('  多个   空白 ')).toBe('多个 空白')
    expect(plainText('普通标题')).toBe('普通标题')
  })

  it('shortSourcePath 只保留可信源目录开始的部分', () => {
    expect(shortSourcePath('/Users/me/project/yuque_docs/JS.md')).toBe('yuque_docs/JS.md')
    expect(shortSourcePath('/Users/me/project/project_docs/agent.md')).toBe('project_docs/agent.md')
    expect(shortSourcePath('other/notes.md')).toBe('other/notes.md')
  })
})
