import { useCallback, useEffect, useRef, useState } from 'react'
import {
  askQuestionStream,
  confirmQuestionStream,
  AskError,
  type AskStreamHandlers,
} from '../api/ask'
import { buildHistory, type ChatMessage } from '../lib/chat'

function newId(): string {
  return crypto.randomUUID()
}

export interface UseChatResult {
  messages: ChatMessage[]
  /** 是否正在等待后端回答 */
  pending: boolean
  /** 发送问题；为空或正在等待时不做任何事 */
  send: (question: string) => void
  /** 重试某个出错的问题 */
  retry: (id: string) => void
  /** 同意或拒绝待确认的危险操作 */
  confirm: (id: string, approved: boolean) => void
  /** 清空对话 */
  reset: () => void
}

export function useChat(): UseChatResult {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [pending, setPending] = useState(false)
  // 发送后立刻更新，避免连续两次调用 send 时读到旧的 pending
  const pendingRef = useRef(false)
  const controllerRef = useRef<AbortController | null>(null)

  // 界面关闭时取消还没返回的请求
  useEffect(() => () => controllerRef.current?.abort(), [])

  const run = useCallback(
    (question: string, replaceId?: string) => {
      const trimmed = question.trim()
      if (!trimmed || pendingRef.current) return
      pendingRef.current = true
      setPending(true)

      // 历史只取这次提问之前的内容；重试时截到出错那条为止，它后面的轮次不计入
      const failedIndex = messages.findIndex((message) => message.id === replaceId)
      const history = buildHistory(
        messages.slice(0, failedIndex === -1 ? messages.length : failedIndex),
      )

      // 新提问追加一条用户消息；重试时原来的问题还在列表里，只去掉那条错误提示
      const userMessage: ChatMessage = { id: newId(), role: 'user', question: trimmed }
      setMessages((prev) =>
        replaceId ? prev.filter((message) => message.id !== replaceId) : [...prev, userMessage],
      )

      // 重试的结果插回原错误的位置，避免问答被拆散、后续历史时序错乱
      const insertResult = (prev: ChatMessage[], result: ChatMessage): ChatMessage[] =>
        failedIndex === -1
          ? [...prev, result]
          : [...prev.slice(0, failedIndex), result, ...prev.slice(failedIndex)]

      const controller = new AbortController()
      controllerRef.current = controller
      const streamId = newId()
      let receivedDelta = false
      const handlers: AskStreamHandlers = {
        onAnswerDelta: (delta) => {
          receivedDelta = true
          setMessages((prev) => {
            const existing = prev.find((message) => message.id === streamId)
            if (existing?.role === 'streaming') {
              return prev.map((message) =>
                message.id === streamId && message.role === 'streaming'
                  ? { ...message, answer: message.answer + delta }
                  : message,
              )
            }
            return insertResult(prev, {
              id: streamId,
              role: 'streaming',
              question: trimmed,
              answer: delta,
            })
          })
        },
        onPending: (response) => {
          setMessages((prev) => {
            const confirmation = {
              id: newId(),
              role: 'confirmation',
              question: trimmed,
              response,
            } as ChatMessage
            return prev.some((message) => message.id === streamId)
              ? prev.map((message) => (message.id === streamId ? confirmation : message))
              : insertResult(prev, confirmation)
          })
        },
        onDone: (response) => {
          setMessages((prev) =>
            receivedDelta
              ? prev.map((message) =>
                  message.id === streamId
                    ? { id: newId(), role: 'assistant', question: trimmed, response }
                    : message,
                )
              : insertResult(prev, {
                  id: newId(),
                  role: 'assistant',
                  question: trimmed,
                  response,
                }),
          )
        },
      }
      askQuestionStream(trimmed, history, handlers, controller.signal)
        .catch((error: unknown) => {
          // 请求被取消时不再往列表里加内容
          if (controller.signal.aborted) return
          const message =
            error instanceof AskError || error instanceof Error
              ? error.message
              : '发生未知错误，请重试'
          setMessages((prev) => {
            const withoutStream = prev.filter((item) => item.id !== streamId)
            return insertResult(withoutStream, {
              id: newId(),
              role: 'error',
              question: trimmed,
              message,
            })
          })
        })
        .finally(() => {
          if (controllerRef.current !== controller) return
          pendingRef.current = false
          setPending(false)
        })
    },
    [messages],
  )

  const send = useCallback((question: string) => run(question), [run])

  const confirm = useCallback(
    (id: string, approved: boolean) => {
      const target = messages.find((message) => message.id === id)
      if (target?.role !== 'confirmation' || pendingRef.current) return
      const confirmationId = target.response.confirmation?.confirmation_id
      if (!confirmationId) return

      pendingRef.current = true
      setPending(true)
      const controller = new AbortController()
      controllerRef.current = controller
      const handlers: AskStreamHandlers = {
        onAnswerDelta: (delta) => {
          setMessages((prev) =>
            prev.map((message) =>
              message.id === id
                ? message.role === 'streaming'
                  ? { ...message, answer: message.answer + delta }
                  : { id, role: 'streaming', question: target.question, answer: delta }
                : message,
            ),
          )
        },
        onPending: (response) => {
          setMessages((prev) =>
            prev.map((message) =>
              message.id === id
                ? {
                    id: newId(),
                    role: 'confirmation',
                    question: target.question,
                    response,
                  }
                : message,
            ),
          )
        },
        onDone: (response) => {
          setMessages((prev) =>
            prev.map((message) =>
              message.id === id
                ? { id: newId(), role: 'assistant', question: target.question, response }
                : message,
            ),
          )
        },
      }
      confirmQuestionStream(confirmationId, approved, handlers, controller.signal)
        .catch((error: unknown) => {
          if (controller.signal.aborted) return
          const message =
            error instanceof AskError || error instanceof Error
              ? error.message
              : '发生未知错误，请重试'
          setMessages((prev) =>
            prev.map((item) =>
              item.id === id
                ? { id: newId(), role: 'error', question: target.question, message }
                : item,
            ),
          )
        })
        .finally(() => {
          if (controllerRef.current !== controller) return
          pendingRef.current = false
          setPending(false)
        })
    },
    [messages],
  )

  const retry = useCallback(
    (id: string) => {
      const target = messages.find((message) => message.id === id)
      if (target?.role === 'error') run(target.question, id)
    },
    [messages, run],
  )

  const reset = useCallback(() => {
    setMessages([])
  }, [])

  return { messages, pending, send, retry, confirm, reset }
}
