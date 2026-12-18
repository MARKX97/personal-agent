import { afterEach, describe, expect, it, vi } from 'vitest'
import { askQuestion, askQuestionStream, AskError, toAskError } from './ask'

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

  describe('askQuestionStream', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it('解析增量回答和 done 完整响应', async () => {
      const stream = [
        'event: answer_delta\n',
        'data: {"delta":"部分"}\n\n',
        'event: done\n',
        'data: {"response":{"status":"completed","confirmation":null,"answer":"完整回答","citations":[],"tool_calls":[],"run_id":1,"usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1,"embedding_tokens":0,"total_tokens":2,"cost":0},"max_input_tokens":4000,"trimmed_calls":0}}\n\n',
      ].join('')
      vi.stubGlobal(
        'fetch',
        vi.fn().mockResolvedValue(
          new Response(stream, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        ),
      )
      const deltas: string[] = []
      let doneAnswer = ''

      await askQuestionStream('问题', [], {
        onAnswerDelta: (delta) => deltas.push(delta),
        onDone: (response) => {
          doneAnswer = response.answer
        },
      })

      expect(deltas).toEqual(['部分'])
      expect(doneAnswer).toBe('完整回答')
    })

    it('终止事件缺失时报告流式响应意外结束', async () => {
      vi.stubGlobal(
        'fetch',
        vi.fn().mockResolvedValue(
          new Response('event: answer_delta\ndata: {"delta":"部分"}\n\n', {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        ),
      )
      const onAnswerDelta = vi.fn()

      await expect(
        askQuestionStream('问题', [], {
          onAnswerDelta,
          onDone: () => {},
        }),
      ).rejects.toMatchObject({
        name: 'AskError',
        status: null,
        message: '流式响应意外结束，请重试',
      })
      expect(onAnswerDelta).toHaveBeenCalledWith('部分')
    })

    it('流式错误事件转换成 AskError', async () => {
      vi.stubGlobal(
        'fetch',
        vi
          .fn()
          .mockResolvedValue(
            new Response(
              'event: error\ndata: {"status":504,"detail":"模型响应超时，请稍后重试"}\n\n',
              { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
            ),
          ),
      )

      await expect(
        askQuestionStream('问题', [], {
          onAnswerDelta: () => {},
          onDone: () => {},
        }),
      ).rejects.toMatchObject({
        status: 504,
        message: '模型响应超时，请稍后重试',
      })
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
