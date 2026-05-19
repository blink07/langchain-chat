<template>
  <el-container class="chat-container">
    <!-- 左侧边栏 -->
    <el-aside width="300px" class="sidebar">
      <div class="sidebar-header">
        <h2>RAG 知识库问答</h2>
      </div>

      <!-- 健康状态 -->
      <div class="status-section">
        <div class="status-item">
          <span>服务状态：</span>
          <el-tag :type="healthStatus === 'ok' ? 'success' : 'danger'" size="small">
            {{ healthStatus === 'ok' ? '正常' : '异常' }}
          </el-tag>
        </div>
      </div>

      <!-- 索引管理 -->
      <el-divider content-position="left">索引管理</el-divider>
      <div class="index-section">
        <el-input
          v-model="docsDir"
          placeholder="文档目录（留空使用默认）"
          clearable
          class="index-input"
        />
        <el-button
          type="primary"
          :loading="indexLoading"
          :icon="Refresh"
          @click="handleBuildIndex"
          class="index-btn"
        >
          构建索引
        </el-button>
        <div v-if="indexResult" class="index-result">
          <el-alert
            :title="`索引构建成功，共 ${indexResult.indexed_count} 个文档片段`"
            type="success"
            :closable="false"
            show-icon
          />
        </div>
      </div>

      <!-- 文件上传（增量索引） -->
      <el-divider content-position="left">上传文件</el-divider>
      <div class="upload-section">
        <el-upload
          ref="uploadRef"
          multiple
          :auto-upload="false"
          :on-change="handleFileChange"
          accept=".pdf,.txt,.md"
          :show-file-list="true"
          :file-list="uploadFileList"
          drag
        >
          <el-icon class="el-icon--upload"><Upload /></el-icon>
          <div class="el-upload__text">拖拽或 <em>点击上传</em></div>
          <template #tip>
            <div class="el-upload__tip">支持 .pdf / .txt / .md，上传后立即追加索引</div>
          </template>
        </el-upload>
        <el-button
          type="success"
          :loading="uploadLoading"
          :disabled="uploadFileList.length === 0"
          :icon="Upload"
          class="index-btn"
          style="margin-top:8px"
          @click="handleUpload"
        >
          上传并建索引
        </el-button>
        <div v-if="uploadResult" class="index-result">
          <el-alert
            :title="`上传成功，新增 ${uploadResult.indexed_count} 个文档片段`"
            type="success"
            :closable="false"
            show-icon
          />
        </div>
      </div>

      <!-- 会话管理 -->
      <el-divider content-position="left">会话管理</el-divider>
      <div class="session-section">
        <el-button :icon="Plus" @click="handleNewSession" class="new-session-btn">
          新建会话
        </el-button>
        <div class="session-id" v-if="sessionId">
          <el-text size="small" type="info" truncated>
            会话ID: {{ sessionId }}
          </el-text>
        </div>
      </div>
    </el-aside>

    <!-- 主聊天区域 -->
    <el-main class="chat-main">
      <!-- 消息列表 -->
      <div class="message-list" ref="messageListRef">
        <div v-if="messages.length === 0" class="empty-state">
          <el-empty description="开始提问吧，我将基于知识库为你回答" />
        </div>

        <div
          v-for="(msg, index) in messages"
          :key="index"
          :class="['message-item', msg.role]"
        >
          <div class="message-avatar">
            <el-avatar :size="36" :icon="msg.role === 'user' ? User : ChatRound" />
          </div>
          <div class="message-content">
            <div class="message-bubble" v-html="renderMarkdown(msg.content)"></div>
            <!-- 来源文档 -->
            <div v-if="msg.sources && msg.sources.length > 0" class="message-sources">
              <el-collapse>
                <el-collapse-item title="参考来源">
                  <div
                    v-for="(source, sIdx) in msg.sources"
                    :key="sIdx"
                    class="source-item"
                  >
                    <el-text type="info" size="small">
                      <el-icon><Document /></el-icon>
                      {{ source.source || '未知来源' }}
                      <span v-if="source.page"> (第{{ source.page }}页)</span>
                    </el-text>
                    <p class="source-content">{{ source.content }}</p>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </div>
        </div>

        <!-- 加载指示器 -->
        <div v-if="chatLoading" class="message-item assistant">
          <div class="message-avatar">
            <el-avatar :size="36" :icon="ChatRound" />
          </div>
          <div class="message-content">
            <div class="message-bubble loading-bubble">
              <span class="loading-dots">
                <span></span><span></span><span></span>
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入区域 -->
      <div class="input-area">
        <el-input
          v-model="inputText"
          type="textarea"
          :rows="3"
          placeholder="输入你的问题... (Enter 发送, Shift+Enter 换行)"
          resize="none"
          @keydown="handleKeydown"
          :disabled="chatLoading"
        />
        <el-button
          type="primary"
          :icon="Promotion"
          :loading="chatLoading"
          :disabled="!inputText.trim()"
          @click="handleSend"
          class="send-btn"
        >
          发送
        </el-button>
      </div>
    </el-main>
  </el-container>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { User, ChatRound, Promotion, Refresh, Plus, Document, Upload } from '@element-plus/icons-vue'
import { marked } from 'marked'
import { askQuestion, buildIndex, uploadFiles, healthCheck } from '../api/chat'
import type { ChatMessage, IndexResponse, UploadResponse } from '../types/chat'
import type { UploadFile, UploadInstance } from 'element-plus'

const messages = ref<ChatMessage[]>([])
const inputText = ref('')
const sessionId = ref<string>('')
const chatLoading = ref(false)
const indexLoading = ref(false)
const docsDir = ref('')
const healthStatus = ref<string>('unknown')
const indexResult = ref<IndexResponse | null>(null)
const messageListRef = ref<HTMLElement>()
const uploadRef = ref<UploadInstance>()
const uploadLoading = ref(false)
const uploadFileList = ref<UploadFile[]>([])
const uploadResult = ref<UploadResponse | null>(null)

function renderMarkdown(text: string): string {
  return marked.parse(text, { async: false }) as string
}

function scrollToBottom() {
  nextTick(() => {
    if (messageListRef.value) {
      messageListRef.value.scrollTop = messageListRef.value.scrollHeight
    }
  })
}

function generateSessionId(): string {
  return crypto.randomUUID()
}

async function handleSend() {
  const question = inputText.value.trim()
  if (!question) return

  messages.value.push({ role: 'user', content: question })
  inputText.value = ''
  chatLoading.value = true
  scrollToBottom()

  try {
    const res = await askQuestion({
      question,
      session_id: sessionId.value || undefined,
    })
    if (res.session_id) {
      sessionId.value = res.session_id
    }
    messages.value.push({
      role: 'assistant',
      content: res.answer,
      sources: res.sources,
    })
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    const detail = error.response?.data?.detail || '请求失败，请检查服务是否正常'
    ElMessage.error(detail)
    messages.value.push({
      role: 'assistant',
      content: `错误: ${detail}`,
    })
  } finally {
    chatLoading.value = false
    scrollToBottom()
  }
}

async function handleBuildIndex() {
  indexLoading.value = true
  indexResult.value = null
  try {
    const res = await buildIndex(docsDir.value ? { docs_dir: docsDir.value } : undefined)
    indexResult.value = res
    ElMessage.success(`索引构建成功，共 ${res.indexed_count} 个文档片段`)
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    ElMessage.error(error.response?.data?.detail || '索引构建失败')
  } finally {
    indexLoading.value = false
  }
}

function handleNewSession() {
  sessionId.value = generateSessionId()
  messages.value = []
  ElMessage.success('已创建新会话')
}

function handleFileChange(_file: UploadFile, fileList: UploadFile[]) {
  uploadFileList.value = fileList
  uploadResult.value = null
}

async function handleUpload() {
  const rawFiles = uploadFileList.value
    .map((f) => f.raw)
    .filter((f): f is File => !!f)
  if (rawFiles.length === 0) return

  uploadLoading.value = true
  uploadResult.value = null
  try {
    const res = await uploadFiles(rawFiles)
    uploadResult.value = res
    uploadFileList.value = []
    uploadRef.value?.clearFiles()
    ElMessage.success(`上传成功，新增 ${res.indexed_count} 个文档片段`)
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    ElMessage.error(error.response?.data?.detail || '上传失败')
  } finally {
    uploadLoading.value = false
  }
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSend()
  }
}

async function checkHealth() {
  try {
    const res = await healthCheck()
    healthStatus.value = res.status
  } catch {
    healthStatus.value = 'error'
  }
}

onMounted(() => {
  sessionId.value = generateSessionId()
  checkHealth()
})
</script>

<style scoped>
.chat-container {
  height: 100vh;
}

.sidebar {
  background: #f5f7fa;
  border-right: 1px solid #e4e7ed;
  padding: 20px;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
}

.sidebar-header h2 {
  font-size: 18px;
  color: #303133;
  margin-bottom: 16px;
}

.status-section {
  margin-bottom: 8px;
}

.status-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #606266;
}

.index-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.index-btn {
  width: 100%;
}

.index-result {
  margin-top: 4px;
}

.upload-section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.upload-section :deep(.el-upload-dragger) {
  width: 100%;
  padding: 16px;
}

.session-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.new-session-btn {
  width: 100%;
}

.session-id {
  word-break: break-all;
}

.chat-main {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}

.message-list {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
}

.empty-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}

.message-item {
  display: flex;
  gap: 12px;
  margin-bottom: 20px;
}

.message-item.user {
  flex-direction: row-reverse;
}

.message-item.user .message-content {
  align-items: flex-end;
}

.message-content {
  display: flex;
  flex-direction: column;
  max-width: 70%;
}

.message-bubble {
  padding: 12px 16px;
  border-radius: 12px;
  line-height: 1.6;
  font-size: 14px;
  word-break: break-word;
}

.message-item.user .message-bubble {
  background: #409eff;
  color: #fff;
  border-top-right-radius: 4px;
}

.message-item.assistant .message-bubble {
  background: #f4f4f5;
  color: #303133;
  border-top-left-radius: 4px;
}

.message-bubble :deep(p) {
  margin: 0 0 8px;
}

.message-bubble :deep(p:last-child) {
  margin-bottom: 0;
}

.message-bubble :deep(pre) {
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 12px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 8px 0;
}

.message-bubble :deep(code) {
  font-family: 'Fira Code', Consolas, monospace;
  font-size: 13px;
}

.message-bubble :deep(ul),
.message-bubble :deep(ol) {
  padding-left: 20px;
  margin: 8px 0;
}

.message-sources {
  margin-top: 8px;
  max-width: 100%;
}

.message-sources :deep(.el-collapse-item__header) {
  font-size: 12px;
  color: #909399;
  height: 32px;
  line-height: 32px;
}

.source-item {
  padding: 8px;
  border-bottom: 1px solid #ebeef5;
}

.source-item:last-child {
  border-bottom: none;
}

.source-content {
  margin-top: 4px;
  font-size: 12px;
  color: #606266;
  line-height: 1.5;
  white-space: pre-wrap;
}

.loading-bubble {
  padding: 16px 24px;
}

.loading-dots {
  display: inline-flex;
  gap: 4px;
}

.loading-dots span {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #909399;
  animation: bounce 1.4s infinite ease-in-out both;
}

.loading-dots span:nth-child(1) { animation-delay: -0.32s; }
.loading-dots span:nth-child(2) { animation-delay: -0.16s; }
.loading-dots span:nth-child(3) { animation-delay: 0s; }

@keyframes bounce {
  0%, 80%, 100% { transform: scale(0); }
  40% { transform: scale(1); }
}

.input-area {
  padding: 16px 20px;
  border-top: 1px solid #e4e7ed;
  display: flex;
  gap: 12px;
  align-items: flex-end;
  background: #fff;
}

.input-area :deep(.el-textarea__inner) {
  font-size: 14px;
}

.send-btn {
  height: 40px;
  flex-shrink: 0;
}
</style>
