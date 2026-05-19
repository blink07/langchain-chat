import { http } from './http'

export interface ConversationItem {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

export interface MessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface ChatSendResponse {
  answer: string
  sources: { content: string; source?: string; page?: number }[]
  conversation_id: string
  message_id: string
}

// ─── Conversations ───

export async function getConversations(): Promise<ConversationItem[]> {
  const res = await http.get('/api/v1/conversations')
  return res.data
}

export async function createConversation(title?: string): Promise<ConversationItem> {
  const res = await http.post('/api/v1/conversations', { title: title || '新对话' })
  return res.data
}

export async function getConversationMessages(id: string): Promise<{ title: string; messages: MessageItem[] }> {
  const res = await http.get(`/api/v1/conversations/${id}`)
  return res.data
}

export async function deleteConversation(id: string): Promise<void> {
  await http.delete(`/api/v1/conversations/${id}`)
}

// ─── Chat ───

export async function sendMessage(conversationId: string, question: string): Promise<ChatSendResponse> {
  const res = await http.post('/api/v1/chat/send', { conversation_id: conversationId, question })
  return res.data
}

/**
 * 流式发送消息（SSE），逐 token 回调
 * @param onToken 每收到一个 token 调用
 * @param onDone 流结束时调用，携带 message_id
 * @param onError 出错回调
 * @returns AbortController 用于取消请求
 */
export function sendMessageStream(
  conversationId: string,
  question: string,
  onToken: (token: string) => void,
  onDone: (messageId: string) => void,
  onError: (err: string) => void,
): AbortController {
  const controller = new AbortController()
  const token = localStorage.getItem('token')

  fetch('/api/v1/chat/send/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ conversation_id: conversationId, question }),
    signal: controller.signal,
  })
    .then(async (response) => {
      if (!response.ok) {
        const text = await response.text()
        onError(text || `HTTP ${response.status}`)
        return
      }
      const reader = response.body!.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        // 解析 SSE 格式: "data: {...}\n\n"
        const lines = buffer.split('\n\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          const dataLine = line.replace(/^data: /, '')
          if (!dataLine) continue
          try {
            const parsed = JSON.parse(dataLine)
            if (parsed.token) {
              onToken(parsed.token)
            } else if (parsed.done) {
              onDone(parsed.message_id)
            } else if (parsed.error) {
              onError(parsed.error)
            }
          } catch {
            // 忽略无法解析的行
          }
        }
      }
    })
    .catch((err) => {
      if (err.name !== 'AbortError') {
        onError(err.message || '网络错误')
      }
    })

  return controller
}

// ─── Index ───

export async function buildIndex(docsDir?: string) {
  const res = await http.post('/api/v1/chat/index', docsDir ? { docs_dir: docsDir } : {})
  return res.data
}

export async function uploadFiles(files: File[]) {
  const form = new FormData()
  for (const f of files) form.append('files', f)
  const res = await http.post('/api/v1/chat/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return res.data
}

export async function healthCheck(): Promise<{ status: string }> {
  const res = await http.get('/health')
  return res.data
}
