/**
 * 与后端 `POST /api/ask` 对应的类型和请求封装。
 * 字段名与 backend/src/knowledge_assistant/api/agent.py 的 AskResponse 保持一致。
 */

/** 之前的一轮问答，最早在前 */
export interface Turn {
  question: string
  answer: string
}

export interface Citation {
  chunk_id: number
  title: string
  source_path: string
  heading_path: string
  content: string
  summary: string
  distance: number
}

export interface ToolCall {
  tool: string
  input: string
}

export interface Usage {
  input_tokens: number
  cached_input_tokens: number
  output_tokens: number
  embedding_tokens: number
  total_tokens: number
  /** 本次问答的费用，人民币元 */
  cost: number
}

export interface PendingAction {
  tool: string
  action: string
  filename: string
  preview: string
}

export interface Confirmation {
  confirmation_id: string
  actions: PendingAction[]
}

export interface AskResponse {
  status: 'completed' | 'pending_confirmation'
  confirmation: Confirmation | null
  answer: string
  citations: Citation[]
  tool_calls: ToolCall[]
  /** 运行记录写入失败时为 null */
  run_id: number | null
  usage: Usage
  max_input_tokens: number
  trimmed_calls: number
}

/** 请求失败时带上状态码，界面据此给出不同的提示 */
export class AskError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null) {
    super(message)
    this.name = 'AskError'
    this.status = status
  }
}

const STATUS_MESSAGES: Record<number, string> = {
  400: '请求无效',
  502: '助手暂时无法完成请求',
  504: '模型响应超时，请稍后重试',
}

/** 从后端的错误响应里取出 detail；取不到时按状态码给出默认文案 */
export async function toAskError(response: Response): Promise<AskError> {
  let detail: unknown
  try {
    detail = (await response.json()).detail
  } catch {
    detail = undefined
  }
  const message = typeof detail === 'string' && detail ? detail : STATUS_MESSAGES[response.status]
  return new AskError(message ?? `请求失败（HTTP ${response.status}）`, response.status)
}

export async function askQuestion(
  question: string,
  history: Turn[],
  signal?: AbortSignal,
): Promise<AskResponse> {
  let response: Response
  try {
    response = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, history }),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new AskError('无法连接后端，请确认后端已启动（make run 或 make db-up）', null)
  }
  if (!response.ok) throw await toAskError(response)
  return (await response.json()) as AskResponse
}

export async function confirmQuestion(
  confirmationId: string,
  approved: boolean,
  signal?: AbortSignal,
): Promise<AskResponse> {
  let response: Response
  try {
    response = await fetch('/api/ask/confirm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmation_id: confirmationId, approved }),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new AskError('无法连接后端，请确认后端已启动（make run 或 make db-up）', null)
  }
  if (!response.ok) throw await toAskError(response)
  return (await response.json()) as AskResponse
}

export interface AskStreamHandlers {
  onStatus?: (message: string) => void
  onTool?: (tool: string, input: string) => void
  onAnswerDelta: (delta: string) => void
  onPending?: (response: AskResponse) => void
  onDone: (response: AskResponse) => void
}

async function readSse(
  response: Response,
  handlers: AskStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  if (!response.ok) throw await toAskError(response)
  if (!response.body) throw new AskError('后端没有返回流式响应，请重试', null)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let eventType = ''
  let receivedTerminalEvent = false

  const handleBlock = (block: string) => {
    let blockEvent = ''
    let data = ''
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith('event:')) blockEvent = line.slice(6).trim()
      if (line.startsWith('data:')) data += `${line.slice(5).trim()}\n`
    }
    if (!blockEvent && !data) return
    eventType = blockEvent || eventType
    const parsed = JSON.parse(data.trim()) as Record<string, unknown>
    if (eventType === 'answer_delta') {
      handlers.onAnswerDelta(String(parsed.delta ?? ''))
    } else if (eventType === 'tool') {
      handlers.onTool?.(String(parsed.tool ?? ''), String(parsed.input ?? ''))
    } else if (eventType === 'status') {
      handlers.onStatus?.(String(parsed.message ?? ''))
    } else if (eventType === 'pending_confirmation') {
      receivedTerminalEvent = true
      handlers.onPending?.(parsed.response as AskResponse)
    } else if (eventType === 'done') {
      receivedTerminalEvent = true
      handlers.onDone(parsed.response as AskResponse)
    } else if (eventType === 'error') {
      throw new AskError(
        String(parsed.detail ?? 'Agent 暂时无法完成请求'),
        typeof parsed.status === 'number' ? parsed.status : null,
      )
    }
  }

  try {
    while (true) {
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let match = /\r?\n\r?\n/.exec(buffer)
      while (match) {
        const boundary = match.index
        const block = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + match[0].length)
        handleBlock(block)
        match = /\r?\n\r?\n/.exec(buffer)
      }
    }
    if (!receivedTerminalEvent) {
      throw new AskError('流式响应意外结束，请重试', null)
    }
  } finally {
    reader.releaseLock()
  }
}

export async function askQuestionStream(
  question: string,
  history: Turn[],
  handlers: AskStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch('/api/ask/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ question, history }),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new AskError('无法连接后端，请确认后端已启动（make run 或 make db-up）', null)
  }
  await readSse(response, handlers, signal)
}

export async function confirmQuestionStream(
  confirmationId: string,
  approved: boolean,
  handlers: AskStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch('/api/ask/confirm/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ confirmation_id: confirmationId, approved }),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new AskError('无法连接后端，请确认后端已启动（make run 或 make db-up）', null)
  }
  await readSse(response, handlers, signal)
}
