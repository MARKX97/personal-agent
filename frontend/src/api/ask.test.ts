import { afterEach, describe, expect, it, vi } from 'vitest'
import { askQuestion, AskError, toAskError } from './ask'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('toAskError', () => {
  it('优先使用后端返回的 detail', async () => {
    const error = await toAskError(jsonResponse(400, { detail: '问题不能为空' }))

    expect(error).toBeInstanceOf(AskError)
    expect(error.message).toBe('问题不能为空')
    expect(error.status).toBe(400)
  })

  it('没有 detail 时按状态码给出提示，504 是模型超时', async () => {
    const error = await toAskError(jsonResponse(504, {}))

    expect(error.message).toBe('模型响应超时，请稍后重试')
    expect(error.status).toBe(504)
  })

  it('响应不是 JSON 时也按状态码给出提示', async () => {
    const error = await toAskError(new Response('Bad Gateway', { status: 502 }))

    expect(error.message).toBe('助手暂时无法完成请求')
    expect(error.status).toBe(502)
  })

  it('没有登记的状态码显示 HTTP 状态', async () => {
    const error = await toAskError(new Response('', { status: 418 }))

    expect(error.message).toBe('请求失败（HTTP 418）')
  })
})

describe('askQuestion', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('发送问题和历史，返回后端的回答', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse(200, { answer: '回答', citations: [], tool_calls: [] }))
    vi.stubGlobal('fetch', fetchMock)

    const response = await askQuestion('问题', [{ question: '上一问', answer: '上一答' }])

    expect(response.answer).toBe('回答')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/ask')
    expect(JSON.parse(init.body as string)).toEqual({
      question: '问题',
      history: [{ question: '上一问', answer: '上一答' }],
    })
  })

  it('后端返回错误状态时抛出带状态码的 AskError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse(504, { detail: '模型响应超时，请稍后重试' })),
    )

    await expect(askQuestion('问题', [])).rejects.toMatchObject({
      status: 504,
      message: '模型响应超时，请稍后重试',
    })
  })

  it('连不上后端时给出可操作的提示', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    const error = await askQuestion('问题', []).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(AskError)
    expect((error as AskError).message).toContain('无法连接后端')
    expect((error as AskError).status).toBeNull()
  })
})
