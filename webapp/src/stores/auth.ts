import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import { apiFetch, ApiRequestError } from '@/api/client'
import { hardNavigate } from '@/utils/hardNavigate'
import type {
  AuthUser,
  AuthUserResponse,
  LoginCredentials,
  RegisterData,
} from '@/types/auth'

export type { AuthUser, LoginCredentials, RegisterData } from '@/types/auth'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<AuthUser | null>(null)
  const initialized = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)

  const isAuthenticated = computed(() => user.value !== null)
  const isAdmin = computed(() => user.value?.is_admin ?? false)
  // A shared demo login: account settings are locked (server: demo_policy.py).
  const isDemo = computed(() => user.value?.is_demo ?? false)
  const displayName = computed(() => user.value?.display_name ?? '')
  const emailVerified = computed(() => user.value?.email_verified ?? false)

  async function initialize(): Promise<void> {
    if (initialized.value) return
    try {
      const resp = await apiFetch<AuthUserResponse>('/api/auth/me')
      user.value = resp.user
    } catch {
      user.value = null
    } finally {
      initialized.value = true
    }
  }

  async function login(credentials: LoginCredentials): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const resp = await apiFetch<AuthUserResponse>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify(credentials),
      })
      user.value = resp.user
    } catch (e) {
      if (e instanceof ApiRequestError) {
        error.value = e.message
      } else {
        error.value = 'Login failed. Please try again.'
      }
      throw e
    } finally {
      loading.value = false
    }
  }

  /**
   * "Try the demo" on the sign-in page: open the demo account that holds
   * `corpus` (`pepys`, `dorothy`), with no password. The server lists the
   * diaries it offers in `GET /api/auth/config`.
   */
  async function loginAsDemo(corpus: string): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const resp = await apiFetch<AuthUserResponse>('/api/auth/demo', {
        method: 'POST',
        body: JSON.stringify({ corpus }),
      })
      user.value = resp.user
    } catch (e) {
      error.value =
        e instanceof ApiRequestError
          ? e.message
          : "The demo didn't open. Try again."
      throw e
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' })
    } catch {
      // Clear local state even if server call fails
    }
    user.value = null
    hardNavigate('/login')
  }

  /**
   * A data call answered 401: the session ended on the server. Reloads the
   * app on the sign-in page when someone was signed in, which empties their
   * data from every store, and returns true. With nobody signed in there is
   * nothing to clear, and a reload could loop (the shell's first calls 401
   * before the router settles on /login), so it returns false.
   */
  function expireSession(): boolean {
    if (user.value === null) return false
    user.value = null
    hardNavigate('/login?expired=1')
    return true
  }

  async function register(data: RegisterData): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const resp = await apiFetch<AuthUserResponse>('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify(data),
      })
      user.value = resp.user
    } catch (e) {
      if (e instanceof ApiRequestError) {
        error.value = e.message
      } else {
        error.value = 'Registration failed. Please try again.'
      }
      throw e
    } finally {
      loading.value = false
    }
  }

  async function updateDisplayName(displayName: string): Promise<void> {
    const resp = await apiFetch<AuthUserResponse>('/api/auth/me', {
      method: 'PATCH',
      body: JSON.stringify({ display_name: displayName }),
    })
    user.value = resp.user
  }

  function clearError(): void {
    error.value = null
  }

  function $reset(): void {
    user.value = null
    initialized.value = false
    loading.value = false
    error.value = null
  }

  return {
    user,
    initialized,
    loading,
    error,
    isAuthenticated,
    isAdmin,
    isDemo,
    displayName,
    emailVerified,
    initialize,
    login,
    loginAsDemo,
    logout,
    expireSession,
    register,
    updateDisplayName,
    clearError,
    $reset,
  }
})
