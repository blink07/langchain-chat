export interface SourceDocument {
  content: string
  source?: string
  page?: number
}

export interface ChatRequest {
  question: string
  session_id?: string
}

export interface ChatResponse {
  answer: string
  sources: SourceDocument[]
  session_id?: string
}

export interface IndexRequest {
  docs_dir?: string
}

export interface IndexResponse {
  status: string
  indexed_count: number
}

export interface UploadResponse {
  status: string
  filenames: string[]
  indexed_count: number
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  sources?: SourceDocument[]
}
