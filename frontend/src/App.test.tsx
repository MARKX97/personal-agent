import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { askQuestion, confirmQuestion } from './api/ask'
import App from './App'
import { makeResponse } from './test/fixtures'

vi.mock('./api/ask', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/ask')>()
  const askQuestionMock = vi.fn()
  const confirmQuestionMock = vi.fn()
  return {
    ...actual,
    askQuestion: askQuestionMock,
    confirmQuestion: confirmQuestionMock,
    askQuestionStream: vi.fn(
      async (
        question: string,
        history: unknown[],
        handlers: {
          onPending: (response: unknown) => void
          onDone: (response: unknown) => void
        },
        signal?: AbortSignal,
      ) => {
        const response = await askQuestionMock(question, history, signal)
        if (response.status === 'pending_confirmation') handlers.onPending(response)
        else handlers.onDone(response)
      },
    ),
    confirmQuestionStream: vi.fn(
      async (
        confirmationId: string,
        approved: boolean,
        handlers: {
          onPending: (response: unknown) => void
          onDone: (response: unknown) => void
        },
        signal?: AbortSignal,
      ) => {
        const response = await confirmQuestionMock(confirmationId, approved, signal)
        if (response.status === 'pending_confirmation') handlers.onPending(response)
        else handlers.onDone(response)
      },
    ),
  }
})

const askMock = vi.mocked(askQuestion)
const confirmMock = vi.mocked(confirmQuestion)

describe('App', () => {
  beforeEach(() => {
    askMock.mockReset()
    confirmMock.mockReset()
  })

  it('还没有对话时显示欢迎语和示例问题', () => {
    render(<App />)

    expect(screen.getByRole('heading', { name: '向个人知识库提问' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '手写防抖函数怎么写？' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '新对话' })).toBeDisabled()
  })

  it('输入为空或只有空白时发送按钮禁用且不会发送', async () => {
    const user = userEvent.setup()
    render(<App />)
    const textbox = screen.getByRole('textbox', { name: '问题' })
    const sendButton = screen.getByRole('button', { name: '发送' })

    expect(sendButton).toBeDisabled()
    await user.type(textbox, '   ')
    expect(sendButton).toBeDisabled()
    await user.keyboard('{Enter}')
    expect(askMock).not.toHaveBeenCalled()

    await user.clear(textbox)
    await user.type(textbox, '设计模式')
    expect(sendButton).toBeEnabled()
  })

  it('输入问题并提交后，展示问题、回答和引用', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(makeResponse())
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '防抖函数怎么写？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(await screen.findByText('防抖函数怎么写？')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: '[1]' })).toHaveAttribute('href', '#citation-1')
  })

  it('等待回答期间显示加载提示，并禁用发送和重试以外的操作', async () => {
    const user = userEvent.setup()
    let resolve: (value: ReturnType<typeof makeResponse>) => void = () => {}
    askMock.mockReturnValue(new Promise((r) => (resolve = r)))
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题')
    await user.keyboard('{Enter}')

    expect(await screen.findByRole('status')).toHaveTextContent('正在检索笔记并整理回答')
    expect(screen.getByRole('textbox', { name: '问题' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '发送' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '新对话' })).toBeDisabled()

    resolve(makeResponse())
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
    expect(screen.getByRole('textbox', { name: '问题' })).toBeEnabled()
    expect(screen.getByRole('button', { name: '发送' })).toBeDisabled()
  })

  it('等待回答期间触发表单提交，不清空输入框里的草稿', async () => {
    const user = userEvent.setup()
    let resolve: (value: ReturnType<typeof makeResponse>) => void = () => {}
    askMock.mockReturnValue(new Promise((r) => (resolve = r)))
    const { container } = render(<App />)
    const textbox = screen.getByRole('textbox', { name: '问题' })

    // 示例问题直接发送，不经过表单，所以输入框里已输入的草稿会留着
    await user.type(textbox, '还没发出去的草稿')
    await user.click(screen.getByRole('button', { name: '手写防抖函数怎么写？' }))
    await screen.findByRole('status')

    // 回车触发的 requestSubmit 在 Chrome 里不受“提交按钮已禁用”影响，仍会派发 submit 事件
    fireEvent.submit(container.querySelector('form')!)

    expect(textbox).toHaveValue('还没发出去的草稿')
    expect(askMock).toHaveBeenCalledTimes(1)

    resolve(makeResponse())
    await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument())
    expect(textbox).toHaveValue('还没发出去的草稿')
  })

  it('内容为空时不发送请求', async () => {
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '   ')
    await user.keyboard('{Enter}')

    expect(askMock).not.toHaveBeenCalled()
    expect(screen.getByRole('heading', { name: '向个人知识库提问' })).toBeInTheDocument()
  })

  it('Shift + 回车换行，不发送', async () => {
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '第一行')
    await user.keyboard('{Shift>}{Enter}{/Shift}')
    await user.paste('第二行')

    expect(askMock).not.toHaveBeenCalled()
    expect(screen.getByRole('textbox', { name: '问题' })).toHaveValue('第一行\n第二行')
  })

  it('请求失败时显示原因，重试成功后同一个问题只出现一次', async () => {
    const user = userEvent.setup()
    askMock.mockRejectedValueOnce(new Error('无法连接后端'))
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '防抖函数怎么写？')
    await user.keyboard('{Enter}')

    expect(await screen.findByRole('alert')).toHaveTextContent('无法连接后端')

    askMock.mockResolvedValueOnce(makeResponse())
    await user.click(screen.getByRole('button', { name: '重试' }))

    await screen.findByRole('link', { name: '[1]' })
    expect(screen.getAllByText('防抖函数怎么写？')).toHaveLength(1)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(askMock).toHaveBeenLastCalledWith('防抖函数怎么写？', [], expect.anything())
  })

  it('出错后先问新问题再重试旧错误，回答插回原位置且历史顺序正确', async () => {
    const user = userEvent.setup()
    askMock.mockRejectedValueOnce(new Error('无法连接后端'))
    const { container } = render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题甲')
    await user.keyboard('{Enter}')
    await screen.findByRole('alert')

    askMock.mockResolvedValueOnce(makeResponse({ answer: '回答乙。' }))
    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题乙')
    await user.keyboard('{Enter}')
    await screen.findByText('回答乙。')

    askMock.mockResolvedValueOnce(makeResponse({ answer: '回答甲。' }))
    await user.click(screen.getByRole('button', { name: '重试' }))
    await screen.findByText('回答甲。')

    const items = container.querySelectorAll('main > ol > li')
    expect(items).toHaveLength(4)
    expect(items[0]).toHaveTextContent('问题甲')
    expect(items[1]).toHaveTextContent('回答甲。')
    expect(items[2]).toHaveTextContent('问题乙')
    expect(items[3]).toHaveTextContent('回答乙。')
    expect(askMock).toHaveBeenNthCalledWith(3, '问题甲', [], expect.anything())

    askMock.mockResolvedValueOnce(makeResponse({ answer: '回答丙。' }))
    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题丙')
    await user.keyboard('{Enter}')
    await waitFor(() =>
      expect(askMock).toHaveBeenLastCalledWith(
        '问题丙',
        [
          { question: '问题甲', answer: '回答甲。' },
          { question: '问题乙', answer: '回答乙。' },
        ],
        expect.anything(),
      ),
    )
  })

  it('第二轮提问带上之前完成的问答作为历史', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(makeResponse())
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '第一问')
    await user.keyboard('{Enter}')
    await screen.findByRole('link', { name: '[1]' })

    await user.type(screen.getByRole('textbox', { name: '问题' }), '第二问')
    await user.keyboard('{Enter}')

    await waitFor(() =>
      expect(askMock).toHaveBeenLastCalledWith(
        '第二问',
        [{ question: '第一问', answer: '防抖函数的核心是定时器 [1]。' }],
        expect.anything(),
      ),
    )
  })

  it('危险操作暂停时显示确认卡片，同意后替换为最终回答', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(
      makeResponse({
        status: 'pending_confirmation',
        confirmation: {
          confirmation_id: 'confirm-123',
          actions: [
            {
              tool: 'overwrite_note',
              action: '覆盖',
              filename: '防抖.md',
              preview: '新笔记内容',
            },
          ],
        },
        answer: '',
        citations: [],
      }),
    )
    confirmMock.mockResolvedValue(makeResponse({ answer: '已覆盖防抖.md。' }))
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '覆盖防抖笔记')
    await user.keyboard('{Enter}')

    expect(await screen.findByText('需要你的确认')).toBeInTheDocument()
    expect(screen.getByText('新笔记内容')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '同意' }))

    expect(await screen.findByText('已覆盖防抖.md。')).toBeInTheDocument()
    expect(confirmMock).toHaveBeenCalledWith('confirm-123', true, expect.anything())
  })

  it('恢复后遇到第二个危险操作时继续保留确认卡片', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(
      makeResponse({
        status: 'pending_confirmation',
        confirmation: {
          confirmation_id: 'confirm-1',
          actions: [
            {
              tool: 'overwrite_note',
              action: '覆盖',
              filename: '第一.md',
              preview: '第一份内容',
            },
          ],
        },
        answer: '',
        citations: [],
      }),
    )
    confirmMock.mockResolvedValue(
      makeResponse({
        status: 'pending_confirmation',
        confirmation: {
          confirmation_id: 'confirm-2',
          actions: [
            {
              tool: 'delete_note',
              action: '删除',
              filename: '第二.md',
              preview: '第二份内容',
            },
          ],
        },
        answer: '',
        citations: [],
      }),
    )
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '整理笔记')
    await user.keyboard('{Enter}')
    await screen.findByText('需要你的确认')

    await user.click(screen.getByRole('button', { name: '同意' }))

    expect(await screen.findByText('第二份内容')).toBeInTheDocument()
    expect(confirmMock).toHaveBeenCalledWith('confirm-1', true, expect.anything())
  })

  it('点击“新对话”清空消息', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(makeResponse())
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题')
    await user.keyboard('{Enter}')
    await screen.findByRole('link', { name: '[1]' })

    await user.click(screen.getByRole('button', { name: '新对话' }))

    expect(screen.getByRole('heading', { name: '向个人知识库提问' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '[1]' })).not.toBeInTheDocument()
  })

  it('展开工具调用后能看到工具名和参数', async () => {
    const user = userEvent.setup()
    askMock.mockResolvedValue(makeResponse())
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: '问题' }), '问题')
    await user.keyboard('{Enter}')
    await screen.findByRole('link', { name: '[1]' })

    await user.click(screen.getByRole('button', { name: /工具调用/ }))

    expect(screen.getByText('检索笔记')).toBeInTheDocument()
    expect(screen.getByText('防抖函数')).toBeInTheDocument()
  })
})
