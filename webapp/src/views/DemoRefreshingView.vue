<script setup lang="ts">
// The whole page while a demo account refreshes (W14, mockup 5c). Shown by
// App.vue in place of the shell; checks by itself once a minute.
import { onBeforeUnmount, onMounted } from 'vue'
import AppLogo from '@/components/layout/AppLogo.vue'
import { useDemoRefreshStore } from '@/stores/demoRefresh'

const RETRY_MS = 60_000

const store = useDemoRefreshStore()
let timer: ReturnType<typeof setInterval> | undefined

onMounted(() => {
  timer = setInterval(() => void store.check(), RETRY_MS)
})

onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div
    class="min-h-[100dvh] flex items-center justify-center bg-canvas px-4 py-8"
    data-testid="demo-refreshing"
  >
    <div
      class="w-full max-w-md bg-panel border border-line rounded-xl shadow-xs p-6 sm:p-8 text-center space-y-4"
      role="status"
    >
      <AppLogo class="w-10 h-10 mx-auto" />
      <h1 class="text-xl font-bold text-ink">This demo is refreshing</h1>
      <p class="text-sm text-ink-secondary">
        Try again in a few minutes. Each night the demo goes back to its
        starting point and adds the day's diary entry. You stay signed in.
      </p>
      <button
        type="button"
        class="btn bg-accent-500 hover:bg-accent-600 text-white"
        :aria-busy="store.checking || undefined"
        data-testid="demo-refreshing-retry"
        @click="store.check()"
      >
        {{ store.checking ? 'Checking…' : 'Try again' }}
      </button>
      <p class="text-xs text-ink-secondary">
        This page also checks by itself every minute.
      </p>
    </div>
  </div>
</template>
