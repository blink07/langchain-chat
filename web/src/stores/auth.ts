import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { http } from '../api/http'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('token') || '')
  const username = ref(localStorage.getItem('username') || '')

  const isLoggedIn = computed(() => !!token.value)

  function setAuth(t: string, u: string) {
    token.value = t
    username.value = u
    localStorage.setItem('token', t)
    localStorage.setItem('username', u)
  }

  function logout() {
    token.value = ''
    username.value = ''
    localStorage.removeItem('token')
    localStorage.removeItem('username')
  }

  async function login(user: string, password: string) {
    const res = await http.post('/api/v1/auth/login', { username: user, password })
    setAuth(res.data.access_token, res.data.username)
  }

  async function register(user: string, password: string) {
    const res = await http.post('/api/v1/auth/register', { username: user, password })
    setAuth(res.data.access_token, res.data.username)
  }

  return { token, username, isLoggedIn, login, register, logout }
})
