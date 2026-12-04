<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ApiRequestError } from '@/api/client'
import { reloadMoodDimensions } from '@/api/admin'
import type { MoodDimensionsReloadSummary } from '@/types/settings'

type Summary = MoodDimensionsReloadSummary

interface ReloadState<T extends Summary> {
  loading: boolean
  summary: T | null
  error: string | null
}

const mood = ref<ReloadState<MoodDimensionsReloadSummary>>({
  loading: false,
  summary: null,
  error: null,
})

async function trigger<T extends Summary>(
  state: ReloadState<T>,
  fn: () => Promise<T>,
  fallbackError: string,
): Promise<void> {
  state.loading = true
  state.error = null
  try {
    state.summary = await fn()
  } catch (e) {
    state.error = e instanceof ApiRequestError ? e.message : fallbackError
  } finally {
    state.loading = false
  }
}

function onReloadMood(): Promise<void> {
  return trigger(
    mood.value,
    reloadMoodDimensions,
    'Failed to reload mood dimensions',
  )
}

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}
</script>

<template>
  <div class="space-y-6">
    <p class="text-sm text-gray-600 dark:text-gray-300 max-w-3xl">
      The mood-dimensions TOML (<code
        class="text-xs bg-gray-100 dark:bg-gray-700 px-1 rounded"
        >MOOD_DIMENSIONS_PATH</code
      >) is read from disk only at startup. After editing it on the server, hit
      Reload to make new requests pick up the change. In-flight requests finish
      against the old version. Context files need no reload: each account has
      its own, and an edit applies to the next upload.
    </p>

    <!-- Mood Dimensions -->
    <section
      class="rounded-2xl bg-white dark:bg-gray-800 shadow-sm p-6"
      data-testid="reload-mood-dimensions"
    >
      <div class="flex items-start justify-between gap-4">
        <div>
          <h2
            class="text-lg font-semibold text-gray-800 dark:text-gray-100 mb-1"
          >
            Mood dimensions
          </h2>
          <p class="text-sm text-gray-600 dark:text-gray-300">
            Re-read <code>MOOD_DIMENSIONS_PATH</code> and rebuild the mood
            scoring service. Also refreshes the
            <RouterLink
              to="/admin/moods"
              class="text-accent-600 dark:text-accent-400 hover:underline"
              >Moods</RouterLink
            >
            tab — reload that page (or sign out and back in) afterwards so the
            webapp re-fetches the cached dimension list. 409 if mood scoring is
            disabled.
          </p>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-2 rounded-md bg-accent-500 hover:bg-accent-600 disabled:opacity-50 disabled:cursor-not-allowed px-4 py-2 text-sm font-medium text-white transition"
          :disabled="mood.loading"
          @click="onReloadMood"
        >
          {{ mood.loading ? 'Reloading…' : 'Reload' }}
        </button>
      </div>
      <div
        v-if="mood.error"
        class="mt-4 rounded-md bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-700/60 px-3 py-2 text-sm text-error-ink"
        role="alert"
      >
        {{ mood.error }}
      </div>
      <dl
        v-if="mood.summary"
        class="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm"
      >
        <div>
          <dt class="text-xs uppercase text-gray-500 dark:text-gray-400">
            Dimensions
          </dt>
          <dd class="text-gray-800 dark:text-gray-100 tabular-nums">
            {{ mood.summary.dimension_count }}
          </dd>
        </div>
        <div class="sm:col-span-2">
          <dt class="text-xs uppercase text-gray-500 dark:text-gray-400">
            Names
          </dt>
          <dd class="text-gray-800 dark:text-gray-100">
            {{ mood.summary.dimensions.join(', ') }}
          </dd>
        </div>
        <div class="sm:col-span-3">
          <dt class="text-xs uppercase text-gray-500 dark:text-gray-400">
            Reloaded at
          </dt>
          <dd class="text-gray-800 dark:text-gray-100">
            {{ formatTimestamp(mood.summary.reloaded_at) }}
          </dd>
        </div>
      </dl>
    </section>
  </div>
</template>
