<script setup lang="ts">
// The padlock that marks a control locked in a demo account (design system:
// Locked). Decorative: the words beside it say what is locked.
withDefaults(defineProps<{ size?: number }>(), { size: 12 })
</script>

<template>
  <svg
    class="shrink-0 fill-current"
    :width="size"
    :height="size"
    viewBox="0 0 16 16"
    aria-hidden="true"
    data-testid="lock-icon"
  >
    <path
      fill-rule="evenodd"
      d="M4 7V5a4 4 0 1 1 8 0v2h1a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h1Zm2 0h4V5a2 2 0 1 0-4 0v2Z"
    />
  </svg>
</template>
