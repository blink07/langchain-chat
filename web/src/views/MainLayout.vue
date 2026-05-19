<template>
  <el-container class="main-layout">
    <!-- 左侧：会话列表 -->
    <el-aside width="280px" class="conversation-sidebar">
      <div class="sidebar-header">
        <h3>对话列表</h3>
        <div class="header-actions">
          <el-button type="primary" size="small" :icon="Plus" @click="handleNewConversation">
            新对话
          </el-button>
          <el-dropdown trigger="click">
            <el-button size="small" circle :icon="User" />
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled>{{ auth.username }}</el-dropdown-item>
                <el-dropdown-item divided @click="handleLogout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </div>

      <div class="conversation-list">
        <div
          v-for="conv in conversations"
          :key="conv.id"
          :class="['conv-item', { active: conv.id === currentConvId }]"
          @click="selectConversation(conv.id)"
        >
          <div class="conv-title">{{ conv.title }}</div>
          <div class="conv-meta">
            <span>{{ conv.message_count }} 条消息</span>
            <el-button
              size="small"
              type="danger"
              text
              :icon="Delete"
              @click.stop="handleDeleteConversation(conv.id)"
            />
          </div>
        </div>
        <el-empty v-if="conversations.length === 0" description="暂无对话，点击上方按钮创建" :image-size="60" />
      </div>

      <!-- 索引管理折叠面板 -->
      <el-divider content-position="left">知识库管理</el-divider>
      <div class="index-section">
        <el-button size="small" :loading="indexLoading" @click="handleBuildIndex">
          重建索引
        </el-button>
        <el-upload
          :auto-upload="false"
          :on-change="handleFileChange"
          :file-list="uploadFileList"
          accept=".pdf,.txt,.md"
          :show-file-list="false"
          multiple
        >
          <el-button size="small" type="success">上传文件</el-button>
        </el-upload>
        <el-button
          v-if="uploadFileList.length > 0"
          size="small"
          type="warning"
          :loading="uploadLoading"
          @click="handleUpload"
        >
          确认上传 ({{ uploadFileList.length }})
        </el-button>
      </div>
    </el-aside>

    <!-- 右侧：聊天区域 -->
    <el-main class="chat-main">
      <template v-if="currentConvId">
        <!-- 消息列表 -->
        <div class="message-list" ref="messageListRef">
          <div v-if="messages.length === 0" class="empty-state">
            <el-empty description="开始提问吧" />
          </div>
          <div
            v-for="msg in messages"
            :key="msg.id"
            :class="['message-item', msg.role]"
          >
            <div class="message-avatar">
              <el-avatar :size="32" :icon="msg.role === 'user' ? User : ChatRound" />
            </div>
            <div class="message-bubble" v-html="renderMarkdown(msg.content)"></div>
          </div>
          <!-- typing indicator -->
          <div v-if="chatLoading" class="message-item assistant">
            <div class="message-avatar"><el-avatar :size="32" :icon="ChatRound" /></div>
            <div class="message-bubble loading-bubble">
              <span class="loading-dots"><span></span><span></span><span></span></span>
            </div>
          </div>
        </div>

        <!-- 输入区域 -->
        <div class="input-area">
          <el-input
            v-model="inputText"
            type="textarea"
            :rows="3"
            placeholder="输入消息... (Enter 发送, Shift+Enter 换行)"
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
      </template>
      <template v-else>
        <div class="no-conv-selected">
          <el-empty description="请从左侧选择或创建一个对话" />
        </div>
      </template>
    </el-main>
  </el-container>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Delete, User, ChatRound, Promotion } from '@element-plus/icons-vue'
import { marked } from 'marked'
import type { UploadFile } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import {
  getConversations,
  createConversation,
  getConversationMessages,
  deleteConversation,
  sendMessage,
  sendMessageStream,
  buildIndex,
  uploadFiles,
} from '../api/index'
import type { ConversationItem, MessageItem } from '../api/index'

const router = useRouter()
const auth = useAuthStore()

const conversations = ref<ConversationItem[]>([])
const currentConvId = ref('')
const messages = ref<MessageItem[]>([])
const inputText = ref('')
const chatLoading = ref(false)
const indexLoading = ref(false)
const uploadLoading = ref(false)
const uploadFileList = ref<UploadFile[]>([])
const messageListRef = ref<HTMLElement>()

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

// ─── Conversations ───

async function loadConversations() {
  try {
    conversations.value = await getConversations()
  } catch { /* handled by interceptor */ }
}

async function handleNewConversation() {
  try {
    const conv = await createConversation()
    conversations.value.unshift(conv)
    selectConversation(conv.id)
    ElMessage.success('新对话已创建')
  } catch (err: any) {
    ElMessage.error(err.response?.data?.detail || '创建失败')
  }
}

async function selectConversation(id: string) {
  currentConvId.value = id
  try {
    const data = await getConversationMessages(id)
    messages.value = data.messages
    scrollToBottom()
  } catch {
    messages.value = []
  }
}

async function handleDeleteConversation(id: string) {
  await ElMessageBox.confirm('确定删除此对话？', '提示', { type: 'warning' })
  try {
    await deleteConversation(id)
    conversations.value = conversations.value.filter(c => c.id !== id)
    if (currentConvId.value === id) {
      currentConvId.value = ''
      messages.value = []
    }
    ElMessage.success('已删除')
  } catch (err: any) {
    ElMessage.error(err.response?.data?.detail || '删除失败')
  }
}

// ─── Chat ───

async function handleSend() {
  const question = inputText.value.trim()
  if (!question || !currentConvId.value) return

  // Optimistic UI
  const tempUserMsg: MessageItem = { id: `temp-${Date.now()}`, role: 'user', content: question, created_at: '' }
  messages.value.push(tempUserMsg)
  inputText.value = ''
  chatLoading.value = true
  scrollToBottom()

  // 添加一个空的 AI 消息占位，用于逐 token 填充
  const aiMsg: MessageItem = { id: `stream-${Date.now()}`, role: 'assistant', content: '', created_at: '' }
  messages.value.push(aiMsg)

  sendMessageStream(
    currentConvId.value,
    question,
    (token: string) => {
      // 逐 token 追加内容
      aiMsg.content += token
      scrollToBottom()
    },
    (messageId: string) => {
      // 流结束
      aiMsg.id = messageId
      chatLoading.value = false
      // Update conversation title in sidebar
      const conv = conversations.value.find(c => c.id === currentConvId.value)
      if (conv && conv.title === '新对话') {
        conv.title = question.slice(0, 50)
      }
      if (conv) conv.message_count += 2
      scrollToBottom()
    },
    (err: string) => {
      aiMsg.content = aiMsg.content || '回答失败，请重试'
      chatLoading.value = false
      ElMessage.error(err || '发送失败')
      scrollToBottom()
    },
  )
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSend()
  }
}

// ─── Index ───

async function handleBuildIndex() {
  indexLoading.value = true
  try {
    const res = await buildIndex()
    ElMessage.success(`索引构建成功，共 ${res.indexed_count} 个片段`)
  } catch (err: any) {
    ElMessage.error(err.response?.data?.detail || '索引构建失败')
  } finally {
    indexLoading.value = false
  }
}

function handleFileChange(_file: UploadFile, fileList: UploadFile[]) {
  uploadFileList.value = fileList
}

async function handleUpload() {
  uploadLoading.value = true
  try {
    const rawFiles = uploadFileList.value.map(f => f.raw!).filter(Boolean)
    const res = await uploadFiles(rawFiles)
    ElMessage.success(`上传成功，新增 ${res.indexed_count} 个片段`)
    uploadFileList.value = []
  } catch (err: any) {
    ElMessage.error(err.response?.data?.detail || '上传失败')
  } finally {
    uploadLoading.value = false
  }
}

// ─── Auth ───

function handleLogout() {
  auth.logout()
  router.push('/login')
}

// ─── Lifecycle ───

onMounted(() => {
  loadConversations()
})
</script>

<style scoped>
.main-layout {
  height: 100vh;
}

/* Sidebar */
.conversation-sidebar {
  background: #f8f9fa;
  border-right: 1px solid #e8e8e8;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.sidebar-header {
  padding: 16px;
  border-bottom: 1px solid #e8e8e8;
}
.sidebar-header h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.conversation-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}
.conv-item {
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  margin-bottom: 4px;
  transition: background 0.2s;
}
.conv-item:hover {
  background: #e8f0fe;
}
.conv-item.active {
  background: #d4e5fd;
}
.conv-title {
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conv-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}
.index-section {
  padding: 12px 16px;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  border-top: 1px solid #e8e8e8;
}

/* Chat */
.chat-main {
  display: flex;
  flex-direction: column;
  padding: 0;
}
.message-list {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
}
.no-conv-selected {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.message-item {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}
.message-item.user {
  flex-direction: row-reverse;
}
.message-item.user .message-bubble {
  background: #409eff;
  color: #fff;
}
.message-bubble {
  background: #f4f4f5;
  padding: 10px 14px;
  border-radius: 12px;
  max-width: 70%;
  line-height: 1.6;
  word-break: break-word;
}
.message-bubble :deep(p) {
  margin: 0;
}
.input-area {
  padding: 12px 20px;
  border-top: 1px solid #e8e8e8;
  display: flex;
  gap: 10px;
  align-items: flex-end;
}
.send-btn {
  height: 60px;
}

/* Loading dots */
.loading-dots span {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin: 0 2px;
  background: #909399;
  border-radius: 50%;
  animation: bounce 1.4s infinite ease-in-out both;
}
.loading-dots span:nth-child(1) { animation-delay: -0.32s; }
.loading-dots span:nth-child(2) { animation-delay: -0.16s; }
@keyframes bounce {
  0%, 80%, 100% { transform: scale(0); }
  40% { transform: scale(1); }
}
</style>
