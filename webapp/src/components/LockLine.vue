<script setup lang="ts">
// One line that says why the controls below it are locked (design system:
// Locked). Kept at full colour: people must read it, only the controls fade.
import LockIcon from './LockIcon.vue'

withDefaults(defineProps<{ size?: 'sm' | 'md' }>(), { size: 'sm' })
</script>

<template>
  <p
    class="flex items-start gap-1.5 text-ink-secondary"
    :class="size === 'md' ? 'text-sm' : 'text-xs'"
  >
    <LockIcon :size="size === 'md' ? 14 : 12" class="mt-[3px]" />
    <span><slot /></span>
  </p>
</template>
