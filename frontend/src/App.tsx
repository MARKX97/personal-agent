import { BookOpen, Check, LoaderCircle, RotateCcw, Send, TriangleAlert, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import type { AskResponse } from './api/ask'
import { CitationList } from './components/CitationList'
import { MarkdownAnswer } from './components/MarkdownAnswer'
import { ToolCallList } from './components/ToolCallList'
import { useChat } from './hooks/useChat'
import { formatCost, formatTokens, MAX_QUESTION_LENGTH, type ChatMessage } from './lib/chat'

/** 还没有对话时给出的示例问题，都取自评估集里有答案的题 */
const SUGGESTIONS = [
  '手写防抖函数怎么写？',
  'Proxy 相比 Object.defineProperty 好在哪里？',
  '柯里化函数怎么实现？',
]

function prefersReducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function UserMessage({ question }: { question: string }) {
  return (
    <li className="flex justify-end">
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-4 py-2.5 whitespace-pre-wrap break-words text-white">
        {question}
      </p>
    </li>
  )
}

function AssistantMessage({ response }: { response: AskResponse }) {
  return (
    <li className="rounded-2xl rounded-bl-md border border-line bg-surface p-4 shadow-sm">
      <MarkdownAnswer content={response.answer} />
      <div className="mt-4 space-y-3">
        <CitationList citations={response.citations} />
        <ToolCallList calls={response.tool_calls} />
      </div>
      <p className="mt-3 border-t border-line pt-3 text-xs text-ink-muted">
        引用 {response.citations.length} 条 · 输入 {formatTokens(response.usage.input_tokens)} ·
        输出 {formatTokens(response.usage.output_tokens)} token · 费用{' '}
        {formatCost(response.usage.cost)}
      </p>
    </li>
  )
}

function StreamingMessage({ answer }: { answer: string }) {
  return (
    <li className="rounded-2xl rounded-bl-md border border-line bg-surface p-4 shadow-sm">
      <MarkdownAnswer content={answer} />
      <p className="mt-3 text-xs text-ink-muted">正在继续生成回答…</p>
    </li>
  )
}

function ConfirmationMessage({
  response,
  disabled,
  onConfirm,
}: {
  response: AskResponse
  disabled: boolean
  onConfirm: (approved: boolean) => void
}) {
  const confirmation = response.confirmation
  if (!confirmation) return null
  return (
    <li className="rounded-2xl rounded-bl-md border border-accent/30 bg-surface p-4 shadow-sm">
      <p className="text-sm font-semibold text-ink">需要你的确认</p>
      <p className="mt-1 text-sm text-ink-muted">这个操作会修改本地笔记，请确认是否继续。</p>
      <ul className="mt-3 space-y-3">
        {confirmation.actions.map((action) => (
          <li key={`${action.tool}-${action.filename}`} className="rounded-xl bg-canvas p-3">
            <p className="text-sm font-medium text-ink">
              {action.action}：<span className="break-all">{action.filename}</span>
            </p>
            {action.preview && (
              <pre className="mt-2 max-h-32 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-surface p-2 text-xs text-ink">
                {action.preview}
              </pre>
            )}
          </li>
        ))}
      </ul>
      <div className="mt-3 flex justify-end gap-2">
        <button
          type="button"
          disabled={disabled}
          onClick={() => onConfirm(false)}
          className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-ink transition-colors duration-150 hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-40"
        >
          <X aria-hidden="true" className="size-4" />
          拒绝
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onConfirm(true)}
          className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-lg bg-accent px-3 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Check aria-hidden="true" className="size-4" />
          同意
        </button>
      </div>
    </li>
  )
}

function ErrorMessage({
  message,
  retryDisabled,
  onRetry,
}: {
  message: string
  retryDisabled: boolean
  onRetry: () => void
}) {
  return (
    <li
      role="alert"
      className="flex items-start gap-3 rounded-2xl rounded-bl-md border border-danger-line bg-danger-surface p-4"
    >
      <TriangleAlert aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-danger" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-danger">这个问题没有回答成功</p>
        <p className="mt-1 text-sm text-ink">{message}</p>
      </div>
      <button
        type="button"
        onClick={onRetry}
        disabled={retryDisabled}
        className="inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-ink transition-colors duration-150 hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
      >
        <RotateCcw aria-hidden="true" className="size-4" />
        重试
      </button>
    </li>
  )
}

function PendingMessage() {
  return (
    <li
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 rounded-2xl rounded-bl-md border border-line bg-surface p-4 text-sm text-ink-muted"
    >
      <LoaderCircle
        aria-hidden="true"
        className="size-4 animate-spin text-accent motion-reduce:animate-none"
      />
      正在检索笔记并整理回答，通常需要十几秒…
    </li>
  )
}

function App() {
  const { messages, pending, send, retry, confirm, reset } = useChat()
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const listEndRef = useRef<HTMLDivElement>(null)
  const [draft, setDraft] = useState('')

  // 有新消息时滚到底部；系统设置了“减少动态效果”时直接跳转，不做平滑滚动
  useEffect(() => {
    if (messages.length === 0) return
    listEndRef.current?.scrollIntoView({
      block: 'end',
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    })
  }, [messages.length, pending])

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    // 等待回答期间表单仍可能被提交：Chrome 里默认提交按钮禁用时，回车触发的
    // requestSubmit 照样派发 submit 事件。这时既不发送，也不清空输入框里的草稿
    if (pending) return
    const textarea = textareaRef.current
    if (!textarea) return
    const question = textarea.value.trim()
    if (!question) return
    send(question)
    setDraft('')
    textarea.value = ''
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // 输入法正在选字时按回车只是确认候选词，不能当成发送
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    event.currentTarget.form?.requestSubmit()
  }

  return (
    <div className="flex h-dvh flex-col bg-canvas text-ink">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-14 max-w-3xl items-center gap-2 px-4">
          <BookOpen aria-hidden="true" className="size-5 text-accent" />
          <h1 className="text-base font-semibold">知识库助手</h1>
          <p className="hidden truncate text-sm text-ink-muted sm:inline">
            回答基于个人笔记，并标注引用
          </p>
          <button
            type="button"
            onClick={() => {
              reset()
              setDraft('')
            }}
            disabled={pending || messages.length === 0}
            className="ml-auto inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-lg px-3 text-sm font-medium text-ink transition-colors duration-150 hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            <RotateCcw aria-hidden="true" className="size-4" />
            新对话
          </button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 overflow-y-auto px-4">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-6 py-16 text-center">
            <h2 className="text-xl font-semibold">向个人知识库提问</h2>
            <p className="text-sm text-ink-muted">
              回答只依据已入库的笔记；笔记里没有的内容，助手会直接说明。
            </p>
            <ul className="flex w-full max-w-xl flex-col gap-2">
              {SUGGESTIONS.map((suggestion) => (
                <li key={suggestion}>
                  <button
                    type="button"
                    onClick={() => send(suggestion)}
                    className="w-full cursor-pointer rounded-xl border border-line bg-surface px-4 py-3 text-left text-sm transition-colors duration-150 hover:border-accent/40 hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  >
                    {suggestion}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <ol className="space-y-4 py-4">
            {messages.map((message: ChatMessage) => {
              switch (message.role) {
                case 'user':
                  return <UserMessage key={message.id} question={message.question} />
                case 'assistant':
                  return <AssistantMessage key={message.id} response={message.response} />
                case 'streaming':
                  return <StreamingMessage key={message.id} answer={message.answer} />
                case 'confirmation':
                  return (
                    <ConfirmationMessage
                      key={message.id}
                      response={message.response}
                      disabled={pending}
                      onConfirm={(approved) => confirm(message.id, approved)}
                    />
                  )
                case 'error':
                  return (
                    <ErrorMessage
                      key={message.id}
                      message={message.message}
                      retryDisabled={pending}
                      onRetry={() => retry(message.id)}
                    />
                  )
              }
            })}
            {pending && !messages.some((message) => message.role === 'streaming') && (
              <PendingMessage />
            )}
          </ol>
        )}
        <div ref={listEndRef} />
      </main>

      <footer className="border-t border-line bg-surface">
        <form onSubmit={submit} className="mx-auto flex max-w-3xl items-end gap-2 p-3">
          <label htmlFor="question" className="sr-only">
            问题
          </label>
          <textarea
            ref={textareaRef}
            id="question"
            rows={2}
            maxLength={MAX_QUESTION_LENGTH}
            placeholder="输入问题，回车发送"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={pending}
            onKeyDown={handleKeyDown}
            className="min-h-11 flex-1 resize-none rounded-xl border border-line bg-canvas px-3 py-2.5 text-sm text-ink transition-colors duration-150 placeholder:text-ink-muted focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/30 disabled:cursor-not-allowed disabled:opacity-40"
          />
          <button
            type="submit"
            disabled={pending || !draft.trim()}
            aria-label="发送"
            className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Send aria-hidden="true" className="size-4" />
            <span className="hidden sm:inline">发送</span>
          </button>
        </form>
        <p className="mx-auto max-w-3xl px-4 pb-2 text-xs text-ink-muted">
          回车发送，Shift + 回车换行
        </p>
      </footer>
    </div>
  )
}

export default App
