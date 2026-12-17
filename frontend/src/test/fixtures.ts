import type { AskResponse } from '../api/ask'

/** 一条典型的后端回答，带两条引用和一次工具调用 */
export function makeResponse(overrides: Partial<AskResponse> = {}): AskResponse {
  return {
    status: 'completed',
    confirmation: null,
    answer: '防抖函数的核心是定时器 [1]。',
    citations: [
      {
        chunk_id: 101,
        title: 'JS',
        source_path: 'yuque_docs/JS.md',
        heading_path: 'JS > 函数 > 防抖',
        content: '防抖：在事件被触发 n 秒后再执行回调。',
        summary: 'JS · 防抖：在事件被触发 n 秒后再执行回调。',
        distance: 0.12,
      },
      {
        chunk_id: 202,
        title: '面试',
        source_path: 'yuque_docs/面试.md',
        heading_path: '面试 > 手写题',
        content: '手写防抖：每次触发先清掉上一次的定时器。',
        summary: '面试 · 手写题：手写防抖：每次触发先清掉上一次的定时器。',
        distance: 0.2,
      },
    ],
    tool_calls: [{ tool: 'search_notes', input: '防抖函数' }],
    run_id: 7,
    usage: {
      input_tokens: 3200,
      cached_input_tokens: 0,
      output_tokens: 180,
      embedding_tokens: 12,
      total_tokens: 3392,
      cost: 0.0031,
    },
    max_input_tokens: 3200,
    trimmed_calls: 0,
    ...overrides,
  }
}
