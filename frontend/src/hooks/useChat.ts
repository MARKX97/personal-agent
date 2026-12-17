import { useCallback, useEffect, useRef, useState } from 'react'
import { askQuestion, confirmQuestion, AskError } from '../api/ask'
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
      askQuestion(trimmed, history, controller.signal)
        .then((response) => {
          setMessages((prev) =>
            response.status === 'pending_confirmation'
              ? insertResult(prev, {
                  id: newId(),
                  role: 'confirmation',
                  question: trimmed,
                  response,
                })
              : insertResult(prev, { id: newId(), role: 'assistant', question: trimmed, response }),
          )
        })
        .catch((error: unknown) => {
          // 请求被取消时不再往列表里加内容
          if (controller.signal.aborted) return
          const message =
            error instanceof AskError || error instanceof Error
              ? error.message
              : '发生未知错误，请重试'
          setMessages((prev) =>
            insertResult(prev, { id: newId(), role: 'error', question: trimmed, message }),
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
      confirmQuestion(confirmationId, approved, controller.signal)
        .then((response) => {
          setMessages((prev) =>
            prev.map((message) =>
              message.id === id
                ? response.status === 'pending_confirmation'
                  ? {
                      id: newId(),
                      role: 'confirmation',
                      question: target.question,
                      response,
                    }
                  : { id: newId(), role: 'assistant', question: target.question, response }
                : message,
            ),
          )
        })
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
