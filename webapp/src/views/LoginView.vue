<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import type { LoginCredentials } from '@/stores/auth'
import type { AuthConfigResponse } from '@/types/auth'
import type { DemoAccountOption } from '@/types/generated/api'
import { apiFetch } from '@/api/client'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const registrationEnabled = ref(false)
// Set when /api/auth/config fails: the server is down or unreachable, so
// signing in will fail too. Say so instead of showing a stripped-down form.
const serverUnreachable = ref(false)
const sessionExpired = route.query.expired === '1'

// "Try the demo" (mockups/261204-try-the-demo, option B): one button that
// shows the demo diaries in place. The server lists them; none, no button.
const demoAccounts = ref<DemoAccountOption[]>([])
const demoOpen = ref(false)

// One line about each diary. A diary with no line here shows its name alone.
const DEMO_LINES: Record<string, string> = {
  pepys: 'London, 1660 to 1669: the Navy Office, the plague and the Great Fire',
  dorothy: 'The Lake District, 1798 to 1803: walks, weather and William',
}

onMounted(async () => {
  try {
    const config = await apiFetch<AuthConfigResponse>('/api/auth/config')
    registrationEnabled.value = config.registration_enabled
    demoAccounts.value = config.demo_accounts ?? []
  } catch {
    // Registration and the demo stay hidden, and the page says why.
    serverUnreachable.value = true
  }
})

function goOn() {
  const redirect = route.query.redirect as string | undefined
  router.push(redirect || { name: 'dashboard' })
}

async function handleLogin() {
  const credentials: LoginCredentials = {
    email: email.value,
    password: password.value,
  }
  try {
    await authStore.login(credentials)
    goOn()
  } catch {
    // Error is set in the store
  }
}

async function openDemo(corpus: string) {
  try {
    await authStore.loginAsDemo(corpus)
    goOn()
  } catch {
    // Error is set in the store
  }
}
</script>

<template>
  <div
    class="min-h-[100dvh] flex items-center justify-center bg-canvas px-4 pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]"
  >
    <div class="w-full max-w-md">
      <div class="rounded-2xl bg-panel shadow-sm p-6 sm:p-8">
        <div class="mb-6 text-center">
          <h1 class="text-2xl font-bold text-ink">Sign in</h1>
          <p class="mt-1 text-sm text-ink-secondary">
            Welcome back to Journal Insights
          </p>
        </div>

        <!-- Session expired warning -->
        <div
          v-if="sessionExpired"
          class="mb-4 rounded-lg bg-yellow-50 dark:bg-yellow-900/20 border border-yellow-200 dark:border-yellow-700/60 px-4 py-3 text-sm text-yellow-700 dark:text-yellow-400"
        >
          Your session has expired. Please sign in again.
        </div>

        <!-- Server unreachable: the error message's box, on the error roles -->
        <div
          v-if="serverUnreachable"
          data-testid="server-unreachable"
          role="alert"
          class="mb-4 rounded-lg bg-error-surface border border-error-line px-4 py-3 text-sm text-error-ink"
        >
          Couldn't reach the server, so you can't sign in right now. Reload the
          page in a few minutes to try again.
        </div>

        <!-- Error message -->
        <div
          v-if="authStore.error"
          class="mb-4 rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-700/60 px-4 py-3 text-sm text-error-ink"
        >
          {{ authStore.error }}
        </div>

        <form @submit.prevent="handleLogin">
          <div class="space-y-4">
            <div>
              <label
                for="login-email"
                class="block text-sm font-medium text-ink-secondary mb-1"
              >
                Email
              </label>
              <input
                id="login-email"
                v-model="email"
                type="email"
                class="form-input w-full"
                placeholder="you@example.com"
                required
                autocomplete="email"
                @focus="authStore.clearError()"
              />
            </div>

            <div>
              <label
                for="login-password"
                class="block text-sm font-medium text-ink-secondary mb-1"
              >
                Password
              </label>
              <input
                id="login-password"
                v-model="password"
                type="password"
                class="form-input w-full"
                placeholder="Enter your password"
                required
                autocomplete="current-password"
                @focus="authStore.clearError()"
              />
            </div>
          </div>

          <div class="mt-6">
            <button
              type="submit"
              class="btn w-full bg-accent-500 hover:bg-accent-600 text-white disabled:opacity-50 disabled:cursor-not-allowed"
              :disabled="authStore.loading"
            >
              <svg
                v-if="authStore.loading"
                class="animate-spin -ml-1 mr-2 h-4 w-4 text-white"
                xmlns="http://www.w3.org/2000/svg"
                fill="none"
                viewBox="0 0 24 24"
              >
                <circle
                  class="opacity-25"
                  cx="12"
                  cy="12"
                  r="10"
                  stroke="currentColor"
                  stroke-width="4"
                />
                <path
                  class="opacity-75"
                  fill="currentColor"
                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
                />
              </svg>
              {{ authStore.loading ? 'Signing in...' : 'Sign in' }}
            </button>
          </div>
        </form>

        <div v-if="demoAccounts.length" data-testid="demo-section" class="mt-3">
          <button
            type="button"
            data-testid="try-demo"
            class="btn w-full bg-panel border-line text-ink-secondary hover:text-ink"
            :aria-expanded="demoOpen ? 'true' : 'false'"
            :aria-controls="demoOpen ? 'demo-choices' : undefined"
            @click="demoOpen = !demoOpen"
          >
            Try the demo
          </button>

          <div
            v-if="demoOpen"
            id="demo-choices"
            data-testid="demo-choices"
            class="mt-3"
          >
            <div class="space-y-2">
              <button
                v-for="demo in demoAccounts"
                :key="demo.corpus"
                type="button"
                :data-testid="`demo-choice-${demo.corpus}`"
                class="grid w-full gap-0.5 rounded-lg border border-control-border bg-panel px-3.5 py-3 text-left hover:bg-tile disabled:opacity-50 disabled:cursor-not-allowed"
                :disabled="authStore.loading"
                @click="openDemo(demo.corpus)"
              >
                <span class="text-sm font-semibold text-ink">{{
                  demo.name
                }}</span>
                <span
                  v-if="DEMO_LINES[demo.corpus]"
                  class="text-[13px] leading-[18px] text-ink-secondary"
                  >{{ DEMO_LINES[demo.corpus] }}</span
                >
              </button>
            </div>
            <p
              class="mt-4 text-center text-[13px] leading-[18px] text-ink-secondary"
            >
              Read only. Other visitors use it too. It resets at 3am Amsterdam
              time.
            </p>
          </div>
        </div>

        <div class="mt-5 text-center space-y-2">
          <RouterLink
            to="/forgot-password"
            class="text-sm text-accent-fg hover:text-accent-600 dark:hover:text-accent-400"
          >
            Forgot password?
          </RouterLink>

          <div v-if="registrationEnabled">
            <span class="text-sm text-ink-secondary"
              >Don't have an account?</span
            >
            {{ ' ' }}
            <RouterLink
              to="/register"
              class="text-sm font-medium text-accent-fg hover:text-accent-600 dark:hover:text-accent-400"
            >
              Register
            </RouterLink>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
