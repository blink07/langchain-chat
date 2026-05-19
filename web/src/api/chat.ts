import axios from 'axios'
import type { ChatRequest, ChatResponse, IndexRequest, IndexResponse, UploadResponse } from '../types/chat'

const http = axios.create({
  timeout: 120000,
})

export async function askQuestion(data: ChatRequest): Promise<ChatResponse> {
  const res = await http.post<ChatResponse>('/api/v1/chat/agent/ask', data)
  return res.data
}

export async function buildIndex(data?: IndexRequest): Promise<IndexResponse> {
  const res = await http.post<IndexResponse>('/api/v1/chat/index', data || {})
  return res.data
}

export async function uploadFiles(files: File[]): Promise<UploadResponse> {
  const form = new FormData()
  for (const file of files) {
    form.append('files', file)
  }
  const res = await http.post<UploadResponse>('/api/v1/chat/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return res.data
}

export async function healthCheck(): Promise<{ status: string }> {
  const res = await http.get<{ status: string }>('/health')
  return res.data
}
