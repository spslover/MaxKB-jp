import { describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

vi.mock('@/utils/message', () => ({ MsgError: vi.fn(), MsgSuccess: vi.fn(), MsgWarning: vi.fn() }))

import { createMessageListStore } from '@/conversation-panel/components/message-list/index'
import { createConversationListStore } from '@/conversation-panel/left-sidebar/conversation-list/index'

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

function record(id: string, message: string) {
  return {
    id,
    question: 'question-' + id,
    messages: [{ type: 'TEXT', id: 'c-' + id, content: message }],
  } as never
}

function emptyAssistantRecord(id: string) {
  return {
    id,
    question: 'question-' + id,
    messages: [],
  } as never
}

function messageStore(pageRecords: ReturnType<typeof vi.fn>, resumeMessage = vi.fn(), cancel = vi.fn()) {
  let currentId = 'A'
  const store = createMessageListStore({
    pageRecords,
    recordDetail: vi.fn(),
    chatMessage: vi.fn(),
    resumeMessage,
    cancel,
    truncate: vi.fn(),
    uploadFile: vi.fn(),
    getChatId: () => currentId,
    appInfo: ref(null),
  })
  return {
    store,
    setId(id: string) {
      currentId = id
    },
  }
}

describe('message-list store concurrency', () => {
  it('discards stale message pages after switching conversations', async () => {
    const first = deferred<unknown>()
    const second = deferred<unknown>()
    const pageRecords = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { store, setId } = messageStore(pageRecords)

    const firstLoad = store.load()
    setId('B')
    const secondLoad = store.load()

    second.resolve({ records: [record('b1', 'answer-b')] })
    await secondLoad
    first.resolve({ records: [record('a1', 'answer-a')] })
    await firstLoad

    expect(store.messages.value.map((item) => item.id)).toEqual(['b1_USER', 'b1_ASSISTANT'])
    expect(store.loading.value).toBe(false)
  })

  it('does not resume an old conversation after switching away during loading', async () => {
    const first = deferred<unknown>()
    const second = deferred<unknown>()
    const pageRecords = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const resumeMessage = vi.fn()
    const { store, setId } = messageStore(pageRecords, resumeMessage)

    const firstLoad = store.load()
    setId('B')
    const secondLoad = store.load()
    second.resolve({ records: [record('b1', 'answer-b')] })
    await secondLoad

    first.resolve({ records: [emptyAssistantRecord('a1')] })
    await firstLoad

    expect(resumeMessage).not.toHaveBeenCalled()
    expect(store.messages.value.map((item) => item.id)).toEqual(['b1_USER', 'b1_ASSISTANT'])
  })

  it('cancels a pending stream request when the stream is closed', async () => {
    const chatResponse = deferred<{ body?: { cancel?: () => void } }>()
    const cancelStreamBody = vi.fn()
    const cancelApi = vi.fn().mockResolvedValue(undefined)
    let currentId = 'A'
    const store = createMessageListStore({
      pageRecords: vi.fn(),
      recordDetail: vi.fn(),
      chatMessage: vi.fn().mockReturnValue(chatResponse.promise),
      resumeMessage: vi.fn(),
      cancel: cancelApi,
      truncate: vi.fn(),
      uploadFile: vi.fn(),
      getChatId: () => currentId,
      appInfo: ref(null),
    })

    store.sendMessage({ message: 'hi', newQuestion: true, questionContent: 'hi' })
    expect(store.streamLoading.value).toBe(true)

    store.cancel()
    expect(cancelApi).toHaveBeenCalledWith('A')
    expect(store.streamLoading.value).toBe(false)
    expect(store.streamingMessage.value).toBeNull()

    chatResponse.resolve({ body: { cancel: cancelStreamBody } })
    await Promise.resolve()
    expect(cancelStreamBody).toHaveBeenCalled()
    expect(store.streamLoading.value).toBe(false)
    expect(currentId).toBe('A')
  })
})

describe('conversation-list store concurrency', () => {
  it('discards stale conversation pages when reloading', async () => {
    const first = deferred<unknown>()
    const second = deferred<unknown>()
    const pageConversations = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const store = createConversationListStore({
      pageConversations,
      remove: vi.fn(),
      rename: vi.fn(),
      account: ref(null),
      appInfo: ref(null),
    })

    const firstLoad = store.loadConversations()
    const secondLoad = store.loadConversations()
    second.resolve({ records: [{ id: 'b1' }] })
    await secondLoad
    first.resolve({ records: [{ id: 'a1' }] })
    await firstLoad

    expect(store.conversations.value.map((item) => item.id)).toEqual(['b1'])
    expect(store.initialLoading.value).toBe(false)
  })
})
