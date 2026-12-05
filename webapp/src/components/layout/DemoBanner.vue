<script setup lang="ts">
// The strip across the top of every page in a demo account (W14, mockup pick
// 5a-A). Not dismissible: every visitor must know the login is shared and
// that their changes are undone each night.
import { useAuthStore } from '@/stores/auth'

const authStore = useAuthStore()
</script>

<template>
  <div
    v-if="authStore.isDemo"
    role="note"
    class="shrink-0 bg-accent-tint text-accent-tint-ink text-sm px-4 sm:px-8 pt-[calc(0.5rem+env(safe-area-inset-top))] pb-2 sm:text-center"
    data-testid="demo-banner"
  >
    <b class="font-semibold">Demo account.</b> Other visitors use it too. It
    resets at 3am Amsterdam time.
  </div>
</template>
